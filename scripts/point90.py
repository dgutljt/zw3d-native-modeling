"""Local UV vertices and arc through-points. Bind only the addressed points."""
from copy import deepcopy
import re
import unicodedata

from assembly import require


_LOOP = r"(?:轮廓|[窗腔][1-9][0-9]?)"
_KIND = r"(?:顶点|经点)"
_INDEX = r"[1-9][0-9]{0,2}"
TARGET = _LOOP + _KIND + _INDEX
_POINT = re.compile(rf"({_LOOP})({_KIND})({_INDEX})")
FOCUS = rf"(?:孔阵列?|分布圆|PCD|外轮廓{_KIND}(?:{_INDEX})?|(?:回转)?剖面边(?:{_INDEX})?|(?:{_LOOP}|(?:回转)?剖面){_KIND}(?:{_INDEX})?|(?:(?:通)?(?:孔组?|槽)|端面孔|开?窗|凹?腔)[1-9]?[0-9]?)"
KEY = r"(?:vtx|via)[0-9]+_[0-9]+[UV]"


def can_edit(op):
    """Pass an operation from the *unresolved* design. Keep driven shapes intact."""
    if op.get("kind") != "plane_extrude" or (op.get("cut") and
            op.get("profile_cut") not in ("window", "pocket")):
        return False
    rows = op.get("points", [])
    arcs = sum(len(p)==4 for p in rows)
    # A DXF circle or an automatically split two-edge profile has synthetic points.
    if not 3 <= len(rows) <= 128 or arcs == len(rows) or len(rows)==3 and arcs>=2:
        return False
    return all(len(p) in (2,4) and all(type(v) in (float,int) or
               isinstance(v,str) and re.fullmatch("="+KEY,v) for v in p) for p in rows)


def _operation(ops, name):
    if name == "轮廓":
        return 0
    tag = "window" if name[0]=="窗" else "pocket"
    indices = [i for i,op in enumerate(ops) if op.get("profile_cut")==tag]
    index = int(name[1:])
    require(index<=len(indices),"未找到 "+name+"，窗和腔各自从 1 编号")
    return indices[index-1]


def _check(rows, index, via):
    require(index<=len(rows),f"只有 {len(rows)} 个顶点，首点编号为 1")
    require(not via or len(rows[index-1])==4,
            f"第 {index} 段是直线，经点请按弧的起始顶点编号")


def bind(doc, words):
    """Upgrade an old literal profile in memory, without modifying the source."""
    require(len(words)<=512,"请用不超过 512 字的改型要求")
    line = re.sub(r"\s+", "", unicodedata.normalize("NFKC",words))
    hits = {m[0]:m for m in _POINT.finditer(line)}
    if not hits:
        return doc
    new = deepcopy(doc)
    ops, values, labels = new["model"]["operations"], new["parameters"], new["labels"]
    for name,m in hits.items():
        i = _operation(ops,m[1])
        require(can_edit(ops[i]),m[1]+"含关联公式、全弧或自动分段，请修改原有尺寸或重画该轮廓")
        rows, index, via = ops[i]["points"], int(m[3]), m[2]=="经点"
        _check(rows,index,via)
        row = rows[index-1]
        for j,axis in enumerate("UV",2 if via else 0):
            key = ("via" if via else "vtx")+f"{i}_{index}{axis}"
            label = name+axis
            if row[j] == "="+key:
                require(labels.get(label)==key and key in values, "点坐标绑定不完整 "+label)
                continue
            require(type(row[j]) in (float,int) and key not in values and
                    key not in new.get("formulas",{}) and label not in labels and name+"中心"+axis not in labels,
                    "点坐标已有其他关联 "+label)
            values[key],row[j] = row[j],"="+key
            labels[label] = labels[name+"中心"+axis] = key
    require(len(values)+len(new.get("formulas",{}))<=1024,"设计参数已满，请精简轮廓")
    return new


def check_closure(spec, changes):
    # The lower-level sketch format tolerates an explicit closing copy of the
    # first vertex. Moving an existing vertex there must not erase an edge.
    indices = {int(k[3:k.index("_")]) for k in changes if k.startswith("vtx") and re.fullmatch(KEY,k)}
    for i,op in enumerate(spec["operations"]):
        if i in indices and op.get("points"):
            rows = op["points"]
            require(rows[-1][:2]!=rows[0][:2],"首末顶点不能重合，轮廓会自动闭合")


def summary(doc, spec, focus):
    """The same numbering is used for an original profile and every revision."""
    m = re.fullmatch(rf"({_LOOP})({_KIND})({_INDEX})?",focus)
    require(m,"请指定轮廓、窗号或腔号，例如 窗1顶点2、腔1经点3")
    ops = spec["operations"]
    i = _operation(ops,m[1])
    rows = ops[i]["points"]
    note = "" if can_edit(doc["model"]["operations"][i]) else "（仅供查询）"
    return f"{spec['name']} {m[1]}{note} 局部UV mm "+point_list(rows,*m.groups())


def point_list(rows, name, kind, number):
    """Coordinates for both flat loops and meridians. Arc numbers match start vertices."""
    via = kind=="经点"
    index = int(number) if number else None
    if index:
        _check(rows,index,via)
    points = []
    for i,p in enumerate(rows,1):
        if index and i!=index or via and len(p)!=4:
            continue
        u,v = p[2:] if via else p[:2]
        arc = "起弧" if not via and len(p)==4 else ""
        points.append(f"{kind}{i}({u:.12g},{v:.12g})"+arc)
    require(points,name+"没有圆弧经点")
    more = f" …共{len(points)}处，请按号查" if len(points)>6 else ""
    return "、".join(points[:6])+more
