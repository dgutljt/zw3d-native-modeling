"""Single-row deep-groove ball bearings. The catalogue specifies only d, D, B."""
import argparse
import json
from math import acos, asin, cos, floor, isclose, isfinite, pi, sin, sqrt
from pathlib import Path
import re

from assembly import require


def catalogue():
    src=Path(__file__).resolve().parent.parent/"assets/bearing_catalog.json"
    return json.loads(src.read_text("utf-8"))["data"]


def find(*, model=None, bore=None, series=None, od=None, width=None):
    """Return every matching nominal envelope; no automatic load-based selection."""
    for q in (bore,od,width):
        if q is not None:
            require(type(q) in (float,int) and isfinite(q) and q>0,"Use positive dimensions")
    if series is not None:
        require(series in {"60","62","63"}, "Use series 60, 62 or 63")
    data=catalogue()
    if model is not None:
        require(isinstance(model,str) and model in data, "Unknown basic designation or unsupported suffix")
    return [dict(model=m,bore_mm=d,od_mm=D,width_mm=B)
            for m,(d,D,B) in data.items() if (not model or model==m) and
            (not series or m.startswith(series)) and (bore is None or d==bore)
            and (od is None or D==od) and (width is None or B==width)]


def plan(data):
    require(isinstance(data,dict) and {"model"}<=set(data)<={"name","material","model"},
            "Specify model and optionally name and material")
    require(isinstance(data["model"],str),"Use a string for the bearing designation")
    dim=find(model=data["model"])[0]
    name=data.get("name","B"+dim["model"])
    mat=data.get("material","待定")
    require(isinstance(name,str) and re.fullmatch(r"[\w-]{1,40}",name)
            and not re.fullmatch(r"(?i)CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]",name),
            "Invalid part name")
    require(isinstance(mat,str) and mat.isprintable() and mat.strip() and len(mat)<=40,
            "Specify a short material label")
    d,D,B=dim["bore_mm"],dim["od_mm"],dim["width_mm"]
    # Teaching geometry. Neither the ball size/count nor the grooves are catalogue values.
    P=(D+d)/4
    r=round(min(.15*(D-d),.355*B),3)
    G=round(r*1.02,3)
    a=round(.73*r,3)
    count=floor(pi/asin(1.18*r/P))
    require(count>=4 and P-G>(d+.2)/2 and P+G<D/2 and B>2*G and G>r>a,
            "Invalid ball, pitch circle or groove geometry")
    # The torus removes one circular segment from each ring. Integrate 2*pi*radius dA.
    h=sqrt(G*G-a*a)
    cap=G*G*acos(a/G)-a*h
    first=2*h**3/3
    vi=pi*B*((P-a)**2-(d/2)**2)-2*pi*(P*cap-first)
    vo=pi*B*((D/2)**2-(P+a)**2)-2*pi*(P*cap+first)
    removed=pi*B*((d+.2)**2-d**2)/4
    require(vi>removed and vo>0 and 2*P*sin(pi/count)>2*r,"Ring or ball overlap")
    variables=dict(sBore=d,sOD=D,sWidth=B,sInnerOD=round(2*(P-a),3),
                   sOuterID=round(2*(P+a),3),sTrackD=round(2*G,3))
    return dict(dim,name=name,material=mat,variables_mm=variables,
                pitch_r_mm=P,ball_r_mm=r,groove_r_mm=G,balls=count,
                ball_volume_mm3=4*pi*r**3/3,inner_volume_mm3=vi,outer_volume_mm3=vo,
                trial_bore_mm=d+.2,trial_removed_mm3=removed,
                minimum_neighbor_gap_mm=2*(P*sin(pi/count)-r),
                illustration_only=["ball_count","pitch_circle","ball_size","grooves","ring_shoulders"])


def prepare(src,run):
    spec=json.loads(src.read_text(encoding="utf-8-sig"))
    p=plan(spec)
    (run/"pack").mkdir(parents=True,exist_ok=False)
    (run/"trial").mkdir()
    (run/"input.json").write_text(json.dumps(spec,ensure_ascii=False,indent=2),encoding="utf-8")
    return p


def header(p,literal):
    v=p["variables_mm"]
    out=["static const char* stem="+literal(p["name"])+",*material="+literal(p["material"])+";",
         "static Driver drivers[]={"+",".join('{"%s",%.3f}' % e for e in v.items())+"};",
         "static const int balls=%d;" % p["balls"],
         "static const double pitch=%.3f,face=%.3f,ballR=%.3f,raceR=%.3f,trial_bore=%.3f;" %
         (p["pitch_r_mm"],p["width_mm"],p["ball_r_mm"],p["groove_r_mm"],p["trial_bore_mm"])]
    for label,lo,hi in (("inner","sBore","sInnerOD"),("outer","sOuterID","sOD")):
        out.append("static Vertex "+label+"[]={")
        out.append('{0,%.4f,"fix_x",0},{0,%.4f,"%s/2",0},' % (v[lo]/2,v[hi]/2,hi))
        out.append('{%.3f,%.4f,"sWidth",0},{%.3f,%.4f,"%s/2",0}};' %
                   (v["sWidth"],v[hi]/2,v["sWidth"],v[lo]/2,lo))
    return "\n".join(out)+"\n"


def _check_bodies(p, rows, edited):
    bodies={r[2]:list(map(float,r[3:])) for r in rows}
    N=p["balls"]
    require(len(bodies)==len(rows)==N+2,"Expected two separate rings and every rolling body")
    require(all(len(b)==7 and all(map(isfinite,b)) for b in bodies.values()),"Bad solid measurements")
    R,B,r=p["pitch_r_mm"],p["width_mm"],p["ball_r_mm"]
    def ring(role,diameter):
        want=p[role+"_volume_mm3"]-(p["trial_removed_mm3"] if edited and role=="inner" else 0.)
        d=diameter/2
        return role,want,[-d,-d,0.,d,d,B]
    expected=[ring("inner",p["variables_mm"]["sInnerOD"]),ring("outer",p["od_mm"])]
    for i in range(N):
        angle=i*2*pi/N
        xyz=[R*cos(angle),R*sin(angle),B/2]
        expected.append(("ball",p["ball_volume_mm3"],[c+u for u in (-r,r) for c in xyz]))
    found=[]
    for tag,volume,bbox in expected:
        matches=[(uid,b[0]) for uid,b in bodies.items() if
                 all(abs(x-y)<.001 for x,y in zip(b[1:],bbox,strict=True))]
        require(len(matches)==1, "Missing or displaced "+tag)
        uid,got=matches[0]
        require(isclose(got,volume,rel_tol=2e-4,abs_tol=1e-5),f"{tag} volume {got} expected {volume}")
        found.append(got)
        del bodies[uid]
    return dict(inner_mm3=found[0],outer_mm3=found[1],rolling_elements_mm3=sum(found[2:]),
                total_volume_mm3=sum(found))



def _step(p,step):
    """Read analytic surfaces and their placements from this SDK's single-part STEP export."""
    data=re.sub(r"\s+","",step.decode("latin1"))
    n=len(re.findall(r"=\s*MANIFOLD_SOLID_BREP\s*\(",data))
    require(n==p["balls"]+2,f"STEP body count {n} does not match")
    points={uid:tuple(map(float,v.split(","))) for uid,v in
            re.findall(r"#(\d+)=CARTESIAN_POINT\('',\(([^()]+)\)\);",data)}
    axes=dict(re.findall(r"#(\d+)=AXIS2_PLACEMENT_3D\('',#(\d+),#\d+,#\d+\);",data))
    def surfaces(kind):
        result=[]
        for ax,tail in re.findall("="+kind+r"\('',#(\d+)([^()]*)\);",data):
            require(ax in axes and axes[ax] in points, "Missing STEP placement for "+kind)
            result.append((*points[axes[ax]], *[float(v) for v in tail.split(",") if v]))
        return result
    def check(got,want,what):
        for x in want:
            matches=[i for i,y in enumerate(got) if len(y)==len(x)
                     and all(abs(a-b)<1e-5 for a,b in zip(x,y))]
            require(matches,"Missing/incorrect STEP "+what+": "+repr(x))
            got.pop(matches[0])
        require(not got,"Unexpected STEP "+what)
    R,B,r,G=p["pitch_r_mm"],p["width_mm"],p["ball_r_mm"],p["groove_r_mm"]
    check([(z,) for x,y,z in surfaces("PLANE")],[(0.,),(0.,),(B,),(B,)],"end plane")
    check([(x,y,rad) for x,y,z,rad in surfaces("CYLINDRICAL_SURFACE")],
          [(0.,0.,p["variables_mm"][k]/2) for k in ("sBore","sOD","sInnerOD","sOuterID")],
          "ring cylinder")
    check(surfaces("TOROIDAL_SURFACE"),[(0.,0.,B/2,R,G)]*2,"raceway")
    angles=[2*pi*j/p["balls"] for j in range(p["balls"])]
    check(surfaces("SPHERICAL_SURFACE"),[(R*cos(a),R*sin(a),B/2,r) for a in angles],"ball")
    return n


def verify(info,run,rows):
    p=info
    result={}
    for phase in ("nominal","edited","restored"):
        def group(tag):
            return [r for r in rows if r[:2]==[tag,phase]]
        measures=group("measure")
        require(len(measures)==1,"Missing/duplicate regenerated state: "+phase)
        _,_,bodies,features,sketches,mat=measures[0]
        types=[r[2] for r in group("feature")]
        require(mat==p["material"] and int(bodies)==2+p["balls"] and int(sketches)==3
                and int(features)==len(types)==3+p["balls"], "Bad feature chain: "+repr(measures))
        require(types==["FtAllRev"]*3 + ["FtAllSph"]*p["balls"],"Unexpected native features")
        drivers={r[2]:float(r[3]) for r in group("driver")}
        expected=p["variables_mm"].copy()
        if phase=="edited":
            expected["sBore"]=p["trial_bore_mm"]
        require(drivers.keys()==expected.keys() and len(group("driver"))==len(expected)
                and all(abs(drivers[k]-x)<1.e-6 for k,x in expected.items()),"Changed drivers")
        result[phase]=dict(_check_bodies(p,group("body"),phase=="edited"),
                           variables_mm=drivers,bodies=int(bodies),features=types)
    require(result["restored"]==result["nominal"],"Changed nominal bearing")
    dv=result["nominal"]["inner_mm3"]-result["edited"]["inner_mm3"]
    require(isclose(dv,p["trial_removed_mm3"],rel_tol=.002,abs_tol=.01),"Bore edit did not take effect")
    for f in (run/"pack"/(p["name"]+".Z3PRT"),run/"pack"/(p["name"]+".stp"),run/"trial"/"Variant.Z3PRT"):
        require(f.is_file() and f.stat().st_size>0,"Missing bearing output")
    step=(run/"pack"/(p["name"]+".stp")).read_bytes()
    solid_count=_step(p,step)
    return dict(result,model=p["model"],envelope_mm=[p[k] for k in ("bore_mm","od_mm","width_mm")],
                illustrative_balls=p["balls"],step_solids=solid_count,trial_removed_mm3=dv)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model")
    parser.add_argument("--series",choices=("60","62","63"))
    for k in ("bore","od","width"):
        parser.add_argument("--"+k,type=float,help=k+" in mm")
    args=vars(parser.parse_args())
    try:
        matches=find(**args)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(matches,indent=2))
    if not matches:
        raise SystemExit(1)


if __name__=="__main__":
    main()
