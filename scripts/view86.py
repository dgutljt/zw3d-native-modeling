"""Optional, local STEP preview and same-frame revision comparison. Never start CAD or install imports."""
import argparse
import hashlib
from itertools import islice
import json
import math
import os
from pathlib import Path
import re
import sys

from assembly import require

LIMIT = 8 * 1024 * 1024
STEP = (".step", ".stp")


def _plain(path):
    return path.resolve() == path.absolute() and not path.is_symlink()


def _job(root):
    from flow86 import latest
    if root.name.casefold() == "pack":
        root = root.parent
    root = Path(latest(root))
    pack, proof = root/"pack", root/"verified.json"
    require(proof.is_file() and _plain(proof) and proof.stat().st_size <= 8_000_000
            and pack.is_dir() and _plain(pack), "请指定已核验的完整作业目录或单件 STEP")
    data = json.loads(proof.read_text("utf-8-sig"))
    require(isinstance(data, dict) and data.get("passed", True) is True, "作业未通过核验")
    steps = list(islice((p for p in pack.iterdir() if p.suffix.casefold() in STEP), 2))
    require(steps, "作业没有 STEP。建模时加 --step，或直接指定单件 STEP")
    require(len(steps) == 1, "作业有多个候选，请明确指定单件 STEP")
    files = data.get("files_sha256")
    require(isinstance(files, dict) and steps[0].name in files, "作业缺少此 STEP 的交付摘要")
    require(sum(k.lower().endswith(STEP) for k in files) == 1
            and not any(k.lower().endswith(".z3asm") for k in files)
            and sum(k.lower().endswith(".z3prt") for k in files) <= 1,
            "作业含多个候选或装配，请明确指定单件 STEP")
    return steps[0], files[steps[0].name]


def source(path):
    """Validate the very bytes that will be handed to the STEP stream reader."""
    require(path.exists() and _plain(path), "找不到普通作业目录或单件 STEP，不能使用链接")
    job = path.is_dir()
    if job:
        path, stamp = _job(path)
    require(path.is_file() and _plain(path) and path.suffix.casefold() in STEP,
            "仅支持单件 STEP。建模时加 --step 另导一份")
    require(0 < path.stat().st_size <= LIMIT, "仅预览不超过 8 MiB 的非空 STEP")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT+1)
    require(len(raw) <= LIMIT, "STEP 读入时过大")
    require(not job or hashlib.sha256(raw).hexdigest() == stamp, "STEP 与作业交付摘要不符")
    import step_extract
    try:
        db = step_extract._index(raw)[0]
    except ValueError as exc:
        raise ValueError("需完整、无外部引用的 STEP Part 21 单件") from exc
    require(not re.search(rb"\b(?:EXTERNAL_\w+|DOCUMENT_FILE|APPLIED_DOCUMENT_REFERENCE)\s*\("
                          rb"|\b(?:REFERENCE|ANCHOR)\s*;", step_extract._ignore.sub(b"",raw), re.I),
            "不读取含外部引用的 STEP")
    require(not db.get("NEXT_ASSEMBLY_USAGE_OCCURRENCE") and len(db.get("PRODUCT_DEFINITION", ())) <= 1,
            "装配请先拆件，明确指定单独 STEP")
    return raw


def image(raw, angles, ocp_dir):
    import runtime_check
    paths = sys.path[:]
    try:
        if ocp_dir is not None:
            try:
                trusted = runtime_check.ocp_directory(ocp_dir)
            except (OSError, ValueError) as exc:
                version = f"{sys.version_info.major}.{sys.version_info.minor}"
                raise ValueError(f"--ocp-dir 需指定匹配 Python {version} 的可信 OCP 绝对父目录") from exc
            sys.path.insert(1, str(trusted))
        try:
            import view86_render
        except (ImportError, OSError) as exc:
            raise ValueError("看图需 OCP、NumPy、Pillow。已有可信 OCP 可指定 --ocp-dir 绝对父目录") from exc
        if isinstance(raw,tuple):
            import review87
            output,measurements = review87.build(raw,angles,view86_render)
        else:
            measurements = [{}]
            output = view86_render.render(raw,*angles,info=measurements[0])
        for info in measurements:
            if not info["coarsened"]:
                continue
            print(f"复杂曲面已粗化至 {info['angular_rad']:.2f} rad，"
                  f"网格弦差目标 {info['linear_mm']:.3g} mm，"
                  f"最大记录值 {info['max_deflection_mm']:.3g} mm，仅供观察，不能用于量测。", file=sys.stderr)
        return output
    finally:
        sys.path[:] = paths


def main(argv):
    p = argparse.ArgumentParser(prog="quick.py --view", allow_abbrev=False,
        description="可信、自包含的单实体 STEP → PNG 或交互式 HTML。复杂曲面最多粗化一次，仅供观察，不能用于量测。"
                    "不启动中望。需 OCP、NumPy、Pillow。")
    p.add_argument("source", type=Path, help="单件 STEP（最多 8 MiB）或含 STEP 的单件作业目录")
    p.add_argument("--out", type=Path, required=True, help="新的 .png 或 .html 文件，不覆盖")
    p.add_argument("--before", type=Path, help="可选的旧版 STEP 或单件作业，HTML 内嵌前后两个网格")
    opt = p.add_mutually_exclusive_group()
    opt.add_argument("--back", action="store_true", help="从相反方向看")
    opt.add_argument("--angle", type=float, nargs=2, metavar=("方位角", "仰角"),
                     help="单位为度。方位角从 +X 朝 +Y，仰角从 XY 平面朝 +Z")
    p.add_argument("--ocp-dir", type=Path, help="与当前 Python 匹配的可信 OCP 包的绝对父目录")
    args = p.parse_args(argv)
    angles = args.angle or ((135, -34) if args.back else (-45, 34))
    require(all(map(math.isfinite, angles)) and abs(angles[1]) <= 90, "角度应为有限数，仰角限 ±90 度")
    out = args.out
    web = out.suffix.casefold()==".html"
    require((web or out.suffix.casefold()==".png") and ":" not in out.name and out.parent.is_dir() and _plain(out)
            and not os.path.lexists(out), "请在已有目录下指定未使用的 .png 或 .html 文件")
    require(web or not args.before, "--before 仅用于 HTML 改型对照")
    new = source(args.source)
    payload = ((source(args.before),new) if args.before else (new,)) if web else new
    content = image(payload,angles,args.ocp_dir)
    with out.open("xb") as stream:
        stream.write(content)
    label = "含两版网格" if args.before else "含显示网格" if web else ""
    print(f"几何预览{label} | {out}")
    return 0
