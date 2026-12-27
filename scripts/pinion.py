"""One revolved stepped shaft blank, cut by the same rack profile as a loose gear."""
import math
import gear
from features import need,keys
from turned import dimension


def plan(spec):
    base=dict(spec)
    shaft=base.pop("shaft")
    keys(shaft,"left right")
    need("web" not in base and "keyway" not in base,"Use a plain pinion blank for an integral shaft")
    bore=dimension(base.get("bore_mm",0),allow_zero=True)
    # Evaluate the toothed section using an auxiliary 1 mm pilot for solid stock.
    # No such feature is passed to the SDK. Add its volume back before verification.
    p=gear.plan(dict(base,bore_mm=bore or 1.))
    if not bore:
        p["estimated_volume_mm3"]+=math.pi*p["width_mm"]/4
    p["bore_mm"]=bore
    p.pop("trial_removed_mm3")
    p.pop("trial_bore_mm")
    sections={}
    drivers=dict(sWidth=p["width_mm"],sTip=p["tip_mm"])
    if bore:
        drivers["sBore"]=bore
    for side,letter in (("left","L"),("right","R")):
        rows=shaft[side]
        need(isinstance(rows,list) and 1<=len(rows)<=6,"Use one to six steps on each end")
        prev=0
        sections[side]=[]
        for j,row in enumerate(rows,1):
            keys(row,"od_mm length_mm")
            d,L=dimension(row["od_mm"]),dimension(row["length_mm"])
            need(abs(d-prev)>=.2 and bore+.2<=d<=p["root_mm"]-.2 and L>=.2,
                 "Check the root margin, bore, length or duplicated shaft steps")
            prev=d
            od,ln="s"+letter+"OD"+str(j),"s"+letter+"Len"+str(j)
            drivers[od]=d
            drivers[ln]=L
            sections[side].append((d,L,od,ln))
            p["estimated_volume_mm3"]+=math.pi*(d*d-bore*bore)*L/4
    left,right=sections["left"],sections["right"]
    z0=-sum(row[1] for row in left)
    z=z0
    vertices=[[z,bore/2,"+".join(row[3] for row in left)]]
    for i,(d,L,od,ln) in enumerate(left):
        vertices.append([z,d/2,od+"/2"])
        z=round(z+L,3)
        vertices.append([z,d/2,"+".join(row[3] for row in left[i+1:]) or "fix_x"])
    z=p["width_mm"]
    vertices.extend([[0,p["tip_mm"]/2,"sTip/2"],[z,p["tip_mm"]/2,"sWidth"]])
    names=["sWidth"]
    for d,L,od,ln in right:
        vertices.append([z,d/2,od+"/2"])
        names.append(ln)
        z=round(z+L,3)
        vertices.append([z,d/2,"+".join(names)])
    vertices.append([z,bore/2,"sBore/2" if bore else "fix_y"])
    delta=round(max(.5,.05*L),3)
    p.update(shaft=shaft,drivers_mm=drivers,meridian=vertices,trial_parameter=ln,
             trial_length_mm=round(L+delta,3),delta_mm=delta,z_extent_mm=[z0,z],
             trial_growth_mm3=math.pi*(d*d-bore*bore)*delta/4)
    return p


def header(p,literal):
    drivers=",".join('{"%s",%.17g}'%(k,v) for k,v in p["drivers_mm"].items())
    profile=",\n".join('{%.17g,%.17g,"%s",0}'%tuple(v) for v in p["meridian"])
    return f"""
#define INTEGRAL_PINION 1
static const char *stem={literal(p["name"])},*material={literal(p["material"])};
static constexpr int teeth={p["teeth"]};
static constexpr double xn={p["profile_shift"]:.17g},shorten={p["tip_shortening"]:.17g},
     keyWidth=0,keyX=0,width={p["width_mm"]:.17g},mn={p["module_mm"]:.17g},
     beta={math.radians(p["helix_deg"]):.17g},trial_bore=0;
static const char *trialParameter="{p['trial_parameter']}";
static constexpr double trialLength={p["trial_length_mm"]:.17g};
static Driver drivers[]={{{drivers}}};
static Vertex vertices[]={{{profile}}};
"""


def check_steps(p,xyz):
    measured=[(z,math.hypot(x,y)) for x,y,z in xyz.values()]
    expected=[(z,r) for z,r,_ in p["meridian"] if 0<r<p["root_mm"]/2]
    error=max(min(math.dist(aim,pt) for pt in measured) for aim in expected)
    need(error<.001,"Missing STEP shoulder, bore or shaft end")
    return dict(shaft_step_vertices=len(expected),max_step_error_mm=error)


def verify(p,run,rows):
    result={}
    tags=[r for r in rows if r[0]=="cut"]
    need(len(tags)==1 and int(tags[0][1])==p["teeth"] and
         abs(float(tags[0][2])-p["twist_deg"])<1e-7 and
         abs(float(tags[0][3])-p["pitch_mm"])<1e-7,"Incorrect cut log")
    for phase in ("nominal","edited","restored"):
        measures=[r for r in rows if r[:2]==["measure",phase]]
        need(len(measures)==1,"Missing single-body readback")
        _,_,lo,hi,span,vol,nf,count,mat=measures[0]
        names=[r[2] for r in rows if r[:2]==["feature",phase]]
        got={r[2]:float(r[3]) for r in rows if r[:2]==["driver",phase]}
        expected=dict(p["drivers_mm"])
        lower,upper=p["z_extent_mm"]
        volume=p["estimated_volume_mm3"]
        if phase=="edited":
            expected[p["trial_parameter"]]=p["trial_length_mm"]
            upper+=p["delta_mm"]
            volume+=p["trial_growth_mm3"]
        need(expected.keys()==got.keys() and all(abs(got[k]-x)<1e-6 for k,x in expected.items()),
             "Unexpected integral shaft variables")
        need(abs(float(lo)-lower)<.001 and abs(float(hi)-upper)<.001 and
             math.isclose(float(vol),volume,rel_tol=5e-4) and mat==p["material"] and
             int(nf)>=4*p["teeth"] and int(count)==len(names)>=3 and names[0]=="FtAllRev" and "FtPtnFtr" in names,
             "Unexpected integral pinion readback "+str(measures[0]))
        result[phase]=dict(variables_mm=got,features=names,faces=int(nf),volume_mm3=float(vol),
                           bounds_z_mm=[float(lo),float(hi)],x_span_mm=float(span))
    need(result["nominal"]==result["restored"],"Integral pinion changed after trial")
    growth=result["edited"]["volume_mm3"]-result["nominal"]["volume_mm3"]
    need(math.isclose(growth,p["trial_growth_mm3"],rel_tol=.002,abs_tol=.01),"Length trial volume differs")
    stp=run/"pack"/(p["name"]+".stp")
    for f in [stp,run/"pack"/(p["name"]+".Z3PRT"),run/"trial"/"Variant.Z3PRT"]:
        need(f.is_file() and f.stat().st_size>0,"Missing file "+str(f))
    result["step"]=gear.step_check(p,stp)
    result["step"].update(result["step"].pop("keyway"))
    result["trial_growth_mm3"]=growth
    return result
