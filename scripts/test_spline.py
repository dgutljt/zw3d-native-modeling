"""Offline spline geometry and STEP topology checks."""
from copy import deepcopy
import json
import math
from pathlib import Path
import unittest

import spline


def corners(p):
    # Exact nominal landmarks in local orthogonal coordinates.
    vertices, edges = {},set()
    for j in range(p["teeth"]):
        phi=math.tau*j/p["teeth"]
        c,s=math.cos(phi), math.sin(phi)
        for sign in (-1,1):
            for ring,diam in enumerate((p["minor_mm"],p["major_mm"])):
                y=sign*p["width_mm"]/2
                x=math.sqrt((diam/2)**2-y*y)
                for end,z in enumerate((0.,p["length_mm"])):
                    key=(j,sign,ring,end)
                    vertices[key]=(x*c-y*s,x*s+y*c,z)
                    edges.add(frozenset([key,(j,sign,ring,1-end)]))
                    edges.add(frozenset([key,(j,sign,1-ring,end)]))
    return vertices,edges


class SplineTests(unittest.TestCase):
    def setUp(self):
        self.spec=json.loads((Path(__file__).resolve().parent.parent/"assets/spline.json").read_text("utf8"))
        self.plan=spline.plan(self.spec)

    def test_pair(self):
        p=self.plan
        self.assertAlmostEqual(p["design_clearance"]["per_flank_mm"],.04)
        self.assertAlmostEqual(p["design_clearance"]["major_radial_mm"],.15)
        self.assertAlmostEqual(p["design_clearance"]["minor_radial_mm"],.1)
        self.assertAlmostEqual(p["design_clearance"]["engagement_height_mm"],1.9)
        self.assertEqual(p["engagement_length_mm"],34)
        self.assertEqual(spline.plan(dict(self.spec,hub_z_mm=-10))["engagement_length_mm"],24)
        a,b=p["assembly"]["assemblies"][p["root"]]
        self.assertEqual(a["matrix"][3::4],[0,0,0])
        self.assertEqual(b["matrix"][3::4],[0,0,12])
        self.assertEqual(a["matrix"][:11],b["matrix"][:11])
        self.assertEqual(a["mode"],"fixed")
        self.assertEqual(b["mode"],"fixed")

    def test_volume(self):
        # Midpoint quadrature independent of the antiderivative used in plan().
        p=self.plan
        for role in spline.ROLES:
            f=p[role]
            m,M=f["minor_mm"]/2,f["major_mm"]/2
            b=f["width_mm"]
            n=1024
            ys=[b*((i+.5)/n-.5) for i in range(n)]
            ext=math.fsum(math.sqrt(M*M-y*y)-math.sqrt(m*m-y*y) for y in ys)*b/n
            inner=m*m*math.pi+p["teeth"]*ext
            area=inner if role=="shaft" else math.pi*26**2-inner
            self.assertAlmostEqual(f["area_mm2"],area,places=5)
            self.assertAlmostEqual(f["trial_volume_mm3"]/f["volume_mm3"],1.05)
        hollow=spline.plan(dict(self.spec,shaft=dict(self.spec["shaft"],bore_mm=10)))
        self.assertAlmostEqual(p["shaft"]["area_mm2"]-hollow["shaft"]["area_mm2"],math.pi*25)

    def test_cutter(self):
        a,b=self.plan["shaft"]["profile"],self.plan["hub"]["profile"]
        self.assertAlmostEqual(a[0][1],3.)
        self.assertAlmostEqual(a[1][1],3.)
        self.assertAlmostEqual(math.hypot(*a[0][:2]),16.)
        self.assertGreater(math.hypot(*a[1][:2]),18.)
        self.assertAlmostEqual((a[3][0]-a[3][1])/math.sqrt(2),3.)
        self.assertAlmostEqual(b[2][1]-b[1][1],6.08)
        self.assertAlmostEqual(math.hypot(*b[1][:2]),18.15)
        self.assertLess(math.hypot(*b[0][:2]),16.1)

    def test_missing_or_rotated(self):
        for role in spline.ROLES:
            p=self.plan[role]
            verts,edges=corners(p)
            result=spline._flanks(p,verts,edges)
            self.assertEqual(result["corners"],64)
            self.assertAlmostEqual(result["width_mm"],p["width_mm"])
            with self.assertRaises(ValueError):
                spline._flanks(p,verts,edges-{next(iter(edges))})
            a=.001
            c,s=math.cos(a),math.sin(a)
            with self.assertRaises(ValueError):
                spline._flanks(p,{i:(c*x-s*y,s*x+c*y,z) for i,(x,y,z) in verts.items()},edges)

    def test_reject_wrong_feature(self):
        shaft=self.plan["shaft"]
        rows=[["spline",shaft["name"],"8","1","2"],
              ["splineBody","nominal","3","0","58",str(shaft["volume_mm3"]),shaft["material"]],
              ["feature","nominal","FtAllRev"],["feature","nominal","FtAllBox"],
              ["feature","nominal","FtPtnFtr"]]
        with self.assertRaisesRegex(ValueError,"Unexpected feature history"):
            spline.verify(shaft,Path("."),rows)

    def test_reject_overlap(self):
        for role,field,x in [("shaft","major_mm",32),("shaft","bore_mm",32),
                             ("shaft","tooth_width_mm",6.08),("shaft","tooth_width_mm",.1234),
                             ("hub","minor_mm",32),("hub","major_mm",36),
                             ("hub","od_mm",36.3),("hub","slot_width_mm",13),
                             ("hub","slot_width_mm",math.nan),("hub","name","../Hub"),
                             ("hub","name",self.spec["shaft"]["name"])]:
            spec=deepcopy(self.spec)
            spec[role][field]=x
            with self.subTest(role=role,key=field,value=x), self.assertRaises(ValueError):
                spline.plan(spec)
        for changes in [dict(teeth=4.2),dict(teeth=True),dict(hub_z_mm=58),
                        dict(hub_z_mm=-34),dict(hub_z_mm=math.nan),
                        dict(root="M.Z3PRT"),dict(module_mm=2)]:
            with self.assertRaises(ValueError):
                spline.plan(dict(self.spec,**changes))


if __name__=="__main__":
    unittest.main()
