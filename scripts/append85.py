"""按实测平面和轴线向单实体副本追加原生特征。默认仅离线预览。"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import threading
import time

if __name__ == "__main__" and sys.flags.safe_path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from assembly import digest, require
from edit_plan import _read
import select84_io
from select84_geometry import geometry
from zw3d import write_json


HELP = """以下参数接在 quick.py 后，直接运行 append85.py 时省略 --append。
示例（单位 mm，角度用度）
  --append 齿轮.stp --say "X=15面 PCD80 均布6个D3通孔 错开30度"
  --append 单件.stp --say "顶面 局部(18,0) D5通孔" --name 定位孔
  --append 上轮 --say "顶面 以D32孔为中心 环槽外径46内径38深2"
  --append 支架.Z3PRT --say "顶面 局部(20,0) D6通孔 平底沉孔D12深4"
  --append 支架.Z3PRT --say "顶面 局部(0,0) 矩形凸台长16宽8高3"
  --append 支架.Z3PRT --say "顶面 局部(0,0) 长圆槽长20宽6深3"
  --append 支架.Z3PRT --say "顶面 局部(-12,0) D3通孔 直线阵列3个 步距(12,0)"
  --append 支架.Z3PRT --say "顶面 局部(12,0) D3通孔 关于U=0镜像"
  --append 支架.Z3PRT --say "顶面 全部4条直边圆角R1"

每轮在一个面上追加同类特征，共 1 至 64 处。直边倒角需两相邻平面垂直。
默认取面包围盒中心，可确认的圆面取外圆中心。也可指定唯一孔轴或外圆轴。
X、Y、Z 面的局部 U/V 分别沿 +Y/+Z、+Z/+X、+X/+Y，正负端一致。
起角从 +U 朝 +V 计算。错开角相对已有孔圈。执行前请核实图样和尺寸。
离线预览只用已有几何记录。执行请加 --out 新目录 --execute，只修改副本。
外来单件首轮加 --name 并保留完整作业。命名后续改用 --next 上轮 --do "定位孔孔径改为5.5"。
斜面、沉头、倒角及定位详见 references/append85.md。
"""


def _regular(path):
    require(path.is_file() and not path.is_symlink() and path.resolve() == path
            and path.stat().st_size, "缺少普通文件或路径中有链接 " + path.name)


def _record(path):
    _regular(path)
    require(path.stat().st_size <= 32_000_000, "上轮记录过大")
    data = _read(path)[0]
    require(isinstance(data, dict), "作业记录格式无效")
    return data


def _leaf(name):
    require(isinstance(name, str) and name.isprintable() and not re.search(r'[:/\\]', name)
            and Path(name).suffix.lower() == ".z3prt" and not Path(name).is_reserved(),
            "需要独立 Z3PRT 文件名")
    return Path(name)


def source(path):
    """Accept a standalone file, a V8.4 selection, or one hash-bound part in pack."""
    root = Path(os.path.abspath(path))
    if not root.is_dir():
        _regular(root)
        require(":" not in root.name and root.name.isprintable(), "请核对源文件名")
        return select84_io.source(root)
    require(root.resolve() == root, "上轮作业路径中有链接")
    if root.name.casefold() == "pack":
        root = root.parent
    if (root / "select84.json").is_file():
        result = select84_io.source(root)
        file, stamp, generation, part, state, _ = result
        _leaf(part.name)
        _regular(file)
        if (root / "append85.json").is_file():
            data = _record(root / "append85.json")
            verified = _record(root / "verified.json")
            record = verified["parts"][part.name]
            require(verified["mode"] == "append85" and verified["passed"] is True
                    and verified["files_sha256"][part.name] == stamp
                    and state["status"] == "edited" and state["slot"] == "pack"
                    and generation > 0 and state["parent_sha256"] == record["source_sha256"] != stamp
                    and all(data[k] == v for k, v in state.items())
                    and data["operations"] == record["operations"]
                    and state["selected"] == record["geometry_references"],
                    "上轮追加记录与零件、选择或重开记录不符")
        return result
    verified = _record(root / "verified.json")
    hashes = verified["files_sha256"]
    parts = [name for name in hashes if name.lower().endswith(".z3prt")]
    require(verified.get("passed", True) is True and len(parts) == 1
            and not any(name.lower().endswith(".z3asm") for name in hashes)
            and verified.get("mode") not in ("append85", "select84"),
            "请提供已验证的单件作业目录，或直接指定独立零件文件")
    part = _leaf(parts[0])
    file = root / "pack" / part
    _regular(file)
    stamp, generation = digest(file), 0
    require(stamp == hashes[part.name], "上轮零件已改变，请重新定位")
    if (root / "direct.json").is_file():
        previous = _record(root / "direct.json")
        generation = previous["round"]
        require(previous["file"] == part.name and previous["sha256"] == stamp
                and type(generation) is int and 0 < generation < 10**8, "直接编辑记录与零件不符")
    return file, stamp, generation, part, None, None


def reply(token, plan):
    """Only send the measured coordinates and dimensions. No commands or SDK IDs."""
    if plan.get("inclined"):
        from inclined86 import reply_inclined
        return reply_inclined(token, plan)
    ops = plan["operations"]
    require(re.fullmatch("[a-f0-9]{40}", token) and 1 <= len(ops) <= 64, "会话或追加数量无效")
    packet = bytearray(token.encode("ascii") + struct.pack("<i", len(ops)))
    for o in ops:
        values = (o["kind"], o["axis"], o["sign"], *o["p"], o["length"], o["width"],
                  o["depth"], o["angle"], o["chamfer"], o["through"])
        require(len(values) == 12 and all(math.isfinite(x) and abs(x) <= 1.e7 for x in values)
                and o["kind"] in range(1, 11) and o["axis"] in range(3) and o["sign"] in (-1, 1)
                and o["through"] in (0, 1), "追加参数无效")
        packet.extend(struct.pack("<12d", *values))
    return bytes(packet)


def session(native, work, build, request, state, replay_item=None):
    """Resolve on the live scan, then bind that exact reply to the final callback."""
    from geometry85 import resolve
    name, token = build[1:3]
    log = work / "read.log"
    finished = threading.Event()
    errors, sent = [], []

    def choose():
        marker = f"ready85\t{name}".encode("ascii")
        while not finished.wait(.05):
            try:
                with log.open("rb") as f:
                    f.seek(max(0, log.stat().st_size - 128))
                    if marker not in f.read().splitlines():
                        continue
                    f.seek(0)
                    raw = f.read()
            except (FileNotFoundError, PermissionError):
                continue
            packet = token.encode("ascii") + struct.pack("<i", 0)
            try:
                rows = [s.split("\t") for s in raw.decode("mbcs").splitlines()]
                require(len(rows) > 2 and rows[0][:2] == ["session", name] and rows[0][3:] == [token]
                        and rows[1] == ["begin", name] and rows[-1] == ["ready85", name]
                        and not any(r[0] in ("session", "begin", "end", "error", "ready85")
                                    for r in rows[2:-1]), "会话标识或实测记录不符")
                plan = resolve(request, geometry(rows), state)
                if replay_item:
                    from chain86 import check_plan
                    check_plan(replay_item, plan)
                packet = reply(token, plan)
                sent.append(packet)
            except Exception as exc:
                errors.append(exc)
            try:
                temp = work / "targets85.tmp"
                with temp.open("xb") as f:
                    f.write(packet)
                temp.rename(work / "targets85.bin")
            except OSError as exc:
                errors.append(exc)
            return

    reader = threading.Thread(target=choose, name="geometry85", daemon=True)
    reader.start()
    try:
        rows = native.execute(work, *build)
    except RuntimeError as exc:
        if errors:
            raise errors[0] from exc
        if log.is_file():
            for line in reversed(log.read_text("mbcs", errors="replace").splitlines()):
                if line.startswith("blocked\t"):
                    raise ValueError("几何不适用，未交付。" + line[8:168]) from exc
        raise
    finally:
        finished.set()
        reader.join(timeout=2)
    if errors:
        raise errors[0]
    require(not reader.is_alive() and rows.count(["ready85", name]) == 1
            and not any(r[0] in ("blocked", "error") for r in rows), "追加会话未完整结束")
    old = geometry(rows)
    plan = resolve(request, old, state)
    require(sent == [reply(token, plan)], "会话结束时实测工序与发送内容不一致")
    return rows, old, plan


def _save(work, part, stamp, generation, say, plan, geo, selected, record, hashes, names=None, chain_sha=None):
    data = dict(sha256=hashes[part.name], status="edited", selected=selected, candidates=[], **(names or {}))
    cache = work / "geometry84.json"
    with cache.open("x", encoding="utf-8") as f:
        json.dump(dict(**geo, **data), f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    receipt = dict(schema=1, file=part.name, slot="pack", parent_sha256=stamp, round=generation+1,
                   say=say, summary=plan["summary"], total=len(selected), geometry_sha256=digest(cache), **data)
    write_json(work / "select84.json", receipt)
    extra = {"chain86_sha256": chain_sha} if chain_sha else {}
    write_json(work / "append85.json", dict(receipt, operations=plan["operations"], frame=plan["frame"], **extra))
    record.update(source_sha256=stamp, operations=plan["operations"], geometry_references=selected)
    write_json(work / "verified.json", dict(mode="append85", passed=True, parts={part.name: record},
                                           files_sha256=hashes, **extra))


def run(args, request, *, replay=None):
    start = time.perf_counter()
    file, stamp, generation, part, state, cached = source(args.part)
    import chain86
    name = getattr(args, "name", None)
    if name is not None:
        import select84, select84_names
        name = args.name = select84.selection_name(name)
        select84_names.check_name(name, [request], state)
    if replay:
        chain, edit, final = replay
    else:
        chain = chain86.prepare(args.part, stamp, request, name)
        edit, final = None, True
    if request.get("prior") or {"previous", "candidate"}.intersection(request.get("query", {})):
        require(state, "引用上轮目标时请指定含 select84.json 的完整作业目录")
    if not args.execute:
        if cached:
            from geometry85 import resolve
            msg = resolve(request, cached, state)["summary"] + "，依据上轮几何预览"
        else:
            msg = args.say[:160] + "，执行时按实测几何定位"
        print(f"预览 {file.name} | {msg}。未启动中望。")
        return 0

    import native
    from verify85 import verify
    out = args.out or Path(time.strftime("zw_%Y%m%d_%H%M%S"))
    work = out.absolute()
    prepared = bool(replay and final)
    if prepared:
        require(work.is_dir() and sorted(p.name for p in work.iterdir()) == ["_replay"]
                and (work / "_replay").resolve() == work / "_replay", "重放作业目录已变化")
    require((prepared or not os.path.lexists(work)) and work.resolve() == work and work.name.casefold() != "pack",
            "请选择未使用的普通目录，不能命名为 pack")
    native.resolve_tools()
    converting = file.suffix.lower() != ".z3prt"
    require(len(part.name.encode("mbcs")) <= 120 and len(str(work).encode("mbcs")) < 152,
            "请缩短路径或检查文件名")
    header = select84_io.header(part, True, args.step, converting, native.literal)
    if not prepared:
        work.mkdir(parents=True, exist_ok=False)
    (work / "trial").mkdir()
    trial = work / "trial" / part.name
    copy = work / "input.stp" if converting else trial
    with file.open("rb") as src, copy.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    require(digest(copy) == stamp, "副本与原文件不符")
    write_json(work / "plan.json", dict(mode="append85", file=file.name, source_sha256=stamp,
                                        say=args.say, request=request))
    begin = time.perf_counter()
    build = native.build(work, "append85", header)
    built = time.perf_counter()
    rows, old, plan = session(native, work, build, request, state, edit)
    end = time.perf_counter()
    new = geometry(rows, "after")
    selected, record = verify(rows, plan, old, new)
    require(digest(file) == stamp and (not converting or digest(copy) == stamp), "原文件或 STEP 副本已变化")
    files = [trial] + ([trial.with_suffix(".stp")] if args.step else [])
    for path in files:
        _regular(path)
    hashes = {f.name: digest(f) for f in files}
    require(hashes[part.name] != stamp, "追加操作未保存")
    import select84_names as labels
    names,note=labels.carry(state,old,new,[],selected if name else [],name)
    if names:
        others = {k:v for k,v in names.get("names", {}).items() if k != name}
        plan["summary"] += note + labels.brief(others)
    chain_sha = chain86.capture(work, chain, args, request, plan, stamp, hashes[part.name],
                                part, edit, final)
    _save(work, part, stamp, generation, args.say, plan, new, selected, record, hashes, names, chain_sha)
    secs = round(time.perf_counter() - start, 3)
    write_json(work / "quick.json", dict(sessions=1, seconds=secs, compile=round(built-begin, 3),
                                         session=round(end-built, 3), operations=len(plan["operations"]),
                                         status="edited"))
    pending = work / "pending"
    pending.mkdir()
    for path in files:
        dest = pending / path.name
        path.rename(dest)
        require(digest(dest) == hashes[path.name], "交付文件在核验后改变")
    pending.rename(work / "pack")
    print(f"{part.stem} 第{generation+1}轮 {plan['summary']}，已重开，{secs:g} 秒 | {out/'pack'}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="quick.py --append", description=__doc__, epilog=HELP,
                                formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    p.add_argument("part", type=Path, help="独立 Z3PRT、单件 STEP 或上轮作业目录")
    p.add_argument("--say", required=True, help="目标面、位置及本轮追加的尺寸")
    p.add_argument("--name", help="为本次追加项命名，后续可按名称改尺寸")
    p.add_argument("--step", action="store_true", help="同时导出 STEP")
    p.add_argument("--out", type=Path, help="新作业目录，默认 zw_时间戳")
    p.add_argument("--execute", action="store_true", help="对副本执行原生追加并重开验证")
    argv = list(sys.argv[1:] if argv is None else argv)
    for i in range(len(argv)-2, -1, -1):
        if argv[i] == "--say" and re.match(r"-[XYZxyz]", argv[i+1]):
            argv[i:i+2] = ["--say=" + argv[i+1]]
    args = p.parse_args(argv)
    from geometry85 import parse
    return run(args, parse(args.say))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, AttributeError, ImportError) as exc:
        sys.exit("未完成。" + str(exc)[:280])
