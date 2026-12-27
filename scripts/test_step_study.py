"""Offline STEP report, comparison and geometry regression tests."""
import unittest
import math
from importlib.util import find_spec
from xml.etree import ElementTree
from tempfile import TemporaryDirectory
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch

import step_study as study
import step_compare
import step_view
import step_section as sec
import step_xcaf


def example():
    return dict(format="step-study/1",file="<demo>.step",unit="mm",sha256="a"*64,
                instances=[dict(id=i,part="pin",path=f"/plate/pin{i}",occurrence=f"0/{i}",definition="p",
                                bounds_mm=[i*3,0,0,i*3+1,1,1],nsolid=1,volume_mm3=1) for i in range(3)],
                summary=dict(leaves=3,solid_leaves=3,solids=3),sections=[])


class StepStudyTests(unittest.TestCase):
    def setUp(self):
        self.a=example()
        self.b=example()
        self.b["sha256"]="b"*64
        self.mapping=dict(before_sha256=self.a["sha256"],after_sha256=self.b["sha256"],
                          roles={"销":{"before":[1],"after":[1,2]}})

    def test_selector_and_box_neighbours_not_transitive(self):
        r=study.selection(self.a["instances"],self.a["sha256"],match="PIN0",near=2)
        self.assertEqual(r["seeds"],[0])
        self.assertEqual(r["ids"],[0,1])
        self.assertEqual(r["groups"][0]["ids"],[0,1])

    def test_untrusted_selection(self):
        for kwargs in (dict(ids=[True]), dict(ids=[5]),dict(match="missing"),dict(near=4),
                       dict(groups={"sha256":"x","groups":{"A":[1]}}),
                       dict(groups={"sha256":self.a["sha256"],"groups":{"A":[1],"B":[1]}})):
            with self.assertRaises(ValueError):
                study.selection(self.a["instances"],self.a["sha256"],**kwargs)

    def test_planes(self):
        self.assertEqual(sec.plane("y=-2")["origin_mm"],[0,-2,0])
        p=sec.plane("1,2,3,4")
        self.assertAlmostEqual(math.hypot(*p["origin_mm"]),4)
        self.assertAlmostEqual(sec._dot(p["u"],p["normal"]),0)
        self.assertAlmostEqual(sec._dot(p["u"],p["v"]),0)
        for text in ("Z=nan","0,0,0,3","=0","X=inf"):
            with self.assertRaises(ValueError):sec.plane(text)

    def test_reports_escape_names(self):
        name='</script><bad&>'
        self.a["selection"]=study.selection(self.a["instances"],self.a["sha256"],
            groups=dict(sha256=self.a["sha256"],groups={name:[0]}))
        pic=sec.svg(dict(frame=sec.plane("X=1"),lines={"0":[[(1,0),(1,2)]]}),self.a["selection"]["groups"])
        ElementTree.fromstring(pic)
        self.a["sections"].append(dict(frame=sec.plane("X=1"),svg="section_01.svg",edge_count=1,intersected_ids=[0]))
        html=step_view.render(self.a,[pic])
        self.assertNotIn(name,html)
        self.assertIn("&lt;bad&amp;&gt;",html)
        self.assertEqual(study.safe_cell(" =SUM(A1)"),"' =SUM(A1)")

    def test_explicit_structural_mapping(self):
        result=step_compare.compare(self.a,self.b,self.mapping)
        self.assertEqual(result["roles"][0]["delta"]["solid_leaves"],1)
        self.assertNotIn("bounds_mm",result["roles"][0]["delta"])
        self.assertFalse(result["functional_equivalence_verified"])
        self.assertEqual(result["unmapped_ids"]["after"],[0])
        self.assertIn("bounds_mm",step_compare.compare(self.a,self.b,self.mapping,True)["roles"][0]["delta"])

    def test_unmapped_and_missing_volumes(self):
        self.b["instances"][2]["volume_mm3"]=None
        self.mapping["roles"]["other"]=dict(before=[0],after=[])
        r=step_compare.compare(self.a,self.b,self.mapping)
        self.assertNotIn("sum_solid_volume_mm3",r["roles"][0]["delta"])
        self.assertEqual(r["roles"][1]["status"],"unmapped")
        self.assertIsNone(r["roles"][1]["delta"])

    def test_reject_mixed_or_overlapping_data(self):
        with self.assertRaises(ValueError):step_compare.compare(self.b,self.a,self.mapping)
        self.mapping["roles"]["duplicate"]=deepcopy(self.mapping["roles"]["销"])
        with self.assertRaises(ValueError):step_compare.compare(self.a,self.b,self.mapping)

    def test_legacy_encoding_in_memory(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"part.stp"
            raw="行星轮".encode("gbk")
            p.write_bytes(raw)
            with self.assertRaisesRegex(ValueError,"encoding"):
                step_xcaf.read_step(p)
            with patch.object(step_xcaf,"_read_bytes") as reader:
                step_xcaf.read_step(p,"gbk")
                reader.assert_called_once_with("行星轮".encode("utf8"))
            self.assertEqual(p.read_bytes(),raw)
            with self.assertRaises(ValueError):study.new_dir(Path(d))

    @unittest.skipUnless(find_spec("OCP"),"Optional STEP kernel unavailable")
    def test_sectioned_solid_and_empty_plane(self):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        c=BRepPrimAPI_MakeCylinder(10,20).Shape()
        lines=sec.section(c,sec.plane("Z=8"),.02)
        self.assertTrue(lines)
        for line in lines:
            for x,y in line:self.assertAlmostEqual(math.hypot(x,y),10,places=5)
        self.assertFalse(sec.section(c,sec.plane("Z=21"),.02))
        self.assertTrue(sec.section(c,sec.plane("1,2,3,8"),.02))


if __name__=="__main__":
    unittest.main()
