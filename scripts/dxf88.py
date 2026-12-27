"""Read a bounded text DXF as one XY profile, without a CAD or DXF runtime."""
import argparse
import cmath
from collections import Counter
from hashlib import sha256
from io import BytesIO
import math
from pathlib import Path
import re
import sys

if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from assembly import digest, require


LIMIT = 8 * 1024 * 1024
JOIN = 1.e-7
HEADER = {b"$INSUNITS":70, b"$ACADVER":1, b"$DWGCODEPAGE":3}


def _tags(raw):
    require(raw and len(raw) <= LIMIT and b"\0" not in raw, "请选择不超过 8 MiB 的文本 DXF")
    stream = BytesIO(raw.removeprefix(b"\xef\xbb\xbf"))
    # Group values may be empty. Do not strip blank lines from the stream.
    for i, line in enumerate(stream, 1):
        value = stream.readline()
        require(i <= 300000 and re.fullmatch(rb"[0-9]{1,4}",line.strip())
                and 0 < len(value) <= 16384, f"DXF 第 {2*i-1} 行组码或长度无效")
        code = int(line)
        if code != 999:
            yield code, value.strip()


def _number(value):
    require(len(value) <= 48 and re.fullmatch(rb"[-+]?(?:\d+\.?\d*|\.\d+)(?:[Ee][-+]?\d+)?",value),
            "DXF 坐标、尺寸或标志无效")
    n = float(value)
    require(math.isfinite(n) and abs(n) <= 1.e8, "DXF 数值超出范围")
    return n


def _one(tags, key, default=None):
    values = [v for k,v in tags if k == key]
    require(len(values) <= 1 and (values or default is not None), f"DXF 组码 {key} 缺失或重复")
    return _number(values[0]) if values else default


def _entities(raw, header):
    """Visit only HEADER metadata and ENTITIES. Never expand blocks or open linked files."""
    tags = iter(_tags(raw))
    section = variable = kind = None
    seen = set()
    fields = []
    for code, value in tags:
        if code == 0:
            if kind is not None:
                yield kind,fields
                kind,fields = None,[]
            if value == b"SECTION":
                key,name = next(tags, (None,None))
                require(section is None and key == 2 and name and name not in seen, "DXF 分区缺失或重复")
                require(name!=b"HEADER" or b"ENTITIES" not in seen, "DXF 文件头须在实体之前")
                seen.add(name)
                section = name
            elif value == b"ENDSEC":
                require(section, "DXF 分区结束异常")
                section = None
            elif value == b"EOF":
                require(section is None and b"ENTITIES" in seen and next(tags,None) is None, "DXF 结构不完整")
                break
            elif section == b"ENTITIES":
                require(0<len(value)<=128, "DXF 实体类型无效")
                kind = value
            else:
                require(section and section != b"HEADER", "DXF 实体位置错误")
        elif section == b"HEADER":
            if code == 9:
                variable = value
                if variable in HEADER:
                    require(variable not in header, "DXF 单位或编码声明重复")
                    header[variable] = None
            elif variable in HEADER:
                require(code==HEADER[variable] and header[variable] is None and 0<len(value)<=48,
                        "DXF 单位或编码字段异常")
                header[variable] = _number(value) if variable==b"$INSUNITS" else value.upper()
        elif section == b"ENTITIES":
            require(kind and len(fields)<2048, "DXF 实体缺失或过长")
            fields.append((code,value))
        else:
            require(section, "DXF 分区异常")
    else:
        raise ValueError("DXF 缺少 EOF，请重新导出文本 DXF")
    require(None not in header.values(), "DXF 单位或编码字段为空")


def _codec(header, encoding):
    require(encoding in (None,"utf-8","gbk","gb2312"), "编码请指定 utf-8 或 gbk")
    if encoding:
        return encoding
    # R2007+ uses UTF-8 even when the legacy code page field is still present.
    version = header.get(b"$ACADVER") or b""
    if re.fullmatch(rb"AC[0-9]{4}",version) and version >= b"AC1021":
        return "utf-8"
    page = header.get(b"$DWGCODEPAGE") or b""
    if page in (b"ANSI_936",b"ANSI936",b"CP936",b"GBK",b"GB2312"):
        return "gbk"
    return "utf-8" if page in (b"",b"UTF-8",b"UTF8") else "ascii"


def _layer(fields, codec):
    layers = [v for k,v in fields if k==8]
    require(len(layers)<=1, "DXF 实体图层重复")
    try:
        layer = layers[0].decode(codec) if layers else "0"
    except UnicodeError:
        raise ValueError("无法解码图层名。确认是 GBK/GB2312 后加 --encoding gbk，或另存 UTF-8") from None
    require(0<len(layer)<=255 and layer.isprintable(), "图层名称无效")
    return layer


def _model_space(kind, fields):
    require(kind not in (b"INSERT",b"MINSERT",b"IMAGE",b"OLE2FRAME",b"OLEFRAME")
            and not kind.endswith(b"UNDERLAY"), "含块或外部引用，请只导出独立二维轮廓")
    require(_one(fields,67,0)==0 and all(v.upper()==b"MODEL" for k,v in fields if k==410),
            "含图纸空间对象，请仅导出模型空间轮廓")


def _flat(fields):
    require(all(_one(fields,k,0)==0 for k in (30,31,38,39,60,210,220))
            and _one(fields,230,1)==1, "仅支持 XY 平面可见几何，Z=0、法向+Z、无实体厚度")


def _select(raw, outline_layer, holes_layer, mm, encoding, window_layer, pocket_layer):
    outline, holes = [],[]
    names = set()
    skipped = 0
    labels = [v for v in (outline_layer,holes_layer,window_layer,pocket_layer) if v is not None]
    require(all(v.strip() for v in labels), "图层名不能为空")
    require(len(set(labels))==len(labels), "外形、通孔、开窗和凹腔须分别使用独立图层")
    inner = {v:[] for v in (window_layer,pocket_layer) if v is not None}
    require(not inner or outline_layer, "开窗或凹腔请同时给 --outline-layer 明确指定外形")
    header = {}
    codec = None
    for kind,fields in _entities(raw,header):
        codec = codec or _codec(header,encoding)
        _model_space(kind,fields)
        layer = _layer(fields,codec)
        if layer == holes_layer:
            require(kind == b"CIRCLE", "--holes-layer 仅接受整圆 CIRCLE")
            require(len(holes)<64, "一个轮廓最多64个通孔")
            target = holes
        elif layer in inner:
            require(kind in (b"LWPOLYLINE", b"LINE", b"ARC"),
                    "开窗或凹腔层仅接受闭合 LWPOLYLINE 或 LINE/ARC 闭环")
            target = inner[layer]
            require(len(target)<128, "开窗或凹腔每层最多128边")
        elif outline_layer is None or layer == outline_layer:
            names.add(layer)
            require(len(names)==1, "请先用 --layers 查图层，再用 --outline-layer 选外形，通孔另给 --holes-layer")
            require(len(outline)<128, "仅支持单个闭合轮廓，最多128边")
            target = outline
        else:
            skipped += 1
            continue
        _flat(fields)
        target.append((kind,fields))
    units = header.get(b"$INSUNITS")
    require(units in (None,0,4), "DXF 单位不是毫米，请先按毫米导出，--mm 不做换算")
    require(units == 4 or mm, "DXF 未注明单位，确认按毫米绘制后加 --mm")
    require(outline, "未找到外形，请用 --layers 核对 --outline-layer 图层名")
    require(not holes_layer or holes, "未找到通孔，请用 --layers 核对 --holes-layer 图层名")
    require(not window_layer or inner[window_layer], "未找到开窗，请用 --layers 核对 --window-layer")
    require(not pocket_layer or inner[pocket_layer], "未找到凹腔，请用 --layers 核对 --pocket-layer")
    return outline, holes, skipped, inner


def _point(fields, index=0):
    return complex(_one(fields,10+index),_one(fields,20+index))


def _circle(fields):
    radius = _one(fields,40)
    require(radius>0,"DXF 半径须为正数")
    return _point(fields),radius


def _polyline(fields):
    require(_one(fields,70,0) in (1,129), "请将 LWPOLYLINE 设为闭合")
    require(_one(fields,43,0)==0 and all(_number(v)==0 for k,v in fields if k in (40,41)),
            "请先将多段线宽度设为零")
    vertices = []
    for code,value in fields:
        if code == 10:
            vertices.append([])
        if code in (10,20,42):
            require(vertices, "多段线顶点组码顺序异常")
            vertices[-1].append((code,value))
    require(2<=len(vertices)<=128 and _one(fields,90)==len(vertices), "多段线顶点数应为2至128且与声明一致")
    points = [_point(v) for v in vertices]
    edges = []
    for v,a,b in zip(vertices,points,points[1:]+points[:1]):
        # DXF bulge = tan(signed sweep / 4). Its sagitta belongs to the
        # starting vertex, including on the last-to-first closing segment.
        bulge = _one(v,42,0)
        middle = (a+b)/2 - .5j*(b-a)*bulge if bulge else None
        edges.append((a,b,middle))
    return edges


def _edge(kind, fields):
    if kind == b"LINE":
        return _point(fields),_point(fields,1),None
    require(kind!=b"CIRCLE","含多个圈或未指定通孔，请将孔放单独图层并给 --holes-layer")
    require(kind==b"ARC","请只选一个闭合 LWPOLYLINE、整圆或首尾相接的 LINE/ARC")
    center,radius = _circle(fields)
    start = _one(fields,50)
    span = (_one(fields,51)-start)%360
    require(span>0, "整圆请用 CIRCLE，圆弧的首尾角不可相同")
    def at(t):
        return center + cmath.rect(radius,math.radians(start+t*span))
    return at(0),at(1),at(.5)


def layer_summary(raw, encoding=None, brief=False):
    """Count supported entities, never assign machining roles or assemble loops."""
    header, layers = {},{}
    codec = None
    for kind,fields in _entities(raw,header):
        codec = codec or _codec(header,encoding)
        layer = _layer(fields,codec)
        if layer not in layers:
            require(len(layers)<4096, "图层过多，请仅导出需要的几层")
            layers[layer] = Counter()
        try:
            _model_space(kind,fields)
            _flat(fields)
            if kind==b"CIRCLE":
                _circle(fields)
            else:
                edges = _polyline(fields) if kind==b"LWPOLYLINE" else [_edge(kind,fields)]
                require(all(abs(a-b)>JOIN for a,b,_ in edges), "退化边")
        except ValueError:
            layers[layer]["其他"] += 1
        else:
            layers[layer][kind.decode("ascii")] += 1
    units = header.get(b"$INSUNITS")
    label = ("毫米" if units==4 else "单位需确认（--mm）" if units in (0,None)
             else f"其他单位（$INSUNITS={units:g}，需换算）")
    result = [f"DXF {label}，{len(layers)}层"]
    limit = 4 if brief else 10
    # Keep layers containing usable primitives ahead of notes and title blocks.
    items = sorted(layers.items(),key=lambda it: it[1]["其他"]-sum(it[1].values()))
    for name,counts in items[:limit]:
        short = name if len(name)<=36 else name[:35]+"…"
        result.append(f"「{short}」"+" ".join(f"{k}×{n}" for k,n in counts.items()))
    if len(items)>limit:
        result.append(f"另{len(items)-limit}层未列")
    return "；".join(result)


def _xy(point):
    return [point.real,point.imag]


def _outline(entities):
    kind,fields = entities[0]
    if len(entities)==1 and kind==b"LWPOLYLINE":
        edges = _polyline(fields)
    elif len(entities)==1 and kind==b"CIRCLE":
        center,r = _circle(fields)
        points = [center+r*z for z in (1,1j,-1,-1j)]
        return [_xy(a)+_xy(center+(a+b-2*center)/math.sqrt(2))
                for a,b in zip(points,points[1:]+points[:1])]
    else:
        edges = [_edge(*e) for e in entities]
    remaining = dict(enumerate(edges))
    path = _chain(remaining)
    require(not remaining, "请只保留单个闭合外形")
    return path


def _chain(edges):
    """Consume one closed chain of undirected edges, preserving via points."""
    first,last,via = edges.pop(next(iter(edges)))
    path = [_xy(first) + (_xy(via) if via is not None else [])]
    while edges and abs(last-first)>JOIN:
        hits = [(i,b,v) for i,(p,q,v) in edges.items()
                for a,b in ((p,q),(q,p)) if abs(a-last)<=JOIN]
        require(len(hits)==1, "轮廓有缺口、分叉或重叠，无法确定唯一闭环")
        i,end,via = hits[0]
        edges.pop(i)
        path.append(_xy(last) + (_xy(via) if via is not None else []))
        last = end
    require(abs(first-last)<=JOIN,"轮廓未闭合，请检查首尾端点")
    if len(path)==2 and any(len(p)==4 for p in path):
        # Exact two-edge circular segment or lens. Native sketches need 3 vertices.
        from profile87_outline import Edge
        i = 0 if len(path[0])==4 else 1
        a,b = path[i],path[1-i]
        e = Edge(complex(*a[:2]),complex(*b[:2]),complex(*a[2:]))
        path[i:i+1] = [a[:2]+_xy(e.at(.25)),_xy(e.at(.5))+_xy(e.at(.75))]
    require(3<=len(path)<=128, "闭合外形至少三边或两条含弧边")
    return path


def _inner_paths(entities):
    """A closed polyline stands alone. Number contours by first entity, even if interleaved."""
    paths,edges = {},{}
    count = 0
    for i,(kind,fields) in enumerate(entities):
        if kind==b"LWPOLYLINE":
            paths[i] = _outline([(kind,fields)])
            count += len(paths[i])
        else:
            edges[i] = _edge(kind,fields)
            count += 1
        require(count<=128, "开窗或凹腔每层最多128边")
    while edges:
        start = next(iter(edges))
        paths[start] = _chain(edges)
    require(sum(map(len,paths.values()))<=128, "开窗或凹腔每层最多128边")
    return [paths[i] for i in sorted(paths)]


def compile_profile(raw, title, thickness, *, outline_layer=None, holes_layer=None, mm=False,
                    material="待定", encoding=None, window_layer=None, pocket_layer=None, pocket_depth=None):
    import compact_model
    import design
    require(re.fullmatch(r"[\w-]{1,40}",title)
            and not re.fullmatch(r"(?i)CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]",title),
            "请用 --title 指定简短零件名，仅用中英文、数字、下划线或短横线")
    require(0<thickness<=99998, "--thickness 请给正数厚度，单位毫米")
    require(re.fullmatch(r"[\w.+-]{1,40}",material), "请用 --material 指定简短材料名")
    require((pocket_layer is None)==(pocket_depth is None),
            "--pocket-layer 和 --pocket-depth 须同时给出")
    require(pocket_depth is None or 0<pocket_depth<thickness, "--pocket-depth 须大于零且小于板厚")
    outer,holes,skipped,inner = _select(raw,outline_layer,holes_layer,mm,encoding,window_layer,pocket_layer)
    part = compact_model._Part(title,material)
    part.bind("profileT","轮廓厚度",thickness)
    part.labels.update(厚度="profileT",板厚="profileT",厚="profileT")
    frame = dict(normal=[0,0,1],x_axis=[1,0,0])
    part.add("plane_extrude",**frame,origin=[0,0,0],length="=profileT",points=_outline(outer))
    part.doc["features"]["轮廓"] = [[0,"points"]]
    for i,(_,fields) in enumerate(holes,1):
        center,r = _circle(fields)
        key = f"bore{i}"
        part.bind(key,f"通孔{i}直径",2*r)
        part.labels[f"孔{i}直径"] = key
        part.add("plane_holes",**frame,origin=[0,0,-1],length="=profileT+2",d="="+key,centers=[_xy(center)])
    if len(holes)==1:
        part.labels.update(孔径="bore1",通孔直径="bore1")
    if inner:
        from profile87 import add_inner
        total = len(holes)
        for layer,depth in ((window_layer,None),(pocket_layer,pocket_depth)):
            if layer is None:
                continue
            paths = _inner_paths(inner[layer])
            total += len(paths)
            require(total<=64, "一个轮廓最多64处孔、窗和凹腔")
            for number,points in enumerate(paths,1):
                add_inner(part,dict(frame,origin=[0,0,0]),points,number,depth)
    doc = part.finish()
    return doc,design.resolve(doc),skipped


def _first_request(a, src):
    """Give the session just the original part. Later requests use saved designs."""
    req = ["--dxf",str(src),"--thickness",repr(a.thickness)]
    if a.mm:
        req.append("--mm")
    for attr in ("outline_layer","holes_layer","window_layer","pocket_layer","pocket_depth",
                 "encoding","title","material"):
        value = getattr(a,attr)
        if value is not None:
            req.append("--"+attr.replace("_","-")+"="+str(value))
    return req


def _revisions(a, doc, spec):
    import design
    import model_job
    model_job.plan([spec])
    generation,previous,linked = 0,{},[]
    touched = set()
    for step,phrase in enumerate(a.then,2):
        try:
            new,_,after,changes,features = design.revise(doc,phrase.strip().rstrip("。"),previous,history=True)
            if not changes:
                require(a.final_only, "尺寸未变，逐轮保存需要实际改动")
                continue
            model_job.plan([after])
        except ValueError as exc:
            raise ValueError(f"第 {step} 步，{exc}") from exc
        previous = changes
        touched.update(changes)
        generation += 1
        doc,spec,linked = new,after,features
    return doc,spec,generation,previous,linked,touched


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--dxf"]:
        argv.pop(0)
    p = argparse.ArgumentParser(prog="quick.py --dxf",allow_abbrev=False,
        description="单个 XY 闭合外形向 +Z 拉伸，默认仅预览。续改用 --next 上轮 --do 厚度改为16")
    p.add_argument("source",type=Path,metavar="轮廓.dxf")
    p.add_argument("--layers",action="store_true",help="只列单位和图层图元，不用给厚度")
    p.add_argument("--encoding",type=str.lower,choices=("utf-8","gbk","gb2312"),help="明确指定图层名编码")
    p.add_argument("--thickness",type=float,help="厚度（毫米）")
    p.add_argument("--outline-layer",help="只用此层作外形，其余层需另指定")
    p.add_argument("--holes-layer",help="只将此层 CIRCLE 作通孔")
    p.add_argument("--window-layer",help="此层独立闭环全部开贯通窗口，需指定 --outline-layer")
    p.add_argument("--pocket-layer",help="此层独立闭环全部从顶面挖腔，需指定 --outline-layer")
    p.add_argument("--pocket-depth",type=float,help="凹腔初始深度（毫米），大于零且小于板厚")
    p.add_argument("--mm",action="store_true",help="确认无单位文件以毫米绘制，不做换算")
    p.add_argument("--title",help="零件名，默认取文件名")
    p.add_argument("--material",help="材料名称，如 Q355B，默认待定")
    p.add_argument("--then",action="append",default=[],help="改厚度、孔径、孔心、腔深、轮廓点或移动窗腔，如 窗1右移5")
    p.add_argument("--final-only",action="store_true",help="逐项计算后只建末版")
    p.add_argument("--sketch",type=Path,metavar="新图.svg",help="只画末版局部轮廓图，不启动中望")
    p.add_argument("--out",type=Path,help="未用过的新作业目录")
    p.add_argument("--brief",action="store_true",help="缩短预览")
    p.add_argument("--step",action="store_true",help="同时导出 STEP")
    p.add_argument("--execute",action="store_true",help="启动中望建立原生件")
    a = p.parse_args(argv)
    inner = (a.window_layer,a.pocket_layer,a.pocket_depth)
    if any(v is not None for v in inner):
        roles = {"--outline-layer","--holes-layer","--window-layer","--pocket-layer","--pocket-depth"}
        flags = [v.partition("=")[0] for v in argv]
        require(all(flags.count(k)<=1 for k in roles), "请勿重复指定图层或凹腔深度")
    if a.layers:
        require(not (a.execute or a.step or a.out or a.mm or a.then or a.final_only or a.sketch) and all(v is None for v in
                (a.thickness,a.outline_layer,a.holes_layer,a.material,a.title,*inner)),
                "--layers 只查图层，可另加 --encoding 或 --brief")
    else:
        require(a.thickness is not None, "请用 --thickness 12 给毫米厚度，或加 --layers 查图层")
    require(not a.sketch or not (a.execute or a.step or a.out), "--sketch 仅离线绘图，请去掉 --execute、--out 和 --step")
    require(not a.final_only or a.then, "--final-only 需要先给 --then 尺寸修改")
    require(not a.execute or a.out, "执行请指定 --out 新目录")
    if a.then:
        import flow86
        flow86.validate_then(a.then)
    if str(a.source) in (":demo-6:",":demo-9:"):
        import example97
        src = a.source
        raw = example97.drawing(str(src))
    else:
        src = a.source.absolute()
        require(src.suffix.lower()==".dxf" and not src.drive.startswith("\\\\") and ":" not in str(src)[len(src.drive):]
                and src.resolve()==src and src.is_file(), "请指定本地普通 .dxf 文件")
        with src.open("rb") as stream:
            raw = stream.read(LIMIT+1)
    if a.layers:
        print(layer_summary(raw,a.encoding,a.brief))
        return 0
    title = a.title if a.title is not None else src.stem
    doc,spec,skipped = compile_profile(raw,title,a.thickness,outline_layer=a.outline_layer,
                                       holes_layer=a.holes_layer,mm=a.mm,encoding=a.encoding,
                                       window_layer=a.window_layer,pocket_layer=a.pocket_layer,pocket_depth=a.pocket_depth,
                                       material=a.material if a.material is not None else "待定")
    doc,spec,generation,edits,linked,touched = _revisions(a,doc,spec)
    if a.execute and a.then and not a.final_only:
        return flow86.run_rounds(_first_request(a,src),a.then,a.out,step=a.step)
    base,*cuts = spec["operations"]
    holes = [op for op in cuts if op["kind"]=="plane_holes"]
    windows = sum(op.get("profile_cut")=="window" for op in cuts)
    pockets = sum(op.get("profile_cut")=="pocket" for op in cuts)
    points = base["points"]
    line = (f"{title}  厚{base['length']:g} mm，{len(points)}边含{sum(len(p)==4 for p in points)}弧，"
            f"{len(holes)}个通孔")
    if windows:
        line += f"，{windows}个贯通窗"
    if pockets:
        depths = {i:doc["parameters"][f"pocket{i}D"] for i in range(1,pockets+1)}
        line += f"，{pockets}个凹腔"
        if len(set(depths.values()))==1:
            line += f"深{depths[1]:g}"
        else:
            ids = sorted(depths,key=lambda i:f"pocket{i}D" not in touched)
            line += "，"+"、".join(f"腔{i}深{depths[i]:g}" for i in ids[:4])+("…" if pockets>4 else "")
    if a.then:
        mode = "仅建末版" if a.final_only else "分别保存，末版"
        line = f"{len(a.then)+1} 步，{mode}  "+line
        keys = [k for k in doc["parameters"] if k in touched and k.startswith(("vtx","via","loopShift"))]
        if keys:
            from design_cn import label
            line += "，"+"、".join(f"{label(doc,k)}={doc['parameters'][k]:.12g}" for k in keys[:4])
            if len(keys)>4:
                line += f"等{len(keys)}项"
    if a.material:
        line += "，材料"+a.material
    if skipped:
        line += f"，另有{skipped}个未选图元"
    if holes and not a.execute:
        # Large hole patterns still show the edited coordinates, even in brief mode.
        changes = [i for i in range(1,len(holes)+1) if any(f"bore{i}{k}" in touched for k in ("","U","V"))]
        indices = changes or ([] if a.brief else list(range(1,len(holes)+1)))
        if indices:
            line += "。"+"、".join(f"孔{i} Ø{holes[i-1]['d']:g}({x:g},{y:g})" for i in indices[:4]
                                 for x,y in holes[i-1]["centers"]) + ("…" if len(indices)>4 else "")
    if not a.execute:
        if a.sketch:
            from sketch_cli88 import save_view
            save_view(spec,a.sketch,doc=doc)
        print("预览  "+line)
        return 0
    import design
    import model_job
    from zw3d import write_json
    display = a.out
    out = display.absolute()
    model_job.build([spec],out,True,quiet=True,step="all" if a.step else "none")
    file = out/"pack"/(spec["name"]+".Z3PRT")
    write_json(out/"design.json",doc)
    write_json(out/"design_state.json",dict(format=1,generation=generation,method="合批重建" if generation else "新建",
               changes=edits,linked=linked,parent_sha256=None,sha256=digest(file),design_sha256=design.fingerprint(doc)))
    record = dict(source_sha256=sha256(raw).hexdigest(),outline_layer=a.outline_layer,
                  holes_layer=a.holes_layer,encoding=a.encoding,confirmed_mm=a.mm,skipped=skipped)
    if windows or pockets:
        record.update(window_layer=a.window_layer,pocket_layer=a.pocket_layer,pocket_depth=a.pocket_depth)
    write_json(out/"dxf88.json",record)
    print(line+f"，已重开 | {display/'pack'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError,RuntimeError,OSError) as exc:
        sys.exit("未完成。"+str(exc))
