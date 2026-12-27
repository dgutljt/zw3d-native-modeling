"""V5B synthetic checks. No pre-existing project, ZW3D or network needed."""
import json
import math
from pathlib import Path
import unittest

import assemble
import differential
import features
import gear
import involute
import pinion
import profile_edges
import splitcase
import webgear


def sample(name):
    return json.loads((Path(__file__).resolve().parent.parent/"assets"/(name+".json")).read_text("utf-8-sig"))


class AdvancedTests(unittest.TestCase):
    def test_tangent_outline(self):
        # Hull of equal-radius disks is an exact stadium. The middle disk is hidden.
        for delta in (0,8.2):
            for x,y in ((90,0),(0,-90),(54,72)):
                disks=[(3.,5.,21.),(3+x,5+y,21.),(3+x/2,5+y/2,15.)]
                loop,area,locations=splitcase._outline(disks,delta,10)
                R=21+delta
                self.assertAlmostEqual(area,math.pi*R**2+180*R)
                self.assertGreaterEqual(len(loop),6)
                for a,b in locations:
                    f=max(0,min(1,((a-3)*x+(b-5)*y)/8100))
                    self.assertAlmostEqual(math.hypot(a-3-f*x,b-5-f*y),R,places=5)
        path,area,_=splitcase._outline([(4,0,14),(0,0,20)],3)
        self.assertEqual(len(path),4)
        self.assertAlmostEqual(area,math.pi*23**2)

    def test_case_plan(self):
        s=sample("splitcase")
        p=splitcase.plan(s)
        self.assertEqual(p["seat_z_mm"],[[-18,0],[70,88]])
        self.assertEqual(p["bolt_z_mm"],[-6,6])
        self.assertEqual(len(p["dowel_xy_mm"]),2)
        self.assertEqual(len(p["bolt_xy_mm"]),8)
        self.assertEqual(p["seat_bores_mm"],[42,47,55])
        for role,n in (("body",22),("cover",20)):
            q=p[role]
            self.assertEqual(len(q["steps"]),n)
            self.assertEqual(q["trial_mm"],{"Seat1":42.2})
            expect=q["expected"]
            self.assertAlmostEqual(expect["volume_mm3"]-expect["trial_volume_mm3"],
                                   math.pi*(42.2**2-42**2)*18/4)
            self.assertIn("loopPoints",features.header(q,json.dumps))
        s["axes"][1]["y_mm"]=55
        q=splitcase.plan(s)
        self.assertGreater(q["cavity_area_mm2"],p["cavity_area_mm2"])

    def test_case_reject(self):
        s=sample("splitcase")
        for changes in (dict(axes=s["axes"][:1]),dict(seat_mm=6),dict(wall_mm=-2),
                        dict(axes=[s["axes"][0]]*2),dict(bolt_count=100),dict(gap_mm=0)):
            with self.assertRaises(ValueError):
                splitcase.plan(dict(s,**changes))

    def test_web_volume(self):
        s=sample("webgear")
        p=webgear.plan(s)
        w=s.pop("web")
        g=gear.plan(s)
        self.assertAlmostEqual(g["estimated_volume_mm3"]-p["estimated_volume_mm3"],
                               math.pi*((62**2-26**2)*14+6*11**2*10))
        self.assertEqual(p["trial_removed_mm3"],g["trial_removed_mm3"])
        self.assertEqual(webgear.plan(s)["web"]["hole_count"],6)
        self.assertIn("holeN=6",webgear.header(p,json.dumps))
        s.update(keyway={"width_mm":8,"depth_mm":3.5},helix_deg=12,profile_shift=.1)
        alt=webgear.plan(dict(s,web=w))
        self.assertGreater(alt["keyway_removed_mm3"],0)
        self.assertGreater(alt["twist_deg"],0)

    def test_web_reject(self):
        s=sample("webgear")
        for change in (dict(hole_mm=48),dict(hole_count=24),dict(hole_pcd_mm=123),
                       dict(thickness_mm=24),dict(hub_mm=31),dict(rim_inner_mm=142)):
            with self.assertRaises(ValueError):
                webgear.plan(dict(s,web=dict(s["web"],**change)))

    def test_circle_edges(self):
        class Export:
            def read_text(self,encoding):
                return """#1=MANIFOLD_SOLID_BREP('',#10);
                #2=CARTESIAN_POINT('',(1.,-2.,4.)); #3=AXIS2_PLACEMENT_3D('',#2,#7,#8);
                #4=CIRCLE('',#3,3.); #5=EDGE_CURVE('',#11,#12,#4,.T.);
                #6=CIRCLE('',#3,30.);"""
        self.assertEqual(profile_edges.verify(Export(),[(1,-2,4,3)])["circles_checked"],1)
        with self.assertRaises(ValueError):
            profile_edges.verify(Export(),[(1,-2,4,30)])

    def test_pinion(self):
        s=sample("pinion")
        p=webgear.plan(s)
        self.assertEqual(p["z_extent_mm"],[-64,80])
        self.assertEqual(p["trial_parameter"],"sRLen1")
        self.assertAlmostEqual(p["trial_growth_mm3"],math.pi*300)
        self.assertIn("INTEGRAL_PINION",webgear.header(p,json.dumps))
        hollow=webgear.plan(dict(s,bore_mm=8))
        self.assertAlmostEqual(p["estimated_volume_mm3"]-hollow["estimated_volume_mm3"],math.pi*16*144)
        xyz={i:(0,r,z) for i,(z,r,_) in enumerate(p["meridian"])}
        self.assertEqual(pinion.check_steps(p,xyz)["max_step_error_mm"],0)
        del xyz[1]
        with self.assertRaises(ValueError):
            pinion.check_steps(p,xyz)
        with self.assertRaises(ValueError):
            webgear.plan(dict(s,bore_mm=21))
        with self.assertRaises(ValueError):
            webgear.plan(dict(s,web={}))

    def test_involute_geometry(self):
        p=involute.plan(sample("involute"))
        self.assertEqual(p["engagement_length_mm"],34)
        self.assertAlmostEqual(p["design_clearance"]["major_radial_mm"],.2)
        self.assertAlmostEqual(p["design_clearance"]["minor_radial_mm"],.2)
        self.assertAlmostEqual(p["design_clearance"]["per_flank_mm"],.05)
        for role in ("shaft","hub"):
            q=p[role]
            self.assertIn("pointCount=33",involute.header(q,json.dumps))
            # Independent midpoint quadrature of the tooth sector.
            a,b,base=q["minor_mm"]/2,q["major_mm"]/2,q["base_mm"]/2
            n=4096
            dr=(b-a)/n
            total=math.pi*a*a
            for i in range(n):
                r=a+dr*(i+.5)
                t=math.acos(base/r)
                total+=2*r*(q["half_constant_rad"]-math.tan(t)+t)*dr*q["teeth"]
            if role=="hub":
                total=math.pi*29**2-total
            self.assertAlmostEqual(total,q["area_mm2"],places=5)
            for x,y in q["flanks"][0]:
                theta=math.acos(base/math.hypot(x,y))
                phi=math.atan2(y,x)
                if role=="hub":
                    phi=-phi
                self.assertAlmostEqual(phi+math.tan(theta)-theta,q["half_constant_rad"])

    def test_involute_limits(self):
        s=sample("involute")
        for change in (dict(teeth=8,pressure_deg=20),dict(flank_mm=0),dict(radial_mm=0),
                       dict(pressure_deg=12),dict(hub_z_mm=60),dict(hub=dict(s["hub"],od_mm=40))):
            with self.assertRaises(ValueError):
                involute.plan(dict(s,**change))

    def test_differential(self):
        for count in (2,4):
            p=differential.plan(sample("bevel_pair"),count)
            layout=p["layout"]
            a=assemble.plan(p["assembly"])
            components=a["assemblies"][a["root"]]
            self.assertEqual(len(components),count+2)
            self.assertEqual(components[0]["matrix"][10],1)
            self.assertEqual(components[1]["matrix"][10],-1)
            for i,comp in enumerate(components[2:]):
                self.assertAlmostEqual(comp["matrix"][2],math.cos(i*math.tau/count))
                self.assertAlmostEqual(comp["matrix"][6],math.sin(i*math.tau/count))
            curve=differential.speeds(layout,120,80)
            self.assertEqual(curve["right_rpm"],160)
            self.assertEqual(curve["planet_relative_abs_rpm"],75)
        self.assertEqual([p["spin_deg"] for p in layout["planet_phases"]],[0,11.25,0,11.25])
        with self.assertRaises(ValueError):
            differential.plan(sample("bevel_pair"),3)


if __name__=="__main__":
    unittest.main()
