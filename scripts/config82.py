"""Native parameter configurations on an isolated, single-solid Z3PRT copy."""
import argparse
import json
import math
from pathlib import Path
import re
import shutil
import sys
import time

from assembly import digest, require
from zw3d import write_json


def _name(s):
    require(isinstance(s, str) and re.fullmatch(r"[\w-]{1,31}", s)
            and len(s.encode("mbcs" if sys.platform == "win32" else "utf8")) <= 31,
            "配置或驱动名过长或包含特殊字符")
    return s


def _number(s):
    require(type(s) in (int, float, str), "需要数值")
    x = float(s)
    require(math.isfinite(x) and abs(x) <= 1e7 and abs(round(x, 7) - x) <= 1e-10,
            "尺寸或坐标超出范围，最多七位小数")
    return x


def _split(s, delim=","):
    return [x.strip() for x in s.split(delim)]


def parse_rows(text, cols=None, base=None, drop=None):
    """Patch existing rows, or inherit a complete, explicitly named sibling."""
    table = {k: dict(v) for k, v in (base or {}).items()}
    changed = set()
    if cols:
        require(len(cols) == len(set(cols)), "驱动名重复")
    for row in _split(text, ";") if text else ():
        left, _, right = row.partition(":")
        name, eq, parent = left.partition("=")
        name = _name(name.strip())
        require(name not in changed, "同一配置只能出现一次")
        changed.add(name)
        if eq:
            parent = _name(parent.strip())
            require(parent in table and name not in table, "请从已有配置复制到新名称")
        values = dict(table.get(parent if eq else name, {}))
        if "=" in right:
            keys = set()
            for item in _split(right):
                key, _, val = item.partition("=")
                key = _name(key.strip())
                require(key not in keys, "驱动重复")
                keys.add(key)
                values[key] = _number(val)
        elif right or not eq:
            items = _split(right)
            require(cols and len(cols) == len(items), "短行需提供 --cols，且列数一致")
            values.update(zip(cols, map(_number, items)))
        if not cols:
            cols = list(values)
        table[name] = values
    for name in _split(drop) if drop else ():
        require(name in (base or {}) and name in table and name not in changed, "只能移除上轮已有且本轮未修改的配置")
        del table[name]
    require(cols and 1 <= len(cols) <= 64 and 1 <= len(table) <= 128, "需要 1–128 个配置和 1–64 个驱动")
    require(len({k.casefold() for k in table}) == len(table) and
            len({k.casefold() for k in cols}) == len(cols), "配置或驱动名仅大小写不同")
    for key in cols:
        _name(key)
    for name, data in table.items():
        _name(name)
        require(set(data) == set(cols), f"{name} 缺少驱动或含未知列，新增行可用 新名=原名:驱动=值")
        for x in data.values():
            _number(x)
    return list(cols), table


def placements(text, table):
    items = []
    for entry in _split(text, ";") if text and text != "-" else []:
        key, _, xyz = entry.partition("@")
        coords = [_number(x) for x in _split(xyz)]
        require(key in table and 1 <= len(coords) <= 3, "请用 配置名@X,Y,Z 指定实例位置，删行后可用 --place - 取消试装")
        items.append([key, *(coords + [0.] * (3 - len(coords)))])
    require(len(items) <= 128, "最多 128 个实例")
    return items


def plan(args):
    old = {}
    prev = args.next
    if prev:
        prev = prev.resolve(strict=True)
        old = json.loads((prev / "family.json").read_text("utf-8-sig"))
        leaf = old["part"]
        require(old["format"] == 1 and Path(leaf).name == leaf, "上轮清单不适用")
        seed, latest = prev / "source" / leaf, prev / "pack" / leaf
        require(digest(latest) == old["part_sha256"] and digest(seed) == old["seed_sha256"],
                "种子或上轮模型已由外部修改，请重新选择基版")
        require(not args.cols or _split(args.cols) == old["columns"], "续改时不能改变原驱动列")
    else:
        seed = latest = args.source.absolute()
        leaf = seed.name
    for f in (seed, latest):
        require(f.resolve(strict=True) == f and not f.is_symlink() and f.is_file()
                and f.suffix.lower() == ".z3prt" and f.stat().st_size and f.name.isprintable()
                and ":" not in f.name and len(f.name.encode("utf-8")) <= 120, "请给出短文件名的独立原生零件")
    cols = old.get("columns") or (_split(args.cols) if args.cols else None)
    cols, table = parse_rows(args.rows, cols, old.get("rows"), args.drop)
    active = args.active or old.get("active") or next(iter(table))
    require(active in table, "当前配置不存在，请用 --active 选择")
    place = args.place if args.place is not None else old.get("place")
    parts = placements(place, table)
    resume = bool(prev and not args.drop)
    metadata = dict(format=1, part=leaf, seed_sha256=digest(seed), columns=cols,
                    rows=table, active=active, place=place)
    return metadata, parts, seed, latest if resume else seed, old if resume else {}


def header(data, parts, old, literal):
    cols, rows = data["columns"], data["rows"]
    names = list(rows)
    prev = old.get("rows", {})
    tags = ",".join("{" + literal(n) + f",{int(n in prev)},{int(prev.get(n) != rows[n])}" + "}" for n in names)
    values = ",".join("{" + ",".join(format(_number(rows[n][c]), ".15g") for c in cols) + "}" for n in names)
    refs = ",".join("{" + str(names.index(n)) + f",{x:.15g},{y:.15g},{z:.15g}" + "}" for n, x, y, z in parts)
    return (
        f'static const char *cfgPart={literal(data["part"])},*cfgAssembly="Family.Z3ASM";\n'
        f'static const bool cfgResume={int(bool(old))};\n'
        f'static const int nrows={len(names)},ncols={len(cols)},nplaces={len(parts)},cfgActive={names.index(data["active"])};\n'
        'static const char *cfgCols[]={' + ",".join(map(literal, cols)) + '};\n'
        'static Row82 cfgRows[]={' + tags + '};\n'
        'static const double cfgValues[][ncols]={' + values + '};\n'
        'static Place82 cfgPlaces[]={' + (refs or '{}') + '};\n')


def check_result(rows, data, parts):
    shapes, instances, cells = {}, [], {}
    for line in rows:
        if line[0] == "shape":
            shapes[line[1]] = dict(volume_mm3=float(line[2]), span_mm=list(map(float, line[3:])))
        elif line[0] == "cell":
            cells.setdefault(line[1], {})[line[2]] = float(line[3])
        elif line[0] == "instance":
            require(line[1] == data["part"], "装配引用的零件不同")
            instances.append([line[2], *map(float, line[3:])])
    require(set(shapes) == set(cells) == set(data["rows"]) and len(parts) == len(instances),
            "配置或装配回读不完整")
    for name, row in data["rows"].items():
        require(all(abs(cells[name][col] - value) < 1e-7 for col, value in row.items()), "配置尺寸不符")
    return dict(active=data["active"], shapes=shapes, dimensions_mm=cells, instances=instances)


def focus(previous, name, data):
    require(name in data["rows"], "没有该配置")
    stored = json.loads((previous / "verified.json").read_text("utf-8-sig"))
    cells = stored["dimensions_mm"][name]
    require(all(abs(cells[k] - v) < 1e-7 for k, v in data["rows"][name].items()), "配置与回读记录不一致")
    span = "×".join(f"{x:.7g}" for x in stored["shapes"][name]["span_mm"])
    values = "、".join(f"{k}={cells[k]:.12g}" for k in data["columns"][:8])
    if len(cells) > 8:
        values += f" 等{len(cells)}项"
    return f"{name}｜{values}｜包围 {span} mm（上轮回读）"


def main(argv=None):
    p = argparse.ArgumentParser(description="单文件原生配置表，默认离线预览")
    origin = p.add_mutually_exclusive_group(required=True)
    origin.add_argument("--source", type=Path)
    origin.add_argument("--next", type=Path)
    p.add_argument("--cols", help="按顺序给出逗号分隔的独立毫米变量")
    p.add_argument("--rows", help="A:直径=10,长度=60;B=A:长度=80")
    p.add_argument("--active")
    p.add_argument("--focus", help="离线查询 --next 上轮的指定配置")
    p.add_argument("--drop", help="从初始种子重建，排除指定行")
    p.add_argument("--place", help="A@0;B@100,0,0，传 - 取消上次试装")
    p.add_argument("--out", type=Path)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--compile", action="store_true")
    mode.add_argument("--execute", action="store_true")
    args = p.parse_args(argv)
    started = time.monotonic()
    if args.focus is not None:
        require(args.next and all(x is None for x in (args.cols, args.rows, args.drop, args.active, args.place, args.out))
                and not (args.compile or args.execute), "查询只需 --next 目录 --focus 配置名")
    data, parts, seed, latest, old = plan(args)
    if args.focus is not None:
        print(focus(args.next, args.focus, data))
        return 0
    brief = f'{len(data["rows"])} 配置 × {len(data["columns"])} 变量，当前 {data["active"]}，{len(parts)} 实例'
    if not (args.compile or args.execute):
        print(f"预览 {brief}，未启动中望。")
        return 0
    import native
    run = (args.out or Path(time.strftime("family_%Y%m%d_%H%M%S"))).absolute()
    require(not run.exists() and run.resolve() == run, "请选择未用过的输出目录")
    h = header(data, parts, old, native.literal)
    run.mkdir(parents=True)
    job = native.build(run, "config82", h)
    if args.compile:
        print("编译通过，未启动中望。")
        return 0
    for folder, model, key in (("source", seed, data["seed_sha256"]),
                               ("pack", latest, old.get("part_sha256", data["seed_sha256"]))):
        (run / folder).mkdir()
        target = run / folder / data["part"]
        shutil.copyfile(model, target)
        require(digest(target) == key, "复制时源模型变化")
    write_json(run / "plan.json", data)
    rows = native.execute(run, *job)
    verified = check_result(rows, data, parts)
    require(digest(seed) == data["seed_sha256"] and digest(latest) == old.get("part_sha256", data["seed_sha256"]),
            "执行时源模型发生变化")
    # Keep the application-generated backup next to the seed, outside delivery.
    for backup in (run/"pack").glob("*.z3bak"):
        if backup.is_file() and not backup.is_symlink():
            backup.rename(run/"source"/backup.name)
    data["part_sha256"] = digest(target)
    if parts:
        verified["assembly_sha256"] = digest(run / "pack" / "Family.Z3ASM")
    elapsed = round(time.monotonic() - started, 3)
    verified.update(seconds=elapsed, sessions=1, reopened=True, seed_rebuild=bool(args.drop))
    write_json(run / "verified.json", verified)
    write_json(run / "family.json", data)
    print(f"{brief}，重开通过，{elapsed:g} 秒 | {args.out or run.name}\\pack")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, RuntimeError, TypeError, KeyError, AttributeError) as exc:
        sys.exit("配置未完成。" + str(exc)[:300])
