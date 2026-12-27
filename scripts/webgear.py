"""An integral toothed rim, hub and symmetric web with circular lightening holes."""
import json
import math
from pathlib import Path
import profile_edges

import gear
import pinion
from features import need, mm, keys
from pair import write


def plan(spec):
    need(isinstance(spec,dict),"Use a webgear object")
    if "shaft" in spec:
        return pinion.plan(spec)
    base=dict(spec)
    web=base.pop("web",{})
    p=gear.plan(base)
    keys(web,"","hub_mm rim_inner_mm thickness_mm hole_count hole_pcd_mm hole_mm")
    d=p["bore_mm"]
    key=p["keyway"]
    m=p["module_mm"]
    reach=max(p["trial_bore_mm"],math.hypot(d+2*key.get("depth_mm",0),key.get("width_mm",0)))
    hub=mm(web.get("hub_mm",math.ceil(max(1.7*d,reach+4*m))),True)
    rim=mm(web.get("rim_inner_mm",math.floor(p["root_mm"]-8*m)),True)
    t=mm(web.get("thickness_mm",round(.42*p["width_mm"],3)),True)
    n=web.get("hole_count",6)
    pcd=mm(web.get("hole_pcd_mm",(hub+rim)/2),True)
    h=mm(web.get("hole_mm",round(.30*(rim-hub),3)),True)
    need(type(n) is int and 3<=n<=24,"Use 3 to 24 web holes")
    need(1<=t<=p["width_mm"]-1,"The two face recesses need at least 0.5 mm depth")
    need(hub>=reach+2*m and p["root_mm"]-rim>=3*m,"Insufficient hub wall or rim thickness")
    land=min((pcd-h-hub)/2,(rim-pcd-h)/2,pcd*math.sin(math.pi/n)-h)
    need(land>=1,"Web hole intersects hub, rim or neighboring holes")
    w=dict(hub_mm=hub,rim_inner_mm=rim,thickness_mm=t,hole_count=n,hole_pcd_mm=pcd,hole_mm=h,
           min_land_mm=land,pockets_removed_mm3=math.pi/4*(rim**2-hub**2)*(p["width_mm"]-t),
           holes_removed_mm3=n*math.pi/4*h**2*t)
    p["web"]=w
    p["solid_gear_volume_mm3"]=p["estimated_volume_mm3"]
    p["estimated_volume_mm3"]-=w["pockets_removed_mm3"]+w["holes_removed_mm3"]
    need(p["estimated_volume_mm3"]>0,"Empty wheel")
    return p


def prepare(src,run):
    spec=json.loads(Path(src).read_text(encoding="utf-8-sig"))
    info=plan(spec)
    run.mkdir(parents=True,exist_ok=False)
    for folder in ("pack","trial"):
        (run/folder).mkdir()
    write(run/"input.json",spec)
    return info


def header(p,literal):
    if "shaft" in p:
        return pinion.header(p,literal)
    w=p["web"]
    return gear.header(p,literal)+f"""
static constexpr double hubR={w['hub_mm']/2:.17g},rimR={w['rim_inner_mm']/2:.17g},webT={w['thickness_mm']:.17g};
static constexpr double holePcd={w['hole_pcd_mm']:.17g},holeR={w['hole_mm']/2:.17g};
static constexpr int holeN={w['hole_count']};
"""


def _web_step(p,path):
    w=p["web"]
    r=w["hole_pcd_mm"]/2
    n=w["hole_count"]
    expect=[]
    for side in (-1,1):
        z=(p["width_mm"]+side*w["thickness_mm"])/2
        expect.extend([(0,0,z,w[k]/2) for k in ("hub_mm","rim_inner_mm")])
        for j in range(n):
            t=j*math.tau/n
            expect.append((r*math.cos(t),r*math.sin(t),z,w["hole_mm"]/2))
    return dict(hole_count=n,**profile_edges.verify(path,expect))


def verify(info,run,rows):
    if "shaft" in info:
        return pinion.verify(info,run,rows)
    w=info["web"]
    cuts=[r for r in rows if r[0]=="web"]
    need(len(cuts)==1 and len(cuts[0])==3,"Missing recess and drilled-hole volume readings")
    for raw,k in zip(cuts[0][1:],("pockets_removed_mm3","holes_removed_mm3")):
        need(math.isclose(float(raw),w[k],rel_tol=1e-5,abs_tol=.01),"Web removal differs from analytical volume")
    result=gear.verify(info,run,rows)
    names=result["nominal"]["features"]
    need(names.count("FtPtnFtr")==2 and names.count("FtAllRev")>=3,"Missing web feature history")
    result["web"]=_web_step(info,run/"pack"/(info["name"]+".stp"))
    result["web"]["removed_volume_mm3"]=sum(map(float,cuts[0][1:]))
    return result
