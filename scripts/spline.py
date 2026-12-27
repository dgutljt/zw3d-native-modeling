"""Parallel-sided straight splines. The hub space and shaft tooth share local +X."""
import json
import math
from pathlib import Path
import re
import shutil

import assemble
from assembly import digest, require
from pair import _sample, write
import turned

ROLES = ("shaft", "hub")


def _sector(radius, h):
    # Area under the positive circular arc between ordinates -h and +h.
    return h * math.sqrt(radius**2-h**2) + radius**2 * math.asin(h/radius)


def _xy(r, phi):
    return (r * math.cos(phi), r * math.sin(phi))


def _cut(role, n, r, R, h):
    # Extend the cutter only beyond the blank. A shaft cuts the gap between teeth,
    # a hub cuts the slot at +X. Their two working flank faces are parallel.
    internal = role == "hub"
    center = 0. if internal else math.pi / n
    r0, r1 = (r - min(.2*r, .5*(r-h)), R) if internal else (r, 1.1*R)
    def point(radius, sign):
        b = math.asin(h / radius)
        angle = b if internal else math.pi / n - b
        return _xy(radius, center + sign * angle)
    return [[*point(r0,-1),0.,0.], [*point(r1,-1),*_xy(r1,center)],
            [*point(r1,1),0.,0.], [*point(r0,1),*_xy(r0,center)]]


def _part(role, spec, n):
    internal = role == "hub"
    key = "slot_width_mm" if internal else "tooth_width_mm"
    extra = "od_mm" if internal else "bore_mm"
    require(isinstance(spec,dict) and set(spec)=={
        "name","material","major_mm","minor_mm","length_mm",key,extra},
        "Use the exact shaft and hub fields shown in assets/spline.json")
    m,M,w,L = [turned.dimension(spec[k]) for k in ("minor_mm","major_mm",key,"length_mm")]
    r,R,h=m/2,M/2,w/2
    require(m < M and h < r*math.sin(math.pi/n), "Overlapping spline teeth or invalid diameters")
    outside = turned.dimension(spec[extra],allow_zero=not internal)
    require((outside>M if internal else outside<m),"Not enough stock for the spline")
    od,bore=(outside,m) if internal else (M,outside)
    p=turned.plan(dict(name=spec["name"],material=spec["material"],bore_mm=bore,
                       segments=[dict(od_mm=od,length_mm=L)]))
    profile_area = math.pi*r*r + n*(_sector(R,h)-_sector(r,h))
    area = math.pi*(od/2)**2-profile_area if internal else profile_area-math.pi*(bore/2)**2
    require(area>0,"No material left")
    p.update(role=role,teeth=n,minor_mm=m,major_mm=M,width_mm=w,profile=_cut(role,n,r,R,h),
             area_mm2=area,volume_mm3=area*L,trial_volume_mm3=area*(L+p["trial_delta_mm"]),
             cut_length_mm=max(2*L,L+p["trial_delta_mm"])+2)
    return p


def _clearance(shaft,hub):
    return dict(minor_radial_mm=(hub["minor_mm"]-shaft["minor_mm"])/2,
                major_radial_mm=(hub["major_mm"]-shaft["major_mm"])/2,
                per_flank_mm=(hub["width_mm"]-shaft["width_mm"])/2,
                engagement_height_mm=(shaft["major_mm"]-hub["minor_mm"])/2)


def plan(spec):
    require(isinstance(spec,dict) and set(spec)=={"root","teeth","shaft","hub","hub_z_mm"},
            "Use the fields in assets/spline.json")
    n=spec["teeth"]
    require(type(n) is int and 4<=n<=64,"Use 4 to 64 evenly spaced straight teeth")
    root=assemble._name(spec["root"],{".z3asm"})
    shaft,hub=[_part(k,spec[k],n) for k in ROLES]
    require(len({p.casefold() for p in (Path(root).stem,shaft["name"],hub["name"])})==3,
            "Choose different part and assembly stems")
    clearance=_clearance(shaft,hub)
    require(min(clearance.values())>0,"Specify positive radial and side clearances and flank engagement")
    dz=assemble._number(spec["hub_z_mm"])
    overlap=min(shaft["length_mm"],dz+hub["length_mm"])-max(0.,dz)
    require(overlap>0,"No axial engagement")
    parts=[dict(file=p["name"]+".Z3PRT",mode="fixed",xyz_mm=[0,0,z])
           for p,z in ((shaft,0),(hub,dz))]
    asm=assemble.plan(dict(root=root,assemblies=[dict(file=root,components=parts)]))
    return dict(kind="parallel_sided_spline",root=root,teeth=n,shaft=shaft,hub=hub,
                design_clearance=clearance,engagement_length_mm=overlap,assembly=asm)


def prepare(src,run):
    spec=json.loads(Path(src).read_text("utf-8-sig"))
    p=plan(spec)
    run.mkdir(parents=True,exist_ok=False)
    write(run/"input.json",spec)
    return p


def header(p,literal):
    points=",\n".join(assemble._array(v) for v in p["profile"])
    return turned.header(p,literal) + f"""
static constexpr int teeth={p['teeth']};
static constexpr double pitchDiameter={(p['major_mm']+p['minor_mm'])/2:.17g};
static constexpr double cutLength={p['cut_length_mm']:.17g};
static constexpr double profile[4][4]={{{points}}};
"""


def pipeline(info,run,sdk,compile_only):
    import native
    pack=run/"pack"
    reference=run/"reference"
    pack.mkdir()
    reference.mkdir()
    parts={}
    for role in ROLES:
        p=info[role]
        job=run/role
        (job/"pack").mkdir(parents=True)
        (job/"trial").mkdir()
        write(job/"plan.json",p)
        rows=sdk(job,"spline",header(p,native.literal),compile_only)
        if compile_only:
            continue
        checked=parts[role]=verify(p,job,rows)
        write(job/"verified.json",checked)
        for ext in [".Z3PRT",".stp"]:
            original=job/"pack"/(p["name"]+ext)
            shutil.copyfile(original,pack/original.name)
            require(digest(original)==digest(pack/original.name),"Copy mismatch")
            if ext==".Z3PRT":
                shutil.copyfile(original,reference/original.name)
    asm=dict(info["assembly"])
    rows=sdk(run,"assemble","#define CHECK_PAIR 1\n"+assemble.header(asm,native.literal),compile_only)
    if compile_only:
        return
    asm.update(source=str(reference),files={k:digest(reference/k) for k in asm["parts"]})
    receipt=assemble.verify(asm,run,rows)
    measured=_clearance(parts["shaft"]["step"],parts["hub"]["step"])
    require(all(v>0 and abs(v-info["design_clearance"][k])<1e-4 for k,v in measured.items()),
            "Measured spline clearance is invalid")
    return dict(kind=info["kind"],root=info["root"],parts=parts,teeth=info["teeth"],
                measured_clearance=measured,engagement_length_mm=info["engagement_length_mm"],
                assembly=receipt,initial_interference=_sample(rows))


def _flanks(p,vertices,edges):
    """Match 2 sides * 2 circular limits * 2 end planes at every tooth."""
    n=p["teeth"]
    pitch=math.tau/n
    tol=1e-4
    radii=[p["minor_mm"]/2,p["major_mm"]/2]
    lengths=[0.,p["length_mm"]]
    corners={}
    measured=[[],[]]
    widths=[]
    deviations=[]
    for i,(x,y,z) in vertices.items():
        r=math.hypot(x,y)
        tooth=round(math.atan2(y,x)/pitch)%n
        h=y*math.cos(tooth*pitch)-x*math.sin(tooth*pitch)
        ring=min(range(2),key=lambda k:abs(r-radii[k]))
        end=min(range(2),key=lambda k:abs(z-lengths[k]))
        err=max(abs(lengths[end]-z),abs(abs(h)-p["width_mm"]/2),abs(r-radii[ring]))
        if err>tol:
            continue
        key=(tooth,(-1 if h<0 else 1),ring,end)
        require(key not in corners,"Duplicate spline flank corner")
        corners[key]=i
        measured[ring].append(2*r)
        widths.append(2*abs(h))
        deviations.append(err)
    require(len(corners)==8*n,"STEP end profile differs from nominal tooth count, phase, width or diameter")
    for (j,side,ring,end),i in corners.items():
        for other in [(j,side,1-ring,end),(j,side,ring,1-end)]:
            require(frozenset((i,corners[other])) in edges,"Missing end or axial edge of spline flank")
    return dict(teeth=n,minor_mm=math.fsum(measured[0])/len(measured[0]),
                major_mm=math.fsum(measured[1])/len(measured[1]),
                width_mm=math.fsum(widths)/len(widths),corners=len(corners),
                max_corner_error_mm=max(deviations),flank_faces=2*n)


def step_check(p,path):
    data=re.sub(r"\s+","",path.read_text("latin1"))
    require(data.count("MANIFOLD_SOLID_BREP(")==1,"Expected a single solid in STEP")
    verts=dict(re.findall(r"#(\d+)=VERTEX_POINT\('[^']*',#(\d+)\);",data))
    points={i:tuple(map(float,v.split(","))) for i,v in
            re.findall(r"#(\d+)=CARTESIAN_POINT\('[^']*',\(([^()]*)\)\);",data)}
    straight=set(re.findall(r"#(\d+)=LINE\(",data))
    lines={frozenset((i,j)) for i,j,k in
           re.findall(r"EDGE_CURVE\('[^']*',#(\d+),#(\d+),#(\d+),\.[TF]\.\);",data) if k in straight}
    return _flanks(p,{i:points[j] for i,j in verts.items()},lines)


def verify(p,run,rows):
    tags=[r for r in rows if r[0]=="spline"]
    require(len(tags)==1 and tags[0][1:3]==[p["name"],str(p["teeth"])],"Missing pattern")
    result={}
    for phase in ("nominal","edited","restored"):
        bodies=[r for r in rows if r[:2]==["splineBody",phase]]
        require(len(bodies)==1,"Missing solid readback")
        _,_,nf,z0,z1,vol,mat=bodies[0]
        features=[r[2] for r in rows if r[:2]==["feature",phase]]
        require(int(nf)==3 and features==["FtAllRev","FtAllExt","FtPtnFtr"],
                "Unexpected feature history: "+str(features))
        drivers={r[2]:float(r[3]) for r in rows if r[:2]==["driver",phase]}
        wanted=dict(p["variables_mm"])
        if phase=="edited":
            wanted["sLen1"]+=p["trial_delta_mm"]
        target=p["area_mm2"]*wanted["sLen1"]
        require(mat==p["material"] and abs(float(z0))<1e-5 and abs(float(z1)-wanted["sLen1"])<1e-5
                and math.isclose(float(vol),target,rel_tol=2e-6,abs_tol=1e-5),
                "Unexpected length, volume or material "+str(bodies[0])+" target="+str(target))
        require(wanted.keys()==drivers.keys() and all(abs(drivers[k]-v)<1e-7 for k,v in wanted.items()),
                "Driver mismatch")
        result[phase]=dict(material=mat,volume_mm3=float(vol),drivers_mm=drivers,features=features)
    require(result["nominal"]==result["restored"],"Nominal part changed during length trial")
    stp=run/"pack"/(p["name"]+".stp")
    for f in (run/"pack"/(p["name"]+".Z3PRT"),stp,run/"trial"/"Variant.Z3PRT"):
        require(f.is_file() and f.stat().st_size>0,"Missing file: "+str(f))
    result["step"]=step_check(p,stp)
    return result
