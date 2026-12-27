"""Update a matching, already patterned native bore on a fresh local copy."""
import json
import math
import os
from pathlib import Path
import shutil
import time
import direct_edit
from assembly import require,digest
from zw3d import write_json


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def can_update(source, old, new, before, after, slots):
    # All distances here are geometric millimetres, never percentages.
    if len(slots)!=3 or slots!=list(range(slots[0],slots[0]+3)):return None
    if not source.is_dir() or len(old["ops"])!=5:return None
    i=slots[0]-1
    group=before["operations"][i:i+3]
    ring=group[-1]
    if ring.get("kind")!="polar_feature" or ring["count"]!=4:return None
    bore,seed=old["ops"][:2]
    if [bore,seed]!=group[:2] or ring["center"]!=bore["base"][:2]:return None
    if before["operations"][:i]+before["operations"][i+3:]!=after["operations"][:i]+after["operations"][i+3:]:
        return None
    var=bore["variable"]
    a,b=bore["d"],new["ops"][0]["d"]
    if a==b:return None
    if new["ops"][0]!=dict(bore,d=b) or abs(b-a)<=.0002:return None
    # One rectangle, centred on the radial line, then three rotated copies.
    x,y,z=bore["base"]
    mid=z+bore["length"]/2
    if not seed["z"]<mid<seed["z"]+seed["length"]:return None
    pts=seed["points"]
    if len(pts)!=4 or any(len(p)!=2 for p in pts):return None
    rel={(u-x,v-y) for u,v in pts}
    if len(rel)!=4 or any(len({p[k] for p in rel})!=2 for k in (0,1)):return None
    i=max(range(2),key=lambda k:abs(sum(p[k] for p in rel)))
    if abs(sum(p[1-i] for p in rel))>1e-6:return None
    radius=max(abs(p[i]) for p in rel)
    inner=min(abs(p[i]) for p in rel)
    width=max(abs(p[1-i]) for p in rel)
    # A change in the slot profile, axial span or opening needs a rebuild.
    # Only one radial translation may have been applied to the seed.
    if len(new["ops"])!=5 or not seed.get("cut"):return None
    shift=math.copysign(1.,sum(p[i] for p in rel))*(b-a)*.5
    dst=new["ops"][1]
    if not dst.get("points") or dict(seed,points=dst["points"])!=dst:return None
    if len(dst["points"])!=4:return None
    for p,q in zip(pts,dst["points"]):
        if len(q)!=2 or abs((q[i]-p[i])-shift)>1e-6 or abs(q[1-i]-p[1-i])>1e-6:return None
    if not inner<a/2<radius or abs(sum(p[i] for p in rel)/4)<inner:return None
    vessel=source/"seat83.json"
    initial=read(vessel)["base_d"] if vessel.is_file() else a
    base_in=inner+(initial-a)/2
    base_out=radius+(initial-a)/2
    if not math.hypot(base_in,width)+.01 < b/2 < base_out-.01:return None
    depth=radius-a/2
    if min(depth,b/2)<.01:return None
    if not (source/"verified.json").is_file():return None
    record=read(source/"verified.json")
    result=record["parts"].get(before["name"],{}).get("nominal",{})
    if result.get("drivers_mm",{}).get(var)!=a or "FtPtnFtr" not in result.get("templates",[]):
        return None
    return dict(key=var,old=a,new=b,base_d=initial,depth=depth,point=[x,y,mid],
                number=read(vessel)["number"]+1 if vessel.is_file() else 1)


def _slot_method(rows,record,mode,combined=False):
    methods=[r[1:] for r in rows if r[0]=="seat_slots"]
    require(methods==[["move"]] or (mode=="offset" and methods==[["offset"]]),
            "槽底修改方式回读不符")
    method=methods[0][0]
    before,after=record["before"]["features"],record["after"]["features"]
    expected=["FtDeOffset"] if method=="offset" else ["CdDeMove"]*4
    if combined:expected.append("FtDeOffset")
    require(after==before+expected,"座孔联改后特征历史不符")
    return method


def _verified_before(receipt,name,sha,drivers):
    """Grant a fast preflight only to a complete, digest-bound local revision."""
    if receipt.get("files_sha256",{}).get(name+".Z3PRT")!=sha:return None
    part=receipt.get("parts",{}).get(name,{})
    nominal=part.get("nominal",{})
    if receipt.get("passed") is not True and not (
        "passed" not in receipt and part.get("measured_at_end") is True and
        part.get("completed_steps",0)>0
    ):return None
    try:
        features=nominal["templates"]
        bounds=nominal["bounds_mm"]
        if (not features or nominal["features"]!=len(features) or
            not all(isinstance(k,str) and k for k in features) or
            not isinstance(nominal["material"],str) or
            not 0<nominal["volume_mm3"]<math.inf or len(bounds)!=6 or
            not all(math.isfinite(v) for v in bounds) or
            not all(bounds[i]<bounds[i+3] for i in range(3)) or
            nominal["drivers_mm"]!=drivers):return None
    except (KeyError,TypeError,OverflowError):
        return None
    return nominal


def _match_before(sample,nominal):
    require(sample["features"]==nominal["templates"] and
            sample["material"]==nominal["material"] and
            math.isclose(sample["volume_mm3"],nominal["volume_mm3"],rel_tol=1e-8,abs_tol=1e-6)
            and all(abs(a-b)<=1e-5 for a,b in zip(sample["bodies"][0]["box_mm"],nominal["bounds_mm"])),
            "源件回读与上轮已验结果不符，请核对原始作业")


def execute(src,dest,update,spec,job,export,group=None):
    import native
    start=time.perf_counter()
    folder=dest.absolute()
    require(not folder.exists() and folder.resolve()==folder,"请提供普通新目录")
    file=src/"pack"/(spec["name"]+".Z3PRT")
    sha=digest(file)
    receipt=read(src/"verified.json")
    require(sha==receipt["files_sha256"][file.name],"源件有变更")
    a,b=update["old"],update["new"]
    holes="axes" in update
    policy=os.getenv("ZW3D_SEAT_REGEN","smart")
    require(policy in ("full","verified","changed","smart"),
            "ZW3D_SEAT_REGEN 只支持 full、verified、changed 或 smart")
    old_drivers=job["drivers_mm"].copy()
    if not holes:old_drivers[update["key"]]=a
    baseline=_verified_before(receipt,spec["name"],sha,old_drivers)
    require(group is None or (not holes and baseline is not None),"合并局改需要完整的上轮实测记录")
    checked=baseline if policy!="full" else None
    if holes:
        ops=[dict(kind=2,axis=2,side=1,before=a,to=b,point=axis) for axis in update["axes"]]
        header="#define HOLE_SET\n"+direct_edit.header(file,ops,export,native.literal)
    else:
        mode=os.getenv("ZW3D_SEAT_MODE","offset")
        require(mode in ("offset","move"),"ZW3D_SEAT_MODE 只支持 offset 或 move")
        axis=update["point"]
        ops=[dict(kind=2,axis=2,side=1,before=a,to=b,point=axis)]
        for k in (0,1):
            for sign in (1,-1):
                pos=axis.copy()
                pos[k]=axis[k]+sign*(a/2+update["depth"])
                ops.append(dict(kind=1,axis=k,side=0,before=pos[k],to=pos[k]+sign*(b-a)/2,point=pos))
        if group:
            ops.extend(dict(kind=2,axis=2,side=1,before=group["old"],to=group["new"],point=axis)
                       for axis in group["axes"])
        header=direct_edit.header(file,ops,export,native.literal)
        if group:header="#define SEAT_GROUP\n"+header
        if mode=="offset":header="#define SEAT_OFFSET\n"+header
        header+="\nstatic const char* seatKey="+native.literal(update["key"])+";\n"
    if checked:
        header="#define SEAT_VERIFIED\n"+header
        if policy=="changed" and not holes:header="#define SEAT_CHANGED\n"+header
        if policy=="smart" and not holes:header="#define SEAT_PROBE\n"+header
    folder.mkdir(parents=True)
    stage=folder/"trial";stage.mkdir()
    copy=stage/file.name
    shutil.copyfile(file,copy)
    require(digest(copy)==sha,"副本不匹配")
    sdk=native.build(folder,"seat83",header)
    try:
        rows=native.execute(folder,*sdk)
    except RuntimeError as exc:
        hint="若槽底偏移失败，可设 ZW3D_SEAT_MODE=move，从原作业重试到新目录。" if not holes and mode=="offset" else ""
        raise RuntimeError("局部联改未交付。核对源特征后再试。"+hint+str(exc)) from exc
    record=direct_edit.verify(rows,ops)
    if checked:_match_before(record["before"],checked)
    targets=job["drivers_mm"]
    for k,v in targets.items():
        for phase in ("before","after"):
            expected=a if not holes and k==update["key"] and phase=="before" else v
            require(abs(record[phase]["variables"][k]["value"]-expected)<1e-6,"变量未同步 "+k)
    after=record["after"]
    require(digest(file)==sha and digest(copy)!=sha,"原件有变或改件未保存")
    nominal=dict(material=after["material"],volume_mm3=after["volume_mm3"],
         bounds_mm=after["bodies"][0]["box_mm"],drivers_mm=targets,
         features=len(after["features"]),templates=after["features"])
    files=[copy]+([copy.with_suffix(".stp")] if export else [])
    require(all(f.is_file() and f.stat().st_size and not f.is_symlink() for f in files),
            "局改交付文件缺失或为空")
    hashes={p.name:digest(p) for p in files}
    update.update(parent_sha256=sha,source_features=len(record["before"]["features"]),
                  measurements=record["measurements"])
    write_json(folder/"input.json",[spec])
    write_json(folder/"plan.json",[job])
    if holes:
        require(after["features"]==record["before"]["features"]+["FtDeOffset"],
                "孔组改径后特征历史不符")
        require((record["before"]["volume_mm3"]-after["volume_mm3"])*(b-a)>0,
                "孔组改径后的体积方向不符")
        write_json(folder/"holes83.json",update)
        for meta in ("module.json","placement.json","seat83.json"):
            if (src/meta).is_file():write_json(folder/meta,read(src/meta))
    else:
        update["slot_method"]=_slot_method(rows,record,mode,bool(group))
        seat_volume=after["volume_mm3"]
        if group:
            values=[float(r[1]) for r in rows if r[0]=="seat_intermediate_volume"]
            require(len(values)==1 and 0<values[0]<math.inf,"缺少座孔联改后的中间体积")
            seat_volume=values[0]
            require((seat_volume-after["volume_mm3"])*(group["new"]-group["old"])>0,
                    "联改孔组后的体积方向不符")
            update["hole_group"]=group
            update["seat_volume_mm3"]=seat_volume
        require((record["before"]["volume_mm3"]-seat_volume)*(b-a)>0,
                "联改座孔后的体积方向不符")
        write_json(folder/"seat83.json",update)
    write_json(folder/"verified.json",dict(passed=True,parts={spec["name"]:dict(nominal=nominal)},files_sha256=hashes))
    pending=folder/"pending";pending.mkdir()
    for p in files:p.rename(pending/p.name)
    pending.rename(folder/"pack")
    write_json(folder/"quick.json",dict(sessions=1,seconds=round(time.perf_counter()-start,3),
               method="driver_faces_holes" if group else "offset_holes" if holes else "driver_and_faces",
               regeneration=policy if checked else "full"))
