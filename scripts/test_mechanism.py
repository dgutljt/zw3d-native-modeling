"""Offline tests for rigid transforms, occurrence resolution and gap aggregation."""
import json
from pathlib import Path
import unittest
import mechanism


class MechanismTests(unittest.TestCase):
    def setUp(self):
        sample=Path(__file__).parent.parent/"assets/mechanism.json"
        self.spec=json.loads(sample.read_text("utf-8"))

    def test_rotate_two_axes(self):
        p=mechanism.plan(self.spec)
        self.assertEqual(p["requested_pairs"],1)
        self.assertEqual(p["sdk_sessions"],6)
        for pose in p["frames"]:
            a,b=pose["assembly"]["assemblies"][0]["components"]
            self.assertAlmostEqual(a["matrix"][3],0)
            self.assertAlmostEqual(b["matrix"][3],93.2548562369075)
            self.assertAlmostEqual(b["matrix"][7],0)
            self.assertAlmostEqual(b["matrix"][11],1)
        self.assertAlmostEqual(a["matrix"][0],0.9659258262890683)

    def test_rotate_then_remove(self):
        self.spec["motions"]=[
            dict(ids=["P"],axis=[0,2,0],pivot_mm=[1,0,0],angle_deg=90,span=[0,.5]),
            dict(ids=["P"],move_mm=[0,-20,0],span=[.5,1])]
        p=mechanism.plan(self.spec)
        for step,target in zip(p["frames"],[[0,0,0],[1,0,1],[1,-20,1]]):
            m=step["assembly"]["assemblies"][0]["components"][0]["matrix"]
            for a,b in zip(m[3::4],target):self.assertAlmostEqual(a,b)

    def test_limits(self):
        for change in ({"steps":1},{"steps":25},{"steps":True},{"motions":[]},
                       {"pairs":[["W","W"]]}, {"pairs":[["P","unknown"]]},
                       {"motions":[dict(ids=["W"],move_mm=[0,0,1],span=[0,.3])]},
                       {"motions":[dict(ids=["P"],pivot_mm=[0,0,0],angle_deg=1,axis=[0,0,0])]}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                mechanism.plan(dict(self.spec,**change))

    def test_compare_new_instance_paths(self):
        records=[]
        for i in (0,1):
            file="G.Z3PRT"
            paths=[f"-2/55/{v+i}" for v in (10,20)]
            rows=[["world",p,file] for p in paths]+[
                ["placed","A.Z3ASM",str(k),p.split("/")[-1],file] for k,p in enumerate(paths)]
            ids=mechanism._receipts(["pin","other"],rows)
            checks=[dict(a=paths[0],b=paths[1],clearance_mm=.2-i*.1,status="clear" if i==0
                         else "too_close",volume_mm3=0,suggestion="")]
            records.append(dict(t=i,paths=ids,checks=checks,passed=not i))
        result=mechanism.summarize(records)
        self.assertFalse(result["passed"])
        self.assertEqual(result["pairs"][0]["review_indices"],[1])
        self.assertEqual(result["pairs"][0]["min_measured_mm"],.1)
        self.assertEqual(result["pairs"][0]["min_index"],1)
        self.assertEqual(result["pairs"][0]["gap_change_mm"],-.1)
        records[1]["checks"][0].update(status="unknown",clearance_mm=None)
        r=mechanism.summarize(records)
        self.assertFalse(r["passed"])
        self.assertIsNone(r["pairs"][0]["gap_change_mm"])
        self.assertEqual(r["pairs"][0]["measured_count"],1)


if __name__=="__main__":
    unittest.main()
