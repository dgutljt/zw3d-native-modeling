"""Offline review of existing ZW3D jobs. Does not import the SDK runner or issue CAD calls."""
import argparse
from collections import Counter
import json
from pathlib import Path, PureWindowsPath
import sys

import assemble
import assembly
import audit
import change_impact
import clash
from assembly import digest, require


def _object(path):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "Duplicate key in " + path.name)
        return result
    require(path.resolve() == path, "Linked evidence: " + path.name)
    value = json.loads(path.read_text("utf-8-sig"), object_pairs_hook=unique)
    require(isinstance(value, dict), "Expected an object in " + path.name)
    return value


def _native_files(pack):
    require(pack.is_dir() and pack.resolve() == pack, "Missing or linked pack")
    files = {}
    for path in pack.iterdir():
        if path.suffix.lower() in assembly.NATIVE:
            require(path.is_file() and path.resolve() == path and path.stat().st_size,
                    "Invalid native file: " + path.name)
            files[path.name] = digest(path)
    require(files and len({n.casefold() for n in files}) == len(files), "Empty or ambiguous pack")
    return files


def _session(job, root, encoding):
    """Bind a historical guard to the original log, including its original work directory."""
    for name in ("guard.log", "read.log"):
        require((job/name).resolve() == job/name, "Linked session evidence")
    guard = (job/"guard.log").read_text("utf-8-sig").splitlines()
    logs = (job/"read.log").read_text(encoding).splitlines()
    rows = [line.split("\t") for line in logs if line]
    require(len(rows) >= 3 and len(rows[0]) == 4 and rows[0][0] == "session", "No SDK session")
    _, session, pid, token = rows[0]
    require(session and pid.isdigit() and token and rows[1] == ["begin", session]
            and rows[-1] == ["end", "0"]
            and sum(r[0] in ("begin","session","end") for r in rows) == 3, "Invalid SDK run")
    active = next((r for r in rows if r[0] == "active"), [])
    require(len(active) == 3 and active[1] == root, "Top assembly not opened first")
    pack = PureWindowsPath(active[2])
    require(pack.is_absolute() and pack.name == "pack" and ".." not in pack.parts,
            "Invalid recorded pack location")
    events = [l[20:] for l in guard if l]
    require(len(events) >= 5
            and events[0].startswith(f"started {pid} {session} {pack.parent} ")
            and events[1] == "temporary plugin returned True"
            and f"verified pid, exe, private desktop, token, work directory and TCP owner {pid}" in events
            and any(e.startswith("dispatch ") for e in events)
            and sum(e.startswith("started ") for e in events) == 1
            and events[-1] == "exit confirmed " + pid, "Guard does not match the readback")
    return rows, pack


def _read_pairs(plan, verified, table, rows, job):
    request = {k: plan[k] for k in ("root", "pack", "measure_gap", "clearance_mm", "allow", "pairs")}
    if not request["pairs"]:
        require(sum(f.lower().endswith(".z3prt") for f,_,_ in table["world"].values()) <= 128,
                "Unrestricted scan exceeds the native 128-leaf limit")
        request.pop("pairs")  # normalized plans record [] for an unrestricted scan
    spec = clash.plan(request)
    actual = clash.check_readback(spec, table, rows)
    for key in ("checked_pairs", "checks", "issues", "all_pairs", "accepted_pairs",
                "parts", "requested_clearance_mm", "passed"):
        require(verified.get(key) == actual[key], "Pair receipt mismatch: " + key)
    policy = {k: spec[k] for k in ("measure_gap", "clearance_mm", "allow")}
    templates = [job/name for name in clash.METHOD_FILES]
    if not all(p.is_file() and p.resolve() == p for p in templates):
        return actual["checks"], None
    policy["method"] = {p.name:digest(p) for p in templates}
    return actual["checks"], policy


def snapshot(directory, encoding):
    """Use only the supplied directory. Never follow source paths from old plans."""
    run = Path(directory).resolve(strict=True)
    require(run.is_dir(), "Expected a job directory")
    verified = _object(run/"verified.json")
    plan = _object(run/"plan.json") if (run/"plan.json").is_file() else {}
    root = verified.get("root") or plan.get("root")
    assemble._name(root, {".z3asm"})
    require(plan.get("root", root) == root, "Receipt/plan roots differ")
    files = _native_files(run/"pack")
    hashes = verified["files_sha256"]
    require(root in files and files == {k: v for k,v in hashes.items()
                                      if Path(k).suffix.lower() in assembly.NATIVE},
            "Native files differ from verified.json")
    for name, sha in hashes.items():
        if name in files:
            continue
        assemble._name(name, {".stp", ".step"})
        p = run/"pack"/name
        require(p.resolve() == p and digest(p) == sha, "Exchange file mismatch: "+name)
    for name, sha in plan.get("files", {}).items():
        require(files.get(name) == sha, "Plan points to a different native file: "+name)
    job = run/"assembly" if (run/"assembly").is_dir() else run
    require(job.resolve() == job, "Linked assembly work directory")
    meta = dict(root=root, job=run.name, verified_sha256=digest(run/"verified.json"),
                file_count=len(files), evidence="files_only", recorded_passed=verified.get("passed"))
    if "built" in verified:
        meta.update(built=verified["built"], reused=verified["reused"])
    data = dict(root=root, files=files, meta=meta)
    if "parameters" in verified:
        data["parameters"] = verified["parameters"]
        require(not plan or plan.get("parameters") == data["parameters"], "Parameter receipt mismatch")
    bound = verified.get("readback_sha256")
    if bound is not None:
        paths = [run/"plan.json", job/"guard.log", job/"read.log"]
        if "checks" in verified:
            paths.extend(job/name for name in clash.METHOD_FILES)
        require(all(path.resolve() == path for path in paths) and
                {p.relative_to(run).as_posix():digest(p) for p in paths} == bound,
                "Plan or readback changed since verification")
    if not plan or not (job/"read.log").is_file() or not (job/"guard.log").is_file():
        meta["unconfirmed_issues"] = [
            dict(a=r["a"], b=r["b"], status=r["status"]) for r in verified.get("issues", [])
        ]
        return data
    if job != run:
        require(_native_files(job/"pack") == files, "Assembly and delivery packs differ")
    rows, original = _session(job, root, encoding)
    table, stats, opened = assembly.parse(rows, original)
    assembly.verify_tree(table, root, rows)
    require(opened == files.keys(), "Incomplete or unexpected native files in the readback")
    recorded = verified.get("assembly", verified.get("stats", verified))
    for key in ("opened", "part_instances", "world", "local", "body"):
        if key in recorded:
            require(recorded[key] == stats[key], "Readback count mismatch: " + key)
    data["world"] = audit.observed_world(table, root)
    data["mate_receipts"] = audit.mate_receipts(table, rows)
    meta.update(evidence="readback", bound=bound is not None,
                archived=original != PureWindowsPath(job/"pack"),
                log_sha256=digest(job/"read.log"), guard_sha256=digest(job/"guard.log"))
    if "checks" in verified or any(row[0] == "pairStatus" for row in rows):
        data["checks"], data["policy"] = _read_pairs(plan, verified, table, rows, job)
        meta["evidence"] = "clash"
    return data


def _with_clash(data, directory, encoding):
    if directory:
        require("checks" not in data, "Clash evidence already supplied")
        scan = snapshot(directory, encoding)
        require("checks" in scan and scan["files"] == data["files"] and scan["root"] == data["root"],
                "Clash job is missing or belongs to a different assembly")
        require("world" not in data or data["world"] == scan["world"], "Clash and model poses differ")
        data.update(world=scan["world"], checks=scan["checks"], policy=scan["policy"])
        data["meta"]["clash"] = scan["meta"]
    return data


def _details(old, new, inst):
    details = {}
    for path in sorted(set(inst["affected"]) | set(inst["removed"])):
        before, after = old.get(path), new.get(path)
        row = dict(before=before and before["file"], after=after and after["file"])
        if before and after:
            a, b = before["matrix"], after["matrix"]
            row["delta_xyz_mm"] = [b[i] - a[i] for i in (3, 7, 11)]
            row["rotation_changed"] = any(a[i] != b[i] for i in range(12) if i % 4 != 3)
        details[path] = row
    return details


def review(before, after, *, criteria=None, before_clash=None, after_clash=None, encoding=None):
    encoding = encoding or ("mbcs" if sys.platform == "win32" else "gbk")
    a = _with_clash(snapshot(before, encoding), before_clash, encoding)
    b = _with_clash(snapshot(after, encoding), after_clash, encoding)
    result = change_impact.compare(a, b)
    result.update(before=a["meta"], after=b["meta"], automatic_skip=False, new_cad_sessions=0)
    reasons = result["review_reasons"]
    if "parameters" in a and "parameters" in b:
        left, right = a["parameters"], b["parameters"]
        result["parameter_changes"] = {
            k:dict(before=left.get(k), after=right.get(k))
            for k in sorted(left.keys() | right.keys()) if left.get(k) != right.get(k)
        }
    if a["meta"]["recorded_passed"] is False and a["meta"]["evidence"] != "clash":
        reasons.append("prior_failure_requires_recheck")
    if b["meta"]["recorded_passed"] is False:
        reasons.append("current_job_failed")
    if result["instances"]:
        changed = result["instances"]
        result["affected_files"] = dict(Counter(b["world"][p]["file"] for p in changed["affected"]))
        result["occurrence_changes"] = _details(a["world"], b["world"], changed)
    if criteria:
        path = Path(criteria).resolve(strict=True)
        spec = _object(path)
        audit.validate(spec)
        require(spec["root"] == b["root"], "Criteria refer to a different assembly")
        checked = None
        if b.get("world"):
            checked = audit.check(spec, world=b["world"], receipts=b.get("mate_receipts"))
        result["criteria"] = dict(sha256=digest(path), result=checked, rendered=False)
        if not checked or not checked["passed"]:
            reasons.append("criteria_failed" if checked else "criteria_not_checked")
    result["status"] = "review_required" if reasons else "compared"
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    for opt in ("before-clash", "after-clash", "criteria"):
        parser.add_argument("--"+opt, type=Path)
    parser.add_argument("--encoding", help="Original read.log code page, e.g. gbk")
    parser.add_argument("--out", type=Path, required=True)
    args = vars(parser.parse_args(argv))
    out = args.pop("out").absolute()
    try:
        require(not out.exists() and out.resolve() == out, "Use a new output directory")
        for key in ("before", "after", "before_clash", "after_clash"):
            if args[key]:
                require(not out.is_relative_to(args[key].resolve()), "Output must be outside all jobs")
        report = review(**args)
        body = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
        out.mkdir(parents=True, exist_ok=False)
        with (out/"review.json").open("x", encoding="utf-8") as stream:
            stream.write(body+"\n")
    except (ValueError, OSError, TypeError, LookupError, AttributeError, OverflowError) as err:
        print("Invalid evidence:", err, file=sys.stderr)
        return 1
    print(report["status"], out/"review.json")
    print("Changed parts:", len(report["files"]["changed_parts"]))
    inst, pairs = report["instances"], report["pairs"]
    if inst:
        print("Moved:", len(inst["moved"]), "Affected:", len(inst["affected"]), "/", inst["after"])
        print("Affected pairs:", pairs["affected"], "/", pairs["total"],
              "Comparable:", pairs["candidate_count"], "Unchecked:", pairs["missing_after_count"])
    if report["review_reasons"]:
        print("Review:", ", ".join(report["review_reasons"]))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
