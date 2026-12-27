"""在独立 STEP 或 Z3PRT 副本上用实测几何定位并改型。"""
import argparse
import math
from pathlib import Path
import re
import shutil
import time

import direct_edit
from assembly import digest, require
from zw3d import write_json

NUM = r"(?:\d+(?:\.\d{1,6})?|\.\d{1,6})"
FACE = r"(法兰外端面|[+-][XYZ](?:端面|平面|面))"
BORE = re.compile(rf"(内孔|孔径|内径|中心孔)(?:直径)?(扩大到|扩大至|缩小到|缩小至|改为|改成|扩大|增大|增加|缩小|减小|减少)[DØΦ]?({NUM})")
MOVE = re.compile(rf"{FACE}(向外|向内|外|内)(?:移|移动|平移)({NUM})")
DRILL = re.compile(rf"{FACE}(?:中心|距轴心([+-][XYZ])({NUM}))(?:打|钻|新增|追加)?(?:直径)?[DØΦ]?({NUM})通孔")
HOLE = re.compile(rf"{FACE}(?:中心|距轴心([+-][XYZ])({NUM}))(?:打|钻|新增|追加)?通孔(?:直径)?[DØΦ]?({NUM})")


def positive(s):
    require(len(s) <= 16 and .0002 < float(s) <= 1.e6, "请核对尺寸或位移，单位为毫米")
    return float(s)


def parse(text):
    require(isinstance(text, str) and 0 < len(text) <= 512, "请说明需要改动的部位和尺寸")
    text = re.sub(r"[ \t]|毫米|MM", "", text.strip().upper()).replace("＋", "+").replace("－", "-")
    result = []
    for phrase in re.split(r"[;；,，、\n]", text):
        bore = BORE.fullmatch(phrase)
        shift = MOVE.fullmatch(phrase)
        drill = DRILL.fullmatch(phrase) or HOLE.fullmatch(phrase)
        axis, sign, offset_axis, offset, relative = -1, 0, -1, 0., 0
        if bore:
            label, verb, value = bore.groups()
            kind = 2
            relative = 1 if verb in ("扩大", "增加", "增大") else -1 if verb in ("缩小", "减少", "减小") else 0
            if not relative:
                relative = 2 if verb.startswith("扩大") else -2 if verb.startswith("缩小") else 0
        else:
            require(shift or drill, "请写“内孔扩大0.4，法兰外端面向外移0.5”或“+Z端面中心打通孔D6”")
            if shift:
                label, direction, value = shift.groups()
                kind, relative = 1, 1 if direction.endswith("外") else -1
            else:
                label, radial, gap, value = drill.groups()
                kind = 3
                if radial:
                    offset_axis = "XYZ".index(radial[-1])
                    offset = positive(gap) * (1 if radial[0] == "+" else -1)
                require(bool(radial) == label.startswith("法兰"), "法兰打孔须给出距轴心的方向和距离，普通端面仅支持面包围盒中心")
            if not label.startswith("法兰"):
                axis, sign = "XYZ".index(label[1]), 1 if label[0] == "+" else -1
        op = dict(kind=kind, axis=axis, sign=sign, relative=relative, value=positive(value),
                  offset_axis=offset_axis, offset=offset)
        require(not any((p["kind"], p["axis"], p["sign"]) == (kind, axis, sign) for p in result),
                "同一目标请合并为一次改动")
        result.append(op)
    require(len(result) <= 4 and all(x["kind"] != 3 for x in result[:-1]),
            "每次最多四项，新增通孔须放在最后")
    return result


def source(path):
    if not path.is_dir() and path.suffix.lower() in (".stp", ".step"):
        import exchange
        require(path.is_file() and not path.is_symlink() and path.stat().st_size,
                "请指定独立 STEP 零件")
        require(not exchange.index(path), "--on 仅改单件。整机 STEP 保留原位拆件用 --import 原文件。"+exchange.FIT_HINT)
        part = Path(exchange.step_extract._file(path.stem, 1, set())).with_suffix(".Z3PRT")
        return path.resolve(strict=True), digest(path), 0, part
    original, fingerprint, last = direct_edit.source(path)
    return original, fingerprint, last["round"] if last else 0, Path(original.name)


def header(part, requests, export, converting, literal):
    # direct_edit.inc declares DirectOp before including this generated header.
    rows = ["static const bool preserveName=true;",
            "static const char* partLeaf=" + literal(part.name) + ";",
            "static const char* stepLeaf=" + (literal(part.with_suffix(".stp").name) if export else "NULL") + ";",
            "static const char* stepMaterial=" + (literal("待定") if converting else "NULL") + ";",
            "static constexpr Request83 requests[]={"]
    for r in requests:
        rows.append("{" + ",".join(str(r[k]) for k in ("kind", "axis", "sign", "relative", "value", "offset_axis", "offset")) + "},")
    return "\n".join(rows + ["};", "static DirectOp directOps[sizeof(requests)/sizeof(requests[0])]={};"])


def decode(rows, requests):
    resolved = [r[1:] for r in rows if r[0] == "resolved83"]
    require(len(resolved) == len(requests), "实测定位记录不完整")
    ops, refs = [], []
    for index, (req, data) in enumerate(zip(requests, resolved)):
        i, axis, sign, before, target, x, y, z = data
        axis, sign, before, target = int(axis), int(sign), float(before), float(target)
        point = list(map(float, [x, y, z]))
        kind, direction, value = req["kind"], req["relative"], req["value"]
        require(int(i) == index and axis in range(3) and all(math.isfinite(v) for v in point + [before, target])
                and sign in ((0,) if kind == 2 else (-1, 1)) and
                (req["axis"] == -1 or (req["axis"], req["sign"]) == (axis, sign)), "定位轴向与要求不符")
        expected = value
        if kind == 1:
            expected = before + sign * direction * value
        if kind == 2 and abs(direction) == 1:
            expected = before + direction * value
        if kind == 2 and abs(direction) == 2:
            require((target - before) * direction > 0, "目标孔径与要求的方向不符")
        require(abs(target - expected) < 1.e-6 and (kind == 1 or target > .0002)
                and abs(target - before) > .0002, "目标尺寸与要求不符")
        ops.append(dict(kind=kind, axis=axis, side=1 if kind == 2 else 0,
                        point=None if kind == 1 else point, before=before, to=target))
        refs.append(dict(axis="XYZ"[axis], outward=sign, anchor_mm=point))
    return ops, refs


def verify(rows, requests):
    ops, refs = decode(rows, requests)
    result = direct_edit.verify(rows, ops)
    old, new = (result[key]["bodies"][0]["box_mm"] for key in ("before", "after"))
    expected = old.copy()
    for op, ref in zip(ops, refs):
        if op["kind"] == 1:
            j = op["axis"] + (3 if ref["outward"] > 0 else 0)
            require(abs(expected[j] - op["before"]) <= .001, "待移动面不在指定外端")
            expected[j] = op["to"]
    require(all(abs(a-b) <= .001 for a,b in zip(expected,new)), "重开后零件外包络与预期不一致")
    result.update(geometry_references=refs, operations=ops)
    return result


def main(argv=None):
    p = argparse.ArgumentParser(prog="quick.py --locate", description=__doc__, allow_abbrev=False)
    p.add_argument("part", type=Path)
    p.add_argument("--say", required=True)
    p.add_argument("--out", type=Path)
    p.add_argument("--step", action="store_true")
    p.add_argument("--execute", action="store_true")
    args = p.parse_args(argv)
    start = time.perf_counter()
    requests = parse(args.say)
    file, stamp, generation, part = source(args.part)
    converting = file.suffix.lower() != ".z3prt"
    if not args.execute:
        print(f"预览 {file.name} | {args.say.strip()}，执行时按实测几何定位，目标不唯一即停。")
        return 0
    import native
    out = args.out or Path(time.strftime("zw_%Y%m%d_%H%M%S"))
    run = out.absolute()
    require(not run.exists() and not run.is_symlink() and run.resolve() == run, "请选择新的普通目录")
    native.resolve_tools()
    require(len(part.name.encode("mbcs")) <= 120 and len(str(run).encode("mbcs")) < 152, "请缩短路径")
    body = header(part, requests, args.step, converting, native.literal)
    run.mkdir(parents=True, exist_ok=False)
    (run/"trial").mkdir()
    trial = run/"trial"/part.name
    copy = run/"input.stp" if converting else trial
    shutil.copyfile(file, copy)
    require(digest(copy) == stamp, "副本校验失败")
    write_json(run/"plan.json", dict(file=file.name, source_sha256=stamp, requests=requests))
    begin = time.perf_counter()
    build = native.build(run, "locate83", body)
    built = time.perf_counter()
    try:
        rows = native.execute(run, *build)
    except RuntimeError as exc:
        log = run/"read.log"
        if log.is_file():
            for msg in reversed(log.read_text("mbcs", errors="replace").splitlines()):
                if msg.startswith("blocked\t"):
                    raise ValueError("未交付，无法唯一定位或几何不适用。请核对零件或使用 --direct 指定目标。"+msg[8:108]) from exc
        raise
    end = time.perf_counter()
    record = verify(rows, requests)
    require(digest(file) == stamp and (not converting or digest(copy) == stamp), "原件已变化")
    files = [trial] + ([trial.with_suffix(".stp")] if args.step else [])
    require(all(f.is_file() and f.stat().st_size and not f.is_symlink() for f in files), "缺少交付文件")
    hashes = {f.name:digest(f) for f in files}
    require(hashes[part.name] != stamp, "改件未保存")
    record["source_sha256"] = stamp
    write_json(run/"verified.json", dict(passed=True, parts={part.name:record}, files_sha256=hashes))
    ops = record["operations"]
    write_json(run/"direct.json", dict(file=part.name, round=generation+1, operations=ops,
                                       sha256=hashes[part.name], parent_sha256=stamp))
    secs = round(time.perf_counter()-start, 3)
    write_json(run/"quick.json", dict(sessions=1, seconds=secs, compile=round(built-begin, 3),
                                      session=round(end-built, 3), operations=len(ops)))
    pending = run/"pending"
    pending.mkdir()
    for f in files:
        f.rename(pending/f.name)
    pending.rename(run/"pack")
    print(f"{part.stem} {direct_edit.describe(ops)} mm，已重开，{secs:g} 秒 | {out/'pack'}")
    return 0

