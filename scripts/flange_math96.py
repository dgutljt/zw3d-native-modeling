"""Shared flange frame and through-hole checks in mm. No OCP dependency."""
import math
from assembly import require
from profile87_outline import EPS, loop
from freeform import _section


def _vector(p,size):
    return isinstance(p,(list,tuple)) and len(p)==size and all(
        type(x) in (float,int) and abs(x)<=100000 for x in p)


def basis(axis):
    """U is the projected world X (Y near the X axis), V is axis cross U."""
    require(_vector(axis,3),"回转轴方向需要三个有限分量")
    length = math.hypot(*axis)
    require(length>1.e-12,"回转轴方向不能为零")
    n = [x/length for x in axis]
    # Coordinate text uses 12 decimals. Avoid a basis flip on the 0.9 boundary.
    i = 0 if round(abs(n[0]),9)<=.9 else 1
    u = [int(i==j)-n[i]*x for j,x in enumerate(n)]
    width = math.hypot(*u)
    u = [x/width for x in u]
    v = [n[1]*u[2]-n[2]*u[1],n[2]*u[0]-n[0]*u[2],n[0]*u[1]-n[1]*u[0]]
    return u,v


def _range(edge):
    values = [edge.a.imag,edge.b.imag]
    if edge.center is not None:
        for k in (1j,-1j):
            p = edge.center+k*edge.r
            if edge.has(p):
                values.append(p.imag)
    return min(values),max(values)


def stations(rows,holes,*,edges=None):
    """Return (lower Z, upper Z, lower edge index, upper edge index), zero based.

    The complete radial band of every drill must cross exactly the same two
    planar end segments. Include interior radial extrema of circular sweeps.
    A caller may pass the already validated loop for these exact rows.
    """
    require(isinstance(rows,list) and 3<=len(rows)<=128,"回转剖面需要 3 至 128 个顶点")
    require(isinstance(holes,list) and 1<=len(holes)<=64,"请给出 1 至 64 个偏心通孔")
    if edges is None:
        edges = loop(_section(rows,True))
    require(len(edges)==len(rows) and rows[0][:2]!=rows[-1][:2],"首末顶点不能重合")
    ranges = [_range(e) for e in edges]
    common,previous = None,[]
    for number,h in enumerate(holes,1):
        require(isinstance(h,dict) and _vector(h.get("center"),2)
                and type(h.get("d")) in (float,int) and EPS<h["d"]<100000,
                f"通孔{number} 的孔心或孔径无效")
        center,r = h["center"],h["d"]/2
        rho = math.hypot(*center)
        lo,hi = rho-r,rho+r
        require(lo>EPS,f"通孔{number} 接触或跨越回转轴，中心孔应保留在母线中")
        for j,(point,radius) in enumerate(previous,1):
            require(math.dist(center,point)>r+radius+EPS,f"通孔{j} 与通孔{number} 相交或相切")
        previous.append((center,r))
        hits = [i for i,(a,b) in enumerate(ranges) if a<=hi+EPS and b>=lo-EPS]
        require(len(hits)==2 and all(
            edges[i].center is None and abs(edges[i].a.real-edges[i].b.real)<1.e-9
            and ranges[i][0]<lo-EPS and ranges[i][1]>hi+EPS for i in hits),
            f"通孔{number} 不能完整贯穿同一层端面，可能碰到外缘、内孔、台阶或圆弧")
        i,j = sorted(hits,key=lambda k:edges[k].a.real)
        pair = edges[i].a.real,edges[j].a.real,i,j
        require(pair[1]-pair[0]>EPS,"端面间距不足")
        require(common is None or pair==common,"偏心通孔需要共用同一对完整端面")
        common = pair
    return common
