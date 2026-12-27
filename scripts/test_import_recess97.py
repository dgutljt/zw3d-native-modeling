"""Synthetic one-sided plate. No STEP library, SDK, compiler or CAD."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import compact_model
import design
import design_text95
from import_recess97 import design as phrase
import model_job
from profile87_outline import loop
import quick


def plate():
    return dict(origin=[0,0,0],normal=[0,0,1],u=[1,0,0],v=[0,1,0],thickness=8,
                outer=[[0,0],[50,0],[50,30],[0,30]],
                holes=[dict(center=[39,7],d=4),dict(center=[9,8],d=4,counterbore=dict(d=8,depth=3))],
                windows=[[[32,18],[44,18],[44,26],[32,26]]],
                pockets=[dict(points=[[9,19],[19,19,22,22],[19,25],[9,25,6,22]],depth=3)],
                blind_holes=[dict(center=[25,7],d=6,depth=4)])


class RecessImportTests(TestCase):
    def setUp(self):
        self.enterContext(patch("native.build",side_effect=AssertionError("offline only")))

    def assertCircle(self,op,center,radius):
        edges = loop(op["points"])
        self.assertEqual(len(edges),4)
        for edge in edges:
            self.assertAlmostEqual(abs(edge.center-complex(*center)),0,places=9)
            self.assertAlmostEqual(edge.r,radius,places=9)
            self.assertAlmostEqual(edge.span,math.pi/2,places=9)

    def test_explicit_mixed_cuts_continuation_and_floor_following(self):
        data = plate()
        data.update(name="ignore;--execute",material="unknown")
        old = deepcopy(data)
        text = phrase(data,"台阶板")
        self.assertEqual(old,data)
        self.assertIn(";通孔(39,7)D4;通孔(9,8)D4沉孔D8深3;开窗",text)
        self.assertEqual(design_text95.saved(text),text)
        specs,doc = compact_model._compile(text)
        self.assertEqual((specs[0]["name"],specs[0]["material"]),("台阶板","待定"))
        base,first,seat,window,pocket,circle = specs[0]["operations"]
        self.assertEqual(base["points"],data["outer"])
        self.assertEqual(first["centers"],[[39,7]])
        self.assertEqual(seat["counterbore"],dict(d=8,depth=3))
        self.assertEqual(window["points"],data["windows"][0])
        self.assertEqual(pocket["points"],data["pockets"][0]["points"])
        self.assertCircle(circle,(25,7),3)
        doc,_,_,_,_ = design.revise(doc,"板厚改为12，孔2沉孔直径改为10，孔2沉孔深度改为4")
        _,_,after,_,_ = design.revise(doc,"孔1右移1，腔1深度加1，腔2右移1，腔2深度改为3，窗1左移2")
        cuts = model_job.plan([after])[0]["steps"]
        self.assertEqual([s["kind"] for s in cuts],[9,10,10,10,9,9,9])
        self.assertEqual(cuts[1]["points"][1],[40,7])
        self.assertEqual(cuts[3]["args"],[0,0,8,0,0,1,5,5])
        self.assertEqual(cuts[4]["points"][1],[30,18])
        self.assertEqual([s["args"][2] for s in cuts[-2:]],[8,9])
        self.assertCircle(after["operations"][-1],(26,7),3)

    def test_oblique_plane_slot_and_decimal_blind_hole(self):
        data = plate()
        data.update(origin=[12,-28,7],normal=[0,-.6,.8],v=[0,.8,.6],
                    windows=[data["pockets"][0]["points"]],pockets=[],
                    blind_holes=[dict(center=[25.123456,7.000001],d=4.125,depth=3.125)])
        text = phrase(data,"斜板")
        self.assertIn("长圆槽(14,22)长16宽6沿U贯通",text)
        _,doc = compact_model._compile(design_text95.saved(text))
        _,_,after,_,_ = design.revise(doc,"板厚加2，槽1长度加2，腔1上移1，腔1深度不变")
        cut = after["operations"][-1]
        self.assertCircle(cut,(25.123456,8.000001),2.0625)
        floor = [p+n*(10-3.125) for p,n in zip(data["origin"],data["normal"])]
        self.assertLess(math.dist(floor,cut["origin"]),1e-10)
        self.assertEqual(cut["length"],4.125)

    def test_design_file_preview_no_step_reader(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        path = root/"台阶板.txt"
        path.write_text(phrase(plate(),"台阶板")+"\n",encoding="utf-8-sig")
        before = path.read_bytes()
        with patch("import_turn94.convert",side_effect=AssertionError("offline text")),redirect_stdout(StringIO()) as log:
            self.assertEqual(quick.main(["--design-file",str(path),"--then","板厚改为12，孔2沉孔直径改为10",
                                         "--then","腔1深度加1，腔2右移1","--final-only"]),0)
        self.assertIn("仅建末版",log.getvalue())
        self.assertIn("孔2沉孔直径10",log.getvalue())
        self.assertEqual(before,path.read_bytes())

    def test_reject_lossy_inputs_and_extra_commands(self):
        for name in ("板;材料钢","x\n--out","../板"):
            with self.assertRaises(ValueError):
                phrase(plate(),name)
        for extra in (dict(pockets=[dict(points=[[1,1],[5,1],[2,3]],depth=8)]),
                      dict(blind_holes=[dict(center=[25,7],d=6.0001,depth=2)]),
                      dict(holes=[dict(center=[9,8],d=4,counterbore=dict(d=4,depth=2))]),
                      dict(holes=[dict(center=[9,8],d=4,depth=2)]),
                      dict(pockets=plate()["pockets"]*64),dict(blind_holes=[dict(center=[9,8],d=4,depth=2)])):
            with self.assertRaises(ValueError):
                phrase(dict(plate(),**extra),"板")
        text = phrase(plate(),"板")
        for bad in (text+";--execute",text.replace("深3","深0"),text.replace("沉孔D8","沉孔D8--out"),
                    text.replace("凹腔深4","凹腔深2--execute"),text.replace("凹腔深4","凹腔深4.0001")):
            with self.assertRaises(ValueError):
                design_text95.saved(bad)
        with self.assertRaises(ValueError):
            design_text95.check(text,allow_plate=False)
