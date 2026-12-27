"""Feature recognition checks with synthetic solids only. No project files or SDK."""
import math
from importlib.util import find_spec
import unittest

import feature_probe as fp


def _rows(angles=(0,90,180,270)):
    rows=[]
    for i,a in enumerate(angles):
        t=math.radians(a)
        rows.append(dict(id=i,solid=0,surface="inner",direction=[0,0,1],diameter_mm=4,
                         span_mm=[0,10],full_ring=True,
                         origin_mm=[12+20*math.cos(t),-3+20*math.sin(t),0]))
    return rows


class FeatureProbeTests(unittest.TestCase):
    def test_shifted_circle_and_rotated_axis(self):
        rows=_rows()
        _,patterns=fp._holes(rows)
        p,=patterns
        self.assertAlmostEqual(p["pitch_circle_diameter_mm"],40)
        self.assertEqual((p["count"],p["pitch_deg"]),(4,90))
        for a,b in zip(p["center_mm"],[12,-3,0]):self.assertAlmostEqual(a,b)
        for r in rows:
            r["direction"]=[1,0,0]
            x,y,z=r["origin_mm"]
            r["origin_mm"]=[z,x,y]
        p,=fp._holes(rows)[1]
        self.assertEqual(p["zero_direction"],[0,1,0])
        for a,b in zip(p["angles_deg"],[0,90,180,270]):self.assertAlmostEqual(a,b)

    def test_never_complete_a_pattern_by_guessing(self):
        for angles in [(0,90,180),(0,90,180,271),(0,0,180,180),(0,180)]:
            self.assertFalse(fp._holes(_rows(angles))[1])
        for change in ({"full_ring":False},{"solid":2},{"surface":"outer"},
                       {"span_mm":[0,11]},{"diameter_mm":5}):
            rows=_rows()
            rows[0].update(change)
            self.assertFalse(fp._holes(rows)[1])

    def test_counterbore_has_one_axis_and_two_segments(self):
        rows=_rows()
        rows.extend(dict(r,id=r["id"]+4,diameter_mm=8,span_mm=[10,15]) for r in rows[:4])
        axes,patterns=fp._holes(rows)
        self.assertEqual(len(axes),4)
        self.assertEqual(len(patterns),2)
        self.assertTrue(all(len(ax["cylinder_ids"])==2 for ax in axes))

    def test_connection_required_for_candidates(self):
        a,b=_rows()[:2]
        b.update(origin_mm=a["origin_mm"],diameter_mm=6,span_mm=[10,12])
        a.update(face_ids=[1],coverage=1)
        b.update(face_ids=[2],coverage=1)
        self.assertEqual(fp._transitions([a,b],{1:set(),2:set()},{}),([],[]))


@unittest.skipUnless(find_spec("OCP"),"Optional STEP kernel unavailable")
class SolidProbeTests(unittest.TestCase):
    @staticmethod
    def cylinder(radius,height,start=0,x=0,y=0):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        from OCP.gp import gp_Ax2,gp_Dir,gp_Pnt
        return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x,y,start),gp_Dir(0,0,1)),radius,height).Shape()

    def test_bored_plate_shifted_ring(self):
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
        plate=self.cylinder(30,12,7,15,-10)
        for x,y in [(0,20),(0,-20),(20,0),(-20,0)]:
            plate=BRepAlgoAPI_Cut(plate,self.cylinder(2.5,14,6,x+15,y-10)).Shape()
        report=fp.probe(plate)
        p,=report["hole_patterns"]
        self.assertEqual(p["span_mm"],[7,19])
        self.assertEqual(p["diameter_mm"],5)
        self.assertAlmostEqual(p["pitch_circle_diameter_mm"],40)
        self.assertEqual(sum(r["surface"]=="outer" for r in report["cylinders"]),1)
        self.assertFalse(report["native_history_verified"])

    def test_ring_groove(self):
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
        part=self.cylinder(8,14)
        for start in (0,9):
            part=BRepAlgoAPI_Fuse(part,self.cylinder(10,5,start)).Shape()
        report=fp.probe(part)
        groove,=report["grooves"]
        self.assertEqual(len(report["steps"]),2)
        self.assertEqual(groove["span_mm"],[5,9])
        self.assertAlmostEqual(groove["floor_width_mm"],4)
        self.assertAlmostEqual(groove["min_radial_depth_mm"],2)

    def test_end_slot_interrupts_both_rings(self):
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.gp import gp_Pnt
        body=BRepAlgoAPI_Cut(self.cylinder(11,5),self.cylinder(1,7,-1)).Shape()
        tool=BRepPrimAPI_MakeBox(gp_Pnt(0,-.5,-1),12,1,1.5).Shape()
        report=fp.probe(BRepAlgoAPI_Cut(body,tool).Shape())
        self.assertFalse(any(c["full_ring"] for c in report["cylinders"]))
        slot,=report["end_slots"]
        self.assertEqual(len(slot["cylinder_ids"]),2)
        self.assertAlmostEqual(slot["width_mm"],1)
        self.assertAlmostEqual(slot["depth_mm"],.5)
        self.assertFalse(report["hole_patterns"])

    def test_only_solid_faces_measured(self):
        from OCP.TopAbs import TopAbs_FACE
        face=next(fp.step_xcaf._subshapes(self.cylinder(10,5), TopAbs_FACE))
        self.assertEqual(fp.probe(face)["cylinders"],[])


if __name__=="__main__":
    unittest.main()
