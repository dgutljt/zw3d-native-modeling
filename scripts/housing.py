"""Open-top housing for parallel shafts. Dimensions in mm; shafts along +Z."""
from pathlib import Path
import json
import math
import features
from features import keys, mm, need


def plan(spec):
    keys(spec, "name material length_mm depth_mm height_mm wall_mm floor_radius_mm "
               "flange foot boss_length_mm rib seats")
    def sizes(row,*names):
        return [mm(row[name+"_mm"],True) for name in names]

    L,D,H,t,r,p=sizes(spec,"length","depth","height","wall","floor_radius","boss_length")
    keys(spec["rib"],"thickness_mm depth_mm")
    u,v=sizes(spec["rib"],"thickness","depth")
    need(v<p,"Ribs must finish below the boss face")
    def plate(k):
        row=spec[k]
        keys(row,"thickness_mm projection_mm hole_mm per_row")
        h,s,d=sizes(row,"thickness","projection","hole")
        n=row["per_row"]
        need(type(n) is int and 2<=n<=16,"Use 2..16 mounting holes per row")
        need(d<s and d<L/n,"Plate drilling crosses the shell, edge or adjacent hole")
        return h,s,d,n

    f,fl,d1,n1=plate("flange")
    b,bt,d2,n2=plate("foot")
    need(v<=bt,"The feet must support the full rib depth")
    need(2*t<D and 2*(r+t)<L and b+f+r<H,"No room for the rounded sump")
    seats=spec["seats"]
    need(isinstance(seats,list) and 1<=len(seats)<=8,"Use 1..8 parallel shafts")
    dims=[]
    for i,row in enumerate(seats,1):
        keys(row,"x_mm y_mm bore_mm boss_mm")
        x,y,d,e=sizes(row,"x","y","bore","boss")
        R=e/2
        need(round(d,3)==d and d+(.2 if i==1 else 0)<e,
             "Check seat precision (0.001 mm) and wall after the first-bore edit")
        need(t+R<x<L-t-R and b+r+R<y<H-f-R,"Keep seat envelopes inside the clear shell opening")
        need(u<e,"Rib too wide for the boss")
        for X,Y,_,E in dims:
            need(math.hypot(X-x,Y-y)>R+E/2,"Boss envelopes touch")
            need(abs(x-X)>max(R,E/2)+u/2,"A vertical rib may reach another bearing boss")
        dims.append((x,y,d,e))

    operations=[]
    ledger=[]
    targets=[]
    def add(op,tag,delta):
        operations.append(op)
        ledger.append(dict(operation=tag,delta_mm3=delta))

    # Overlap adjacent features to avoid tolerant face-only unions.
    a=min(t,b,f,1.)/2
    def box(x,y,z,dx,dy,dz,tag,extra):
        add(dict(kind="box",min=[x,y,z],size=[dx,dy,dz]),tag,extra)

    box(0,b-a,0,L,H-b-f+2*a,D,"shell",L*D*(H-b-f+2*a))
    box(-bt,0,-bt,L+2*bt,b,D+2*bt,"foot",b*(L+2*bt)*(D+2*bt)-L*D*a)
    box(-fl,H-f,-fl,L+2*fl,f,D+2*fl,"flange",f*(L+2*fl)*(D+2*fl)-L*D*a)
    cavity=((L-2*t)*(H-b)-2*r*r*(1-math.pi/4))*(D-2*t)
    add(dict(kind="pocket",min=[t,b,t],size=[L-2*t,H-b+r+1,D-2*t],radius=r),
        "open_sump",-cavity)
    for i,(x,y,d,e) in enumerate(dims,1):
        R=e/2
        for side,z in (("front",-p),("rear",D-a)):
            add(dict(kind="cylinder",base=[x,y,z],d=e,length=p+a),
                f"boss_{i}_{side}",math.pi*R*R*p)
        h=u/2
        # Subtract the circular portion already present inside the boss.
        strip=h*math.sqrt(R*R-h*h)+R*R*math.asin(h/R)
        for side,z in (("front",-v),("rear",D-a)):
            box(x-h,b-a,z,u,y-b+a,v+a,f"rib_{i}_{side}",(u*(y-b)-strip)*v)
        shaft=f"Seat{i}"
        op=dict(kind="bore",base=[x,y,-p-1],d=d,length=D+2*p+2,variable=shaft)
        if i==1:
            op["trial_d"]=round(d+.2,3)
        add(op,shaft,-math.pi*(d/2)**2*2*(p+t))
        for side,z in (("front",-p),("rear",D-t)):
            targets.append(dict(name=shaft+"_"+side,axis="Z",center_mm=[x,y],diameter_mm=d,
                                variable=shaft,extent_mm=[z,z+p+t]))

    for tag,y,q,s,d,n in (("flange",H-f,f,fl,d1,n1),("foot",0,b,bt,d2,n2)):
        for side,z in (("front",-s/2),("rear",D+s/2)):
            for i in range(n):
                x=(i+.5)*L/n
                name=f"{tag}_{side}_{i+1}"
                for sx,sy,_,e in dims:
                    if tag=="foot":
                        need(math.hypot(max(abs(x-sx)-u/2,0),max(s/2-v,0))>d/2,
                             f"{name} crosses a rib. Adjust foot projection or hole count")
                    else:
                        need(sy+e/2 < y-a,"Leave room for the flange drill breakthrough")
                add(dict(kind="hole",base=[x,y-a,z],d=d,length=q+2*a,axis=[0,1,0]),
                    name,-math.pi*(d/2)**2*q)
                targets.append(dict(name=name,axis="Y",center_mm=[x,z],diameter_mm=d,
                                    extent_mm=[y,y+q]))

    volume=math.fsum(o["delta_mm3"] for o in ledger)
    d=dims[0][2]
    trial_removed=math.pi*((d+.2)**2-d*d)/4*2*(t+p)
    over=max(fl,bt)
    lead=max(over,p)
    expected=dict(volume_mm3=volume,trial_volume_mm3=volume-trial_removed,
                  bounds_mm=[-over,0,-lead,L+over,H,D+lead])
    info=features.plan(dict(name=spec["name"],material=spec["material"],
                            operations=operations,expected=expected))
    info.update(ledger=ledger,inspection=targets,cavity_mm3=cavity,shaft_count=len(dims),
                trial_removed_mm3=trial_removed,seat_length_mm=t+p,axis="Z",
                center_distances_mm=[math.hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip(dims,dims[1:])])
    return info


def prepare(src,run):
    spec=json.loads(Path(src).read_text("utf-8-sig"))
    info=plan(spec)
    run.mkdir(parents=True,exist_ok=False)
    (run/"pack").mkdir()
    (run/"trial").mkdir()
    (run/"input.json").write_text(json.dumps(spec,ensure_ascii=False,indent=2,allow_nan=False),
                                  encoding="utf8")
    return info


def header(info,literal):
    return features.header(info,literal)


def _bounds(item,diameter):
    x,j=item["center_mm"]
    lo,hi=item["extent_mm"]
    r=diameter/2
    if item["axis"]=="Z":
        return [x-r,j-r,lo,x+r,j+r,hi]
    return [x-r,lo,j-r,x+r,hi,j+r]


def _native_openings(info,rows,phase):
    """Use actual cylindrical faces. A periodic surface may span two half-faces."""
    measurements={}
    for row in rows:
        if row[:2]!=["cyl",phase]:
            continue
        key=row[2]
        nums=list(map(float,row[3:]))
        need(len(nums)==8 and all(map(math.isfinite,nums)) and key not in measurements,
             f"Invalid cylindrical face record {phase}/{key}")
        measurements[key]=(nums[0],nums[1:7],abs(nums[7]))
    total=[r for r in rows if r[:2]==["housing",phase]]
    need(len(total)==1 and int(total[0][2])>=int(total[0][3])==len(measurements),
         "Incomplete face inventory for "+phase)
    ids=set()
    result={}
    tol=1.e-4
    for item in info["inspection"]:
        name=item["name"]
        want=item["diameter_mm"]
        if phase=="edited":
            want=info["trial_mm"].get(item.get("variable"),want)
        box=_bounds(item,want)
        group={}
        for key,(radius,b,zz) in measurements.items():
            if abs(2*radius-want)>tol or abs(zz-int(item["axis"]=="Z"))>1.e-6:
                continue
            if all(box[k]-tol<=b[k]<=b[k+3]<=box[k+3]+tol for k in range(3)):
                group[key]=b
        need(group and not ids.intersection(group),
             f"Missing or ambiguous cylinder {phase}/{name}")
        ids.update(group)
        actual=[(min if k<3 else max)(b[k] for b in group.values()) for k in range(6)]
        err=max(abs(a-b) for a,b in zip(box,actual))
        need(err<tol,f"Truncated or off-center hole {phase}/{name}")
        result[name]=dict(bounds_mm=actual,diameter_mm=2*measurements[next(iter(group))][0],
                          max_bound_error_mm=err,faces=len(group))
    return result


def _step_openings(info,path):
    """Check both end circles of each nominal opening in the ZW3D STEP export."""
    import re
    data=re.sub(r"\s+","",path.read_text("latin1"))
    need(len(re.findall(r"#\d+=MANIFOLD_SOLID_BREP\(",data))==1,
         "Expected one solid in housing STEP")
    def records(tag,fields):
        return re.findall(r"#(\d+)="+tag+r"\('(?:[^']|'')*',"+fields+r"\);",data)
    xyz={k:tuple(map(float,v.split(","))) for name in ("CARTESIAN_POINT","DIRECTION")
         for k,v in records(name,r"\(([^()]*)\)") if v.count(",")==2}
    axes={k:(xyz[pos],xyz[direction]) for k,pos,direction in
          records("AXIS2_PLACEMENT_3D",r"#(\d+),#(\d+),#\d+") if pos in xyz and direction in xyz}
    circles=[(*axes[ref],float(rad)) for _,ref,rad in records("CIRCLE",r"#(\d+),([^()]*)") if ref in axes]
    maxerr=0.
    checked=0
    for item in info["inspection"]:
        x,j=item["center_mm"]
        axis=2 if item["axis"]=="Z" else 1
        for end in item["extent_mm"]:
            position=(x,j,end) if axis==2 else (x,end,j)
            delta=min((max(math.dist(center,position),abs(2*r-item["diameter_mm"]))
                       for center,normal,r in circles if abs(abs(normal[axis])-1)<1.e-9),
                      default=math.inf)
            need(delta<.0001,f"Missing STEP end circle {item['name']} at {end}")
            checked+=1
            maxerr=max(maxerr,delta)
    return dict(end_circles_checked=checked,max_circle_error_mm=maxerr)


def verify(info,run,rows):
    result=features.verify(info,run,rows)
    need([int(r[1]) for r in rows if r[0]=="step"]==list(range(len(info["ledger"]))),
         "Out-of-order housing operation record")
    prev=0.
    max_error=0.
    for op,v in zip(info["ledger"],result["volumes_mm3"],strict=True):
        delta=v-prev
        expected=op["delta_mm3"]
        need(math.isclose(delta,expected,rel_tol=.0005,abs_tol=.1),
             f"Unexpected volume change {op['operation']}: {delta} vs {expected}")
        max_error=max(max_error,abs(delta-expected))
        prev=v
    for k in ("nominal","edited","restored"):
        result[k]["openings"]=_native_openings(info,rows,k)
        need(max(abs(a-b) for a,b in zip(result[k]["bounds_mm"],info["expected"]["bounds_mm"]))<.0001,
             "External dimensions changed")
    removed=result["nominal"]["volume_mm3"]-result["edited"]["volume_mm3"]
    need(math.isclose(removed,info["trial_removed_mm3"],rel_tol=.0005,abs_tol=.01),
         "Bore trial did not edit both walls together")
    result.update(shaft_count=info["shaft_count"],seat_length_mm=info["seat_length_mm"],
                  trial_removed_mm3=removed,max_step_volume_error_mm3=max_error,
                  step=_step_openings(info,run/"pack"/(info["name"]+".stp")))
    return result
