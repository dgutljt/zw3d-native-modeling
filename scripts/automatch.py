"""Match checked housing or shaft interfaces to a pool of checked standard parts."""
import json
import math
from pathlib import Path
import shutil

import assemble
import assembly
from assembly import require
from features import keys,mm,vector
import standard


def _candidate(family,d,L):
    rows=standard.find(family=family,shank_mm=d,length_mm=L)
    require(len(rows)==1,f"No catalogue match for {family} {d:g} x {L:g}")
    return rows[0]


def hardware(case_plan,bolt_file,pin_file,*,records=None):
    """Populate both hole patterns in a splitcase plan. Files share the case origin."""
    require(case_plan["kind"]=="axial_split_housing","Expected splitcase plan")
    a,b=vector(case_plan["bolt_z_mm"],2)
    length=round(b-a,6)
    require(abs(a+b)<1.e-6 and length>0,"Use a symmetric flange")
    points=[]
    placed=[]
    for field,family,name in (("bolt","ISO4762",bolt_file),("dowel","ISO8734",pin_file)):
        if name is None:
            continue
        assemble._name(name,{".z3prt"})
        d=mm(case_plan[field+"_d_mm"],True)
        row=_candidate(family,d,length)
        if records is not None:
            require(records[name]==row,"Chosen fastener differs from flange geometry")
        radius=row.get("head_mm",d)/2
        holes=case_plan[field+"_xy_mm"]
        require(holes,"Empty hole array")
        for xy in holes:
            x,y=vector(xy,2)
            require(all(math.hypot(x-u,y-v)>=radius+r for u,v,r in points),
                    "Overlapping heads or duplicate hole locations")
            points.append((x,y,radius))
            placed.append(dict(file=name,xyz_mm=[x,y,a],mode="fixed"))
    return placed


def _bearing(data):
    nominal=data["nominal"]
    if "model" in data:
        d,D,B=data["envelope_mm"]
        row=standard.find(family="DGBB",size=data["model"])[0]
        vals=nominal["variables_mm"]
        measured=(vals["sBore"],vals["sOD"],vals["sWidth"])
    else:
        row=data["standard"]
        require(row["family"]=="ACBB","Use checked bearing or ACBB")
        d,D,B=(row[k] for k in ("bore_mm","od_mm","width_mm"))
        measured=(nominal["drivers_mm"]["sBore"],nominal["diameter_mm"],nominal["length_mm"])
    require([d,D,B]==[row[k] for k in ("bore_mm","od_mm","width_mm")] and
            max(abs(mm(x,True)-v) for x,v in zip(measured,(d,D,B)))<1.e-5,
            "Inconsistent bearing dimensions")
    return d,D,B


def _pick(pool,D,width,bore):
    found=[(f,B) for f,(d,od,B) in pool.items()
           if (D is None or abs(D-od)<1.e-5) and (bore is None or abs(bore-d)<1.e-5)
           and B<=width+1.e-6]
    require(len(found)==1,f"Expected one match d={bore}, D={D}, width<={width}, found {found}")
    return found[0]


def seats(case,pool,bores=None):
    """Choose bearings by measured seat OD, available length and optional journal OD."""
    if "shaft_count" in case:
        n=case["shaft_count"]
        def seat(i,side):
            hole=case["nominal"]["openings"][f"Seat{i+1}_{side}"]
            x,y,z,u,v,w=vector(hole["bounds_mm"],6)
            D=mm(hole["diameter_mm"],True)
            require(max(abs(u-x-D),abs(v-y-D))<1.e-5,"Seat does not match its bounding box")
            return (x+u)/2,(y+v)/2,z,w,D
    else:
        n=len(case["seat_bores_mm"])
        def seat(i,side):
            x,y,_=vector(case["cavity_envelope_xyr_mm"][i])
            z,w=vector(case["seat_z_mm"][int(side=="rear")],2)
            return x,y,z,w,mm(case["seat_bores_mm"][i],True)
    bores=[None]*n if bores is None else vector(bores,n,True)
    placed=[]
    axes={}
    for side in ("front","rear"):
        for i in range(n):
            x,y,z,w,D=seat(i,side)
            f,B=_pick(pool,D,w-z,bores[i])
            if side=="front":
                axes[i]=x,y,w,pool[f][0]
            else:
                u,v,q,d=axes[i]
                require(max(abs(x-u),abs(y-v),abs(d-pool[f][0]))<1.e-5 and z>=q,
                        "Front and rear seats disagree")
            placed.append(dict(file=f,xyz_mm=[x,y,z if side=="front" else w-B]))
    return placed


def journals(shaft,pool,requests):
    """Match 1-based turned shaft segments to bearing bores. Lengths from the SDK."""
    drivers=shaft["nominal"]["drivers_mm"]
    require(isinstance(requests,list) and requests,"Specify journal requests")
    n=sum(k.startswith("sLen") for k in drivers)
    widths=[mm(drivers[f"sLen{i}"],True) for i in range(1,n+1)]
    require(abs(sum(widths)-shaft["nominal"]["length_mm"])<1.e-5,"Changed shaft length")
    occupied=set()
    placed=[]
    for item in requests:
        keys(item,"segment","side od_mm")
        i=item["segment"]
        side=item.get("side","start")
        require(side in ("start","end") and type(i) is int and 1<=i<=n and i not in occupied,
                "Use distinct valid shaft segments and side start or end")
        occupied.add(i)
        d=mm(drivers[f"sOD{i}"],True)
        D=mm(item["od_mm"],True) if "od_mm" in item else None
        f,B=_pick(pool,D,widths[i-1],d)
        z=sum(widths[:i-1]) if side=="start" else sum(widths[:i])-B
        placed.append(dict(file=f,xyz_mm=[0,0,z]))
    return placed


def _read(p):
    return json.loads(p.read_text("utf-8-sig"))


def _save(p,data):
    with p.open("x",encoding="utf-8") as stream:
        json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)


def sleeve_mate(shaft,candidates,j):
    """Match a simple through-bore to a turning shoulder. A cylindrical mate and a coincident plane."""
    keys(j,"segment side","")
    s=shaft["nominal"]["drivers_mm"]
    i,side=j["segment"],j["side"]
    n=sum(k.startswith("sLen") for k in s)
    require(type(i) is int and 1<=i<=n and side in ("start","end"),"Specify shoulder on a shaft segment")
    a=sum(s[f"sLen{k}"] for k in range(1,i))
    b=a+s[f"sLen{i}"]
    d=s[f"sOD{i}"]
    q=i+(1 if side=="end" else -1)
    require(s.get(f"sOD{q}",0)>d,"No positive shoulder at requested end")
    found=[]
    for f,r in candidates.items():
        values=r["nominal"]["drivers_mm"]
        h=values["sBore"]
        L=r["nominal"]["length_mm"]
        if abs(h-d)<1e-6 and L<=b-a+1e-6:found.append((f,L))
    require(len(found)==1,"No unique full-length sleeve")
    f,L=found[0]
    end=side=="end"
    return dict(file=f,xyz_mm=[0,0,b-L if end else a],mode="journal",
                mate=dict(base=[d,a,b,b if end else a],moving=[d,0,L,L if end else 0],
                          gap_mm=0,axis_same=False,plane_same=False))


def plan(spec,folder=Path(".")):
    """Resolve prior SDK receipts without changing them. Reject ambiguous part choices."""
    keys(spec,"root base","bearings shaft_d_mm journals bolts pins sleeves shoulder")
    require(type(spec.get("bearings",[])) is list,"Use a list of bearing run folders")
    sources={}
    def load(path,count=1):
        require(type(path) is str and path,"Missing run folder")
        directory=(folder/path).resolve(strict=True)
        data=_read(directory/"verified.json")
        names=[]
        for f,h in data["files_sha256"].items():
            if not f.lower().endswith(".z3prt"):
                continue
            assemble._name(f,{".z3prt"})
            file=directory/"pack"/f
            require(f not in sources and file.resolve()==file and file.is_file() and assembly.digest(file)==h,
                    "Repeated, missing, changed or linked part "+f)
            sources[f]=dict(path=str(file),sha256=h)
            names.append(f)
        require(len(names) in count if isinstance(count,tuple) else len(names)==count,"Wrong part count")
        return directory,data,names
    area,data,base=load(spec["base"],(1,2))
    components=[dict(file=f) for f in base]
    pool={}
    for name in spec.get("bearings",[]):
        _,b,files=load(name)
        pool[files[0]]=_bearing(b)
    if len(base)==2:
        import splitcase
        case=_read(area/"plan.json")
        require(case==json.loads(json.dumps(splitcase.plan(_read(area/"input.json")))),"Changed case plan")
        require(set(base)=={case[k]["name"]+".Z3PRT" for k in ("body","cover")} and
                all(case[k]==data[k] for k in ("bolt_xy_mm","dowel_xy_mm")),"Changed pattern or case")
        for part in ("body","cover"):
            actual=data[part]["nominal"]["drivers_mm"]
            require(all(abs(actual[f"Seat{i+1}"]-D)<1.e-5 for i,D in enumerate(case["seat_bores_mm"])),
                    "Case driver differs from catalogue")
        records={}
        files_by_role={}
        for key,f in (("bolts","ISO4762"),("pins","ISO8734")):
            if key in spec:
                _,receipt,files=load(spec[key])
                name=files_by_role[key]=files[0]
                row=records[name]=receipt["standard"]
                require(row["family"]==f,"Wrong hardware family")
                native=receipt["nominal"]
                if key=="pins":
                    require(abs(row["shank_mm"]-native["diameter_mm"])<1.e-5 and
                            abs(row["length_mm"]-native["length_mm"])<1.e-5,"Changed dowel")
                else:
                    target=standard.plan(dict(name="Trial",family=f,size=row["size"],
                                              length_mm=row["length_mm"]))["body"]["expected"]
                    require(math.isclose(native["volume_mm3"],target["volume_mm3"],rel_tol=1.e-6),
                            "Changed fastener")
        components.extend(hardware(case,files_by_role.get("bolts"),files_by_role.get("pins"),records=records))
    else:
        require("bolts" not in spec and "pins" not in spec,"Hardware requires a splitcase")
        case=data
    if "sleeves" in spec or "shoulder" in spec:
        require(set(spec)=={"root","base","sleeves","shoulder"} and len(base)==1 and type(spec["sleeves"]) is list,
                "Use one turned shaft and a sleeve pool")
        candidates={}
        for path in spec["sleeves"]:
            _,r,files=load(path)
            candidates[files[0]]=r
        components.append(sleeve_mate(data,candidates,spec["shoulder"]))
        pool=candidates
    elif "journals" in spec:
        require("shaft_d_mm" not in spec and len(base)==1,"Journal requests need one turned shaft")
        components.extend(journals(data,pool,spec["journals"]))
    elif pool:
        components.extend(seats(case,pool,spec.get("shaft_d_mm")))
    else:
        require("shaft_d_mm" not in spec,"Missing bearing pool")
    require(len(components)>len(base),"No matched hardware")
    root=spec["root"]
    layout=dict(parts_dir="parts",root=root,assemblies=[dict(file=root,components=components)])
    result=assemble.plan(layout)
    return dict(layout=layout,sources={k:sources[k] for k in result["parts"]},
                matched=len(components)-len(base),unused=sorted(set(pool)-set(result["parts"])))


def prepare(src,run):
    info=plan(_read(src),src.parent)
    run.mkdir(parents=True,exist_ok=False)
    parts=run/"parts"
    parts.mkdir()
    for k,rec in info["sources"].items():
        shutil.copyfile(rec["path"],parts/k)
        require(assembly.digest(parts/k)==rec["sha256"],"Changed part at copy")
    _save(run/"fit.json",info["layout"])
    return info


def pipeline(info,run,sdk,compile_only):
    import native
    require(_read(run/"fit.json")==info["layout"],"Changed fit layout")
    out=run/"assembly"
    p=assemble.prepare(run/"fit.json",out)
    require(p["files"]=={k:v["sha256"] for k,v in info["sources"].items()},"Parts changed before assembly")
    _save(out/"plan.json",p)
    rows=sdk(out,"assemble",assemble.header(p,native.literal),compile_only)
    if compile_only:
        return
    result=assemble.verify(p,out,rows)
    _save(out/"verified.json",result)
    shutil.copytree(out/"pack",run/"pack")
    for path in (out/"pack").iterdir():
        require(assembly.digest(path)==assembly.digest(run/"pack"/path.name),"Changed assembly file")
    return dict(result,matched=info["matched"],unused=info["unused"])
