"""Parametric locating flange, native variable edits, isolated reopens and geometry checks."""
import argparse
import json
import math
from pathlib import Path
import re
import shutil
import sys
import time

from assembly import digest, require
import drive83_check
from zw3d import write_json


DEFAULTS = {
    "compact": dict(centerD=32, outerD=120, plateT=14, hubD=52, hubH=10, pcd=88,
                    holeD=8, cboreD=14, cboreDepth=6, holeCount=6, angleDeg=0),
    "adapter": dict(centerD=22, outerD=100, plateT=10, hubD=56, hubH=5, pcd=80,
                    holeD=7, cboreD=11.2, cboreDepth=5.5, pilotD=29.8, pilotH=2.4,
                    rimC=.6, hubC=1, boreC=.5, holeCount=6, angleDeg=30),
}
STRUCTURE = {"holeCount", "angleDeg", "gridCols", "gridRows", "slotAxis"}
LABELS = dict(中心孔="centerD", 中心孔径="centerD", 外径="outerD", 盘厚="plateT",
              凸台直径="hubD", 凸台高度="hubH", 凸台高="hubH", 分度圆="pcd",
              孔圈直径="pcd", 通孔="holeD", 通孔直径="holeD", 沉孔直径="cboreD",
              沉孔深度="cboreDepth", 沉孔深="cboreDepth", 孔数="holeCount", 首角="angleDeg")


def parser():
    p = argparse.ArgumentParser(description="原生止口盘，默认仅预览", allow_abbrev=False)
    origin = p.add_mutually_exclusive_group()
    origin.add_argument("--profile", choices=DEFAULTS, help="compact 单面止口盘（默认），adapter 双面转接盘")
    origin.add_argument("--next", type=Path, help="本入口生成的成功作业目录")
    p.add_argument("--set", action="append", default=[], help="中心孔=34,plateT=16,pcd=92")
    p.add_argument("--trial", help="各在独立副本中试改，如 centerD=34,pcd=90。默认只检查交付件。可用 all / none")
    p.add_argument("--rebuild", action="store_true", help="续改孔数或首角时显式重建")
    p.add_argument("--step", action="store_true", help="另导出名义件 STEP")
    p.add_argument("--out", type=Path)
    actions = p.add_mutually_exclusive_group()
    actions.add_argument("--compile", action="store_true")
    actions.add_argument("--execute", action="store_true")
    return p


def parse(texts, profile):
    names = {k.lower(): k for k in DEFAULTS[profile]}
    names.update(LABELS)
    names.update(止口直径="hubD" if profile == "compact" else "pilotD",
                 止口高度="hubH" if profile == "compact" else "pilotH")
    result = {}
    for group in texts:
        for field in re.split("[,，;；]", group):
            name, _, number = field.partition("=")
            key = names.get(name.strip().lower())
            require(key and key not in result, "未知或重复参数 " + name)
            require(re.fullmatch(r"-?(?:\d{1,6}(?:\.\d{1,3})?|\.\d{1,3})", number.strip()),
                    "请填写数值，最多三位小数 " + field)
            result[key] = float(number)
    return result


def validate(v, profile):
    require(set(v) == set(DEFAULTS[profile]), "参数表不完整")
    for k, x in v.items():
        require(type(x) in (int, float) and -360 <= x <= 1e5 and x == round(x, 3)
                and (k == "angleDeg" or x >= .02), f"{k} 尺寸无效")
    n = v["holeCount"]
    require(n == int(n) and 3 <= n <= 160, "孔数应为 3 至 160 的整数")
    require(-360 <= v["angleDeg"] <= 360, "首角应在 ±360° 内")
    d, b, t = v["holeD"], v["cboreD"], v["plateT"]
    p, rim, hub, bore = v["pcd"], v.get("rimC", 0), v.get("hubC", 0), v.get("boreC", 0)
    require(t-max(2*rim, v["cboreDepth"]) >= .02 and b-d >= .04, "盘厚或沉孔台阶余量不足")
    require(v["hubH"]-max(hub, bore) >= .02 and v["hubD"]-v["centerD"]-2*(hub+bore) >= .04,
            "中心孔或倒角超出凸台")
    require(v["outerD"]-2*rim-p-b >= .04 and p-b-v["hubD"] >= .04, "沉孔碰到凸台或盘外缘")
    require(p*math.sin(math.pi/n)-b >= .02, "相邻沉孔重叠或太近")
    if profile == "adapter":
        require(v["pilotD"]-v["centerD"] >= .04 and p-d-v["pilotD"] >= .04, "背面止口与孔干涉")
    return {**v, "holeCount": int(n)}


def drivers(values):
    return {k: x for k, x in values.items() if k not in STRUCTURE}


def trials(v, profile, text):
    if text == "none":
        return {}
    if text != "all":
        cases = parse([text], profile)
        for k, x in cases.items():
            require(k not in STRUCTURE and x != v[k], "试改需要不同的毫米驱动值")
            validate({**v, k: x}, profile)
        return cases
    cases = {}
    for k, x in drivers(v).items():
        for step in (2 if k in ("centerD", "pcd", "plateT", "outerD") else 1, .2, .05, .01):
            for y in (round(x+step, 3), round(x-step, 3)):
                try:
                    validate({**v, k: y}, profile)
                except ValueError:
                    continue
                cases[k] = y
                break
            if k in cases:
                break
        require(k in cases, f"{k} 余量不足，请用 --trial 指定可行试改")
    return cases


def previous(root):
    path = root.absolute()
    require(path.resolve(strict=True) == path, "上轮目录不能含链接或 ..")
    data = json.loads((path/"verified.json").read_text("utf-8-sig"))
    require(data.get("drive83") == 1 and data["passed"] is True and data["reopened"] is True,
            "请提供本入口的成功作业")
    profile = data["profile"]
    values = validate(data["values"], profile)
    leaf = filename(profile)
    src = path/"pack"/leaf
    require(src.resolve(strict=True) == src and src.is_file() and src.stat().st_size
            and digest(src) == data["files_sha256"][leaf], "原生件已改变，请重新选择基版")
    nominal = data["parts"][Path(leaf).stem]["nominal"]
    found = nominal["drivers_mm"]
    expected = drivers(values)
    require(expected == data["requested_mm"] and found.keys() == expected.keys()
            and all(abs(found[k]-x) <= 1e-7 for k, x in expected.items())
            and nominal["hole_count"] == values["holeCount"], "改型参数记录不一致")
    first = nominal["cylinders"]["hole1"]["xy_mm"]
    a = math.radians(values["angleDeg"])
    require(math.dist(first, [values["pcd"]/2*math.cos(a), values["pcd"]/2*math.sin(a)]) <= .0002,
            "首孔位置与记录不一致")
    return profile, values, src, data["files_sha256"][leaf]


def filename(profile):
    return "止口盘.Z3PRT" if profile == "compact" else "止口转接盘.Z3PRT"


def plan(args):
    old, sha = {}, None
    if args.next:
        profile, old, _, sha = previous(args.next)
    else:
        profile = args.profile or "compact"
    v = validate({**(old or DEFAULTS[profile]), **parse(args.set, profile)}, profile)
    delta = {k: x for k, x in v.items() if old and old[k] != x}
    rebuild = bool(delta.keys() & STRUCTURE)
    require(rebuild == args.rebuild, "仅续改孔数或首角时需要 --rebuild，从空白重建")
    action = "create" if not old else "rebuild" if rebuild else "edit" if delta else "unchanged"
    require(action != "unchanged" or not (args.step or args.trial not in (None, "none")),
            "续改后才能试改或导出，请先给出新尺寸")
    test = args.trial if args.trial is not None else "none"
    return dict(profile=profile, part=filename(profile), material="45钢", action=action, values=v,
                previous=old, source_sha256=sha, changes=delta, trials=trials(v, profile, test),
                volume_mm3=drive83_check.volume(v), step=args.step)


def header(data, literal):
    v = data["values"]
    edits = data["changes"] if data["action"] == "edit" else {}
    lines = ["#define DRIVE83_ADAPTER"] if data["profile"] == "adapter" else []
    for name, s in (("leaf83", data["part"]), ("material83", data["material"]),
                    ("step83", Path(data["part"]).stem + ".stp")):
        lines.append(f"static const char *{name}={literal(s)};")
    for k, x in v.items():
        typ = "int" if k == "holeCount" else "double"
        lines.append(f"static const {typ} {k}={x:.15g};")
    for name, table in (("drivers83", drivers(v)), ("before83", drivers(data["previous"] or v)),
                        ("edits83", edits), ("trials83", data["trials"])):
        items = ",".join('{"%s",%.15g}' % pair for pair in table.items())
        lines.append("static const SectionDriver "+name+"[]={"+(items or "{}")+"};")
    lines.append(f'static const int editCount83={len(edits)},trialCount83={len(data["trials"])};')
    lines.append(f'static const bool export83={int(data["step"])};')
    return "\n".join(lines) + "\n"


def verify(rows, data, measure=drive83_check.verify):
    v = data["values"]
    stages = {}
    changes = []
    if data["action"] == "edit":
        stages["before"] = data["previous"]
        changes.extend((k, data["previous"][k], x) for k, x in data["changes"].items())
    stages["nominal"] = v
    for k, x in data["trials"].items():
        stages[k] = {**v, k: x}
        changes.append((k, v[k], x))
    if data["trials"]:
        stages["restored"] = v
    require([r[1] for r in rows if r[0] == "stage83"] == list(stages), "重开记录不完整")
    actual = [r for r in rows if r[0] == "set83"]
    require(len(actual) == len(changes) and all(
        len(row) == 4 and row[1] == k and abs(float(row[2])-x) <= 1e-7 and abs(float(row[3])-y) <= 1e-7
        for row, (k, x, y) in zip(actual, changes)), "独立改值记录不符")
    result = {}
    for stage, values in stages.items():
        items = [r for r in rows if r[:2] == ["var83", stage]]
        found = {r[2]: float(r[3]) for r in items}
        expected = drivers(values)
        require(len(items) == len(expected) and found.keys() == expected.keys() and
                all(abs(found[k]-x) <= 1e-7 for k, x in expected.items()), "驱动回读不符 " + stage)
        result[stage] = dict(measure(rows, stage, values), drivers_mm=found)
        first = next(iter(result.values()))
        require(result[stage]["templates"] == first["templates"], "改值后特征序列已变")
    # A 'before' entry denotes a different edit schema in quick._readbacks.
    if "before" in result:
        result["baseline"] = result.pop("before")
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    start = time.monotonic()
    data = plan(args)
    v, action, leaf = data["values"], data["action"], data["part"]
    label = dict(create="新建", edit="原生改值", rebuild="整件重建", unchanged="尺寸未变")[action]
    brief = f"{label} {leaf}，{len(drivers(v))} 个原生变量，{v['holeCount']} 孔"
    if action == "unchanged":
        print(f"{brief}，沿用上轮结果，未启动中望。")
        return 0
    if not (args.compile or args.execute):
        print("预览 " + brief + "，未启动中望。")
        print("，".join(f"{k}={x:g}" for k, x in v.items()))
        print(f"理论体积 {data['volume_mm3']:.6f} mm³，独立试改 {len(data['trials'])} 项")
        return 0
    return execute(args, data, start, brief, header, verify, previous)


def execute(args, data, start, brief, make_header, readback, prior):
    """Common isolated runner for a parameter disk or rectangular plate."""
    v, action, leaf = data["values"], data["action"], data["part"]
    plate = data["profile"] == "plate90"
    import native
    pattern = "plate_%Y%m%d_%H%M%S" if plate else "disk_%Y%m%d_%H%M%S"
    run = (args.out or Path(time.strftime(pattern))).absolute()
    require(not run.exists() and run.resolve() == run and not run.is_symlink(), "请使用未占用的新目录")
    require(len(native.local_bytes(str(run/"trial"/"Trial_cboreDepth.Z3PRT"))) < 152, "请缩短作业路径")
    if plate:
        require(len(native.local_bytes(str(run/"pack"/leaf))) < 152, "请缩短作业路径或板件名称")
    h = make_header(data, native.literal)
    run.mkdir(parents=True)
    write_json(run/"plan.json", data)
    pack, trial = run/"pack", run/"trial"
    with native.single_host(run, eligible=args.execute):
        job = native.build(run, "drive83", h)
        if args.compile:
            print("编译通过，未启动中望。")
            return 0
        pack.mkdir()
        trial.mkdir()
        if action == "edit":
            shutil.copyfile(args.next/"pack"/leaf, pack/leaf)
            require(digest(pack/leaf) == data["source_sha256"], "复制时原生件变化")
        rows = native.execute(run, *job)
    stages = readback(rows, data)
    if args.next:
        require(prior(args.next)[3] == data["source_sha256"], "执行期间基版变化")
    for path in pack.glob("*.z3bak"):
        if path.is_file() and not path.is_symlink():
            path.rename(trial/path.name)
    names = {leaf}
    if data["step"]:
        names.add(Path(leaf).stem+".stp")
    require({p.name for p in pack.iterdir()} == names, "交付目录有额外文件或缺件")
    for path in [*pack.iterdir(), *(trial/("Trial_"+k+".Z3PRT") for k in data["trials"])]:
        require(path.is_file() and path.stat().st_size and path.resolve() == path, "缺少保存件 " + path.name)
    elapsed = round(time.monotonic()-start, 2)
    kind = dict(plate90=1,material=data["material"]) if plate else dict(drive83=1)
    result = dict(**kind, profile=data["profile"], action=action, values=v, requested_mm=drivers(v),
                  passed=True, sessions=1, seconds=elapsed, reopened=True, trials=data["trials"],
                  parts={Path(leaf).stem: stages}, files_sha256={f: digest(pack/f) for f in sorted(names)})
    write_json(run/"verified.json", result)
    checks=f"，试改{len(data['trials'])}项" if data['trials'] else ""
    print(f"{brief}，已重开{checks}，{elapsed:g} 秒 | {(args.out or run)/'pack'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, AttributeError) as exc:
        sys.exit("止口盘未完成。" + str(exc)[:300])

