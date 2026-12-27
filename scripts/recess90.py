"""Fixed inner UV loops, cut either through the plate or from its positive face."""
import math

from assembly import require


def add_inner(part, frame, points, number=None, depth=None):
    """Add one ordered line/arc loop. Number each role separately in source order."""
    require(part.ops and part.ops[0]["kind"]=="plane_extrude" and "profileT" in part.params,
            "请先指定有厚度的外轮廓")
    base = part.ops[0]
    require(all(frame.get(k)==base[k] for k in ("normal","x_axis")) and
            frame.get("origin",base["origin"])==base["origin"],"内轮廓须使用外轮廓的局部平面")
    require(isinstance(points,list) and 3<=len(points)<=128, "请给单个闭合内轮廓，最多128边")
    cuts = part.ops[1:]
    require(sum(len(op["centers"]) if op["kind"]=="plane_holes" else 1 for op in cuts)<64,
            "一个轮廓最多64处孔、槽、窗和腔")
    tag = "window" if depth is None else "pocket"
    index = 1+sum(op.get("profile_cut")==tag for op in cuts)
    require(number is None or type(number) is int and number==index,"窗、腔应各自从1起按顺序编号")
    origin,n = base["origin"],base["normal"]
    if depth is None:
        name = f"窗{index}"
        start = [p-d for p,d in zip(origin,n)]
        travel = "=profileT+2"
    else:
        name = f"腔{index}"
        key = f"pocket{index}D"
        require(type(depth) in (int,float) and math.isfinite(depth) and 0<depth<part.params["profileT"],
                name+"深度须大于0且小于板厚，贯通请用开窗")
        part.bind(key,name+"深度",depth)
        if len(points)==4 and all(len(row)==4 for row in points):
            from pocket_circle97 import attach
            attach(part.doc,index,points)
        part.labels.update({name+"深":key,"凹"+name+"深度":key,"凹"+name+"深":key})
        for alias in ("腔深","凹腔深","腔深度","凹腔深度"):
            if index==1:
                part.labels[alias] = key
            else:
                part.labels.pop(alias,None)
        part.checks[name+"深度须小于板厚"] = f"0 < {key} < profileT"
        # The floor follows the positive face. Only overshoot the top by 1 mm.
        start = [f"={p!r}+({d!r})*(profileT-{key})" for p,d in zip(origin,n)]
        travel = f"={key}+1"
    pos = len(part.ops)
    part.add("plane_extrude",origin=start,normal=n,x_axis=base["x_axis"],length=travel,
             points=points,cut=True,profile_cut=tag)
    routes = [[pos,"points"]]
    if depth is not None:
        routes.append([pos,"length"])
    part.doc["features"][name] = routes


def counts(cuts):
    windows = sum(op.get("profile_cut")=="window" for op in cuts)
    pockets = sum(op.get("profile_cut")=="pocket" for op in cuts)
    return f"{windows}窗{pockets}腔" if windows or pockets else ""


def describe(op, number, fmt):
    points = op["points"]
    x,y = points[0][:2]
    arcs = sum(len(p)==4 for p in points)
    if op["profile_cut"]=="window":
        name,extent = "窗","贯通"
    else:
        name,extent = "腔","深"+fmt(op["length"]-1)
        if arcs==len(points)==4:
            from pocket_circle97 import circle
            matched = circle(points)
            if matched:
                z,d = matched
                return f"腔{number} 圆心({fmt(z.real)},{fmt(z.imag)}) 直径{fmt(d)} {extent}"
    return f"{name}{number} 起点({fmt(x)},{fmt(y)}) {len(points)}边含{arcs}弧 {extent}"
