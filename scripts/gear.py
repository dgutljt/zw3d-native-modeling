"""Normal-system external gears with rack shift, tip shortening and a bore keyway."""
from pathlib import Path
import math
import json
import re


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _area(z, m, c, r, at, rb, ra, shift):
    """Angular integration in the transverse plane; invariant under axial twist."""
    a = math.pi / 9
    rho = .38*m
    e = m*(math.pi/4 - 1.25*math.tan(a)) - rho*(1-math.sin(a))/math.cos(a)
    points = []
    for i in range(513):
        t = (math.pi/2-a)*i/512
        x = (shift-.87)*m - rho*math.cos(t)
        v = (e+rho*math.sin(t))/c
        q = -x*c*math.tan(t)
        points.append(((r+x)**2 + q*q, math.atan2(q,r+x) - (q-v)/r))
    # Negative projection would put the join on the returning (undercut) branch.
    require(x+r*math.sin(at)**2>0, "Undercut at the rack tip; change teeth or profile_shift")
    join = math.sqrt(points[-1][0])
    require(rb < join < ra-.2*m, "Too little usable involute after tip shortening")
    t0 = math.acos(rb/join)
    half_gap = (math.pi/2-2*shift*math.tan(a))/z
    for i in range(513):
        t = t0+(math.acos(rb/ra)-t0)*i/512
        phi = half_gap+math.tan(t)-t-math.tan(at)+at
        if not i:
            require(abs(phi-points[-1][1]) < 1e-10, "Unsupported involute/root junction")
            continue
        points.append(((rb/math.cos(t))**2,phi))
    require(all(0 < p < math.pi/z for _,p in points),"Invalid tooth/gap sectors")
    require(all(b[0] > a[0] for a,b in zip(points,points[1:])),"Undercut region not supported")
    gap = sum((b[0]-a[0])*(a[1]+b[1])/2 for a,b in zip(points,points[1:]))
    return math.pi*ra**2-z*gap, join, 2*ra*(math.pi/z-points[-1][1])


def _key_area(radius, width, ceiling):
    """Area removed outside the bore by a rectangular cut along +X."""
    h = width/2
    return width*ceiling-h*math.sqrt(radius**2-h**2)-radius**2*math.asin(h/radius)


def plan(data):
    fields = {"name","material","teeth","module_mm","helix_deg","width_mm","bore_mm"}
    require(isinstance(data,dict) and fields<=set(data)<=fields|{"profile_shift","tip_shortening","keyway"},
            "Use the fields in assets/gear.json or assets/shifted.json")
    name, mat = data["name"], data["material"]
    require(isinstance(name,str) and re.fullmatch(r"[\w-]{1,40}",name)
            and not re.fullmatch(r"(?i)CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]",name),
            "Choose a short valid file stem")
    require(isinstance(mat,str) and mat.strip() and mat.isprintable() and len(mat)<=40,
            "Specify a short material label")
    z = data["teeth"]
    require(type(z) is int and 12<=z<=150,"This template supports 12..150 integer teeth")
    m,b,w,d = (data[key] for key in ("module_mm","helix_deg","width_mm","bore_mm"))
    shift, k = data.get("profile_shift",0), data.get("tip_shortening",0)
    key = data.get("keyway",{})
    if "keyway" in data:
        require(isinstance(key,dict) and set(key)=={"width_mm","depth_mm"},
                "keyway requires width_mm and depth_mm")
    kw, depth = key.get("width_mm",0),key.get("depth_mm",0)
    require(all(type(x) in (float,int) and math.isfinite(x) for x in (m,b,w,d,shift,k,kw,depth)),
            "Use finite numeric dimensions")
    require(-.8<=shift<=.8 and 0<=k<1+shift,
            "Use profile_shift in [-0.8,0.8] and tip_shortening in [0,1+profile_shift)")
    require(.5<=m<=20 and abs(b)<=35 and 1<=w<=500 and 1<=d<=2000,
            "Outside template range for module, helix angle, width or bore")
    require(all(abs(x-round(x,3))<1e-10 for x in (d,w)), "Bore/width use up to three decimals")
    beta = math.radians(b)
    c = math.cos(beta)
    at = math.atan(math.tan(math.pi/9)/c)
    r = m*z/(2*c)
    rb,ra,rf = r*math.cos(at), r+(1+shift-k)*m, r+(shift-1.25)*m
    require(d+.2 < 2*rf, "Bore including trial edit reaches the root")
    ceiling = d/2+depth
    if key:
        require(0<kw<d and depth>.1, "Keyway must start inside bore and clear the +0.2 mm trial edit")
        require(math.hypot(ceiling,kw/2)<rf, "A keyway corner reaches the root")
    twist = math.degrees(math.tan(beta)*w/r)
    require(abs(twist)<=90, "Sweep twists above 90 degrees need a sectional build")
    area,join,tip_thickness = _area(z,m,c,r,at,rb,ra,shift)
    cut = _key_area(d/2,kw,ceiling)
    trial_cut = _key_area((d+.2)/2,kw,ceiling)
    vol = (area-math.pi*d*d/4-cut)*w
    return dict(data, profile_shift=shift, tip_shortening=k, keyway=key,
                normal_pressure_deg=20, transverse_pressure_deg=math.degrees(at),
                join_mm=2*join, tip_tooth_mm=tip_thickness,
                pitch_tooth_mm=m*(math.pi/2+2*shift*math.tan(math.pi/9))/c,
                keyway_removed_mm3=cut*w,
                pitch_mm=2*r, tip_mm=2*ra, root_mm=2*rf, base_mm=2*rb,
                twist_deg=twist, hand=("right" if b>0 else "left" if b<0 else "spur"),
                estimated_volume_mm3=vol, trial_bore_mm=d+.2,
                trial_removed_mm3=(math.pi*((d+.2)**2-d*d)/4+trial_cut-cut)*w)


def prepare(src,run):
    data = json.loads(Path(src).read_text(encoding="utf-8-sig"))
    p = plan(data)
    run.mkdir(parents=True,exist_ok=False)
    for d in ("pack","trial"):
        (run/d).mkdir()
    (run/"input.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    return p


def header(p,literal):
    w,d,t = p["width_mm"], p["bore_mm"], p["tip_mm"]
    return f"""
static const char *stem = {literal(p["name"])}, *material = {literal(p["material"])};
static constexpr int teeth={p["teeth"]};
static constexpr double xn={p["profile_shift"]:.17g}, shorten={p["tip_shortening"]:.17g},
     keyWidth={p["keyway"].get("width_mm",0):.17g}, keyX={d/2+p["keyway"].get("depth_mm",0):.17g};
static constexpr double width={w:.3f}, mn={p["module_mm"]:.17g},
     beta={math.radians(p["helix_deg"]):.17g}, trial_bore={p["trial_bore_mm"]:.3f};
static Driver drivers[]={{{{"sWidth",width}},{{"sTip",{t:.17g}}},{{"sBore",{d:.3f}}}}};
static Vertex vertices[]={{
   {{0,{d/2:.4f},"fix_x",0}}, {{0,{t/2:.17g},"sTip/2",0}},
   {{width,{t/2:.17g},"sWidth",0}}, {{width,{d/2:.4f},"sBore/2",0}}
}};
"""


def _spline_samples(curve, points):
    """Evaluate the polynomial B-splines written by this STEP exporter with de Boor."""
    from bisect import bisect_right
    degree, ids, mult, knots = curve
    d = int(degree)
    poles = [points[i] for i in re.findall(r"#(\d+)", ids)]
    u = [float(x) for x,n in zip(knots.split(","),mult.split(",")) for _ in range(int(n))]
    require(len(u)==len(poles)+d+1 and 1<=d<=8,"Unexpected flank spline")
    for j in range(1,17):
        t = u[d]+(u[-d-1]-u[d])*j/17
        k = bisect_right(u,t)-1
        row = poles[k-d:k+1]
        for r in range(1,d+1):
            for i in range(d,r-1,-1):
                a,b = u[i+k-d],u[i+k+1-r]
                f = (t-a)/(b-a)
                row[i] = tuple(x+f*(y-x) for x,y in zip(row[i-1],row[i]))
        yield row[d]


def _check_bore(p,xyz,straight):
    """Check both end profiles and all four through-edges of a keyed opening."""
    if "shaft" in p:
        from pinion import check_steps
        return check_steps(p,xyz)
    radius = p["bore_mm"]/2
    key = p.get("keyway")
    if not key:
        radii = [math.hypot(x,y) for x,y,_ in xyz.values()]
        require(abs(min(radii)-radius)<.001, "Unexpected STEP bore")
        inner_limit = p.get("web",{}).get("hub_mm",p["root_mm"])/2
        require(all(abs(r-radius)<.001 or r>=inner_limit-.001 for r in radii),
                "Unexpected feature inside the hub or root circle")
        return {}
    h = key["width_mm"]/2
    start,stop = math.sqrt(radius**2-h**2),radius+key["depth_mm"]
    expected = [(x,y,z) for z in (0,p["width_mm"])
                for x,y in [(start,-h),(stop,-h),(stop,h),(start,h)]]
    ids = [min(xyz,key=lambda i: math.dist(pt,xyz[i])) for pt in expected]
    errors = [math.dist(pt,xyz[i]) for pt,i in zip(expected,ids)]
    require(len(set(ids))==8 and max(errors)<.001,"STEP keyway corners differ")
    ends = [(j+i,j+i+1) for j in (0,4) for i in range(3)]
    require(all(frozenset((ids[i],ids[j])) in straight
                for i,j in ends+[(i,i+4) for i in range(4)]),
            "STEP keyway edges not straight or not through")
    return dict(width_mm=xyz[ids[2]][1]-xyz[ids[1]][1],
                depth_mm=xyz[ids[1]][0]-radius,
                max_corner_error_mm=max(errors),through_edges=4)


def step_check(p,path):
    """Read this exporter's STEP topology and sampled teeth independently of the SDK log."""
    data = re.sub(r"\s+", "", path.read_text("latin1"))
    def entities(kind, fields):
        return re.findall(r"#(\d+)="+kind+r"\('(?:[^']|'')*',"+fields+r"\);",data)
    vertices = dict(entities("VERTEX_POINT",r"#(\d+)"))
    edges = entities("EDGE_CURVE",r"#(\d+),#(\d+),#(\d+),\.[FT]\.")
    splines = {i:values for i,*values in entities("B_SPLINE_CURVE_WITH_KNOTS",
               r"(\d+),\(([^()]*)\),[^()]*,\(([^()]*)\),\(([^()]*)\),[^()]*")}
    used = set(vertices.values())
    for _,ids,_,_ in splines.values():
        used.update(re.findall(r"#(\d+)",ids))
    points = {i:tuple(map(float,xyz.split(","))) for i,xyz in
              entities("CARTESIAN_POINT",r"\(([^()]*)\)") if i in used}
    verts = {i:(math.hypot(x,y),math.atan2(y,x),h) for i,n in vertices.items()
             for x,y,h in [points[n]]}
    z,m,b = p["teeth"], p["module_mm"], p["width_mm"]
    ra,rb = p["tip_mm"]/2, p["base_mm"]/2
    lines = {i for i,*_ in entities("LINE",r"#(\d+),#(\d+)")}
    straight = {frozenset((i,j)) for _,i,j,curve in edges if curve in lines}
    key = _check_bore(p,{i:points[n] for i,n in vertices.items()},straight)
    root = [r for r,_,h in verts.values() if abs(r-p["root_mm"]/2)<.001
            and min(abs(h),abs(h-b))<.001]
    require(len(root)>=4*z, "Missing STEP root endpoints")
    pitch,twist = math.tau/z,math.radians(p["twist_deg"])
    alpha = math.radians(p["transverse_pressure_deg"])
    half_pitch_tooth = (math.pi/2+2*p.get("profile_shift",0)*math.tan(math.pi/9))/z
    def half(r):
        a = math.acos(rb/r)
        return half_pitch_tooth - (math.tan(a)-a) + (math.tan(alpha)-alpha)
    tip_ids, profile_errors, phase_errors = {},[],[]
    for _,i,j,curve in edges:
        if verts[i][0] < verts[j][0]:
            i,j = j,i
        r,t,h = verts[i]
        r0,_,h0 = verts[j]
        if abs(r-ra)>.001 or abs(h-h0)>.001 or r0<rb or r0>ra-.2*m:
            continue
        if "join_mm" in p:
            require(abs(r0-p["join_mm"]/2)<.001, "STEP involute junction mismatch")
        end = int(h>b/2)
        face = (end-.5)*twist
        k = round((t-face)/pitch)
        center = face+k*pitch
        side = 1 if t>center else -1
        phase_errors.append(ra*abs(t-center-side*half(ra)))
        require(abs(h-end*b)<.001 and curve in splines, "Missing STEP end flank spline")
        tip_ids[i] = (end,k%z,side)
        for x,y,h1 in _spline_samples(splines[curve],points):
            r1,t1 = math.hypot(x,y),math.atan2(y,x)
            require(rb<=r1<=ra+.001 and abs(h-h1)<.001,"Unexpected flank sample")
            profile_errors.append(r1*abs(math.remainder(t1-center-side*half(r1),math.tau)))
    require(len(tip_ids)==len(set(tip_ids.values()))==4*z, "Incomplete STEP tooth flanks")
    turns=[]
    for _,i,j,_ in edges:
        if i in tip_ids and j in tip_ids and tip_ids[i][0]!=tip_ids[j][0]:
            if tip_ids[i][0]:
                i,j = j,i
            require(tip_ids[i][1:]==tip_ids[j][1:], "Unexpected tip edge")
            turns.append(math.remainder(verts[j][1]-verts[i][1],math.tau))
    require(len(turns)>=z, "Too few connected STEP tip edges")
    twist_error = max(ra*abs(v-twist) for v in turns)
    require(max(max(phase_errors),max(profile_errors),twist_error)<.02,
            "STEP flank profile, phase or twist mismatch")
    mean = sum(turns)/len(turns)
    if twist:
        require(all(twist*t>0 for t in turns), "STEP helix hand unresolved")
    return dict(teeth_per_end=len(tip_ids)//4,profile_samples=len(profile_errors),
                root_mm=2*sum(root)/len(root),keyway=key,
                max_phase_error_mm=max(phase_errors),max_profile_error_mm=max(profile_errors),
                tip_edges=len(turns),twist_deg=math.degrees(mean),max_twist_error_mm=twist_error,
                helix_deg=math.degrees(math.atan(mean*p["pitch_mm"]/(2*b))))


def verify(info,run,rows):
    p=info
    result={}
    cuts=[row for row in rows if row[0]=="cut"]
    keys=[row for row in rows if row[0]=="keyway"]
    require(len(keys)==int(bool(p.get("keyway"))),"Unexpected keyway cut count")
    if keys:
        _,kw,end,removed=keys[0]
        require(abs(float(kw)-p["keyway"]["width_mm"])<1e-6
                and abs(float(end)-p["bore_mm"]/2-p["keyway"]["depth_mm"])<1e-6
                and math.isclose(float(removed),p["keyway_removed_mm3"],rel_tol=.002,abs_tol=.01),
                "Native keyway removal differs from the rectangle minus bore overlap")
        result["keyway_removed_mm3"]=float(removed)
    require(len(cuts)==1 and int(cuts[0][1])==p["teeth"] and
            abs(float(cuts[0][2])-p["twist_deg"])<1e-7 and
            abs(float(cuts[0][3])-p["pitch_mm"])<1e-7,"Unexpected gear construction")
    for phase in ("nominal","edited","restored"):
        measures=[row for row in rows if row[:2]==["measure",phase]]
        require(len(measures)==1,"Missing single-body readback: "+phase)
        _,_,lo,hi,span,vol,nfaces,nfeatures,material=measures[0]
        names=[row[2] for row in rows if row[:2]==["feature",phase]]
        drivers={row[2]:float(row[3]) for row in rows if row[:2]==["driver",phase]}
        edited=phase=="edited"
        expected={"sBore":p["trial_bore_mm"] if edited else p["bore_mm"],
                  "sWidth":p["width_mm"],"sTip":p["tip_mm"]}
        require(all(k in drivers and abs(drivers[k]-v)<1e-6 for k,v in expected.items()),
                "Driver mismatch: "+phase)
        want=p["estimated_volume_mm3"]-(p["trial_removed_mm3"] if edited else 0)
        require(abs(float(lo))<.001 and abs(float(hi)-p["width_mm"])<.001
                and math.isclose(float(vol),want,rel_tol=5e-4)
                and int(nfaces)>=4*p["teeth"] and material==p["material"]
                and int(nfeatures)==len(names)>=3 and "FtPtnFtr" in names
                and (not p["keyway"] or names[-1]=="FtAllBox"),
                "Unexpected geometry or feature count: "+repr(measures[0]))
        result[phase]=dict(variables_mm=drivers,features=names,faces=int(nfaces),
                           volume_mm3=float(vol), x_span_mm=float(span))
    require(result["nominal"]==result["restored"],"Nominal gear changed in trial")
    removed=result["nominal"]["volume_mm3"]-result["edited"]["volume_mm3"]
    require(math.isclose(removed,p["trial_removed_mm3"],rel_tol=.002,abs_tol=.01),
            "Changed bore did not remove expected volume")
    for f in [run/"pack"/(p["name"]+ext) for ext in (".Z3PRT",".stp")]+[run/"trial"/"Variant.Z3PRT"]:
        require(f.is_file() and f.stat().st_size, "Missing output: "+str(f))
    result["step"]=step_check(p,run/"pack"/(p["name"]+".stp"))
    result.update(teeth_spec=p["teeth"],hand_spec=p["hand"],trial_removed_mm3=removed)
    return result
