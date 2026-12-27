"""Native XY plate with independent holes, a centered group and an optional through slot."""
import argparse
import json
import math
from pathlib import Path
import re
import sys
import time

from assembly import digest, require
import drive83

DIMS = ("plateL", "plateW", "plateT")
HOLES = (("holeX", "holeY", "holeD"), ("hole2X", "hole2Y", "hole2D"))
GRID = ("gridCols", "gridRows", "pitchX", "pitchY", "holeD")
# Keep the old holeD on a grid-only part. On a mixed plate it belongs to
# independent hole 1, so the group has a separate gridD driver.
MIXED_GRID = GRID[:-1] + ("gridD",)
SLOT = ("slotX", "slotY", "slotL", "slotW", "slotAxis")
TABLES = tuple(set(DIMS + sum(HOLES[:n], ()) + group + slot)
               for n in range(len(HOLES)+1) for group in ((), MIXED_GRID if n else GRID)
               for slot in ((), SLOT))


def parser():
    p = argparse.ArgumentParser(prog="quick.py --plate", allow_abbrev=False,
                                description="原生参数板，底面中心为原点，坐标可为负或零，默认仅预览")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--size", nargs=3, metavar=("长", "宽", "厚"), help="沿 X、Y、Z，单位 mm")
    source.add_argument("--next", type=Path, help="本入口已成功重开的作业目录")
    p.add_argument("--hole", action="append", nargs=3, default=[], metavar=("X", "Y", "D"),
                   help="最多两处独立通孔，可与 --grid 并用。独立孔先编号，如 --hole 0 0 32")
    p.add_argument("--grid", action="append", nargs=5, default=[], metavar=("列", "行", "X距", "Y距", "D"),
                   help="居中阵列每向至少 2 个，阵列最多 16 孔。如 --grid 3 2 38 42 10")
    p.add_argument("--slot", action="append", nargs=5, default=[], metavar=("X", "Y", "总长", "宽", "轴"),
                   help="一条长圆通槽，中心坐标、含端弧总长、宽、沿 X 或 Y。如 --slot 0 45 52 10 X")
    p.add_argument("--corner", action="append", default=[], metavar="R",
                   help="首建四角同半径外圆角，如 --corner 8。续改用 --set cornerR=10")
    p.add_argument("--material", help="首建材料名，默认待定")
    p.add_argument("--title", help="首建零件名，默认 Plate90")
    p.add_argument("--set", action="append", default=[], help="续改如 plateT=16,holeX=19,hole2Y=-16。混合板用 gridD 改阵列孔径，纯阵列用 holeD")
    p.add_argument("--trial", action="append", default=[], help="可选独立副本试改，每一项都从名义件开始")
    p.add_argument("--step", action="store_true", help="另导出名义件 STEP")
    p.add_argument("--out", type=Path)
    actions = p.add_mutually_exclusive_group()
    actions.add_argument("--compile", action="store_true")
    actions.add_argument("--execute", action="store_true")
    return p


def number(s):
    require(re.fullmatch(r"[+-]?(?:\d{1,6}(?:\.\d{1,3})?|\.\d{1,3})", s.strip()),
            "请填毫米数值，最多三位小数")
    return float(s)


def assignments(items, values):
    names = {k.lower(): k for k in values}
    changes = {}
    for item in items:
        for part in re.split("[,，;；]", item):
            key, _, val = part.partition("=")
            k = names.get(key.strip().lower())
            require(k and k not in changes, "未知或重复参数，当前可改 " + ",".join(values))
            changes[k] = number(val)
    return changes


def grid_keys(v):
    return MIXED_GRID if "holeX" in v else GRID


def independent(v):
    return {f"hole{i+1}": (v[x], v[y], v[d]/2)
            for i, (x, y, d) in enumerate(HOLES) if x in v}


def holes(v):
    result = independent(v)
    if "gridCols" in v:
        nx, ny = v["gridCols"], v["gridRows"]
        first, radius = len(result)+1, v[grid_keys(v)[-1]]/2
        for j in range(ny):
            for i in range(nx):
                result[f"hole{first+j*nx+i}"] = ((2*i+1-nx)*v["pitchX"]/2, (2*j+1-ny)*v["pitchY"]/2, radius)
    return result


def corners(v):
    if "cornerR" not in v:
        return {}
    r = v["cornerR"]
    x, y = v["plateL"]/2-r, v["plateW"]/2-r
    return {f"corner{i}": (u,w,r) for i,(u,w) in enumerate(((-x,-y),(x,-y),(x,y),(-x,y)),1)}


def slot_ends(v):
    """Centers and radius of the two semicircular end walls, in plate XY."""
    if "slotAxis" not in v:
        return {}
    half, radius = (v["slotL"]-v["slotW"])/2, v["slotW"]/2
    u, w = (0., half) if v["slotAxis"] else (half, 0.)
    return {"slotA": (v["slotX"]-u, v["slotY"]-w, radius),
            "slotB": (v["slotX"]+u, v["slotY"]+w, radius)}


def validate(v):
    require(isinstance(v, dict) and set(v) - {"cornerR"} in TABLES, "参数板驱动表不完整")
    if "gridCols" in v:
        nx, ny = v["gridCols"], v["gridRows"]
        require(type(nx) is int and type(ny) is int and nx >= 2 and ny >= 2 and nx*ny <= 16,
                "居中孔阵每向至少 2 个，总计最多 16 个，列、行数均须为整数")
    for k, x in v.items():
        if k == "slotAxis":
            require(type(x) is int and x in (0,1), "槽方向请用 X 或 Y")
            continue
        require(type(x) in (int, float) and -100000 <= x <= 100000 and round(x, 3) == x and
                (k.startswith(("hole","slot")) and k.endswith(("X", "Y")) or x >= .02), f"{k} 尺寸无效")
    radius = v.get("cornerR", 0.)
    require(not radius or min(v["plateL"], v["plateW"])-2*radius >= .02-1e-9,
            "四角圆角过大，直边至少保留 0.02 mm")
    def inside(i, x, y, r):
        require(v["plateL"]/2-abs(x)-r >= .02-1e-9 and v["plateW"]/2-abs(y)-r >= .02-1e-9,
                f"{i} 越界或距板边不足 0.02 mm")
        # Outside both straight tangent spans the nearest boundary is the quarter arc.
        dx, dy = abs(x)-v["plateL"]/2+radius, abs(y)-v["plateW"]/2+radius
        if dx > 0 and dy > 0:
            require(radius-math.hypot(dx,dy)-r >= .02-1e-9, f"{i} 越界或距圆角不足 0.02 mm")
    seen = []
    for index, (x, y, r) in enumerate(holes(v).values(), 1):
        i = f"孔{index}"
        inside(i,x,y,r)
        for other,u,w,s in seen:
            require(math.hypot(x-u, y-w)-r-s >= .02-1e-9,
                    f"{other} 与 {i} 两孔相交或间距不足 0.02 mm")
        seen.append((i, x, y, r))
    if "slotL" in v:
        require(v["slotL"]-v["slotW"] >= .02-1e-9, "长圆通槽总长须比宽度至少大 0.02 mm")
        # Rounded stock is convex. Both end disks inside it guarantee that
        # their entire convex hull is inside. Check holes against the segment.
        (x0,y0,r),(x1,y1,_) = slot_ends(v).values()
        inside("长圆通槽",x0,y0,r)
        inside("长圆通槽",x1,y1,r)
        for name,x,y,s in seen:
            dx,dy = max(x0-x,0.,x-x1), max(y0-y,0.,y-y1)
            require(math.hypot(dx,dy)-r-s >= .02-1e-9,
                    f"{name} 与长圆通槽相交或净距不足 0.02 mm")
    return v


def volume(v):
    area = v["plateL"] * v["plateW"] - sum(math.pi*r*r for _, _, r in holes(v).values())
    if "slotL" in v:
        w = v["slotW"]
        area -= (v["slotL"]-w)*w + math.pi*(w/2)**2
    return (area - (4-math.pi)*v.get("cornerR",0.)**2) * v["plateT"]


def bounds(v):
    x, y = v["plateL"]/2, v["plateW"]/2
    return [-x, -y, 0., x, y, v["plateT"]]


def material(name):
    require(isinstance(name, str) and re.fullmatch(r"[\w.+-]{1,40}", name), "请给出简短材料名")
    return name


def filename(title):
    require(isinstance(title, str) and re.fullmatch(r"[A-Za-z0-9_\u4e00-\u9fff-]{1,40}", title)
            and not re.fullmatch(r"(?i)CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]", title),
            "请用 --title 指定简短零件名，仅用中英文、数字、下划线或短横线")
    return title + ".Z3PRT"


def close(a, b, tol):
    return len(a) == len(b) and all(type(x) in (int, float) and abs(x-y) <= tol for x, y in zip(a, b))


def check_geometry(part, v, stage):
    require(close(part["bounds_mm"], bounds(v), .002), stage + " 板尺寸或基准偏移")
    require(math.isclose(part["volume_mm3"], volume(v), rel_tol=1e-6, abs_tol=1e-5),
            stage + " 净体积不符")
    expected, walls = holes(v), part["cylinders"]
    require(walls.keys() == expected.keys(), stage + " 通孔数量不符")
    curved, measured = corners(v), part.get("corners", {})
    require(measured.keys() == curved.keys(), stage + " 圆角数量不符")
    ends, slot = slot_ends(v), part.get("slot_ends", {})
    require(slot.keys() == ends.keys(), stage + " 通槽端弧数量不符")
    expected, walls = {**expected, **curved, **ends}, {**walls, **measured, **slot}
    for key, (x, y, radius) in expected.items():
        wall = walls[key]
        require(wall["faces"] >= 1 and close(wall["xy_mm"], (x, y), .0001)
                and abs(wall["radius_mm"]-radius) <= .0001 and close(wall["z_mm"], (0., v["plateT"]), .002),
                f"{stage} {key} 圆心、半径或贯穿深度不符")


def _load(root):
    path = root.absolute()
    record = path/"verified.json"
    require(path.resolve(strict=True) == path and record.resolve(strict=True) == record and record.is_file(),
            "请使用已通过的参数板作业目录")
    data = json.loads(record.read_text("utf-8-sig"))
    require(data.get("plate90") == 1 and data["profile"] == "plate90" and data["passed"] is True
            and data["reopened"] is True and isinstance(data["parts"], dict) and len(data["parts"]) == 1,
            "仅可续改已重开通过的参数板")
    title, payload = next(iter(data["parts"].items()))
    leaf = filename(title)
    v = validate(data["values"])
    part = payload["nominal"]
    found = part["drivers_mm"]
    drivers = drive83.drivers(v)
    require(drivers == data["requested_mm"] and drivers.keys() == found.keys()
            and all(abs(found[k]-x) <= 1e-7 for k, x in drivers.items()), "参数板驱动记录不符")
    check_geometry(part, v, "上轮")
    src = path/"pack"/leaf
    sha = data["files_sha256"][leaf]
    require(src.resolve(strict=True) == src and src.is_file() and src.stat().st_size
            and digest(src) == sha, "原生件已改变，请重新选择基版")
    return material(data["material"]), v, src, sha


def previous(root):
    _, v, src, sha = _load(root)
    return "plate90", v, src, sha


def plan(args):
    old, sha = {}, None
    if args.next:
        require(not args.hole and not args.grid and not args.slot and not args.corner
                and args.material is None and args.title is None,
                "续改只改尺寸。增删孔槽或圆角、改槽方向、名称或材料请重新首建")
        mat, old, src, sha = _load(args.next)
        leaf = src.name
        v = validate({**old, **assignments(args.set, drive83.drivers(old))})
    else:
        require(not args.set and len(args.hole) <= 2, "首建请给 --size 和至多两项 --hole，--set 用于续改")
        require(len(args.grid) <= 1, "首建至多一组 --grid，可另加两处 --hole")
        mat = material("待定" if args.material is None else args.material)
        leaf = filename("Plate90" if args.title is None else args.title)
        v = dict(zip(DIMS, map(number, args.size)))
        if args.corner:
            require(len(args.corner)==1, "四角共用一个半径，--corner 只指定一次")
            v["cornerR"] = number(args.corner[0])
        if args.slot:
            require(len(args.slot)==1, "参数板最多一条长圆通槽")
            *dims, axis = args.slot[0]
            require(axis.upper() in ("X","Y"), "槽方向请用 X 或 Y")
            v.update(zip(SLOT, (*map(number,dims), int(axis.upper()=="Y"))))
        for keys, xyz in zip(HOLES, args.hole):
            v.update(zip(keys, map(number, xyz)))
        if args.grid:
            nx, ny, *dims = args.grid[0]
            require(all(re.fullmatch("[2-8]", n) for n in (nx, ny)), "列、行请填 2 至 8 的整数，合计至多 16 孔")
            v.update(zip(grid_keys(v), (int(nx), int(ny), *map(number, dims))))
        validate(v)
    delta = {k: x for k, x in v.items() if old and x != old[k]}
    action = "create" if not old else "edit" if delta else "unchanged"
    trials = assignments(args.trial, drive83.drivers(v))
    require(action != "unchanged" or not (args.step or trials), "尺寸未变，请先给出新尺寸再导出或试改")
    for k, x in trials.items():
        require(v[k] != x, "请给出不同的试改值")
        validate({**v, k: x})
    return dict(profile="plate90", part=leaf, material=mat, action=action, previous=old, values=v,
                changes=delta, source_sha256=sha, trials=trials, step=args.step, volume_mm3=volume(v))


def header(data, literal):
    v = validate(data["values"])
    n, singles = len(holes(v)), len(independent(v))
    grid = f"#define PLATE90_GRID {n-singles}\n" if "gridCols" in v else ""
    corner = "#define PLATE90_CORNER\n" if "cornerR" in v else ""
    prefix = f"#define PLATE90\n#define PLATE90_HOLES {n}\n#define PLATE90_SINGLES {singles}\n"
    slot = "#define PLATE92_SLOT\n" if "slotAxis" in v else ""
    return prefix + grid + corner + slot + drive83.header(data, literal)


def measure(rows, stage, v):
    def records(kind):
        return [r[2:] for r in rows if r[:2] == [kind, stage]]
    solid, history = records("solid83"), records("feature83")
    require(len(solid) == 1 and len(solid[0]) == 9, stage + " 实体回读不完整")
    count, opened, vol, *box = solid[0]
    require(opened == "0" and len(history) == int(count) > 0 and
            all(len(r) == 4 and r[1] and r[2:] == ["0", "0"] for r in history)
            and len({r[0] for r in history}) == len(history), stage + " 存在异常特征或未闭合")
    curved, ends = corners(v), slot_ends(v)
    expected, walls, ids = {**holes(v), **curved, **ends}, {}, set()
    for row in records("cyl83"):
        require(len(row) == 7 and row[0] not in ids, stage + " 圆柱面记录重复或不完整")
        ids.add(row[0])
        x, y, r, lo, hi, zz = map(float, row[1:])
        require(abs(abs(zz)-1) <= 1e-9 and close((lo, hi), (0., v["plateT"]), .002),
                f"{stage} 圆柱面未贯穿，Z={lo:g}…{hi:g}，板厚 {v['plateT']:g}")
        keys = [k for k, wall in expected.items() if close((x, y, r), wall, .0001)]
        require(len(keys) == 1, f"{stage} 实测圆心 ({x:g},{y:g}) R{r:g} 与设计不符")
        wall = walls.setdefault(keys[0], dict(xy_mm=[x, y], radius_mm=r, z_mm=[lo, hi], faces=0))
        wall["faces"] += 1
    measured = {k: walls.pop(k) for k in curved if k in walls}
    slot = {k: walls.pop(k) for k in ends if k in walls}
    result = dict(features=len(history), templates=[r[1] for r in history], bounds_mm=list(map(float, box)),
                  volume_mm3=float(vol), expected_volume_mm3=volume(v), hole_count=len(walls), cylinders=walls)
    if curved:
        result["corners"] = measured
    if ends:
        result["slot_ends"] = slot
    check_geometry(result, v, stage)
    return result


def verify(rows, data):
    if data["action"] == "create":
        states = [r for r in rows if r[0] == "section_constraint"]
        v = data["values"]
        singles = len(independent(v))
        groups = singles + int("gridCols" in v) + int("slotAxis" in v)
        if "gridCols" in v:
            cuts = [r[1:] for r in rows if r[0] == "plate_bore_cut"]
            require(cuts == [["1"]]*singles + [[str(v["gridCols"]*v["gridRows"])]],
                    "独立孔或孔阵切除记录不符")
        require(len(states) == 1 + groups and all(
            s[1] == "1" and int(s[2]) > 0 and s[3:] == ["0", "0"] for s in states),
            "板或孔槽草图未全约束")
    return drive83.verify(rows, data, measure)


def describe_slot(v):
    return (f"长圆通槽({v['slotX']:g},{v['slotY']:g})总长{v['slotL']:g}"
            f"宽{v['slotW']:g}沿{'XY'[v['slotAxis']]}")


def describe(v):
    dims = "×".join(f"{v[k]:g}" for k in DIMS)
    if "cornerR" in v:
        dims += f"，四角R{v['cornerR']:g}"
    singles = independent(v)
    dims += "".join(f"，孔{i}({x:g},{y:g})D{2*r:g}" for i, (x, y, r) in enumerate(singles.values(), 1))
    if "gridCols" in v:
        span = f"（孔{len(singles)+1}–{len(holes(v))}）" if singles else ""
        dims += (f"，居中孔阵{v['gridCols']}列{v['gridRows']}行{span}，"
                 f"X距{v['pitchX']:g} Y距{v['pitchY']:g} D{v[grid_keys(v)[-1]]:g}")
    if "slotAxis" in v:
        dims += "，" + describe_slot(v)
    return dims


def changed(data):
    """Group a verified edit by affected dimensions. Repeated plate names stay local."""
    v, old = data["values"], data["previous"]
    delta = set(data["changes"])
    fields = []
    if delta.intersection(DIMS):
        fields.append("板" + "×".join(f"{v[k]:g}" for k in DIMS))
    if "cornerR" in delta:
        fields.append(f"四角R{v['cornerR']:g}")
    for i, keys in enumerate(HOLES, 1):
        x, y, d = keys
        if x in delta or y in delta:
            fields.append(f"孔{i}({v[x]:g},{v[y]:g})" + (f"D{v[d]:g}" if d in delta else ""))
        elif x in old and d in delta:
            fields.append(f"孔{i}D{v[d]:g}")
    if "gridCols" in v:
        d = grid_keys(v)[-1]
        if delta.intersection(("pitchX", "pitchY")):
            fields.append(f"孔距{v['pitchX']:g}×{v['pitchY']:g}")
        if d in delta:
            fields.append(f"孔阵D{v[d]:g}")
    if delta.intersection(("slotX","slotY")):
        fields.append(f"槽中心({v['slotX']:g},{v['slotY']:g})")
    for k, label in (("slotL","槽总长"), ("slotW","槽宽")):
        if k in delta:
            fields.append(f"{label}{v[k]:g}")
    return "，".join(fields)


def main(argv=None):
    args = parser().parse_args(argv)
    start = time.monotonic()
    data = plan(args)
    action = data["action"]
    label = {"create": "新建", "edit": "原生改值", "unchanged": "尺寸未变"}[action]
    brief = f"{label}参数板 {data['part']} {describe(data['values'])}，材料{data['material']}"
    if action == "unchanged":
        print(brief + "，沿用上轮结果，未启动中望。")
        return 0
    if not (args.compile or args.execute):
        print("预览 " + brief + "，未启动中望。")
        return 0
    return drive83.execute(args, data, start, brief, header, verify, previous)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, AttributeError, IndexError) as exc:
        sys.exit("参数板未完成。" + str(exc)[:300])
