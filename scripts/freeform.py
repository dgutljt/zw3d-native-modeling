"""Lower a closed section or a group of equal-depth holes to one native step."""
import math
import features as ft


def _arc(p, q, revolved, index):
    # Each four-value vertex owns the arc leaving it, including the last edge.
    ax, ay, mx, my = p
    ux, uy = mx-ax, my-ay
    vx, vy = q[0]-ax, q[1]-ay
    cross = ux*vy-uy*vx
    ft.need(abs(cross) > 1e-10*math.hypot(ux, uy)*math.hypot(vx, vy),
            f"第 {index} 条圆弧的起点、过点和终点须为三个不共线的点")
    if not revolved:
        return
    # Nonnegative endpoints alone cannot exclude a circular arc across the axis.
    a, b = ux*ux+uy*uy, vx*vx+vy*vy
    dx = (a*vy-b*uy)/(2*cross)
    dy = (ux*b-vx*a)/(2*cross)
    if ay+dy-math.hypot(dx, dy) < -1e-8:
        angle = math.atan2(-dy, -dx)
        sign = 1 if cross > 0 else -1
        low = (sign*(-math.pi/2-angle)) % math.tau
        end = (sign*(math.atan2(vy-dy, vx-dx)-angle)) % math.tau
        ft.need(low > end, f"第 {index} 条圆弧跨越了回转轴")


def _section(raw, revolved):
    ft.need(isinstance(raw, list) and 3 <= len(raw) <= 1025, "剖面需要 3 至 1024 个顶点")
    points = []
    for i, item in enumerate(raw, 1):
        ft.need(isinstance(item, list) and len(item) in (2, 4),
                f"剖面第 {i} 点需给两个坐标，圆弧另给两个过点坐标")
        p = ft.vector(item, len(item))
        ft.need(not revolved or min(p[1::2]) >= 0, f"第 {i} 点的回转半径不可为负")
        points.append(p)
    if points[-1] == points[0][:2]:
        points.pop()
    ft.need(3 <= len(points) <= 1024, "剖面需要 3 至 1024 个顶点")
    ft.need(len({(p[0], p[1]) for p in points}) == len(points), "剖面有重复顶点")
    edges = list(zip(points, points[1:]+points[:1]))
    for i, (p, q) in enumerate(edges, 1):
        ft.need(math.dist(p[:2], q[:2]) > 1e-7, f"剖面第 {i} 条边过短")
        if len(p) == 4:
            _arc(p, q, revolved, i)
    if all(len(p) == 2 for p in points):
        ft.need(abs(math.fsum(p[0]*q[1]-p[1]*q[0] for p, q in edges)) > 1e-10,
                "剖面面积为零，请按轮廓顺序给点")
    return points


def expand(op, append):
    """Called from features.plan, retaining its source index and material rules."""
    kind = op["kind"]
    fields = {"revolve": {"points"}, "extrude": {"points", "z", "length"},
              "hole_group": {"centers", "d", "z", "length"}}
    ft.need(kind in fields, "未知剖面工序")
    required = fields[kind] | {"kind"}
    placed = kind=="revolve" and ("origin" in op or "axis" in op)
    if placed:
        ft.need("origin" in op and "axis" in op,"原位回转必须同时给出 origin 和 axis")
        required.update(("origin","axis"))
    ft.need(required <= op.keys() <= required | {"cut"},
            f"{kind} 需提供 " + "、".join(sorted(fields[kind])))
    cut = op.get("cut", kind == "hole_group")
    ft.need(type(cut) is bool, "cut 须为布尔值")
    if kind == "revolve":
        pose = []
        if placed:
            origin,axis = ft.vector(op["origin"]),ft.vector(op["axis"])
            length = math.hypot(*axis)
            ft.need(abs(length-1.)<=1.e-8,"回转轴 axis 必须是单位方向向量")
            pose = origin+[x/length for x in axis]
        append(5, pose, cut, _section(op["points"], True))
        return
    z, h = ft.mm(op["z"]), ft.mm(op["length"], True)
    if kind == "extrude":
        append(6, [z, h], cut, _section(op["points"], False))
        return
    ft.need(cut, "孔组必须去料")
    d = ft.mm(op["d"], True)
    raw = op["centers"]
    ft.need(isinstance(raw, list) and 1 <= len(raw) <= 512, "同面孔组需要 1 至 512 对中心坐标")
    centers = []
    for i, value in enumerate(raw, 1):
        center = ft.vector(value, 2)
        ft.need(all(math.dist(center, p) > d+1e-7 for p in centers),
                f"第 {i} 个孔与前面的孔重合、相交或相切，请分开切削")
        centers.append(center)
    append(7, [z, h, d/2], True, centers)
