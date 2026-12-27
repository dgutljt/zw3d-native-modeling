"""Pattern expansion in millimetres. One master definition, no hard-coded parts."""
import copy
import math
from features import keys, need, mm, vector


def _transform(op,delta,flip=None,at=0):
    op=copy.deepcopy(op)
    kind=op["kind"]
    def loc(x,direction=False):
        a=vector(x)
        if flip is not None:
            a[flip]=(0 if direction else 2*at)-a[flip]
        return a if direction else [z+t for z,t in zip(a,delta)]
    if kind in ("hole","cylinder"):
        op["base"]=loc(op["base"])
        if "axis" in op:op["axis"]=loc(op["axis"],True)
    elif kind in ("plane_extrude","plane_holes"):
        op["origin"]=loc(op["origin"])
        for k in ("normal","x_axis"):op[k]=loc(op[k],True)
        field="centers" if kind=="plane_holes" else "points"
        if flip is not None:
            # Reflections reverse handedness. Reverse local Y, including arc via points.
            op[field]=[[x if not i%2 else -mm(x) for i,x in enumerate(p)] for p in op[field]]
    elif kind in ("box","pocket","keyway"):
        op["min"]=loc(op["min"])
        if flip is not None:op["min"][flip]-=vector(op["size"])[flip]
    elif kind in ("hole_group","extrude","rib"):
        def xy(pair):return loc([*vector(pair,2),0])[:2]
        if kind=="rib":
            for k in ("start","end"):op[k]=xy(op[k])
        elif kind=="hole_group":
            op["centers"]=[xy(v) for v in op["centers"]]
        else:
            need(all(len(v) in (2,4) for v in op["points"]),"轮廓点应有两项或四项")
            op["points"]=[xy(v[:2])+(xy(v[2:]) if len(v)==4 else []) for v in op["points"]]
        op["z"]=mm(op["z"])+delta[2]
    else:
        raise ValueError("此工序不能直接阵列或镜像 "+str(kind))
    return op


def expand(ops):
    result=[]
    for op in ops:
        need(isinstance(op,dict),"每个工序须为对象")
        kind=op.get("kind")
        if kind not in ("mirror","linear_pattern"):
            result.append(op)
            continue
        seeds=op.get("operations")
        need(isinstance(seeds,list) and seeds and all(isinstance(s,dict) and "kind" in s for s in seeds),
             "请指定待复用的工序数组")
        if kind=="mirror":
            keys(op,"kind operations axis","at")
            need(op["axis"] in ("x","y"),"镜像面用 x 或 y 表示法向")
            idx=int(op["axis"]=="y")
            at=mm(op.get("at",0))
            result.extend(seeds)
            result.extend(_transform(s,[0,0,0],idx,at) for s in seeds)
        else:
            keys(op,"kind operations count delta")
            n=op["count"]
            v=vector(op["delta"])
            need(type(n) is int and 2<=n<=512 and math.hypot(*v)>1e-6,"阵列数量 2 至 512，步距非零")
            need(len(seeds)*n<=8192,"阵列过大")
            for j in range(n):
                result.extend(_transform(s,[j*x for x in v]) for s in seeds)
        need(len(result)<=8192,"展开后的工序过多")
    return result


def rib(op,append):
    """Closed, drafted web with optional tangent shoulder/top radii and round ends."""
    from spatial import expand as on_plane
    keys(op,"kind start end z height width","draft_deg root tip round_ends")
    a,b=[vector(op[k],2) for k in ("start","end")]
    L=math.dist(a,b)
    z,h,w=mm(op["z"]),mm(op["height"]),mm(op["width"],True)
    r,t,angle=[mm(op.get(k,0)) for k in ("root","tip","draft_deg")]
    caps=op.get("round_ends",True)
    need(L>1e-4 and abs(h)>1e-4 and 0<=angle<80 and min(r,t)>=0 and (r+t)*(1-math.sin(math.radians(angle)))<abs(h) and t<w/2
         and type(caps) is bool,"检查筋长、高、顶宽、圆角与斜度")
    sign=1 if h>0 else -1
    u,v=(b[0]-a[0])/L,(b[1]-a[1])/L
    H=abs(h)
    theta=math.radians(angle)
    co,si=math.cos(theta),math.sin(theta)
    root=w/2+H*math.tan(theta)+r*(1-si)/co
    top=w/2-t*(1-si)/co
    ar=math.pi/4-theta/2
    P=[[root,0]]
    if r:
        P[0].extend([root-r*math.sin(ar),r-r*math.cos(ar)])
        P.append([root-r*co,r-r*si])
    if t:
        P.append([top+t*co,H-t+t*si,top+t*math.sin(ar),H-t+t*math.cos(ar)])
    P.append([top,H])
    # Reversing a path transfers each arc to the preceding reflected vertex.
    other=[]
    for j in range(len(P)-1,-1,-1):
        item=[-P[j][0],P[j][1]]
        if j and len(P[j-1])==4:item.extend([-P[j-1][2],P[j-1][3]])
        other.append(item)
    common=dict(kind="plane_extrude",origin=[*a,z],normal=[u,v,0],x_axis=[-v*sign,u*sign,0],
                points=P+other,length=L)
    on_plane(common,append)
    if caps:
        for at in (a,b):
            append(13,[*at,z,sign],False,[[0,0],*P,[0,H]])
