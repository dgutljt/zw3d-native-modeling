"""Bounded translation trials of one nominated fixed instance; recheck all pairs."""
import json
import math
from pathlib import Path
import shutil

import assemble
import assembly
from assembly import require
import clash
from features import keys,mm,vector


def _save(path,value):
    with path.open("x",encoding="utf-8") as stream:
        json.dump(value,stream,indent=2,ensure_ascii=False,allow_nan=False)


def _trial(info,step):
    require(type(step) is int and 0<=step<=info["max_steps"],"Step exceeds authorized search")
    a=info["assembly"]
    root=a["root"]
    comps=[dict(c) for c in a["assemblies"][root]]
    offset=step*info["step_mm"]
    c=comps[info["component"]-1]
    frame=c["matrix"]=c["matrix"].copy()
    for i,v in enumerate(info["axis"]):
        frame[4*i+3]+=v*offset
    return dict(root=root,parts_dir="parts",assemblies=[dict(file=root,components=comps)])


def plan(data):
    keys(data,"layout component axis step_mm max_steps","clearance_mm")
    raw=data["layout"]
    require(type(raw) is dict and type(raw.get("parts_dir")) is str and raw["parts_dir"],
            "Provide an assemble layout including parts_dir")
    a=assemble.plan(raw)
    comps=a["assemblies"][a["root"]]
    require(len(a["order"])==1 and 2<=len(comps)<=128 and all(c["mode"]=="fixed" for c in comps),
            "Use 2..128 direct fixed components only")
    n,steps=data["component"],data["max_steps"]
    require(type(n) is int and 1<=n<=len(comps),"Use a one-based component ordinal")
    require(type(steps) is int and 1<=steps<=8,"Use 1..8 correction steps")
    axis=vector(data["axis"],3)
    require(abs(math.hypot(*axis)-1)<1.e-8,"Specify a unit direction")
    delta=mm(data["step_mm"],True)
    gap=mm(data.get("clearance_mm",0))
    require(gap>=0,"Use a nonnegative required clearance")
    return dict(assembly=a,component=n,axis=axis,step_mm=delta,max_steps=steps,clearance_mm=gap)


def prepare(src,run):
    spec=json.loads(src.read_text("utf-8-sig"))
    info=plan(spec)
    source=(src.parent/spec["layout"]["parts_dir"]).resolve(strict=True)
    require(source.is_dir() and not run.is_relative_to(source),"Use output outside the parts folder")
    parts=run/"parts"
    parts.mkdir(parents=True,exist_ok=False)
    hashes={}
    for name in info["assembly"]["parts"]:
        p=source/name
        require(p.is_file() and p.resolve()==p and not p.is_symlink() and p.stat().st_size,"Missing or linked part")
        hashes[name]=assembly.digest(p)
        shutil.copyfile(p,parts/name)
        require(assembly.digest(parts/name)==hashes[name],"Copy changed")
    info["hashes"]=hashes
    _save(run/"input.json",spec)
    _save(run/"proposals.json",[_trial(info,i) for i in range(info["max_steps"]+1)])
    return info


def _cycle(info,run,sdk,compile_only,i):
    import native
    name=f"attempt{i}"
    path=run/(name+".json")
    layout=_trial(info,i)
    _save(path,layout)
    out=run/name
    p=assemble.prepare(path,out)
    require(p["files"]==info["hashes"],"Parts changed between trials")
    _save(out/"plan.json",p)
    rows=sdk(out,"assemble",assemble.header(p,native.literal),compile_only)
    if not compile_only:
        result=assemble.verify(p,out,rows)
        _save(out/"verified.json",result)
    check=run/(name+"_check")
    controls=dict(pack=name+"/pack",root=p["root"],clearance_mm=info["clearance_mm"])
    if compile_only:
        check.mkdir()
        c=dict(clash.plan(controls),files={p["root"]:"",**info["hashes"]})
    else:
        scan=run/(name+"_check.json")
        _save(scan,controls)
        c=clash.prepare(scan,check)
    _save(check/"plan.json",c)
    rows=sdk(check,"clash",clash.header(c,native.literal),compile_only)
    if compile_only:
        return
    report=clash.verify(c,check,rows)
    _save(check/"verified.json",report)
    return report


def pipeline(info,run,sdk,compile_only):
    history=[]
    for i in range(info["max_steps"]+1):
        report=_cycle(info,run,sdk,compile_only,i)
        if compile_only:
            return
        history.append(dict(attempt=i,translation_mm=[i*info["step_mm"]*x for x in info["axis"]],
                            passed=report["passed"],issues=report["issues"],
                            check=f"attempt{i}_check/verified.json"))
        if report["passed"] or any(q["status"]=="unknown" for q in report["issues"]):
            break
    if report["passed"]:
        source=run/f"attempt{i}"/"pack"
        shutil.copytree(source,run/"pack")
        for p in source.iterdir():
            require(assembly.digest(p)==assembly.digest(run/"pack"/p.name),"Trial result changed")
        _save(run/"accepted.json",_trial(info,i))
    else:
        # Keep failed assemblies only as diagnostic evidence, never in the release folder.
        (run/"pack").mkdir()
    print("Refit decision:","PASS" if report["passed"] else "REVIEW",flush=True)
    return dict(passed=report["passed"],component=info["component"],trials=history,
                selected=i if report["passed"] else None,final_check=report)
