"""Geometry checks for the integrated pair command, independent of ZW3D."""
import json
import math
from pathlib import Path
import unittest

import assemble
import pair


class PairTests(unittest.TestCase):
    def setUp(self):
        def example(s):
            return json.loads((Path(__file__).parent.parent/"assets"/(s+".json")).read_text("utf8"))
        self.sp=example("pair")
        self.bv=example("bevel_pair")

    def test_cylindrical(self):
        p=pair.plan(self.sp)
        a,b=p["gears"]
        g=p["geometry"]
        self.assertAlmostEqual(g["zero_backlash_center_mm"],90/math.cos(math.pi/12))
        self.assertAlmostEqual(g["theoretical_backlash_transverse_mm"],.06052324)
        self.assertGreater(g["total_contact_ratio"],2)
        u,v=p["assembly"]["assemblies"][p["assembly"]["root"]]
        self.assertEqual([u["mode"],v["mode"]],["free","free"])
        self.assertEqual(v["matrix"][11]+b["width_mm"]/2,a["width_mm"]/2)
        phi=math.atan2(v["matrix"][4],v["matrix"][0])
        self.assertAlmostEqual((math.pi-phi)*b["teeth"],math.pi)
        self.assertEqual(p["drive"]["driven"]["teeth"],48)
        self.assertEqual(p["drive"]["center_mm"],g["center_mm"])

    def test_given_centers(self):
        spec=dict(self.sp,center_mm=93.25)
        with self.assertRaises(ValueError):
            pair.plan(spec)
        spec.pop("extra_center_mm")
        p=pair.plan(spec)
        self.assertEqual(p["drive"]["initial_matrices"]["driven"][3],93.25)
        self.assertAlmostEqual(p["geometry"]["center_mm"],93.25)
        for v in (92, None, False, math.inf):
            with self.assertRaises(ValueError):
                pair.plan(dict(spec,center_mm=v))

    def test_shifted_working_circles(self):
        self.sp["driven"]["profile_shift"]=.16
        self.sp.pop("motion")
        self.sp["extra_center_mm"]=0
        p=pair.plan(self.sp)
        a,b=p["gears"]
        g=p["geometry"]
        aw=math.radians(g["working_pressure_deg"])
        at=math.radians(a["transverse_pressure_deg"])
        def thickness(w):
            radius=(w["base_mm"]/2)/math.cos(aw)
            return radius*(w["pitch_tooth_mm"]*2/w["pitch_mm"]-2*(math.tan(aw)-aw-math.tan(at)+at))
        self.assertAlmostEqual(thickness(a)+thickness(b),2*math.pi*g["center_mm"]/72)
        self.assertGreater(g["center_mm"],93.17)
        self.assertAlmostEqual(g["theoretical_backlash_transverse_mm"],0)
        self.assertIsNone(p["drive"])

    def test_bevel(self):
        p=pair.plan(self.bv)
        self.assertAlmostEqual(sum(p["geometry"]["pitch_angles_deg"]),90)
        self.assertAlmostEqual(p["geometry"]["outer_cone_mm"],68)
        a,b=p["assembly"]["assemblies"][p["assembly"]["root"]]
        self.assertAlmostEqual(sum(x*y for x,y in zip(a["matrix"][2::4],b["matrix"][2::4])),0)
        self.assertEqual(a["matrix"][3::4],b["matrix"][3::4])
        with self.assertRaises(ValueError):
            pair.plan(dict(self.bv,motion=self.sp["motion"]))
        self.bv["driver"]["mate_teeth"]=31
        with self.assertRaises(ValueError):
            pair.plan(self.bv)

    def test_invalid(self):
        for change in [dict(module_mm=2),dict(helix_deg=15),dict(name="PINION"),dict(name="pair")]:
            with self.assertRaises(ValueError):
                pair.plan(dict(self.sp,driven=dict(self.sp["driven"],**change)))
        for change in [dict(extra_center_mm=-.001),dict(extra_center_mm=15),
                       dict(root="../Pair.Z3ASM"),dict(motion=dict(steps=2,rpm=3,turns=1))]:
            with self.assertRaises(ValueError):
                pair.plan(dict(self.sp,**change))
        for rows in [[],[["pair_check","1","0"]],[["pair_check","0","nan"]],[["pair_check","0","1.2"]]]:
            with self.assertRaises(ValueError):
                pair._sample(rows)

    def test_free(self):
        a=assemble._mate({"file":"A.Z3PRT","mode":"free"},[])
        for m in ["journal","lock"]:
            with self.assertRaises(ValueError):
                assemble._mate({"file":"B.Z3PRT","mode":m},[a])


if __name__=="__main__":
    unittest.main()
