"""One-sided flat recesses in a proved prismatic plate. In-memory OCP only.

The local normal points from the intact base towards the openings. Depth
is measured from the machined top. There is no fallback to a through cut.
"""
import math
from collections import defaultdict

from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepGProp import BRepGProp
from OCP.BRepTools import BRepTools, BRepTools_ReShape
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_FORWARD, TopAbs_REVERSED, TopAbs_WIRE
from OCP.TopTools import TopTools_IndexedMapOfShape
from OCP.TopoDS import TopoDS

import step_profile95 as plate
from step_axis94 import _single, _volume, _kind, _items, _need, _dot, _mul, _ANGLE, _EPS


def _faces(solid):
    return [TopoDS.Face_s(f) for f in _items(solid,TopAbs_FACE)]


def _inner(face):
    outer = BRepTools.OuterWire_s(face)
    return [TopoDS.Wire_s(w) for w in _items(face,TopAbs_WIRE) if not w.IsSame(outer)]


def _area(shape):
    props = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape,props,1.e-8)
    value = props.Mass()
    _need(math.isfinite(value) and value>0,"无法核对平底面积")
    return value


def _levels(faces):
    """Interior floors must all face the same opening side, even on a tilted plate."""
    planes,cylinders = [],[]
    for face in faces:
        surface = BRepAdaptor_Surface(face)
        tag = _kind(surface)
        if tag=="Cylinder":
            cylinders.append(surface.Cylinder().Axis().Direction().Coord())
            continue
        _need(tag=="Plane","仅支持直壁和平底，发现 "+tag)
        plane = surface.Plane()
        n = plane.Axis().Direction().Coord()
        _need(face.Orientation() in (TopAbs_FORWARD,TopAbs_REVERSED),"端面方向不明确")
        if (face.Orientation()==TopAbs_REVERSED)==plane.Direct():
            n = _mul(n,-1)
        planes.append((face,n,plane.Location().Coord()))
    seen,options = [],[]
    for _,axis,_ in planes:
        if any(plate._parallel(axis,k) for k in seen):
            continue
        seen.append(axis)
        if not all(plate._parallel(axis,k) for k in cylinders):
            continue
        layers = [(f,n,p) for f,n,p in planes if plate._parallel(axis,n)]
        if len(layers)<3 or any(abs(_dot(axis,n))>_ANGLE and not plate._parallel(axis,n)
                                for _,n,_ in planes):
            continue
        # With unique end faces and one-sided floors there is one negative face.
        if sum(_dot(axis,n)>0 for _,n,_ in layers)==1:
            axis = _mul(axis,-1)
        stack = sorted(((_dot(axis,p),_dot(axis,n),f) for f,n,p in layers),key=lambda x:x[0])
        if stack[0][1]>=0 or not all(s>0 for _,s,_ in stack[1:]):
            continue
        lo,_,base = stack[0]
        hi,_,top = stack[-1]
        if stack[1][0]-lo<=_EPS or hi-stack[-2][0]<=_EPS:
            continue
        options.append((axis,lo,hi,base,top,[(z,f) for z,_,f in stack[1:-1]]))
    _need(len(options)==1,"需要唯一的单侧开口和完整平底，不接受双面、斜壁或分层外形")
    return options[0]


class _Strips:
    """Match each floor loop to a unique cap opening through shared edge identity."""
    def __init__(self,faces,base,top,floors):
        self.index = TopTools_IndexedMapOfShape()
        self.walls = defaultdict(list)
        self.rims = {}
        self.consumed = TopTools_IndexedMapOfShape()
        self.patch = BRepTools_ReShape()
        ends = [base,top]+[f for _,f in floors]
        for face in faces:
            if not any(face.IsSame(f) for f in ends):
                for edge in _items(face,TopAbs_EDGE):
                    self.walls[self.index.Add(edge)].append(face)
        for cap in (base,top):
            for wire in _inner(cap):
                for edge in _items(wire,TopAbs_EDGE):
                    key = self.index.Add(edge)
                    _need(key not in self.rims,"孔口边界不唯一")
                    self.rims[key] = (cap,wire)

    def remove(self,part):
        _need(not self.consumed.Contains(part),"多个孔腔共享底面或侧壁")
        self.consumed.Add(part)
        self.patch.Remove(part)

    def match(self,wire,cap,normal,lo,hi,up):
        walls,mate = [],None
        for edge in _items(wire,TopAbs_EDGE):
            adjacent = self.walls[self.index.FindIndex(edge)]
            _need(len(adjacent)==1,"平底轮廓没有唯一的邻接侧壁")
            wall = adjacent[0]
            rims = [self.rims[k] for e in _items(wall,TopAbs_EDGE)
                    if (k:=self.index.FindIndex(e)) in self.rims]
            _need(len(rims)==1 and rims[0][0].IsSame(cap),"孔腔穿破边缘、叠层或未完整连至指定端面")
            current = rims[0][1]
            _need(mate is None or mate.IsSame(current),"平底连接了多个开口")
            mate = current
            walls.append(wall)
        _need(mate is not None,"未找到对应开口")
        lower,upper = (wire,mate) if up else (mate,wire)
        # _check_sides accepts edge containers. Use the two boundary wires,
        # not the other unrelated openings in their respective plane faces.
        plate._check_sides([lower,upper,*walls],lower,upper,plate._Frame(normal,lo),hi-lo)
        for wall in walls:
            self.remove(wall)
        self.remove(mate)


def _circle(wire):
    # Called only after _loop has proved a full circle (possibly split).
    edge = TopoDS.Edge_s(next(_items(wire,TopAbs_EDGE)))
    return BRepAdaptor_Curve(edge).Circle()


def _recesses(solid,faces,n,lo,hi,base,top,floors):
    strips = _Strips(faces,base,top,floors)
    seats,blind,pockets = [],[],[]
    removed = 0.
    for z,face in floors:
        outer = BRepTools.OuterWire_s(face)
        inner = _inner(face)
        _need(len(inner)<=1,"孔腔平底含多个内环")
        strips.match(outer,top,n,z,hi,True)
        frame = plate._Frame(n,z)
        profile = plate._loop(outer,face,frame,False)
        depth = plate._rounded(hi-z,3)
        _need(0<depth<plate._rounded(hi-lo,3),"小数精度不足以保留平底或剩余板厚")
        removed += _area(face)*(hi-z)
        if inner:
            strips.match(inner[0],base,n,lo,z,False)
            pilot = plate._loop(inner[0],face,frame,False)
            _need(isinstance(profile,dict) and isinstance(pilot,dict)
                  and profile["center"]==pilot["center"] and profile["d"]>pilot["d"],
                  "平底内环必须是同心且直径更小的圆形通孔")
            bore = _circle(inner[0])
            _need(bore.Location().Distance(_circle(outer).Location())<_EPS,"沉孔与通孔不共轴")
            seats.append(dict(pilot,counterbore=dict(d=profile["d"],depth=depth)))
            removed += math.pi*bore.Radius()**2*(hi-lo)
        elif isinstance(profile,dict):
            blind.append(dict(profile,depth=depth))
        else:
            pockets.append(dict(points=profile,depth=depth))
        strips.remove(face)
    patched = strips.patch.Apply(solid)
    # Verify every surviving face and cut with the ordinary uniform-profile importer.
    stock = plate.extract(patched)
    _need(stock["faces"]+strips.consumed.Extent()-len(floors)-len(seats)==len(faces),
          "还原板件时出现额外面变化")
    return stock,patched,seats,blind,pockets,removed


def _orient(stock,patched,n,lo,hi):
    if stock["normal"]==list(n):
        return
    # The machined face, not the global axis sign, determines the local frame.
    # A box can also have a thinner valid extrusion direction than this one.
    faces = _faces(patched)
    for _,d,_,base,top in plate._candidates(faces):
        if plate._parallel(n,d):
            if _dot(n,d)<0:
                base,top = top,base
            break
    else:
        raise ValueError("还原板件的方向与加工面不一致")
    frame = plate._Frame(n,lo)
    _need(all(abs(x)<=100000 for x in frame.origin),"工作平面原点超出支持范围")
    plate._check_sides(faces,base,top,frame,hi-lo)
    outer = plate._loop(BRepTools.OuterWire_s(base),base,frame,True)
    holes,windows = [],[]
    for wire in _inner(base):
        data = plate._loop(wire,base,frame,False)
        (holes if isinstance(data,dict) else windows).append(data)
    t = plate._rounded(hi-lo,3)
    _need(t>0,"板厚精度不足")
    stock.update(origin=list(frame.origin),u=list(frame.u),v=list(frame.v),normal=list(n),
                 outer=outer,holes=holes,windows=windows,thickness=t,
                 rebuilt_mm3=plate._rebuild(outer,holes,windows,t))


def _checked(stock,seats,blind,pockets):
    from profile87_outline import validate
    outer,holes,windows = stock["outer"],stock["holes"],stock["windows"]
    holes.extend(seats)
    _need(len(holes)+len(windows)+len(blind)+len(pockets)<=64,"孔、通窗和浅腔合计最多 64 处")
    planes = windows+[p["points"] for p in pockets]
    cuts = [dict(kind="plane_extrude",points=loop) for loop in planes]
    cuts.extend(dict(kind="plane_holes",centers=[h["center"]],d=h.get("counterbore",h)["d"])
                for h in holes+blind)
    validate(dict(operations=[dict(points=outer),*cuts]))
    for group in (holes,blind):
        group.sort(key=lambda b:(*b["center"][::-1],b["d"]))
    windows.sort(key=lambda p:p[0][:2][::-1])
    pockets.sort(key=lambda p:p["points"][0][:2][::-1])
    amount = 0.
    for h in seats:
        cb = h["counterbore"]
        amount += math.pi/4*(h["d"]**2*(stock["thickness"]-cb["depth"])+cb["d"]**2*cb["depth"])
    amount += math.fsum(math.pi/4*h["d"]**2*h["depth"] for h in blind)
    amount += math.fsum(_area(BRepBuilderAPI_MakeFace(plate._wire(p["points"]),True).Face())*p["depth"]
                        for p in pockets)
    return stock["rebuilt_mm3"]-amount


def extract(shape):
    """Return profile95 fields plus holes[].counterbore, blind_holes and pockets."""
    try:
        solid,edges,vertices = _single(shape)
        faces = _faces(solid)
        n,lo,hi,base,top,floors = _levels(faces)
        stock,patched,seats,blind,pockets,removed = _recesses(solid,faces,n,lo,hi,base,top,floors)
        _orient(stock,patched,n,lo,hi)
        volume = _volume(solid)
        rebuilt = _checked(stock,seats,blind,pockets)
        limit = min(2*_EPS*_area(solid)+5.e-10*volume,1.e-5*volume)
        _need(abs(stock["volume_mm3"]-removed-volume)<=limit,"填补量与实际平底及通孔体积不一致")
        diff = rebuilt-volume
        _need(abs(diff)<=limit,f"还原沉孔或凹腔后体积差 {diff:.6g} mm³ 超过 {limit:.6g} mm³")
        return dict(stock,pockets=pockets,blind_holes=blind,faces=len(faces),candidates=1,
                    loose_edges=edges,loose_vertices=vertices,volume_mm3=volume,rebuilt_mm3=rebuilt,
                    delta_mm3=diff,tolerance_mm3=limit)
    except ValueError:
        raise
    except Exception as exc:
        if isinstance(exc,(ArithmeticError,RuntimeError)) or type(exc).__module__.startswith("OCP."):
            raise ValueError("无法安全核对平底孔腔，请保留原件") from exc
        raise
