"""Profile position, rotation, query, and safe SVG export tests. No CAD."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree as ET

from assembly import digest
import compact_model
import design
import model_job
import quick
import sketch88
from test_profile87 import ARM, ROD
from zw3d import write_json


class ProfileEditTests(TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch("native.build",side_effect=AssertionError("offline only")))
        self.doc = compact_model._compile(ARM)[1]

    def reply(self, *args):
        log=StringIO()
        with redirect_stdout(log):
            self.assertEqual(quick.main(["--brief",*map(str,args)]),0,log.getvalue())
        return log.getvalue()

    def test_angled_slot_and_revisions(self):
        first,_,spec,edits,_=design.revise(self.doc,"孔1移到（82，-1），槽1转到78度，槽1右移2")
        self.assertEqual(edits,dict(bore1U=82,bore1V=-1,slot1_deg=78,slot1U=2))
        self.assertEqual(spec["operations"][1]["centers"],[[82,-1]])
        second,_,spec,_,_=design.revise(first,"槽1角度改为60度，槽1深度改为5，孔位不变")
        self.assertEqual(spec["operations"][0]["normal"],[0,-.6,.8])
        self.assertEqual(spec["operations"][-1]["length"],6)
        self.assertEqual(len(model_job.plan([spec])[0]["steps"]),4)
        info=design.summarize(second,spec,2)
        self.assertIn("Ø12(82,-1)",info)
        self.assertIn("26×8 60°(2,13)深5",info)
        drawing=ET.fromstring(sketch88.render(spec))
        self.assertIn("26 × 8  60°",list(drawing.itertext()))
        self.assertIn("深 5",list(drawing.itertext()))
        self.assertEqual(spec["operations"][0],design.resolve(self.doc)["operations"][0])

    def test_direct_angle_and_reversal(self):
        _,doc=compact_model._compile(ROD.replace("沿U","角度-12度"))
        turned=design.revise(doc,"槽1转到0度")[2]
        self.assertEqual(turned,design.resolve(compact_model._compile(ROD)[1]))
        self.assertIn("-12°",design.summarize(doc,design.resolve(doc),0,"槽1"))

    def test_angle_query_retains_the_design_direction(self):
        doc=design.revise(self.doc,"槽1转到270度")[0]
        self.assertIn("270°",design.summarize(doc,design.resolve(doc),1,"槽1"))
        self.assertEqual(design.revise(doc,"槽1角度从270度改为90度")[2],design.resolve(self.doc))

    def test_signed_relative_and_guarded_placement(self):
        doc=compact_model._compile(ROD)[1]
        next_doc,_,spec,_,_=design.revise(doc,"通孔1中心U改为-3，通孔1中心V改为0，槽1沿+V移动3")
        self.assertEqual(spec["operations"][1]["centers"],[[-3,0]])
        self.assertEqual(spec["operations"][-1]["points"][0][1],-2)
        _,_,after,_,_=design.revise(next_doc,"孔1向右移3，槽1沿-V移动3")
        self.assertEqual(design.resolve(doc),after)
        for bad in ("孔1沿U减-3","孔1向左移动-1","槽1转至450度","孔1移到(20,0)，孔位不变",
                    "孔1直径改为-5","孔1移到(0,0)，孔1右移1","孔1移到(50,0)","孔2上移15",
                    "槽1转到90度","孔1移到(12,8)再试试","孔1移到(1 2,8)"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                design.revise(doc,bad)
        self.assertEqual(doc["parameters"]["bore1U"],0)

    def test_groups_share_a_diameter_never_a_single_location(self):
        spec,doc=compact_model._compile("零件底板;轮廓厚8(-60,-60)(60,-60)(60,60)(-60,60);"
                                       "通孔组(-40,-30)(-40,0)D8;通孔(40,-30)D10")
        self.assertIn("孔组1(2孔共径Ø8)",design.summarize(doc,spec[0],0))
        self.assertIn("(-40,0)",design.summarize(doc,spec[0],0,"孔1"))
        with self.assertRaises(ValueError):
            design.revise(doc,"孔1移到(0,0)")
        _,_,edited,_,_=design.revise(doc,"孔组1直径改为9，孔2中心U改为0")
        self.assertEqual(edited["operations"][1]["d"],9)
        self.assertEqual(edited["operations"][2]["centers"],[[0,-30]])

    def test_draw_without_importing_cad_and_never_overwrite(self):
        out=self.tmp/"局部.svg"
        args = ("--do",ROD,"--then","槽1转到15度","--sketch",out)
        self.assertIn("局部轮廓图",self.reply(*args))
        raw=out.read_bytes()
        self.assertIn("42 × 10  15°",raw.decode())
        with self.assertRaisesRegex(ValueError,"未用过"):
            quick.main(list(map(str,args)))
        self.assertEqual(raw,out.read_bytes())
        for request in (("--do",ROD,"--then","孔2移到(0,0)"),("--do","零件支板;底板100×80×8")):
            with self.assertRaises(ValueError):
                quick.main([*request,"--sketch",str(self.tmp/"bad.svg")])
        self.assertFalse((self.tmp/"bad.svg").exists())

    def test_index_and_sketch_from_previous_job(self):
        spec=design.resolve(self.doc)
        leaf=self.tmp/"pack"/"弯臂.Z3PRT"
        leaf.parent.mkdir()
        leaf.write_bytes(b"synthetic")
        write_json(self.tmp/"input.json",[spec])
        write_json(self.tmp/"design.json",self.doc)
        write_json(self.tmp/"verified.json",dict(passed=True,files_sha256={leaf.name:digest(leaf)},
                   parts={"弯臂":{"nominal":dict(drivers_mm={},material="Q355B",features=4,bounds_mm=[0,0,0,8,8,8],volume_mm3=1)}}))
        write_json(self.tmp/"design_state.json",dict(format=1,generation=0,changes={},
                   sha256=digest(leaf),design_sha256=design.fingerprint(self.doc)))
        self.assertIn("Ø12(84,0)",self.reply("--next",self.tmp,"--do","查孔1"))
        self.assertIn("深4",self.reply("--index",self.tmp,"--focus","槽1"))
        self.reply("--next",self.tmp,"--do","孔1移到(85,-1)","--sketch",self.tmp/"view.svg")
        self.assertIn("U 85",(self.tmp/"view.svg").read_text("utf8"))
