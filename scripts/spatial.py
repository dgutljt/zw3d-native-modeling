"""Place profiles on local frames and select current B-rep edges by geometry or picks."""
import math

import features as ft
import freeform


def _direction(raw):
    values = ft.vector(raw)
    norm = math.hypot(*values)
    ft.need(norm > 1e-9, "方向向量不能为零")
    return [v/norm for v in values]


def frame(op):
    """Return the origin, local X and local Z. Y is Z cross X."""
    origin = ft.vector(op["origin"])
    n = _direction(op["normal"])
    x = _direction(op["x_axis"])
    dot = math.fsum(a*b for a,b in zip(x,n))
    ft.need(abs(dot) <= 1e-7, "x_axis 须在基准面内，与法线 normal 垂直")
    x = _direction([a-dot*b for a,b in zip(x,n)])
    return origin, x, n


def _selector(spec):
    """Compile geometric intent, without carrying native entity indices across rebuilds."""
    ft.need(isinstance(spec,dict) and spec.get("kind") in ("parallel","rim"),
            "select.kind 需要 parallel 平行直边或 rim 端面圆边")
    if spec["kind"]=="parallel":
        ft.keys(spec,"kind axis length count")
        count=spec["count"]
        ft.need(type(count) is int and 1<=count<=128,"平行直边需明确期望数量 1 至 128")
        length=ft.mm(spec["length"],True)
        ft.need(length>1e-3,"直边长度不足以区分方向")
        return [1,*_direction(spec["axis"]),length,count],[]
    ft.keys(spec,"kind axis center d")
    axis=_direction(spec["axis"])
    center=ft.vector(spec["center"])
    d=ft.mm(spec["d"],True)
    ft.need(d>1e-3,"圆边直径不足以区分位置")
    # Sample four diameters in the oriented end plane. Native code requires one
    # common edge and checks the supporting curve, never the closest loose hit.
    def cross(a,b):
        return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
    ref=[0.,0.,0.]
    ref[min(range(3),key=lambda i:abs(axis[i]))]=1.
    u=_direction(cross(axis,ref))
    v=cross(axis,u)
    samples=[]
    for k in range(8):
        a=k*math.pi/4
        p=[t+d/2*(x*math.cos(a)+y*math.sin(a)) for t,x,y in zip(center,u,v)]
        samples.append([*p,0.])
    return [2,*axis,d,1],samples


def expand(op, append):
    """Pack world-frame parameters into Step.a and one auxiliary CutPoint."""
    kind = op["kind"]
    if kind in ("plane_extrude","plane_holes"):
        holes = kind == "plane_holes"
        if "profile_cut" in op:
            ft.need(not holes and op.get("cut") is True and op["profile_cut"] in ("window","pocket"),
                    "profile_cut 只标识轮廓的开窗或凹腔切削")
            op = {k:v for k,v in op.items() if k!="profile_cut"}
        ft.keys(op, "kind origin normal x_axis length " + ("centers d" if holes else "points"), "cut")
        origin, x, n = frame(op)
        local = {k:v for k,v in op.items() if k not in ("origin","normal","x_axis")}
        local.update(kind="hole_group" if holes else "extrude",z=0)
        def place(_, args, cut, points):
            # x is a 3-vector in a 4-field point. The rest remain local sketch data.
            append(10 if holes else 9, [*origin,*n,args[1],args[2] if holes else 0.],
                   cut, [[*x,0.],*points])
        freeform.expand(local,place)
        return
    ft.need(kind in ("edge_fillet","edge_chamfer"), "未知空间工序")
    ft.keys(op, "kind size", "cut at select")
    ft.need(("select" in op)!=("at" in op),"实体边只选一种定位方式，给 select 或 at")
    cut = op.get("cut",True)
    ft.need(type(cut) is bool, "实体边默认凸边去料，凹边填料请指定 cut:false")
    size = ft.mm(op["size"],True)
    if "select" in op:
        query,points=_selector(op["select"])
        append(11 if kind=="edge_fillet" else 12,[size,*query],cut,points)
        return
    picks = op["at"]
    if isinstance(picks,list) and len(picks)==3 and not isinstance(picks[0],list):
        picks = [picks]
    ft.need(isinstance(picks,list) and 1<=len(picks)<=128, "at 需给 1 至 128 个实体边内部的空间点")
    clean = [ft.vector(p) for p in picks]
    ft.need(len(set(map(tuple,clean)))==len(clean), "实体边取点重复")
    append(11 if kind=="edge_fillet" else 12,[size],cut,[[*p,0.] for p in clean])
