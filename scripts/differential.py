"""Create local pair/assembly/clash inputs for an open two- or four-pinion bevel gear set."""
import argparse
import json
import math
from pathlib import Path

import assemble
import pair
from features import need


def plan(spec,count=4,root="Differential.Z3ASM"):
    need(type(count) is int and count in (2,4),"Choose two or four planets")
    need(isinstance(spec,dict) and spec.get("kind")=="bevel","Use a bevel_pair.json input")
    p=pair.plan(spec)
    planet,side=p["gears"]
    np,ns=planet["teeth"],side["teeth"]
    need(np%2==0 and ns%2==0,"This symmetric layout uses even planet and side counts")
    need(np<ns,"Use the smaller driver as the planet")
    extent=max(math.atan2(r,z) for z,r in planet["section_zr_mm"])
    need(extent<math.pi/count,"Planet blank cones intersect. Choose two planets or a smaller pinion")
    ph=math.pi/ns
    x,y=math.cos(ph),math.sin(ph)
    components=[]
    for sign in (1,-1):
        components.append(dict(file=side["name"]+".Z3PRT",mode="fixed",
                               matrix=[x,-y,0,0,sign*y,sign*x,0,0,0,0,sign,0]))
    angles=[]
    for i in range(count):
        a=math.tau*i/count
        # The two opposed side gears have a gap at +X. If the next azimuth
        # lands on a tooth, rotate the planet by half a pitch.
        need((2*ns*i)%count==0,"Incompatible symmetric side phases")
        b=((2*ns*i//count)%2)*math.pi/np
        c,s,u,v=math.cos(a),math.sin(a),math.cos(b),math.sin(b)
        m=[s*v,s*u,c,0, -c*v,-c*u,s,0, u,-v,0,0]
        components.append(dict(file=planet["name"]+".Z3PRT",mode="fixed",matrix=m))
        angles.append(dict(azimuth_deg=math.degrees(a),spin_deg=math.degrees(b)))
    assembly=dict(root=root,parts_dir="pair/pack",assemblies=[dict(file=root,components=components)])
    assemble.plan(assembly)
    need(root.casefold()!=spec["root"].casefold(),"Use separate names for pair and full gear set")
    return dict(pair=spec,assembly=assembly,clash=dict(pack="set/pack",root=root),
                layout=dict(side_teeth=ns,planet_teeth=np,planet_count=count,planet_phases=angles,
                            planet_cone_margin_deg=math.degrees(2*(math.pi/count-extent)),
                            apex_mm=[0,0,0],axis="Z",instance_count=count+2))


def speeds(layout,carrier_rpm,left_rpm):
    carrier,left=map(assemble._number,(carrier_rpm,left_rpm))
    return dict(carrier_rpm=carrier,left_rpm=left,right_rpm=2*carrier-left,
                planet_relative_abs_rpm=abs(left-carrier)*layout["side_teeth"]/layout["planet_teeth"])


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("spec",type=Path)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--planets",type=int,choices=[2,4],default=4)
    ap.add_argument("--root",default="Differential.Z3ASM")
    args=ap.parse_args()
    docs=plan(json.loads(args.spec.read_text("utf-8-sig")),args.planets,args.root)
    args.out.mkdir(parents=True,exist_ok=False)
    for key,data in docs.items():
        pair.write(args.out/(key+".json"),data)
    print(json.dumps(docs["layout"],ensure_ascii=False))


if __name__=="__main__":
    main()
