"""Offline cases for reflected sketches, drafted ribs and concentric hole groups."""
import math
import unittest
from copy import deepcopy

import model_job
import patterns
import quick_cn
import structure


class PatternTests(unittest.TestCase):
    def test_mirror_local_y_and_arc(self):
        seed=dict(kind="plane_extrude",origin=[6,1,0],normal=[0,0,1],x_axis=[1,0,0],
                  points=[[0,1,3,2],[6,1],[0,4]],length=5)
        first,other=patterns.expand([dict(kind="mirror",axis="x",at=5,operations=[seed])])
        self.assertEqual(first["points"][0],[0,1,3,2])
        self.assertEqual(other["points"][0],[0,-1,3,-2])
        self.assertEqual(other["origin"],[4,1,0])
        self.assertEqual(other["x_axis"],[-1,0,0])

    def test_pitch(self):
        seed=dict(kind="hole",base=[1,2,3],length=5,d=3)
        item=dict(kind="linear_pattern",count=3,delta=[4,0,0],operations=[seed])
        group,=model_job.grouped(patterns.expand([item]))
        self.assertEqual(group["centers"],[[1,2],[5,2],[9,2]])
        self.assertEqual((group["length"],group["z"]),(5,3))
        with self.assertRaises(ValueError):
            patterns.expand([dict(item,delta=[0,0,0])])

    def test_drafted_rib(self):
        seed=dict(kind="rib",start=[1,2],end=[21,2],z=0,height=-15,width=7,
                  draft_deg=1,root=3,tip=1.5)
        out=[]
        patterns.rib(seed,lambda *args:out.append(args))
        self.assertEqual([r[0] for r in out],[9,13,13])
        self.assertEqual(out[1][1],[1,2,0,-1])
        with self.assertRaises(ValueError):
            patterns.rib(dict(seed,draft_deg=90),lambda *args:None)

    def test_pcd(self):
        def holes(a,d):
            return dict(kind="hole_group",z=-1,d=d,length=8,centers=[
                [3+40*math.cos(math.radians(i*60+a)),4+40*math.sin(math.radians(i*60+a))] for i in range(6)])
        ops=[holes(30,7),holes(30,11.2),holes(0,5)]
        src=deepcopy(ops)
        table=dict(name="盘",material="钢",operations=ops)
        result,=quick_cn._request("按参数表重建 盘。把PCD80上的6个直径7的通孔改成8个，沉孔跟随",table)
        o=result["operations"]
        self.assertEqual([len(v["centers"]) for v in o],[8,8,6])
        self.assertEqual(o[0]["centers"],o[1]["centers"])
        self.assertEqual(o[2],src[2])
        self.assertEqual(src,ops)
        self.assertIn("PCD80 起角30° 圆心(3,4)",structure.holes(o)[0])
        with self.assertRaises(ValueError):
            structure.resize([*ops,holes(0,7)],80,6,7,8)
        with self.assertRaises(ValueError):
            structure.resize(ops,80,6,7,80)

    def test_large_build(self):
        spec=dict(name="板",material="钢",operations=[dict(kind="box",min=[0,0,0],size=[90,10,5])]+[
            dict(kind="hole",base=[2*i+3,5,-1],length=9+i%2,d=1) for i in range(32)])
        job,=model_job.plan([spec])
        self.assertTrue(job["measure_at_end"])
        self.assertIn("#define MEASURE_AT_END",model_job.header([job],str))
