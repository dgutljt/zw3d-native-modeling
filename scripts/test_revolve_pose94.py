"""Free meridians may keep a positioned axis; legacy sketch drivers stay on world Z."""
from copy import deepcopy
import json
import math
from unittest import TestCase

import features
import freeform
import model_job


SECTION = [[-2,3],[-2,10],[4,10,6,12],[8,10],[8,3]]
ORIGIN = [11,-7,5]


def job(*ops):
    return model_job.plan([dict(name="Axis",material="Steel",operations=list(ops))])[0]


class PosedRevolveTests(TestCase):
    def test_preserve_native_zr_and_transmit_the_frame(self):
        for direction in ([.6,0,.8],[0,0,-1],[1,0,0],[0,-1,0],[0,0,1+1.e-10]):
            with self.subTest(direction=direction):
                op = dict(kind="revolve",points=SECTION,origin=ORIGIN,axis=direction)
                before = deepcopy(op)
                result = job(op)
                self.assertEqual(op,before)
                self.assertEqual(len(result["steps"]),1)
                step = result["steps"][0]
                self.assertEqual((step["kind"],step["cut"],step["source_index"]),(5,False,0))
                self.assertEqual(step["points"],SECTION)
                self.assertEqual(step["args"][:3],ORIGIN)
                expected = [x/math.hypot(*direction) for x in direction]
                self.assertEqual(step["args"][3:],expected)
                self.assertEqual(result["drivers_mm"],{})
                self.assertNotIn("section",result)
                lowered = []
                freeform.expand(op,lambda *args:lowered.append(args))
                self.assertEqual(lowered,[(5,step["args"],False,SECTION)])
                body = features.header(result,json.dumps)
                frame = ",".join(f"{x:.16g}" for x in [*ORIGIN,*expected])
                self.assertIn("{5,0,{"+frame+"},0,5,",body)
                self.assertIn("{4,10,6,12,1}",body)

    def test_default_origin_and_off_axis_cut_remain_distinct(self):
        stock = dict(kind="revolve",points=[[0,0],[0,16],[12,16],[12,0]])
        tool = dict(kind="revolve",cut=True,origin=[6,0,0],axis=[0,0,1],
                    points=[[-1,0],[-1,1],[13,1],[13,0]])
        first,second = job(stock,tool)["steps"]
        self.assertEqual((first["args"],first["points"]),([],stock["points"]))
        self.assertEqual((second["args"],second["points"]),([6,0,0,0,0,1],tool["points"]))
        self.assertEqual((second["cut"],second["source_index"]),(True,1))
        displaced = dict(tool,kind="revolve_at")
        del displaced["axis"]
        legacy = job(stock,displaced)["steps"][1]
        self.assertEqual((legacy["kind"],legacy["args"],legacy["points"][0]),(13,[6,0,0,1],[0,-1]))

    def test_no_partial_pose_or_silent_degradation(self):
        base = dict(kind="revolve",points=SECTION)
        with self.assertRaises(ValueError):
            job(dict(base,origin=ORIGIN))
        with self.assertRaises(ValueError):
            job(dict(base,axis=[0,0,1]))
        positioned = dict(base,origin=ORIGIN,axis=[0,0,1])
        for invalid in (dict(axis=[0,0,0]),dict(axis=[0,0,2]),dict(axis=[0,1,1.e-3]),
                        dict(axis=[True,0,0]),dict(axis=[float("nan"),0,0]),dict(axis=[0,1]),
                        dict(origin=[float("inf"),0,0]),dict(origin=[0,0]),dict(origin=[0,0,100001]),
                        dict(drive="independent"),dict(drive="shared_radii"),dict(kind="extrude",z=0,length=3),
                        dict(points=[[0,1,.4,.2],[4,1],[4,3],[0,3]])):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                job(dict(positioned,**invalid))
