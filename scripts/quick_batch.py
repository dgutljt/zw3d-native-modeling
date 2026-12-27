"""One native session for independent, same-name part trials or read-only discovery."""
import math
from pathlib import Path
import shutil

import edit
from assembly import digest, require
from edit_plan import ENCODING, TOKEN
from quick_lookup import resolve_driver
from turned import dimension


def prepare(items, run, export_step=False):
    require(isinstance(items,list) and items and type(export_step) is bool,
            "Supply a non-empty list of parts and a boolean STEP option")
    parts, names = [], set()
    for item in items:
        require(isinstance(item,dict) and {"source","source_sha256","set_mm"} <= item.keys()
                <= {"source","source_sha256","set_mm","before_mm"}, "Invalid part request")
        src=Path(item["source"])
        require(src.is_absolute() and not src.is_symlink() and src.is_file() and src.stat().st_size
                and src.suffix.lower()==".z3prt", "Expected a standalone .Z3PRT: "+str(src))
        src=src.resolve(strict=True)
        require(src.name.isprintable() and len(src.name.encode(ENCODING))<=120
                and src.name.casefold() not in names, "Invalid or duplicate filename: "+src.name)
        names.add(src.name.casefold())
        targets, expected=item["set_mm"], item.get("before_mm",{})
        require(isinstance(targets,dict) and len(targets)<=64 and isinstance(expected,dict)
                and expected.keys()<=targets.keys(), "Use up to 64 named dimensions: "+src.name)
        values={}
        for key,x in targets.items():
            require(isinstance(key,str) and TOKEN.fullmatch(key) and len(key.encode(ENCODING))<=31,
                    "Invalid driver name: "+str(key))
            values[key]=dimension(x)
            if key in expected:
                old=expected[key]
                require(type(old) in (int,float) and math.isfinite(old) and abs(old-values[key])>1e-7,
                        "Invalid or unchanged value: "+key)
        h=digest(src)
        require(h==item["source_sha256"], "Source changed since planning: "+src.name)
        parts.append(dict(source=str(src),source_sha256=h,set_mm=values,before_mm=dict(expected)))
    writing=bool(parts[0]["set_mm"])
    require(all(bool(p["set_mm"])==writing for p in parts) and (writing or not export_step),
            "Use either read-only discovery or explicit changes on every part")
    run.mkdir(parents=True,exist_ok=False)
    (run/"source").mkdir()
    if writing:(run/"trial").mkdir()
    for p in parts:
        src=Path(p["source"])
        baseline=run/"source"/src.name
        shutil.copyfile(src,baseline)
        require(digest(baseline)==p["source_sha256"],"Source copy mismatch: "+src.name)
        if writing:
            trial=run/"trial"/src.name
            shutil.copyfile(baseline,trial)
            require(digest(trial)==p["source_sha256"],"Trial copy mismatch: "+src.name)
    return dict(items=parts,export_step=export_step)


def header(plan,literal):
    out=["static const bool preserveName=true;"]
    parts=[]
    for i,p in enumerate(plan["items"]):
        src=Path(p["source"])
        step=literal(src.with_suffix(".stp").name) if plan["export_step"] else "NULL"
        drivers="NULL"
        if p["set_mm"]:
            drivers="drivers%d"%i
            out.append("static const QuickDriver "+drivers+"[]={")
            for k,x in p["set_mm"].items():
                old=p["before_mm"].get(k)
                out.append("{%s,%.3f,%.17g,%s}," % (literal(k),x,old or 0,
                                                      "false" if old is None else "true"))
            out.append("};")
        parts.append("{%s,%s,%s,%d},"%(literal(src.name),step,drivers,len(p["set_mm"])))
    return "\n".join(out+["static const QuickPart batchParts[]={"]+parts+["};"])


def _verify_part(p,run,rows):
    src=Path(p["source"])
    require(digest(src)==digest(run/"source"/src.name)==p["source_sha256"],"Source changed")
    phases=("before","after") if p["set_mm"] else ("before",)
    roots=[r[1:] for r in rows if r[0]=="edit_root"]
    require(roots and len(roots[0])==2 and roots[0][1] and
            roots==[[phase,roots[0][1]] for phase in phases],"Invalid or changed root")
    before=edit._sample(rows,"before")
    result=dict(source=str(src),source_sha256=p["source_sha256"],before=before,
                preserved_root=roots[0][1],assembly_checked=False)
    if p["set_mm"]:
        after=edit._sample(rows,"after")
        for key,target in p["set_mm"].items():
            for sample in (before,after):
                require(resolve_driver(sample["variables"],key)==key,"Driver name mismatch: "+key)
            value=before["variables"][key]["value"]
            require(abs(value-p["before_mm"].get(key,value))<=1e-7 and abs(value-target)>1e-7,
                    "Unexpected or unchanged starting value: "+key)
        result.update(edit.verify_change(p,before,after),baseline_reopened=False)
    return result


def verify(plan,run,rows):
    """Publish only after every reopened part passes, without exposing SDK backup files."""
    items=plan["items"]
    marks=[i for i,r in enumerate(rows) if r[0] in ("batch_part","batch_done")]
    require(len(marks)==2*len(items) and rows[-1]==["end","0"],"Incomplete batch")
    parts,files={},{}
    for i,p in enumerate(items):
        leaf=Path(p["source"]).name
        start,end=marks[2*i:2*i+2]
        require(rows[start]==["batch_part",leaf] and rows[end]==["batch_done",leaf],
                "Unexpected part order: "+leaf)
        try:
            parts[leaf]=_verify_part(p,run,rows[start+1:end])
        except ValueError as exc:
            raise ValueError(leaf+": "+str(exc)) from exc
        if p["set_mm"]:
            trial=run/"trial"/leaf
            for path in ([trial,trial.with_suffix(".stp")] if plan["export_step"] else [trial]):
                require(path.is_file() and not path.is_symlink() and path.stat().st_size,
                        "Missing edited file: "+path.name)
                files[path.name]=digest(path)
            require(files[leaf]!=p["source_sha256"],"Trial was not saved: "+leaf)
    if files:
        pending=run/"pending"
        pending.mkdir()
        for name in files:
            (run/"trial"/name).rename(pending/name)
        pending.rename(run/"pack")
    return dict(parts=parts,files_sha256=files)
