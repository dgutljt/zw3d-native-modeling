"""Offline whole-loop moves, mixed with earlier point edits and real DXF parsing."""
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
from handoff83 import Bundle
import live84
import make_panel
import model_job
import quick
from test_point90 import BOARD
from zw3d import write_json


MOVE = "窗1右移5，腔1整体下移3"
TWO = "窗1整体沿-U移动1.5，窗1整体沿+V移动2"


class Shift91Tests(TestCase):
    def setUp(self):
        self.enterContext(patch("native.build",side_effect=AssertionError("offline only")))
        self.enterContext(patch("session.Session",side_effect=AssertionError("offline only")))
        specs,self.doc = compact_model._compile(BOARD)
        self.spec = specs[0]

    def preview(self,*args):
        with redirect_stdout(StringIO()) as buf:
            self.assertEqual(quick.main([str(a) for a in args]),0)
        return buf.getvalue()

    def shifted(self,a,b,u,v):
        self.assertEqual(a.keys(),b.keys())
        self.assertEqual(dict(a,points=[]),dict(b,points=[]))
        self.assertEqual(len(a["points"]),len(b["points"]))
        for old,new in zip(a["points"],b["points"]):
            self.assertEqual(len(old),len(new))
            for j,(x,y) in enumerate(zip(old,new)):
                self.assertAlmostEqual(y-x,(u,v)[j%2],places=10)

    def test_compact_history_and_two_axes(self):
        original = deepcopy(self.doc)
        new,before,after,edits,touched = design.revise(self.doc,MOVE,history=True)
        self.assertEqual(self.doc,original)
        self.assertEqual(before,self.spec)
        self.assertEqual(touched,["窗1","腔1"])
        self.assertEqual(len(new["parameters"]),len(original["parameters"])+2)
        self.assertEqual({design.cn.label(new,k):v for k,v in edits.items()},
                         {"窗1累计位移U":[0,5],"腔1累计位移V":[0,-3]})
        for i,op in enumerate(before["operations"]):
            changed = after["operations"][i]
            if i==1:
                self.shifted(op,changed,5,0)
            elif i==3:
                self.shifted(op,changed,0,-3)
            else:
                self.assertEqual(op,changed)
        last,_,spec,edits,_ = design.revise(new,TWO,edits,history=True)
        self.shifted(after["operations"][1],spec["operations"][1],-1.5,2)
        self.assertEqual(list(edits.values()),[[5,3.5],[0,2]])
        self.assertEqual(design.resolve(last),spec)
        self.assertEqual(len(model_job.plan([spec])[0]["steps"]),5)
        _,_,back,_,_ = design.revise(last,"窗1左移3.5，窗1沿V移动-2，凹腔1向上平移3毫米")
        self.assertEqual(back,before)

    def test_move_then_point_then_move_and_point_again(self):
        doc = design.revise(self.doc,MOVE)[0]
        new,_,spec,edits,_ = design.revise(doc,"窗1经点2右移1，窗1顶点3上移1，凹腔1不变",history=True)
        self.assertEqual(list(edits.values()),[[75,76],[50,51]])
        moved,_,after,edits,_ = design.revise(new,TWO,edits,history=True)
        self.assertEqual(len(edits),2)
        self.shifted(spec["operations"][1],after["operations"][1],-1.5,2)
        self.assertEqual(moved["model"]["operations"][1]["points"][1][2:],["=via1_2U","=via1_2V"])
        self.assertEqual(moved["model"]["operations"][1]["points"][2],["=vtx1_3U","=vtx1_3V"])
        self.assertIn("经点2(74.5,37)",design.summarize(moved,after,3,"窗1经点2"))
        last,_,end,edits,_ = design.revise(moved,"窗1顶点3V从53改为54，窗1经点2移到(75,38)，腔1右移2",
                                            edits,history=True)
        self.assertEqual(end["operations"][1]["points"][2],[58.5,54])
        self.assertEqual(end["operations"][1]["points"][1][2:],[75,38])
        self.assertEqual(design.resolve(last),end)

    def test_last_of_64_windows_adds_two_values_only(self):
        rows = ["零件窗架","轮廓厚12(0,0)(260,0)(260,260)(0,260)闭合"]
        for i in range(64):
            x,y = 12+32*(i%8),12+32*(i//8)
            rows.append(f"开窗({x},{y})({x+10},{y})({x+10},{y+10})({x},{y+10})闭合")
        _,doc = compact_model._compile(";".join(rows))
        moved,before,after,edits,touched = design.revise(doc,"窗64右移5，窗64下移2，窗1不变",history=True)
        self.assertEqual(len(moved["parameters"])-len(doc["parameters"]),2)
        self.assertEqual(len(edits),2)
        self.assertEqual(touched,["窗64"])
        self.assertEqual(before["operations"][:-1],after["operations"][:-1])
        self.shifted(before["operations"][-1],after["operations"][-1],5,-2)

    def test_conflicts_and_geometry_checks(self):
        for w in ("窗1整体上移1，窗1顶点2右移3","窗1经点2U改为66，窗1右移1"):
            with self.subTest(w=w), self.assertRaisesRegex(ValueError,"分两轮"):
                design.revise(self.doc,w)
        for w in ("窗1右移3，开窗1左移1","窗1左移20","窗1右移26","窗1上移40","腔2上移16",
                  "窗1右移0","窗1右移-2","窗1沿-U移动-2","窗1下移0.0000001","腔3上移1",
                  "腔1移到(20,23)","窗1中心改为(30,20)","窗1右移2，窗1整体不变",
                  "窗1整体下移2，窗1顶点2V不变","腔1整体右移3，凹腔1不变"):
            with self.subTest(w=w),self.assertRaises(ValueError):
                design.revise(self.doc,w)
        doc,_,_,edits,_ = design.revise(self.doc,"窗1左移1，窗1经点2V不变，腔1整体不变",history=True)
        for w in ("再加2","窗1累计位移U改为3"):
            with self.subTest(w=w),self.assertRaises(ValueError):
                design.revise(doc,w,edits)
        formula = deepcopy(self.doc)
        formula["model"]["operations"][1]["points"][0][0] = "=profileT+8"
        with self.assertRaisesRegex(ValueError,"其他公式"):
            design.revise(formula,MOVE)

    def test_tilted_plate_with_split_arc_depth_and_array(self):
        text = ("零件端板;平面原点(12,-28,7)法向(0,-3,4)U沿+X;"
                "轮廓厚12(0,0)(174,0)(174,112)(0,112)闭合;"
                "开窗(20,20)(56,20)弧经(38,38)闭合;"
                "凹腔深4(90,18)(145,18)(145,48)(90,48)闭合;"
                "孔阵列(14,64)4列2行列距20行距20D6")
        specs,doc = compact_model._compile(text)
        new,_,spec,edits,_ = design.revise(doc,"开窗1上移1，腔1右移2，腔1深度改为6，列距改为21")
        self.assertEqual(len(edits),4)
        self.shifted(specs[0]["operations"][1],spec["operations"][1],0,1)
        self.assertEqual(spec["operations"][2]["length"],7)
        self.assertEqual(new["parameters"]["bore2U"],35)
        model_job.plan([spec])

    def test_dxf_and_modes(self):
        raw = make_panel.drawing()
        doc,before,_ = dxf88.compile_profile(raw,"定位板",14,outline_layer="OUTLINE",
            holes_layer="HOLES",window_layer="WINDOWS",pocket_layer="POCKETS",pocket_depth=4)
        new,_,spec,_,_ = design.revise(doc,MOVE)
        self.shifted(before["operations"][7],spec["operations"][7],5,0)
        self.shifted(before["operations"][9],spec["operations"][9],0,-3)
        self.assertEqual(len(new["parameters"])-len(doc["parameters"]),2)
        with self.assertRaises(ValueError):
            design.revise(doc,"窗1上移12")
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        src = root/"板.dxf"
        src.write_bytes(raw)
        args = ("--dxf",src,"--thickness","14","--outline-layer","OUTLINE","--holes-layer","HOLES",
                "--window-layer","WINDOWS","--pocket-layer","POCKETS","--pocket-depth","4")
        self.assertIn("窗1累计位移U=3.5",self.preview(*args,"--then",MOVE,"--then",TWO,"--final-only"))
        self.preview(*args,"--then",MOVE,"--sketch",root/"板.svg")
        self.assertTrue((root/"板.svg").is_file())
        self.assertEqual(raw,src.read_bytes())
        req = ("--do",BOARD,"--then",MOVE,"--then",TWO)
        for flags in ((),("--final-only",)):
            self.assertIn("窗1累计位移U3.5",self.preview(*req,*flags))
        self.assertIn("窗1累计位移U3.5",self.preview("--live","--brief","--",*req,"--final-only"))

    def test_previous_job_and_live_continuation(self):
        initial = design.revise(self.doc,"窗1顶点2上移1")[0]
        doc,_,spec,edits,_ = design.revise(initial,"窗1整体上移1",history=True)
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        leaf = root/"pack"/"多层板.Z3PRT"
        leaf.parent.mkdir()
        leaf.write_bytes(b"offline")
        nominal = dict(drivers_mm={},material="待定",features=5,bounds_mm=[0,0,0,176,112,12],volume_mm3=1)
        write_json(root/"input.json",[spec])
        write_json(root/"design.json",doc)
        write_json(root/"design_state.json",dict(format=1,generation=2,changes=edits,sha256=digest(leaf),
                                               design_sha256=design.fingerprint(doc)))
        write_json(root/"verified.json",dict(parts={"多层板":dict(nominal=nominal)},files_sha256={leaf.name:digest(leaf)}))
        self.assertIn("窗1累计位移V",Bundle(root).inspect())
        text = self.preview(*live84.continuation(root,MOVE,unified=True))
        self.assertIn("窗1累计位移U 0→5",text)
        self.assertNotIn("顶点2",text)
        self.assertIn("仅建末版",self.preview("--next",root,"--do",MOVE,"--then","窗1顶点2下移1","--final-only"))
        self.assertEqual(design.load_previous(root)[0],doc)
