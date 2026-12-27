"""Offline tests for relational slotted mounting pads and varying rib count."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import compact_model as cm
import design
import language83_design as reader
import model_job
from patterns import expand
import series82


SUPPORT = ("零件可调斜撑座;材料Q355B;底板214×158×18四角R12;"
           "四角长圆孔长30宽12沿X边距X30Y19垫台外扩5高4;"
           "斜耳X-26宽90厚14倾角18轴高102;耳凸台D60高12;"
           "3根筋厚7跨距72长108高54;耳孔D36倒角C1.2")
FIRST = "倾角改为24度，耳孔改为38，筋数改为4，安装槽位置不动"
SECOND = "安装槽长度改为34，垫台加高2，筋厚改为8，筋高改为58，垫台跟随"


class Bracket85Tests(unittest.TestCase):
    def setUp(self):
        (self.base,),self.doc = cm._compile(SUPPORT)

    def test_slots_and_pads(self):
        ops = self.base["operations"]
        for i,(x,y) in enumerate(((77,60),(-77,60),(-77,-60),(77,-60))):
            pad,slot = ops[2+2*i:4+2*i]
            self.assertEqual(pad["origin"],[x,y,9])
            self.assertEqual(slot["origin"],[x,y,-1])
            self.assertFalse(pad["cut"])
            self.assertTrue(slot["cut"])
            self.assertEqual(pad["points"][1],[9,-11,20,0])
            self.assertEqual(slot["points"][1],[9,-6,15,0])
            self.assertEqual(pad["length"] + 9,22)
            self.assertEqual(slot["length"] - 1,23)

    def test_two_changes_and_fixed_spread(self):
        items,_ = series82.revisions(SimpleNamespace(compact=SUPPORT,then=[FIRST,SECOND]))
        self.assertEqual([len(model_job.plan([r[2]])[0]["steps"]) for r in items],[17,18,18])
        for rev,ys in zip(items,([36,0,-36],[36,12,-12,-36],[36,12,-12,-36])):
            op = rev[2]["operations"][-3]
            self.assertEqual([w["origin"][1]-w["length"]/2 for w in expand([op])],ys)
        final = items[-1][2]["operations"]
        self.assertEqual(final[2]["points"][1],[11,-11,22,0])
        self.assertEqual(final[3]["points"][1],[11,-6,17,0])
        self.assertEqual(final[2]["length"],15)
        self.assertEqual(final[-1]["select"]["d"],38)
        self.assertEqual(final[-1]["select"]["axis"],final[-4]["axis"])

    def test_vertical_no_pad(self):
        specs,doc = cm._compile("零件长孔板;底板120×100×10;四角腰孔长20宽8沿Y边距X15Y20")
        self.assertEqual(len(specs[0]["operations"]),5)
        _,_,s,_,linked = design.revise(doc,"底板宽度加10，槽宽改为9")
        a = s["operations"][1]
        self.assertIn("安装槽位置",linked)
        self.assertEqual(a["origin"],[45,35,-1])
        self.assertEqual(a["x_axis"],[0,1,0])
        self.assertEqual(a["points"][1],[5.5,-4.5,10,0])

    def test_guard_and_errors(self):
        for text in ("槽长改为12","槽宽改为40","垫台外扩改为16","底板长度增加8，安装槽位置不动",
                     "四根筋改三根","筋数改为2.5","筋数改为35","筋数改为9根，筋厚改为9",
                     "筋数改为5毫米","筋高改为85","筋跨距改为87","安装槽宽改到14，垫台不动"):
            with self.subTest(text=text),self.assertRaises(ValueError):
                design.revise(self.doc,text)
        for bad in (";四角孔D8边距13",";双筋厚8间距40长50高40"):
            with self.assertRaises(ValueError):
                cm._compile(SUPPORT+bad)

    def test_count_utterance_and_summary(self):
        doc,_,_,edits,_=design.revise(self.doc,"三根筋改成四根，四角长圆孔长度改为32")
        self.assertEqual(edits,{"webCount":4,"mountL":32})
        with patch.object(design,"load_previous",return_value=(doc,{},1,edits)):
            self.assertIn("4筋",reader.describe(Path(".")))
            self.assertIn("间距24",reader.describe(Path("."),"加强筋"))
            self.assertIn("(±77,±60)",reader.describe(Path("."),"安装槽"))

    def test_first_run_and_batch_dry(self):
        with redirect_stdout(StringIO()),patch.object(model_job,"build") as run:
            self.assertEqual(cm.main([SUPPORT]),0)
            self.assertEqual(series82.main(["--compact",SUPPORT,"--then",FIRST,"--then",SECOND]),0)
        run.assert_not_called()
