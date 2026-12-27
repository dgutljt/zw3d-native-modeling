"""Recover full, parallel through holes on a single pair of turned lands.

Only in-memory OCP geometry is used. No STEP I/O, no pattern inference.
"""
import math

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepGProp import BRepGProp
from OCP.BRepTools import BRepTools, BRepTools_ReShape
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_FORWARD, TopAbs_REVERSED, TopAbs_WIRE
from OCP.TopTools import TopTools_IndexedMapOfShape
from OCP.TopoDS import TopoDS

import step_axis94 as turned
from step_axis94 import _items, _kind, _need, _dot, _sub, _EPS, _ANGLE
from flange_math96 import basis, stations


def _orientation(face,geom):
    ori = face.Orientation()
    _need(ori in (TopAbs_FORWARD,TopAbs_REVERSED),"孔壁或端面朝向不明确")
    return -1 if (ori==TopAbs_REVERSED)==geom.Direct() else 1


def _ring(wire):
    edges = list(_items(wire,TopAbs_EDGE))
    _need(len(edges)==1,"端面轮廓不是完整单圆，可能有开槽、切口或分段边")
    edge = TopoDS.Edge_s(edges[0])
    _need(not BRep_Tool.Degenerated_s(edge),"端面含退化边")
    curve = BRepAdaptor_Curve(edge)
    _need(_kind(curve)=="Circle" and abs(curve.LastParameter()-curve.FirstParameter()-math.tau)<_ANGLE,
          "端面孔口或外缘不是完整圆边")
    return edge,curve.Circle()


def _openings(faces,direction):
    """A bore may be removed only if both rims are independent interior wires."""
    frame,index,openings = None,TopTools_IndexedMapOfShape(),{}
    for number,face in enumerate(faces):
        surface = BRepAdaptor_Surface(face)
        if _kind(surface)!="Plane":
            continue
        outer = BRepTools.OuterWire_s(face)
        _,rim = _ring(outer)
        if frame is None:
            frame = turned._Frame(rim.Axis(),direction)
        frame.parallel(rim.Axis())
        _need(frame.zr(rim.Location())[1]<_EPS,
              "端面外圆不同轴，可能有盲孔、沉孔或偏心凸台")
        plane = surface.Plane()
        frame.parallel(plane.Axis())
        sense = _dot(frame.d,plane.Axis().Direction().Coord())*_orientation(face,plane)
        for wire in _items(face,TopAbs_WIRE):
            if wire.IsSame(outer):
                continue
            edge,ring = _ring(wire)
            frame.parallel(ring.Axis())
            if frame.zr(ring.Location())[1]<_EPS:
                continue  # A coaxial bore stays in the generating meridian.
            key = index.Add(edge)
            _need(key not in openings,"同一孔口连接多个端面")
            openings[key] = number,wire,sense,ring
    _need(frame and openings,"未找到可独立提取的偏心通孔，中心孔请保留在回转剖面")
    return frame,index,openings


def _bore(face,surface,frame,index,openings):
    cylinder = surface.Cylinder()
    frame.parallel(cylinder.Axis())
    _,radial = frame.local(cylinder.Location())
    if math.hypot(*radial)<_EPS:
        return None
    _need(_orientation(face,cylinder)<0 and
          abs(surface.LastUParameter()-surface.FirstUParameter()-math.tau)<_ANGLE,
          "偏心圆柱不是完整内孔，可能存在凸台、交孔或破边")
    radius = cylinder.Radius()
    rims,seams = [],[]
    for raw in _items(face,TopAbs_EDGE):
        edge = TopoDS.Edge_s(raw)
        _need(not BRep_Tool.Degenerated_s(edge),"孔壁存在退化边")
        if BRep_Tool.IsClosed_s(edge,face):
            seams.append(edge)
            continue
        key = index.FindIndex(edge)
        _need(key in openings,"圆柱孔必须贯穿两端完整平面，不接受盲孔、沉孔或倒角孔")
        number,wire,sense,ring = openings.pop(key)
        z,v = frame.local(ring.Location())
        _need(math.dist(v,radial)<_EPS and abs(radius-ring.Radius())<_EPS,"孔壁与孔口不一致")
        rims.append((z,number,wire,sense))
    _need(len(rims)==2 and len(seams)==2 and seams[0].IsSame(seams[1]),
          "孔壁缺少两条完整圆边或唯一缝线")
    low,high = sorted(rims,key=lambda row:row[0])
    _need(low[0]+_EPS<high[0] and low[3]<0<high[3] and low[1]!=high[1],
          "通孔须在相背的两个端面开口")
    line = BRepAdaptor_Curve(seams[0])
    _need(_kind(line)=="Line","孔壁缝线必须为轴向直线")
    frame.parallel(line.Line().Position())
    ends = sorted(frame.local(line.Value(t)) for t in (line.FirstParameter(),line.LastParameter()))
    for (z,v),station in zip(ends,(low,high)):
        _need(abs(z-station[0])<_EPS and abs(math.dist(v,radial)-radius)<_EPS,
              "孔壁缝线未贯穿两端")
    return low,high,radius,cylinder.Location().Coord()


def _remove(solid,faces,direction):
    frame,index,openings = _openings(faces,direction)
    change = BRepTools_ReShape()
    caps,bores = None,[]
    for face in faces:
        surface = BRepAdaptor_Surface(face)
        if _kind(surface)!="Cylinder":
            continue
        bore = _bore(face,surface,frame,index,openings)
        if bore is None:
            continue
        low,high,radius,point = bore
        pair = low[1],high[1]
        _need(caps is None or caps==pair,"偏心孔没有共用同一对端面")
        caps = pair
        bores.append((point,radius,low[0],high[0]))
        # Remove exactly one bore wall and its two inner trim loops. Do not
        # extend, heal, replace or simplify any other face.
        change.Remove(face)
        change.Remove(low[2])
        change.Remove(high[2])
    _need(bores and not openings,"部分偏心孔口未匹配到完整的平行圆柱壁")
    base = turned.extract(change.Apply(solid),direction=frame.d)
    _need(len(faces)==base["faces"]+len(bores) and math.dist(frame.o,base["origin"])<_EPS
          and math.dist(frame.d,base["axis"])<_ANGLE,"去孔后的面数或空间轴线不一致")
    return base,bores


def _six(value):
    x = round(value,6) or 0.
    _need(abs(x)<100000,"孔心或直径超出支持范围")
    return x


def extract(shape,*,direction=None):
    """Extend step_axis94.extract with explicitly positioned holes in mm.

    The world centre on a station Z is origin + Z*axis + x*u + y*v.
    Diameters use six decimals. start_index and end_index are zero-based
    start vertices of the respective end segments in rows. Volumes describe
    the drilled part; base_volume_mm3 describes the filled blank.
    """
    try:
        solid,edges,vertices = turned._single(shape)
        faces = [TopoDS.Face_s(f) for f in _items(solid,TopAbs_FACE)]
        base,bores = _remove(solid,faces,direction)
        u,v = basis(base["axis"])
        holes = []
        for point,r,_,_ in bores:
            delta = _sub(point,base["origin"])
            xy = [_six(_dot(delta,a)) for a in (u,v)]
            d = _six(2*r)
            holes.append(dict(center=xy,d=d))
        holes.sort(key=lambda h:(*h["center"][::-1],h["d"]))
        start,end,i,j = stations(base["rows"],holes)
        _need(all(abs(start-a)<=_EPS and abs(end-b)<=_EPS for _,_,a,b in bores),
              "母线端边与孔口轴向位置不一致")

        volume = turned._volume(solid)
        blank = base["volume_mm3"]
        removed = math.fsum(math.pi*r*r*(b-a) for _,r,a,b in bores)
        _need(abs(blank-removed-volume)<=1.e-8*blank,"去孔前后的体积与完整圆柱孔不符")
        # stations() proves disjoint, complete drill cylinders in the rounded meridian.
        rebuilt = base["rebuilt_mm3"]-math.pi*(end-start)*math.fsum((h["d"]/2)**2 for h in holes)
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(solid,props,1.e-7)
        limit = min(2*_EPS*props.Mass()+5.e-10*volume,1.e-5*volume)
        diff = rebuilt-volume
        _need(abs(diff)<=limit,f"带孔件重建体积差 {diff:.6g} mm³ 超过 {limit:.6g} mm³")
        return dict(base,holes=holes,u=u,v=v,start=start,end=end,start_index=i,end_index=j,
                    faces=len(faces),loose_edges=edges,loose_vertices=vertices,base_volume_mm3=blank,
                    volume_mm3=volume,rebuilt_mm3=rebuilt,delta_mm3=diff,tolerance_mm3=limit)
    except ValueError:
        raise
    except Exception as exc:
        if isinstance(exc,(ArithmeticError,RuntimeError)) or type(exc).__module__.startswith("OCP."):
            raise ValueError("无法可靠核对回转件与贯穿孔，请保留原件") from exc
        raise
