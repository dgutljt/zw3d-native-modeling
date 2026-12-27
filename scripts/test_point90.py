"""Offline moves on local contours, including literal designs from earlier jobs."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from assembly import digest
import compact_model
import design
import dxf88
import make_panel
import model_job
import point90
import quick
from zw3d import write_json


BOARD = ("零件多层板;轮廓厚12(0,0)(176,0)(176,92)(148,112)(0,112)闭合;"
         "开窗(20,20)(55,20)弧经(70,35)至(55,50)(20,50)闭合;通孔(18,90)D10;"
         "凹腔深4(96,18)(148,18)(148,48)(118,48)(118,58)(96,58)闭合;"
         "凹腔深3(68,72)(110,72)(110,96)(68,96)闭合")
FIRST = "窗1顶点2右移3，腔2顶点4上移2、轮廓顶点5移到(-2,111)"
NEXT = "窗1经点2U改为72，窗1经点2中心V改为34，板厚加2，腔2深度改为4，孔位不变"


class Point90Tests(TestCase):
    def setUp(self):
        self.enterContext(patch("native.build",side_effect=AssertionError("offline only")))
        self.specs,self.doc = compact_model._compile(BOARD)

    def preview(self,*args):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(quick.main(list(map(str,args))),0)
        return output.getvalue()

    def test_preserve_others_and_bind_only_selected_points(self):
        source = deepcopy(self.doc)
        new,before,after,edits,touched = design.revise(self.doc,FIRST,history=True)
        self.assertEqual(self.doc,source)
        self.assertEqual(before,self.specs[0])
        expect = deepcopy(before)
        ops = expect["operations"]
        ops[0]["points"][4] = [-2,111]
        ops[1]["points"][1][0] = 58
        ops[4]["points"][3][1] = 98
        self.assertEqual(after,expect)
        self.assertEqual(touched,["轮廓","窗1","腔2"])
        self.assertEqual(len(new["parameters"])-len(source["parameters"]),6)
        self.assertEqual(edits[new["labels"]["窗1顶点2U"]],[55,58])
        self.assertEqual(design.resolve(new),after)
        self.assertTrue(point90.can_edit(new["model"]["operations"][1]))
        new,_,spec,delta,_ = design.revise(new,NEXT,edits)
        self.assertEqual(spec["operations"][1]["points"][1],[58,20,72,34])
        self.assertEqual(delta[new["labels"]["窗1经点2V"]],34)
        self.assertEqual(spec["operations"][4]["length"],5)
        self.assertEqual(len(model_job.plan([spec])[0]["steps"]),5)
        third,_,spec,changes,_ = design.revise(new,"窗1顶点2U从58改为59，窗1顶点2V改为19，腔2不变")
        self.assertEqual(spec["operations"][1]["points"][1],[59,19,72,34])
        self.assertEqual(len(changes),2)
        self.assertEqual(len(new["parameters"]),len(third["parameters"]))

    def test_close_arc_and_tilted_frame(self):
        text = ("零件弯片;平面原点(12,-28,7)法向(0,-3,4)U沿+X;"
                "轮廓厚8(0,-10)(45,-10)(45,10)(0,10)弧经(-10,0)闭合")
        specs,doc = compact_model._compile(text)
        new,_,spec,_,_ = design.revise(doc,"轮廓顶点1下移2，轮廓经点4移到（-11.5，-0.5）")
        expected = deepcopy(specs[0])
        expected["operations"][0]["points"][0] = [0,-12]
        expected["operations"][0]["points"][3] = [0,10,-11.5,-.5]
        self.assertEqual(spec,expected)
        self.assertIn("经点4(-11.5,-0.5)",design.summarize(new,spec,1,"轮廓经点"))
        new,_,spec,_,_ = design.revise(new,"轮廓顶点1沿-V移动1.25，轮廓经点4中心U改为-12")
        self.assertEqual(spec["operations"][0]["points"][0],[0,-13.25])
        self.assertIn("顶点4(0,10)起弧",design.summarize(new,spec,2,"轮廓顶点4"))

    def test_bad_targets_conflicts_and_geometry(self):
        old = deepcopy(self.doc)
        for words in ("顶点2右移3","窗2顶点1右移2","腔3顶点1右移2","窗1顶点0上移1",
                      "轮廓顶点6下移1","窗1经点1右移2","窗1顶点2右移-2","窗1顶点2上移0",
                      "窗1顶点2U改为0.0000001","轮廓顶点1U改为-100001",
                      "窗1顶点2右移2，窗1顶点2中心U改为58","窗1顶点2右移3，窗1不变",
                      "轮廓顶点3上移3，轮廓不变","腔2顶点4上移2，腔2顶点4V不变",
                      "窗1经点2移到(55,32)","窗1顶点2移到(20,20)",
                      "窗1顶点1移到(0,20)","窗1顶点4移到(18,90)",
                      "腔2顶点1移到(100,38)","轮廓顶点3移到(-1,20)"):
            with self.subTest(words=words), self.assertRaises(ValueError):
                design.revise(self.doc,words)
        self.assertEqual(self.doc,old)

    def test_move_cannot_collapse_the_closing_edge(self):
        doc = compact_model._compile("零件矩形;轮廓厚10(0,0)(120,0)(120,80)(0,80)闭合")[1]
        for words in ("轮廓顶点4移到(0,0)", "轮廓顶点1移到(0,80)"):
            with self.assertRaisesRegex(ValueError,"首末顶点"):
                design.revise(doc,words)

    def test_driven_and_synthetic_points_are_not_free(self):
        for text in ("零件摇板;轮廓厚8包络孔1R15、孔2R18;通孔(0,0)D10;通孔(90,0)D12",
                     "零件半圆板;轮廓厚8(0,0)(40,0)弧经(20,20)闭合",
                     "零件圆板;轮廓厚8(0,0)弧经(10,-10)至(20,0)弧经(10,10)闭合"):
            doc = compact_model._compile(text)[1]
            self.assertFalse(point90.can_edit(doc["model"]["operations"][0]))
            with self.assertRaises(ValueError):
                design.revise(doc,"轮廓顶点1右移1")
        doc = compact_model._compile(BOARD+";长圆槽(128,74)长20宽7沿U")[1]
        self.assertFalse(point90.can_edit(doc["model"]["operations"][-1]))
        with self.assertRaises(ValueError):
            design.revise(doc,"槽1顶点1右移1")

    def test_rounds_sketch_and_saved_literal_design(self):
        args = ("--do",BOARD,"--then",FIRST,"--then",NEXT)
        for tail in ((),("--final-only",)):
            self.assertIn("窗1顶点2U58",self.preview(*args,*tail))
        with self.assertRaises(ValueError):
            self.preview("--do",BOARD,"--then","窗1顶点1移到(0,0)","--then",FIRST,"--final-only")
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        drawing = root/"预览.html"
        self.preview(*args,"--sketch",drawing)
        self.assertIn("局部",drawing.read_text("utf8"))
        leaf = root/"pack"/"多层板.Z3PRT"
        leaf.parent.mkdir()
        leaf.write_bytes(b"offline")
        nominal = dict(drivers_mm={},material="待定",features=5,bounds_mm=[0,0,0,176,112,12],volume_mm3=1)
        write_json(root/"input.json",self.specs)
        write_json(root/"design.json",self.doc)
        write_json(root/"design_state.json",dict(format=1,generation=0,changes={},sha256=digest(leaf),
                                               design_sha256=design.fingerprint(self.doc)))
        write_json(root/"verified.json",dict(parts={"多层板":dict(nominal=nominal)},files_sha256={leaf.name:digest(leaf)}))
        self.assertIn("顶点2(55,20)起弧",self.preview("--index",root,"--focus","窗1顶点"))
        self.assertIn("经点2(70,35)",self.preview("--next",root,"--do","查窗1经点2"))
        self.assertIn("窗1顶点2U 55→58",self.preview("--next",root,"--do",FIRST))
        self.assertIn("仅建末版",self.preview("--next",root,"--do",FIRST,"--then",NEXT,"--final-only"))
        self.assertEqual(design.load_previous(root)[0],self.doc)

    def test_dxf_keep_other_samples(self):
        raw = make_panel.drawing()
        doc,before,_ = dxf88.compile_profile(raw,"定位板",14,outline_layer="OUTLINE",
                         holes_layer="HOLES",window_layer="WINDOWS",pocket_layer="POCKETS",pocket_depth=4)
        words = "轮廓经点2右移1，窗1顶点2右移1，腔2顶点4上移1"
        _,_,spec,_,_ = design.revise(doc,words)
        expected = deepcopy(before)
        ops = expected["operations"]
        ops[0]["points"][1][2] += 1
        ops[7]["points"][1][0] += 1
        ops[10]["points"][3][1] += 1
        self.assertEqual(spec,expected)
        path = Path(self.enterContext(TemporaryDirectory())).resolve()/"板.dxf"
        path.write_bytes(raw)
        out = self.preview("--dxf",path,"--thickness","14","--outline-layer","OUTLINE",
                           "--holes-layer","HOLES","--window-layer","WINDOWS","--pocket-layer","POCKETS",
                           "--pocket-depth","4","--then",words,"--final-only")
        self.assertIn("窗1顶点2U=-15",out)
        self.assertIn("腔2顶点4V=-19",out)
