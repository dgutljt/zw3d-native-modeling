"""Suggest a turn input from a single, coaxial, millimetre STEP solid. Never edit the STEP."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import turned


def _require(ok,message):
    if not ok:raise ValueError(message)


def _num(s):
    x=float(s)
    _require(math.isfinite(x) and abs(x)<=1e8,"Invalid or excessive STEP coordinate")
    return x


def _mm(x):
    _require(abs(x-round(x,3))<=1e-6,"Dimensions need more than three decimal places")
    return round(x,3)


def probe(data,name="STEP_重建候选",material="待定"):
    """Parse a strict subset of STEP-BREP topologies, expressed along world +Z."""
    _require(0<len(data)<=16*1024**2,"Use a single STEP file below 16 MiB")
    source=data.decode("latin1")
    # Ignore labels and comments, retain only the unquoted STEP structure.
    source=re.sub(r"'(?:[^']|'')*'|/\*.*?\*/","",source,flags=re.S)
    s="".join(source.upper().split())
    _require(s.startswith("ISO-10303-21;") and s.endswith("END-ISO-10303-21;"),"Not STEP Part 21")
    _require(s.count("LENGTH_UNIT()")==1 and "SI_UNIT(.MILLI.,.METRE.)" in s,
             "Exactly one millimetre length unit required")
    _require(s.count("MANIFOLD_SOLID_BREP(")==1 and s.count("CLOSED_SHELL(")==1 and
             "MAPPED_ITEM(" not in s and "NEXT_ASSEMBLY_USAGE_OCCURRENCE(" not in s,
             "Use a single standalone closed solid")
    entities={}
    for match in re.finditer(r"#(\d+)=([A-Z][A-Z0-9_]*)\(([^;]*)\);",s):
        key,kind,args=match.groups()
        _require(key not in entities,"Repeated STEP entity")
        entities[key]=(kind,args,re.findall(r"#(\d+)",args))

    def read(key,*allowed):
        kind,args,refs=entities.get(key,(None,None,None))
        _require(kind in allowed,f"Unsupported or missing STEP entity #{key}: {kind}")
        return args,refs

    def vec(ref,kind):
        args,_=read(ref,kind)
        _require(args.startswith(",(") and args.endswith(")"),"Missing vector")
        v=[_num(x) for x in args[2:-1].split(",")]
        _require(len(v)==3,"Expected a 3D vector")
        return v

    def geometry(key,kind):
        args,refs=read(key,kind)
        _,axes=read(refs[0],"AXIS2_PLACEMENT_3D")
        xyz=vec(axes[0],"CARTESIAN_POINT")
        dx,dy,dz=vec(axes[1],"DIRECTION")
        _require(math.hypot(dx,dy)<=1e-7*abs(dz) and abs(dz)>1e-9,
                 "Only +Z or -Z axis directions are supported")
        if kind=="PLANE":return xyz,None
        radius=_num(args.rsplit(",",1)[1])
        _require(radius>0,"Nonpositive radius")
        return xyz,_mm(2*radius)

    solids=[refs for kind,_,refs in entities.values() if kind=="MANIFOLD_SOLID_BREP"]
    _,faces=read(solids[0][0],"CLOSED_SHELL")
    _require(len(faces)==s.count("ADVANCED_FACE(") and len(set(faces))==len(faces)<=34,
             "Multiple or unsupported faces")
    planes=[]
    cylinders=[]
    axis=None
    for key in faces:
        args,refs=read(key,"ADVANCED_FACE")
        surface=refs[-1]
        read(surface,"CYLINDRICAL_SURFACE","PLANE")
        kind=entities[surface][0]
        xyz,d=geometry(surface,kind)
        if kind=="PLANE":
            planes.append(xyz[2])
            continue
        if axis is None:axis=xyz[:2]
        _require(math.dist(xyz[:2],axis)<=1e-6,"Off-axis cylindrical face")
        _require(len(refs)==2 and args.endswith((".F.",".T.")),"Unsupported trimmed cylinder")
        _,loop=read(refs[0],"FACE_OUTER_BOUND")
        _,oriented=read(loop[0],"EDGE_LOOP")
        _require(2<=len(oriented)<=4,"Expected full circles with an optional seam")
        ends=[]
        for edge in oriented:
            _,curve=read(edge,"ORIENTED_EDGE")
            _,geometry_ids=read(curve[0],"EDGE_CURVE")
            g=geometry_ids[-1]
            read(g,"CIRCLE","LINE")
            if entities[g][0]=="LINE":continue
            _require(geometry_ids[0]==geometry_ids[1],"Partial circles not supported")
            center,diameter=geometry(g,"CIRCLE")
            _require(diameter==d and math.dist(center[:2],axis)<=1e-6,"Nonconcentric edge")
            ends.append(center[2])
        _require(len(ends)==2 and abs(ends[1]-ends[0])>1e-6,"Ambiguous endpoints")
        cylinders.append(dict(step_face="#"+key,od_mm=d,lo=min(ends),hi=max(ends),
                              inward=args.endswith(".F.")))
    outer=sorted([c for c in cylinders if not c["inward"]],key=lambda c:c["lo"])
    inner=[c for c in cylinders if c["inward"]]
    _require(outer and len(inner)<=1,"Use constant OD steps with at most one through bore")
    origin=outer[0]["lo"]
    stations=[origin]+[c["hi"] for c in outer]
    _require(all(abs(c["lo"]-z)<1e-6 for c,z in zip(outer,stations)),
             "Gaps or overlapping cylinders")
    _require(len(planes)==len(stations) and all(abs(a-b)<1e-6 for a,b in zip(sorted(planes),stations)),
             "Missing shoulder plane")
    _require(not inner or abs(inner[0]["lo"]-origin)<1e-6 and abs(inner[0]["hi"]-stations[-1])<1e-6,
             "Blind or stepped bore")
    spec=dict(name=name,material=material,bore_mm=inner[0]["od_mm"] if inner else 0,
              segments=[dict(od_mm=c["od_mm"],length_mm=_mm(c["hi"]-c["lo"])) for c in outer])
    plan=turned.plan(spec)
    return dict(sha256=hashlib.sha256(data).hexdigest(),turn=spec,origin_mm=axis+[origin],
                cylinders=cylinders,expected_volume_mm3=plan["volume_mm3"],
                status="candidate_requires_native_readback")


def extract(path,out,name="STEP_重建候选",material="待定"):
    path=Path(path).resolve(strict=True)
    _require(path.suffix.lower() in (".stp",".step") and path.stat().st_size<=16*1024**2,
             "Use .stp or .step up to 16 MiB")
    try:
        result=probe(path.read_bytes(),name,material)
    except IndexError as err:
        raise ValueError("Unsupported STEP structure") from err
    out=Path(out).absolute()
    _require(out.resolve()==out and not out.exists(),"Use a fresh output directory")
    out.mkdir(parents=True,exist_ok=False)
    for key,x in (("turn",result["turn"]),("report",result)):
        with (out/(key+".json")).open("x",encoding="utf-8") as f:
            json.dump(x,f,ensure_ascii=False,allow_nan=False,indent=2)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--name",default="STEP_重建候选")
    parser.add_argument("--material",default="待定")
    args=parser.parse_args()
    print(extract(args.source,args.out,args.name,args.material)["status"])
