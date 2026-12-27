"""Seal only after verified task unload or process exit. Resume an unchanged prefix."""
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import shutil

from assembly import digest, require
from zw3d import write_json

_EVIDENCE = {"building", "built", "step", "driven", "section_constraint", "thread_mark"}
_MANIFEST = "checkpoints.json"
_STAMP = r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2} "
_ROUND = re.compile(_STAMP + r"session ([1-9][0-9]*) \S+ round [1-9][0-9]* task (\S+) feature_batch")
_UNLOADED = "callback completed and task unloaded"
_STOPPED = "failed task host exit confirmed"


def _file(path):
    require(path.is_file() and not path.is_symlink() and path.resolve() == path
            and path.stat().st_size > 0, f"保存点缺失、为空或路径重定向 {path}")
    return path


def _hash(obj):
    data = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(data.encode("ascii")).hexdigest()


def _prefix(job, done):
    steps = job["steps"][:done]
    keys = {s["variable"] for s in steps if s["variable"]}
    keys.update((job.get("section") or {}).get("drivers_mm", {}))
    params = [{k:v for k,v in job[field].items() if k in keys}
              for field in ("drivers_mm", "trial_mm")]
    return _hash([job["name"], job["material"], job.get("section"), params,
                  job.get("measure_at_end", False), steps])


def _guard(guard, rows):
    """Bind this round to its own callback, without looking up any host files."""
    task, pid = rows[0][1:3]
    require(guard and pid.isdigit() and task, "保存点缺少会话身份")
    first = _ROUND.fullmatch(guard[0])
    if first is None:
        # The standalone runner must have started this plugin and confirmed process exit.
        require(f" started {pid} {task} " in guard[0] and guard[-1].endswith(" exit confirmed " + pid),
                "保存点会话未确认退出")
        return
    require(first.groups() == (pid, task) and not any(r[0] in ("session", "begin", "make_start")
            for r in rows[3:]), "保存点所属任务与回读身份不符")
    require(not any(re.match(_STAMP + rf"(?:session |started |{_UNLOADED} |{_STOPPED} |exit confirmed )",
                             line) for line in guard[1:-1]), "保存点混入其他任务或重复的终止记录")
    ends = [r for r in rows if r[0] == "end"]
    if rows[-2:] == [["make_done", "0"], ["end", "0"]]:
        require(len(ends) == 1, "保存点任务的回读结束状态重复")
        marker = _UNLOADED
    else:
        # A host that exited mid-operation can leave no callback end after a valid checkpoint.
        require(not ends or (ends == [["end", "1"]] and rows[-1] == ends[0]),
                "保存点任务的回读结束状态异常")
        marker = _STOPPED
    require(re.fullmatch(_STAMP + re.escape(f"{marker} {pid} {task}"), guard[-1]),
            "未确认本轮任务已安全卸载或失败后宿主已退出")


def _source(root, log):
    from model_job import plan
    raw = {name:_file(root/name).read_bytes() for name in ("input.json", "plan.json", "guard.log")}
    raw["read.log"] = log
    jobs = plan(json.loads(raw["input.json"]))
    saved = json.loads(raw["plan.json"])
    require(len(jobs) == 1 and isinstance(saved, list) and len(saved) == 1
            and isinstance(saved[0], dict), "保存点只支持单件")
    job = jobs[0]
    require(_hash(saved[0]) == _hash(job),
            "保存点的源输入与工序计划不一致")
    # Only ASCII markers are used. Other rows can contain a local code-page material name.
    rows = [line.split("\t") for line in log.decode("ascii", "replace").splitlines()]
    require(len(rows) >= 3 and len(rows[0]) == 4 and rows[0][0] == "session"
            and rows[1:3] == [["begin", rows[0][1]], ["make_start", "0"]],
            "保存点缺少单件会话记录")
    _guard(raw["guard.log"].decode("utf-8").splitlines(), rows)
    return job, rows[3:], {k:sha256(v).hexdigest() for k,v in raw.items()}


def _points(job, rows, prior):
    """Walk only the completed prefix. A failed or incomplete tail is never evidence."""
    evidence = []
    done = 0
    building = False
    stop = max(i for i,r in enumerate(rows) if r[0] == "checkpoint")
    if prior:
        require(rows[0][:2] == ["resumed", str(prior["done"])] and len(rows[0]) == 10
                and rows[0][2] == prior["snapshot"][0]
                and math.isclose(float(rows[0][3]), float(prior["snapshot"][1]),
                                 rel_tol=1e-7, abs_tol=1e-5)
                and all(abs(float(x)-float(y)) <= 1e-4
                        for x,y in zip(rows[0][4:], prior["snapshot"][2:], strict=True)),
                "续建重开读数与原保存点不一致")
        rows = prior["evidence"] + rows[1:stop+1]
    else:
        rows = rows[:stop+1]
    last = prior["done"] if prior else 0
    for row in rows:
        tag = row[0]
        require(tag not in ("session", "begin", "make_start", "make_done", "error", "end", "resumed"),
                "保存点工序跨越会话或错误记录")
        if tag == "building":
            require(not building and done < len(job["steps"])
                    and row[1:] == [str(done), str(job["steps"][done]["kind"])], "保存点工序顺序错误")
            building = True
        elif tag in ("built", "step"):
            final_only = job.get("measure_at_end", False)
            require(building and row[1:2] == [str(done)] and (
                    (final_only and tag == "built" and len(row) == 2) or
                    (not final_only and tag == "step" and len(row) == 3
                     and 0 < float(row[2]) < math.inf)), "保存点工序未完成")
            done += 1
            building = False
        elif tag == "checkpoint":
            require(not building and last < done < len(job["steps"]) and len(row) == 10
                    and row[1] == str(done) and int(row[2]) >= done, "保存点步数不一致")
            volume, *box = map(float, row[3:])
            require(volume > 0 and all(map(math.isfinite, [volume, *box]))
                    and all(a < b for a,b in zip(box[:3], box[3:])), "保存点几何读数无效")
            last = done
            yield dict(done=done, snapshot=row[2:], prefix_sha256=_prefix(job, done)), evidence
        if tag in _EVIDENCE:
            evidence.append(row)


def seal(run, job, prior=None):
    """Called once after native execution, including on a late modeling failure."""
    root = Path(run).absolute()
    if not (root/"read.log").is_file() or not (root/"guard.log").is_file():
        return []
    log = _file(root/"read.log").read_bytes()
    if not any(line.startswith(b"checkpoint\t") for line in log.splitlines()):
        return []
    old, rows, source = _source(root, log)
    require(_hash(old) == _hash(job), "保存点与本次建模输入不一致")
    if prior:
        prior = {k:prior[k] for k in ("done", "snapshot", "evidence", "prefix_sha256")}
        require(prior["prefix_sha256"] == _prefix(old, prior["done"]), "续建前缀已变化")
    points = []
    for entry, _ in _points(old, rows, prior):
        path = root/f"checkpoint{entry['done']}.Z3PRT"
        points.append(dict(entry, sha256=digest(_file(path))))
    write_json(root/_MANIFEST, dict(version=1, source_sha256=source, prior=prior, points=points))
    return [p["done"] for p in points]


def select(source, job):
    """Choose the last matching prefix. Never ignore a changed source or selected file."""
    root = Path(source).absolute()
    doc = json.loads(_file(root/_MANIFEST).read_bytes())
    require(isinstance(doc, dict) and doc.get("version") == 1, "未知保存点格式")
    old, rows, hashes = _source(root, _file(root/"read.log").read_bytes())
    require(doc.get("source_sha256") == hashes, "保存点源输入、计划或会话日志已变更")
    require((old["name"], old["material"]) == (job["name"], job["material"]),
            "保存点料号或材料不同")
    try:
        prior = doc["prior"]
        if prior:
            require(prior["prefix_sha256"] == _prefix(old, prior["done"]), "上轮前缀已变化")
        selected = None
        for (entry, evidence), saved in zip(_points(old, rows, prior), doc["points"], strict=True):
            require(dict(entry, sha256=saved["sha256"]) == saved, "保存点清单与原生记录不一致")
            n = entry["done"]
            if n < len(job["steps"]) and entry["prefix_sha256"] == _prefix(job, n):
                selected = dict(saved, evidence=evidence.copy(), path=root/f"checkpoint{n}.Z3PRT")
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("保存点清单结构损坏") from exc
    require(selected, "找不到工序前缀和参数一致的中途保存点，请完整重建")
    require(digest(_file(selected["path"])) == selected["sha256"], "保存点原生文件校验失败")
    return selected


def stage(record, target):
    """Copy into an unused run, never open the checkpoint itself in the CAD process."""
    target = Path(target).absolute()
    require(target.parent.resolve() == target.parent and not target.is_symlink(), "续建目标路径重定向")
    with _file(record["path"]).open("rb") as src, target.open("xb") as dest:
        shutil.copyfileobj(src, dest)
    require(digest(_file(target)) == record["sha256"], "续建副本校验失败")
