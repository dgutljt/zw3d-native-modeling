"""Local geometric candidates for one anonymous, already positioned OCP part (mm).

extract() accepts geometry only. It neither reads files nor inspects assembly metadata.
Cylinder p0/p1 lie on the axis, increasing along its canonical unit vector. A partial
band's span is an envelope. Surface coverage and symmetry are geometric evidence,
not proof of fit or design intent. Principal axes have unresolved signs and ties.
"""
from collections import Counter, defaultdict
import math

import feature_probe
import step_xcaf


_EPS = 1.e-5
_MAX_BANDS = 512
_MAX_PLANES = 128
_dot = feature_probe._dot


def _move(p, axis, t):
    return [x+t*y for x,y in zip(p,axis)]


def _cross(a,b):
    x,y,z = a
    u,v,w = b
    return [y*w-z*v,z*u-x*w,x*v-y*u]


def _mass(solids):
    """One non-adaptive integral per solid. Never include free faces in a compound."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    props=GProp_GProps()
    for i,solid in enumerate(solids):
        part=GProp_GProps()
        BRepGProp.VolumeProperties_s(solid,part,True)
        if part.Mass()<0:
            solids[i]=solid.Reversed()  # returns a new handle
            part=GProp_GProps()
            BRepGProp.VolumeProperties_s(solids[i],part,True)
        if not math.isfinite(part.Mass()) or part.Mass()<=0:
            raise ValueError("Invalid or unclosed solid")
        props.Add(part)
    p=props.PrincipalProperties()
    vectors=[p.FirstAxisOfInertia(),p.SecondAxisOfInertia(),p.ThirdAxisOfInertia()]
    pairs=sorted(zip(p.Moments(),vectors),key=lambda item:item[0])
    axes=[step_xcaf._finite(v.Coord()) for _,v in pairs]
    if _dot(_cross(*axes[:2]),axes[2])<0:
        axes[2]=[-v for v in axes[2]]
    return dict(volume=props.Mass(),com=step_xcaf._finite(props.CentreOfMass().Coord()),
                inertia_values=step_xcaf._finite(x for x,_ in pairs),inertia_axes=axes)


def _surface_props(face):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    props=GProp_GProps()
    BRepGProp.SurfaceProperties_s(face,props)
    if not math.isfinite(props.Mass()) or props.Mass()<=0:
        raise ValueError("Invalid face area")
    return props


def _scan(solids):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import (GeomAbs_Cylinder,GeomAbs_Plane,GeomAbs_Sphere,
                            GeomAbs_Cone,GeomAbs_Torus)
    from OCP.TopAbs import TopAbs_FACE,TopAbs_FORWARD,TopAbs_REVERSED
    from OCP.TopoDS import TopoDS

    bands,planes,spheres,profiles={},[],[],[]
    nface=skipped=other=0
    for sid,solid in enumerate(solids):
        for raw in step_xcaf._subshapes(solid,TopAbs_FACE):
            nface+=1
            try:
                face=TopoDS.Face_s(raw)
                surf=BRepAdaptor_Surface(face)
                kind=surf.GetType()
                if face.Orientation() not in (TopAbs_FORWARD,TopAbs_REVERSED):
                    other+=1
                elif kind==GeomAbs_Cylinder:
                    a,o,lo,hi,r,side=feature_probe._band(face,surf,True)
                    key=(sid,feature_probe._key(a,o),side,round(r,6),round(lo,5),round(hi,5))
                    area=_surface_props(face).Mass()
                    if key not in bands:
                        bands[key]=dict(side=side,axis=a,solid=sid,d=2*r,length=hi-lo,
                                        p0=_move(o,a,lo),p1=_move(o,a,hi),
                                        center=_move(o,a,(lo+hi)/2),area=0.)
                    bands[key]["area"]+=area
                elif kind==GeomAbs_Plane:
                    pl=surf.Plane()
                    normal=list(pl.Axis().Direction().Coord())
                    if (face.Orientation()==TopAbs_FORWARD)!=pl.Position().Direct():
                        normal=[-x for x in normal]
                    props=_surface_props(face)
                    planes.append(dict(normal=normal,solid=sid,area=props.Mass(),
                                       center=step_xcaf._finite(props.CentreOfMass().Coord())))
                elif kind==GeomAbs_Sphere:
                    s=surf.Sphere()
                    spheres.append((sid,list(s.Location().Coord()),s.Radius()))
                elif kind in (GeomAbs_Cone,GeomAbs_Torus) and len(solids)==1:
                    geom=surf.Cone() if kind==GeomAbs_Cone else surf.Torus()
                    a,o=step_xcaf._line(geom.Axis())
                    v,w=surf.FirstVParameter(),surf.LastVParameter()
                    pts=[surf.Value(surf.FirstUParameter(),t).Coord() for t in (v,(v+w)/2,w)]
                    profiles.append((a,o,kind,pts))
                else:
                    other+=1
            except (ValueError,RuntimeError,ArithmeticError):
                # A malformed trim cannot establish a mating interface or symmetry.
                skipped+=1
    rows=list(bands.values())
    for b in rows:
        b["coverage"]=b["area"]/(math.pi*b["d"]*b["length"])
        b["full"]=abs(b["coverage"]-1)<=_EPS
    return rows,planes,spheres,profiles,nface,skipped,other


def _symmetry(mass,bands,planes,spheres,profiles):
    """Only for one closed solid with no missing/unsupported faces.

    All supporting surfaces must be invariant about the *same* line. Test end
    interchange separately by reflecting complete axial profiles about the COM.
    A keyway wall or one off-axis drill invalidates the continuous symmetry.
    """
    none=dict(kind="none")
    if spheres:
        _,center,r=spheres[0]
        if not (bands or planes or profiles) and all(
                math.dist(p,center)<_EPS and abs(q-r)<_EPS for _,p,q in spheres
                ) and math.isclose(mass["volume"],4*math.pi*r**3/3,rel_tol=1.e-5):
            return dict(kind="sphere",center=center,diameter=2*r)
        return none
    if bands:
        axis,origin=bands[0]["axis"],bands[0]["center"]
    elif profiles:
        axis,origin=profiles[0][:2]
    else:
        return none
    q=_dot(mass["com"],axis)
    center=_move(origin,axis,q-_dot(origin,axis))
    def coaxial(a,p):
        return (math.dist(a,axis)<1.e-7 and
                math.dist(p,_move(center,axis,_dot(p,axis)-q))<_EPS)
    if math.dist(center,mass["com"])>_EPS:
        return none
    signatures=[[],[]]
    for b in bands:
        if not b["full"] or not coaxial(b["axis"],b["center"]):
            return none
        for seq,sign in zip(signatures,(1,-1)):
            seq.append((b["side"],round(b["d"],5),round(b["length"],5),
                        round(sign*(_dot(b["center"],axis)-q),5)))
    for p in planes:
        dot=_dot(p["normal"],axis)
        if abs(dot)<1-1.e-12:
            return none
        for seq,sign in zip(signatures,(1,-1)):
            seq.append(("plane",round(p["area"],5),round(sign*dot),
                        round(sign*(_dot(p["center"],axis)-q),5)))
    for a,o,kind,pts in profiles:
        if not coaxial(a,o):
            return none
        samples=[]
        for p in pts:
            z=_dot(p,axis)-q
            samples.append((round(z,5),round(math.dist(p,_move(center,axis,z)),5)))
        for seq,sign in zip(signatures,(1,-1)):
            seq.append((kind,tuple(sorted((sign*z,r) for z,r in samples))))
    return dict(kind="axial",axis=axis,center=center,
                flip=Counter(signatures[0])==Counter(signatures[1]))


def _grid(points,axis):
    """A farthest corner and its nearest neighbor define a possible rectangular grid."""
    first=max(points,key=lambda p:math.dist(points[0],p))
    distances=[(math.dist(p,first),p) for p in points if p is not first]
    length,second=min(distances)
    if length<=_EPS:
        return None
    u=[(x-y)/length for x,y in zip(second,first)]
    v=_cross(axis,u)
    indices=[]
    for direction in (u,v):
        values=[_dot(direction,p)-_dot(direction,first) for p in points]
        low=min(values)
        step=min((x-low for x in values if x-low>1.e-4),default=1.)
        idx=[round((x-low)/step) for x in values]
        if any(abs(x-low-i*step)>1.e-4 for x,i in zip(values,idx)):
            return None
        indices.append(idx)
    nx,ny=[max(idx)+1 for idx in indices]
    if nx*ny!=len(points) or len(set(zip(*indices)))!=len(points):
        return None
    return ("line" if ny==1 else "grid"),sorted(range(len(points)),
                                               key=lambda j:(indices[1][j],indices[0][j]))


def _patterns(bands):
    groups=defaultdict(list)
    for b in bands:
        if b["full"] and b["side"]=="inner":
            key=(b["solid"],tuple(round(x,8) for x in b["axis"]),round(b["d"],5),
                 round(_dot(b["axis"],b["p0"]),5),round(b["length"],5))
            groups[key].append(b)
    result=[]
    for rows in groups.values():
        if len(rows)<3:
            continue
        # _pattern uses only in-plane differences. Supplying band midpoints
        # puts the fitted center in the same axial section as the reported IDs.
        first=rows[0]
        axis=first["axis"]
        pts=[r["center"] for r in rows]
        def circle(subset):
            return feature_probe._pattern([dict(direction=axis,origin_mm=r["center"],
                solid=r["solid"],span_mm=None,diameter_mm=r["d"],id=r["id"]) for r in subset])
        def add(kind,center,ids,pcd=None):
            result.append(dict(kind=kind,solid=first["solid"],d=first["d"],axis=axis,
                               center=center,ids=ids,count=len(ids),pcd=pcd))
        ring=circle(rows)
        if ring:
            add("circle",ring["center_mm"],ring["cylinder_ids"],ring["pitch_circle_diameter_mm"])
            continue
        center=[math.fsum(col)/len(rows) for col in zip(*pts)]
        grid=_grid(pts,axis)
        if grid:
            add(grid[0],center,[rows[i]["id"] for i in grid[1]])
            continue
        # Multiple complete concentric bolt circles can share a diameter and depth.
        radii=defaultdict(list)
        for r in rows:
            radii[round(math.dist(r["center"],center),5)].append(r)
        for subset in radii.values():
            ring=circle(subset)
            if ring:
                add("circle",ring["center_mm"],ring["cylinder_ids"],ring["pitch_circle_diameter_mm"])
    return result


def _hints(nsolid,rows,planes,patterns,sym,spheres):
    hints=[]
    if sym["kind"]=="sphere":
        return ["ball"]
    if nsolid>1:
        hints.append("multi_solid")
    inner=[b for b in rows if b["side"]=="inner" and b["full"]]
    outer=[b for b in rows if b["side"]=="outer" and b["full"]]
    if inner:
        hints.append("bored")
    if patterns:
        hints.append("hole_array")
    if outer:
        ref=outer[0]
        a,o=ref["axis"],ref["center"]
        def aligned(b):
            return (math.dist(a,b["axis"])<1.e-7 and
                    math.dist(b["center"],_move(o,a,_dot(b["center"],a)-_dot(o,a)))<_EPS)
        surfaces=list(filter(aligned,outer))
        depth=max(_dot(a,b["p1"]) for b in surfaces)-min(_dot(a,b["p0"]) for b in surfaces)
        diameter=max(b["d"] for b in surfaces)
        if len({round(b["d"],5) for b in surfaces})>1:
            hints.append("stepped")
        if any(aligned(b) and b["d"]<diameter for b in inner):
            hints.append("sleeve" if depth>=diameter else "ring")
            if len({sid for sid,_,_ in spheres})>=3:
                hints.append("bearing_like")
        elif depth>=1.5*diameter:
            hints.append("shaft")
        elif depth<diameter:
            hints.append("disk")
        if any(p["kind"]=="circle" and aligned(p) for p in patterns):
            hints.append("flange")
    if planes and sym["kind"]=="none":
        ref=planes[0]
        a=ref["normal"]
        for p in planes[1:]:
            if p["area"]<.5*ref["area"]:
                break
            t=_dot(a,ref["center"])-_dot(a,p["center"])
            if _dot(a,p["normal"])<-1+1.e-10 and _EPS<t<.5*math.sqrt(ref["area"]):
                hints.append("plate")
                break
    return hints


def extract(shape):
    """Return bounded, JSON-safe candidates in the input frame, ignoring loose faces."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.TopAbs import TopAbs_SOLID

    solids=list(step_xcaf._subshapes(shape,TopAbs_SOLID))
    if not solids:
        raise ValueError("Expected at least one solid")
    mass=_mass(solids)
    rows,planes,spheres,profiles,nface,skipped,other=_scan(solids)
    sym=dict(kind="none")
    if len(solids)==1 and not skipped and not other:
        sym=_symmetry(mass,rows,planes,spheres,profiles)
    box=Bnd_Box()
    fast=nface>256
    for solid in solids:
        if fast:
            BRepBndLib.Add_s(solid,box,False)
        else:
            BRepBndLib.AddOptimal_s(solid,box,False,False)
    if box.IsVoid() or box.IsOpen():
        raise ValueError("Invalid solid bounds")
    bbox=step_xcaf._finite(box.Get())
    size=[y-x for x,y in zip(bbox,bbox[3:])]
    center=[(x+y)/2 for x,y in zip(bbox,bbox[3:])]

    rows=[b for b in rows if .45<=b["coverage"]<=1+_EPS]
    rows.sort(key=lambda b:(not b["full"],-b["area"]))
    planes.sort(key=lambda p:-p["area"])
    truncated=len(rows)>_MAX_BANDS or len(planes)>_MAX_PLANES
    rows,planes=rows[:_MAX_BANDS],planes[:_MAX_PLANES]
    for i,b in enumerate(rows):
        b["id"]=i
    for i,p in enumerate(planes):
        p["id"]=i
    patterns=_patterns(rows)
    return dict(**mass,center=center,size=size,bbox=bbox,bbox_fast=fast,
                cylinders=rows,planes=planes,patterns=patterns,symmetry=sym,
                hints=_hints(len(solids),rows,planes,patterns,sym,spheres),
                nsolid=len(solids),nface=nface,skipped=skipped,truncated=truncated)
