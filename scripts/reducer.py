"""Build a linked two-stage teaching fixture on fresh copies. Optional verified input cache."""
from collections import Counter
from importlib import import_module
from pathlib import Path
import json,shutil
import linkage,assemble,automatch,splitcase,bearing,standard
from assembly import digest,require

def read(p):return json.loads(p.read_text("utf-8-sig"))
def put(p,x):
    with p.open("x",encoding="utf8") as f:json.dump(x,f,indent=2,ensure_ascii=False,allow_nan=False)

def train(spec):
    require(set(spec)<={"root","changes","reuse","previous"},"Unknown reducer option")
    root=spec.get("root","V5_Twin.Z3ASM")
    template=read(Path(__file__).resolve().parents[1]/"assets/train.json")
    data=linkage.plan(dict(template,changes=spec.get("changes",{})))
    p=data["updated"]["inputs"]
    v=data["updated"]["values"]
    for name,kind in data["modes"].items():
        import_module("turned" if kind=="turn" else kind).plan(p[name])
    body=json.loads(json.dumps(splitcase.plan(p["case"])))
    points=[0,v["a1"],v["x3"]]
    def part(name,i,z,yaw=0):
        return dict(file=name+".Z3PRT",xyz_mm=[points[i],0,z],rpy_deg=[0,0,yaw])
    parts=[part("H5_Body",0,0),part("H5_Lid",0,0)]
    parts.extend(part(f"S{i+1}",i,z) for i,z in enumerate([-56,-18,-18]))
    for j,i in enumerate([0,1,1,2],1):
        parts.append(part("G"+str(j),i,8 if j<3 else 38,0 if j%2 else 180-180/v["z"+str(j)]))
    pool={}
    for i in range(1,4):
        b=bearing.plan(p["b"+str(i)])
        pool[b["name"]+".Z3PRT"]=tuple(b[k] for k in ("bore_mm","od_mm","width_mm"))
    parts+=automatch.seats(body,pool,[20,25,30])
    items={p[k]["name"]+".Z3PRT":standard.plan(p[k])["record"] for k in ["bolt","pin"]}
    parts+=automatch.hardware(body,"Bolt6.Z3PRT","Pin5.Z3PRT",records=items)
    for component in parts:
        component.setdefault("mode","fixed")
    layout=dict(root=root,parts_dir="parts",assemblies=[dict(file=root,components=parts)])
    assert_layout=assemble.plan(layout)
    needed={f+".Z3PRT":n for f,n in [("H5_Body",1),("H5_Lid",1),("Bolt6",8),("Pin5",2),
             *[("S"+str(i),1) for i in (1,2,3)],*[("G"+str(i),1) for i in (1,2,3,4)],
             *[("B600"+str(i),2) for i in (4,5,6)]]}
    require(Counter(c["file"] for c in parts)==needed and assert_layout["expected_nodes"]==25,"Incomplete transmission")
    audit=dict(pack="pack",root=root,required=needed,strict=True,case=["H5_Body.Z3PRT","H5_Lid.Z3PRT"],
               focus=["G3.Z3PRT","G4.Z3PRT","S2.Z3PRT","S3.Z3PRT"],
               expected=parts,connections=[["G1.Z3PRT","G2.Z3PRT",v["a1"]],["G3.Z3PRT","G4.Z3PRT",v["a2"]]])
    return dict(parameters=v,changes=data["changed_values"],affected=data["affected"],modes=data["modes"],
                inputs=p,layout=layout,audit=audit,clash=dict(pack="pack",root=root,measure_gap=False),
                profile="Nominal seats and fixed poses, no load rating or fit deviations")

def prepare(src,run):
    spec=read(src)
    info=train(spec)
    cache=spec.get("reuse",{})
    if "previous" in spec:
        require("reuse" not in spec and isinstance(spec["previous"],str),"Use either previous or a reuse map")
        prior=(src.parent/spec["previous"]).resolve(strict=True)
        last=read(prior/"verified.json")
        require(last["assembly"]["part_instances"]==25,"Not a completed reducer run")
        # previous selects a cache, not an inherited parameter table. Make any
        # return to a template default explicit before a real build can start.
        previous=last["parameters"]
        target=info["parameters"]
        require(previous.keys()==target.keys(),"Incompatible previous parameter table")
        info["previous_diff"]={k:{"before":previous[k],"after":v}
                               for k,v in target.items() if previous[k]!=v}
        inputs=read(Path(__file__).resolve().parents[1]/"assets/train.json")["parameters"]
        info["implicit_resets"]=[k for k in inputs if k in info["previous_diff"]
                                 and k not in spec.get("changes",{})]
        mapping=read(prior/"reuse.json")
        for k,inp in info["inputs"].items():
            if k not in mapping:continue
            job=Path(mapping[k])
            if not (job/"verified.json").is_file() or not (job/"input.json").is_file():continue
            if read(job/"input.json")==inp:
                expected=last["files_sha256"]
                hashes=read(job/"verified.json")["files_sha256"]
                fns=[f for f in hashes if f.lower().endswith(".z3prt")]
                require(fns and all(expected.get(f)==hashes[f]==digest(job/"pack"/f) for f in fns),"Changed source receipts")
                cache[k]=str(job)
    require(type(cache) is dict and cache.keys()<=info["inputs"].keys(),"Bad reuse map")
    info["reuse"]={k:str((src.parent/v).resolve(strict=True)) for k,v in cache.items()}
    info["to_rebuild"]=[k for k in info["inputs"] if k not in info["reuse"]]
    run.mkdir(parents=True)
    put(run/"input.json",spec)
    for n in ("layout","audit","clash"):put(run/(n+".json"),info[n])
    (run/"inputs").mkdir()
    for name,x in info["inputs"].items():put(run/"inputs"/(name+".json"),x)
    return info

def check_resets(info):
    resets=info.get("implicit_resets",[])
    require(not resets,"Implicit reset to template defaults: "+", ".join(resets)+
            ". Specify the intended values in changes. See previous_diff in plan.json.")

def pipeline(info,run,sdk,compile_only):
    check_resets(info)
    import native
    parts=run/"parts";parts.mkdir()
    reused=[];made=[];sources={}
    for name,kind in info["modes"].items():
        job=run/"jobs"/name
        src=run/"inputs"/(name+".json")
        cfg=info["inputs"][name]
        if name in info["reuse"] and not compile_only:
            job=Path(info["reuse"][name])
            require(job.is_dir() and read(job/"input.json")==cfg,"Mismatched cached input "+name)
            result=read(job/"verified.json")
            reused.append(name)
        else:
            engine=import_module("turned" if kind=="turn" else kind)
            if kind=="turn":
                p=engine.plan(cfg)
                (job/"pack").mkdir(parents=True)
                (job/"trial").mkdir()
                put(job/"input.json",cfg)
            else:p=engine.prepare(src,job)
            put(job/"plan.json",p)
            if kind in ("standard","splitcase"):
                result=engine.pipeline(p,job,sdk,compile_only)
            else:
                rows=sdk(job,kind,engine.header(p,native.literal),compile_only)
                if not compile_only:result=engine.verify(p,job,rows)
            if compile_only:continue
            result["files_sha256"]={f.name:digest(f) for f in (job/"pack").iterdir() if f.is_file()}
            put(job/"verified.json",result)
            made.append(name)
        sources[name]=str(job)
        for f in (["H5_Body","H5_Lid"] if name=="case" else [cfg["name"]]):
            fn=f+".Z3PRT"
            q=job/"pack"/fn
            expected=result["files_sha256"][fn]
            require(q.resolve()==q and q.is_file() and digest(q)==expected,"Changed native part "+fn)
            shutil.copyfile(q,parts/fn)
            require(digest(parts/fn)==expected,"Part copy changed")
    if compile_only:
        return sdk(run,"assemble",assemble.header(assemble.plan(info["layout"]),native.literal),True)
    sub=run/"assembly"
    data=assemble.prepare(run/"layout.json",sub)
    rows=sdk(sub,"assemble",assemble.header(data,native.literal))
    stats=assemble.verify(data,sub,rows)
    require(stats["part_quantities"]==info["audit"]["required"],"BOM mismatch on reopen")
    shutil.copytree(sub/"pack",run/"pack")
    for f in (sub/"pack").iterdir():
        if f.is_file():require(digest(f)==digest(run/"pack"/f.name),"Assembly copy changed")
    put(run/"reuse.json",sources)
    return dict(assembly=stats,reused=reused,built=made,parameters=info["parameters"],root=data["root"])
