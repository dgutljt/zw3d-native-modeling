"""Read-only V8.2 module lookup and Chinese continuation for radial bores."""
import json
import math
from pathlib import Path
import re
import unicodedata

from assembly import require
import modules82 as mod


def _load(root):
    # Only read the two recipes here. modules82.part verifies the original
    # native file and plan again before the resulting command can be applied.
    try:
        group = json.loads(mod.read(root / "module.json"))
        src = json.loads(mod.read(root / "input.json"))
        if isinstance(src, list):
            require(len(src) == 1, "请指定单件模块作业")
            src = src[0]
        require(isinstance(group, dict) and set(group) == {"format", "source", "ids", "origin", "ops"}
                and group["format"] == 1, "模块记录格式有误")
        ops, target = group["ops"], src["operations"]
        require(all(isinstance(rows, list) and rows and all(isinstance(o, dict) and "kind" in o
                    for o in rows) for rows in (ops, target))
                and isinstance(group["ids"], list) and len(group["ids"]) == len(ops)
                and isinstance(src["name"], str), "模块或单件工序记录有误")
        mod.ft.vector(group["origin"])
    except (KeyError, TypeError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("请提供完整的 module.json 和 input.json") from exc
    return src, ops


def _locate(src, ops):
    # module.ids refers to the donor. placement.replace describes the previous
    # edit, possibly even an append. Locate the current feature by geometry.
    bore, n = ops[0], len(ops) - 1
    require(bore["kind"] == "bore" and 2 <= n <= 160, "请指定带等分槽的驱动座孔模块")
    try:
        variable = bore["variable"]
        require(isinstance(variable, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,18}", variable),
                "请核对座孔变量")
        mod.ft.mm(bore["d"], True)
        mod.ft.vector(bore["base"])
        ring = mod.radial(ops, n)
        inner, depth = _dimensions(bore, ops[1])
        target = src["operations"]
        hits = [i for i, op in enumerate(target) if op["kind"] == "bore"
                and str(op.get("variable", "")).casefold() == variable.casefold()]
        require(len(hits) == 1, "当前零件中须有唯一匹配的座孔变量")
        i = hits[0]
        if target[i:i + len(ops)] == ops:
            size = len(ops)
        else:
            require(target[i:i + 2] == ops[:2] and i + 2 < len(target),
                    "座孔或首槽与模块记录不一致")
            actual = target[i + 2]
            require(dict(actual, pcd=ring["pcd"]) == ring and
                    math.isclose(actual["pcd"], ring["pcd"], rel_tol=0, abs_tol=1e-6),
                    "现有阵列与模块轮廓不一致")
            size = 3
    except (KeyError, IndexError, TypeError, OverflowError) as exc:
        raise ValueError("座孔或槽阵列记录不完整") from exc
    return f"{i + 1}-{i + size}", ring, inner, depth


def _dimensions(bore, slot):
    """Project the seed into radial/tangential coordinates about the bore.

    Only a centered radial rectangle crossing the bore wall is supported.
    The old module command translates the seed by half the diameter change.
    """
    cx, cy, z = bore["base"]
    require(max(z, slot["z"]) < min(z + bore["length"], slot["z"] + slot["length"]),
            "槽与座孔在轴向没有交叠")
    points = [(x - cx, y - cy) for x, y in slot["points"]]
    dx, dy = (sum(p[i] for p in points) / 4 for i in range(2))
    radius = math.hypot(dx, dy)
    require(radius > 1e-6, "槽中心不得与孔中心重合")
    u, v = dx / radius, dy / radius
    projected = [(u*x + v*y, -v*x + u*y) for x, y in points]
    half, width = (max(abs(p[i] - mid) for p in projected)
                   for i, mid in enumerate((radius, 0)))
    require(min(half, width) > 1e-6, "槽轮廓尺寸无效")
    corners = []
    for x, y in projected:
        require(abs(abs(x - radius) - half) < 1e-6 and abs(abs(y) - width) < 1e-6,
                "保槽深仅支持沿孔径向的对称矩形槽")
        corners.append((x > radius, y > 0))
    require(len(set(corners)) == 4 and all(a[0] == b[0] or a[1] == b[1]
            for a, b in zip(corners, corners[1:] + corners[:1])), "请核对矩形槽顶点顺序")
    inner = radius - half
    require(0 < inner < bore["d"]/2 < radius + half, "槽须跨过座孔内壁")
    return inner, radius + half - bore["d"]/2


_ZH = "一二三四五六七八九十"
_ROMAN = "I II III IV V VI VII VIII IX X".split()


def _names(variable):
    names = [variable, "座孔", "轴承座孔", "孔径"]
    for number, suffix in enumerate(_ROMAN, 1):
        if variable.casefold() == ("Seat" + suffix).casefold():
            for label in (_ZH[number - 1], str(number), suffix):
                for seat in ("轴座孔", "轴轴承座孔"):
                    names.extend([label + seat, "第" + label + seat])
            break
    return names


def _diameter(text, bore, n):
    text = unicodedata.normalize("NFKC", text)
    require(not re.search(r"[0-9.]\s+[0-9.]", text), "孔径数字中不可夹空格")
    text = re.sub(r"\s+", "", text).rstrip("。")
    variable, *names = _names(bore["variable"])
    # Do not turn a longer driver such as PortD20 into PortD = 20.
    aliases = re.escape(variable) + r"(?![A-Za-z0-9_])|" + "|".join(names)
    number = r"[0-9]+(?:\.[0-9]+)?"
    change = re.compile(
        rf"(?:请)?(?:把|将)?(?:{aliases})(?:的)?(?:直径|孔径|径)?"
        rf"(?:(?:从|由)[φΦØDd]?({number})(?:mm|毫米)?(?=改|调|设|变|=))?"
        rf"(?:改为|改成|改到|调至|调整为|设为|设成|变为|改至|=)?"
        rf"[φΦØDd]?({number})(?:mm|毫米)?", re.I)
    keep = re.compile(
        r"(?:请)?(保持|保留|维持)?(?:([0-9]+|[一二三四五六七八九十])向)?"
        r"(?:径向)?槽(?:的)?深(?:度)?(保持不变|保持不动|保持原值|维持不变|不变|不动|不改|照旧)?")
    value, kept = None, False
    for clause in re.split("[,;、。]", text):
        hit = change.fullmatch(clause)
        if hit:
            require(value is None, "座孔直径只能指定一次")
            require(hit[1] is None or float(hit[1]) == bore["d"], "原孔径与上轮记录不一致")
            value = float(hit[2])
            require(0 < value <= 100000 and round(value, 3) == value, "孔径须为正，精度 0.001 毫米")
            require(value != bore["d"], "座孔直径未改变")
            continue
        hit = keep.fullmatch(clause)
        require(hit and (hit[1] or hit[3]) and not kept,
                f"请核对 {bore['variable']} 的改径或保槽深要求，无法识别「{clause}」")
        require(not hit[2] or hit[2] == str(n) or (n <= 10 and hit[2] == _ZH[n - 1]),
                f"当前为 {n} 向槽，请核对槽数")
        kept = True
    require(value is not None, "请指定新的座孔直径")
    return value


def _seat_positions(src, ops):
    """Find the placed, possibly disjoint features, never their donor numbers."""
    if not all(op["kind"] in ("revolve_at", "rib") for op in ops):
        return None
    ids = []
    for op in ops:
        matches = [i for i, current in enumerate(src["operations"], 1) if current == op]
        require(len(matches) == 1, "回转台或筋板工序未唯一匹配，请核对模块与当前零件记录")
        ids.append(matches[0])
    require(ids == sorted(set(ids)), "模块内工序重复或与当前工序顺序不符，请核对座筋")
    return ",".join(map(str, ids))


def _seat_index(src, ops, focus):
    common = ("", "全部", "*", "结构", "座筋", "轴承座与双筋")
    seat = ("座", "轴承座", "回转台", "外半径", "revolve_at")
    ribs = ("筋", "筋板", "双筋", "加强筋", "筋高", "筋宽", "根圆角", "顶圆角", "rib")
    if focus not in common + seat + ribs:
        return None
    labels = []
    for op in ops:
        if op["kind"] == "rib" and focus not in seat:
            labels.append(f"筋宽 {op['width']:g} 高 {abs(op['height']):g} 根圆角 {op.get('root', 0):g}"
                          f" 顶圆角 {op.get('tip', 0):g}")
        if op["kind"] == "revolve_at" and focus not in ribs:
            radii = [p[1] for p in op["points"] if p[1] > 0]
            require(radii, "缺少回转台外半径")
            extent = f"{min(radii):.9g}"
            if max(radii) != min(radii):
                extent += f"～{max(radii):.9g}"
            labels.append("回转台外半径 " + extent)
    require(labels, "当前模块没有指定的座筋结构")
    unique = list(dict.fromkeys(labels))
    summary = "，".join(s + (f" ×{labels.count(s)}" if labels.count(s) > 1 else "")
                       for s in unique[:8])
    return src["name"] + "（mm）| " + summary + (" …" if len(unique) > 8 else "")


def rewrite(root: Path, text: str) -> list[str]:
    src, ops = _load(root)
    positions = _seat_positions(src, ops)
    if positions:
        words = text.strip().rstrip("。").replace("改到", "改为").replace("改至", "改为")
        mod.tune({"ops": ops}, words)  # Check all clauses using the legacy grammar.
        return ["--module", "--use", str(root / "module.json"), "--on", str(root),
                "--replace", positions, "--say", words]
    span, ring, inner, _ = _locate(src, ops)
    d = _diameter(text, ops[0], ring["count"])
    delta = d - ops[0]["d"]
    require(abs(delta) < ring["pcd"], "孔径变化超出槽范围")
    require(inner + delta/2 > 0, "修改后槽已越过孔中心")
    return ["--module", "--use", str(root / "module.json"), "--on", str(root),
            "--replace", span, "--diameter", format(d, ".3f").rstrip("0").rstrip("."),
            "--polar", str(ring["count"])]


def describe(root: Path, focus: str = "") -> str:
    src, ops = _load(root)
    if _seat_positions(src, ops):
        summary = _seat_index(src, ops, focus)
        if summary:
            return summary
    if ops[0]["kind"] == "bore" and len(ops) >= 3:
        _, ring, _, depth = _locate(src, ops)
        bore = ops[0]
        names = _names(bore["variable"])
        title = names[4] if len(names) > 4 else "座孔"
        x, y = ring["center"]
        n = ring["count"]
        keys = names + ["", "*", "全部", "座", "孔", "槽", "阵列", "槽深", "孔槽",
                        "bore", "polar_feature", f"{n}向槽"]
        if n <= 10:
            keys.append(_ZH[n - 1] + "向槽")
        if focus.casefold() in {s.casefold() for s in keys} or (len(title) > 2 and focus == title[:-2]):
            return (f"{src['name']} | {title} {names[0]} Ø{bore['d']:g}，"
                    f"{n} 向槽，槽深 {depth:g} mm，中心 ({x:g},{y:g})")
    elif not focus and len(ops) <= 8:
        labels = []
        for op in ops:
            require(op in src["operations"], "当前零件与模块记录不一致")
            label = op["kind"]
            if label == "rib":
                label = f"筋宽 {op['width']:g} 高 {abs(op['height']):g}"
            elif label == "revolve_at":
                label = f"回转台最大半径 {max(p[1] for p in op['points']):g}"
            elif label == "bolt_circle":
                label = f"PCD {op['pcd']:g} 均布 {op['count']} 孔 Ø{op['d']:g}"
                if "counterbore" in op:
                    label += f"，沉孔 Ø{op['counterbore']['d']:g}"
            labels.append(label)
        return src["name"] + " | " + "，".join(
            s + (f" ×{labels.count(s)}" if labels.count(s) > 1 else "") for s in dict.fromkeys(labels))
    # Other named bores can be inspected, but never edited by this module.
    for op in src["operations"]:
        if op["kind"] == "bore" and focus in _names(op["variable"])[4:]:
            return mod.catalog(src, op["variable"])
    return mod.catalog(src, focus or "全部")
