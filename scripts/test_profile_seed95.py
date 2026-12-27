"""Offline replay and exclusion tests for the optional sketch seed."""
from copy import deepcopy
import math
from unittest import TestCase
from unittest.mock import patch

import compact_model
import design
from import_profile95 import design as phrase
from profile_seed95 import NOTE, seed
from test_import_profile95 import board


def pair(text):
    specs,doc = compact_model._compile(text)
    return specs[0],doc


class SeedTests(TestCase):
    def setUp(self):
        for target in ("native.build","native.execute","native.resolve_tools"):
            self.enterContext(patch(target,side_effect=AssertionError("offline")))

    def test_replay_preserves_numbers_and_edited_points_without_mutating_input(self):
        start = phrase(board(),recognize_slots=False)
        spec,doc = pair(start)
        self.assertEqual(seed(spec,doc),start)
        for words in ("孔1直径改为12，孔2左移1，板厚加2","窗1经点2右移1","窗1右移2",
                      "轮廓经点4左移2，轮廓顶点2右移1","窗1顶点1下移1"):
            doc,_,spec,_,_ = design.revise(doc,words)
            old = deepcopy((spec,doc))
            text = seed(spec,doc)
            self.assertIsNotNone(text,words)
            self.assertEqual((spec,doc),old)
            saved,new = pair(text)
            self.assertEqual(saved,spec)
        self.assertEqual(saved["operations"][-1]["points"][1],[68,-5,74,0])
        _,_,advanced,_,_ = design.revise(new,"孔2直径改为13，窗1左移1")
        self.assertEqual([op["d"] for op in advanced["operations"][1:3]],[12,13])
        self.assertEqual(advanced["operations"][-1]["points"][1],[67,-5,73,0])

    def test_tilted_placement_and_constant_metadata(self):
        n = [x/math.sqrt(14) for x in (1,2,3)]
        u = [x/math.sqrt(182) for x in (13,-2,-3)]
        v = [x/math.sqrt(13) for x in (0,3,-2)]
        data = board(origin=[x*37.678912345678 for x in n],normal=n,u=u,v=v)
        text = phrase(data).replace("零件轮廓板;","零件部件A;材料Q355B;")
        spec,doc = pair(text)
        cmd = seed(spec,doc)
        self.assertTrue(cmd.startswith("零件轮廓板;平面原点"))
        self.assertNotIn("Q355B",cmd)
        self.assertIn("不恢复设计历史",NOTE)
        fresh,_ = pair(cmd)
        self.assertEqual((fresh["name"],fresh["material"]),("轮廓板","待定"))
        for a,b in zip(spec["operations"],fresh["operations"]):
            for k in ("origin","normal","x_axis"):
                self.assertLess(math.dist(a[k],b[k]),3e-12)
            for k in ("points","centers","length","d","profile_cut"):
                self.assertEqual(a.get(k),b.get(k))

    def test_do_not_flatten_constraints_or_reinterpret_other_cuts(self):
        base = "零件底板;轮廓厚10(0,0)(90,0)(90,70)(0,70)闭合;"
        for tail in ("凹腔深4(10,10)(50,10)(50,30)(10,30)闭合",
                     "通孔(16,16)D6沉孔D12深3","长圆槽(40,40)长30宽8沿V深4",
                     "通孔组(10,10)(40,10)D6","孔阵列(15,15)3列2行列距20行距25D5"):
            with self.subTest(case=tail):
                self.assertIsNone(seed(*pair(base+tail)))
        self.assertIsNone(seed(*pair("零件轴套;回转剖面(0,8)(0,20)(15,20)(15,8)闭合")))

    def test_decline_same_geometry_with_hidden_bindings_or_mismatched_spec(self):
        spec,doc = pair(phrase(board()))
        linked = deepcopy(doc)
        linked["model"]["operations"][2]["d"] = "=bore1"
        self.assertEqual(design.resolve(linked),spec)
        self.assertIsNone(seed(spec,linked))
        for field,extra in (("formulas",{"x":"profileT*2"}),("checks",{"厚度":"profileT<30"}),
                            ("direct",{"profileT":"plateT"}),("parameters",{"grid1U":42})):
            changed = deepcopy(doc)
            changed[field].update(extra)
            self.assertIsNone(seed(spec,changed))
        for key,value in (("length",2),("origin",[1,1,-1]),("normal",[0,1,0]),("x_axis",[0,1,0])):
            changed = deepcopy(spec)
            changed["operations"][-1][key] = value
            self.assertIsNone(seed(changed,doc))
        missing = deepcopy(spec)
        missing["operations"].pop()
        self.assertIsNone(seed(missing,doc))
        self.assertIsNone(seed(spec,{"native_plate":True}))
        self.assertIsNone(seed(None,None))
