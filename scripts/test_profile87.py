"""Offline comparisons of profile phrases, plane operations and design continuation."""
from contextlib import redirect_stdout
from io import StringIO
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from assembly import digest
import compact_model
import design
import do85
import model_job
import profile87_outline
import quick
from zw3d import write_json


ROD = ("零件连杆;材料45钢;轮廓厚12 (0,-16)(100,-16)弧经(116,0)至(100,16)(0,16)弧经(-16,0)闭合;"
       "通孔(0,0)D14;通孔(100,0)D12;长圆槽(50,0)长42宽10沿U")
ARM = ("零件弯臂;材料Q355B;平面原点(12,-28,7)法向(0,-3,4)U沿+X;轮廓厚10"
       "(0,-15)(84,-15)弧经(99,0)至(84,15)(50,15)弧经(40,5)至(30,15)"
       "(22,15)(22,56)弧经(0,78)至(-22,56)(-22,0)闭合;"
       "通孔(84,0)D12;通孔(0,56)D20;长圆槽(0,13)长26宽8沿V深4")


class Profile87Tests(TestCase):
    def preview(self, *args):
        output = StringIO()
        with redirect_stdout(output), patch("native.build",side_effect=AssertionError):
            self.assertEqual(quick.main(list(args)),0)
        return output.getvalue()

    def test_two_arcs_and_two_distinct_bores(self):
        specs,doc=compact_model._compile(ROD)
        steps=model_job.plan(specs)[0]["steps"]
        self.assertEqual([s["kind"] for s in steps],[9,10,10,9])
        self.assertEqual(steps[0]["points"][1:],[[0,-16],[100,-16,116,0],[100,16],[0,16,-16,0]])
        new,_,after,_,_=design.revise(doc,"通孔1直径改为16，厚度改为16，槽长改为48")
        ops=after["operations"]
        self.assertEqual([op["length"] for op in ops],[16,18,18,18])
        self.assertEqual([op["d"] for op in ops[1:3]],[16,12])
        self.assertEqual(ops[-1]["points"][1],[69,-5,74,0])
        self.assertEqual(design.resolve(doc),specs[0])
        with self.assertRaises(ValueError):
            design.revise(new,"孔径改为18")

    def test_inclined_normal_and_top_referenced_slot_depth(self):
        specs,doc=compact_model._compile(ARM)
        base,_,_,slot=specs[0]["operations"]
        self.assertEqual(base["normal"],[0,-.6,.8])
        self.assertEqual(base["x_axis"],[1,0,0])
        edges=profile87_outline.loop(base["points"])
        self.assertEqual([(round(e.r),e.sign) for e in edges if e.center is not None],[(15,1),(10,-1),(22,1)])
        self.assertEqual(slot["origin"],[12,-31.6,11.8])
        self.assertEqual(slot["length"],5)
        next_doc,_,_,_,_=design.revise(doc,"通孔1直径改为16，槽深改为5")
        after=design.revise(next_doc,"厚度改为14，槽长改为30")[2]["operations"][-1]
        self.assertLess(math.dist(after["origin"],[12,-33.4,14.2]),1.e-8)
        self.assertEqual(after["length"],6)
        self.assertEqual(after["points"][1],[4,24,0,28])
        for wrong in ("厚度改为4","槽深改为11","槽长改为8","槽长改为80","通孔2直径改为46"):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                design.revise(doc,wrong)

    def test_regular_and_final_only_batches(self):
        for target in (ROD,ARM):
            start = ["--do",target,"--then","厚度加2","--then","槽宽加1"]
            self.assertIn("预览",self.preview(*start))
            self.assertIn("仅建末版",self.preview(*start,"--final-only"))
        with self.assertRaises(ValueError):
            self.preview("--do",ROD,"--then","槽宽改为36","--final-only")

    def test_arbitrary_plane_and_shared_diameter(self):
        stem = ("零件载板；平面原点（4，7，-9）法向-Y U沿Z；"
                "闭合轮廓厚度6mm（0，0）至（0，40）至（54，40）至（54，0）闭合；")
        text = stem+"通孔组(9,9)(45,9)(27,30)直径5.5"
        self.assertIn("3孔",self.preview("--do",text))
        specs,doc=compact_model._compile(text)
        op=specs[0]["operations"][1]
        self.assertEqual(op["origin"],[4,8,-9])
        self.assertEqual((op["normal"],op["x_axis"]),([0,-1,0],[0,0,1]))
        self.assertEqual(design.revise(doc,"孔径改为6")[2]["operations"][1]["d"],6)
        for bad in (text.replace("U沿Z","U沿Y"),text.replace("-Y","(0,0,0)"),
                    stem+"长圆槽(20,15)长10宽3沿X",text+";多开一个孔"):
            with self.assertRaises(ValueError):
                compact_model.compile_text(bad)

    def test_self_crossings_overlaps_broken_arcs_and_touching_holes(self):
        bad = ["(0,0)(40,30)(40,0)(0,20)", "(0,0)(40,0)(40,20)弧经(20,-5)至(0,20)",
               "(0,0)(20,0)(10,10)(0,0)(0,0)",
               "(0,0)(20,0)(10,0)(0,20)", "(0,0)弧经(10,0)至(20,0)(20,20)(0,20)",
               "(0,0)(50,0)(50,25)(20,25)(20,0)(0,25)", "(0,0)(10,0)弧经(10,10)",
               "(0,0)(20,0)(20,20)闭合(0,20)", "(0,0)(20,0)(0,20);通孔(4,4)D8",
               "(0,0)(40,0)(40,40)(0,40);通孔(20,20)D10;通孔(20,20)D4",
               "(0,0)(40,0)(40,40)(0,40);通孔(20,20)D10;长圆槽(20,26)长16宽4沿U"]
        for text in bad:
            with self.subTest(text=text), self.assertRaises(ValueError):
                compact_model.compile_text("零件试片;轮廓厚6"+text)
        _,doc=compact_model._compile(ROD)
        for bad in ("槽长改为88","槽宽改为33","孔1直径改为32"):
            with self.assertRaises(ValueError):
                design.revise(doc,bad)

    def test_two_edge_segment_closes_without_turning_arcs_into_facets(self):
        for loop in ("(0,0)(40,0)弧过(20,20)闭合","(0,0)弧经(20,-20)至(40,0)弧经(20,20)闭合"):
            spec,=compact_model.compile_text("零件月牙;轮廓厚8"+loop)
            arcs=[e for e in profile87_outline.loop(spec["operations"][0]["points"]) if e.center is not None]
            self.assertGreaterEqual(len(arcs),2)
            self.assertTrue(all(abs(e.r-20)<1e-6 for e in arcs))

    def test_next_keeps_the_design_and_does_not_hijack_legacy_recovery(self):
        root=Path(self.enterContext(TemporaryDirectory())).resolve()
        specs,doc=compact_model._compile(ARM)
        leaf=root/"pack"/"弯臂.Z3PRT"
        leaf.parent.mkdir()
        leaf.write_bytes(b"offline fixture")
        nominal=dict(drivers_mm={},material="Q355B",features=4,bounds_mm=[0,0,0,8,8,8],volume_mm3=1)
        write_json(root/"verified.json",dict(parts={"弯臂":dict(nominal=nominal)},files_sha256={leaf.name:digest(leaf)}))
        write_json(root/"input.json",specs)
        write_json(root/"design.json",doc)
        write_json(root/"design_state.json",dict(format=1,generation=0,changes={},sha256=digest(leaf),
                                               design_sha256=design.fingerprint(doc)))
        args = ["--next",str(root),"--do","槽深改为5"]
        self.assertIn("槽1深度",self.preview(*args))
        self.assertIn("仅建末版",self.preview(*args,"--then","厚度改为14","--final-only"))
        legacy=root/"legacy"
        legacy.mkdir()
        write_json(legacy/"input.json",[])
        write_json(legacy/"design.json",{"labels":{"座孔":"Bore"}})
        self.assertEqual(do85.route(["--next",str(legacy),"--do","二轴座孔改为145，四向槽深不变"])[0],
                         "--derived-seat")
