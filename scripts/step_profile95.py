"""One exact, constant-thickness plate from an in-memory OCP shape in mm.

The cap wires and *every* side strip must agree by topology, translations
and surface type. Measurements only bound rounding after this structural check.
"""
import math

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.GC import GC_MakeArcOfCircle
from OCP.GProp import GProp_GProps
from OCP.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Vec
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED, TopAbs_WIRE
from OCP.TopTools import TopTools_IndexedMapOfShape
from OCP.TopoDS import TopoDS

from step_axis94 import (_single, _volume, _items, _need, _kind, _dot, _cross,
                         _mul, _sub, _unit, _EPS, _ANGLE)


def _parallel(a,b):
    return math.hypot(*_cross(a,b))<_ANGLE


def _candidates(faces):
    planes,cylinders = [],[]
    for face in faces:
        surf = BRepAdaptor_Surface(face)
        tag = _kind(surf)
        _need(tag in ("Plane","Cylinder"),"只接受平面和圆柱面，发现 "+tag)
        ax = getattr(surf,tag)().Axis()
        d = ax.Direction().Coord()
        if max(d,key=lambda x:round(abs(x),12))<0:
            d = _mul(d,-1)
        if tag=="Plane":
            planes.append((face,d,ax.Location().Coord()))
        else:
            cylinders.append(d)
    options,seen = [],[]
    for _,n,_ in planes:
        if any(_parallel(n,v) for v in seen):
            continue
        seen.append(n)
        if not all(_parallel(n,v) for v in cylinders):
            continue
        caps = [(_dot(p,n),f) for f,v,p in planes if _parallel(n,v)]
        if len(caps)!=2 or any(abs(_dot(n,v))>_ANGLE and not _parallel(n,v) for _,v,_ in planes):
            continue
        (lo,base),(hi,top) = sorted(caps,key=lambda t:t[0])
        if hi-lo>_EPS:
            options.append((hi-lo,n,lo,base,top))
    _need(options,"找不到一对完整等截面端面，可能有盲孔、局部凹陷、台阶或斜壁")
    # When several directions are geometrically equivalent, prefer thin stock,
    # then the axis closest to world Z, Y, X. Report the ambiguity to the caller.
    return sorted(options,key=lambda a:(round(a[0],6),tuple(-abs(x) for x in reversed(a[1])),a[1]))


class _Frame:
    def __init__(self,n,lo):
        self.n = n
        self.origin = _mul(n,lo)
        ref = (1.,0.,0.) if abs(n[0])<=.9 else (0.,1.,0.)
        self.u = _unit(_sub(ref,_mul(n,_dot(ref,n))))
        self.v = _cross(n,self.u)

    def uv(self,p,h):
        vector = _sub(p.Coord(),self.origin)
        _need(abs(_dot(vector,self.n)-h)<_EPS,"边不在目标端面上")
        return _dot(vector,self.u),_dot(vector,self.v)

    def section(self,edge,h):
        """Five stations preserve a major arc and allow splitting a two-edge loop."""
        _need(not BRep_Tool.Degenerated_s(edge),"端面存在退化边")
        c = BRepAdaptor_Curve(edge)
        tag = _kind(c)
        _need(tag in ("Line","Circle"),"端面只支持直线和圆弧，发现 "+tag)
        a,b = c.FirstParameter(),c.LastParameter()
        circle = None
        if tag=="Circle":
            obj = c.Circle()
            _need(_parallel(self.n,obj.Axis().Direction().Coord()),"圆弧不平行于端面")
            circle = (self.uv(obj.Location(),h),obj.Radius(),b-a)
        if edge.Orientation()==TopAbs_REVERSED:
            a,b = b,a
        return [self.uv(c.Value(a+(b-a)*i/4),h) for i in range(5)],circle


def _check_sides(faces,base,top,frame,height):
    # Only rectangular plane strips and complete cylindrical strips qualify.
    # The indexed maps compare real shared edges, not proximity or entity names.
    caps = []
    for face in (base,top):
        index = TopTools_IndexedMapOfShape()
        for edge in _items(face,TopAbs_EDGE):
            _need(not index.Contains(edge),"端面边重复")
            index.Add(edge)
        caps.append(index)
    bottom,upper = caps
    _need(bottom.Extent()==upper.Extent()==len(faces)-2,"上下边或侧面数量不符，可能有附加特征")
    used,other = set(),set()
    for face in faces:
        if face.IsSame(base) or face.IsSame(top):
            continue
        down,up,rails = [],[],[]
        for raw in _items(face,TopAbs_EDGE):
            e = TopoDS.Edge_s(raw)
            (down if bottom.Contains(e) else up if upper.Contains(e) else rails).append(e)
        _need(len(down)==len(up)==1 and len(rails)==2,"侧面并非从底面完整贯穿至顶面的单段直壁")
        i,j = bottom.FindIndex(down[0]),upper.FindIndex(up[0])
        _need(i not in used and j not in other,"侧面重复使用端面边")
        used.add(i)
        other.add(j)
        p,c = frame.section(down[0],0.)
        q,d = frame.section(up[0],height)
        curved = _kind(BRepAdaptor_Surface(face))=="Cylinder"
        _need((c is not None)==(d is not None)==curved,"端面弧线与侧壁类型不一致")
        if curved:
            _need(math.dist(c[0],d[0])<_EPS and abs(c[1]-d[1])<_EPS
                  and abs(c[2]-d[2])<_ANGLE,"上下端面圆弧中心、半径或弧长不一致")
        _need(any(all(math.dist(a,b)<_EPS for a,b in zip(p,r)) for r in (q,q[::-1])),
              "相对的端面边不能沿法向平移重合")
        ends = [p[0],p[-1]]
        for e in rails:
            rail = BRepAdaptor_Curve(e)
            _need(_kind(rail)=="Line" and _parallel(rail.Line().Direction().Coord(),frame.n),
                  "侧面含非直线或非轴向边")
            a,b = sorted((rail.Value(rail.FirstParameter()),rail.Value(rail.LastParameter())),
                         key=lambda x:_dot(x.Coord(),frame.n))
            start,end = frame.uv(a,0.),frame.uv(b,height)
            nearest = min(ends,key=lambda v:math.dist(start,v))
            _need(math.dist(start,nearest)<_EPS and math.dist(start,end)<_EPS,"侧边没有按端点贯穿板厚")
            ends.remove(nearest)


def _rounded(value,digits):
    number = round(value,digits) or 0.
    _need(abs(number)<100000 and abs(value-number)<=_EPS,
          f"尺寸超界或不能用 {digits} 位小数保留，请保留原件")
    return number


def _point(p):
    return [_rounded(t,6) for t in p]


def _loop(wire,face,frame,outer):
    walk = BRepTools_WireExplorer(wire,face)
    segments = []
    while walk.More():
        segments.append(frame.section(walk.Current(),0.))
        walk.Next()
    _need(segments and len(segments)==sum(1 for _ in _items(wire,TopAbs_EDGE)),"轮廓遍历不完整")
    _need(all(math.dist(a[0][-1],b[0][0])<_EPS for a,b in zip(segments,segments[1:]+segments[:1])),
          "端面轮廓没有连续闭合")
    circle = segments[0][1]
    if circle and all(c and math.dist(c[0],circle[0])<_EPS and abs(c[1]-circle[1])<_EPS
                      for _,c in segments) and abs(math.fsum(c[2] for _,c in segments)-math.tau)<_ANGLE:
        center,r,_ = circle
        if not outer:
            d = _rounded(2*r,3)
            _need(d>0,"孔径精度不足")
            return dict(center=_point(center),d=d)
        # Use four true arcs, never a polygonal approximation to a circular blank.
        # A 3:4:5 unit vector avoids irrational 45-degree sample coordinates.
        def point(x,y):
            return _point((center[0]+r*x,center[1]+r*y))
        rows = [point(x,y)+point(.8*x-.6*y,.6*x+.8*y)
                for x,y in ((1,0),(0,1),(-1,0),(0,-1))]
    else:
        rows = []
        split = len(segments)==2
        for pts,c in segments:
            if c and split:
                rows.extend([_point(pts[0])+_point(pts[1]),_point(pts[2])+_point(pts[3])])
                split = False
            else:
                rows.append(_point(pts[0])+(_point(pts[2]) if c else []))
    _need(3<=len(rows)<=128 and len({tuple(p[:2]) for p in rows})==len(rows),
          "每个轮廓需要 3 至 128 个不同顶点，不能因取整丢失边")
    from profile87_outline import loop, cross
    edges = loop(rows)
    # Use CCW loops throughout; holes are reversed only when building the face.
    area2 = math.fsum(cross(e.a,e.b)+(e.sign*e.r**2*(e.span-math.sin(e.span))
                       if e.center is not None else 0.) for e in edges)
    if area2<0:
        rows = [rows[k][:2]+rows[k-1][2:] for k in reversed(range(len(rows)))]
    start = min(range(len(rows)),key=lambda i:rows[i][:2][::-1])
    return rows[start:]+rows[:start]


def _wire(rows):
    def point(p):
        return gp_Pnt(p[0],p[1],0.)
    wire = BRepBuilderAPI_MakeWire()
    for a,b in zip(rows,rows[1:]+rows[:1]):
        p,q = point(a),point(b)
        if len(a)==4:
            arc = GC_MakeArcOfCircle(p,point(a[2:]),q)
            _need(arc.IsDone(),"取整后圆弧无法还原")
            edge = BRepBuilderAPI_MakeEdge(arc.Value())
        else:
            edge = BRepBuilderAPI_MakeEdge(p,q)
        wire.Add(edge.Edge())
    return wire.Wire()


def _rebuild(outer,holes,windows,t):
    # Work in local UV; the frame is orthonormal so volume is unchanged.
    face = BRepBuilderAPI_MakeFace(_wire(outer),True)
    for rows in windows:
        face.Add(TopoDS.Wire_s(_wire(rows).Reversed()))
    for hole in holes:
        x,y = hole["center"]
        circle = gp_Circ(gp_Ax2(gp_Pnt(x,y,0),gp_Dir(0,0,1)),hole["d"]/2)
        wire = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(circle).Edge()).Wire()
        face.Add(TopoDS.Wire_s(wire.Reversed()))
    plate = BRepPrimAPI_MakePrism(face.Face(),gp_Vec(0,0,t)).Shape()
    _need(BRepCheck_Analyzer(plate).IsValid(),"取整后无法重建完整板件")
    return _volume(plate)


def extract(shape):
    """Return local coordinates, source frame, ambiguity count and volume checks."""
    try:
        solid,edges,vertices = _single(shape)
        faces = [TopoDS.Face_s(f) for f in _items(solid,TopAbs_FACE)]
        options = []
        failure = "没有完整等截面方向"
        for h,n,lo,base,top in _candidates(faces):
            frame = _Frame(n,lo)
            try:
                _check_sides(faces,base,top,frame,h)
            except ValueError as exc:
                failure = str(exc)
                continue
            options.append((h,base,frame))
        if not options:
            raise ValueError(failure)
        h,base,frame = options[0]
        _need(all(abs(x)<=100000 for x in frame.origin),"工作平面原点超出支持范围")
        thickness = _rounded(h,3)
        _need(thickness>0,"板厚精度不足")
        boundary = BRepTools.OuterWire_s(base)
        outer,holes,windows = None,[],[]
        for raw in _items(base,TopAbs_WIRE):
            wire = TopoDS.Wire_s(raw)
            outside = wire.IsSame(boundary)
            profile = _loop(wire,base,frame,outside)
            if outside:
                outer = profile
            elif isinstance(profile,dict):
                holes.append(profile)
            else:
                windows.append(profile)
        _need(outer and len(windows)+len(holes)<=64,"需要单外轮廓，孔窗合计不超过 64 处")
        holes.sort(key=lambda p:(*p["center"][::-1],p["d"]))
        windows.sort(key=lambda rows:rows[0][:2][::-1])
        from profile87_outline import validate
        cuts = [dict(kind="plane_extrude",points=rows) for rows in windows]
        cuts.extend(dict(kind="plane_holes",centers=[h["center"]],d=h["d"]) for h in holes)
        validate(dict(operations=[dict(points=outer),*cuts]))
        volume = _volume(solid)
        rebuilt = _rebuild(outer,holes,windows,thickness)
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(solid,props,1.e-7)
        limit = min(2*_EPS*props.Mass()+5.e-10*volume,1.e-5*volume)
        delta = rebuilt-volume
        _need(abs(delta)<=limit,f"板件重建体积差 {delta:.6g} mm³ 超过 {limit:.6g} mm³")
        return dict(origin=list(frame.origin),normal=list(frame.n),u=list(frame.u),v=list(frame.v),
                    thickness=thickness,outer=outer,holes=holes,windows=windows,candidates=len(options),
                    faces=len(faces),loose_edges=edges,loose_vertices=vertices,volume_mm3=volume,
                    rebuilt_mm3=rebuilt,delta_mm3=delta,tolerance_mm3=limit)
    except ValueError:
        raise
    except Exception as exc:
        if isinstance(exc,(ArithmeticError,RuntimeError)) or type(exc).__module__.startswith("OCP."):
            raise ValueError("无法安全读取或重建等截面板件，请保留原件") from exc
        raise
