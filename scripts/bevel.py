"""Straight bevel blank and projected spherical involute. Common apex at (0,0,0)."""
import json
from math import (acos, asin, atan, atan2, cos, degrees, hypot, isclose, pi,
                  remainder, sin, sqrt, tan, tau)
from pathlib import Path
import re

from turned import dimension
from gear import require, _spline_samples


class Profile:
    def __init__(self, p):
        self.z, self.m = p["teeth"], p["module_mm"]
        self.d = atan2(self.z, p["mate_teeth"])
        self.c, self.s = cos(self.d), sin(self.d)
        self.R = self.m*hypot(self.z, p["mate_teeth"])/2
        self.k = 1-p["width_mm"]/self.R
        self.db = asin(self.s*cos(pi/9))
        self.hb = self.R*tan(self.db-self.d)
        self.hf, self.rho = 1.2*self.m, p["root_fillet_mm"]
        self.pitch_half = (pi/2-p["thinning_mm"]/self.m)/self.z
        self.rv = self.R*tan(self.d)
        self.center = self.rv-self.hf+self.rho
        self.join, self.tc = self.blend()

    def point(self, h, scale=1):
        return (scale*(self.R*self.c-h*self.s), scale*(self.R*self.s+h*self.c))

    def inv(self, a):
        t = acos(min(1., cos(a)/cos(self.db)))
        return t/sin(self.db)-atan2(sin(t), sin(self.db)*cos(t))

    def flank(self, h):
        return self.pitch_half+self.inv(self.d)-self.inv(self.d+atan(h/self.R))

    def blend(self):
        """Tangency to the spherical flank or its constant-longitude continuation."""
        lo, hi = -self.hf, 0.
        for _ in range(65):
            h = (lo+hi)/2
            v = self.rv+h
            a = self.d+atan(h/self.R)
            deriv = -sqrt(max(0.,sin(a)**2-sin(self.db)**2))/(sin(a)*sin(self.db))
            slope = v*self.c*deriv*self.R/(self.R**2+h*h)
            dy = self.rho/hypot(1., slope)
            dx = v-slope*dy
            if hypot(dx,dy)>self.center:
                hi = h
            else:
                lo = h
        require(abs(hypot(dx,dy)-self.center)<1e-8 and -self.hf<h<0,
                "No tangent root blend for this fillet")
        return h,self.c*self.flank(h)+atan2(dy,dx)

    def half(self,h):
        if h>=self.join:
            return self.flank(h)
        r = self.rv+h
        a = (r*r+self.center**2-self.rho**2)/(2*r*self.center)
        return (self.tc-acos(max(-1.,min(1.,a))))/self.c

    def cutter(self):
        # Project the angular tooth space to the plane normal to the pitch ray.
        h0,h1 = -self.hf,self.m*1.0625
        gap0 = pi/self.z-self.tc/self.c
        gap1 = pi/self.z-self.half(h1)
        require(0<gap0<gap1<pi/self.z, "Overlapping root blends or pointed tips")

        def project(h, angle):
            z,r = self.point(h)
            L = z*self.c+r*cos(angle)*self.s
            return (r*cos(angle)*self.c-z*self.s)/L, r*sin(angle)/L, L

        def edge(h,sign):
            return project(h,sign*(pi/self.z-self.half(h)))

        curves = []
        for sign in (-1,1):
            root = [project(h0,sign*gap0)]
            for i in range(1,25):
                root.append(edge(h0+(self.join-h0)*(1-cos(i*pi/48)),sign))
            curves.append(root)
            if self.join<self.hb:
                require((self.hb-self.join)*self.k>.01,"Too short a base extension")
                curves.append([edge(self.join+(self.hb-self.join)*i/8,sign) for i in range(9)])
            t0 = acos(min(1.,cos(self.d+atan(max(self.join,self.hb)/self.R))/cos(self.db)))
            t1 = acos(cos(self.d+atan(h1/self.R))/cos(self.db))
            flank = [curves[-1][-1]]
            for i in range(1,41):
                a = acos(cos(self.db)*cos(t0+(t1-t0)*i/40))
                flank.append(edge(self.R*tan(a-self.d),sign))
            flank[-1] = project(h1,sign*gap1)
            curves.append(flank)
        for h,g in ((h0,gap0),(h1,gap1)):
            curves.append([project(h,g*(i/8-1)) for i in range(17)])
        start = self.k*min(p[2] for curve in curves for p in curve)-.075*self.m
        end = self.R+.075*self.m
        require(start>0 and 2*gap0*self.point(h0,self.k)[1]>.04, "Insufficient tooth-space width")
        return start,end,[[(x*start,y*start) for x,y,_ in curve] for curve in curves]

    def removed_volume(self):
        # Cylindrical volume between the two back cones, parameterized by h and scale.
        dh = (self.m+self.hf)/8192
        total = 0.
        for j in range(8192):
            h = -self.hf+dh*(j+.5)
            total += self.point(h)[1]*(pi/self.z-self.half(h))
        return 2*self.z*self.R*(1-self.k**3)/3*total*dh


def plan(data):
    keys = {"teeth","mate_teeth","module_mm","width_mm","bore_mm",
            "root_fillet_mm","thinning_mm","backing_mm"}
    require(isinstance(data,dict) and set(data)==keys|{"name","material"},
            "Use exactly the fields in assets/bevel.json")
    name,mat = data["name"],data["material"]
    require(isinstance(name,str) and re.fullmatch(r"[\w-]{1,40}",name)
            and not re.fullmatch(r"(?i)CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]",name),
            "Choose a short valid file stem")
    require(isinstance(mat,str) and mat.strip() and mat.isprintable() and len(mat)<=40,
            "Specify a short material label")
    for k in ("teeth","mate_teeth"):
        require(type(data[k]) is int and 16<=data[k]<=100,"Use integer tooth counts 16..100")
    p = dict(data)
    for k in keys-{"teeth","mate_teeth"}:
        p[k] = dimension(data[k],allow_zero=k=="thinning_mm")
    z,m,d = p["teeth"],p["module_mm"],p["bore_mm"]
    require(1<=m<=12 and .15*m<=p["root_fillet_mm"]<=.6*m and
            p["thinning_mm"]<=.1*m and .1*m<=p["backing_mm"]<=4*m and d>=1,
            "Unsupported module, fillet, per-gear thinning, backing thickness or bore")
    g = Profile(p)
    require(20<=degrees(g.d)<=70 and m<=p["width_mm"]<=g.R/3,
            "Template requires pitch angle 20..70 deg and width m..R/3")
    toe,heel = g.point(-g.hf,g.k),g.point(-g.hf)
    back = heel[0]+p["backing_mm"]
    trial = round(d+.2,3)
    require(trial/2+.1*m<toe[1],"Trial bore reaches the small-end root")
    blank = [(toe[0],d/2),toe,g.point(m,g.k),g.point(m),heel,(back,heel[1]),(back,d/2)]
    # First moment of the revolved polygon about the axis.
    volume = abs(sum((u*y-x*v)*(v+y) for (u,v),(x,y) in zip(blank,blank[1:]+blank[:1])))*pi/3
    start,end,curves = g.cutter()
    return dict(**p, pressure_deg=20, shaft_angle_deg=90, pitch_mm=m*z,
                pitch_angle_deg=degrees(g.d), base_angle_deg=degrees(g.db),
                outer_cone_mm=g.R, inner_cone_mm=g.R*g.k, outer_tip_mm=2*blank[3][1],
                outer_root_mm=2*heel[1], pitch_thickness_mm=m*pi/2-p["thinning_mm"],
                section_zr_mm=blank, sweep_start_mm=start, sweep_end_mm=end,
                curve_count=len(curves), blank_volume_mm3=volume,
                estimated_volume_mm3=volume-g.removed_volume(), trial_bore_mm=trial,
                trial_removed_mm3=pi*(trial*trial-d*d)*(back-toe[0])/4)


def prepare(src,run):
    data = json.loads(Path(src).read_text(encoding="utf-8-sig"))
    p = plan(data)
    run.mkdir(parents=True,exist_ok=False)
    for directory in ("pack","trial"):
        (run/directory).mkdir()
    (run/"input.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    return p


def drivers(p):
    pts = p["section_zr_mm"]
    return dict(sBore=p["bore_mm"],sToe=pts[1][0],sToeR=pts[1][1],
                sTipToe=pts[2][0],sTipToeR=pts[2][1],sTipHeel=pts[3][0],
                sTipHeelR=pts[3][1],sHeel=pts[4][0],sHeelR=pts[4][1],
                sBacking=p["backing_mm"])


def header(p,literal):
    profile = Profile(p)
    start,end,curves = profile.cutter()
    data = ',\n'.join('{%d,{%s}}'%(len(c),','.join('{%.17g,%.17g}'%(x,y)
                           for x,y in c)) for c in curves)
    dims = [('sToe',''),('','sToeR'),('sTipToe','sTipToeR'),('sTipHeel','sTipHeelR'),
            ('sHeel','sHeelR'),('sHeel+sBacking',''),('','sBore/2')]
    vertices = ',\n'.join('{%.17g,%.17g,"%s","%s",0}'%(x,y,u,v)
            for (x,y),(u,v) in zip(p["section_zr_mm"],dims))
    variables = ','.join('{"%s",%.17g}'%(k,v) for k,v in drivers(p).items())
    return f"""
static const char *stem={literal(p["name"])}, *material={literal(p["material"])};
static constexpr int teeth={p['teeth']};
static constexpr double cone={profile.d:.17g}, pitch={p['pitch_mm']:.17g},
    start={start:.17g}, finish={end:.17g}, trial_bore={p['trial_bore_mm']:.3f};
static Driver drivers[]={{{variables}}};
static Vertex vertices[]={{{vertices}}};
static Curve curves[]={{{data}}};
"""


def step_check(p,path):
    """Check both conical ends in STEP using radius, generator, height and longitude."""
    data = re.sub(r"\s+","",path.read_text("latin1"))
    require(data.count("=MANIFOLD_SOLID_BREP(")==1,"Expected a single exported STEP solid")

    def entities(kind,fields):
        return re.findall(r"#(\d+)="+kind+r"\('(?:[^']|'')*',"+fields+r"\);",data)

    vertices = dict(entities("VERTEX_POINT",r"#(\d+)"))
    edges = entities("EDGE_CURVE",r"#(\d+),#(\d+),#(\d+),\.[FT]\.")
    splines = {i:fields for i,*fields in entities("B_SPLINE_CURVE_WITH_KNOTS",
               r"(\d+),\(([^()]*)\),[^()]*,\(([^()]*)\),\(([^()]*)\),[^()]*")}
    used = set(vertices.values())
    for _,ids,_,_ in splines.values():
        used.update(re.findall(r"#(\d+)",ids))
    points = {i:tuple(map(float,xyz.split(","))) for i,xyz in
              entities("CARTESIAN_POINT",r"\(([^()]*)\)") if i in used}
    g = Profile(p)
    pitch = tau/g.z

    def polar(xyz):
        x,y,z = xyz
        r = hypot(x,y)
        L = z*g.c+r*g.s
        require(L>0,"Unexpected STEP edge behind the cone apex")
        return L,(r*g.c-z*g.s)*g.R/L,atan2(y,x),r

    pos = {i:polar(points[key]) for i,key in vertices.items()}
    tips,phase,samples,ends = {},[],[],[]
    for _,i,j,k in edges:
        if pos[i][1]<pos[j][1]:
            i,j = j,i
        L,h,a,r = pos[i]
        if abs(h-g.m)>.01 or abs(L-pos[j][0])>.01 or pos[j][1]>.1*g.m:
            continue
        require(k in splines,"Missing STEP working flank spline")
        index = round(a/pitch)
        sign = 1 if a>index*pitch else -1
        end = int(L>g.R*(g.k+1)/2)
        target = g.R if end else g.R*g.k
        tips[i] = (end,index%g.z,sign)
        phase.append(r*abs(a-index*pitch-sign*g.half(g.m)))
        ends.extend([abs(L-target),abs(h-g.m)])
        for xyz in _spline_samples(splines[k],points):
            L1,h1,a1,r1 = polar(xyz)
            ends.append(abs(L1-target))
            require(max(g.join,g.hb)-.02<=h1<=g.m+.02,"STEP working flank exceeds height limits")
            samples.append(r1*abs(remainder(a1-index*pitch-sign*g.half(h1),tau)))
    require(len(tips)==len(set(tips.values()))==4*g.z,"Incomplete STEP bevel tooth flanks")
    ray_errors = []
    for _,i,j,_ in edges:
        if i in tips and j in tips and tips[i][0]!=tips[j][0]:
            require(tips[i][1:]==tips[j][1:],"Tip runs between different teeth")
            ray_errors.append(max(pos[i][3],pos[j][3])*abs(remainder(pos[i][2]-pos[j][2],tau)))
    require(len(ray_errors)==2*g.z,"Missing generators at tooth tips")
    require(max(phase+samples+ends+ray_errors)<.02,
            "STEP bevel error exceeds 0.02 mm, phase/profile/end/generator %r" %
            ([max(s) for s in (phase,samples,ends,ray_errors)],))
    return dict(teeth_per_end=len(tips)//4,profile_samples=len(samples),
                max_phase_error_mm=max(phase),max_profile_error_mm=max(samples),
                max_end_error_mm=max(ends),tip_edges=len(ray_errors),
                max_generator_error_mm=max(ray_errors))


def verify(p,run,rows):
    result = {}
    g = Profile(p)
    cut = [row for row in rows if row[0]=="cut"]
    require(len(cut)==1 and int(cut[0][1])==g.z and abs(float(cut[0][2])-g.d)<1e-7
            and abs(float(cut[0][3])-p["pitch_mm"])<1e-7
            and abs(float(cut[0][4])-p["sweep_end_mm"]/p["sweep_start_mm"])<1e-7,
            "Unexpected bevel operation")
    require(any(row[:2]==["sketch","1"] for row in rows),"Blank sketch not constrained")
    section = p["section_zr_mm"]
    for phase in ("nominal","edited","restored"):
        measures = [row for row in rows if row[:2]==["measure",phase]]
        require(len(measures)==1, "Missing single-body readback: "+phase)
        _,_,lo,hi,span,vol,faces,nfeatures,material = measures[0]
        names = [row[2] for row in rows if row[:2]==["feature",phase]]
        values = {row[2]:float(row[3]) for row in rows if row[:2]==["driver",phase]}
        expected = drivers(p)
        want = p["estimated_volume_mm3"]
        if phase=="edited":
            expected["sBore"] = p["trial_bore_mm"]
            want -= p["trial_removed_mm3"]
        require(values.keys()==expected.keys() and all(abs(values[k]-v)<1e-6 for k,v in expected.items()),
                "Driver mismatch: "+phase)
        require(abs(float(lo)-section[2][0])<.01 and abs(float(hi)-section[-1][0])<.01
                and isclose(float(vol),want,rel_tol=5e-4)
                and int(faces)>=4*g.z and material==p["material"]
                and int(nfeatures)==len(names)
                and names==["FtAllRev","CdLn2Pts","FtAllSwp1","FtPtnFtr"],
                "Unexpected geometry or feature count: "+repr(measures[0]))
        result[phase] = dict(variables_mm=values,features=names,faces=int(faces),
                             volume_mm3=float(vol),x_span_mm=float(span))
    require(result["nominal"]==result["restored"],"Nominal bevel gear changed in trial")
    removed = result["nominal"]["volume_mm3"]-result["edited"]["volume_mm3"]
    require(isclose(removed,p["trial_removed_mm3"],rel_tol=.002,abs_tol=.01),
            "Bore edit did not remove expected volume")
    for path in [run/"pack"/(p["name"]+ext) for ext in (".Z3PRT",".stp")]+[run/"trial"/"Variant.Z3PRT"]:
        require(path.is_file() and path.stat().st_size,"Missing output: "+str(path))
    result["step"] = step_check(p,run/"pack"/(p["name"]+".stp"))
    result.update(teeth_spec=g.z,pitch_angle_deg=degrees(g.d),trial_removed_mm3=removed)
    return result
