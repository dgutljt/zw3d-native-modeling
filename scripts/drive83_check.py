"""Validate a regenerated disk against its meridian and both trimmed hole walls."""
import math


def volume(values):
    """Analytic volume in mm³, independent of the sketch and CAD measurements."""
    p = values
    t, depth, d = p["plateT"], p["cboreDepth"], p["centerD"]
    annuli = ((p["outerD"]**2 - d**2) * t + (p["hubD"]**2 - d**2) * p["hubH"]
              + (p.get("pilotD", 0)**2 - d**2) * p.get("pilotH", 0))
    cuts = p["holeCount"] * (p["holeD"]**2 * (t-depth) + p["cboreD"]**2 * depth)
    # A 45° chamfer removes pi*c²*(r-c/3) outside or pi*c²*(r+c/3) inside.
    rim, hub, bore = (p.get(key, 0) for key in ("rimC", "hubC", "boreC"))
    chamfers = (rim**2 * (p["outerD"] - 2*rim/3) + hub**2 * (p["hubD"]/2 - hub/3)
                + bore**2 * (d/2 + bore/3))
    return math.pi * ((annuli - cuts)/4 - chamfers)


def _walls(p):
    """Expected (axis X, axis Y, radius, lower Z, upper Z) for each cylinder."""
    t, h, rim = p["plateT"], p.get("pilotH", 0), p.get("rimC", 0)
    top, floor = t + p["hubH"], t - p["cboreDepth"]
    yield "center", (0, 0, p["centerD"]/2, -h, top - p.get("boreC", 0))
    yield "outer", (0, 0, p["outerD"]/2, rim, t - rim)
    yield "hub", (0, 0, p["hubD"]/2, t, top - p.get("hubC", 0))
    if h:
        yield "pilot", (0, 0, p["pilotD"]/2, -h, 0)
    n, radius = int(p["holeCount"]), p["pcd"]/2
    for i in range(n):
        angle = math.radians(p["angleDeg"] + i*360/n)
        x, y = radius * math.cos(angle), radius * math.sin(angle)
        yield f"hole{i+1}", (x, y, p["holeD"]/2, 0, floor)
        yield f"cbore{i+1}", (x, y, p["cboreD"]/2, floor, t)


def verify(rows, stage, values):
    """Check one stage only. A changed pitch circle cannot be verified by mass."""
    def need(ok, message):
        if not ok:
            raise ValueError(f"{stage} {message}")

    def records(kind):
        return [r[2:] for r in rows if len(r) >= 2 and r[0] == kind and r[1] == stage]

    solids, history = records("solid83"), records("feature83")
    need(len(solids) == 1 and len(solids[0]) == 9, "实体回读缺失或重复")
    count, opened, actual, *box = solids[0]
    need(opened == "0", "实体未闭合")
    need(len(history) == int(count) > 0 and
         all(len(r) == 4 and r[1] and r[2] == r[3] == "0" for r in history)
         and len({r[0] for r in history}) == len(history), "特征缺失、受抑制或重生异常")
    actual, predicted = float(actual), volume(values)
    need(math.isfinite(actual) and actual > 0 and
         math.isclose(actual, predicted, rel_tol=1e-6, abs_tol=1e-5),
         f"体积不符，实测 {actual:.10g}，应为 {predicted:.10g} mm³")
    box = list(map(float, box))
    radius = values["outerD"]/2
    target = [-radius, -radius, -values.get("pilotH", 0), radius, radius, values["plateT"] + values["hubH"]]
    need(all(abs(a-b) <= .002 for a, b in zip(box, target)), f"包围盒不符 {box}")

    # Split cylindrical faces share an axis, radius and trimmed Z interval.
    # Geometry is the identifier across stages. Never compare persistent face IDs.
    expected, measured, ids = dict(_walls(values)), {}, set()
    for row in records("cyl83"):
        need(len(row) == 7 and row[0] not in ids, "圆柱面记录不完整或重复")
        ids.add(row[0])
        x, y, r, lo, hi, zz = map(float, row[1:])
        need(abs(abs(zz)-1) < 1e-9 and r > 0 and hi > lo, "圆柱面方向或尺寸异常")
        hits = [name for name, (xc, yc, rc, z0, z1) in expected.items()
                if abs(x-xc) <= 1e-4 and abs(y-yc) <= 1e-4 and abs(r-rc) <= 1e-4
                and abs(lo-z0) <= .002 and abs(hi-z1) <= .002]
        need(len(hits) == 1, f"圆柱面与预期不符，轴心 ({x:g},{y:g}) R{r:g} Z{lo:g}~{hi:g}")
        wall = measured.setdefault(hits[0], dict(xy_mm=[x, y], radius_mm=r, z_mm=[lo, hi], faces=0))
        wall["faces"] += 1
    missing = expected.keys() - measured.keys()
    need(not missing, "缺少圆柱面 " + ", ".join(sorted(missing)[:5]))
    return dict(features=len(history), templates=[r[1] for r in history], volume_mm3=actual,
                expected_volume_mm3=predicted, bounds_mm=box, span_mm=[box[i+3]-box[i] for i in range(3)],
                hole_count=int(values["holeCount"]), cylinders=measured)
