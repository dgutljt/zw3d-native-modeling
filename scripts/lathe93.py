"""One explicit Z/radius loop. Edit the design record, never a native variable."""
from decimal import Decimal
import re
import unicodedata

from assembly import require


def active(doc):
    return (doc.get("features",{}).get("回转剖面")==[[0]]
            and doc.get("labels",{}).get("剖面顶点1Z")=="turnV1Z")


def frame94(path):
    if not path.startswith("原点"):
        return {},path
    from math import hypot
    number=r"([+-]?(?:\d{1,8}(?:\.\d{1,12})?|\.\d{1,12}))"
    xyz=r"\("+",".join([number]*3)+r"\)"
    pair=re.match("原点"+xyz+"轴向"+xyz,path)
    require(pair,"请按 原点(0,0,0)轴向(0,0,1) 给出回转基准")
    origin=[float(v) for v in pair.groups()[:3]]
    axis=[float(v) for v in pair.groups()[3:]]
    length=hypot(*axis)
    require(length>1.e-12,"回转轴向不能为零")
    return dict(origin=origin,axis=[v/length for v in axis]),path[pair.end():]


def frame_note(op):
    if "origin" not in op:
        return ""
    def xyz(v):
        return "("+",".join(f"{x:.12g}" for x in v)+")"
    return "，原点"+xyz(op["origin"])+" 轴向"+xyz(op["axis"])


def build(part, clauses):
    from profile87 import _outline
    require(clauses,"请给回转剖面")
    text = unicodedata.normalize("NFKC",clauses[0]).replace("−","-")
    path = text.removeprefix("回转剖面").removeprefix(":")
    frame,path=frame94(path)
    require(path.startswith("("), "请写 回转剖面(0,0)(0,12)(20,9)(20,0)闭合，坐标为(Z,半径)")
    # Every editable point must come directly from the command, with stable numbering.
    points = _outline(path,split=False)
    numeric = [row[:] for row in points] if len(clauses)>1 else None
    for i,row in enumerate(points,1):
        for j,value in enumerate(row):
            axis = "ZR"[j%2]
            name = ("剖面顶点" if j<2 else "剖面经点")+str(i)
            key = ("turnV" if j<2 else "turnA")+str(i)+axis
            part.params[key] = value
            if axis=="Z":
                part.labels[name+"Z"] = part.labels[name+"轴向位置"] = key
            else:
                part.labels[name+"半径"] = part.labels[name+"R"] = key
            row[j] = "="+key
    part.doc["features"]["回转剖面"] = [part.add("revolve",points=points,**frame)]
    if numeric:
        import flange96
        flange96.build(part,numeric,clauses[1:])


def validate(spec,doc=None):
    from freeform import _section
    from profile87_outline import loop
    ops = spec["operations"]
    require(ops and ops[0].get("kind")=="revolve" and not ops[0].get("drive"),
            "回转剖面只接受单个设计回转工序")
    rows = ops[0]["points"]
    require(3<=len(rows)<=128 and rows[-1][:2]!=rows[0][:2],
            "回转剖面需要 3 至 128 个不同顶点，首末顶点不能重合")
    edges = loop(_section(rows,True))
    if len(ops)>1:
        import flange96
        flange96.validate(ops,doc,edges=edges)


def prepare(words,before):
    """Split only exact coordinate pairs; absolute outer diameters are checked separately."""
    import design_cn as cn
    from profile_edit88 import prepare as protect
    clauses = cn.clauses(protect(words))
    result,outer,paired = [],set(),{}
    for clause in clauses:
        s = re.sub(r"回转剖面(?=顶点|经点)","剖面",clause)
        if len(before["operations"])>1:
            s = re.sub(r"端面孔(?=[1-9]\d*)","孔",s)
        if "边" in s:
            from meridian93 import expand
            ends=expand(s,before["operations"][0]["points"],paired)
            if ends:
                result.extend(ends)
                continue
        pair = re.fullmatch(rf"(.*?剖面(?:顶点|经点)[1-9]\d{{0,2}})(?:的)?(?:位置)?"
                            rf"(?:移动到|移到|移至|改到|改为|设为|放到)"
                            rf"\(([+-]?{cn._NUM}):([+-]?{cn._NUM})\)(?:mm|毫米)?",s)
        if pair:
            result.extend([pair[1]+"Z改为"+pair[2],pair[1]+"半径改为"+pair[3]])
            continue
        diameter = re.fullmatch(rf"(.*?剖面顶点([1-9]\d{{0,2}}))的?外径(?:改到|改为|改成|设为|=)"
                                rf"[ØφΦDd]?({cn._NUM})(?:mm|毫米)?",s)
        if diameter:
            outer.add(int(diameter[2]))
            s = diameter[1]+"半径改为"+format(Decimal(diameter[3])/2,"f")
        result.append(s)
    return "，".join(result),outer,paired


def check_outer(spec, indices):
    """A local outer diameter must stay outer at the addressed axial station."""
    from profile87_outline import Edge, EPS, _candidates, loop
    rows = spec["operations"][0]["points"]
    edges = loop(rows)
    for index in indices:
        z,r = rows[index-1][:2]
        line = Edge(complex(z,0),complex(z,1))
        require(r>0 and not any(p.imag>r+EPS and abs(p.real-z)<EPS and e.has(p)
                for e in edges for p in _candidates(line,e)),
                f"剖面顶点{index} 改前改后都须位于该 Z 的最外缘，请核对点号或用半径")


def dimensions(rows):
    from profile87_outline import loop
    points = [complex(*row[:2]) for row in rows]
    for edge in loop(rows):
        if edge.center is not None:
            for direction in (-1,1,1j):
                p = edge.center+direction*edge.r
                if edge.has(p):
                    points.append(p)
    lo,hi = min(p.real for p in points),max(p.real for p in points)
    od = 2*max(p.imag for p in points)
    arcs = sum(len(p)==4 for p in rows)
    return f"回转剖面 {len(rows)}边含{arcs}弧，Z{lo:.12g}～{hi:.12g}，最大外径Ø{od:.12g} mm"


def summary(spec, generation, focus):
    from point90 import point_list
    rows,name = spec["operations"][0]["points"],spec["name"]
    extra = ""
    if len(spec["operations"])>1:
        import flange96
        if focus and (text:=flange96.summary(spec,focus)):
            return text
        extra = "，"+flange96.note(spec)+"，查孔1"
    if not focus or focus in ("结构","回转剖面","剖面","轮廓"):
        query = "查剖面边 / 查剖面顶点"+(" / 查剖面经点" if any(len(p)==4 for p in rows) else "")
        return f"{name} 第{generation}轮设计  "+dimensions(rows)+frame_note(spec["operations"][0])+"，"+query+" (Z,半径)"+extra
    if "边" in focus:
        from meridian93 import describe
        label = describe(rows,focus)
        if label:
            return f"{name} 剖面 mm "+label
    match = re.fullmatch(r"(?:回转)?剖面(顶点|经点)([1-9]\d{0,2})?",focus)
    if not match:
        return None
    return f"{name} 剖面 (Z,半径) mm "+point_list(rows,"回转剖面",*match.groups())
