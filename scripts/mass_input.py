"""Collect measurements for mass_properties.py without loading ZW3D or editing a source."""
import argparse
from collections import defaultdict
import math
from pathlib import Path
import sys

import assemble
import step_xcaf
from step_study import file_hash, new_dir, read_json, require, save


def _measure(shapes):
    """Individual closed solids. Do not integrate helper surfaces or use a box centre."""
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_SOLID
    items=[]
    for shape in shapes:
        for solid in step_xcaf._subshapes(shape,TopAbs_SOLID):
            require(BRepCheck_Analyzer(solid).IsValid(),"Invalid STEP solid")
            props=GProp_GProps()
            BRepGProp.VolumeProperties_s(solid,props,1e-8,True)
            v=props.Mass()
            center=props.CentreOfMass().Coord()
            require(math.isfinite(v) and v>0 and all(map(math.isfinite,center)),"Invalid solid integral")
            items.append((v,center))
    require(items,"No measurable solid")
    v=math.fsum(s[0] for s in items)
    c=[math.fsum(m*p[k] for m,p in items)/v for k in range(3)]
    return dict(solids=len(items),volume_mm3=v,centroid_mm=c)


def world_point(matrix, point):
    m=assemble._placement({"matrix":matrix})
    p=assemble._vector(point,3)
    return [math.fsum(m[k+i]*p[i] for i in range(3))+m[k+3] for k in (0,4,8)]


def _file(folder, item, key, extensions):
    path=folder/item[key]
    require(path.suffix.lower() in extensions and path.is_file() and not path.is_symlink()
            and file_hash(path)==item[key+"_sha256"],"Missing or mismatched "+key+": "+path.name)
    return path


def _material(item):
    require(item.get("volume_unit","mm3") in ("mm3","mm³"),"Expected mm3")
    names=("material","declared_material","density","density_unit","density_source","default_density_kg_m3",
           "mixed","density_basis","quantity")
    return {k:item[k] for k in names if k in item}


def _units(spec):
    require(spec.get("unit","mm")==spec.get("centroid_unit","mm")=="mm" and
            spec.get("volume_unit","mm3") in ("mm3","mm³"),"Use mm and mm3")


def from_library(spec,folder,encoding=None):
    """A library entry is a single part, placed by its actual 3x4 world matrix."""
    _units(spec)
    for inst in spec["instances"]:
        require(type(inst.get("quantity",1)) is int and inst.get("quantity",1)==1 and
                set(inst)<={"part","id","matrix","group","quantity"},
                "Use one matrix per instance and specify material on the part only")
    basis=spec.get("volume_basis","step")
    require(basis in ("step","native"),"Unknown volume basis")
    parts, measures, instances={}, {}, []
    for i,(part,item) in enumerate(spec["parts"].items(),1):
        try:
            path=_file(folder,item,"step",(".stp",".step"))
            rows=step_xcaf.read_step(path,encoding)
            solid_rows=[(r,s) for r,s in rows if r["nsolid"]]
            require(len(solid_rows)==1 or item.get("uniform_compound") is True,
                    "Multiple solid occurrences require explicit uniform_compound")
            record=_measure(s for r,s in solid_rows)
            require(file_hash(path)==item["step_sha256"],"STEP changed while reading")
            record["step_sha256"]=item["step_sha256"]
            v=record["volume_mm3"]
            if basis=="native":
                _file(folder,item,"native",(".z3prt",))
                nv=item["native_volume_mm3"]
                tol=spec["max_volume_relative_difference"]
                require(type(tol) in (int,float) and math.isfinite(tol) and 0<=tol<1,
                        "Declare the permitted relative discrepancy")
                require(type(nv) in (int,float) and math.isfinite(nv) and nv>0 and
                        isinstance(item["volume_source"],str) and item["volume_source"].strip(),
                        "Native volume and source required")
                rel=abs(v/nv-1)
                require(rel<=tol,f"STEP and recorded native volume differ by {rel:.7g}")
                record.update(native_volume_mm3=nv,native_sha256=item["native_sha256"],
                              volume_source=item["volume_source"],relative_difference=rel)
                v=nv
            measures[part]=record
            parts[part]=dict(_material(item),volume_mm3=v)
        except Exception as exc:
            raise ValueError(f"{part}: {exc}") from exc
        if i%20==0:print("Measured",i,"/",len(spec["parts"]),flush=True)
    for inst in spec["instances"]:
        name=inst["part"]
        c=world_point(inst["matrix"],measures[name]["centroid_mm"])
        entry=dict(id=inst["id"],part=name,centroid_mm=c)
        if "group" in inst:entry["group"]=inst["group"]
        instances.append(entry)
    return dict(frame=spec["frame"],parts=parts,instances=instances,
                provenance=dict(mode="library",volume_basis=basis,centroid_basis="STEP solids transformed to world",
                                part_count=len(measures))),measures


def from_step(spec,folder,encoding=None):
    """Material assignment by occurrence ID, tied to the original STEP hash."""
    _units(spec)
    path=_file(folder,spec,"step",(".stp",".step"))
    rows=step_xcaf.read_step(path,encoding)
    materials=spec["by_id"]
    require(isinstance(materials,dict),"Expected by_id material table")
    keys={str(r["id"]) for r,s in rows if r["nsolid"]}
    require(keys,"No measurable solid")
    require(set(materials)<=keys,"Unexpected IDs, or material given for a non-solid leaf")
    parts,instances,measures={},[],{}
    for row,shape in rows:
        if not row["nsolid"]:continue
        key=str(row["id"])
        item=materials.get(key,{})
        if "occurrence" in item:
            require(item["occurrence"]==row["occurrence"],"Occurrence mismatch: "+key)
        name=key+" "+row["part"]
        m=_measure([shape])
        measures[name]=dict(m,occurrence=row["occurrence"])
        parts[name]=dict(_material(item),volume_mm3=m["volume_mm3"])
        inst=dict(id=row["occurrence"],part=name,centroid_mm=m["centroid_mm"])
        if "group" in item:inst["group"]=item["group"]
        instances.append(inst)
    require(file_hash(path)==spec["step_sha256"],"STEP changed while reading")
    return dict(frame=spec["frame"],parts=parts,instances=instances,
                provenance=dict(mode="step",step_sha256=spec["step_sha256"],non_solid_leaves=len(rows)-len(keys),
                                volume_basis="step",centroid_basis="STEP world geometry")),measures


def from_job(spec,folder,encoding=None):
    """V5+ native assembly receipts provide volumes and materials, normally no centroid."""
    import change_review
    import assembly
    _units(spec)
    job=(folder/spec["job"]).resolve(strict=True)
    code=encoding or ("mbcs" if sys.platform=="win32" else "gbk")
    data=change_review.snapshot(job,code)
    require(data.get("world") and data["meta"]["verified_sha256"]==spec["verified_sha256"],
            "Need original assembly receipt and matching logs")
    sub=job/"assembly" if (job/"assembly").is_dir() else job
    rows,root=change_review._session(sub,data["root"],code)
    table=assembly.parse(rows,root)[0]
    require(file_hash(sub/"read.log")==data["meta"]["log_sha256"],"Readback changed")
    volumes=defaultdict(list)
    for (name,_),record in table["body"].items():
        volumes[name].append(float(record[1]))
    parts,instances,measures={},[],{}
    for path,item in data["world"].items():
        name=item["file"]
        if not name.lower().endswith(".z3prt"):continue
        if name not in parts:
            observed=table["attr"].get((name,),[None,None])[1]
            attrs=_material(spec["parts"].get(name,{}))
            if "material" in attrs:attrs.setdefault("declared_material",attrs["material"])
            measures[name]=dict(volume_mm3=math.fsum(volumes[name]),solids=len(volumes[name]),material=observed)
            attrs.update(material=observed,volume_mm3=measures[name]["volume_mm3"])
            parts[name]=attrs
        instances.append(dict(part=name,id=path,group=item["state"][-1][0]))
    require(set(spec["parts"])<=parts.keys(),"Material table contains unobserved parts")
    return dict(frame=spec.get("frame",data["root"]),parts=parts,instances=instances,
                provenance=dict(mode="job",verified_sha256=spec["verified_sha256"],
                                volume_basis="native",centroid_basis=None)),measures


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path)
    p.add_argument("--encoding")
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args(argv)
    try:
        src=args.manifest.resolve(strict=True)
        out=args.out.absolute()
        require(not out.exists() and out.resolve()==out,"Use a new output directory")
        before=file_hash(src)
        spec=read_json(src)
        reader={"library":from_library,"step":from_step,"job":from_job}[spec["mode"]]
        if spec["mode"]=="job":
            require(not out.is_relative_to((src.parent/spec["job"]).resolve()),"Keep evidence separate")
        data,measures=reader(spec,src.parent,args.encoding)
        require(before==file_hash(src),"Manifest changed")
        data["provenance"]["manifest_sha256"]=before
        out=new_dir(out)
        save(out/"measurements.json",measures)
        data["provenance"]["measurements_sha256"]=file_hash(out/"measurements.json")
        save(out/"input.json",data)
        print("Measured",len(measures),"entries,",len(data["instances"]),"instances.",out/"input.json")
        return 0
    except Exception as exc:
        print("Measurement failed:",type(exc).__name__,exc,file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
