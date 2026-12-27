"""Read-only feature hints and explicit, recipe-level changes to concentric hole arrays."""
from collections import Counter
import math
from assembly import require


def circle(centers):
    if len(centers)<3:return None
    n=len(centers)
    x,y=[math.fsum(vals)/n for vals in zip(*centers)]
    radii=[math.hypot(u-x,v-y) for u,v in centers]
    if min(radii)<1e-6 or max(radii)-min(radii)>1e-5:return None
    angles=sorted(math.degrees(math.atan2(v-y,u-x))%360 for u,v in centers)
    pitch=360/n
    if any(abs(b-a-pitch)>1e-5 for a,b in zip(angles,angles[1:])):return None
    phase=angles[0]%pitch
    return (x,y),2*radii[0],0. if pitch-phase<1e-5 else phase


def _groups(ops):
    groups={}
    for i,op in enumerate(ops):
        if op["kind"]!="hole_group":continue
        key=tuple(sorted((round(x,6),round(y,6)) for x,y in op["centers"]))
        groups.setdefault(key,[]).append(i)
    return groups


def holes(ops):
    notes=[]
    for pts,idx in _groups(ops).items():
        desc=f"{len(pts)}×"+"/".join(f"Ø{ops[i]['d']:g}" for i in idx)
        ring=circle(pts)
        if ring:
            (x,y),d,a=ring
            desc+=f" PCD{d:g} 起角{a:g}°"
            if math.hypot(x,y)>1e-5:desc+=f" 圆心({x:g},{y:g})"
        elif len(pts)==2 and math.hypot(pts[0][0]+pts[1][0],pts[0][1]+pts[1][1])<1e-7:
            desc+=f" 对置，中心距{math.dist(*pts):g}"
        notes.append(desc)
    return notes


def describe(ops):
    """Classify structures only where the input conveys the relevant geometry."""
    notes=[]
    types=Counter(op["kind"] for op in ops)
    if ops and ops[0]["kind"]=="revolve":
        pts=ops[0]["points"]
        pairs=list(zip(pts,pts[1:]+pts[:1]))
        winding=math.fsum(a[0]*b[1]-a[1]*b[0] for a,b in pairs)
        bands=[(a[1],min(a[0],b[0]),max(a[0],b[0]),(b[0]-a[0])*winding<0)
               for a,b in pairs if len(a)==2 and a[1]==b[1] and a[1]>0 and a[0]!=b[0]]
        for label,ext in (("法兰候选",True),("内腔候选",False)):
            same=[v for v in bands if v[3]==ext]
            if not same:continue
            r,lo,hi,_=max(same,key=lambda v:(v[0],v[2]-v[1]))
            if ext and len({u[0] for u in same})==1:label="外圆"
            notes.append(f"{label} Ø{2*r:g}，Z{lo:g}～{hi:g}")
    for op in ops:
        if op["kind"]=="bore":notes.append(f"驱动孔 {op['variable']} Ø{op['d']:g}")
    for k,label in [("rib","筋"),("plane_extrude","定向拉伸"),("plane_holes","定向孔组"),
                    ("edge_fillet","倒圆"),("edge_chamfer","倒角"),("thread_mark","螺纹标记")]:
        if types[k]:notes.append(f"{label}×{types[k]}")
    return notes


def resize(ops,pcd,count,diam,new_count):
    """Retain the original phase and update only coincident layers of one unambiguous pattern."""
    require(count!=new_count and 3<=new_count<=160,"请给出不同的孔数，范围 3 至 160")
    groups=[]
    for pts,idx in _groups(ops).items():
        if len(pts)!=count or not any(abs(ops[i]["d"]-diam)<1e-6 for i in idx):continue
        ring=circle(pts)
        if ring and abs(ring[1]-pcd)<=1e-5:groups.append((idx,ring))
    require(len(groups)==1,"孔组未唯一命中，请核对分度圆、孔数和孔径")
    indices,((x,y),d,ang)=groups[0]
    require(max(ops[i]["d"] for i in indices)<d*math.sin(math.pi/new_count)-1e-6,
            "新孔距不足，孔或沉孔会相交")
    pts=[[round(x+d/2*math.cos(math.radians(ang+360*j/new_count)),9),
          round(y+d/2*math.sin(math.radians(ang+360*j/new_count)),9)] for j in range(new_count)]
    return [dict(op,centers=pts) if i in indices else op for i,op in enumerate(ops)]
