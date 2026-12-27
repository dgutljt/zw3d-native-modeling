"""The faster plan must preserve independently editable source holes."""
from copy import deepcopy
import unittest

import model_job


def plate(count=8):
    frame=dict(normal=[0,-3,4], x_axis=[1,0,0])
    base=dict(kind="plane_extrude",origin=[12,-28,7],length=10,
              points=[[0,0],[112,0],[112,32],[0,32]],**frame)
    cuts=[dict(kind="plane_holes",origin=[12,-27.4,6.2],length=12,
               d=6,centers=[[8+i*12,12]],**frame) for i in range(count)]
    return dict(name="测试板",material="待定",operations=[base,*cuts])


class PlaneBatch(unittest.TestCase):
    def test_same_frame_and_bores(self):
        part=plate()
        before=deepcopy(part)
        job=model_job.plan([part])[0]
        self.assertEqual(part,before)
        self.assertEqual(job["input_count"],9)
        base,group=job["steps"]
        self.assertEqual((base["kind"],group["kind"]),(9,10))
        self.assertEqual((group["source_index"],group["source_end"]),(1,8))
        self.assertEqual(group["points"][1:],[op["centers"][0] for op in part["operations"][1:]])
        self.assertEqual(len(model_job.plan([part],pack_planes=False)[0]["steps"]),9)

    def test_consecutive_only(self):
        part=plate()
        part["operations"][5]["d"]=8
        job=model_job.plan([part])[0]
        self.assertEqual([s["source_index"] for s in job["steps"]],[0,1,5,6,7,8])
        self.assertEqual(job["steps"][2]["args"][7],4)

    def test_other_jobs_keep_their_plan(self):
        for field in [dict(length=7),dict(origin=[12,-28,7]),dict(centers=[[20,12]]),
                      dict(centers=[[3,12]]),dict(centers=[[8,12],[8,24]]),
                      dict(x_axis=[-1,0,0])]:
            with self.subTest(field=field):
                part=plate()
                part["operations"][1].update(field)
                self.assertEqual(model_job.plan([part]),model_job.plan([part],pack_planes=False))
        self.assertEqual(len(model_job.plan([plate(3)])[0]["steps"]),4)
