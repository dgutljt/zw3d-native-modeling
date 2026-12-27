"""Two-piece ZW3D housing. Convex hull of swept disks, a removable lid and common drill jig."""
import json
import math
from pathlib import Path
import shutil

import features
import profile_edges
from features import need, mm, keys
from assembly import digest
from pair import write

TAU=math.tau


def _segments(disks):
    """Support function of the hull is max(center dot normal + radius)."""
    angles=[0.]
    for i,(x,y,r) in enumerate(disks):
        for u,v,s in disks[:i]:
            d=math.hypot(x-u,y-v)
            if abs(s-r)<d:
                a=math.atan2(y-v,x-u)
                b=math.acos((s-r)/d)
                angles.extend([(a-b)%TAU,(a+b)%TAU])
    angles=sorted(set(round(v,13) for v in angles if v<TAU-1.e-11))
    winners=[]
    for a,b in zip(angles,angles[1:]+[TAU]):
        t=(a+b)/2
        winners.append(max(disks,key=lambda d:d[0]*math.cos(t)+d[1]*math.sin(t)+d[2]))
    arcs=[(a,d) for i,(a,d) in enumerate(zip(angles,winners)) if d!=winners[i-1]]
    return arcs or [(0.,winners[0])]


def _pt(d,a,offset):
    x,y,r=d
    return [x+(r+offset)*math.cos(a),y+(r+offset)*math.sin(a)]


def _outline(disks,offset,holes=0):
    """ZW3D three-point arcs, their exact enclosed area and optional pitch points."""
    path,edges=[],[]
    area=0.
    arcs=_segments(disks)
    for (a,d),(b,e) in zip(arcs,arcs[1:]+[(arcs[0][0]+TAU,arcs[0][1])]):
        x,y,r=d
        r+=offset
        p,q=_pt(d,a,offset),_pt(d,b,offset)
        area+=(r*r*(b-a)+x*(q[1]-p[1])-y*(q[0]-p[0]))/2
        need((b-a)*r>.01,"Short envelope arc. Adjust tip or boss diameter")
        n=math.ceil((b-a)/(math.pi/2))
        for j in range(n):
            t=a+(b-a)*j/n
            path.append(_pt(d,t,offset)+_pt(d,t+(b-a)/(2*n),offset))
        edges.append((r*(b-a),lambda f,d=d,a=a,b=b:_pt(d,a+f*(b-a),offset)))
        if d!=e:
            target=_pt(e,b,offset)
            area+=(q[0]*target[1]-q[1]*target[0])/2
            path.append(q)
            need(math.dist(q,target)>.01,"Degenerate common tangent")
            edges.append((math.dist(q,target),lambda f,q=q,t=target:[(1-f)*a+f*b for a,b in zip(q,t)]))
    pitch=[]
    length=sum(v for v,_ in edges)
    for i in range(holes):
        s=length*(i+.5)/holes
        for l,point in edges:
            if s<=l:
                pitch.append([round(v,6) for v in point(s/l)])
                break
            s-=l
    return path,area,pitch


def _ribs(i,disks,pads,w):
    """Choose free cardinal directions, allowing arbitrary XY shaft locations."""
    x,y,r=disks[i]
    R=pads[i]
    half=w*.40
    length=r+.50*w
    options=[]
    for dx,dy in [(0,1),(0,-1),(1,0),(-1,0)]:
        # Positive-area intersection with other pads or webs is inadmissible.
        def clearance(j):
            u,v,_=disks[j]
            lateral=max(0,abs((u-x)*dy-(v-y)*dx)-half)
            along=(u-x)*dx+(v-y)*dy
            return math.hypot(lateral,max(0,-along,along-length))-pads[j]
        score=min(clearance(j) for j in range(len(pads)) if j!=i)
        lo=[x+min(0,dx*length)-abs(dy)*half,y+min(0,dy*length)-abs(dx)*half]
        size=[abs(dx)*length+abs(dy)*2*half,abs(dy)*length+abs(dx)*2*half]
        if score>.2:
            options.append((score,lo,size))
    return sorted(options,reverse=True),2*half*length-half*math.sqrt(R*R-half*half)-R*R*math.asin(half/R)


def plan(spec):
    keys(spec,"name material depth_mm seat_mm wall_mm gap_mm axes","bolt_count bolt_mm dowel_mm")
    D,S,w,g=[mm(spec[k+"_mm"],True) for k in ("depth","seat","wall","gap")]
    need(2<=w and S>=w+2 and D>=2*w and g>=.5,"Use wall >=2, seat >=wall+2, depth >=2 walls, gap >=.5")
    n=spec.get("bolt_count",8)
    d=mm(spec.get("bolt_mm",6),True)
    dowel=mm(spec.get("dowel_mm",5),True)
    need(type(n) is int and 4<=n<=40 and d>=3 and 1<=dowel<=1.2*d,"Check flange hardware")
    axes=spec["axes"]
    need(isinstance(axes,list) and 2<=len(axes)<=10,"Use 2 to 10 shaft axes")
    disks,pads,bores=[],[],[]
    for a in axes:
        keys(a,"x_mm y_mm bore_mm tip_mm")
        x,y=mm(a["x_mm"]),mm(a["y_mm"])
        b,t=mm(a["bore_mm"],True),mm(a["tip_mm"],True)
        pad=b/2+w
        need(round(b,3)==b and b>=3,"Seat diameters are >=3 mm at 0.001 mm resolution")
        for (u,v,_),other in zip(disks,pads):
            need(math.hypot(x-u,y-v)>other+pad+.2,"Bearing seat bosses overlap")
        disks.append((x,y,max(t/2,pad)+g))
        pads.append(pad)
        bores.append(b)
    flange=3*d
    cavity,A,_=_outline(disks,0)
    outside,B,_=_outline(disks,w)
    lip,F,_=_outline(disks,w+flange)
    _,_,pitch=_outline(disks,w+flange/2,n+2)
    need(len(pitch)==n+2 and min(math.dist(p,q) for i,p in enumerate(pitch) for q in pitch[:i])>2*d,
         "Insufficient bolt pitch")
    dowels=[pitch.pop((n+2)//2),pitch.pop(0)]
    ribs=[]
    rib_area=0.
    for i in range(len(disks)):
        opts,area=_ribs(i,disks,pads,w)
        for _,lo,size in opts:
            if all(any(lo[k]+size[k]+.2<p[k] or p[k]+s[k]+.2<lo[k] for k in (0,1)) for p,s in ribs):
                ribs.append((lo,size))
                rib_area+=area
                break
        else:
            raise ValueError("No free direction for a seat rib. Adjust shaft layout")
    rib_h=.65*(S-w)
    def piece(body):
        ops=[]
        for (x,y,_),r in zip(disks,pads):
            ops.append(dict(kind="cylinder",base=[x,y,D+w-.5 if body else -S],d=2*r,length=S-w+.5))
        for lo,size in ribs:
            ops.append(dict(kind="box",min=lo+[D+w-.5 if body else -w-rib_h],size=size+[rib_h+.5]))
        for i,((x,y,_),b) in enumerate(zip(disks,bores)):
            op=dict(kind="bore",base=[x,y,D-1 if body else -S-1],d=b,length=S+2,variable="Seat"+str(i+1))
            if not i:
                op["trial_d"]=round(b+.2,3)
            ops.append(op)
        pilot=d*1.1 if body else d
        for x,y in pitch+dowels:
            ops.append(dict(kind="hole",base=[x,y,-1 if body else -w-1],d=pilot if [x,y] in pitch else dowel,length=w+2))
        volume=w*F+(D*(B-A) if body else 0)+rib_area*rib_h
        volume+=math.pi*(sum(r*r for r in pads)*(S-w)-sum(b*b for b in bores)*S/4-(pilot**2*n+2*dowel**2)*w/4)
        trial=volume-math.pi*((bores[0]+.2)**2-bores[0]**2)*S/4
        p=features.plan(dict(name=spec["name"]+("_Body" if body else "_Lid"),material=spec["material"],
                             operations=ops,expected=dict(volume_mm3=volume,trial_volume_mm3=trial)))
        profiles=[(lip,-w,w,False)] if not body else [(outside,0,D+w,False),(lip,0,w,False),(cavity,-1,D+1,True)]
        p["steps"]=[dict(kind=6,cut=cut,args=[z,h],points=pts,variable="") for pts,z,h,cut in profiles]+p["steps"]
        for j,step in enumerate(p["steps"]):
            step["source_index"]=j
        return p
    return dict(kind="axial_split_housing",body=piece(True),cover=piece(False),bolt_xy_mm=pitch,dowel_xy_mm=dowels,
                cavity_envelope_xyr_mm=disks,cavity_area_mm2=A,flange_area_mm2=F,seat_bores_mm=bores,
                seat_z_mm=[[-S,0],[D,D+S]],bolt_z_mm=[-w,w],bolt_d_mm=d,dowel_d_mm=dowel,assembly_origin_mm=[0,0,0])


def prepare(src,run):
    spec=json.loads(Path(src).read_text("utf-8-sig"))
    info=plan(spec)
    run.mkdir(parents=True,exist_ok=False)
    write(run/"input.json",spec)
    return info


def step_check(info,role,path):
    body=role=="body"
    expected=[]
    for z in info["seat_z_mm"][int(body)]:
        expected.extend((x,y,z,d/2) for (x,y,_),d in zip(info["cavity_envelope_xyr_mm"],info["seat_bores_mm"]))
    for z in (0,info["bolt_z_mm"][int(body)]):
        expected.extend((x,y,z,info["bolt_d_mm"]*(.55 if body else .5)) for x,y in info["bolt_xy_mm"])
        expected.extend((x,y,z,info["dowel_d_mm"]/2) for x,y in info["dowel_xy_mm"])
    return profile_edges.verify(path,expected)


def pipeline(info,run,sdk,compile_only):
    import native
    pack=run/"pack"
    pack.mkdir()
    result={}
    for role in ("body","cover"):
        p=info[role]
        job=run/role
        (job/"pack").mkdir(parents=True)
        (job/"trial").mkdir()
        write(job/"plan.json",p)
        rows=sdk(job,"features",features.header(p,native.literal),compile_only)
        if compile_only:
            continue
        result[role]=features.verify(p,job,rows)
        result[role]["step"]=step_check(info,role,job/"pack"/(p["name"]+".stp"))
        write(job/"verified.json",result[role])
        for ext in (".Z3PRT",".stp"):
            src=job/"pack"/(p["name"]+ext)
            shutil.copyfile(src,pack/src.name)
            need(digest(src)==digest(pack/src.name),"Part copy mismatch")
    if not compile_only:
        result["total_volume_mm3"]=sum(r["nominal"]["volume_mm3"] for r in result.values())
        result["bolt_xy_mm"]=info["bolt_xy_mm"]
        result["dowel_xy_mm"]=info["dowel_xy_mm"]
        return result
