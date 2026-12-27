"""Offline meridian + independent end-face drill contract."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from assembly import digest
import compact_model
import design
import flange96
import model_job
import quick
from zw3d import write_json


BASE = "零件法兰;回转剖面(0,5)(0,32)(12,32)(12,5)闭合"
PAIR = BASE+";端面孔Z0到12(15,0)D5;端面孔Z0到12(-15,0)D5"
HUB = "零件轮毂;回转剖面(0,5)(0,32)(12,32)(12,14)(24,14)(24,5)闭合;端面孔Z0到12(22,0)D4"


class FlangeTests(TestCase):
    def setUp(self):
        self.enterContext(patch("native.build",side_effect=AssertionError("offline only")))

    def preview(self,*args):
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(quick.main(list(map(str,args))),0)
        return out.getvalue()

    def test_independent_holes_share_one_cut_until_diameters_differ(self):
        specs,doc = compact_model._compile(PAIR)
        steps = model_job.plan(specs)[0]["steps"]
        self.assertEqual([s["kind"] for s in steps],[5,10])
        self.assertEqual((steps[1]["source_index"],steps[1]["source_end"]),(1,2))
        self.assertEqual(steps[1]["points"][1:],[[15,0],[-15,0]])
        self.assertEqual(len(model_job.plan(specs,pack_planes=False)[0]["steps"]),3)
        new,before,after,changes,_ = design.revise(doc,"剖面边3Z改为16，孔1直径改为6，孔2右移1",history=True)
        self.assertEqual(changes["bore2U"],[-15,-14])
        self.assertEqual(changes["bore1"],[5,6])
        self.assertEqual(design.resolve(doc),before)
        self.assertEqual(design.resolve(new),after)
        self.assertEqual(design.direct_target(doc,before,after,changes),{})
        self.assertEqual(flange96.note(after),"端面孔2个 Z0～16")
        cuts = model_job.plan([after])[0]["steps"][1:]
        self.assertEqual([s["args"][6:] for s in cuts],[[18,3],[18,2.5]])
        self.assertEqual(cuts[1]["points"][1],[-14,0])
        final,_,out,_,_ = design.revise(new,"端面孔2直径加1，孔1移到(18.125,-8.5)")
        steps = model_job.plan([out])[0]["steps"]
        self.assertEqual(steps[1]["points"][1:],[[18.125,-8.5],[-14,0]])
        self.assertIn("孔1(18.125,-8.5)D6",design.summarize(final,out,2,"孔1"))

    def test_offset_tilt_signed_stations_and_end_following(self):
        phrase = ("零件斜环;回转剖面原点(12,-28,7)轴向(1,2,3)(-3,5)(-3,32)弧经(3,34)至(9,32)(9,5)闭合;"
                  "端面孔Z-3至Z9(15.125001,-8.333333)D5.000001")
        specs,doc = compact_model._compile(phrase)
        op = specs[0]["operations"][1]
        n = [v/math.sqrt(14) for v in (1,2,3)]
        u = [v/math.sqrt(182) for v in (13,-2,-3)]
        self.assertLess(math.dist(op["x_axis"],u),1e-12)
        self.assertLess(math.dist(op["normal"],n),1e-12)
        self.assertEqual(op["centers"],[[15.125001,-8.333333]])
        self.assertEqual(op["d"],5.000001)
        self.assertLess(math.dist(op["origin"],[p-4*v for p,v in zip([12,-28,7],n)]),1e-12)
        _,_,after,_,_ = design.revise(doc,"剖面边1Z改为-5，剖面经点2半径改为35，孔位不变")
        self.assertEqual(flange96.note(after),"端面孔1个 Z-5～9")
        args = model_job.plan([after])[0]["steps"][1]["args"]
        self.assertLess(math.dist(args[:3],[p-6*v for p,v in zip([12,-28,7],n)]),1e-12)
        self.assertEqual(args[6],16)
        horizontal = compact_model._compile(phrase.replace("轴向(1,2,3)","轴向(1,0,0)"))[0][0]
        self.assertEqual(horizontal["operations"][1]["x_axis"],[0,1,0])

    def test_full_span_only_no_step_jump_overlap_or_forged_depth(self):
        for phrase in (HUB.replace("到12","到11"),HUB.replace("Z0到12","Z12到0"),
                       HUB+";端面孔Z0到24(9,0)D4",PAIR.replace("(-15,0)","(20,0)"),
                       PAIR.replace("(-15,0)","(15,0)"),PAIR.replace("端面孔Z0到12","端面孔"),
                       PAIR.replace("D5","D5.0000001"),PAIR+";通孔(0,0)D1"):
            with self.subTest(phrase=phrase),self.assertRaises(ValueError):
                compact_model._compile(phrase)
        _,doc = compact_model._compile(HUB)
        for words in ("孔1移到(15,0)","孔1移到(0,0)","孔1移到(30,0)","孔1直径改为0",
                      "剖面顶点3Z改为18","孔1直径改为16","孔1右移1，孔位不变"):
            with self.subTest(words=words),self.assertRaises(ValueError):
                design.revise(doc,words)
        with self.assertRaisesRegex(ValueError,"另一层"):
            design.revise(doc,"孔1移到(9,0)")
        with self.assertRaisesRegex(ValueError,"另一层"):
            self.preview("--do",HUB,"--then","孔1移到(9,0)","--then","孔1移到(22,0)","--final-only")
        # A new, explicit declaration of the deeper pair is allowed.
        compact_model._compile(HUB.replace("到12(22","到24(9"))
        _,pair = compact_model._compile(PAIR)
        with self.assertRaises(ValueError):
            design.revise(pair,"孔2移到(16,0)")
        pair["formulas"]["endLength"] = "12"
        with self.assertRaises(ValueError):
            design.resolve(pair)

    def test_limit_bounded_queries_and_low_level_fallback(self):
        rows = [(0,5),(0,150)]+[(i,150+i%2) for i in range(1,125)]+[(125,150),(125,5)]
        text = "零件法兰;回转剖面"+"".join("(%d,%d)"%p for p in rows)+"闭合"
        text += "".join(f";端面孔Z0到125({x},0)D1" for x in range(10,138,2))
        specs,doc = compact_model._compile(text)
        self.assertEqual(len(model_job.plan(specs)[0]["steps"]),2)
        self.assertNotIn("孔7(",design.summarize(doc,specs[0],0,"孔"))
        self.assertIn("孔64(136,0)",design.summarize(doc,specs[0],0,"孔64"))
        with self.assertRaises(ValueError):
            compact_model._compile(text+";端面孔Z0到125(138,0)D1")
        new,_,after,_,_ = design.revise(doc,"孔64直径改为1.8，剖面边127Z改为126")
        self.assertIn("Z0～126",design.summarize(new,after,1,"孔64"))
        raw = deepcopy(compact_model._compile(PAIR)[0])
        for op in raw[0]["operations"][1:]:
            op["length"] = 8
        self.assertEqual(len(model_job.plan(raw)[0]["steps"]),3)

    def test_offline_job_queries_next_and_handoff(self):
        specs,doc = compact_model._compile(PAIR)
        work = Path(self.enterContext(TemporaryDirectory())).resolve()
        root,copy = work/"原作业",work/"交接"
        leaf = root/"pack"/"法兰.Z3PRT"
        leaf.parent.mkdir(parents=True)
        leaf.write_bytes(b"offline")
        nominal = dict(drivers_mm={},material="待定",features=2,bounds_mm=[-32,-32,0,32,32,12],volume_mm3=1)
        write_json(root/"input.json",specs)
        write_json(root/"design.json",doc)
        write_json(root/"design_state.json",dict(format=1,generation=0,changes={},sha256=digest(leaf),
                                               design_sha256=design.fingerprint(doc)))
        write_json(root/"verified.json",dict(parts={"法兰":dict(nominal=nominal)},files_sha256={leaf.name:digest(leaf)}))
        self.assertIn("端面孔2个 Z0～12",self.preview("--index",root))
        self.assertIn("孔2(-15,0)D5",self.preview("--next",root,"--do","查孔2"))
        self.assertIn("仅建末版",self.preview("--next",root,"--do","孔1直径加1","--then","孔2上移3",
                                             "--final-only","--step"))
        self.preview("--handoff",root,"--out",copy)
        self.assertIn("关联重建",self.preview("--next",copy,"--do","端面孔2移到(-15,8)"))
        with self.assertRaises(ValueError):
            self.preview("--next",copy,"--do","孔2移到(15,0)")
