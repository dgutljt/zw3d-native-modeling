"""Compare explicitly associated STEP groups without interpreting filenames or assuming registration."""
from pathlib import Path
import argparse
import math
import re
import sys

from step_study import checked_ids, read_json, new_dir, require, save, file_hash


def _index(data):
    require(data["format"]=="step-study/1" and data["unit"]=="mm" and
            re.fullmatch("[0-9a-f]{64}",data["sha256"]), "Expected a STEP study in mm")
    index={}
    for row in data["instances"]:
        i=row["id"]
        require(type(i) is int and i>=0 and i not in index,"Invalid instance index")
        box=row["bounds_mm"]
        require(len(box)==6 and all(math.isfinite(x) for x in box) and
                all(box[k]<=box[k+3] for k in range(3)), "Invalid world bounds")
        vol=row["volume_mm3"]
        require(type(row["nsolid"]) is int and row["nsolid"]>=0 and
                (vol is None or (row["nsolid"] and math.isfinite(vol) and vol>0)), "Invalid volume")
        index[i]=row
    require(index and len(index)==data["summary"]["leaves"],"Incomplete instance table")
    return index


def _group(index, ids, used):
    require(isinstance(ids,list),"Use an ID list")
    if not ids:
        return None
    checked_ids(ids,index)
    require(not used.intersection(ids),"Overlapping role assignments")
    used.update(ids)
    rows=[index[i] for i in ids]
    solids=[r for r in rows if r["nsolid"]]
    mins=[min(r["bounds_mm"][k] for r in rows) for k in range(3)]
    maxs=[max(r["bounds_mm"][k] for r in rows) for k in range(3,6)]
    volume=None
    if solids and all(r["volume_mm3"] is not None for r in solids):
        volume=math.fsum(r["volume_mm3"] for r in solids)
    return dict(ids=ids,leaves=len(rows),solid_leaves=len(solids),solids=sum(r["nsolid"] for r in rows),
                sum_solid_volume_mm3=volume,bounds_mm=mins+maxs,
                candidate_axes=[dict(id=r["id"],axis=r["axes"][0]) for r in rows if r.get("axes")])


def compare(before,after,mapping,same_frame=False):
    sides=("before","after")
    sources=(before,after)
    indexes=[_index(d) for d in sources]
    require(all(mapping[k+"_sha256"]==v["sha256"] for k,v in zip(sides,sources)),
            "Map must name the two original STEP hashes in order")
    require(isinstance(mapping["roles"],dict) and mapping["roles"],"Provide role assignments")
    used=[set(),set()]
    results=[]
    for role,assignment in mapping["roles"].items():
        require(role.strip() and set(assignment)==set(sides) and any(assignment.values()),"Invalid role")
        a,b=[_group(ix,assignment[key],seen) for key,ix,seen in zip(sides,indexes,used)]
        delta=None
        if a and b:
            delta={k:b[k]-a[k] for k in ("leaves","solid_leaves","solids")}
            if a["sum_solid_volume_mm3"] is not None and b["sum_solid_volume_mm3"] is not None:
                delta["sum_solid_volume_mm3"]=b["sum_solid_volume_mm3"]-a["sum_solid_volume_mm3"]
            if same_frame:
                delta["bounds_mm"]=[y-x for x,y in zip(a["bounds_mm"],b["bounds_mm"])]
        results.append(dict(role=role,before=a,after=b,delta=delta,
                            status="mapped" if delta is not None else "unmapped"))
    return dict(format="step-compare/1",same_frame_declared=same_frame,
                source_sha256={k:v["sha256"] for k,v in zip(sides,sources)},
                roles=results,unmapped_ids={k:sorted(ix.keys()-s) for k,ix,s in zip(sides,indexes,used)},
                functional_equivalence_verified=False)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before",type=Path)
    parser.add_argument("after",type=Path)
    parser.add_argument("--map",type=Path,required=True)
    parser.add_argument("--same-frame",action="store_true",help="Only if both world frames have been verified identical")
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        sources=[args.before,args.after,args.map]
        hashes=[file_hash(f) for f in sources]
        result=compare(*(read_json(f) for f in sources),same_frame=args.same_frame)
        require(hashes==[file_hash(f) for f in sources],"Source changed during comparison")
        result["report_sha256"]=dict(zip(("before","after","map"),hashes))
        out=new_dir(args.out)
        save(out/"comparison.json",result)
    except (ValueError,TypeError,KeyError,OSError,OverflowError,AttributeError) as exc:
        print("Invalid STEP comparison:",exc,file=sys.stderr)
        return 1
    for r in result["roles"]:
        print(r["role"], r["status"], "solid leaf delta", (r["delta"] or {}).get("solid_leaves"))
    print(out/"comparison.json")
    return 2 if any(r["status"]=="unmapped" for r in result["roles"]) else 0


if __name__=="__main__":
    raise SystemExit(main())
