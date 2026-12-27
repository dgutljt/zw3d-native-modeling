"""Prepare a reproducible offline plan, or explicitly build and run it in isolated ZW3D."""
import argparse
from importlib import import_module
import json
import os
from pathlib import Path


def write_json(path, obj):
    with path.open("x",encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)


def sdk(run, mode, header, compile_only=False):
    import native
    job=native.build(run,mode,header)
    print("Compiled:",job[3],flush=True)
    if compile_only:return
    return native.execute(run,*job)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["turn","inspect","gear","features","assemble","rename","bevel","drive","pair","housing","bearing","spline","explode","movie","edit","splitcase","webgear","involute","clash","standard","automatch","refit","audit","reducer"])
    parser.add_argument("input",type=Path,help="Model JSON or flat native folder for inspect")
    parser.add_argument("--root",help="inspect only: main assembly filename including extension")
    parser.add_argument("--out",required=True,type=Path,help="New, per-run scratch directory")
    opt=parser.add_mutually_exclusive_group()
    opt.add_argument("--compile",action="store_true",help="Compile only, no CAD session")
    opt.add_argument("--execute",action="store_true",help="Build and run the isolated SDK job")
    a=parser.parse_args(argv)
    run=a.out.absolute()
    if run.resolve()!=run or run.exists():
        raise ValueError("Use a new plain directory without links or ..")
    if a.root and a.mode!="inspect":parser.error("--root is for inspect only")
    mod=import_module({"turn":"turned","inspect":"assembly"}.get(a.mode,a.mode))
    src=a.input.resolve(strict=True)
    if a.mode=="turn":
        spec=json.loads(src.read_text("utf-8-sig"))
        info=mod.plan(spec)
        run.mkdir(parents=True,exist_ok=False)
        (run/"pack").mkdir()
        (run/"trial").mkdir()
        write_json(run/"input.json",spec)
    elif a.mode=="inspect":
        info=mod.prepare(src,a.root,run)
    else:
        info=mod.prepare(src,run)
    write_json(run/"plan.json",info)
    print("Plan:",run/"plan.json",flush=True)
    if a.mode=="reducer" and info.get("implicit_resets"):
        print("REVIEW: implicit reset to template defaults:",", ".join(info["implicit_resets"]))
        if a.compile or a.execute:mod.check_resets(info)
    if not (a.compile or a.execute):return
    import native
    native.resolve_tools()
    if a.mode in ("movie","explode") and not a.compile and info.get("video") is not False:
        import studio
        studio.require_tools()
    if a.mode in ("rename","pair","spline","explode","splitcase","involute","standard","automatch","refit","reducer"):
        os.environ.setdefault("ZIG_GLOBAL_CACHE_DIR",str(run.parent/".zw-zig-cache"))
        result=mod.pipeline(info,run,sdk,a.compile)
    else:
        header=mod.header(info,native.literal)
        rows=sdk(run,a.mode,header,a.compile)
        if not a.compile:result=mod.verify(info,run,rows)
    if a.compile:return
    result["files_sha256"]={p.name:native.digest(p) for p in sorted((run/"pack").iterdir()) if p.is_file()}
    if a.mode in {"reducer","assemble","inspect","clash","audit"}:
        job=run/"assembly" if a.mode=="reducer" else run
        evidence=[run/"plan.json",job/"guard.log",job/"read.log"]
        if a.mode=="clash":evidence.extend(run/name for name in mod.METHOD_FILES)
        result["readback_sha256"]={f.relative_to(run).as_posix():native.digest(f) for f in evidence}
    write_json(run/"verified.json",result)
    print("Checked:",run/"verified.json")
    if result.get("passed") is False:raise SystemExit(2)


if __name__=="__main__":
    main()
