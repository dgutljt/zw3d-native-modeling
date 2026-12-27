"""Read a trusted STEP in a local process. No ZW3D, SDK, UI or mutation of inputs."""
import argparse
import csv
from hashlib import file_digest
from pathlib import Path
import json
import math
import sys
import step_section


def require(ok, message):
    if not ok:
        raise ValueError(message)


def file_hash(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def read_json(path):
    def unique(items):
        result = dict(items)
        require(len(result) == len(items), "Duplicate JSON key")
        return result
    return json.loads(path.read_text("utf-8-sig"), object_pairs_hook=unique)


def save(path, value):
    with path.open("x",encoding="utf-8") as f:
        json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False)


def new_dir(out):
    out = out.absolute()
    require(not out.exists() and out.resolve() == out, "Use a new output directory without links or ..")
    out.mkdir(parents=True,exist_ok=False)
    return out


def checked_ids(ids, available):
    require(type(ids) is list and ids and all(type(i) is int and i in available for i in ids),
            "Unknown or missing instance ID")
    require(len(set(ids))==len(ids), "Repeated instance ID")
    return ids


def box_gap(a,b):
    return math.hypot(*(max(0,a[k]-b[k+3],b[k]-a[k+3]) for k in range(3)))


def selection(rows, fingerprint, *, groups=None, ids=None, match=None, near=None):
    items = {r["id"]:r for r in rows}
    require(rows and len(items)==len(rows), "Missing or repeated occurrence ID")
    require(sum(x is not None for x in [groups,ids,match])<=1,"Choose one selector")
    selected, result = set(), []
    if groups is not None:
        require(type(groups) is dict and groups.get("sha256")==fingerprint and
                isinstance(groups.get("groups"),dict) and groups["groups"], "Group file must match STEP SHA-256")
        for name, numbers in groups["groups"].items():
            require(name.strip() and name.isprintable(), "Invalid group label")
            checked_ids(numbers, items)
            require(not selected.intersection(numbers), "Groups must not overlap")
            result.append(dict(name=name,ids=numbers,declared=True))
            selected.update(numbers)
    elif ids is not None:
        selected.update(checked_ids(ids,items))
    elif match is not None:
        require(match.strip(), "Empty path filter")
        selected.update(i for i,r in items.items() if match.casefold() in r["path"].casefold())
    else:
        require(near is None,"Select a seed for --near-mm")
        selected.update(items)
    require(selected, "No matching instance")
    seeds=sorted(selected)
    if near is not None:
        require(math.isfinite(near) and near>=0,"Invalid proximity threshold")
        for i,row in items.items():
            if i not in selected and any(box_gap(row["bounds_mm"],items[j]["bounds_mm"])<=near for j in seeds):
                selected.add(i)
    auto={}
    for i in sorted(selected):
        if groups is not None and i in seeds:
            continue
        row=items[i]
        auto.setdefault((row["definition"],row["part"]),[]).append(i)
    for (_,name),numbers in auto.items():
        result.append(dict(name=name,ids=numbers,declared=False))
    return dict(groups=result, seeds=seeds, ids=sorted(selected), near_mm=near)


def safe_cell(v):
    if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")):
        return "'"+v
    return v


def write_tables(out, rows):
    with (out/"tree.csv").open("x", encoding="utf-8-sig", newline="") as f:
        w=csv.writer(f)
        w.writerow("id occurrence definition part path nsolid volume_mm3 xmin ymin zmin xmax ymax zmax R11 R12 R13 Tx R21 R22 R23 Ty R31 R32 R33 Tz".split())
        for row in rows:
            w.writerow([*(safe_cell(row[k]) for k in ("id","occurrence","definition","part","path","nsolid","volume_mm3")),
                        *row["bounds_mm"],*row["matrix"]])
    with (out/"axes.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow("id part x_mm y_mm z_mm dx dy dz cylinder_faces cone_faces radii_mm".split())
        for row in rows:
            for axis in row.get("axes",[]):
                w.writerow([row["id"],safe_cell(row["part"]),*axis["origin_mm"],*axis["direction"],
                            axis["cylinder_faces"],axis["cone_faces"]," | ".join(map(str,axis["radii_mm"]))])


def run(args):
    import step_xcaf
    from step_view import render
    path=args.input.resolve(strict=True)
    require(path.is_file() and path.suffix.lower() in (".stp",".step"),"Expected a local STEP file")
    require(not args.out.exists(),"Output directory already exists")
    require(0.0001<=args.deflection<=1,"Use a curve deflection from 0.0001 to 1 mm")
    frames=[step_section.plane(spec) for spec in args.section]
    fingerprint=file_hash(path)
    groups=read_json(args.groups) if args.groups else None
    if groups is not None:
        require(groups.get("sha256")==fingerprint,"Group file belongs to another STEP")
    results=list(step_xcaf.read_step(path,args.encoding))
    rows=[row for row,_ in results]
    picked=selection(rows,fingerprint,groups=groups,ids=args.ids,match=args.match,near=args.near_mm)
    selected=set(picked["ids"])
    cuts=[dict(frame=frame,deflection_mm=args.deflection,lines={},skipped=[]) for frame in frames]
    for r,shape in results:
        if args.all_axes or (r["id"] in selected and not args.no_axes):
            r["axes"]=step_xcaf.axes(shape)
        if r["id"] not in selected:
            continue
        for cut in cuts:
            if not r["nsolid"] and not args.include_surfaces:
                cut["skipped"].append(r["id"])
                continue
            curves=step_section.section(shape,cut["frame"],args.deflection)
            if curves:
                cut["lines"][str(r["id"])]=curves
    require(file_hash(path)==fingerprint,"STEP changed during processing")
    meta=dict(format="step-study/1",file=path.name,sha256=fingerprint,unit="mm",text_encoding=args.encoding or "reader",
              summary=dict(leaves=len(rows),solid_leaves=sum(r["nsolid"]>0 for r in rows),
                           solids=sum(r["nsolid"] for r in rows),definitions=len({r["definition"] for r in rows})),
              selection=picked,instances=rows,sections=[],axes_measured=not args.no_axes,
              axes_scope="none" if args.no_axes else ("all" if args.all_axes else "selection"),
              include_surfaces=args.include_surfaces)
    out=new_dir(args.out)
    write_tables(out,rows)
    charts=[]
    for j,cut in enumerate(cuts,1):
        base=f"section_{j:02d}"
        cut.update(sha256=fingerprint,unit="mm")
        save(out/(base+".json"),cut)
        chart=step_section.svg(cut,picked["groups"]) if cut["lines"] else None
        if chart:
            (out/(base+".svg")).write_text(chart,encoding="utf-8")
        charts.append(chart)
        meta["sections"].append(dict(frame=cut["frame"],file=base+".json",svg=base+".svg" if chart else None,
                                     deflection_mm=args.deflection,intersected_ids=sorted(map(int,cut["lines"])),
                                     edge_count=sum(map(len,cut["lines"].values()))))
    meta["status"]="empty_section" if None in charts else "read"
    save(out/"study.json",meta)
    (out/"review.html").write_text(render(meta,charts),encoding="utf-8")
    print(meta["status"],meta["summary"],"selected",len(selected),"sections",
          [s["edge_count"] for s in meta["sections"]],out/"review.html")
    return 2 if None in charts else 0


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path)
    p.add_argument("--out",type=Path,required=True)
    select=p.add_mutually_exclusive_group()
    select.add_argument("--ids",type=int,nargs="+")
    select.add_argument("--match",help="Case-insensitive substring of the instance path")
    select.add_argument("--groups",type=Path,help="Labels and IDs tied to the source SHA-256")
    p.add_argument("--near-mm",type=float,help="Add box neighbours of the initial selection")
    p.add_argument("--section",action="append",default=[],help="Y=0 or nx,ny,nz,d in world mm. Repeat as needed")
    p.add_argument("--deflection",type=float,default=.02,help="Target section curve deflection in mm")
    p.add_argument("--include-surfaces",action="store_true",help="Also cut leaves with no solids")
    p.add_argument("--encoding",choices=("gbk","gb18030","utf-8","cp1252"),
                   help="Known legacy input text encoding. Convert in memory only.")
    axes=p.add_mutually_exclusive_group()
    axes.add_argument("--no-axes",action="store_true")
    axes.add_argument("--all-axes",action="store_true",help="Include axes outside the section selection")
    args=p.parse_args(argv)
    try:
        return run(args)
    except ImportError as err:
        print("STEP reader requires a compatible local OCP package. See references/step_study.md.",err,file=sys.stderr)
    except Exception as err:
        print("STEP study failed:",type(err).__name__,err,file=sys.stderr)
    return 1


if __name__=="__main__":
    raise SystemExit(main())
