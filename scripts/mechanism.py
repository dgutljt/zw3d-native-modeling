"""Sample rigid motion, build static copies, and compare SDK interference and distance."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import assemble
import assembly
import clash
from assembly import require
from assemble import _compose, _name, _number, _placement, _vector


def _motion(m,ids):
    require(type(m) is dict and {"ids"}<=m.keys()<=
            {"ids","axis","pivot_mm","angle_deg","move_mm","span"},"Invalid motion fields")
    group=m["ids"]
    require(type(group) is list and group and all(k in ids for k in group)
            and len(set(group))==len(group),"Use distinct known occurrence ids")
    lo,hi=_vector(m.get("span",[0,1]),2)
    require(0<=lo<hi<=1,"Use a normalized time interval")
    angle=_number(m.get("angle_deg",0))
    move=_vector(m.get("move_mm",[0,0,0]),3)
    require(any(move) or angle,"No movement")
    require(abs(angle)<=36000 and max(map(abs,move))<=1e6,"Excessive angle or move")
    if angle:require({"axis","pivot_mm"}<=m.keys(),"Specify a world axis and pivot")
    axis=_vector(m.get("axis",[0,0,1]),3)
    length=math.hypot(*axis)
    require(math.isfinite(length) and length>1e-10,"Invalid axis")
    return dict(ids=group,span=[lo,hi],angle_deg=angle,move_mm=move,
                pivot_mm=_vector(m.get("pivot_mm",[0,0,0]),3),axis=[v/length for v in axis])


def transform(m,t):
    """World-space Rodrigues rotation about pivot followed by linear translation."""
    lo,hi=m["span"]
    u=max(0.,min(1.,(t-lo)/(hi-lo)))
    theta=math.radians(m["angle_deg"]*u)
    x,y,z=m["axis"]
    c,s=math.cos(theta),math.sin(theta)
    d=1-c
    mat=[c+d*x*x,d*x*y-s*z,d*x*z+s*y,0.,
         d*y*x+s*z,c+d*y*y,d*y*z-s*x,0.,
         d*z*x-s*y,d*z*y+s*x,c+d*z*z,0.]
    p=m["pivot_mm"]
    for i in range(3):
        mat[4*i+3]=p[i]+u*m["move_mm"][i]-sum(mat[4*i+j]*p[j] for j in range(3))
    return mat


def plan(spec):
    req={"parts_dir","steps","components","motions"}
    require(type(spec) is dict and req<=spec.keys()<=req|{"pairs","clearance_mm","allow"},
            "Specify parts_dir, components, steps, motions and optional pairs/allow/clearance_mm")
    require(type(spec["parts_dir"]) is str and spec["parts_dir"].strip(),"Invalid parts_dir")
    n=spec["steps"]
    require(type(n) is int and 2<=n<=24,"steps includes the endpoints, use 2..24 poses")
    comps=spec["components"]
    require(type(comps) is list and 2<=len(comps)<=128,"Use 2..128 direct parts")
    parts={}
    for item in comps:
        require(type(item) is dict and {"id","file"}<=item.keys()<=
                {"id","file","matrix","xyz_mm","rpy_deg"},"Use id, file and initial position")
        key=item["id"]
        require(type(key) is str and re.fullmatch(r"[\w-]{1,48}",key) and key not in parts,
                "Each occurrence needs a unique id")
        parts[key]=dict(file=_name(item["file"],{".z3prt"}),matrix=_placement(item))
    paths={k:"-2/0/"+str(i) for i,k in enumerate(parts)}
    require(type(spec["motions"]) is list and 1<=len(spec["motions"])<=128,"Use 1..128 motions")
    moves=[_motion(m,parts) for m in spec["motions"]]
    times=[i/(n-1) for i in range(n)]
    for m in moves:
        lo,hi=m["span"]
        require(all(any(abs(t-u)<1e-9 for t in times) for u in (lo,hi)),
                "Choose steps that sample every transition endpoint")
    check={k:spec[k] for k in ("pairs","allow","clearance_mm") if k in spec}
    dry=clash.plan(_clash_input(check,paths,"Dry.Z3ASM","dry"))
    selected,_=clash._targets(dry,{paths[k]:p["file"] for k,p in parts.items()})
    require(n*len(selected)<=4096,"Narrow the pairs or reduce steps")
    frames=[]
    for i,t in enumerate(times):
        mats={k:p["matrix"] for k,p in parts.items()}
        for m in moves:
            delta=transform(m,t)
            for k in m["ids"]:mats[k]=_compose(delta,mats[k])
        root=f"Pose{i:02d}.Z3ASM"
        placements=[dict(file=p["file"],matrix=mats[k]) for k,p in parts.items()]
        asm=dict(root=root,parts_dir=spec["parts_dir"],
                 assemblies=[dict(file=root,components=placements)])
        assemble.plan(asm)
        frames.append(dict(index=i,t=t,assembly=asm))
    return dict(ids=list(parts),frames=frames,checks=check,steps=n,motions=moves,
                requested_pairs=len(selected),sdk_sessions=2*n)


def _clash_input(check,paths,root,pack):
    def pair(p):
        require(type(p) is list and len(p)==2 and p[0]!=p[1] and all(k in paths for k in p),
                "A pair must reference two distinct occurrence ids")
        return [paths[k] for k in p]
    spec=dict(root=root,pack=str(pack),measure_gap=True,clearance_mm=check.get("clearance_mm",0))
    if "pairs" in check:
        require(type(check["pairs"]) is list,"Use an array of pairs")
        spec["pairs"]=[pair(p) for p in check["pairs"]]
    if "allow" in check:
        require(type(check["allow"]) is list,"Use an array of allowances")
        spec["allow"]=[]
        for rule in check["allow"]:
            require(type(rule) is dict and "pair" in rule,"Missing allowance pair")
            spec["allow"].append({**rule,"pair":pair(rule["pair"])})
    return spec


def _receipts(ids,rows):
    # IDs belong to this newly verified flat assembly only. They can differ by frame.
    paths={row[1].split("/")[-1]:row[1] for row in rows if row[0]=="world"}
    mapping={ids[int(row[2])]:paths[row[3]] for row in rows if row[0]=="placed"}
    require(len(mapping)==len(set(mapping.values()))==len(ids),"Incomplete occurrence map")
    return mapping


def summarize(samples):
    require(len(samples)>=2,"Missing pose readbacks")
    grouped={}
    frames=[]
    for i,record in enumerate(samples):
        seen=set()
        remap={v:k for k,v in record["paths"].items()}
        for c in record["checks"]:
            key=tuple(sorted((remap[c["a"]],remap[c["b"]])))
            require(key not in seen,"Duplicate measured pair")
            seen.add(key)
            grouped.setdefault(key,[]).append(dict(index=i,clearance_mm=c["clearance_mm"],
                status=c["status"],volume_mm3=c["volume_mm3"],suggestion=c["suggestion"]))
        require(seen and len(seen)==len(grouped),"Changed pair selection")
        frames.append(dict(index=i,t=record["t"],passed=record["passed"],paths=record["paths"]))
    pairs=[]
    for keys,s in sorted(grouped.items()):
        require(len(s)==len(samples),"Missing pair readbacks")
        available=[x for x in s if x["clearance_mm"] is not None]
        minimum=min(available,key=lambda x:x["clearance_mm"],default=None)
        worst=max(s,key=lambda x:x["volume_mm3"])
        issues=[x["index"] for x in s if x["status"] not in ("clear","allowed")]
        delta=None
        if s[0]["clearance_mm"] is not None and s[-1]["clearance_mm"] is not None:
            delta=s[-1]["clearance_mm"]-s[0]["clearance_mm"]
        pairs.append(dict(ids=list(keys),samples=s,review_indices=issues,
            measured_count=len(available),min_measured_mm=minimum and minimum["clearance_mm"],
            min_index=minimum and minimum["index"],gap_change_mm=delta,
            peak_volume_mm3=worst["volume_mm3"],peak_index=worst["index"]))
    return dict(frames=frames,pairs=pairs,discrete_only=True,
                passed=all(f["passed"] for f in frames) and not any(x["review_indices"] for x in pairs))


def run(src,out,execute=False):
    from zw3d import write_json
    src=Path(src).resolve(strict=True)
    out=Path(out).absolute()
    require(out.resolve()==out and not out.exists(),"Use a fresh output directory")
    spec=json.loads(src.read_text("utf-8-sig"))
    p=plan(spec)
    source=(src.parent/spec["parts_dir"]).resolve()
    require(not out.is_relative_to(source),"Keep outputs outside the source folder")
    out.mkdir(parents=True)
    write_json(out/"source.json",spec)
    write_json(out/"plan.json",p)
    for frame in p["frames"]:
        folder=out/("%02d"%frame["index"])
        folder.mkdir()
        write_json(folder/"assembly.json",dict(frame["assembly"],parts_dir=str(source)))
    print(f'{p["steps"]} poses, {p["requested_pairs"]} pairs each, {p["sdk_sessions"]} SDK sessions if executed',flush=True)
    if not execute:return p

    import native
    from zw3d import sdk
    native.resolve_tools()
    os.environ.setdefault("ZIG_GLOBAL_CACHE_DIR",str(out.parent/".zw-zig-cache"))
    def invoke(module,mode,input_file,target):
        info=module.prepare(input_file,target)
        write_json(target/"plan.json",info)
        rows=sdk(target,mode,module.header(info,native.literal))
        result=module.verify(info,target,rows)
        result["files_sha256"]={f.name:assembly.digest(f) for f in (target/"pack").iterdir() if f.is_file()}
        write_json(target/"verified.json",result)
        return info,result,rows
    measured=[]
    original=None
    for frame in p["frames"]:
        folder=out/("%02d"%frame["index"])
        assembly_job=folder/"asm"
        info,built,rows=invoke(assemble,"assemble",folder/"assembly.json",assembly_job)
        if original is None:original=info["files"]
        require(original==info["files"],"Source parts changed between poses")
        paths=_receipts(p["ids"],rows)
        request=_clash_input(p["checks"],paths,info["root"],assembly_job/"pack")
        write_json(folder/"clash.json",request)
        checked,result,_=invoke(clash,"clash",folder/"clash.json",folder/"scan")
        require(all(built["files_sha256"][f]==h for f,h in checked["files"].items()),
                "Changed assembly between generation and scan")
        require(result["checked_pairs"]==p["requested_pairs"],"Unexpected pair count")
        measured.append(dict(t=frame["t"],paths=paths,checks=result["checks"],passed=result["passed"]))
    summary=summarize(measured)
    summary.update(parts_sha256=original,requested_clearance_mm=p["checks"].get("clearance_mm",0))
    write_json(out/"verified.json",summary)
    print("Discrete scan:", "PASS" if summary["passed"] else "REVIEW",flush=True)
    return summary


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path)
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--execute",action="store_true")
    a=parser.parse_args()
    r=run(a.input,a.out,a.execute)
    if a.execute and not r["passed"]:raise SystemExit(2)
