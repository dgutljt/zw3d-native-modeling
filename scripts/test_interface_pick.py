"""Offline synthetic bands. No CAD process, real model, or OCP import needed."""
from math import cos, radians, sin
import unittest

import feature_probe
import interface_pick as pick


def sample(phase=15, second_start=4, second_solid=0, offset=0):
    # World +Y maps local +X to +X, local +Y to -Z. Center is not the origin.
    bands=[]
    def add(origin,d,lo,hi,side="inner",solid=0):
        i=len(bands)
        bands.append(dict(id=i,solid=solid,direction=[0,1,0],origin_mm=origin,
                          surface=side,diameter_mm=d,span_mm=[lo,hi],full_ring=True,face_ids=[i+100]))
    for d,lo,hi,a,solid,dx in ((3,0,4,15,0,0),(5,second_start,8,phase,second_solid,offset)):
        for k in range(4):
            theta=radians(a+90*k)
            add([11+dx+20*cos(theta),0,-3-20*sin(theta)],d,lo,hi,solid=solid)
    add([11,0,-3],10,-4,5)
    add([11,0,-3],12,5,8)
    add([11,0,-3],48,0,8,"outer")
    add([11,0,-3],60,-5,-2,"outer")
    _,patterns=feature_probe._holes(bands)
    return dict(format="feature-probe/1",unit="mm",frame="world",limits=[],
                file="example.step",sha256="a"*64,instances=[dict(id=3,part="Hub",path="Test/Hub",
                features=dict(cylinders=bands,hole_patterns=patterns))])


class InterfacePickTests(unittest.TestCase):
    def test_join_and_frame(self):
        result=pick.extract(sample(),3)
        item,=result["interfaces"]
        self.assertEqual(item["count"],4)
        self.assertEqual(item["angle_deg"],15)
        self.assertEqual(item["pcd_mm"],40)
        self.assertEqual(item["diameters_mm"],[3,5])
        self.assertEqual(item["center_diameters_mm"],[10,12])
        self.assertEqual(item["outer_diameter_mm"],48)
        self.assertEqual(item["frame"]["origin_mm"],[11,0,-3])
        self.assertEqual(item["frame"]["y_axis"],[0,0,-1])
        self.assertAlmostEqual(item["centers_xy_mm"][0][1],20*sin(radians(15)))
        self.assertEqual(item["layers"][0]["face_ids"][0],[100])
        self.assertEqual(result["evidence"]["features"]["cylinders"][0]["face_ids"],[100])

    def test_reject_false_steps(self):
        for opts in (dict(phase=45),dict(second_solid=1),dict(second_start=5),
                     dict(offset=.1),dict(second_start=3)):
            with self.subTest(opts=opts):
                result=pick.extract(sample(**opts),3)
                self.assertEqual(len(result["interfaces"]),2)
                self.assertTrue(all(len(i["layers"])==1 for i in result["interfaces"]))

    def test_no_candidate_or_unknown_occurrence(self):
        data=sample()
        data["instances"][0]["features"]["hole_patterns"]=[]
        self.assertEqual(pick.extract(data,3)["interfaces"],[])
        with self.assertRaises(ValueError):pick.extract(data,4)
        with self.assertRaises(ValueError):pick.extract(dict(data,unit="inch"),3)
