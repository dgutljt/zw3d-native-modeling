"""One numbered through-hole operation with an optional flat counterbore."""
import math

from assembly import require


def bind(part, number, diameter, depth, *, group=None):
    """Attach to a declared hole or group without inserting a new index."""
    bore = f"bore{number}"
    matches = [op for op in part.ops if op["kind"] == "plane_holes" and op["d"] == "="+bore]
    require(len(matches)==1, f"请先定义通孔{number}，再指定沉孔")
    op = matches[0]
    grouped = len(op["centers"]) > 1
    name = ("孔组" if grouped else "孔")+str(number)
    require(group is None or group == grouped, f"请明确写 {name}沉孔D12深4，孔组内所有孔共用沉孔尺寸")
    require("counterbore" not in op, name+" 已定义沉孔")
    d,h = bore+"CbD",bore+"CbH"
    part.bind(d, name+"沉孔直径", diameter)
    part.bind(h, name+"沉孔深度", depth)
    for label in (name,"通"+name):
        for suffix in ("直径","径"):
            part.labels[label+"沉孔"+suffix] = d
        for suffix in ("深度","深"):
            part.labels[label+"沉孔"+suffix] = h
    op["counterbore"] = dict(d="="+d,depth="="+h)


def cuts(base, op):
    """Expand only the existing profile through cutter, on its local workplane."""
    import features as ft
    from spatial import frame
    require(base.get("kind")=="plane_extrude" and not base.get("cut") and
            op.get("kind")=="plane_holes" and op.get("cut",True) is True,
            "沉孔需要原轮廓的贯穿孔")
    pilot = dict(op)
    cb = pilot.pop("counterbore")
    ft.keys(cb,"d depth")
    d,depth = ft.mm(cb["d"],True),ft.mm(cb["depth"],True)
    thickness = ft.mm(base["length"],True)
    require(d>ft.mm(pilot["d"],True),"沉孔直径须大于通孔直径")
    require(depth<thickness,"沉孔深度须小于板厚")
    origin,u,n = frame(base)
    start,x,z = frame(pilot)
    # profile87 cutters travel 1 mm past each face. Reject other geometries
    # instead of inferring a top face from an arbitrary cutter length.
    require(math.dist(u,x)<1e-7 and math.dist(n,z)<1e-7 and
            math.dist(start,[p-v for p,v in zip(origin,n)])<1e-7 and
            abs(ft.mm(pilot["length"],True)-thickness-2)<1e-7,
            "沉孔与通孔须共用原轮廓平面及贯穿方向")
    floor = [p+v*(thickness-depth) for p,v in zip(origin,n)]
    return pilot, dict(pilot,origin=floor,length=depth+1,d=d)
