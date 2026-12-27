"""Translate leaf instances of an isolated assembly and replay in reverse order."""
import math
import os
import csv
import json
import itertools
import shutil
from pathlib import Path, PureWindowsPath
import assemble
import assembly
import studio
from assembly import require, digest
from assemble import _number,_vector,_name


def plan(spec):
    required={"pack","root"}
    require(isinstance(spec,dict) and required<=set(spec)<=required|{"axis","gap_mm","steps","video","snapshot"},
            "Use pack, root, optional snapshot, axis and gap_mm or custom steps, video")
    require(isinstance(spec["pack"],str) and spec["pack"].strip(),"Set pack")
    root=_name(spec["root"],{".z3asm"})
    snapshot=_name(spec.get("snapshot","Exploded.Z3ASM"),{".z3asm"})
    require(snapshot.casefold()!=root.casefold(),"Use a distinct snapshot name")
    data=dict(root=root,snapshot=snapshot,video=studio.settings(spec.get("video",{})))
    if "steps" in spec:
        require(not {"axis","gap_mm"}&set(spec),"Specify custom steps or automatic axis")
        steps=spec["steps"]
        require(type(steps) is list and 1<=len(steps)<=100,"Expected 1..100 stages")
        for s in steps:
            require(type(s) is dict and set(s)=={"label","members","offset_mm"},"Invalid step")
            label=s["label"]
            require(type(label) is str and 0<len(label)<=36 and label.isprintable(),"Invalid label")
            members=s["members"]
            require(type(members) is list and members and all(type(v) is str and v for v in members)
                    and len(set(members))==len(members),"Select each item only once per step")
            offset=_vector(s["offset_mm"],3)
            require(1e-5<math.hypot(*offset)<=1e5,"Invalid displacement")
        data["steps"]=steps
    else:
        data["axis"]=spec.get("axis","Z")
        data["gap_mm"]=_number(spec.get("gap_mm",12))
        require(data["axis"] in ("X","Y","Z") and 0<data["gap_mm"]<=1e4,"Invalid axis or gap")
    if data["video"] and data["video"]["switch_side"]:
        require(data.get("axis")=="Z" and data["video"]["eye"][2]>0,"Camera change requires automatic Z, initial view from +Z")
    return data


def prepare(src,run):
    spec=json.loads(src.read_text("utf-8-sig"))
    if not (os.getenv("CODEX_THREAD_ID") or os.getenv("CODEX_SESSION_ID")):
        require(spec.get("video",False) is False,"爆炸视频暂限 Codex。仅出装配快照请设 video 为 false。")
        spec["video"]=False
    p=plan(spec)
    source=(src.parent/spec["pack"]).resolve(strict=True)
    require(not run.resolve().is_relative_to(source),"Keep output outside the original folder")
    before=run/"baseline"
    saved=assembly.prepare(source,p["root"],before)
    require(Path(p["snapshot"]).stem.casefold() not in [Path(n).stem.casefold() for n in saved["files"]],
            "Conflict with exploded snapshot")
    if p["video"]:(before/"mesh").mkdir()
    p["baseline"]=saved
    return p


def parts_from(table):
    boxes={}
    for (name,_),row in table["body"].items():
        b=list(map(float,row[2:]))
        require(len(b)==6 and all(map(math.isfinite,b)) and all(b[j]<b[j+3] for j in range(3)),
                "Invalid native bounds")
        boxes.setdefault(name,[]).append(b)
    parts=[]
    for (path,),(file,_,m) in table["world"].items():
        if not file.lower().endswith(".z3prt"):continue
        require(file in boxes,"Missing part body")
        require(path not in (x["id"] for x in parts),"Duplicate instance")
        intervals=[]
        for j in (0,4,8):
            points=[m[j+3]+sum(m[j+k]*v[k] for k in range(3)) for b in boxes[file]
                    for v in itertools.product(*zip(b[:3],b[3:]))]
            intervals.append([min(points),max(points)])
        parts.append(dict(file=file,id=path,matrix=list(m),bounds=intervals))
    require(2<=len(parts)<=1024,"Use 2..1024 leaf instances per scene")
    return parts


def movements(parts,info):
    if "steps" in info:
        moves=[]
        for step in info["steps"]:
            chosen=[]
            for name in step["members"]:
                hits=[j for j,p in enumerate(parts) if name in (p["file"],p["id"])]
                require(hits,"No such part or instance: "+name)
                chosen.extend(hits)
            require(len(set(chosen))==len(chosen),"Repeated selection inside a step")
            moves.append(dict(label=step["label"],items=chosen,offset_mm=step["offset_mm"]))
        return moves
    a="XYZ".index(info["axis"])
    limits=[p["bounds"][a] for p in parts]
    ordered=sorted(range(len(parts)),key=lambda j:(sum(limits[j]),j))
    widths=[b-a for a,b in limits]
    fixed=max(ordered,key=lambda j:widths[j])
    pos=ordered.index(fixed)
    groups=[(1,ordered[pos+1:]),(-1,list(reversed(ordered[:pos])))]
    moves=[]
    for sign,ids in groups:
        if not ids:continue
        cursor=max(sign*v for v in limits[fixed])
        stage=[]
        for j in ids:
            start=min(sign*v for v in limits[j])
            d=max(info["gap_mm"],cursor+info["gap_mm"]-start)
            cursor=start+d+widths[j]
            offset=[0.,0.,0.]
            offset[a]=sign*d
            stage.append((j,offset))
        # Move outer items first. A long chain is split into simultaneous groups.
        stage.reverse()
        batch=max(1,math.ceil(len(stage)/10))
        for off in range(0,len(stage),batch):
            chunk=stage[off:off+batch]
            label=Path(parts[chunk[0][0]]["file"]).stem if len(chunk)==1 else f"{len(chunk)} 件"
            moves.append(dict(label=f"{label}   /   {'+' if sign>0 else '−'}{info['axis']} 端",
                              items=[i for i,v in chunk],offsets=[v for i,v in chunk]))
    return moves


def arrange(parts,moves):
    frames=[[p["matrix"][:] for p in parts]]
    changes=[]
    for k,s in enumerate(moves,1):
        frame=[a[:] for a in frames[-1]]
        offsets=s["offsets"] if "offsets" in s else [s["offset_mm"]]*len(s["items"])
        for j,off in zip(s["items"],offsets,strict=True):
            for i,v in zip((3,7,11),off):frame[j][i]+=v
            changes.append([k,j,*off])
        frames.append(frame)
    require(any(math.dist(a,b)>1e-5 for a,b in zip(frames[-1],frames[0])),"Exploded endpoint equals start")
    return frames+frames[-2::-1],changes


def stage_header(snapshot,parts,moves,literal):
    frames,changes=arrange(parts,moves)
    lines=["#define BUILD_STAGES 1",assemble.header(snapshot,literal),
           "static constexpr int instanceCount=%d,stageCount=%d;"%(len(parts),len(moves)),
           "static const double original[][12]={"]
    lines.extend(assemble._array(m)+"," for m in frames[0])
    lines+=["};","struct Motion{int phase,item;double x,y,z;};","static const Motion motions[]={"]
    lines.extend(assemble._array(a)+"," for a in changes)
    return "\n".join(lines+["};"])


def audit(rows,expected):
    records=iter(r for r in rows if r[0]=="stage")
    peak=0.
    poses=[]
    for k,frame in enumerate(expected):
        block=[]
        for j,ref in enumerate(frame):
            row=next(records,[])
            require(len(row)==15 and row[1:3]==[str(k),str(j)],"Missing or reordered instance")
            m=list(map(float,row[3:]))
            require(all(map(math.isfinite,m)), "Invalid placement")
            peak=max(peak,max(abs(x-y) for x,y in zip(m,ref,strict=True)))
            block.append(m)
        poses.append(block)
    require(next(records,None) is None and peak<=1e-7,"Incorrect stage matrices")
    drift=max(abs(a-b) for u,v in zip(poses[0],poses[-1]) for a,b in zip(u,v))
    require(drift<=1e-7,"Final position not restored")
    return poses,peak,drift


def pipeline(info,run,sdk,compile_only):
    import native
    from zw3d import write_json
    before=run/"baseline"
    base=info["baseline"]
    a=("#define MESH_OUTPUT 1\n" if info["video"] else "")+assembly.header(base,native.literal)
    rows=sdk(before,"inspect",a,compile_only)
    if compile_only:
        # Source occurrence IDs are only available after the first SDK pass.
        body=dict(matrix=assemble._placement({}),file="Probe.Z3PRT")
        parts=[body,body]
        steps=[dict(items=[0],offset_mm=[0,0,1])]
    else:
        assembly.verify(base,before,rows)
        table=assembly.parse(rows,PureWindowsPath(before/"pack"))[0]
        parts=parts_from(table)
        steps=movements(parts,info)
        write_json(run/"sequence.json",dict(parts=parts,steps=steps))
    frames,_=arrange(parts,steps)
    snapshot=info["snapshot"]
    comp=[dict(file=p["file"],matrix=m) for p,m in zip(parts,frames[len(steps)])]
    spec=dict(root=snapshot,assemblies=[dict(file=snapshot,components=comp)])
    detail=assemble.plan(spec)
    if not compile_only:
        (run/"pack").mkdir()
        files={name:base["files"][name] for name in detail["parts"]}
        for name,h in files.items():
            dst=run/"pack"/name
            shutil.copyfile(before/"pack"/name,dst)
            require(digest(dst)==h,"Failed copy")
        detail.update(source=base["source"],files=files)
        write_json(run/"snapshot.json",spec)
    snap=sdk(run,"explode",stage_header(detail,parts,steps,native.literal),compile_only)
    if compile_only:return
    status=assemble.verify(detail,run,snap)
    assembly.verify(base,before,rows)
    poses,peak,drift=audit(snap,frames)
    with (run/"stages.csv").open("x",newline="",encoding="utf-8-sig") as f:
        w=csv.writer(f)
        w.writerow(["stage","instance","file",*[f"m{r}{c}" for r in range(3) for c in range(4)]])
        for k,frame in enumerate(poses):
            for part,m in zip(parts,frame):
                w.writerow([k,part["id"],part["file"],*m])
    result=dict(root=snapshot,original=info["root"],instances=len(parts),stage_count=len(poses),
                matrices=len(parts)*len(poses),max_matrix_delta=peak,return_delta=drift,
                source_unchanged=True,assembly=status,automatic="steps" not in info)
    if info["video"]:
        (run/"mesh").mkdir()
        for path in (before/"mesh").glob("*.stl"):shutil.copyfile(path,run/"mesh"/path.name)
        labels=[s["label"] for s in steps]
        names=[p["file"] for p in parts]
        colors=[3]*len(parts)
        for k,s in enumerate(steps):
            for i in s["items"]:colors[i]=(k%3)
        flip=0
        if info["video"]["switch_side"]:
            positive=sum(s["offsets"][0][2]>0 for s in steps)
            if 0<positive<len(steps):flip=positive
        result["video"]=studio.film(run,dict(files=names,poses=poses,kind="explode",labels=labels,flip_at=flip,
                                             color_ids=colors,video=info["video"]))
    return result
