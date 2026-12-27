"""Measured oblique placement for a blind round bore or a circular pad."""
import math
import re
import struct

from assembly import require
from select84_geometry import EPS, near
from select84_match import DIAM, NUM, SIGNED, XYZ


def _dot(a, b):
    return math.fsum(x*y for x, y in zip(a, b))


def _step(p, d, t):
    return [x+y*t for x, y in zip(p, d)]


def _unit(v):
    length = math.hypot(*v)
    require(length > 1.e-6 and math.isfinite(length), "方向过短或与平面法向平行")
    return [x/length for x in v]


def _axis(text):
    return [(-1 if text.startswith("-") else 1)*int(text[-1] == c) for c in XYZ]


def _vector(text):
    return list(map(float, text.strip("()").split(",")))


def parse_inclined(text, parse):
    """A named rim or an explicit point defines the origin. U fixes rotation."""
    vec = rf"\({SIGNED},{SIGNED},{SIGNED}\)"
    rule = re.fullmatch(
        rf"斜面(?:朝向?([+-][XYZ])|法向(?:量)?({vec}))[,、]?"
        rf"(?:以{DIAM}({NUM})(圆边|孔)为(?:中心|原点)|(?:基点|原点)({vec}))[,、]?"
        r"U沿([+-]?[XYZ])[,、]?(.*)", text)
    require(rule, "斜面请指定朝向、圆边或基点及U方向，如 斜面朝-X 以D30圆边为中心 U沿+Y 局部(20,0) D4盲孔深3")
    toward, normal, rim, anchor, point, ref, phrase = rule.groups()
    req = parse("顶面"+phrase, _inclined=True)
    require(req["kind"] in (1, 2) and not any(req[k] for k in
            ("chamfer", "through", "relative", "prior", "datum", "all")),
            "斜面支持沿法向钻平底盲孔或加圆凸台，请指定具体尺寸")
    require(req["local"] is not None or req["pcd"], "请明确局部坐标或孔圈")
    require(not rim or float(rim) > 2*EPS, "圆边直径太小")
    support = dict(toward=_axis(toward) if toward else None,
                   normal=_unit(_vector(normal)) if normal else None,
                   rim=float(rim) if rim else None, point=_vector(point) if point else None,
                   along=_axis(ref))
    if anchor == "孔":
        support["hole_rim"] = True
    req.update(query={"kind":"plane"}, inclined=support)
    return req


def _supports(spec, items):
    holes = None
    if spec.get("hole_rim"):
        holes = {i for h in items if h["kind"]=="hole" and h["axis"]==-1
                 and near(h["d"],spec["rim"],.0001) for i in h["ids"]}
    for f in items:
        if f["kind"] != "plane" or f["axis"] != -1:
            continue
        n = _unit(f["n"])
        if spec["normal"] and _dot(n, spec["normal"]) < 1.-1.e-7:
            continue
        if spec["toward"] and _dot(n, spec["toward"]) < max(map(abs,n))-1.e-6:
            continue
        if spec["point"]:
            p = spec["point"]
            shift = _dot(_step(f["p"], p, -1.), n)
            if abs(shift) <= EPS:
                yield f, n, _step(p, n, shift)
            continue
        centers = []
        for e in items:
            if (e["kind"] == "circle" and near(e["d"], spec["rim"], .0001)
                    and set(f["ids"]).intersection(e["adj"])
                    and (holes is None or holes.intersection(e["adj"]))
                    and abs(_dot(_step(e["p"], f["p"], -1.), n)) <= EPS
                    and not any(math.dist(e["p"], c) < EPS for c in centers)):
                centers.append(e["p"])
                yield f, n, e["p"]


def resolve_inclined(req, geo, places):
    require(not geo.get("skipped"), "斜面边界扫描不完整，请重新选面")
    spec = req["inclined"]
    matches = list(_supports(spec, geo["items"]))
    require(matches, "未匹配指定朝向和基准的斜面")
    require(len(matches) == 1, "斜面或圆边不唯一，请给出法向与基点")
    face, n, center = matches[0]
    u = _unit(_step(spec["along"], n, -_dot(spec["along"], n)))
    v = [n[1]*u[2]-n[2]*u[1], n[2]*u[0]-n[0]*u[2], n[0]*u[1]-n[1]*u[0]]
    frame = dict(origin=center, normal=n, u=u, v=v)
    ops = []
    projected = [req["width"]*.5*math.sqrt(max(0., 1.-component**2)) for component in n]
    require(req["width"] > .0002 and req["depth"] > .0002, "斜面尺寸太小")
    for index, (x, y, angle) in enumerate(places(req, [], None), 1):
        p = _step(_step(center, u, x), v, y)
        require(all(face["box"][j]+r+EPS < p[j] < face["box"][j+3]-r-EPS
                    for j,r in enumerate(projected)),
                f"第 {index} 处局部({x:g},{y:g}) 的圆形轮廓超出所选斜面")
        if spec["rim"]:
            require(abs(math.hypot(x,y)-spec["rim"]*.5) > req["width"]*.5+EPS,
                    f"第 {index} 处局部({x:g},{y:g}) 与基准圆边相交")
        require(all(math.dist(p, op["p"]) > req["width"]+EPS for op in ops), "斜面阵列间距过小")
        require(abs(angle) <= EPS, "圆形轮廓无需旋转")
        ops.append(dict(kind=req["kind"], axis=-1, sign=1, p=p, length=0.,
                        width=req["width"], depth=req["depth"], angle=0., chamfer=0.,
                        through=0, normal=n, u=u))
    require(1 <= len(ops) <= 64, "请指定 1 至 64 处斜面操作")
    label = "平底盲孔" if req["kind"] == 1 else "圆凸台"
    summary = f"斜面 {label} {len(ops)} 处 Ø{req['width']:g}×{req['depth']:g}"
    return dict(operations=ops, face=face, selected=[face], frame=frame, summary=summary, inclined=True)


def reply_inclined(token, plan):
    """Same packet header. The -1 axis flag adds the outward normal and U."""
    ops = plan["operations"]
    require(re.fullmatch("[a-f0-9]{40}", token) and 1 <= len(ops) <= 64, "会话或追加数量无效")
    packet = bytearray(token.encode("ascii") + struct.pack("<i", len(ops)))
    for o in ops:
        n, u = o["normal"], o["u"]
        values = (o["kind"], o["axis"], o["sign"], *o["p"], o["length"], o["width"],
                  o["depth"], o["angle"], o["chamfer"], o["through"], *n, *u)
        require(len(values) == 18 and all(math.isfinite(x) and abs(x) <= 1.e7 for x in values)
                and o["axis"] == -1 and o["sign"] == 1 and o["kind"] in (1, 2)
                and not any(o[k] for k in ("through", "angle", "length", "chamfer"))
                and min(o["width"], o["depth"]) > .0002 and len(n) == len(u) == 3
                and abs(_dot(n,u)) < 1.e-7 and abs(_dot(n,n)-1.) < 1.e-7
                and abs(_dot(u,u)-1.) < 1.e-7, "斜面追加参数无效")
        packet.extend(struct.pack("<18d", *values))
    return bytes(packet)


def verify_round(op, geo, extent):
    """Measure actual circular trims and both linked planes after reopening."""
    require(not geo.get("skipped"), "斜面回读边界不完整")
    p, n, d, depth = op["p"], op["normal"], op["width"], op["depth"]
    boss = op["kind"] == 2
    end = _step(p, n, depth if boss else -depth)
    faces = geo["items"]
    endpoints = [p, end]
    walls = []
    for a in faces:
        if (a["kind"] != ("shaft" if boss else "hole") or a["axis"] != -1
                or not near(a["d"], d, .0001) or abs(abs(_dot(a["n"], n))-1.) > 1.e-6):
            continue
        radial = _step(a["p"], p, -1.)
        if math.hypot(*_step(radial, n, -_dot(radial,n))) > EPS:
            continue
        if any(e["kind"] == "circle" and set(a["ids"]).intersection(e["adj"])
               and math.dist(e["p"],p) < EPS for e in faces):
            walls.append(a)
    require(walls and math.isclose(math.fsum(w["area"] for w in walls), math.pi*d*depth,
                                   rel_tol=.001, abs_tol=1.e-5), "斜面圆柱壁不完整或深度异常，请核对壁厚和间距")
    ids = {i for wall in walls for i in wall["ids"]}
    centers = []
    for target in endpoints:
        planes = [f for f in faces if f["kind"] == "plane" and _dot(f["n"],n) > 1.-1.e-6
                  and abs(_dot(_step(f["p"],target,-1.),n)) <= EPS]
        rim = [e for e in faces if e["kind"] == "circle" and near(e["d"],d,.0001)
               and math.dist(e["p"], target) < EPS and ids.intersection(e["adj"])
               and any(set(f["ids"]).intersection(e["adj"]) for f in planes)]
        require(rim and all(any(i in e["adj"] for e in rim) for i in ids),
                "斜面入口与端面圆边未接合或中心不符")
        centers.append(rim[0]["p"])
    actual = math.dist(*centers)
    require(near(actual, depth), "斜面法向深度不符")
    if boss:
        for i, x in enumerate(centers[1]):
            r = d*.5*math.sqrt(max(0., 1.-n[i]**2))
            extent[i], extent[i+3] = min(extent[i], x-r), max(extent[i+3], x+r)
    return walls[0], dict(diameter_mm=walls[0]["d"], depth_mm=actual,
                          entry_mm=centers[0], end_mm=centers[1], normal=n), math.pi*d*d*actual/4
