"""Offline straight-bevel shape and negative tests. No native process or project files."""
import json
from math import atan2, cos, hypot, pi, sin
from pathlib import Path
import unittest

import bevel


class BevelTests(unittest.TestCase):
    def setUp(self):
        self.source = json.loads((Path(__file__).resolve().parents[1]/"assets"/"bevel.json")
                                 .read_text(encoding="utf-8-sig"))
        self.side = dict(self.source, teeth=30, mate_teeth=16, bore_mm=48, root_fillet_mm=1.2)

    def test_paired_cones_and_arc_thickness(self):
        pin,side = bevel.plan(self.source),bevel.plan(self.side)
        self.assertAlmostEqual(pin["pitch_angle_deg"]+side["pitch_angle_deg"],90)
        self.assertEqual((pin["curve_count"],side["curve_count"]),(8,6))
        self.assertAlmostEqual(4*pi-pin["pitch_thickness_mm"]-side["pitch_thickness_mm"],.24)
        for p in (pin,side):
            self.assertAlmostEqual(p["outer_cone_mm"],68)
            self.assertAlmostEqual(p["inner_cone_mm"],48)
            self.assertLess(p["estimated_volume_mm3"],p["blank_volume_mm3"])
            g = bevel.Profile(p)
            self.assertAlmostEqual(g.half(0)*p["pitch_mm"],p["pitch_thickness_mm"])
            # Arc at the transition lives on the developed back cone.
            for h in (-g.hf, (g.join-g.hf)/2, g.join):
                a = g.c*g.half(h)-g.tc
                r = g.rv+h
                self.assertAlmostEqual(hypot(r*cos(a)-g.center,r*sin(a)),g.rho,places=8)
            self.assertAlmostEqual(g.half(g.join),g.flank(g.join))

    def test_cutter_projects_to_theoretical_flank(self):
        for p in (self.source,self.side):
            g = bevel.Profile(p)
            start,finish,curves = g.cutter()
            self.assertLess(start,g.R*g.k)
            self.assertGreater(finish,g.R)
            for x,y in curves[-3]:
                # Back-project the last positive flank, then recover height and longitude.
                r0 = g.s*start+g.c*x
                z = g.c*start-g.s*x
                r = hypot(r0,y)
                h = (r*g.c-z*g.s)*g.R/(r*g.s+z*g.c)
                self.assertAlmostEqual(atan2(y,r0),pi/g.z-g.flank(h),places=9)
            self.assertAlmostEqual(h,g.m*1.0625)

    def test_trial_volume_and_backing(self):
        first = bevel.plan(self.source)
        second = bevel.plan(dict(self.source,bore_mm=first["trial_bore_mm"]))
        self.assertAlmostEqual(first["estimated_volume_mm3"]-second["estimated_volume_mm3"],
                               first["trial_removed_mm3"])
        long = bevel.plan(dict(self.source,backing_mm=self.source["backing_mm"]+1))
        self.assertAlmostEqual(long["estimated_volume_mm3"]-first["estimated_volume_mm3"],
                               pi*(first["outer_root_mm"]**2-first["bore_mm"]**2)/4)

    def test_rejects_out_of_scope_geometry(self):
        for invalid in ({"name":"../P16"},{"teeth":True},{"mate_teeth":110},
                        {"shaft_angle_deg":80},{"width_mm":23},{"width_mm":0},
                        {"bore_mm":39},{"backing_mm":0},{"module_mm":float("nan")},
                        {"root_fillet_mm":.01},{"thinning_mm":-.1},{"mate_teeth":70},
                        {"teeth":80,"mate_teeth":80,"thinning_mm":0}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                bevel.plan(dict(self.source,**invalid))


if __name__=="__main__":
    unittest.main()
