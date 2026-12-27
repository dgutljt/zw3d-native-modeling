"""Offline geometry, depth, indexing and handoff for fixed inner profiles."""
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
from handoff83 import Bundle
import model_job
import profile87
import quick
from zw3d import write_json


BASE = "零件多层板;材料Q355B;轮廓厚12(0,0)(176,0)(176,112)(0,112)闭合;"
WINDOW = "开窗(20,20)(55,20)弧经(70,35)至(55,50)(20,50)闭合"
POCKET = "凹腔深4(96,18)(148,18)(148,48)(118,48)(118,58)(96,58)闭合"
PLATE = BASE+WINDOW+";通孔(18,90)D10;"+POCKET+";长圆槽(80,88)长34宽8沿U深3;通孔(154,90)D12"


class RecessTests(TestCase):
    def setUp(self):
        self.enterContext(patch("native.build",side_effect=AssertionError))

    def preview(self,*args):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(quick.main(list(map(str,args))),0)
        return output.getvalue()

    def test_mixed_order_preserves_existing_slot_and_hole_numbers(self):
        specs,doc = compact_model._compile(PLATE)
        self.assertIn("2孔1槽1窗1腔",self.preview("--do",PLATE))
        self.assertIn("窗1 起点(20,20) 4边含1弧 贯通",design.summarize(doc,specs[0],0,"开窗1"))
        self.assertIn("腔1 起点(96,18) 6边含0弧 深4",design.summarize(doc,specs[0],0,"凹腔1"))
        self.assertIn("槽1 34×8",design.summarize(doc,specs[0],0,"槽1"))
        self.assertIn("孔2 Ø12",design.summarize(doc,specs[0],0,"孔2"))
        steps = model_job.plan(specs)[0]["steps"]
        self.assertEqual([s["kind"] for s in steps],[9,9,10,9,9,10])
        self.assertEqual([s["cut"] for s in steps],[False,True,True,True,True,True])
        self.assertEqual([s["args"][2] for s in steps],[0,-1,-1,8,9,-1])
        self.assertEqual([s["args"][6] for s in steps],[12,14,14,5,4,14])
        self.assertEqual(steps[1]["points"][2],[55,20,70,35])
        self.assertEqual(specs[0]["operations"][1]["profile_cut"],"window")
        self.assertEqual(specs[0]["operations"][3]["profile_cut"],"pocket")

    def test_oblique_and_negative_normals_preserve_floor_and_points(self):
        for normal in ("(0,-3,4)","-Z"):
            initial = PLATE.replace("轮廓厚",f"平面原点(12,-8,7)法向{normal}U沿+X;轮廓厚")
            specs,doc = compact_model._compile(initial)
            doc = design.revise(doc,"腔1深度从4改为5，槽1深度不变")[0]
            doc,_,spec,_,_ = design.revise(doc,"板厚改为16，腔1深度不变")
            base,window,_,pocket,slot,_ = spec["operations"]
            for op,offset,travel in ((window,-1,18),(pocket,11,6),(slot,13,4)):
                self.assertEqual(op["normal"],base["normal"])
                self.assertEqual(op["x_axis"],base["x_axis"])
                for a,b,n in zip(op["origin"],base["origin"],base["normal"]):
                    self.assertAlmostEqual(a-b,offset*n)
                self.assertEqual(op["length"],travel)
            new = design.revise(doc,"槽1长度改为42，腔1不变，窗1不变")[2]
            for i in (1,3):
                self.assertEqual(new["operations"][i]["points"],specs[0]["operations"][i]["points"])
            self.assertEqual(len(model_job.plan([new])[0]["steps"]),6)

    def test_capsule_window_is_not_a_slot_and_each_role_is_numbered_separately(self):
        words = (BASE+"开窗(20,19)(52,19)弧经(58,25)至(52,31)(20,31)弧经(14,25)闭合;"
                 "凹腔深度2(94,16)(122,16)(100,42)闭合;长圆槽(35,60)长34宽8沿U;"
                 "开窗(126,80)(160,80)(140,100)闭合;凹腔深5(80,64)(104,64)弧经(92,76)闭合;"
                 "长圆槽(45,91)长26宽7沿V深4")
        specs,doc = compact_model._compile(words)
        self.assertIn("2槽2窗2腔",self.preview("--do",words))
        self.assertIn("深5",design.summarize(doc,specs[0],0,"腔2"))
        self.assertIn("槽2 26×7",design.summarize(doc,specs[0],0,"槽2"))
        doc,_,spec,_,_ = design.revise(doc,"凹腔2深度改为7，槽2深度改为3，腔1不变")
        self.assertEqual([op["length"] for op in spec["operations"]],[12,14,3,14,14,8,4])
        with self.assertRaises(ValueError):
            design.revise(doc,"腔深改为6")

    def test_depth_ambiguity_degenerate_and_touching_cuts_stop_early(self):
        for cut in ("凹腔深0(10,10)(30,10)(30,30)闭合","凹腔深12(10,10)(30,10)(30,30)闭合",
                    "凹腔(10,10)(30,10)(30,30)闭合","开窗深4(10,10)(30,10)(30,30)闭合",
                    "开窗(0,10)(30,10)(30,30)闭合","开窗(10,10)(24,24)(10,24)(24,10)闭合",
                    "开窗(150,25)(160,25)弧经(195,36)至(160,47)(150,47)闭合",
                    WINDOW+";通孔(30,30)D4",WINDOW+";通孔(75,35)D10",
                    WINDOW+";凹腔深2(25,25)(40,25)(25,45)闭合",
                    WINDOW+";凹腔深2(30,50)(40,50)(40,60)闭合",
                    WINDOW+";长圆槽(69,35)长18宽6沿U"):
            with self.subTest(cut=cut),self.assertRaises(ValueError):
                compact_model.compile_text(BASE+cut)
        _,doc = compact_model._compile(PLATE)
        for words in ("腔1深度改为0","厚度改为4","腔1深度改为12","窗1深度改为3",
                      "腔1深度从5改为6","腔1深度改为6，腔1不变","孔2移到(120,35)","槽1移到(50,35)"):
            with self.subTest(words=words),self.assertRaises(ValueError):
                design.revise(doc,words)
        self.assertEqual(design.revise(doc,"腔深改为6")[2]["operations"][3]["length"],7)
        with self.assertRaises(ValueError):
            self.preview("--do",PLATE,"--then","腔1深度改为12","--then","板厚改为18","--final-only")

    def test_envelope_and_grid_share_cut_limit(self):
        words = ("零件摇板;轮廓厚10包络孔1R15、孔2R18;通孔(0,0)D10;开窗(16,-6)(36,-6)(36,6)(16,6)闭合;"
                 "通孔(90,0)D12;凹腔深3(48,-5)(68,-5)(68,5)(48,5)闭合")
        _,doc = compact_model._compile(words)
        after = design.revise(doc,"孔2右移10，轮廓跟随，腔1不变")[2]
        self.assertEqual(len(after["operations"]),5)
        with self.assertRaises(ValueError):
            design.revise(doc,"孔2左移28")
        full = BASE+"孔阵列(8,8)9列7行列距12行距12D4;凹腔深4(126,18)(148,18)(148,48)(126,48)闭合"
        self.assertEqual(len(compact_model.compile_text(full)[0]["operations"]),65)
        with self.assertRaisesRegex(ValueError,"64"):
            compact_model.compile_text(full+";开窗(130,70)(150,70)(150,88)闭合")

    def test_shared_import_api_and_explicit_tag_are_not_shape_guesses(self):
        part = compact_model._Part("测试","待定")
        profile87.build(part,["轮廓厚8(0,0)(100,0)(100,80)(0,80)闭合"])
        frame = dict(normal=[0,0,1],x_axis=[1,0,0])
        profile87.add_inner(part,frame,[[10,10],[24,10],[24,28]],1)
        profile87.add_inner(part,frame,[[50,10],[74,10],[74,28]],1,2.5)
        spec = design.resolve(part.finish())
        clone = deepcopy(spec)
        for op in clone["operations"][1:]:
            op.pop("profile_cut")
        self.assertEqual(model_job.plan([spec]),model_job.plan([clone]))
        for op_index,tag in ((0,"window"),(1,"slot"),(2,None)):
            bad = deepcopy(spec)
            bad["operations"][op_index]["profile_cut"] = tag
            with self.assertRaises(ValueError):
                model_job.plan([bad])

    def test_continuation_and_handoff_roundtrip(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        job,other = root/"原作业",root/"交接"
        specs,doc = compact_model._compile(PLATE)
        leaf = job/"pack"/"多层板.Z3PRT"
        leaf.parent.mkdir(parents=True)
        leaf.write_bytes(b"offline fixture")
        nominal = dict(drivers_mm={},material="Q355B",features=6,bounds_mm=[0,0,0,176,112,12],volume_mm3=1)
        write_json(job/"input.json",specs)
        write_json(job/"design.json",doc)
        write_json(job/"design_state.json",dict(format=1,generation=0,changes={},sha256=digest(leaf),
                                               design_sha256=design.fingerprint(doc)))
        write_json(job/"verified.json",dict(parts={"多层板":dict(nominal=nominal)},files_sha256={leaf.name:digest(leaf)}))
        bundle = Bundle(job)
        bundle.inspect()
        bundle.export(other)
        Bundle(other).inspect()
        saved = design.load_previous(other)[0]
        self.assertEqual(design.resolve(saved),specs[0])
        self.assertIn("腔1",self.preview("--index",other,"--focus","腔1"))
        self.assertIn("窗1",self.preview("--index",other,"--focus","窗1"))
        self.assertIn("腔1深度",self.preview("--next",other,"--do","腔1深度改为6"))
        self.assertIn("仅建末版",self.preview("--next",other,"--do","腔1深度改为6",
                                          "--then","板厚改为16","--final-only"))
