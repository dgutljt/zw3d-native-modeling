"""Read-only catalogue, geometry and synthetic readback tests. No SDK launch."""
import math
import unittest

import bearing


class BearingTests(unittest.TestCase):
    def test_catalogue(self):
        self.assertEqual(len(bearing.find()),60)
        self.assertEqual([m["model"] for m in bearing.find(bore=40)],["6008","6208","6308"])
        self.assertEqual(bearing.find(model="6218"),[
            dict(model="6218",bore_mm=90,od_mm=160,width_mm=30)])
        self.assertEqual(bearing.find(bore=40,od=90,width=23,series="63")[0]["model"],"6308")
        self.assertEqual(bearing.find(bore=41),[])
        for k in (None,6208,"6208/C3","6208-2RS","7208","xxxx"):
            with self.assertRaises(ValueError):
                bearing.plan({"model":k})
        for key,val in [("material","\n"),("name","../escape"),("name","COM2"),
                        ("bore_mm",20),("series","62")]:
            with self.assertRaises(ValueError):
                bearing.plan({"model":"6208",key:val})

    def test_clearance_all_sizes(self):
        for row in bearing.find():
            p=bearing.plan({"model":row["model"]})
            self.assertEqual(p["od_mm"],row["od_mm"])
            self.assertGreater(p["minimum_neighbor_gap_mm"],0)
            self.assertGreater(p["groove_r_mm"],p["ball_r_mm"])
            self.assertGreater(p["width_mm"],2*p["groove_r_mm"])
            self.assertGreater(p["pitch_r_mm"]-p["groove_r_mm"],p["trial_bore_mm"]/2)
            self.assertLess(p["pitch_r_mm"]+p["groove_r_mm"],p["od_mm"]/2)
            self.assertGreater(p["outer_volume_mm3"],0)
            self.assertGreater(p["inner_volume_mm3"],p["trial_removed_mm3"])
            self.assertAlmostEqual(p["trial_removed_mm3"],
                                   math.pi*p["width_mm"]*(.1*p["bore_mm"]+.01))

    def test_race_volumes(self):
        # Compare the circular segment integration with direct axisymmetric slices.
        p=bearing.plan({"model":"6208"})
        P=30
        G=6.12
        n=16000
        dz=18/n
        inner=outer=0.
        for j in range(n):
            z=(j+.5)*dz-9
            offset=max(4.38,math.sqrt(max(0,G*G-z*z)))
            inner+=math.pi*dz*((P-offset)**2-20**2)
            outer+=math.pi*dz*(40**2-(P+offset)**2)
        self.assertAlmostEqual(inner,p["inner_volume_mm3"],places=4)
        self.assertAlmostEqual(outer,p["outer_volume_mm3"],places=4)

    def test_step_readback(self):
        p=bearing.plan({"model":"6208"})
        # Synthetic entity subset using the same analytic geometry as the STEP exporter.
        lines=["#1=MANIFOLD_SOLID_BREP('S1',#2);"]*15
        def place(kind,x,y,z,*params):
            i=len(lines)+100
            tail="".join(","+str(v) for v in params)
            lines.extend([f"#{i}=CARTESIAN_POINT('',({x},{y},{z}));",
                          f"#{i+1}=AXIS2_PLACEMENT_3D('',#{i},#1,#2);",
                          f"#{i+2}={kind}('',#{i+1}{tail});"])
        for z in (0,0,18,18):
            place("PLANE",0,0,z)
        for r in (20,25.62,34.38,40):
            place("CYLINDRICAL_SURFACE",0,0,0,r)
        for _ in range(2):
            place("TOROIDAL_SURFACE",0,0,9,30,6.12)
        for j in range(13):
            a=math.tau*j/13
            place("SPHERICAL_SURFACE",30*math.cos(a),30*math.sin(a),9,6)
        data="\n".join(lines).encode()
        self.assertEqual(bearing._step(p,data),15)
        for fragment in (b",6.12);",b",20);",b",6);",b",18));"):
            with self.assertRaises(ValueError):
                bearing._step(p,data.replace(fragment,b",99));" if fragment.endswith(b"));") else b",99);",1))

    def test_solid_readback(self):
        p=bearing.plan({"model":"6208"})
        rows=[]
        def add(vol,center,half):
            box=[v+sign*h for sign in (-1,1) for v,h in zip(center,half)]
            rows.append(["body","nominal",str(len(rows)),str(vol),*map(str,box)])
        add(p["inner_volume_mm3"],[0,0,9],[25.62,25.62,9])
        add(p["outer_volume_mm3"],[0,0,9],[40,40,9])
        for j in range(p["balls"]):
            angle=math.tau*j/p["balls"]
            add(p["ball_volume_mm3"], [30*math.cos(angle),30*math.sin(angle),9], [6,6,6])
        got=bearing._check_bodies(p,rows[::-1],False)
        self.assertAlmostEqual(got["rolling_elements_mm3"],p["balls"]*p["ball_volume_mm3"])
        with self.assertRaises(ValueError):
            bearing._check_bodies(p,rows,True)
        with self.assertRaises(ValueError):
            bearing._check_bodies(p,rows[:-1],False)
        rows[-1][-1]="15.2"
        with self.assertRaises(ValueError):
            bearing._check_bodies(p,rows,False)


if __name__=="__main__":
    unittest.main()
