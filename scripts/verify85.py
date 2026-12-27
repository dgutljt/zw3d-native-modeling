"""Independent checks of the saved, reopened solid for --append."""
import math

from assembly import require
from edit import _sample
from select84_geometry import EPS, closed_edges, near, same_axis


def _one(items, message):
    require(len(items) == 1, message)
    return items[0]


def _linked(a, b):
    return not set(a["adj"]).isdisjoint(b["ids"])


def _planes(items, k, sign, at):
    return [a for a in items if a["kind"] == "plane" and a["axis"] == k
            and a["sign"] == sign and near(a["p"][k], at)]


def _round_wall(items, op, at):
    k, sign, boss = op["axis"], op["sign"], op["kind"] == 2
    start = k + (3 if (sign > 0) != boss else 0)
    walls = [a for a in items if a["kind"] == ("shaft" if boss else "hole")
             and a["complete"] and same_axis(a, op) and near(a["d"], op["width"], .0001)
             and near(a["box"][start], at)]
    if not walls and not boss and op["through"] and any(
            a["kind"] == "hole" and not a["complete"] and same_axis(a, op)
            and near(a["d"], op["width"], .0001) and near(a["box"][start], at)
            for a in items):
        p = ",".join(f"{v:.7g}" for v in op["p"])
        raise ValueError(f"通孔 ({p}) Ø{op['width']:g} 圆柱壁不完整，请核对出口处的斜面或台阶")
    a = _one(walls, "圆柱壁的方向、直径、入口或完整性不符")
    return a, a["box"][2*k+3-start]


def _round(op, old, items):
    k, s, c = op["axis"], op["sign"], op["chamfer"]
    at = op["p"][k]
    boss, finish = op["kind"] == 2, op["kind"] == 6
    wall, end = _round_wall(items, op, at - s*c)
    depth = (end - at)*s*(1 if boss else -1)
    require(depth > c, "实测圆柱深度无效")
    entry = _planes(items, k, s, at)
    r = wall["d"] / 2
    measure = dict(diameter_mm=wall["d"], depth_mm=depth, end_mm=end)
    if c:
        # The cylinder must now end at C, with a conical transition to the
        # original plane. Split conical patches may share the same support.
        cones = [a for a in items if a["kind"] == "cone" and same_axis(a, op)
                 and _linked(a, wall) and any(_linked(a, plane) for plane in entry)]
        require(cones and all(any(i in a["adj"] for a in cones) for i in wall["ids"]),
                "未找到连接孔壁与指定端面的完整倒角")
        actual = math.fsum(a["area"] for a in cones)
        expected = math.pi * (2*r+c) * math.sqrt(2) * c
        require(math.isclose(actual, expected, rel_tol=.002, abs_tol=1.e-5),
                "孔口圆锥面积与等距倒角不符")
        measure.update(chamfer_mm=abs(at-wall["box"][k+(3 if s>0 else 0)]),
                       cone_area_mm2=actual)
        if "csk90" in op:
            rims = [e for e in items if e["kind"] == "circle" and same_axis(e,op)
                    and near(e["p"][k],at) and near(e["d"],op["csk90"],.0001)
                    and any(_linked(e,a) for a in cones) and any(_linked(e,f) for f in entry)]
            require(rims and all(any(_linked(e,a) for e in rims) for a in cones), "沉头大径或入口边界不符")
            angle = 2*math.degrees(math.atan2(rims[0]["d"]*.5-r,measure["chamfer_mm"]))
            require(near(angle,90.,.01), "沉头夹角回读不符")
            measure.update(countersink_diameter_mm=rims[0]["d"],included_angle_deg=angle)
    else:
        require(any(_linked(wall, a) for a in entry), "圆柱壁未与选定平面相接")
    if finish:
        prior, previous_end = _round_wall(old, op, at)
        require(near(end, previous_end), "倒角改变了孔的另一端")
        measure["prior_ids"] = prior["ids"]
    else:
        require(op["through"] or near(depth, op["depth"]), "实际孔深或凸台高度不符")
        target = _planes(items, k, -s if op["through"] else s, end)
        require(any(_linked(wall, a) for a in target), "孔底、出口或凸台顶面与要求不符")
    # A 45-degree chamfer removes only the annulus outside the original bore.
    volume = math.pi*c*c*(r + c/3)
    if not finish:
        volume += math.pi*r*r*depth
    return wall, measure, volume


def _counterbore(op, items):
    """Bind both axial walls to the same annular shoulder, then find the exit."""
    k, s = op["axis"], op["sign"]
    at = op["p"][k]
    outer, shelf = _round_wall(items, dict(op, width=op["length"], through=0), at)
    depth = (at-shelf)*s
    require(depth > EPS and near(depth, op["depth"]), "沉孔实测深度与要求不符")
    bore, end = _round_wall(items, op, shelf)
    total = (at-end)*s
    require(total > depth+EPS and outer["d"] > bore["d"]+2*EPS,
            "沉孔没有留出通孔直壁或两段直径异常")
    require(any(_linked(outer, f) for f in _planes(items,k,s,at))
            and any(_linked(bore,f) for f in _planes(items,k,-s,end)), "沉孔入口或通孔出口不完整")
    ledge = _one([f for f in _planes(items,k,s,shelf) if _linked(outer,f) and _linked(bore,f)],
                 "沉孔两段孔壁缺少同一平底台阶")
    annulus = math.pi*(outer["d"]**2-bore["d"]**2)/4
    require(math.isclose(ledge["area"],annulus,rel_tol=.001,abs_tol=1.e-5), "沉孔台阶面积不符")
    volume = math.pi*bore["d"]**2*total/4+annulus*depth
    return bore, dict(diameter_mm=bore["d"], depth_mm=total, end_mm=end, shelf_mm=shelf,
                      counterbore_diameter_mm=outer["d"], counterbore_depth_mm=depth,
                      shoulder_area_mm2=ledge["area"]), volume


def _sides(op, items):
    """Recover the two long sides from the trim lines on the entry plane."""
    k, s, p = op["axis"], op["sign"], op["p"]
    i, j = (k+1)%3, (k+2)%3
    angle = math.radians(op["angle"])
    u, v = math.cos(angle), math.sin(angle)
    w = op["width"]
    slot = op["kind"] == 5
    length = op["length"] - (w if slot else 0)
    entry = _planes(items, k, s, p[k])
    edges = [a for a in items if a["kind"] == "line" and near(a["p"][k], p[k])
             and near(a["box"][k], a["box"][k+3])
             and any(_linked(a, f) for f in entry)]
    sides = []
    for side in (-1, 1):
        x, y = p[i] - side*v*w/2, p[j] + side*u*w/2
        line = _one([e for e in edges if near(e["p"][i], x) and near(e["p"][j], y)
                     and near(e["box"][i+3]-e["box"][i], abs(length*u))
                     and near(e["box"][j+3]-e["box"][j], abs(length*v))],
                    "新轮廓的长边、宽度、中心或方向不符")
        side_face = _one([a for a in items if a["kind"] == "plane" and a["axis"] != k
                          and _linked(line, a)], "找不到与新轮廓相接的侧壁")
        sides.append(side_face)
        if slot:
            x, y = p[i] + side*u*length/2, p[j] + side*v*length/2
            ends = [a for a in items if a["kind"] == "hole" and a["axis"] == k
                    and near(a["p"][i], x) and near(a["p"][j], y)
                    and near(a["d"], w) and not a["complete"]
                    and any(_linked(a, f) for f in entry)]
            require(ends, "长圆槽的端部圆弧不符")
    return sides


def _prism(op, items):
    k, s = op["axis"], op["sign"]
    at = op["p"][k]
    boss = op["kind"] == 3
    sides = _sides(op, items)
    direction = s if boss else -s
    end = sides[0]["box"][k+(3 if direction > 0 else 0)]
    depth = (end-at)*direction
    require(depth > EPS and (op["through"] or near(depth, op["depth"])),
            "实测拉伸长度不符")
    target = _planes(items, k, -s if op["through"] else s, end)
    plane = _one([a for a in target if all(_linked(f,a) for f in sides)], "缺少拉伸端面或贯通出口")
    w, length = op["width"], op["length"]
    area = w*length if op["kind"] != 5 else (length-w)*w + math.pi*w*w/4
    if not op["through"]:
        require(math.isclose(plane["area"], area, rel_tol=.001, abs_tol=1.e-5),
                "拉伸端面面积与完整轮廓不符")
    return (sides[0] if op["through"] else plane,
            dict(depth_mm=depth, end_mm=end, side_ids=[a["ids"] for a in sides]), area*depth)


def _edge_finish(op, items):
    """Locate the new 45-degree face by both its trim lines, even after mitring."""
    k, s, p, c = op["axis"], op["sign"], op["p"], op["chamfer"]
    i, j = (k+1)%3, (k+2)%3
    u, v = math.cos(math.radians(op["angle"])), math.sin(math.radians(op["angle"]))
    candidates = []
    for face in items:
        if face["kind"] != "plane" or face["axis"] != -1:
            continue
        n = face["n"]
        if not near(n[k]*s, math.sqrt(.5), 1.e-5) or abs(u*n[i]+v*n[j]) > 1.e-5:
            continue
        offsets = []
        for e in items:
            if e["kind"] != "line" or not _linked(e, face) or not near(e["box"][k],e["box"][k+3]):
                continue
            dx, dy = e["p"][i]-p[i], e["p"][j]-p[j]
            if abs(u*dx+v*dy) > op["length"]/2 + EPS:
                continue
            if not near((p[k]-e["p"][k])*s, 0) and not near((p[k]-e["p"][k])*s, c):
                continue
            # A convex edge retreats along the normals of both old planes.
            if near(-math.sqrt(2)*(dx*n[i]+dy*n[j]) + s*(p[k]-e["p"][k]), c):
                offsets.append(s*(p[k]-e["p"][k]))
        if offsets and near(min(offsets), 0) and near(max(offsets), c):
            candidates.append((face, max(offsets)))
    face, setback = _one(candidates, "未找到与指定直边、方向和退距匹配的 45° 倒角")
    # At mitres, triangular cutting volumes overlap. Use measured setbacks
    # and both trim locations for acceptance, not an untrimmed volume sum.
    return face, dict(chamfer_mm=setback, bevel_area_mm2=face["area"]), 0.


def _fillet(op, items):
    """Match a quarter cylinder and the two planes tangent to its trims."""
    k, s, p, r = op["axis"], op["sign"], op["p"], op["width"]
    t = (k + (1 if op["angle"] == 0 else 2)) % 3
    side, length = 3-k-t, op["length"]
    candidates = []
    for w in items:
        if (w["kind"] != "shaft" or w["axis"] != t or w["complete"]
                or not near(w["d"], 2*r, .0001)
                or not near(w["p"][k], p[k]-s*r)
                or not near(abs(p[side]-w["p"][side]), r)):
            continue
        outward = 1 if p[side] > w["p"][side] else -1
        for ax, other, sign in ((k,side,s), (side,k,outward)):
            planes = _planes(items, ax, sign, p[ax])
            tangents = [e for e in items if e["kind"] == "line" and e["axis"] == t
                        and near(e["p"][ax],p[ax]) and near(e["p"][other],w["p"][other])
                        and _linked(e,w) and any(_linked(e,f) for f in planes)
                        and e["box"][t] <= p[t]-length*.5+r+EPS
                        and e["box"][t+3] >= p[t]+length*.5-r-EPS]
            if len(tangents) != 1:
                break
        else:
            scale = math.pi*r*.5
            if (length-2*r)*scale-EPS <= w["area"] <= length*scale+EPS:
                candidates.append(w)
    a = _one(candidates,"未找到与指定直边及两相切平面匹配的圆角，请核对半径与相邻边")
    return a, dict(radius_mm=a["d"]*.5, blend_area_mm2=a["area"]), 0.


def _ring(op, items):
    """A blind annular groove needs two full walls and their common floor."""
    k, s = op["axis"], op["sign"]
    at = op["p"][k]
    entry = _planes(items, k, s, at)
    start, stop = (k+3, k) if s>0 else (k, k+3)
    walls = []
    for kind,key in (("hole","width"), ("shaft","length")):
        wall = _one([a for a in items if a["kind"] == kind and a["complete"]
                     and same_axis(a,op) and near(a["d"],op[key],.0001)
                     and near(a["box"][start],at) and any(_linked(a,f) for f in entry)],
                    "环槽内外壁的直径、轴线或入口不符")
        walls.append(wall)
    outer, inner = walls
    end = outer["box"][stop]
    depth = (at-end)*s
    require(near(depth,op["depth"]) and near(end,inner["box"][stop]), "环槽深度或槽底不符")
    floor = _one([a for a in _planes(items,k,s,end) if all(_linked(w,a) for w in walls)],
                 "环槽未形成完整的公共槽底")
    area = math.pi*(outer["d"]**2-inner["d"]**2)/4
    require(math.isclose(floor["area"], area, rel_tol=.001, abs_tol=1.e-5),
            "环槽底面面积异常，可能与原有结构相交")
    return floor, dict(outer_mm=outer["d"], inner_mm=inner["d"], depth_mm=depth,
                       end_mm=end, axis_center=op["p"], area_mm2=floor["area"]), area*depth


def _check_original(old, items, trimmed):
    # Preserve pre-existing complete cylindrical walls, except the lips
    # deliberately shortened by this operation. Do not compare persistent IDs.
    walls = [a for a in items if a["kind"] in ("hole","shaft") and a["complete"]]
    for a in old:
        if a["kind"] not in ("hole", "shaft") or not a["complete"] or trimmed.intersection(a["ids"]):
            continue
        k = a["axis"]
        require(any(a["kind"] == b["kind"] and near(a["d"], b["d"], .0001)
                    and same_axis(a, b) and near(a["box"][k], b["box"][k])
                    and near(a["box"][k+3], b["box"][k+3]) for b in walls),
                "追加影响了未选的整圆柱壁，请复核孔位或轮廓边界")


def verify(rows, plan, old, new):
    """Verify each goal independently. No partial acceptance or pre-save IDs."""
    before, after = (_sample(rows, phase) for phase in ("before", "after"))
    roots = [r[1:] for r in rows if r[0] == "edit_root"]
    require(len(roots) == 2 and len(roots[0]) == 2 and roots[0][1] and
            roots == [[phase, roots[0][1]] for phase in ("before","after")] and
            before["material"] == after["material"] and
            len(before["bodies"]) == len(after["bodies"]) == 1 and
            len(after["features"]) > len(before["features"]) and
            after["features"][:len(before["features"])] == before["features"],
            "重开后根名、材料、实体数量或特征历史不符")
    closed_edges(new)
    ops = plan["operations"]
    events = [r for r in rows if r[0] == "append85"]
    require(1 <= len(ops) <= 64 and len(events) == len(ops)
            and all(len(r) == 3 and int(r[1]) == i and int(r[2]) > 0
                    for i, r in enumerate(events)), "原生特征记录不完整")
    refs, measures, trimmed, seen = [], [], set(), set()
    extent, expected = list(old["box"]), 0.
    for op, event in zip(ops, events):
        kind, k, sign = op["kind"], op["axis"], op["sign"]
        if plan.get("inclined"):
            from inclined86 import verify_round
            try:
                a, m, vol = verify_round(op, new, extent)
            except ValueError as exc:
                raise ValueError(f"第 {len(measures)+1}/{len(ops)} 处，{exc}") from exc
        elif kind in (1, 2, 6, 10):
            try:
                if kind == 10:
                    a, m, vol = _counterbore(op, new["items"])
                else:
                    a, m, vol = _round(op, old["items"], new["items"])
            except ValueError as exc:
                if len(ops) > 1:
                    raise ValueError(f"第 {len(measures)+1}/{len(ops)} 处，{exc}") from exc
                raise
        elif kind == 7:
            a, m, vol = _edge_finish(op, new["items"])
        elif kind == 8:
            a, m, vol = _ring(op, new["items"])
        elif kind == 9:
            a, m, vol = _fillet(op, new["items"])
        else:
            a, m, vol = _prism(op, new["items"])
        require(not seen.intersection(a["ids"]), "多个目标重开后合为一处")
        seen.update(a["ids"])
        trimmed.update(m.get("prior_ids", []))
        refs.append(a)
        measures.append(dict(m, feature_id=int(event[2]), faces=len(a["ids"])))
        if kind in (2,3):
            expected += vol
            if not plan.get("inclined"):
                end = k + (3 if sign > 0 else 0)
                extent[end] = (max if sign > 0 else min)(extent[end], m["end_mm"])
        else:
            expected -= vol
    require(all(near(x,y) for x,y in zip(extent,new["box"])), "追加后零件包围盒发生意外变化")
    _check_original(old["items"], new["items"], trimmed)
    delta = after["volume_mm3"] - before["volume_mm3"]
    if any(op["kind"] == 9 for op in ops):
        # Intersecting corner cuts overlap. Bound the removed volume using
        # the central portions of the edges and the untrimmed cylinders.
        unit = 1.-math.pi*.25
        low = sum(unit*o["width"]**2*(o["length"]-2*o["width"]) for o in ops)
        high = sum(unit*o["width"]**2*o["length"] for o in ops)
        require(all(o["kind"] == 9 for o in ops) and delta < -1.e-8 and
                low-max(1.e-5,.001*low) <= -delta <= high+max(1.e-5,.001*high),
                "直边圆角体积变化超出修剪余量")
        expected = None
    elif any(op["kind"] == 7 for op in ops):
        require(all(op["kind"] == 7 for op in ops) and delta < -1.e-8, "直边倒角后体积未减少")
        expected = None
    else:
        require(delta*expected > 0 and math.isclose(delta, expected, rel_tol=.001, abs_tol=1.e-4),
                f"重开后体积变化 {delta:.8g} 与计算值 {expected:.8g} mm³ 不符")
    return refs, dict(before=before, after=after, root=roots[0][1], operations=ops,
                      measurements=measures, geometry_references=refs, delta_volume_mm3=delta,
                      expected_delta_mm3=expected, reopened=True, passed=True)
