"""Offline planning, continuation and readback for profile counterbores."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import compact_model
import design
import model_job
import quick
from zw3d import write_json


PLATE = "零件定位板;材料45钢;轮廓厚12(0,0)(120,0)(120,80)(0,80)闭合;"
PILOT = "通孔(20,15)D6"
SEAT = PILOT+"沉孔D12深4"
MIXED = (PLATE+SEAT+";长圆槽(60,42)长30宽10角度15度深5;"
         "通孔组(90,15)(100,60)D8沉孔D15深4;通孔(18,60)D6")


def compile_part(text):
    specs,doc = compact_model._compile(text)
    return doc,specs[0],model_job.plan(specs)[0]


class CounterboreTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("native.resolve_tools",side_effect=AssertionError("offline only")))

    def test_mixed_stable_numbers_and_revisions(self):
        doc,spec,job = compile_part(MIXED)
        self.assertEqual([s["source_index"] for s in job["steps"]],[0,1,1,2,3,3,4])
        self.assertEqual(len(spec["operations"]),5)
        self.assertEqual(len(doc["features"]["孔位"]),3)
        edits = ["孔1移到(24,20)，板厚改为15","孔1沉孔直径改为14，孔1沉孔深度改为6",
                 "孔组2沉孔直径改为17，孔组2沉孔深度改为5，槽1左移5"]
        for words in edits:
            doc,_,spec,_,_ = design.revise(doc,words)
        steps = model_job.plan([spec])[0]["steps"]
        for i,j,count,floor,depth,r in ((1,2,1,9,6,7),(4,5,2,10,5,8.5)):
            self.assertEqual(steps[i]["points"],steps[j]["points"])
            self.assertEqual(len(steps[j]["points"]),count+1)
            self.assertTrue(steps[j]["cut"])
            self.assertEqual(steps[j]["args"],[0,0,floor,0,0,1,depth+1,r])
        self.assertEqual(steps[1]["points"][1][:2],[24,20])
        self.assertEqual(steps[1]["args"][6],17)
        note = design.summarize(doc,spec,3)
        for label in ("槽1","孔组2","孔3","沉孔Ø14深6","沉孔Ø17深5"):
            self.assertIn(label,note)
        args = ["--do",MIXED]
        for edit in edits:
            args += ["--then",edit]
        with redirect_stdout(StringIO()) as log:
            self.assertEqual(quick.main([*args,"--final-only","--step"]),0)
        self.assertIn("7 步",log.getvalue())

    def test_oblique_and_postfix(self):
        text = PLATE.replace("轮廓","平面原点(12,-28,7)法向(0,-3,4)U沿+X;轮廓")
        _,spec,job = compile_part(text+PILOT+";孔1平底沉孔直径12深度4")
        self.assertEqual(spec,compile_part(text+SEAT)[1])
        a,b = job["steps"][1:]
        self.assertEqual(a["points"],b["points"])
        self.assertEqual(b["kind"],10)
        for x,y in zip(b["args"],[12,-32.8,13.4,0,-.6,.8,5,6]):
            self.assertAlmostEqual(x,y)

    def test_grid_and_envelope(self):
        doc,_,_ = compile_part(PLATE+"孔阵列(14,14)3列3行列距20行距20D6;孔5沉孔D14深4")
        doc,_,spec,_,_ = design.revise(doc,"孔5左移1，孔5沉孔深度改为6")
        doc,_,spec,_,_ = design.revise(doc,"孔阵列列距改为22")
        self.assertIn("孔5 Ø6(35,34) 沉孔Ø14深6",design.summarize(doc,spec,2,"孔5"))
        self.assertIn("9孔",design.summarize(doc,spec,2))
        self.assertEqual(sum("counterbore" in o for o in spec["operations"]),1)
        doc,_,_ = compile_part("零件耳板;轮廓厚12包络孔1R14、孔2R16;"+SEAT+";通孔(90,15)D8")
        doc,before,after,_,_ = design.revise(doc,"孔1左移5")
        self.assertNotEqual(before["operations"][0],after["operations"][0])
        self.assertRaises(ValueError,design.revise,doc,"孔1外半径改为6")

    def test_outer_rim_drives_clearance_and_invalid_inputs_stop(self):
        for extra in (SEAT+";通孔(29,15)D6", SEAT+";长圆槽(20,25)长24宽8沿U",
                      PILOT+"沉孔D6深4", PILOT+"沉孔D12深12", PILOT+"沉孔D12深0",
                      SEAT+";孔1沉孔D18深6", PILOT+";孔2沉孔D16深4",
                      "通孔组(20,15)(30,15)D5沉孔D10深4",
                      "通孔组(20,15)(70,15)D5;孔1沉孔D10深4"):
            with self.subTest(extra=extra),self.assertRaises(ValueError):
                compile_part(PLATE+extra)
        doc,spec,_ = compile_part(PLATE+SEAT)
        for edit in ("板厚改为4","孔1沉孔直径改为5","孔1直径改为12","孔1移到(6,15)"):
            self.assertRaises(ValueError,design.revise,doc,edit)
        bad = deepcopy(spec)
        bad["operations"][1]["origin"][2] = 0
        self.assertRaises(ValueError,model_job.plan,[bad])

    def test_portable_recipe_and_reopened_volume(self):
        doc,spec,job = compile_part(PLATE+SEAT)
        base = 120*80*12
        through = base-math.pi*3**2*12
        final = through-math.pi*(6**2-3**2)*4
        rows = [["make_start","0"],*[["step",str(i),str(v)] for i,v in enumerate((base,through,final))],
                ["solid","nominal","3","45钢",str(final),"0","0","0","120","80","12"],
                *[["feature","nominal",str(i),"Extrude","0"] for i in range(3)],["make_done","0"],["end","0"]]
        with TemporaryDirectory() as work:
            root = Path(work)
            (root/"pack").mkdir()
            for ext in (".Z3PRT",".stp"):
                (root/"pack"/("定位板"+ext)).write_bytes(b"fixture")
            proof = model_job.verify([job],root,rows)
            write_json(root/"verified.json",proof)
            write_json(root/"input.json",[spec])
            write_json(root/"design.json",doc)
            write_json(root/"design_state.json",dict(format=1,generation=0,changes={},
                       sha256=proof["files_sha256"]["定位板.Z3PRT"],design_sha256=design.fingerprint(doc)))
            self.assertEqual(design.load_previous(root)[0],doc)
            rows[4][4]=str(through)
            self.assertRaises(ValueError,model_job.verify,[job],root,rows)
