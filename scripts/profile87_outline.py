"""Planar trim checks for the short-profile entry. Coordinates are local mm."""
import cmath
import math

from assembly import require
from freeform import _section


EPS = 1.e-6


def cross(a, b):
    return (a.conjugate()*b).imag


class Edge:
    """A finite line or a circular sweep chosen by the point on the arc."""
    def __init__(self, a, b, via=None):
        self.a, self.b, self.center = a, b, None
        v = b-a
        require(abs(v)>EPS, "轮廓有重合端点或过短边")
        self.unit = v/abs(v)
        if via is None:
            return
        u = via-a
        den = 2*cross(u,v)
        require(abs(den)>EPS*max(abs(u),abs(v)), "圆弧过点不能与端点重合或共线")
        c = a + 1j*(u*abs(v)**2-v*abs(u)**2)/den
        self.center, self.r = c, abs(c-a)
        self.start = cmath.phase(a-c)
        self.sign = 1 if den > 0 else -1
        self.span = self.offset(cmath.phase(b-c))
        require(0 < self.span < math.tau and self.r < 1.e8, "圆弧过平或整圆有歧义，请补充过点")

    def offset(self, angle):
        return ((angle-self.start)*self.sign) % math.tau

    def at(self, t):
        if t == 0:
            return self.a
        if t == 1:
            return self.b
        if self.center is None:
            return self.a+(self.b-self.a)*t
        return self.center+cmath.rect(self.r, self.start+self.sign*self.span*t)

    def has(self, p):
        if min(abs(p-self.a),abs(p-self.b)) < EPS:
            return True
        if self.center is None:
            s = (p-self.a)/self.unit
            return abs(s.imag) < EPS and 0 < s.real < abs(self.b-self.a)
        return (abs(abs(p-self.center)-self.r) < EPS and
                self.offset(cmath.phase(p-self.center)) <= self.span)

    def crossings(self, p):
        """Rightward ray, split at vertical extrema, count each shared vertex once."""
        y = p.imag
        if self.center is None:
            if (self.a.imag>y) == (self.b.imag>y):
                return 0
            return int(self.at((y-self.a.imag)/(self.b.imag-self.a.imag)).real > p.real)
        c = self.center
        stops = sorted([0, 1]+[s/self.span for s in (self.offset(math.pi/2),self.offset(-math.pi/2))
                                 if 0 < s < self.span])
        n = 0
        for a,b in zip(stops,stops[1:]):
            if (self.at(a).imag>y) != (self.at(b).imag>y):
                dx = math.sqrt(max(0.,self.r**2-(y-c.imag)**2))
                n += c.real+math.copysign(dx,self.at((a+b)/2).real-c.real) > p.real
        return n


def _candidates(s, t):
    """Intersections of supporting lines or circles before finite-edge clipping."""
    if s.center is not None and t.center is None:
        s,t = t,s
    if t.center is None:
        den = cross(s.unit,t.unit)
        if abs(den)<1.e-12:
            return (s.a,s.b,t.a,t.b)
        return (s.a + s.unit*cross(t.a-s.a,t.unit)/den,)
    if s.center is None:
        foot = s.a + s.unit*((t.center-s.a)/s.unit).real
        axis = s.unit
    else:
        d = abs(s.center-t.center)
        if d<EPS:
            return (s.a,s.b,t.a,t.b,s.at(.5),t.at(.5))
        u = (s.center-t.center)/d
        foot = t.center + u*((t.r**2-s.r**2+d*d)/(2*d))
        axis = 1j*u
    delta = t.r**2 - abs(foot-t.center)**2
    if delta < -EPS*max(t.r,1.):
        return ()
    h = math.sqrt(max(0.,delta))
    return foot-axis*h, foot+axis*h


def _hit(s, t, shared=()):
    return any(s.has(p) and t.has(p) and all(abs(p-q)>EPS for q in shared)
               for p in _candidates(s,t))


def loop(points):
    path = _section(points,False)
    edges = [Edge(complex(*a[:2]),complex(*b[:2]),complex(*a[2:]) if len(a)==4 else None)
             for a,b in zip(path,path[1:]+path[:1])]
    for j,t in enumerate(edges):
        for i,s in enumerate(edges[:j]):
            shared = [s.b] if j == i+1 else [s.a] if i==0 and j==len(edges)-1 else []
            require(not _hit(s,t,shared), f"轮廓第{i+1}、{j+1}边相交、相切或重叠")
    return edges


def _inside(p, edges):
    return sum(e.crossings(p) for e in edges)%2 == 1


def _bounds(edges):
    """Conservative broad phase. Include the entire supporting circle for arcs."""
    def corners(e):
        if e.center is None:
            return (e.a,e.b)
        delta = complex(e.r,e.r)
        return (e.center-delta,e.center+delta)
    pts = [p for e in edges for p in corners(e)]
    return (min(p.real for p in pts),min(p.imag for p in pts),
            max(p.real for p in pts),max(p.imag for p in pts))


def _separate(a,b):
    margin=4*EPS
    return (a[2]+margin<b[0] or b[2]+margin<a[0] or
            a[3]+margin<b[1] or b[3]+margin<a[1])


def validate(spec):
    """Repeated on resolved revisions so enlarged slots cannot leave the stock."""
    base,*features = spec["operations"]
    outer = loop(base["points"])
    cuts = []
    def check(inner):
        i = len(cuts)+1
        require(_inside(inner[0].a,outer) and not any(_hit(s,t) for s in inner for t in outer),
                f"第{i}处切口超出或接触轮廓边界")
        box = _bounds(inner)
        for j,(other,other_box) in enumerate(cuts,1):
            if _separate(box,other_box):
                continue
            require(not (_inside(inner[0].a,other) or _inside(other[0].a,inner)
                         or any(_hit(s,t) for s in inner for t in other)),
                    f"第{j}、{i}处切口相交、相切或包含")
        cuts.append((inner,box))
    for op in features:
        if op["kind"]=="plane_holes":
            if "counterbore" in op:
                from counterbore90 import cuts as bore_layers
                r = bore_layers(base,op)[1]["d"]/2
            else:
                r = op["d"]/2
            for xy in op["centers"]:
                c = complex(*xy)
                check([Edge(c+r,c-r,c+1j*r),Edge(c-r,c+r,c-1j*r)])
        else:
            check(loop(op["points"]))
