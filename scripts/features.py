"""Native additive and subtractive ZW3D operations, coordinates in mm."""
from pathlib import Path
import json
import math
import re


def need(test, message):
    if not test:
        raise ValueError(message)


def keys(obj, required, optional=""):
    required = set(required.split())
    need(isinstance(obj,dict) and required <= set(obj) <= required | set(optional.split()),
         f"Expected fields {sorted(required)}, optional {optional!r}. Got {obj!r}")


def mm(x, positive=False):
    need(type(x) in (float,int) and -1e5 <= x <= 1e5 and (not positive or x>0),
         "Expected finite mm value" + (" >0" if positive else "") + f", got {x!r}")
    return float(x)


def vector(v, size=3, positive=False):
    need(isinstance(v,list) and len(v)==size, f"Expected a vector of length {size}")
    return [mm(t,positive) for t in v]


def plan(spec):
    keys(spec,"name material operations","expected")
    stem, material = spec["name"], spec["material"]
    need(isinstance(stem,str) and re.fullmatch(r"[\w-]{1,40}",stem)
         and not re.fullmatch(r"(?i)CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]",stem),
         "Choose a short filename stem without path or extension")
    need(isinstance(material,str) and material.strip() and material.isprintable() and len(material)<=40,
         "Specify a short material label or 待定")
    operations=spec["operations"]
    need(isinstance(operations,list) and 1<=len(operations)<=512,"Use 1 to 512 operations")
    steps, drivers, trial = [], {}, {}
    section = None

    def append(kind, args=(), cut=True, points=(), var=""):
        need(steps or not cut,"First operation must create a solid")
        steps.append(dict(source_index=index,kind=kind,args=list(args),cut=cut,points=list(points),variable=var))

    for index,op in enumerate(operations):
        need(isinstance(op,dict), "Each operation must be an object")
        kind=op.get("kind")
        cut=op.get("cut",kind in ("pocket","keyway","hole"))
        need(type(cut) is bool,"cut must be true or false")
        if kind in ("revolve","extrude","hole_group"):
            from freeform import expand
            driven = kind=="revolve" and "drive" in op
            if driven:
                need("origin" not in op and "axis" not in op,
                     "原生 drive 仅支持全局 Z 回转，指定 origin 和 axis 时请使用剖面重建")
                need(index==0 and op["drive"] in ("independent","shared_radii"),
                     "仅首个回转剖面可用 drive，选 independent 或 shared_radii")
                op = {k:v for k,v in op.items() if k!="drive"}
            expand(op,append)
            if driven:
                import section_drive
                section = section_drive.plan(steps[0]["points"],operations[0]["drive"]=="shared_radii")
                drivers.update(section["drivers_mm"])
        elif kind in ("plane_extrude","plane_holes","edge_fillet","edge_chamfer"):
            from spatial import expand
            need(steps or not kind.startswith("edge_"),"请在建立实体后选边")
            if kind=="plane_holes" and "counterbore" in op:
                from counterbore90 import cuts
                for layer in cuts(operations[0],op):
                    expand(layer,append)
            else:
                expand(op,append)
        elif kind=="rib":
            from patterns import rib
            need(steps,"加强筋需要基体")
            rib(op,append)
        elif kind=="revolve_at":
            from freeform import _section
            keys(op,"kind origin points","cut")
            path=_section(op["points"],True)
            append(13,[*vector(op["origin"]),1],cut,
                   [[p[1],p[0],*([p[3],p[2]] if len(p)==4 else [])] for p in path])
        elif kind=="thread_mark":
            keys(op,"kind d pitch z_min z_max start")
            d,pitch=mm(op["d"],True),mm(op["pitch"],True)
            lo,hi=mm(op["z_min"]),mm(op["z_max"])
            need(steps and hi>lo and pitch<d and op["start"] in ("low","high"),
                 "外螺纹标记需已有同轴外圆、正螺距、递增 Z 范围和起端 low 或 high")
            append(8,[lo,hi,d,pitch,int(op["start"]=="high")],False)
        elif kind in ("box","pocket","keyway"):
            keys(op,"kind min size","cut radius" if kind=="box" else "radius")
            x,y,z=vector(op["min"])
            a,b,h=vector(op["size"],positive=True)
            r=mm(op.get("radius",0))
            need(0<=2*r<min(a,b),"XY corner radius must be smaller than half the shorter side")
            if not r:
                append(1,[x,y,z,a,b,h],cut)
            else:
                d=r*(1-math.sqrt(.5))
                X,Y=x+a,y+b
                path=[[x+r,y],[X-r,y,X-d,y+d],[X,y+r],[X,Y-r,X-d,Y-d],
                      [X-r,Y],[x+r,Y,x+d,Y-d],[x,Y-r],[x,y+r,x+d,y+d]]
                append(6,[z,h],cut,path)
        elif kind in ("cylinder","hole","bore"):
            keys(op,"kind base d length",{"cylinder":"cut axis","hole":"axis","bore":"variable trial_d"}[kind])
            p=vector(op["base"])
            d,h=mm(op["d"],True),mm(op["length"],True)
            a=[*p,d/2,h]
            if kind=="bore":
                key=op.get("variable")
                need(isinstance(key,str) and re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,18}",key)
                     and key.lower() not in {k.lower() for k in drivers}, "Bore needs a unique ASCII variable")
                need(round(d,3)==d,"Bore variable supports 0.001 mm increments")
                drivers[key]=d
                append(4,a,var=key)
                if "trial_d" in op:
                    test=mm(op["trial_d"],True)
                    need(not trial and test!=d and round(test,3)==test,"Set one different trial_d, 0.001 mm increments")
                    trial={key:test}
            else:
                axis=vector(op.get("axis",[0,0,1]))
                length=math.hypot(*axis)
                need(length>1e-9,"Axis vector cannot be zero")
                append(2,a+[v/length for v in axis],cut)
        elif kind=="polar_feature":
            keys(op,"kind center count pcd")
            n=op["count"]
            need(type(n) is int and 2<=n<=160,"环形复用需要 2 至 160 个实例")
            need(steps and steps[-1]["kind"] in (1,2,6,7,13) and len(steps)>1,
                 "环形复用须紧跟单个拉伸、块、圆柱或回转特征")
            append(3,[n,mm(op["pcd"],True),*vector(op["center"],2)],steps[-1]["cut"])
        elif kind=="bolt_circle":
            keys(op,"kind pcd count d z length","counterbore angle_deg center")
            n=op["count"]
            need(type(n) is int and 2<=n<=160,"Expected 2 to 160 equally spaced holes")
            pcd=mm(op["pcd"],True)
            angle=math.radians(mm(op.get("angle_deg",0)))
            origin=vector(op.get("center",[0,0]),2)
            layers=[op]
            if "counterbore" in op:
                cb=op["counterbore"]
                keys(cb,"d z length")
                need(mm(cb["d"],True)>mm(op["d"],True),"Counterbore must exceed hole diameter")
                need(mm(cb["z"])<=mm(op["z"])+mm(op["length"],True) and
                     mm(op["z"])<=mm(cb["z"])+mm(cb["length"],True), "Counterbore must reach pilot hole")
                layers.append(cb)
            for layer in layers:
                d,h=mm(layer["d"],True),mm(layer["length"],True)
                need(d<pcd*math.sin(math.pi/n),"Adjacent holes must have positive clearance")
                append(2,[origin[0]+pcd*math.cos(angle)/2,origin[1]+pcd*math.sin(angle)/2,mm(layer["z"]),d/2,h,0,0,1])
                append(3,[n,pcd,*origin] if any(origin) else [n,pcd])
        elif kind in ("chamfer","round"):
            keys(op,"kind r z size face")
            r,z,c=mm(op["r"],True),mm(op["z"]),mm(op["size"],True)
            need(c<r and op["face"] in ("bottom","top"),"Choose top or bottom, 0 < size < r")
            dz=c if op["face"]=="bottom" else -c
            path=[[z,r],[z+dz,r],[z,r-c]]
            if kind=="round":
                t=1-math.sqrt(.5)
                path[1].extend([z+dz*t,r-c*t])
            append(5,points=path)
        elif kind=="groove":
            keys(op,"kind r_min r_max z width")
            a,b,z,w=mm(op["r_min"],True),mm(op["r_max"],True),mm(op["z"]),mm(op["width"],True)
            need(a<b,"Groove needs r_min < r_max")
            append(5,points=[[z,a],[z,b],[z+w,b],[z+w,a]])
        else:
            raise ValueError(f"Unsupported operation {index}: {kind!r}")
    expected=spec.get("expected",{})
    keys(expected,"","volume_mm3 trial_volume_mm3 bounds_mm")
    for k in ("volume_mm3","trial_volume_mm3"):
        if k in expected:
            need(type(expected[k]) in (int,float) and 0<expected[k]<1e18,"Invalid expected volume")
    need("trial_volume_mm3" not in expected or trial,"A trial volume requires trial_d")
    if "bounds_mm" in expected:
        box=vector(expected["bounds_mm"],6)
        need(all(lo<hi for lo,hi in zip(box[:3],box[3:])),"Invalid bounds")
    result=dict(name=stem,material=material,steps=steps,drivers_mm=drivers,trial_mm=trial,expected=expected)
    if section:result["section"]=section
    return result


def prepare(src,run):
    spec=json.loads(Path(src).read_text(encoding="utf-8-sig"))
    info=plan(spec)
    run.mkdir(parents=True,exist_ok=False)
    (run/"pack").mkdir()
    (run/"trial").mkdir()
    (run/"input.json").write_text(json.dumps(spec,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    return info


def header(info,literal):
    def values(v):
        return "{"+",".join(format(x,".16g") for x in v)+"}"
    pts=[]
    ops=[]
    for s in info["steps"]:
        ops.append("{%d,%d,%s,%d,%d,%s}"%(s["kind"],s["cut"],values(s["args"]),len(pts),
                   len(s["points"]),literal(s["variable"])))
        for p in s["points"]:
            pts.append(values([*p,1] if len(p)==4 else [*p,0,0,0]))
    key,val=next(iter(info["trial_mm"].items()),("",0))
    extra=[]
    if info.get("section"):
        import section_drive
        extra.append(section_drive.header(info["section"],literal))
    return "\n".join(extra+[
        "static const char *partStem="+literal(info["name"])+";",
        "static const char *partMaterial="+literal(info["material"])+";",
        "static const char *trialName="+literal(key)+";",
        f"static const double trialValue={val:.16g};",
        "static const CutPoint loopPoints[]={"+(",\n".join(pts) or "{}")+"};",
        "static const Step sequence[]={"+",\n".join(ops)+"};"])


def verify(info,run,rows):
    volumes=[float(r[2]) for r in rows if r[0]=="step"]
    final_only=info.get("measure_at_end",False)
    if final_only:
        need([int(r[1]) for r in rows if r[0]=="built"]==list(range(len(info["steps"])))
             and len(volumes)==1 and math.isfinite(volumes[0]) and volumes[0]>0,"未完成整件建模")
    else:
        need(len(volumes)==len(info["steps"]),"Incomplete operation log")
    prev=volumes[0] if final_only else 0
    for i,(s,v) in enumerate(zip(info["steps"],[] if final_only else volumes)):
        changed=math.isclose(v,prev,rel_tol=1e-7,abs_tol=1e-5) if s["kind"]==8 else (v<prev if s["cut"] else v>prev)
        need(math.isfinite(v) and v>0 and changed,
             f"Operation {i} did not produce the intended volume change")
        prev=v
    expected=info["expected"]
    result={"volumes_mm3":volumes}
    if final_only:result.update(measured_at_end=True,completed_steps=len(info["steps"]))
    if info.get("section"):
        states=[r[1:] for r in rows if r[0]=="section_constraint"]
        need(len(states)==1 and len(states[0])==4 and states[0][0]=="1" and
             states[0][2:]==["0","0"],"回转剖面未全约束")
        result["section_fully_constrained"]=True
    marks=[r[1:] for r in rows if r[0]=="thread_mark"]
    need(len(marks)==sum(s["kind"]==8 for s in info["steps"]),"螺纹标记缺失")
    if marks:result["thread_marks"]=marks
    trial=info["trial_mm"]
    phases=("nominal","edited","restored") if trial else ("nominal",)
    for phase in phases:
        solid=[r for r in rows if r[:2]==["solid",phase]]
        need(len(solid)==1,"Missing or duplicate solid snapshot: "+phase)
        _,_,n,mat,v,*bounds=solid[0]
        volume=float(v)
        need(mat==info["material"],"Unexpected material after reopen")
        hist=[r for r in rows if r[:2]==["feature",phase]]
        need(len(hist)==int(n)>=len(info["steps"]) and all(r[4]=="0" for r in hist),"Invalid feature history")
        target=expected.get("trial_volume_mm3" if phase=="edited" else "volume_mm3")
        need(math.isfinite(volume) and volume>0,"Invalid solid volume")
        if target is not None:
            need(math.isclose(volume,target,rel_tol=1e-6,abs_tol=1e-5),f"{phase} expected {target}, got {v} mm3")
        box=list(map(float,bounds))
        need(len(box)==6 and all(map(math.isfinite,box)),"Invalid bounding box")
        if phase!="edited":
            need(math.isclose(volume,prev,rel_tol=1e-7,abs_tol=1e-5),"Volume changed on reopen")
            if "bounds_mm" in expected:
                need(max(abs(a-b) for a,b in zip(box,expected["bounds_mm"]))<1.e-4,"Unexpected bounding box")
        wanted=dict(info["drivers_mm"])
        if phase=="edited":
            wanted.update(trial)
            key=next(iter(trial))
            need((volume-prev)*(trial[key]-info["drivers_mm"][key])<0,"Bore driver did not change solid as expected")
        got={r[2]:float(r[3]) for r in rows if r[:2]==["parameter",phase]}
        need(got.keys()==wanted.keys() and all(math.isclose(got[k],x,abs_tol=1e-7) for k,x in wanted.items()),
             "Bore variables did not persist")
        result[phase]=dict(material=mat,volume_mm3=volume,bounds_mm=box,drivers_mm=got,
                           features=int(n),templates=[r[3] for r in hist])
    outputs=[run/"pack"/(info["name"]+ext) for ext in ((".Z3PRT",) if info.get("skip_step") else (".Z3PRT",".stp"))]
    if trial:
        need(result["nominal"]==result["restored"],"Nominal part changed during edit trial")
        outputs.append(run/"trial"/"FeatureTest.Z3PRT")
    need(all(p.is_file() and p.stat().st_size>0 for p in outputs),"Missing part or STEP")
    return result
