"""Independent axial holes tied to two specific straight ends of one meridian."""
import math
import re
import unicodedata

from assembly import require
from features import mm, vector
from flange_math96 import basis, stations
from profile87 import NUM, POINT, _coords


_HOLE = re.compile(rf"端面孔[Zz]({NUM})(?:到|至)[Zz]?({NUM})({POINT})(?:[DdØφΦ⌀]|直径)({NUM})(?:毫米|[Mm]{{2}})?")
_LIMIT = 64


def _frame(base):
    require(("origin" in base)==("axis" in base),"回转基准须同时给出原点和轴向")
    origin = vector(base.get("origin",[0,0,0]))
    axis = vector(base.get("axis",[0,0,1]))
    require(abs(math.hypot(*axis)-1.)<1e-10,"回转基准应为单位轴向")
    u,_ = basis(axis)
    return origin,axis,u


def _ends(i,j):
    # Store the actual edge starts, not just two possibly repeated Z values.
    return [[0,"points",k,0] for k in (i,j)]


def build(part, rows, clauses):
    require(1<=len(clauses)<=_LIMIT,"单个回转件最多 64 个独立端面孔")
    holes = []
    intervals = []
    for k,line in enumerate(clauses,1):
        m = _HOLE.fullmatch(unicodedata.normalize("NFKC",line).replace("−","-"))
        require(m,f"第{k}项请给端面孔及两端 Z，如 端面孔Z0到12(15,0)D5")
        intervals.append((float(m[1]),float(m[2])))
        holes.append(dict(center=_coords(m[3]),d=float(m[4])))
    start,end,i,j = stations(rows,holes)
    require(all(span==(start,end) for span in intervals),
            f"各孔须给出同一对完整端面，从 Z{start:.12g} 到 Z{end:.12g}")
    base = part.ops[0]
    o,n,u = _frame(base)
    low,high = f"turnV{i+1}Z",f"turnV{j+1}Z"
    # Extend 1 mm beyond each end. The entire radial band has only these two faces.
    part.formulas["endLength"] = f"{high}-{low}+2"
    for coord,p,d in zip("XYZ",o,n):
        part.formulas["endO"+coord] = f"{p!r}+({d!r})*({low}-1)"
    paths = _ends(i,j)
    for k,hole in enumerate(holes,1):
        key = f"bore{k}"
        part.bind(key,f"通孔{k}直径",hole["d"])
        part.labels[f"孔{k}直径"] = key
        paths.append(part.add("plane_holes",origin=["=endOX","=endOY","=endOZ"],normal=n,
                              x_axis=u,length="=endLength",d="="+key,centers=[hole["center"]]))
    if len(holes)==1:
        part.labels.update(孔径="bore1",通孔直径="bore1")
    part.doc["features"]["端面孔"] = paths
    from profile_edit88 import finish
    finish(part)


def validate(ops, doc=None, *, edges=None):
    """Check every resolved edit, including one that would jump to a different flange."""
    base,*cuts = ops
    require(1<=len(cuts)<=_LIMIT and not base.get("cut"), "端面孔需要一个回转基体")
    holes = []
    for op in cuts:
        require(isinstance(op,dict) and op.get("kind")=="plane_holes" and op.get("cut",True) is True
                and isinstance(op.get("centers"),list) and len(op["centers"])==1
                and {"origin","length","x_axis","normal","d"}<=op.keys() and "counterbore" not in op,
                "回转剖面后只支持独立端面通孔")
        holes.append(dict(center=op["centers"][0],d=op["d"]))
    start,end,i,j = stations(base["points"],holes,edges=edges)
    if doc is not None:
        require(doc["features"].get("端面孔")==_ends(i,j)+[[k] for k in range(1,len(ops))],
                "端面孔不能改到另一层，请保留原来的两条端面边")
    o,n,u = _frame(base)
    first = [p+d*(start-1) for p,d in zip(o,n)]
    for op in cuts:
        require(vector(op["normal"])==n and math.dist(vector(op["x_axis"]),u)<1e-12
                and math.dist(vector(op["origin"]),first)<1e-9 and abs(mm(op["length"])-(end-start+2))<1e-9,
                "孔位或贯穿长度与回转端面不符，请核对两端位置")


def packed(steps, ops):
    """Coalesce adjacent equal cuts only after proving the same full radial clearance."""
    if not (len(steps)==len(ops) and 3<=len(ops)<=_LIMIT+1 and not steps[0]["cut"]
            and all(s["kind"]==10 and s["cut"] and len(s["points"])==2 for s in steps[1:])):
        return steps
    try:
        validate(ops)
    except (ValueError,KeyError,TypeError,IndexError):
        # A generic low-level job may intentionally make partial or oblique cuts.
        return steps
    out = [steps[0]]
    for s in steps[1:]:
        prev = out[-1]
        if (prev["kind"]==10 and prev["args"]==s["args"] and prev["points"][0]==s["points"][0]
                and all(math.dist(p,s["points"][1])>2*s["args"][7]+.001 for p in prev["points"][1:])):
            prev["points"].append(s["points"][1])
            prev["source_end"] = s["source_index"]
        else:
            out.append(dict(s,points=list(s["points"])))
    return out


def note(spec):
    base,*cuts = spec["operations"]
    if not cuts:
        return ""
    o,n,_ = _frame(base)
    first = cuts[0]
    z = 1+math.fsum((p-a)*b for p,a,b in zip(first["origin"],o,n))
    a,b = round(z,6) or 0,round(z+first["length"]-2,6) or 0
    return f"端面孔{len(cuts)}个 Z{a:.12g}～{b:.12g}"


def summary(spec, focus):
    if focus in ("孔阵","孔阵列","分布圆","PCD"):
        from flange_circle96 import describe
        return describe(spec)
    m = re.fullmatch(r"(?:通|端面)?孔([1-9][0-9]?)?",focus)
    if not m and focus not in ("孔位","孔组"):
        return None
    cuts = spec["operations"][1:]
    index = int(m[1]) if m and m[1] else None
    require(index is None or index<=len(cuts),f"仅有 {len(cuts)} 个端面孔")
    fields = []
    for k,op in enumerate(cuts,1):
        if index and index!=k:
            continue
        x,y = op["centers"][0]
        fields.append(f"孔{k}({x:.12g},{y:.12g})D{op['d']:.12g}")
        if not index and len(fields)==6 and len(cuts)>6:
            fields.append("…可查孔号")
            break
    return spec["name"]+" "+note(spec)+"，局部(U,V) mm "+"、".join(fields)
