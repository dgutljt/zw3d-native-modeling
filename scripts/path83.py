"""沿空间直线和相切圆弧放样变截面壳体。默认仅规划，按站名引用截面。"""
import argparse
import json
import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from zw3d import write_json
from path83_plan import DIMS, change, profiles, require, route_text

DEMO = Path(__file__).resolve().parent.parent/"assets"/"path83.json"
SCHEMA = "path83"


def load(path):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "JSON 有重复字段或站名")
        return obj
    return json.loads(path.read_text("utf-8-sig"), object_pairs_hook=unique)


def name(rev):
    return f"弯管壳体_R{rev:02d}"


def resume(root):
    import native
    meta = load(root/"verified.json")
    src = root/"plan.json"
    require(meta.get("mode") == SCHEMA and meta.get("passed") is True and
            native.digest(src) == meta["plan_sha256"], "需要成功的路径作业，且上轮方案未被修改")
    plan = load(src)
    require(plan["mode"] == SCHEMA and plan["jobs"], "上轮方案不完整")
    job = plan["jobs"][-1]
    rev = job["revision"]
    require(type(rev) is int and 0 < rev < 1000000 and job["name"] == name(rev) and
            job["name"] in meta["results"], "上轮版号或记录不匹配")
    filename = name(rev)+".Z3PRT"
    part = root/"pack"/filename
    require(part.is_file() and native.digest(part) == meta["files_sha256"][filename],
            "上轮原生件缺失或已被另改，不能按设计记录续建")
    return job["design"], rev


def revisions(d, rev, edits, step=False):
    require(1 <= len(edits) <= 16, "每次作业支持 1 至 16 版")
    jobs = []
    for edit in edits:
        if edit is not None:
            d = change(d, edit)
        rev += 1
        jobs.append(dict(name=name(rev), revision=rev, design=d, profiles=profiles(d), step=False))
    jobs[-1]["step"] = step
    return jobs


def header(jobs):
    import native

    def numbers(values):
        return ",".join(format(x, ".17g") for x in values)

    def vector(v):
        return "{"+numbers(v)+"}"

    data, items = [], []
    for n, job in enumerate(jobs):
        rows = []
        for p in job["profiles"]:
            segment = 0 if "mid" not in p else 1 if p["mid"] is None else 2
            basis = [vector(p[k]) for k in ("p", "u", "v", "n")]
            size = numbers([p["w"], p["h"], p["r"], int(p["circle"]), segment])
            rows.append("{"+",".join(basis+[size, vector(p.get("mid") or [0, 0, 0])])+"}")
        data.append(f"const Profile p{n}[]={{\n"+",\n".join(rows)+"};")
        dimensions = numbers([job["design"][k] for k in DIMS])
        items.append("{"+native.literal(job["name"])+f",p{n},{len(rows)},{dimensions},{int(job['step'])}"+"}")
    return "\n".join(data)+"\nconst Variant jobs[]={"+",\n".join(items)+"};\n"


def check_result(job, result):
    d, seq = job["design"], job["profiles"]
    expected = [(k, 2 if s["mid"] else 1) for k, s in enumerate(seq) if "mid" in s]
    require(result["guide"] == expected and result["features"], "路线或原生特征回读不完整")
    masses = result["measure"]
    a, b = masses["built"], masses["reopened"]
    require(math.isclose(a["volume"], b["volume"], rel_tol=1e-6) and
            all(abs(x-y) < .02 for x, y in zip(a["bounds"], b["bounds"])),
            "重开后实体体积或包围盒变化")
    volume = masses["wall"]["volume"]
    if d["depth"]:
        require(masses["flanges"]["volume"] > volume, "法兰未增加实体体积")
        volume = masses["flanges"]["volume"]
    if d["ribLen"]:
        require(a["volume"] > volume, "加强筋未增加实体体积")
    else:
        require(math.isclose(a["volume"], volume, rel_tol=1e-6), "额外实体体积变化")
    needed = {(axis, i, sign) for axis in ("u", "v") for i in range(1, len(seq)-1) for sign in (-1, 1)}
    for side in (0, 1):
        needed.add(("land", side, 0))
        if d["depth"]:
            needed.update((k, side, 0) for k in ("portU", "portV"))
        if d["bolt"]:
            needed.update(("bolt", side, i) for i in range(4))
        if d["ribLen"]:
            needed.update(("rib", side, sign) for sign in (-1, 1))
    rays = result["rays"]
    require(len(rays) == len(needed) and {tuple(r[:3]) for r in rays} == needed and
            sorted(result["mouths"]) == [0, 1], "缺失通口、截面、孔或筋的重开检查")
    require(all(abs(row[3]-row[4]) <= .050001 for row in rays), "重开截面尺寸超差")


def readback(jobs, run, rows):
    import native
    results, files = {}, {}
    result = None
    for row in rows:
        if row[0] == "variant83":
            require(row[1] not in results, "重复版本")
            result = results[row[1]] = dict(features=[], guide=[], rays=[], mouths=[], measure={})
        elif row[0] == "feature83":
            require(row[3] == "0", "重开特征异常")
            result["features"].append(row[2])
        elif row[0] == "guide83":
            result["guide"].append((int(row[1]), int(row[2])))
        elif row[0] == "mass83":
            values = list(map(float, row[2:]))
            require(len(values) == 7 and all(map(math.isfinite, values)) and values[0] > 0 and
                    all(lo < hi for lo, hi in zip(values[1::2], values[2::2])), "无效质量属性")
            result["measure"][row[1]] = dict(volume=values[0], bounds=values[1:])
        elif row[0] == "ray83":
            result["rays"].append([row[1], int(row[2]), int(row[3]), float(row[4]), float(row[5])])
        elif row[0] == "mouth83":
            require(int(row[2]) or float(row[3]) >= 1+jobs[len(results)-1]["design"]["depth"]-.01,
                    "通口中心被封闭")
            result["mouths"].append(int(row[1]))
    require(list(results) == [j["name"] for j in jobs], "版本回读异常")
    for j in jobs:
        check_result(j, results[j["name"]])
        for ext in ([".Z3PRT", ".stp"] if j["step"] else [".Z3PRT"]):
            f = run/"pack"/(j["name"]+ext)
            require(f.is_file() and f.stat().st_size, "缺失成品文件")
            files[f.name] = native.digest(f)
    return dict(mode=SCHEMA, passed=True, results=results, files_sha256=files,
                plan_sha256=native.digest(run/"plan.json"))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="用随附的双弯圆角矩形管")
    source.add_argument("--spec", type=Path, help="自定义 path83.json")
    source.add_argument("--next", type=Path, help="核对并续用上轮路径作业")
    p.add_argument("--route", help='替换路线，例如 "L60;A120,60,0;L60"')
    p.add_argument("--section", action="append", default=[], help="按站名赋通口，如 end=62,48,10")
    p.add_argument("--say", help="本版改值，如 第1弯半径140，壁厚3.5")
    p.add_argument("--then", action="append", default=[], help="再建一版，承接前一版参数")
    p.add_argument("--step", action="store_true", help="末版附带 STEP")
    p.add_argument("--out", type=Path, help="新目录，预览时只写入 plan.json")
    action = p.add_mutually_exclusive_group()
    action.add_argument("--compile", action="store_true", help="离线编译")
    action.add_argument("--execute", action="store_true", help="启动一次中望后台会话")
    a = p.parse_args(argv)
    start = time.monotonic()
    d, rev = resume(a.next) if a.next else (load(a.spec or DEMO), 0)
    if a.next and a.say is None and a.route is None and not a.section:
        if not a.then:
            require(not (a.execute or a.compile or a.step or a.out), "续改请指定改值项")
            print(f"{name(rev)} 设计记录 "+json.dumps(d, ensure_ascii=False))
            return 0
        a.say = a.then.pop(0)
    if a.route is not None:
        d["route"] = route_text(a.route)
    changed = set()
    for expr in a.section:
        key, eq, values = expr.partition("=")
        require(eq and key and key not in changed, "截面格式或重复赋值错误")
        changed.add(key)
        d["sections"][key] = [float(x) for x in values.split(",")]
    profiles(d)
    jobs = revisions(d, rev, [a.say]+a.then, a.step)
    last = jobs[-1]
    rows = last["profiles"]
    title = (f"路径壳体 {len(jobs)} 版，末版 {len(rows)} 站，"
             f"路线长 {rows[-1]['s']:.3f} mm，壁厚 {last['design']['wall']:g} mm")
    run = (a.out or Path(time.strftime("path83_%Y%m%d_%H%M%S"))).absolute()
    if a.out or a.execute or a.compile:
        require(not run.exists() and run == run.resolve(), "请指定不存在的普通目录")
        run.mkdir(parents=True)
        write_json(run/"plan.json", dict(mode=SCHEMA, jobs=jobs))
    if not (a.execute or a.compile):
        print("预览 "+title+"，未启动中望")
        return 0
    import native
    (run/"pack").mkdir()
    job = native.build(run, SCHEMA, header(jobs))
    if a.compile:
        print("已编译 "+title+"，未启动中望")
        return 0
    result = readback(jobs, run, native.execute(run, *job))
    result.update(sessions=1, seconds=round(time.monotonic()-start, 3))
    write_json(run/"verified.json", result)
    print(f"{title}，已重开，1 次启动，{result['seconds']:g} 秒 | {(a.out or run)/'pack'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, KeyError, TypeError, OSError) as exc:
        sys.exit("未完成。"+str(exc)[:300])
