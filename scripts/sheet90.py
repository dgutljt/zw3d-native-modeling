"""Offline profile picker. Emit dimensions and edit phrases, never job paths or commands."""
import json
from assembly import require
from sketch88 import _n, _number, render as drawing


def describe(spec, doc):
    """Only publish known numeric parameters. Do not embed the design or source strings."""
    svg, rows, stats = drawing(spec, interactive=True)
    params = doc["parameters"]
    labels = doc["labels"]
    native = doc.get("native_plate") is True
    grouped = native and "gridCols" in params
    cards = []

    def card(name, note, ids=(), *, kind="part"):
        cards.append(dict(name=name, note=note, ids=list(ids), fields=[], kind=kind))

    def field(key, caption, target, unit="mm", mode="positive"):
        if key in params and (native or labels.get(target)==key):
            cards[-1]["fields"].append(dict(key=key, name=caption, target=target,
                 value=_number(params[key]), unit=unit, mode=mode))

    if native:
        card("板尺寸","底面中心为原点。局部 U/V 分别对应 X/Y，单位 mm。")
        for key,label in (("plateL","板长"),("plateW","板宽"),("plateT","板厚")):
            field(key,label,label)
        field("cornerR","四角半径","四角R")
        if grouped:
            nx,ny = params["gridCols"], params["gridRows"]
            singles = int("holeX" in params)+int("hole2X" in params)
            count = len(rows) - int("slotAxis" in params)
            require(type(nx) is int and type(ny) is int and nx>=2 and ny>=2 and nx*ny==count-singles<=16
                    and all(label.startswith("孔") for label,*_ in rows[:count]), "居中孔阵数量与图形不符")
            card("孔阵",f"居中 {nx} 列 × {ny} 行，共 {nx*ny} 个通孔。孔距与直径整组联动。",
                 range(singles+1,count+1),kind="grid")
            cards[-1].update(cols=nx,rows=ny)
            field("pitchX","X 孔距","X孔距")
            field("pitchY","Y 孔距","Y孔距")
            if singles:
                field("gridD","阵列直径","孔阵孔径")
            else:
                field("holeD","通孔直径","孔径")
    else:
        card("板厚","沿局部平面的正法向拉伸。通孔、盲槽和凹腔按现有设计关系联动。")
        field("profileT","厚度","板厚")
    members = {}
    for i,((label,size,extent,center),op) in enumerate(zip(rows,spec["operations"][1:]),1):
        n = int(label[1:])
        position = (("起点 " if label[0] in "窗腔" else "中心 ")+
                    f"({_n(center[0])}, {_n(center[1])})") if center else "整组共用尺寸"
        note = f"{size}　{extent}　{position}"
        if label.startswith("孔"):
            if grouped and n>singles:
                continue
            members[n] = i
            prefix = f"孔组{n}" if len(op["centers"])>1 else label
            card(prefix,note,[i],kind="hole")
            if native:
                key = "hole" if n==1 else f"hole{n}"
                field(key+"D","通孔直径",label+"直径")
                for axis in "XY":
                    field(key+axis,"中心 "+axis,label+"中心"+axis,mode="signed")
                continue
            key = f"bore{n}"
            field(key,"通孔直径",prefix+"直径")
            for axis in "UV":
                field(key+axis,"中心 "+axis,prefix+"中心"+axis,mode="signed")
            field(key+"CbD","沉孔直径",prefix+"沉孔直径")
            field(key+"CbH","沉孔深度",prefix+"沉孔深度")
            field(f"hullR{n}","外半径",prefix+"外半径")
        elif label.startswith("槽"):
            card(label,note,[i],kind="slot")
            if native:
                require(n==1 and params.get("slotAxis") in (0,1), "请核对长圆通槽")
                axis = params["slotAxis"]
                cards[-1].update(axis=axis, note=note+"　沿"+"XY"[axis]+"，总长包含两端圆弧。")
                field("slotL","总长","槽总长")
                field("slotW","宽度","槽宽")
                for letter in "XY":
                    field("slot"+letter,"中心 "+letter,"槽中心"+letter,mode="signed")
                continue
            for suffix,caption in (("L","长度"),("W","宽度"),("D","深度")):
                field(f"slot{n}"+suffix,caption,label+caption)
            for axis in "UV":
                field(f"slot{n}"+axis,"中心 "+axis,label+"中心"+axis,mode="signed")
            field(f"slot{n}_deg","角度",label+"角度","°","angle")
        elif label.startswith("腔"):
            card(label,note,[i],kind="pocket")
            field(f"pocket{n}D","深度",label+"深度")
        else:
            card(label,note,[i],kind="window")
    for i in range(1,17):
        k = f"grid{i}"
        if k+"D" not in params:
            break
        first,cols,lines = (params.get(k+s) for s in ("First","Cols","Rows"))
        require(all(type(v) is int and 0<v<=64 for v in (first,cols,lines))
                and first+cols*lines<=65, "请核对阵列尺寸和编号")
        last = first+cols*lines-1
        require(all(n in members for n in range(first,last+1)),"阵列缺少孔号")
        name = f"阵列{i}"
        card(name,f"{cols} 列 × {lines} 行　孔 {first}–{last}　单孔偏移和直径差随组保留",
             [members[n] for n in range(first,last+1)],kind="grid")
        for suffix,caption in (("U","列距"),("V","行距"),("D","基准孔径")):
            field(k+suffix,caption,name+caption)
    # Crop away the legend area. The picker replaces it with a full, scrollable list.
    svg = svg.replace('width="1120" height="720" viewBox="0 0 1120 720"',
                      'viewBox="0 87 748 565" role="img" aria-label="局部轮廓，点击切口选择"')
    from sheet91_ghost import ghost_model
    from sheet91_points import outlines
    return svg,dict(cards=cards,native=native,stats=stats,thickness=_number(spec["operations"][0]["length"]),
                    ghost=ghost_model(spec,doc,cards),**outlines(spec,doc,rows))


def render(spec, doc):
    from sheet90_template import PAGE
    from sheet91_points import STYLE, SCRIPT
    from sheet91_ghost import GHOST
    svg, info = describe(spec,doc)
    if not info.get("native"):
        from profile_seed95 import seed, NOTE
        value=seed(spec,doc)
        if value:
            info["seed95"]=value
            info["notice95"]=NOTE
    data = json.dumps(info,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    data = data.replace("<",r"\u003c").replace(">",r"\u003e").replace("&",r"\u0026")
    page=PAGE.replace("__POINT_STYLE__",STYLE).replace("__POINT_SCRIPT__",SCRIPT)
    return page.replace("__GHOST_SCRIPT__",GHOST).replace("__FIGURE__",svg).replace("__MODEL__",data).encode("utf8")
