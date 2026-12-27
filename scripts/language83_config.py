"""Translate named configuration edits to sparse V8.2 --rows patches, offline."""
from decimal import Decimal
import json
import math
from pathlib import Path
import re

from assembly import require
from config82 import parse_rows


def _read(path):
    def unique(items):
        result = dict(items)
        require(len(items) == len(result), "配置记录含重复字段")
        return result
    require(path.stat().st_size <= 2_000_000, "配置记录过大")
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def _sleeve(row, shape):
    """Check the compact_model sleeve convention against the reopened solid."""
    outer, length, inner = (row[c] for c in ("bR01", "bZ02", "bR03"))
    expected = [2 * outer, 2 * outer, length, math.pi * (outer**2 - inner**2) * length]
    actual = [*shape["span_mm"], shape["volume_mm3"]]
    return (outer > inner > 0 and length > 0 and len(actual) == 4 and
            all(math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6) for a, b in zip(actual, expected)))


def _family(root):
    try:
        data = _read(root / "family.json")
        require(data["format"] == 1 and isinstance(data["columns"], list) and data["columns"]
                and isinstance(data["rows"], dict) and data["active"] in data["rows"],
                "缺少有效的配置表或当前规格")
        cols, rows = parse_rows(None, data["columns"], data["rows"])
        verified = _read(root / "verified.json")
        cells = verified["dimensions_mm"]
        require(verified.get("passed", True) is True and verified["reopened"] is True
                and verified["active"] == data["active"]
                and rows.keys() == cells.keys() and all(
                    row.keys() == cells[name].keys() and
                    all(abs(cells[name][c] - row[c]) < 1e-7 for c in cols)
                    for name, row in rows.items()), "配置与上轮回读不符")
        # Never infer the meaning of a column from its position, an isolated
        # bZ number or a coincidental numeric match.
        aliases = {c.casefold(): (c, 1) for c in cols}
        if set(cols) == {"bR01", "bZ02", "bR03"} and all(
                _sleeve(row, verified["shapes"][n]) for n, row in rows.items()):
            aliases.update(长度=("bZ02", 1), 长=("bZ02", 1), 总长=("bZ02", 1),
                           内半径=("bR03", 1), 外半径=("bR01", 1),
                           内径=("bR03", 2), 外径=("bR01", 2))
        if cols == ["centerD"]:
            aliases.update(中心孔=("centerD", 1), 中心孔直径=("centerD", 1), 中心孔径=("centerD", 1))
        return data, aliases
    except (OSError, KeyError, TypeError, AttributeError, OverflowError, json.JSONDecodeError) as exc:
        raise ValueError("请使用完整的成功配置目录，核对 family.json 和 verified.json") from exc


def _options(names):
    return "|".join(map(re.escape, sorted(names, key=len, reverse=True)))


def rewrite(root: Path, text: str) -> list[str]:
    data, aliases = _family(root)
    names = {k.casefold(): k for k in data["rows"]}
    selector = re.compile(r"(?:配置|规格|型号)?\s*(" + _options(names) + r")\s*(?:的\s*)?")
    edit = re.compile(
        r"(" + _options(aliases) + r")\s*(?:(?:保持)?(?:不变|不动)|"
        r"(?:改为|改到|改成|改至|调整为|调整到|调到|设为|设置为|变为|改|=|＝)?\s*"
        r"([0-9]+(?:\.[0-9]+)?|\.[0-9]+)\s*(?:毫米|mm)?)")
    changes, seen, name = {}, set(), None
    for clause in re.split(r"[,，;；、\n]+", text.strip().rstrip("。；;")):
        part = re.sub(r"^(?:请\s*)?(?:把|将)?\s*", "", clause.strip().casefold())
        chosen = selector.match(part)
        if chosen:
            name = names[chosen[1]]
            part = part[chosen.end():]
        require(name is not None, "请写已有配置名，例如“把S25的长度改到40”")
        match = edit.fullmatch(part)
        require(match, f"无法确认 {name} 的要求“{part[:40]}”，请核对驱动名或查 --focus {name}")
        require(not (match[1][-1].isascii() and match.end(1) == match.start(2)),
                "驱动名与数值之间请加等号或“改为”")
        column, divisor = aliases[match[1]]
        require((name, column) not in seen, f"{name} 的 {column} 重复或冲突")
        seen.add((name, column))
        if match[2] is None:
            continue
        require(len(match[2]) <= 24, "尺寸位数过多")
        value = Decimal(match[2]) / divisor
        require(0 < value <= 10_000_000 and value.normalize().as_tuple().exponent >= -7,
                "请给正的毫米尺寸，折算驱动后最多七位小数")
        changes.setdefault(name, {})[column] = format(value.normalize(), "f")
    require(changes, "没有要修改的配置尺寸")
    patch = ";".join(name + ":" + ",".join(f"{k}={v}" for k, v in values.items())
                     for name, values in changes.items())
    _, table = parse_rows(patch, data["columns"], data["rows"])
    if "内径" in aliases and aliases["内径"][1] == 2:
        require(all(table[n]["bR01"] > table[n]["bR03"] for n in changes), "轴套外径须大于内径")
    return ["--family", "--next", str(root), "--rows", patch]


def describe(root: Path, focus: str = "") -> str:
    data, aliases = _family(root)
    rows, cols = data["rows"], data["columns"]
    labels = {c: label for label, (c, factor) in aliases.items()
              if factor == 1 and label in ("外半径", "长度", "内半径", "中心孔")}
    def title(c):
        return f"{labels[c]}({c})" if c in labels and c != labels[c] else c
    def brief(items):
        return "、".join(items[:8]) + ("…" if len(items) > 8 else "")
    if focus:
        name = next((n for n in rows if n.casefold() == focus.strip().casefold()), None)
        require(name, "没有该配置，请按配置名聚焦")
        return name + "｜" + brief([f"{title(c)}={rows[name][c]:.12g}" for c in cols]) + " mm"
    return (f"{len(rows)} 个配置，当前 {data['active']}｜{brief(list(rows))}｜"
            + brief([title(c) for c in cols]))
