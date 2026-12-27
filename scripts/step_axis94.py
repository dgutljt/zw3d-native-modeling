"""Recover one complete meridian from a validated OCP solid in mm.

extract() consumes an in-memory shape. Returned rows use local (Z, radius),
with an optional arc through-point attached to the starting vertex. The
rotational axis in source coordinates is origin + Z * axis. No file I/O.
"""
from collections import defaultdict
import math

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
from OCP.GC import GC_MakeArcOfCircle
from OCP.GeomConvert import GeomConvert_BSplineSurfaceToBezierSurface
from OCP.GProp import GProp_GProps
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt
from OCP.TopAbs import (TopAbs_COMPOUND, TopAbs_EDGE, TopAbs_FACE, TopAbs_SHELL,
                        TopAbs_SOLID, TopAbs_VERTEX, TopAbs_WIRE)
from OCP.TopExp import TopExp_Explorer
from OCP.TopTools import TopTools_IndexedMapOfShape
from OCP.TopoDS import TopoDS, TopoDS_Iterator, TopoDS_Shape


_EPS = 1.e-6
_ANGLE = 1.e-8


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _items(shape, kind):
    it = TopExp_Explorer(shape,kind)
    while it.More():
        yield it.Current()
        it.Next()


def _single(shape):
    """Allow separately exported construction lines and points, and report them."""
    _need(isinstance(shape,TopoDS_Shape) and not shape.IsNull(),"请给出已读取的非空 OCP 形状")
    solids = []
    edges = vertices = 0
    stack = [shape]
    while stack:
        s = stack.pop()
        kind = s.ShapeType()
        if kind==TopAbs_COMPOUND:
            it = TopoDS_Iterator(s)
            while it.More():
                stack.append(it.Value())
                it.Next()
        elif kind==TopAbs_SOLID:
            solids.append(s)
        elif kind==TopAbs_VERTEX:
            vertices += 1
        elif kind in (TopAbs_WIRE,TopAbs_EDGE):
            edges += sum(1 for _ in _items(s,TopAbs_EDGE))
        else:
            raise ValueError("含独立面、壳或复合实体，请先导出单个完整实体")
    _need(len(solids)==1,f"找到 {len(solids)} 个实体，请先指定单个回转零件")
    solid = solids[0]
    _need(sum(1 for _ in _items(solid,TopAbs_SHELL))==1,"实体含额外壳或封闭内腔")
    _need(1<=sum(1 for _ in _items(solid,TopAbs_FACE))<=128,"仅支持至多 128 面的单实体")
    _need(BRepCheck_Analyzer(solid).IsValid(),"源实体拓扑或几何无效")
    return solid,edges,vertices


def _kind(adaptor):
    return adaptor.GetType().name.removeprefix("GeomAbs_")


def _dot(a,b):
    return math.fsum(x*y for x,y in zip(a,b))


def _cross(a,b):
    return a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]


def _add(a,b):
    return tuple(x+y for x,y in zip(a,b))


def _sub(a,b):
    return tuple(x-y for x,y in zip(a,b))


def _mul(v,k):
    return tuple(x*k for x in v)


def _unit(v):
    length = math.hypot(*v)
    _need(length>1.e-12 and math.isfinite(length),"轴向或子午面方向不明确")
    return _mul(v,1/length)


def _surface_axis(surface):
    tag = _kind(surface)
    if tag in ("Cylinder","Cone","Torus"):
        return getattr(surface,tag)().Axis()
    if tag=="SurfaceOfRevolution":
        return surface.AxeOfRevolution()
    return None


def _axis(faces):
    for face in faces:
        ax = _surface_axis(BRepAdaptor_Surface(face))
        if ax is not None:
            return ax
    # A cap or a rational fillet may have no cylindrical land.
    for face in faces:
        for edge in _items(face,TopAbs_EDGE):
            e = TopoDS.Edge_s(edge)
            if not BRep_Tool.Degenerated_s(e) and not BRep_Tool.IsClosed_s(e,face):
                curve = BRepAdaptor_Curve(e)
                if _kind(curve)=="Circle":
                    return curve.Circle().Axis()
    raise ValueError("没有可核对的回转轴或圆形端边")


class _Frame:
    def __init__(self,ax,direction):
        d,p = ax.Direction().Coord(),ax.Location().Coord()
        if direction is None:
            reverse = max(d,key=lambda x:round(abs(x),12))<0
        else:
            _need(isinstance(direction,(list,tuple)) and len(direction)==3 and
                  all(type(t) in (int,float) and math.isfinite(t) for t in direction),
                  "轴正向需要三个有限分量")
            v = _unit(direction)
            _need(math.hypot(*_cross(d,v))<_ANGLE,"指定方向与零件回转轴不平行")
            reverse = _dot(d,v)<0
        self.d = _mul(d,-1) if reverse else d
        self.o = _sub(p,_mul(d,_dot(p,d)))
        self.x = _unit(_cross(d,(0,0,1) if abs(d[2])<.8 else (0,1,0)))

    def local(self,p):
        v = _sub(p.Coord(),self.o)
        z = _dot(v,self.d)
        return z,_sub(v,_mul(self.d,z))

    def zr(self,p):
        z,r = self.local(p)
        return z,math.hypot(*r)

    def world(self,p):
        return gp_Pnt(*_add(self.o,_add(_mul(self.d,p[0]),_mul(self.x,p[1]))))

    def parallel(self,ax):
        _need(math.hypot(*_cross(self.d,ax.Direction().Coord()))<_ANGLE,
              "发现非轴向端面或不同方向的轴线，可能有缺口、键槽或横孔")

    def aligned(self,ax):
        self.parallel(ax)
        _need(self.zr(ax.Location())[1]<_EPS,"存在偏心孔或不同轴的曲面、圆边")


def _arc_controls(a,b):
    # Positive weights for one circular rational quadratic Bezier span.
    w = math.sqrt(max(0.,(1+_dot(a,b))/2))
    _need(w>1.e-7,"样条圆弧跨距过大，无法确认圆弧")
    return _mul(_add(a,b),1/(2*w*w)),w


def _tensor(frame,surf,curve):
    """Certify the full control net, not just the seam or a sampled section.

    Each span must be the rational tensor product of one circular meridian
    and a circular angular span. Check every pole, weight and the full sweep.
    """
    b = surf.BSpline()
    _need(b.UDegree()==b.VDegree()==2 and b.IsUPeriodic()!=b.IsVPeriodic()
          and b.NbUPoles()*b.NbVPoles()<=512,"样条面无法确认为整周圆弧回转")
    box = surf.FirstUParameter(),surf.LastUParameter(),surf.FirstVParameter(),surf.LastVParameter()
    _need(math.dist(box,b.Bounds())<_ANGLE,"回转样条面存在局部裁剪")
    if b.IsUPeriodic():
        b = b.Copy()
        b.ExchangeUV()
    parts = GeomConvert_BSplineSurfaceToBezierSurface(b)
    _need(parts.NbUPatches()==1 and 3<=parts.NbVPatches()<=64,"不支持多段母线或非整周的样条面")
    lo,hi = curve.FirstParameter(),curve.LastParameter()
    _need(0<hi-lo<math.pi,"样条母线必须为单段短圆弧")
    a,d = (frame.zr(curve.Value(t)) for t in (lo,hi))
    n = _unit(frame.local(curve.Value(lo))[1])
    circle = curve.Circle()
    zc,vc = frame.local(circle.Location())
    center = zc,_dot(vc,n)
    _need(math.dist(vc,_mul(n,center[1]))<_EPS,"圆弧圆心不在子午面")
    control,wu = _arc_controls(_unit(_sub(a,center)),_unit(_sub(d,center)))
    control = _add(center,_mul(control,circle.Radius()))
    total = 0.
    prior = None
    for k in range(1,parts.NbVPatches()+1):
        patch = parts.Patch(1,k)
        start,end = (_unit(frame.local(patch.Pole(1,j))[1]) for j in (1,3))
        mid,wv = _arc_controls(start,end)
        angle = math.atan2(_dot(_cross(start,end),frame.d),_dot(start,end))
        _need(prior is None or math.dist(start,prior)<_ANGLE and angle*total>0,
              "样条面周向曲段不连续或折返")
        total += angle
        prior = end
        forward = math.dist(frame.zr(patch.Pole(1,1)),a)<_EPS
        profile = (a,control,d) if forward else (d,control,a)
        for i,(z,r) in enumerate(profile,1):
            for j,vec in enumerate((start,mid,end),1):
                zv,v = frame.local(patch.Pole(i,j))
                w = patch.Weight(i,j)/patch.Weight(1,1)
                expected = (wu if i==2 else 1)*(wv if j==2 else 1)
                _need(abs(z-zv)<_EPS and math.dist(v,_mul(vec,r))<_EPS
                      and abs(w-expected)<1.e-9,"样条控制网含非回转变化，不能简化为圆弧")
    _need(abs(abs(total)-math.tau)<_ANGLE,"样条面未回转整周")


def _segment(frame,face,number,index):
    """Each face yields one segment; shared rim identity supplies adjacency."""
    surf = BRepAdaptor_Surface(face)
    tag = _kind(surf)
    ax = _surface_axis(surf)
    if ax is not None:
        frame.aligned(ax)
    elif tag=="Plane":
        frame.parallel(surf.Plane().Axis())
    elif tag=="Sphere":
        _need(frame.zr(surf.Sphere().Location())[1]<_EPS,"球面中心偏离回转轴")
    else:
        _need(tag=="BSplineSurface","无法确认整周回转的曲面 "+tag)
    rims,seams = [],[]
    for raw in _items(face,TopAbs_EDGE):
        edge = TopoDS.Edge_s(raw)
        if BRep_Tool.Degenerated_s(edge):
            _need(tag in ("Cone","Sphere"),"不支持非锥尖或球极的退化边")
            vertex = next(_items(edge,TopAbs_VERTEX),None)
            _need(vertex is not None,"轴上端点缺失")
            z,r = frame.zr(BRep_Tool.Pnt_s(TopoDS.Vertex_s(vertex)))
            _need(r<_EPS,"退化边偏离回转轴")
            rims.append((-number,(z,0.)))
        elif BRep_Tool.IsClosed_s(edge,face):
            seams.append(edge)
        else:
            c = BRepAdaptor_Curve(edge)
            _need(_kind(c)=="Circle" and abs(c.LastParameter()-c.FirstParameter()-math.tau)<_ANGLE,
                  "存在非整圆边界，可能有开槽、横孔、局部切口或分段面")
            frame.aligned(c.Circle().Axis())
            rims.append((index.Add(edge),(frame.zr(c.Circle().Location())[0],c.Circle().Radius())))
    if tag=="Plane":
        _need(not seams and len(rims) in (1,2),"端面必须为整圆或单个圆环")
        if len(rims)==1:
            rims.append((-number,(rims[0][1][0],0.)))
        _need(abs(rims[0][1][0]-rims[1][1][0])<_EPS,"端面轴向位置不一致")
        return rims,None
    _need(len(rims)==2 and len(seams)==2 and seams[0].IsSame(seams[1]),
          "需要两条完整端边和一条重复的回转缝线")
    curve = BRepAdaptor_Curve(seams[0])
    k = _kind(curve)
    if tag=="SurfaceOfRevolution":
        expected = _kind(surf.BasisCurve())
    else:
        expected = "Line" if tag in ("Cylinder","Cone") else "Circle"
    _need(k in ("Line","Circle") and k==expected,"回转母线必须是可核对的直线或圆弧")
    lo,hi = curve.FirstParameter(),curve.LastParameter()
    mid = (lo+hi)/2
    a,b = (frame.zr(curve.Value(t)) for t in (lo,hi))
    if math.dist(a,rims[0][1])>math.dist(a,rims[1][1]):
        rims.reverse()
    _need(math.dist(a,rims[0][1])<_EPS and math.dist(b,rims[1][1])<_EPS,"母线端点与圆边不一致")
    normal = _unit(frame.local(curve.Value(mid))[1])
    for t in (lo,hi):
        v = frame.local(curve.Value(t))[1]
        _need(math.dist(v,_mul(normal,math.hypot(*v)))<_EPS,"缝线偏离轴向半剖面")
    if tag=="BSplineSurface":
        _tensor(frame,surf,curve)
    return rims,frame.zr(curve.Value(mid)) if k=="Circle" else None


def _rows(frame,faces):
    index = TopTools_IndexedMapOfShape()
    graph,points = defaultdict(dict),{}
    def connect(a,b,via=None):
        _need(a!=b and b not in graph[a],"剖面边重复或只有两段")
        graph[a][b] = graph[b][a] = via
    for i,face in enumerate(faces,1):
        ends,via = _segment(frame,face,i,index)
        for node,p in ends:
            points[node] = p
        connect(ends[0][0],ends[1][0],via)
    poles = [i for i in graph if i<0]
    if poles:
        _need(len(poles)==2,"轴线与截面有多处分离的接触区")
        connect(*poles)
    _need(3<=len(graph)<=128 and all(len(g)==2 for g in graph.values()),
          "剖面需为 3 至 128 个顶点的单个闭环")
    # Tie-break at the precision actually exported, even after a rigid placement.
    stations = {i:tuple(round(x,6) for x in p) for i,p in points.items()}
    current = start = min(graph,key=stations.get)
    prior = None
    rows,seen = [],set()
    while current not in seen:
        seen.add(current)
        nxt = max((j for j in graph[current] if j!=prior),key=lambda j:stations[j][::-1])
        row = (*points[current],*(graph[current][nxt] or ()))
        _need(all(math.isfinite(x) and abs(x)<100000 for x in row),"剖面坐标超出支持范围，请先平移原件")
        values = [round(x,6) or 0. for x in row]
        _need((current<0 or values[1]>0) and (len(values)==2 or values[3]>0)
              and max(map(abs,values))<100000,"六位小数会丢失径向细节或超出范围")
        rows.append(values)
        prior,current = current,nxt
    _need(current==start and len(rows)==len(graph),"实体包含分离的剖面")
    _need(len({tuple(row[:2]) for row in rows})==len(rows),"六位小数会合并不同的顶点")
    return rows


def _revolve(frame,rows):
    wire = BRepBuilderAPI_MakeWire()
    for a,b in zip(rows,rows[1:]+rows[:1]):
        p,q = frame.world(a),frame.world(b)
        _need(p.Distance(q)>_EPS,"六位小数下出现过短边")
        if len(a)==4:
            via = frame.world(a[2:])
            arc = GC_MakeArcOfCircle(p,via,q)
            _need(arc.IsDone(),"六位小数下无法保留圆弧")
            edge = BRepBuilderAPI_MakeEdge(arc.Value())
        else:
            edge = BRepBuilderAPI_MakeEdge(p,q)
        wire.Add(edge.Edge())
    face = BRepBuilderAPI_MakeFace(wire.Wire(),True).Face()
    axis = gp_Ax1(gp_Pnt(*frame.o),gp_Dir(*frame.d))
    shape = BRepPrimAPI_MakeRevol(face,axis,False).Shape()
    _need(shape.ShapeType()==TopAbs_SOLID and BRepCheck_Analyzer(shape).IsValid(),
          "六位小数下重转得到的实体无效")
    return shape


def _volume(solid):
    props = GProp_GProps()
    err = BRepGProp.VolumePropertiesGK_s(solid,props,1.e-10,True,True)
    mass = props.Mass()
    _need(0<=err<=1.e-7 and math.isfinite(mass) and mass>0,"无法取得可靠的实体体积")
    return mass


def extract(shape,*,direction=None):
    """Return JSON-safe mm geometry. Optional direction selects the sign of the source axis.

    Separate construction edges/vertices are counted, never used for inference.
    Only one valid solid with complete circular trims and proved line/arc seams
    is eligible. Any unsupported topology or excessive rounding loss raises ValueError.
    """
    try:
        solid,edges,vertices = _single(shape)
        faces = [TopoDS.Face_s(f) for f in _items(solid,TopAbs_FACE)]
        frame = _Frame(_axis(faces),direction)
        rows = _rows(frame,faces)
        volume = _volume(solid)
        measured = _volume(_revolve(frame,rows))
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(solid,props,1.e-7)
        area = props.Mass()
        _need(math.isfinite(area) and area>0,"无法核对原件表面积")
        # Bound six-decimal rounding by a two-grid surface displacement budget,
        # capped at 10 ppm of volume so thin sections cannot silently disappear.
        limit = min(2*_EPS*area+5.e-10*volume,1.e-5*volume)
        delta = measured-volume
        _need(abs(delta)<=limit,f"六位剖面重转体积差 {delta:.6g} mm³ 超过 {limit:.6g} mm³，请保留原件")
        return dict(rows=rows,axis=list(frame.d),origin=list(frame.o),faces=len(faces),
                    arcs=sum(len(r)==4 for r in rows),loose_edges=edges,loose_vertices=vertices,
                    volume_mm3=volume,rebuilt_mm3=measured,delta_mm3=delta,tolerance_mm3=limit)
    except ValueError:
        raise
    except Exception as exc:
        if isinstance(exc,(ArithmeticError,RuntimeError)) or type(exc).__module__.startswith("OCP."):
            raise ValueError("无法可靠提取、闭合或重转该实体，请保留原件") from exc
        raise
