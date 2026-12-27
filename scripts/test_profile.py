"""Offline tests of rack shift, transverse dimensions and bore overlap."""
import json
import math
from pathlib import Path
import unittest

import gear


class ProfileTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parent.parent / "assets"
        self.base = json.loads((root / "gear.json").read_text("utf-8"))
        self.keyed = json.loads((root / "shifted.json").read_text("utf-8"))

    def test_reference_and_shift(self):
        g = gear.plan(self.base)
        self.assertEqual(g,gear.plan(dict(self.base,profile_shift=0,tip_shortening=0)))
        h = gear.plan(self.keyed)
        self.assertEqual(h["base_mm"],g["base_mm"])
        self.assertEqual(h["pitch_mm"],g["pitch_mm"])
        self.assertEqual(h["twist_deg"],g["twist_deg"])
        self.assertAlmostEqual(h["tip_mm"]-g["tip_mm"],.8)
        self.assertAlmostEqual(h["root_mm"]-g["root_mm"],1)
        self.assertAlmostEqual(h["pitch_tooth_mm"]-g["pitch_tooth_mm"],
                               math.tan(math.radians(20))/math.cos(math.radians(15)))
        self.assertLess(g["join_mm"],h["join_mm"])
        self.assertGreater(h["tip_tooth_mm"],0)

    def test_opposite_hands(self):
        a=gear.plan(dict(self.base,profile_shift=.2))
        b=gear.plan(dict(self.base,teeth=48,profile_shift=-.2,helix_deg=-15))
        self.assertAlmostEqual(a["pitch_tooth_mm"]+b["pitch_tooth_mm"],
                               math.pi*a["pitch_mm"]/a["teeth"])
        self.assertAlmostEqual(a["twist_deg"]+2*b["twist_deg"],0)

    def test_shifted_low_tooth_count(self):
        small=dict(self.base,teeth=12,bore_mm=12,helix_deg=0)
        with self.assertRaises(ValueError):
            gear.plan(small)
        p=gear.plan(dict(small,profile_shift=.4))
        self.assertGreater(p["join_mm"],p["base_mm"])

    def test_cut_overlap(self):
        g=gear.plan(self.keyed)
        # Midpoint integration of both circular cut boundaries.
        def cut(r):
            return .001*20*sum(15.8-math.sqrt(r*r-(i*.001-3.9995)**2)
                                for i in range(8000))
        self.assertAlmostEqual(g["keyway_removed_mm3"],cut(12.5),places=5)
        self.assertAlmostEqual(g["trial_removed_mm3"],math.pi*(12.6**2-12.5**2)*20
                               +cut(12.6)-cut(12.5),places=5)

    def test_keyway_endpoints(self):
        p=gear.plan(self.keyed)
        x=math.sqrt(12.5**2-4**2)
        pts=[(i,j,k) for k in [0,20] for i,j in [(x,-4),(15.8,-4),(15.8,4),(x,4)]]
        vertices=dict(enumerate(pts))
        edges={frozenset((i,i+1)) for i in (0,1,2,4,5,6)}
        edges.update(frozenset((i,i+4)) for i in range(4))
        self.assertEqual(gear._check_bore(p,vertices,edges)["through_edges"],4)
        with self.assertRaises(ValueError):
            gear._check_bore(p,vertices,edges-{frozenset((1,5))})
        with self.assertRaises(ValueError):
            gear._check_bore(p,{**vertices,1:(15.4,-4,0)},edges)

    def test_unsafe_inputs(self):
        for bad in ({"teeth":18,"helix_deg":0,"profile_shift":-.1},
                    {"profile_shift":True},{"profile_shift":math.nan},
                    {"profile_shift":.2,"tip_shortening":1.2},
                    {"tip_shortening":-.3},{"tip_shortening":math.inf},
                    {"keyway":{}},{"keyway":None},{"keyway":{"width_mm":8}},
                    {"keyway":{"width_mm":25,"depth_mm":3}},
                    {"keyway":{"width_mm":8,"depth_mm":.1}},
                    {"keyway":{"width_mm":8,"depth_mm":15.8}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                gear.plan({**self.keyed,**bad})


if __name__=="__main__":
    unittest.main()
