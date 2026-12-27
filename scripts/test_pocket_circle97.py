"""Independent diameter, depth and shift for verified circular pockets."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import compact_model
import design
from design_text95 import saved
from import_recess97 import design as phrase, _pocket
import model_job
from profile87_outline import loop
from profile_seed95 import seed


def plate():
    return phrase(dict(origin=[12,-28,7],normal=[0,-.6,.8],u=[1,0,0],v=[0,.8,.6],thickness=18,
                       outer=[[0,0],[90,0],[90,60],[0,60]],
                       holes=[dict(center=[12,45],d=6,counterbore=dict(d=12,depth=3))],windows=[],
                       pockets=[dict(points=[[9,19],[19,19,22,22],[19,25],[9,25,6,22]],depth=3)],
                       blind_holes=[dict(center=[45,28],d=10,depth=4)]),"测试板")


class CircularPocketTests(TestCase):
    def setUp(self):
        self.enterContext(patch("native.build",side_effect=AssertionError("offline only")))
        self.text = plate()
        (self.spec,),self.doc = compact_model._compile(self.text)

    def assertRound(self,spec,center,d,depth):
        base,*_,cut = spec["operations"]
        for edge in loop(cut["points"]):
            self.assertAlmostEqual(abs(edge.center-center),0,places=8)
            self.assertAlmostEqual(edge.r,d/2,places=8)
        floor = [p+n*(base["length"]-depth) for p,n in zip(base["origin"],base["normal"])]
        self.assertEqual(cut["origin"],floor)
        self.assertEqual(cut["length"],depth+1)

    def test_single_field_history_then_combined_shift_depth_and_diameter(self):
        original = deepcopy(self.doc)
        updated,before,part,changes,linked = design.revise(self.doc,"腔2直径改为16",history=True)
        self.assertEqual(self.doc,original)
        self.assertEqual(before,self.spec)
        self.assertEqual(changes,{"pocket2Dia":[10,16]})
        self.assertEqual(linked,["腔2"])
        self.assertEqual(part["operations"][:-1],before["operations"][:-1])
        self.assertRound(part,45+28j,16,4)
        new,_,spec,_,_ = design.revise(updated,"腔2右移2，凹腔2直径加2，板厚改为20，腔2深度改为5")
        self.assertRound(spec,47+28j,18,5)
        self.assertIn("圆心(47,28) 直径18 深5",design.summarize(new,spec,2,"腔2"))
        self.assertEqual(len(model_job.plan([spec])[0]["steps"]),5)
        text = saved(seed(spec,new)+"\n改型 腔2直径改为12.125")
        specs,doc = compact_model._compile(text)
        self.assertRound(specs[0],47+28j,12.125,5)
        moved = design.revise(doc,"腔2整体下移1")[0]
        self.assertRound(design.revise(moved,"腔2直径改为14")[2],47+27j,14,5)

    def test_old_record_and_direct_resolution_keep_one_center(self):
        old = deepcopy(self.doc)
        old["parameters"].pop("pocket2Dia")
        for name in ("腔2直径","凹腔2直径"):
            old["labels"].pop(name)
        new,_,part,edits,_ = design.revise(old,"腔2直径从10改为12",history=True)
        self.assertEqual(edits,{"pocket2Dia":[10,12]})
        self.assertNotIn("pocket2Dia",old["parameters"])
        self.assertRound(part,45+28j,12,4)
        new["parameters"]["pocket2Dia"] = 14
        self.assertRound(design.resolve(new),45+28j,14,4)

    def test_rotated_start_and_winding_stay_fixed(self):
        for sign in (1,-1):
            rows = [[45+x,28+sign*y,round(45+.8*x-.6*y,6),round(28+sign*(.6*x+.8*y),6)]
                    for x,y in ((3,4),(-4,3),(-3,-4),(4,-3))]
            text = self.text.rsplit(";",1)[0]+";"+_pocket(rows,4)
            _,doc = compact_model._compile(text)
            _,_,spec,_,_ = design.revise(doc,"腔2直径改为18")
            self.assertRound(spec,45+28j,18,4)
            points = spec["operations"][-1]["points"]
            self.assertEqual(points[0],[50.4,28+sign*7.2,45,28+sign*9])
            self.assertEqual([edge.sign for edge in loop(points)],[sign]*4)

    def test_non_circular_or_ambiguous_edits_and_interference_fail(self):
        _,other = compact_model._compile(self.text.replace("弧经(48,24)","弧经(48,24.01)"))
        with self.assertRaisesRegex(ValueError,"四段"):
            design.revise(other,"腔2直径改为16")
        for words in ("腔1直径改为12","腔2改为9","腔2直径改为0","腔2直径改为12.0001",
                      "腔2直径改为100","腔2直径改为20，腔2左移18","腔2直径改为12，腔2不变"):
            with self.subTest(words=words),self.assertRaises(ValueError):
                design.revise(self.doc,words)
        self.assertEqual(design.resolve(self.doc),self.spec)
