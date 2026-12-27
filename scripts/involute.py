"""Generated external and internal straight involute splines with a common angular datum."""
import json
import math
from pathlib import Path
import re
import shutil

import assemble
from assembly import digest, require
from features import keys
from gear import _spline_samples
from pair import _sample, write
import spline
import turned

ROLES=("shaft","hub")


def _inv(r,rb):
    t=math.sqrt((r/rb)**2-1.)
    return t-math.atan(t)


def _primitive(r,rb,C):
    # Integral of 2*r*(C-inv(acos(rb/r))) dr
    t=math.sqrt((r/rb)**2-1.)
    return r*r*(C-_inv(r,rb))+rb*rb*t**3/3


def _part(role,data,n,m,angle,radial,flank):
    hub=role=="hub"
    extra="od_mm" if hub else "bore_mm"
    keys(data,"name material length_mm "+extra)
    length=turned.dimension(data["length_mm"])
    stock=turned.dimension(data[extra],allow_zero=not hub)
    rp=n*m/2
    rb=rp*math.cos(angle)
    lo=rp-m/2-(0 if hub else radial)
    hi=rp+m/2+(radial if hub else 0)
    od,bore=(stock,lo*2) if hub else (hi*2,stock)
    require((od/2-hi if hub else lo-bore/2)>=m,"Insufficient wall at tooth root")
    p=turned.plan(dict(name=data["name"],material=data["material"],bore_mm=bore,
                       segments=[dict(od_mm=od,length_mm=length)]))
    # Feed the cutter slightly into free space, outside the blank only.
    r0=lo-(.03*m if hub else 0)
    r1=hi+(0 if hub else .03*m)
    require(rb<r0,"Increase tooth count or pressure angle to clear the base circle")
    half=math.pi/(2*n)+(flank/rp if hub else 0)
    C=half+_inv(rp,rb)
    require(.0001<C-_inv(r1,rb) and C-_inv(r0,rb)<math.pi/n-.0001,
            "Spline design has a pointed tooth or an overlapping space")
    area=math.pi*lo**2+n*(_primitive(hi,rb,C)-_primitive(lo,rb,C))
    area=math.pi*(od/2)**2-area if hub else area-math.pi*(bore/2)**2
    require(area>0,"Empty blank")
    center=0. if hub else math.pi/n
    a0,a1=math.acos(rb/r0),math.acos(rb/r1)
    curves=[[],[]]
    for j in range(33):
        a=a0+(a1-a0)*j/32
        r=rb/math.cos(a)
        phi=C-_inv(r,rb)
        gap=phi if hub else math.pi/n-phi
        for curve,side in zip(curves,(-1,1)):
            curve.append(spline._xy(r,center+side*gap))
    p.update(role=role,teeth=n,minor_mm=lo*2,major_mm=hi*2,pitch_mm=rp*2,base_mm=rb*2,
             width_mm=2*rp*half,half_constant_rad=C,flanks=curves,
             inner_mid=spline._xy(r0,center),outer_mid=spline._xy(r1,center),
             area_mm2=area,volume_mm3=area*length,trial_volume_mm3=area*(length+p["trial_delta_mm"]),
             cut_length_mm=length+p["trial_delta_mm"]+2)
    return p


def plan(spec):
    keys(spec,"root teeth module_mm pressure_deg radial_mm flank_mm shaft hub hub_z_mm")
    n=spec["teeth"]
    require(type(n) is int and 8<=n<=64,"Use 8..64 teeth")
    m,a,r,f=[turned.dimension(spec[k]) for k in ("module_mm","pressure_deg","radial_mm","flank_mm")]
    require(.5<=m<=12 and 20<=a<=45 and .01<=r<=.2*m and .01<=f<=.15*m,
            "Check m=0.5..12, alpha=20..45°, radial and per-flank clearance")
    root=assemble._name(spec["root"],{".z3asm"})
    shaft,hub=[_part(k,spec[k],n,m,math.radians(a),r,f) for k in ROLES]
    require(len({p.casefold() for p in (Path(root).stem,shaft["name"],hub["name"])})==3,
            "Choose different component and assembly names")
    clearance=spline._clearance(shaft,hub)
    require(min(clearance.values())>0,"Specify positive radial and flank clearance")
    dz=assemble._number(spec["hub_z_mm"])
    overlap=min(shaft["length_mm"],dz+hub["length_mm"])-max(0.,dz)
    require(overlap>0,"No axial engagement")
    parts=[dict(file=p["name"]+".Z3PRT",mode="fixed",xyz_mm=[0,0,z])
           for p,z in ((shaft,0),(hub,dz))]
    asm=assemble.plan(dict(root=root,assemblies=[dict(file=root,components=parts)]))
    return dict(kind="involute_spline",root=root,teeth=n,shaft=shaft,hub=hub,module_mm=m,pressure_deg=a,
                design_clearance=clearance,engagement_length_mm=overlap,assembly=asm)


def prepare(src,run):
    spec=json.loads(Path(src).read_text("utf-8-sig"))
    p=plan(spec)
    run.mkdir(parents=True,exist_ok=False)
    write(run/"input.json",spec)
    return p


def header(p,literal):
    arr=assemble._array
    curves=",\n".join("{"+",".join(arr(v) for v in side)+"}" for side in p["flanks"])
    return turned.header(p,literal)+f"""
static constexpr int teeth={p['teeth']},pointCount={len(p['flanks'][0])};
static constexpr double pitchDiameter={p['pitch_mm']:.17g};
static constexpr double cutLength={p['cut_length_mm']:.17g};
static constexpr double innerMid[]={arr(p['inner_mid'])},outerMid[]={arr(p['outer_mid'])};
static constexpr double flank[2][pointCount][2]={{{curves}}};
"""


def step_check(p,path):
    """Recalculate tooth phase, diameters and width at pitch from all four flank ends per tooth."""
    data=re.sub(r"\s+","",path.read_text("latin1"))
    require(data.count("MANIFOLD_SOLID_BREP(")==1,"Expected a single solid in STEP")
    def entities(kind,fields):
        return re.findall(r"#(\d+)="+kind+r"\('(?:[^']|'')*',"+fields+r"\);",data)
    ids=dict(entities("VERTEX_POINT",r"#(\d+)"))
    points={i:tuple(map(float,xyz.split(","))) for i,xyz in entities("CARTESIAN_POINT",r"\(([^()]*)\)")}
    verts={i:(math.hypot(x,y),math.atan2(y,x),z) for i,j in ids.items() for x,y,z in [points[j]]}
    curves={i:v for i,*v in entities("B_SPLINE_CURVE_WITH_KNOTS",
             r"(\d+),\(([^()]*)\),[^()]*,\(([^()]*)\),\(([^()]*)\),[^()]*")}
    n=p["teeth"]
    pitch=math.tau/n
    L=p["length_mm"]
    rb=p["base_mm"]/2
    tags=set()
    minor,major,widths,errors=[],[],[],[]
    for _,i,j,c in entities("EDGE_CURVE",r"#(\d+),#(\d+),#(\d+),\.[TF]\."):
        if c not in curves:
            continue
        (a,_,z),(b,t,h)=sorted([verts[i],verts[j]])
        if abs(2*a-p["minor_mm"])>.002 or abs(2*b-p["major_mm"])>.002 or abs(z-h)>.001:
            continue
        end=int(z>L/2)
        k=round(t/pitch)
        side=1 if t>k*pitch else -1
        tag=(end,k%n,side)
        require(abs(z-end*L)<.001 and tag not in tags,"Repeated or misplaced STEP flank")
        tags.add(tag)
        minor.append(2*a)
        major.append(2*b)
        for x,y,z1 in _spline_samples(curves[c],points):
            r=math.hypot(x,y)
            require(a-.001<=r<=b+.001 and r>=rb and abs(z1-z)<.001,"Unexpected STEP spline point")
            angle=side*math.remainder(math.atan2(y,x)-k*pitch,math.tau)
            C=angle+_inv(r,rb)
            errors.append(r*abs(C-p["half_constant_rad"]))
            widths.append(p["pitch_mm"]*(C-_inv(p["pitch_mm"]/2,rb)))
    require(len(tags)==4*n and max(errors)<.003,"Missing or inaccurate STEP involute flanks")
    return dict(teeth=n,minor_mm=math.fsum(minor)/len(minor),major_mm=math.fsum(major)/len(major),
                width_mm=math.fsum(widths)/len(widths),samples=len(errors),end_curves=len(tags),
                max_flank_error_mm=max(errors))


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
        rows=sdk(job,"involute",header(p,native.literal),compile_only)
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
    measured=spline._clearance(parts["shaft"]["step"],parts["hub"]["step"])
    require(all(v>0 and abs(v-info["design_clearance"][k])<.002 for k,v in measured.items()),
            "Measured spline clearance is invalid")
    return dict(kind=info["kind"],root=info["root"],parts=parts,teeth=info["teeth"],
                measured_clearance=measured,engagement_length_mm=info["engagement_length_mm"],
                assembly=receipt,initial_interference=_sample(rows))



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
                and math.isclose(float(vol),target,rel_tol=2e-5,abs_tol=1e-5),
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
