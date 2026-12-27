"""Measure cylindrical bands and possible shoulder, groove and hole patterns in STEP solids."""
from collections import Counter, defaultdict
import argparse
import math
from pathlib import Path
import sys

import step_study
import step_xcaf


def _dot(a, b):
    return math.fsum(x*y for x, y in zip(a, b, strict=True))


def _basis(direction):
    # Angle zero is projected +X, or +Y if the line is close to X.
    ref = [0,1,0] if abs(direction[0]) > .99 else [1,0,0]
    a = [p-_dot(ref,direction)*x for p,x in zip(ref,direction)]
    u = [x/math.hypot(*a) for x in a]
    i,j,k = direction
    x,y,z = u
    return u,[j*z-k*y,k*x-i*z,i*y-j*x]


def _key(d, o):
    return tuple(round(v,8) for v in d),tuple(round(v,5) for v in o)


def _band(face, surf, orientation_ok):
    from OCP.TopAbs import TopAbs_FORWARD, TopAbs_REVERSED
    cyl = surf.Cylinder()
    d, o = step_xcaf._line(cyl.Axis())
    radius = cyl.Radius()
    u0, u1 = surf.FirstUParameter(), surf.LastUParameter()
    v0, v1 = surf.FirstVParameter(), surf.LastVParameter()
    endpoints = [surf.Value(u0,v).Coord() for v in (v0,v1)]
    lo, hi = sorted(_dot(p,d) for p in endpoints)
    step_xcaf._finite([lo, hi, u0, u1, radius])
    if hi-lo <= 1e-9 or radius <= 0 or u0>=u1:
        raise ValueError("Degenerate cylindrical face")
    side = "uncertain"
    if orientation_ok and face.Orientation() in (TopAbs_FORWARD, TopAbs_REVERSED):
        outward = (face.Orientation() == TopAbs_FORWARD) == cyl.Position().Direct()
        side = "outer" if outward else "inner"
    return d, o, lo, hi, radius, side


def _solid(solid, solid_id, offset, start):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Plane
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE, TopAbs_FORWARD, TopAbs_REVERSED
    from OCP.TopTools import TopTools_IndexedMapOfShape
    from OCP.TopoDS import TopoDS

    _,volume=step_xcaf._volume(solid)
    edges=TopTools_IndexedMapOfShape()
    edge_faces=defaultdict(set)
    bands={}
    transitions={}
    planes={}
    kinds=Counter()
    for i,face in enumerate(step_xcaf._subshapes(solid,TopAbs_FACE),offset):
        surf=BRepAdaptor_Surface(TopoDS.Face_s(face))
        kind=surf.GetType()
        kinds[kind.name.removeprefix("GeomAbs_")]+=1
        if kind not in (GeomAbs_Cylinder,GeomAbs_Cone,GeomAbs_Plane):
            continue
        for edge in step_xcaf._subshapes(face,TopAbs_EDGE):
            edge_faces[edges.Add(edge)].add(i)
        if kind==GeomAbs_Plane:
            plane=surf.Plane()
            normal=plane.Axis().Direction().Coord()
            transitions[i]=("plane",normal)
            if volume is not None and face.Orientation() in (TopAbs_FORWARD,TopAbs_REVERSED):
                if (face.Orientation()==TopAbs_FORWARD)!=plane.Position().Direct():
                    normal=tuple(-v for v in normal)
                planes[i]=(normal,plane.Location().Coord())
            continue
        if kind==GeomAbs_Cone:
            transitions[i]=("cone",_key(*step_xcaf._line(surf.Cone().Axis())))
            continue
        d,o,lo,hi,radius,side=_band(face,surf,volume is not None)
        key=_key(d,o)+(side,round(radius,6),round(lo,6),round(hi,6))
        if key not in bands:
            bands[key]=dict(solid=solid_id,surface=side,direction=d,origin_mm=o,
                            diameter_mm=2*radius,span_mm=[lo,hi],length_mm=hi-lo,
                            face_ids=[],area_mm2=0.0)
        b=bands[key]
        props=GProp_GProps()
        BRepGProp.SurfaceProperties_s(face,props)
        area=props.Mass()
        if not math.isfinite(area) or area<=0:
            raise ValueError("Invalid cylinder area")
        b["face_ids"].append(i)
        b["area_mm2"]+=area

    neighbors=defaultdict(set)
    for owners in edge_faces.values():
        for i in owners:
            neighbors[i].update(owners-{i})
    cylinders=[]
    for ident,key in enumerate(sorted(bands),start):
        b=bands[key]
        fraction=b["area_mm2"]/(math.pi*b["diameter_mm"]*b["length_mm"])
        b.update(id=ident,coverage=fraction,full_ring=abs(1-fraction)<=1e-6,
                 evidence="analytic_cylinder")
        cylinders.append(b)
    return cylinders,neighbors,transitions,kinds,planes


def _end_slots(rows,neighbors,planes):
    """Two opposed planar walls joining a common floor and rim at a cut cylinder end."""
    from itertools import combinations
    found={}
    for r in rows:
        if r["full_ring"] or r["surface"]=="uncertain":
            continue
        d=r["direction"]
        adjacent={i for fid in r["face_ids"] for i in neighbors[fid] if i in planes}
        walls=sorted(i for i in adjacent if abs(_dot(planes[i][0],d))<1e-8)
        for i,j in combinations(walls,2):
            n,p=planes[i]
            m,q=planes[j]
            width=_dot(n,[b-a for a,b in zip(p,q)])
            if _dot(n,m)>-1+1e-10 or width<=1e-6:
                continue
            ends=sorted(k for k in adjacent.intersection(neighbors[i],neighbors[j])
                        if abs(_dot(planes[k][0],d))>1-1e-10)
            if len(ends)!=2:
                continue
            a,b=ends
            if _dot(planes[a][0],planes[b][0])<1-1e-10:
                continue
            floor,mouth=sorted(ends,key=lambda k:_dot(planes[k][1],planes[a][0]))
            entry=_dot(d,planes[mouth][1])
            base=_dot(d,planes[floor][1])
            lo,hi=r["span_mm"]
            if min(abs(lo-entry),abs(hi-entry))>1e-5 or not lo+1e-6<base<hi-1e-6:
                continue
            key=(i,j,floor,mouth)
            item=found.setdefault(key,dict(solid=r["solid"],side_faces=[i,j],floor_face=floor,
                mouth_face=mouth,cylinder_ids=[],width_mm=width,depth_mm=abs(entry-base),
                direction=d,span_mm=sorted((entry,base)),evidence="opposed_end_walls_candidate"))
            item["cylinder_ids"].append(r["id"])
    return list(found.values())


def _transition(a,b,neighbors,transitions):
    """Allow a shoulder on a shared plane or an adjacent coaxial cone and plane."""
    d=a["direction"]
    key=_key(d,a["origin_mm"])
    def links(row):
        result={}
        for fid in row["face_ids"]:
            for n in neighbors[fid]:
                if n in transitions:
                    kind,axis=transitions[n]
                    if ((kind=="plane" and abs(_dot(axis,d))>1-1e-10)
                            or (kind=="cone" and axis==key)):
                        result[n]=kind
        return result
    left,right=links(a),links(b)
    gap=b["span_mm"][0]-a["span_mm"][1]
    if gap < -1e-5:
        return None
    for i in sorted(left):
        if i in right and (left[i]=="cone" or gap<=1e-5):
            return [i]
        for j in sorted(neighbors[i].intersection(right)):
            if left[i]!=right[j]:
                return [i,j]
    return None


def _transitions(rows,neighbors,transitions):
    groups=defaultdict(list)
    for c in rows:
        # A local interruption (e.g. a cross slot) is not a complete revolved surface.
        if c["surface"]!="uncertain" and .95<=c["coverage"]<=1.000001:
            groups[(_key(c["direction"],c["origin_mm"]),c["surface"])].append(c)
    steps,grooves=[],[]
    for (_,side),seq in groups.items():
        seq.sort(key=lambda r:r["span_mm"])
        linked=set()
        for a,b in zip(seq,seq[1:]):
            if abs(a["diameter_mm"]-b["diameter_mm"])<=1e-6:
                continue
            faces=_transition(a,b,neighbors,transitions)
            if faces is None:
                continue
            linked.add((a["id"],b["id"]))
            steps.append(dict(surface=side,cylinder_ids=[a["id"],b["id"]],
                              diameters_mm=[a["diameter_mm"],b["diameter_mm"]],
                              span_mm=[a["span_mm"][1],b["span_mm"][0]],
                              transition_faces=faces,transition_types=[transitions[x][0] for x in faces],
                              interrupted=not (a["full_ring"] and b["full_ring"]),
                              evidence="adjacent_surface_candidate"))
        for a,b,c in zip(seq,seq[1:],seq[2:]):
            if ((a["id"],b["id"]) not in linked or (b["id"],c["id"]) not in linked
                    or not all(x["full_ring"] for x in [a,b,c])):
                continue
            sign=1 if side=="outer" else -1
            depth=min(sign*(x["diameter_mm"]-b["diameter_mm"])/2 for x in (a,c))
            if depth>1e-6:
                grooves.append(dict(surface=side,cylinder_ids=[x["id"] for x in (a,b,c)],
                                    span_mm=b["span_mm"],floor_width_mm=b["length_mm"],
                                    min_radial_depth_mm=depth,evidence="adjacent_surface_candidate"))
    return steps,grooves


def _pattern(group):
    # Test a complete, equally spaced set on one pitch circle. Reject incomplete or
    # irregular sets instead of fitting intended count, missing holes or tolerances.
    n=len(group)
    if n<3:
        return None
    a=group[0]
    direction=a["direction"]
    origins=[r["origin_mm"] for r in group]
    center=[math.fsum(col)/n for col in zip(*origins)]
    distances=[math.dist(p,center) for p in origins]
    radius=math.fsum(distances)/n
    tol=1e-4
    if radius<=tol or max(abs(x-radius) for x in distances)>tol:
        return None
    u,v=_basis(direction)
    angles=[]
    for r in group:
        delta=[x-y for x,y in zip(r["origin_mm"],center)]
        angle=math.degrees(math.atan2(_dot(delta,v),_dot(delta,u)))%360
        angles.append((0.0 if angle>360-1e-8 else angle,r["id"]))
    angles.sort()
    pitch=360/n
    deviation=max(abs((angles[(i+1)%n][0]-x)%360-pitch) for i,(x,_) in enumerate(angles))
    if math.radians(deviation)*radius>tol or 2*radius*math.sin(math.pi/n)<a["diameter_mm"]-tol:
        return None
    return dict(solid=a["solid"],direction=direction,center_mm=center,span_mm=a["span_mm"],
                count=n,diameter_mm=a["diameter_mm"],pitch_circle_diameter_mm=2*radius,
                pitch_deg=pitch,angles_deg=[x for x,_ in angles],zero_direction=u,
                max_pitch_error_deg=deviation,cylinder_ids=[i for _,i in angles],
                evidence="regular_inner_ring_candidate")


def _holes(rows):
    lines,rings=defaultdict(list),defaultdict(list)
    for row in rows:
        if row["surface"]!="inner" or not row["full_ring"]:
            continue
        axis,origin=_key(row["direction"],row["origin_mm"])
        lines[(row["solid"],axis,origin)].append(row)
        rings[(row["solid"],axis,round(row["diameter_mm"],5),
               *(round(x,5) for x in row["span_mm"]))].append(row)
    inner=[]
    for seq in lines.values():
        seq.sort(key=lambda r:r["span_mm"])
        a=seq[0]
        inner.append(dict(solid=a["solid"],direction=a["direction"],origin_mm=a["origin_mm"],
                          cylinder_ids=[r["id"] for r in seq],evidence="coaxial_inner_rings"))
    return inner,[p for group in rings.values() if (p:=_pattern(group))]


def probe(shape):
    """Read geometry already placed in world coordinates; no recognition of design history."""
    from OCP.TopAbs import TopAbs_SOLID
    rows,steps,grooves,slots=[],[],[],[]
    kinds=Counter()
    for i,solid in enumerate(step_xcaf._subshapes(shape,TopAbs_SOLID)):
        bands,neighbors,transitions,counts,planes=_solid(solid,i,sum(kinds.values()),len(rows))
        st,gr=_transitions(bands,neighbors,transitions)
        slots.extend(_end_slots(bands,neighbors,planes))
        rows.extend(bands)
        steps.extend(st)
        grooves.extend(gr)
        kinds.update(counts)
    inner,patterns=_holes(rows)
    return dict(face_counts=dict(kinds),cylinders=rows,inner_groups=inner,
                steps=steps,grooves=grooves,end_slots=slots,hole_patterns=patterns,
                native_history_verified=False,editable_verified=False)


def read(path,encoding=None,ids=None):
    path=Path(path).resolve(strict=True)
    if path.suffix.lower() not in (".step",".stp"):
        raise ValueError("Expected a STEP file")
    digest=step_study.file_hash(path)
    nodes=step_xcaf.read_step(path,encoding)
    requested={r["id"] for r,_ in nodes}
    if ids is not None:
        requested=set(step_study.checked_ids(ids,requested))
    instances=[]
    for row,shape in nodes:
        if row["id"] in requested:
            instances.append(dict(row,features=probe(shape)))
    if digest!=step_study.file_hash(path):
        raise ValueError("Source changed during probing")
    return dict(format="feature-probe/1",file=path.name,sha256=digest,unit="mm",frame="world",
                text_encoding=encoding or "reader",instances=instances,
                limits=["analytic_cylinders_on_solids_only","span_is_axial_envelope",
                        "no_thread_fit_or_through_hole_inference","no_native_edit"])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path)
    p.add_argument("--ids",type=int,nargs="+")
    p.add_argument("--encoding",choices=("gbk","gb18030","utf-8","cp1252"))
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args(argv)
    try:
        if args.out.exists():
            raise ValueError("Use a new directory")
        result=read(args.input,args.encoding,args.ids)
        out=step_study.new_dir(args.out)
        step_study.save(out/"features.json",result)
    except Exception as err:
        print("Probe failed:",type(err).__name__,err,file=sys.stderr)
        return 1
    n=sum(len(r["features"]["cylinders"]) for r in result["instances"])
    patterns=sum(len(r["features"]["hole_patterns"]) for r in result["instances"])
    print(len(result["instances"]),"instances,",n,"bands,",patterns,"patterns",out/"features.json")
    return 0 if n else 2


if __name__=="__main__":
    raise SystemExit(main())
