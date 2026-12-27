"""Build and search envelope-verified fasteners, location hardware and bearings."""
import argparse
from collections import Counter
from functools import lru_cache
import json
import math
from pathlib import Path

from assembly import require
import bearing
import features
import turned


@lru_cache(maxsize=1)
def _records():
    src=Path(__file__).resolve().parents[1]/"assets"/"standard_catalog.json"
    data=json.loads(src.read_text("utf-8"))
    rows=[]
    for family in ("ISO4762","DIN912"):
        for size,(head,across,depth,lengths) in data[family].items():
            d=float(size[1:])
            for length in lengths:
                rows.append(dict(family=family,size=size,shank_mm=d,length_mm=length,
                                 head_mm=head,height_mm=d,hex_mm=across,depth_mm=depth))
    for size,(hexes,height) in data["ISO4032"].items():
        rows.append(dict(family="ISO4032",size=size,bore_mm=float(size[1:]),hex_mm=hexes,height_mm=height))
    for size,(bore,cs) in data["AS568"].items():
        rows.append(dict(family="AS568",size=size,bore_mm=bore,od_mm=round(bore+2*cs,3),width_mm=cs))
    for size,(d,D,B) in data.get("ISO7089",{}).items():
        rows.append(dict(family="ISO7089",size=size,bore_mm=d,od_mm=D,width_mm=B))
    for size,lengths in data.get("ISO8734",{}).items():
        for length in lengths:
            rows.append(dict(family="ISO8734",size=size,shank_mm=float(size),length_mm=length))
    for size,(d,D,B) in data.get("ACBB",{}).items():
        rows.append(dict(family="ACBB",size=size,bore_mm=d,od_mm=D,width_mm=B))
    for size,(d,D,B) in bearing.catalogue().items():
        rows.append(dict(family="DGBB",size=size,bore_mm=d,od_mm=D,width_mm=B))
    return rows


def find(**criteria):
    """Return fresh records. A catalogue hit identifies dimensions, not load capacity."""
    require(set(criteria)<={"family","size","length_mm","bore_mm","od_mm","width_mm","shank_mm"},
            "Unknown catalogue filter")
    for key,value in criteria.items():
        if key.endswith("_mm"):
            features.mm(value,True)
        else:
            require(isinstance(value,str) and value.strip(),"Use a nonempty string for "+key)
    return [r.copy() for r in _records() if all(r.get(k)==v for k,v in criteria.items())]


def _hexagon(s):
    return [[s/math.sqrt(3)*f(i*math.pi/3) for f in (math.cos,math.sin)] for i in range(6)]


def _nut(part,row):
    s,h,d=(row[k] for k in ("hex_mm","height_mm","bore_mm"))
    volume=(math.sqrt(3)/2*s*s-math.pi*d*d/4)*h
    x,y=s/math.sqrt(3),s/2
    ops=[dict(kind="cylinder",base=[0,0,0],length=h,d=2*x),
         dict(kind="hole",base=[0,0,-1],length=h+2,d=d)]
    body=features.plan(dict(**part,operations=ops,
                            expected=dict(volume_mm3=volume,bounds_mm=[-x,-y,0,x,y,h])))
    body["steps"][0]=dict(source_index=0,kind=6,cut=False,args=[0,h],points=_hexagon(s),variable="")
    return body


def _oring(part,row):
    r=row["width_mm"]/2
    R=row["bore_mm"]/2+r
    D=row["od_mm"]
    volume=2*math.pi**2*R*r*r
    ops=[dict(kind="cylinder",base=[0,0,0],length=2*r,d=D)]
    body=features.plan(dict(**part,operations=ops,
                            expected=dict(volume_mm3=volume,bounds_mm=[-D/2,-D/2,0,D/2,D/2,2*r])))
    # Four 90-degree arcs in the same axial/radial sketch convention as features.
    def point(i):
        return [r+r*math.cos(i*math.pi/4),R+r*math.sin(i*math.pi/4)]
    points=[point(i)+point(i+1) for i in (0,2,4,6)]
    body["steps"][0]=dict(source_index=0,kind=5,cut=False,args=[],points=points,variable="")
    return body


def _bolt(part,row):
    d,h,L,k,s,t=(row[key] for key in ("shank_mm","head_mm","length_mm","height_mm","hex_mm","depth_mm"))
    require(0<t<k and 0<d<h and 2*s/math.sqrt(3)<h,"Socket outside head")
    top=L+k
    volume=math.pi/4*(d*d*L+h*h*k)-math.sqrt(3)/2*s*s*t
    ops=[dict(kind="cylinder",base=[0,0,z],length=a,d=b) for z,a,b in ((0,L,d),(L,k,h))]
    body=features.plan(dict(**part,operations=ops,
                            expected=dict(volume_mm3=volume,bounds_mm=[-h/2,-h/2,0,h/2,h/2,top])))
    # The features SDK template's closed polyline pocket supports six straight edges.
    points=_hexagon(s)
    body["steps"].append(dict(source_index=2,kind=6,cut=True,args=[top-t,t+1],
                              points=points,variable=""))
    return body


def plan(spec):
    features.keys(spec,"family size name","length_mm material")
    part=dict(name=spec["name"],material=spec.get("material","待定"))
    rows=find(**{k:v for k,v in spec.items() if k not in part})
    require(len(rows)==1,"Select one catalogue record, with length_mm for screws and pins")
    row=rows[0]
    f=row["family"]
    if f in {"ISO4762","DIN912"}:
        mode,body="features",_bolt(part,row)
        description="内六角圆柱头，螺纹以公称圆柱代表，省略退刀槽、倒角及滚花"
    elif f=="ISO4032":
        mode,body="features",_nut(part,row)
        description="六角螺母，螺孔以公称直径光孔代表，省略倒角"
    elif f=="AS568":
        mode,body="features",_oring(part,row)
        description="O 形圈圆截面自由状态，不含安装变形"
    elif f=="DGBB":
        mode,body="bearing",bearing.plan(dict(**part,model=row["size"]))
        description="深沟球轴承按安装尺寸，内部结构示意"
    else:
        d,D,B=(0,row["shank_mm"],row["length_mm"]) if f=="ISO8734" else (
            row["bore_mm"],row["od_mm"],row["width_mm"])
        mode,body="turn",turned.plan(dict(**part,bore_mm=d,segments=[dict(od_mm=D,length_mm=B)]))
        description={"ISO7089":"平垫圈公称环形体","ACBB":"角接触球轴承安装包络，整环代替内部结构",
                     "ISO8734":"圆柱销定位包络，省略端部修形"}[f]
    return dict(**part,record=row,geometry=description,mode=mode,body=body)


def prepare(src,run):
    spec=json.loads(Path(src).read_text("utf-8-sig"))
    info=plan(spec)
    run.mkdir(parents=True,exist_ok=False)
    for folder in ("pack","trial"):
        (run/folder).mkdir()
    (run/"input.json").write_text(json.dumps(spec,indent=2,ensure_ascii=False),encoding="utf-8")
    return info


def pipeline(info,run,sdk,compile_only):
    import native
    mode=info["mode"]
    body=info["body"]
    engine={"features":features,"bearing":bearing,"turn":turned}[mode]
    rows=sdk(run,mode,engine.header(body,native.literal),compile_only)
    if compile_only:
        return
    result=engine.verify(body,run,rows)
    return dict(result,standard=info["record"],geometry=info["geometry"])


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--summary",action="store_true")
    for key in ("family","size","length_mm","bore_mm","od_mm","width_mm","shank_mm"):
        cli.add_argument("--"+key.replace("_","-"),type=float if key.endswith("_mm") else str)
    opts=vars(cli.parse_args())
    summary=opts.pop("summary")
    rows=find(**{k:v for k,v in opts.items() if v is not None})
    print(json.dumps(dict(total=len(rows),families=Counter(r["family"] for r in rows)) if summary
                     else rows,indent=2,ensure_ascii=False))


if __name__=="__main__":
    main()
