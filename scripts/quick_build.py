"""Translate short, explicit inputs into existing turn and assemble jobs."""
import argparse
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import time

import assemble
from assembly import require
from quick_lookup import resolve_part
import turned
import zw3d


def _turn(args):
    segments = []
    for item in args.segments:
        pair = re.split(r"[xX×]", item)
        require(len(pair) == 2 and all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", s) for s in pair),
                "每段按外径×长度给出，例如 32x18")
        segments.append(dict(od_mm=float(pair[0]), length_mm=float(pair[1])))
    spec = dict(name=args.name, segments=segments, material=args.material, bore_mm=args.bore)
    plan = turned.plan(spec)
    return spec, (f"{args.name} 共 {len(segments)} 段，总长 {plan['length_mm']:g} mm，"
                  f"最大外径 {plan['diameter_mm']:g} mm，通孔 {args.bore:g} mm，材料 {args.material}")


def _assemble(args):
    require(args.folder.is_dir(), "请给零件目录")
    root = args.name if args.name.lower().endswith(".z3asm") else args.name+".Z3ASM"
    entries = []
    for item in args.placements:
        key, at, xyz = item.rpartition("@")
        values = xyz.split(",")
        require(at and key and len(values) in (3, 6), "每件给出 零件@X,Y,Z，可追加三个角度")
        path = resolve_part(args.folder, key)
        entries.append(dict(file=path.name, xyz_mm=list(map(float, values[:3])),
                            rpy_deg=list(map(float, values[3:])) if len(values) == 6 else [0, 0, 0],
                            mode="fixed"))
    spec = dict(root=root, parts_dir=str(args.folder.resolve()),
                assemblies=[dict(file=root, components=entries)])
    plan = assemble.plan(spec)
    counts = Counter(c["file"] for c in entries)
    return spec, (f"{root} 单层固定装配，{len(plan['parts'])} 种 {plan['expected_nodes']} 件，"
                  + "、".join(f"{Path(f).stem} × {n}" for f, n in list(counts.items())[:6])
                  + ("…" if len(counts) > 6 else ""))


def main(mode, argv):
    p = argparse.ArgumentParser(prog="quick.py --"+mode, allow_abbrev=False)
    p.add_argument("name", help="新模型名")
    if mode == "turn":
        p.add_argument("segments", nargs="+", help="从起点依次给出 外径x长度（mm）")
        p.add_argument("--bore", type=float, default=0, help="通孔直径，实心轴省略")
        p.add_argument("--material", default="待定", help="材料名称")
    else:
        p.add_argument("folder", type=Path, help="零件目录")
        p.add_argument("placements", nargs="+", help="固定件 短名@X,Y,Z[,绕X,绕Y,绕Z]，单位 mm 和度")
    p.add_argument("--execute", action="store_true", help="在隔离后台建模")
    p.add_argument("--out", type=Path, help="执行时的新作业目录")
    args = p.parse_args(argv)
    spec, line = (_turn if mode == "turn" else _assemble)(args)
    if not args.execute:
        print("预览  " + line + "。确认后加 --execute。")
        return 0
    out = args.out or Path(time.strftime("zw_%Y%m%d_%H%M%S"))
    with TemporaryDirectory() as tmp:
        src = Path(tmp)/"request.json"
        zw3d.write_json(src, spec)
        with redirect_stdout(StringIO()):
            zw3d.main([mode, str(src), "--out", str(out), "--execute"])
    if mode == "assemble":
        zw3d.write_json(out/"input.json", spec)
    print(line + f"。结果在 {out/'pack'}")
    return 0
