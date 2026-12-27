"""在零件副本中一次查参或改尺寸。不给 --execute 时只在本地预览。"""
import argparse
import math
from pathlib import Path
import re
import sys
import time

from assembly import digest, require
from edit_plan import _read, TOKEN, ENCODING
from quick_lookup import resolve_part, resolve_driver, resolve_key, list_drivers, affected_variables
from turned import dimension
from zw3d import write_json


def _aliases(path):
    if not path:
        return {}, {}
    spec = _read(path)[0]
    require(isinstance(spec, dict) and not spec.keys()-{"parts", "drivers"}, "别名表只接受 parts 和 drivers")
    parts, drivers = spec.get("parts", {}), spec.get("drivers", {})
    require(isinstance(drivers, dict), "drivers 按原零件名分组")
    for group in [parts, drivers, *drivers.values()]:
        require(isinstance(group, dict) and len({k.strip().casefold() for k in group}) == len(group),
                "别名表分组不正确或名称重复")
        if group is not drivers:
            require(all(isinstance(v, str) and v.strip() for v in group.values()), "别名必须对应实际名称")
    return parts, {n.casefold(): a for n, a in drivers.items()}


class BuildDimensions(dict):
    """Reopened construction parameters. Detailed editability is confirmed live."""


def _readbacks(paths):
    """Index original and edited revisions separately. Never match a source by name alone."""
    cache = {}
    for path in paths:
        data = _read(path/"verified.json" if path.is_dir() else path)[0]
        require(isinstance(data, dict) and data.get("passed", True) is True, "请使用成功的原生改型记录")
        parts = data.get("parts", {"": data})
        require(isinstance(parts, dict) and parts, "缺少原生变量记录")
        for name, part in parts.items():
            require(isinstance(part, dict) and part.get("passed", True) is True, "改型记录未通过")
            if name and "nominal" in part and "before" not in part:
                item=part["nominal"]
                h=data["files_sha256"][name+".Z3PRT"]
                values=item["drivers_mm"]
                require(item["features"]>0 and item["volume_mm3"]>0 and isinstance(values,dict)
                        and all(TOKEN.fullmatch(k) and type(v) in (float,int) and math.isfinite(v)
                                for k,v in values.items()), "缺少新件尺寸回读")
                if values:
                    built=BuildDimensions({k:{"value":v} for k,v in values.items()})
                    prior=cache.setdefault(h,built)
                    require(all(k in prior and prior[k]["value"]==v for k,v in values.items()),
                            "同一版零件的回读互相矛盾")
                continue
            records = [(part["source_sha256"], part["before"])]
            if "after" in part:
                # Legacy edit jobs publish a single Z3PRT, possibly with a new name.
                hashes = [h for f, h in data["files_sha256"].items()
                          if f.lower().endswith(".z3prt") and (not name or f == name)]
                if len(hashes) == 1:
                    records.append((hashes[0], part["after"]))
            for h, snapshot in records:
                require(snapshot.get("features") and snapshot.get("bodies") and
                        isinstance(snapshot.get("variables"), dict), "改型记录缺少完整回读")
                variables = snapshot["variables"]
                if isinstance(cache.get(h),BuildDimensions):
                    require(all(k in variables and variables[k]["value"]==row["value"]
                                for k,row in cache[h].items()), "同一版零件的回读互相矛盾")
                    cache[h]=variables
                require(cache.setdefault(h, variables) == variables, "同一版本的参数记录互相矛盾")
    return cache


def _name(key, aliases):
    folded = key.casefold()
    name = next((v for k, v in aliases.items() if k.strip().casefold() == folded), key)
    require(TOKEN.fullmatch(name) and len(name.encode(ENCODING)) <= 31, "请给实际参数名或设置别名 " + key)
    return name


def _brief(path, variables, limit, aliases=None, param=None):
    built = isinstance(variables,BuildDimensions)
    if param:
        key=(resolve_key if built else resolve_driver)(variables,param,aliases)
        title=key if key==param else f"{param}({key})"
        print(f"{path.stem} {title}={variables[key]['value']:.12g} mm")
        return
    found = ([dict(name=k,value_mm=v["value"]) for k,v in variables.items()]
             if built else list_drivers(variables, limit=None))
    labels = {v.casefold():k for k,v in (aliases or {}).items()}
    found.sort(key=lambda row:row["name"].casefold() not in labels)
    rows = found if limit is None else found[:limit]
    def label(k):
        a=labels.get(k.casefold())
        return f"{a}({k})" if a else k
    values = "、".join(f"{label(row['name'])}={row['value_mm']:.12g}" for row in rows)
    desc="建模驱动" if built else "可改"
    print(f"{path.stem} {desc} {len(found)} 项（mm） {values}" +
          (" … 用 --all 展开" if len(rows) < len(found) else ""))


def plan(args):
    parts, drivers = _aliases(args.alias)
    edit = bool(args.changes)
    require(not (edit and args.show is not None), "查参与改值请分开，已知参数可直接改")
    require(edit or not args.step, "--step 用于导出改型件")
    root = args.source if args.source.is_dir() else args.source.parent
    paths = args.reuse or []
    if not paths and root.name.lower() == "pack" and (root.parent/"verified.json").is_file():
        # Only auto-use a quick job's own record. Assembly packs can also have a verified.json.
        job = root.parent
        if (job/"quick.json").is_file():
            paths = [job]
    cache = _readbacks(paths)
    groups = {}
    if edit:
        for text in args.changes:
            lhs, eq, raw = text.partition("=")
            require(eq and re.fullmatch(r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:mm)?", raw, re.I),
                    "用 参数=毫米数 或 零件.参数=毫米数 指定尺寸")
            part, dot, key = lhs.rpartition(".")
            path = resolve_part(args.source, part if dot else None, parts)
            groups.setdefault(path, []).append((key, dimension(float(raw.lower().removesuffix("mm")))))
    else:
        for part in args.show or [None]:
            groups[resolve_part(args.source, part, parts)] = []
    items, notes = [], []
    for path, requests in groups.items():
        h = digest(path)
        variables = cache.get(h)
        aliases = drivers.get(path.stem.casefold(), {})
        built = isinstance(variables,BuildDimensions)
        if args.reuse and variables is None:
            raise ValueError(path.name + " 与指定记录版本不符，去掉 --reuse 可重新读取")
        if not edit and variables is not None:
            _brief(path, variables, None if args.all else 8, aliases, args.param)
            continue
        expected, targets, seen = {}, {}, set()
        for key, value in requests:
            lookup = resolve_key if built else resolve_driver
            k = (lookup(variables, key, aliases) if variables is not None else _name(key, aliases))
            require(k.casefold() not in seen, path.stem + " 重复指定 " + k)
            seen.add(k.casefold())
            if variables is not None:
                old = variables[k]["value"]
                if abs(old-value) <= 1e-7:
                    notes.append(f"{path.stem}.{k} 已是 {value:g} mm，跳过")
                    continue
                expected[k] = old
            targets[k] = value
        if edit and not targets:
            continue
        items.append(dict(source=str(path), source_sha256=h, set_mm=targets, before_mm=expected))
        if not args.execute:
            if edit:
                changes = "、".join(f"{k} {expected[k]:.12g}→{v:.12g}" if k in expected
                                    else f"{k}→{v:.12g}" for k, v in targets.items())
                impact = (f"公式关联 {len(affected_variables(variables, targets))} 项"
                          if variables is not None and not built else "执行时确认原值与可写性")
                notes.append(f"{path.stem}  {changes} mm，{impact}")
            else:
                notes.append(f"{path.name}  待原生读取")
    for line in notes:
        print(line)
    return items


def run_native(items, args, run):
    import native
    import quick_batch
    require(not run.exists() and run.resolve() == run and not run.is_symlink(),
            "请指定未用过的输出目录，路径中不能有链接或 ..")
    require(len(str(run).encode(ENCODING)) < 152, "请缩短输出目录路径")
    native.resolve_tools()
    request = quick_batch.prepare(items, run, export_step=args.step)
    write_json(run/"plan.json", request)
    job = native.build(run, "quick_batch", quick_batch.header(request, native.literal))
    try:
        rows = native.execute(run, *job)
    except RuntimeError as exc:
        log = run/"read.log"
        if log.is_file():
            for line in log.read_text(ENCODING, errors="replace").splitlines():
                if line.startswith("blocked\tdriver\t"):
                    raise ValueError(" ".join(line.split("\t")[2:]) +
                                     " 名称、可写性或原值不符，也可能目标值已相同。可用 --show 查参") from exc
        raise
    result = quick_batch.verify(request, run, rows)
    write_json(run/"verified.json", result)
    return result


GUIDE = """默认预览
--examples / --example 10.2 / --batch -h
新建 --do "原生参数板80×60×8，通孔(0,0)D10" --sketch 图.html
重建 --from-step 件.stp --sketch 图.html
接图 --design-file 设计.txt
追加 --on 件.stp --do "顶面 局部(8,0) D5通孔" --name 甲孔
续改 --next 上轮 --do "甲孔孔径改为6" --then "甲孔孔径加1"
混合 --hybrid -h
读图 --dxf 板.dxf --layers
原位 --import 整机.stp
试装 --fit 整机.stp
看图 --view 新 --out 图.html
查参 --index 上轮 / --append -h"""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0]=="--brief":
        import brief85
        return brief85.once(argv[1:])
    if argv and argv[0]=="--batch":
        import batch98
        return batch98.main(argv[1:])
    if argv and argv[0]=="--example":
        import example97
        argv=example97.expand(argv)
    if list(argv)==["--examples"]:
        import example97
        print(example97.listing())
        return 0
    if argv and argv[0]!="--live" and any(
            a.partition("=")[0] in ("--from-step","--design-file","--save-design","--turn-step","--turn-text","--turn-file","--ocp-python") for a in argv):
        import turn_cli94
        return turn_cli94.main(argv)
    if argv and argv[0]=="--plate":
        import plate90
        return plate90.main(argv[1:])
    if argv and argv[0]=="--dxf":
        import dxf88
        return dxf88.main(argv[1:])
    if argv and argv[0] in ("--sketch","--do","--next") and any(
            a.partition("=")[0]=="--sketch" for a in argv):
        import sketch_cli88
        return sketch_cli88.main(argv)
    if argv and argv[0]=="--view":
        import view86
        return view86.main(argv[1:])
    help_only = len(argv)==2 and argv[1] in ("-h","--help")
    if argv and argv[0]=="--index" and (len(argv)==1 or help_only):
        print(GUIDE)
        return 0
    if help_only and argv[0]=="--next":
        print('续改用 --next 上轮 --do "中心孔改为34"。更多示例见 --index。下列为旧式参数用法。')
        import continuity
        return continuity.main(argv[1:])
    if help_only and argv[0] in ("--on","--do"):
        import do85
        return do85.main(argv[1:])
    if len(argv)>1 and argv[0] in ("--next","--on","--index","--handoff"):
        from flow86 import latest
        argv = [argv[0],latest(argv[1]),*argv[2:]]
    if argv and (argv[0] in ("--on","--do") or (argv[0]=="--next" and "--do" in argv[2:])):
        if "--then" in argv or any(v.startswith("--then=") for v in argv):
            from flow86 import sequence
            return sequence(argv)
        import do85
        return do85.main(argv)
    if argv and argv[0]=="--append":
        import append85
        return append85.main(argv[1:])
    if len(argv)>=2 and argv[0] in ("--index","--next"):
        root=Path(argv[1])
        if root.name.casefold()=="pack":root=root.parent
        import plate_words90
        if plate_words90.is_job(root):
            if argv[0]=="--index":
                require(len(argv)==2 or len(argv)==4 and argv[2]=="--focus","查板用 --index 上轮 [--focus 孔1]")
                print(plate_words90.summary(root,argv[3] if len(argv)==4 else ""))
                return 0
            if argv[2:3]==["--say"] and len(argv)>=4:
                return main(["--next",str(root),"--do",*argv[3:]])
            import plate90
            return plate90.main(["--next",str(root),*argv[2:]])
    if len(argv)==2 and argv[0]=="--index":
        previous=Path(argv[1])
        require(previous.is_dir(),"--index 查结构需给上轮完整作业目录。只看用法请省略目录")
        if previous.name.casefold()=="pack":previous=previous.parent
        if (previous/"chain86.json").is_file():
            import chain86
            print(chain86.summary(previous))
            return 0
        if (previous/"select84.json").is_file():
            from select84_io import source
            leaf,_,_,_,choice,_=source(previous)
            msg=choice["summary"]
            require(isinstance(msg,str) and msg.isprintable(),"选择摘要有误")
            print(f"{leaf.stem} {msg[:220]}")
            return 0
        if (previous/"verified.json").is_file() and (previous/"input.json").is_file():
            import json
            state=json.loads((previous/"verified.json").read_text("utf-8-sig"))
            if isinstance(state,dict) and state.get("resume84")==1:
                from handoff83 import Bundle
                print(Bundle(previous).inspect())
                return 0
    if argv and argv[0]=="--live":
        import live84
        return live84.main(argv[1:])
    if argv and argv[0]=="--select":
        import select84
        return select84.main(argv[1:])
    if argv and argv[0]=="--resume":
        import resume84
        return resume84.main(argv[1:])
    if len(argv)>1 and argv[0]=="--next":
        path=Path(argv[1])
        if path.name.casefold()=="pack":path=path.parent
        if (path/"select84.json").is_file():
            import select84
            return select84.main([str(path),*argv[2:]])
    if argv and argv[0]=="--locate":
        import locate83
        return locate83.main(argv[1:])
    if argv and argv[0]=="--handoff":
        import handoff83
        return handoff83.main(argv[1:])
    if argv and (argv[0]=="--library" or argv[0]=="--next" and "--group" in argv[2:]):
        import library83
        return library83.main(argv)
    if len(argv)>=3 and argv[0] in ("--next","--index"):
        root=Path(argv[1])
        if root.name.casefold()=="pack":root=root.parent
        if (root/"input.json").is_file() and (root/"module.json").is_file():
            import holes83
            if holes83.handles(argv):return holes83.main(argv)
    if argv and argv[0] in ("--index","--next","--family"):
        import language83
        if argv[0]=="--index":return language83.main(argv)
        argv=language83.route(argv) or argv
    if argv and argv[0]=="--parametric":
        import drive83
        return drive83.main(argv[1:])
    if argv and argv[0]=="--path":
        import path83
        return path83.main(argv[1:])
    if len(argv)>1 and argv[0]=="--next":
        root=Path(argv[1])
        if root.name.casefold()=="pack":root=root.parent
        if (root/"family.json").is_file():
            import config82
            return config82.main(["--next",str(root),*argv[2:]])
        meta=root/"verified.json"
        if meta.is_file() and meta.stat().st_size<=2000000:
            from json import loads
            flags=loads(meta.read_text("utf-8-sig"))
            if isinstance(flags,dict) and flags.get("mode")=="path83":
                import path83
                return path83.main(["--next",str(root),*argv[2:]])
            if isinstance(flags,dict) and flags.get("drive83")==1:
                import drive83
                return drive83.main(["--next",str(root),*argv[2:]])
            if isinstance(flags,dict) and "variants" in flags and "plan_sha256" in flags and (root/"plan.json").is_file():
                import hybrid
                return hybrid.main(["--next",str(root),*argv[2:]])
    if argv and argv[0]=="--hybrid":
        import hybrid
        return hybrid.main(argv[1:])
    if argv and argv[0]=="--family":
        import config82
        return config82.main(argv[1:])
    if argv and argv[0]=="--module":
        import modules82
        return modules82.main(argv[1:])
    if argv and argv[0] in ("--next","--compact") and "--then" in argv:
        import series82
        return series82.main(argv)
    if (argv and argv[0]=="--compact") or (len(argv)>1 and argv[0]=="--say"
            and re.match(r"^\s*零件[^;；\n]+[;；\n]\s*材料",argv[1]) and "--data" not in argv):
        import compact_model
        return compact_model.main(argv[1:])
    if argv and argv[0]=="--direct":
        import direct_edit
        return direct_edit.main(argv[1:])
    if argv and argv[0]=="--next" and len(argv)>1 and (Path(argv[1])/"direct.json").is_file():
        import direct_edit
        return direct_edit.main(argv[1:])
    if argv and argv[0]=="--fit":
        import fit
        return fit.main(argv)
    if argv and argv[0]=="--import":
        import exchange
        return exchange.main(argv)
    if argv and (argv[0]=="--drawing" or (argv[0]=="--next" and len(argv)>1 and
                 (Path(argv[1])/"drawing_state.json").is_file())):
        import from_drawing
        return from_drawing.main(argv)
    if argv and argv[0]=="--design":
        import design
        return design.main(argv)
    if argv and argv[0]=="--next":
        import continuity
        return continuity.main(argv[1:])
    if argv and argv[0] in ("--say", "--make"):
        import quick_cn
        return quick_cn.main(argv, main, _aliases)
    if argv and argv[0] in ("--turn", "--assemble"):
        import quick_build
        return quick_build.main(argv[0][2:], argv[1:])
    p = argparse.ArgumentParser(prog="quick.py", description=__doc__, allow_abbrev=False,
        epilog="新建、追加、连续改型与混合建模示例见 --index。批量新建、轴套、定位装配见 --say -h、--turn -h、--assemble -h。")
    p.add_argument("source", type=Path, help="独立 .Z3PRT 或零件所在目录")
    p.add_argument("changes", nargs="*", help="参数=毫米数 或 零件.参数=毫米数，可同时指定多项")
    p.add_argument("--show", nargs="*", metavar="PART", help="只查指定的零件，可用唯一短名")
    p.add_argument("--all", action="store_true", help="查参时显示全部可写项")
    p.add_argument("--param", help="查参时只显示指定的一个驱动尺寸")
    p.add_argument("--alias", type=Path, help="可选的项目别名 JSON")
    p.add_argument("--reuse", type=Path, nargs="+", help="复用同一版零件的作业目录或 verified.json")
    p.add_argument("--step", action="store_true", help="同时导出试改件 STEP")
    p.add_argument("--out", type=Path, help="新作业目录，默认为当前目录下的 zw_时间戳")
    p.add_argument("--execute", action="store_true", help="需要时启动一次中望 3D 后台会话")
    args = p.parse_args(argv)
    require(not args.param or (not args.all and not args.changes),"单项查参请去掉改型值和 --all")
    start = time.monotonic()
    items = plan(args)
    if not items:
        print("已复用匹配记录，未启动中望。")
        return 0
    if not args.execute:
        print(f"预览 {len(items)} 件，未启动中望。确认后加 --execute。")
        return 0
    out = args.out or Path(time.strftime("zw_%Y%m%d_%H%M%S"))
    run = out.absolute()
    result = run_native(items, args, run)
    summary = {}
    for item in items:
        path = Path(item["source"])
        part = result["parts"][path.name]
        before = part["before"]["variables"]
        if not item["set_mm"]:
            aliases=_aliases(args.alias)[1].get(path.stem.casefold(),{})
            _brief(path, before, None if args.all else 8, aliases,args.param)
            summary[path.name] = list_drivers(before, limit=None)
            continue
        after = part["after"]["variables"]
        changes = {k: [before[k]["value"], after[k]["value"]] for k in item["set_mm"]}
        linked = [k for k in part["changed"] if k not in changes and before[k]["value"] != after[k]["value"]]
        summary[path.name] = dict(changes_mm=changes, linked=linked)
        pairs = "、".join(f"{k} {a:.12g}→{b:.12g}" for k, (a, b) in changes.items())
        print(f"{path.stem}  {pairs} mm，另有 {len(linked)} 项联动")
    elapsed = round(time.monotonic()-start, 2)
    write_json(run/"quick.json", dict(parts=summary, seconds=elapsed, sessions=1))
    print(f"1 次会话，{elapsed:g} 秒。" +
          (f"已重开 {len(items)} 件，结果在 {out/'pack'}" if args.changes else f"记录在 {out}"))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, AttributeError) as exc:
        message=str(exc)
        sys.exit("未完成，请核对输入或作业记录。" + (message if len(message)<=300 else message[:298]+"…"))
