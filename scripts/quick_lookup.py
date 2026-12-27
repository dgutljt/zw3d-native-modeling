"""Offline name lookup. The caller binds native readback to the source revision."""
from collections import Counter, defaultdict, deque
from collections.abc import Mapping
import math
import os
from pathlib import Path

from edit_plan import ENCODING, LITERAL, TOKEN
from assembly import require


def _fold(text):
    require(isinstance(text, str) and text.strip() and text.isprintable(), "请提供有效名称")
    return text.strip().casefold()


def _choose(names, query, aliases, *, part=False):
    """Alias targets must be exact. Never let an alias hide a different real name."""
    label = "零件" if part else "参数"
    key = _fold(query)
    names = list(names)
    if aliases is None:
        aliases = {}
    require(isinstance(aliases, Mapping), "别名应为名称到实际名的映射")
    targets = [_fold(v) for k, v in aliases.items() if _fold(k) == key]
    require(len(targets) <= 1, f"{label}别名重复，请核对 {query}")

    def exact(value):
        return [n for n in names if n.casefold() == value or
                (part and n.rsplit(".", 1)[0].casefold() == value)]

    direct = exact(key)
    matches = exact(targets[0]) if targets else direct
    if targets and direct and matches != direct:
        raise ValueError(f"{label}别名与实际名冲突，请核对 {query}")
    if part and not matches and not targets and not key.endswith(".z3prt"):
        matches = [n for n in names if key in n.rsplit(".", 1)[0].casefold()]
    require(matches, f"未找到{label} {query}，请核对名称或别名")
    return _unique(matches, label, query)


def _unique(names, label, query):
    if len(names) != 1:
        examples = "、".join(sorted(names, key=str.casefold)[:5])
        raise ValueError(f"{label} {query} 匹配 {len(names)} 项，请指定唯一名称（{examples}）")
    return names[0]


def resolve_part(source, part=None, aliases=None):
    """Resolve a standalone Z3PRT or a direct child of a flat package, without opening it."""
    source = Path(source)
    junction = hasattr(source, "is_junction") and source.is_junction()
    require(not source.is_symlink() and not junction, "请使用独立文件或目录")
    if source.is_dir():
        with os.scandir(source) as entries:
            names = [e.name for e in entries if e.name.casefold().endswith(".z3prt")
                     and (e.is_file(follow_symlinks=False) or e.is_symlink())]
        require(names, "本层目录没有 Z3PRT 零件")
        base = source
    else:
        require(source.suffix.casefold() == ".z3prt", "请指定 Z3PRT 文件或平铺目录")
        names, base = [source.name], source.parent
    name = (_unique(names, "零件", "") if part is None
            else _choose(names, part, aliases, part=True))
    path = base / name
    require(not path.is_symlink() and path.is_file() and path.stat().st_size,
            f"请使用独立且非空的零件文件 {name}")
    return path.resolve(strict=True)


def resolve_key(variables, key, aliases=None):
    """Exact case-insensitive match for hints or readbacks. Does not grant write access."""
    return _choose(variables, key, aliases)


def _writable(name, row):
    if not isinstance(row, Mapping) or row.get("editable_mm") is not True:
        return False
    sdk, value, expr = (row.get(k) for k in ("sdk_type", "value", "expression"))
    if (sdk != [0, 1, 1] or any(type(i) is not int for i in sdk)
            or type(value) not in (int, float) or not math.isfinite(value)
            or not isinstance(expr, str) or not TOKEN.fullmatch(name)):
        return False
    try:
        if len(name.encode(ENCODING)) > 31:
            return False
    except UnicodeEncodeError:
        return False
    literal = LITERAL.fullmatch(expr.strip())
    return expr == "" or bool(literal and abs(float(literal[1]) - value) <= 1e-7)


def resolve_driver(variables, key, aliases=None):
    """Resolve an independent SDK-confirmed length driver in before/after.variables."""
    name = resolve_key(variables, key, aliases)
    require(_writable(name, variables[name]), f"{name} 不是已确认可写的独立毫米参数")
    return name


def _followers(variables):
    """Trace references only. No evaluation or prediction of changed geometry."""
    graph = defaultdict(set)
    for name, row in variables.items():
        expr = row.get("expression") if isinstance(row, Mapping) else None
        if isinstance(expr, str) and expr and not LITERAL.fullmatch(expr.strip()):
            for key in TOKEN.findall(expr):
                if key in variables:
                    graph[key].add(name)
    return graph


def _downstream(graph, keys):
    todo = deque(keys)
    seen = set(todo)
    result = []
    while todo:
        for child in sorted(graph.get(todo.popleft(), ())):
            if child not in seen:
                seen.add(child)
                todo.append(child)
                result.append(child)
    return result


def affected_variables(variables, drivers):
    """Return direct and transitive formula followers without the supplied keys."""
    if isinstance(drivers, str):
        drivers = [drivers]
    keys = [resolve_key(variables, k) for k in drivers]
    return _downstream(_followers(variables), keys)


def list_drivers(variables, limit=8):
    """Show the most connected editable drivers first. Pass limit=None for all."""
    require(limit is None or (type(limit) is int and limit >= 0), "数量需为非负整数")
    counts = Counter(k.casefold() for k in variables)
    graph = _followers(variables)
    rows = [dict(name=k, value_mm=float(row["value"]),
                 affected_count=len(_downstream(graph, [k])))
            for k, row in variables.items() if counts[k.casefold()] == 1 and _writable(k, row)]
    rows.sort(key=lambda r: (-r["affected_count"], r["name"].casefold()))
    return rows[:limit]
