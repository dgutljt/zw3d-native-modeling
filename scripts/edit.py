"""Inspect or edit named length drivers in an isolated copy of a standalone part."""
import json
import math
from pathlib import Path
import re
import shutil
from assembly import require, digest
from turned import dimension


def prepare(src, run):
    spec=json.loads(src.read_text("utf-8-sig"))
    require(isinstance(spec,dict) and "source" in spec and
            not set(spec)-{"source","source_sha256","set_mm","name","expect_span_mm","expect_volume_mm3","preserve_name"},
            "Specify source, optionally name/set_mm and expected span or volume")
    model=src.parent/spec["source"]
    require(not model.is_symlink(),"No linked model")
    model=model.resolve(strict=True)
    require(model.is_file() and model.suffix.lower()==".z3prt" and model.stat().st_size
            and model.name.isprintable() and len(model.name.encode("mbcs"))<=120,
            "Select a standalone .Z3PRT file with a short name")
    values=spec.get("set_mm",{})
    require(isinstance(values,dict) and len(values)<=64,"Use at most 64 named dimensions")
    for key,x in values.items():
        require(re.fullmatch(r"[^\W\d]\w{0,30}",key) and len(key.encode("mbcs"))<=31,
                "Invalid driver name: "+key)
        values[key]=dimension(x)
    name=spec.get("name")
    if values:
        keep=spec.get("preserve_name",False)
        require(type(keep) is bool and (not keep or "source_sha256" in spec),
                "Preserving a name requires an explicit source fingerprint")
        require(isinstance(name,str) and re.fullmatch(r"[\w-]{1,40}",name)
                and not re.fullmatch(r"(?i)CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]", name)
                and (model.stem==name if keep else model.stem.casefold()!=name.casefold()),
                "Use a new name or explicitly preserve the original name")
    else:
        require(set(spec)<={"source","source_sha256"},"For discovery give source and optional fingerprint")
    h=digest(model)
    if "source_sha256" in spec:
        require(spec["source_sha256"]==h,"Source changed since planning")
    if "expect_span_mm" in spec:
        span=spec["expect_span_mm"]
        require(isinstance(span,list) and len(span)==3,"Expected X/Y/Z span in mm")
        for x in span:dimension(x)
    if "expect_volume_mm3" in spec:
        x=spec["expect_volume_mm3"]
        require(type(x) in (int,float) and math.isfinite(x) and x>0,"Invalid volume")
    run.mkdir(parents=True,exist_ok=False)
    (run/"source").mkdir()
    (run/"pack").mkdir()
    staged=run/"source"/model.name
    shutil.copyfile(model,staged)
    require(digest(staged)==h,"Source copy mismatch")
    return dict(spec, source=str(model),source_sha256=h,set_mm=values)


def header(p,literal):
    name=p.get("name","discovery")
    out=["static const char* "+k+"="+literal(v)+";" for k,v in
         [("sourceLeaf",Path(p["source"]).name),("editedLeaf",name+".Z3PRT"),("stepLeaf",name+".stp")]]
    out.append("static const int editCount=%d;"%len(p["set_mm"]))
    out.append("static const bool preserveName="+("true" if p.get("preserve_name") else "false")+";")
    out.append("static const EditDriver edits[]={")
    out.extend("{%s,%.3f},"%(literal(k),x) for k,x in p["set_mm"].items())
    return "\n".join(out+["{NULL,0}};"])


def _sample(rows, phase):
    def data(key):
        return [r[2:] for r in rows if r[:2]==[key,phase]]
    variables={}
    for k,x,t,sub,unit,editable,expr in data("var"):
        require(k not in variables and math.isfinite(float(x)),"Bad driver "+k)
        variables[k]=dict(value=float(x),expression=expr,editable_mm=editable=="1",
                          sdk_type=[int(t),int(sub),int(unit)])
    material=data("material")
    require(len(material)==1 and len(material[0])==1,"Missing material readback")
    history=data("feature")
    require(history and all(st=="0" and int(idx)==i for i,(idx,t,st) in enumerate(history)),
            "Invalid feature history")
    bodies=[]
    for idx,v,*box in data("shape"):
        box=list(map(float,box))
        require(int(idx)==len(bodies) and float(v)>0 and len(box)==6 and
                all(map(math.isfinite,box+[float(v)])) and all(box[i]<box[i+3] for i in range(3)),
                "Invalid body measurements")
        bodies.append(dict(volume_mm3=float(v),box_mm=box))
    require(bodies,"No solid body")
    span=[max(b["box_mm"][i+3] for b in bodies)-min(b["box_mm"][i] for b in bodies)
          for i in range(3)]
    return dict(variables=variables,material=material[0][0],features=[t for _,t,_ in history],
                bodies=bodies,volume_mm3=sum(b["volume_mm3"] for b in bodies),span_mm=span)


def verify(p,run,rows):
    model=Path(p["source"])
    require(digest(model)==digest(run/"source"/model.name)==p["source_sha256"],"Source changed")
    old=_sample(rows,"before")
    result=dict(before=old,source_sha256=p["source_sha256"])
    if not p["set_mm"]:return result
    new=_sample(rows,"after")
    if p.get("preserve_name"):
        roots=[r[1:] for r in rows if r[0]=="edit_root"]
        require(len(roots)==3 and len(roots[0])==2 and roots[0][1] and
                roots==[[phase,roots[0][1]] for phase in ("before","after","baseline")],
                "Internal root changed")
        result.update(preserved_root=roots[0][1],assembly_checked=False)
    require(old==_sample(rows,"baseline"),"Staged baseline changed")
    change=verify_change(p,old,new)
    for ext in (".Z3PRT",".stp"):
        path=run/"pack"/(p["name"]+ext)
        require(path.is_file() and path.stat().st_size,"Missing edited file: "+path.name)
    return dict(result,baseline_reopened=True,**change)


def verify_change(p,old,new):
    require(all(old[k]==new[k] for k in ("features","material")) and
            len(old["bodies"])==len(new["bodies"]),"History, material or body count changed")
    a,b=old["variables"],new["variables"]
    require(a.keys()==b.keys() and p["set_mm"].keys()<=a.keys(),"Driver list mismatch")
    for key,d in a.items():
        e=b[key]
        require(d["sdk_type"]==e["sdk_type"],"Changed variable type: "+key)
        if key in p["set_mm"] or d["editable_mm"]:
            require(d["editable_mm"] and e["editable_mm"] and
                    abs(e["value"]-p["set_mm"].get(key,d["value"]))<1e-7,
                    "Unpersisted or unexpected driver change: "+key)
        else:
            require(d["expression"]==e["expression"],"Changed expression: "+key)
    dv=new["volume_mm3"]-old["volume_mm3"]
    ds=[x-y for x,y in zip(new["span_mm"],old["span_mm"])]
    require(any(abs(x)>1e-6 for x in ds+[dv]),"No measurable span or volume change")
    if "expect_span_mm" in p:
        require(all(abs(x-y)<1e-5 for x,y in zip(new["span_mm"],p["expect_span_mm"])),
                "Unexpected span")
    if "expect_volume_mm3" in p:
        require(math.isclose(new["volume_mm3"],p["expect_volume_mm3"],rel_tol=1e-7,abs_tol=1e-6),
                "Unexpected volume")
    return dict(after=new,delta_span_mm=ds,delta_volume_mm3=dv,
                changed=[k for k in a if a[k]!=b[k]])
