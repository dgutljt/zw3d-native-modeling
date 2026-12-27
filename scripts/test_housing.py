"""Geometry and readback tests. No CAD session or local sample exports required."""
import copy
import json
import math
from pathlib import Path
import unittest

import housing


class HousingTests(unittest.TestCase):
    def setUp(self):
        self.spec=json.loads((Path(__file__).parent.parent/"assets/housing.json").read_text("utf8"))
        self.plan=housing.plan(self.spec)

    def test_shell_and_sump(self):
        p=self.plan
        self.assertEqual(len(p["steps"]),37)
        self.assertEqual(p["expected"]["bounds_mm"],[-30,0,-30,390,184,190])
        self.assertEqual(p["seat_length_mm"],28)
        self.assertAlmostEqual(p["center_distances_mm"][0],math.hypot(104,32))
        self.assertAlmostEqual(p["cavity_mm3"],(340*168-288+72*math.pi)*140)
        self.assertEqual(len(p["inspection"]),24)
        self.assertEqual(p["drivers_mm"],dict(Seat1=62,Seat2=72,Seat3=90))
        self.assertEqual(p["trial_mm"],dict(Seat1=62.2))
        # Two side walls and both projections lose annular material.
        removed=56*math.pi*(31.1**2-31**2)
        self.assertAlmostEqual(p["trial_removed_mm3"],removed)
        self.assertAlmostEqual(p["expected"]["volume_mm3"],3608058.45826216,places=5)

    def test_one_axis(self):
        s=copy.deepcopy(self.spec)
        s["seats"]=s["seats"][1:2]
        s["boss_length_mm"]=21
        p=housing.plan(s)
        self.assertEqual(p["shaft_count"],1)
        self.assertEqual(p["center_distances_mm"],[])
        self.assertEqual(p["seat_length_mm"],31)
        self.assertEqual(p["drivers_mm"],{"Seat1":72.})
        self.assertEqual(p["inspection"][1]["extent_mm"],[150,181])
        self.assertAlmostEqual(p["trial_removed_mm3"],62*math.pi*(36.1**2-36**2))

    def test_invalid_intersections(self):
        # At 3 holes/row the first foot hole clips a reinforcing rib on both sides.
        for key,value in (("foot",{"per_row":3}),("flange",{"hole_mm":26}),
                          ("foot",{"per_row":False}),("rib",{"depth_mm":18}),
                          ("rib",{"thickness_mm":200})):
            s=copy.deepcopy(self.spec)
            s[key].update(value)
            with self.subTest(bad=value),self.assertRaises(ValueError):
                housing.plan(s)
        for bad in (dict(x_mm=210),dict(bore_mm=85.9),dict(x_mm=50),
                    dict(y_mm=170),dict(y_mm=55),dict(bore_mm=60.0015)):
            s=copy.deepcopy(self.spec)
            s["seats"][0].update(bad)
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                housing.plan(s)
        for bad in (dict(seats=[]),dict(wall_mm=81),dict(floor_radius_mm=0),
                    dict(depth_mm=float("inf")),dict(foot_mm=16),dict(name="../housing")):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                housing.plan(dict(self.spec,**bad))

    def test_pair_readback(self):
        p=self.plan
        rows=[]
        for i,t in enumerate(p["inspection"]):
            d=t["diameter_mm"]
            if t.get("variable")=="Seat1":
                d=62.2
            xyz=housing._bounds(t,d)
            rows.append(["cyl","edited",str(i),str(d/2),*map(str,xyz),str(int(t["axis"]=="Z"))])
        rows.append(["housing","edited","80",str(len(rows))])
        found=housing._native_openings(p,rows,"edited")
        self.assertEqual(len(found),24)
        self.assertEqual(found["Seat1_rear"]["diameter_mm"],62.2)
        for row,col in [(1,3),(0,4),(1,9),(19,8),(4,10)]:
            bad=copy.deepcopy(rows)
            bad[row][col]=str(float(bad[row][col])+.01)
            with self.assertRaises(ValueError):
                housing._native_openings(p,bad,"edited")

if __name__=="__main__":
    unittest.main()
