"""Replay contracts on synthetic designs. Never start ZW3D or a compiler."""
import contextlib
import json
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import append85
from assembly import digest
import chain86
import compact_model
import design
import do85
import geometry85 as geometry
from handoff83 import Bundle, compatible
import model_job
import quick
import select84_names
from test_append85 import plate
from test_bracket85 import SUPPORT
from zw3d import write_json


ROW = "底面 局部(-12,0) D3通孔 直线阵列3个 步距(12,0)"


class Chain86Tests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch("native.build", side_effect=AssertionError("offline only")))
        self.source, self.job = self.work/"base", self.work/"branch"
        self.out = self.work/"portable"
        (self.spec,), self.doc = compact_model._compile(SUPPORT)
        self.part = self.spec["name"]+".Z3PRT"

    def seed(self, folder, spec, content):
        path = folder/"pack"/self.part
        path.parent.mkdir(parents=True)
        path.write_bytes(content)
        h = digest(path)
        write_json(folder/"input.json", [spec])
        plan = model_job.plan([spec])[0]
        result = dict(features=len(plan["steps"]), material=plan["material"], volume_mm3=10.,
                      bounds_mm=[0,0,0,60,30,20], drivers_mm=plan["drivers_mm"])
        write_json(folder/"verified.json", dict(parts={spec["name"]:dict(nominal=result)},
                                                files_sha256={self.part:h}))
        return h

    def setup_parent(self):
        h = self.seed(self.source, self.spec, b"design")
        write_json(self.source/"design.json", self.doc)
        write_json(self.source/"design_state.json", dict(format=1,generation=0,changes={},
                   design_sha256=design.fingerprint(self.doc), sha256=h))
        return h

    def append(self, source=None, say=ROW, name="安装孔"):
        req = geometry.parse(say)
        if not source:
            h = self.setup_parent()
            source = self.source
        else:
            h = digest(source)
        ctx = chain86.prepare(source, h, req, name)
        self.materialize(self.job, h, ctx, say, req, name)

    def materialize(self, root, h, ctx, say, req, name, item=None, parent=None, final=True):
        # Fake only the native shape result; all handoff manifests are genuine.
        plan = geometry.resolve(req, plate())
        part = Path(self.part)
        selected = []
        for i, op in enumerate(plan["operations"]):
            selected.append(dict(kind="hole",ids=[i+10],axis=2,sign=-1,d=op["width"],
                                 p=op["p"],box=[1,1,-2,5,5,4],adj=[],complete=True))
        geo = plate()
        geo["items"] += selected
        names, _ = select84_names.carry(None,None,geo,[],selected,name)
        local = root/"pack"/part
        local.parent.mkdir(parents=True)
        local.write_bytes(b"augmented"+str(req).encode())
        new = digest(local)
        sha = chain86.capture(root,ctx,SimpleNamespace(say=say,name=name,part=parent),
                              req,plan,h,new,part,item,final=final)
        append85._save(root,part,h,0,say,plan,geo,selected,dict(passed=True),
                       {part.name:new},names,sha)

    def export(self):
        b = Bundle(self.job)
        note = b.inspect()
        b.export(self.out)
        self.assertIn("可重放", note)
        self.assertEqual(Bundle(self.out).inspect(),note)
        self.assertTrue((self.out/"seed86").is_dir())

    def run_text(self, text):
        out = StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(do85.main(["--next",str(self.out),"--do",text]),0)
        return out.getvalue()

    def test_new_addition_uses_job(self):
        self.setup_parent()
        for opt in ("--on","--next"):
            argv = do85.route([opt,str(self.source),"--do",ROW,"--name","安装孔"])
            self.assertEqual(argv[:2],["--append",str(self.source)])
            self.assertIn("--name",argv)
        self.assertEqual(do85.route(["--next",str(self.source),"--do","筋数改为4"])[0],"--next")

    def test_transfer_and_edit(self):
        self.append()
        self.export()
        with patch.object(chain86, "_assert_item", wraps=chain86._assert_item) as checked:
            self.assertIn("4根", self.run_text("筋数改为4，倾角改为24度"))
            self.assertEqual(checked.call_count, 1)
        self.assertIn("3→3.6", self.run_text("安装孔孔径改为3.6"))
        self.assertIn("3→4", self.run_text("这些孔再扩大1"))
        self.assertIn("数量3→5", self.run_text("第1组孔数量改为5"))
        self.assertIn("安装孔", chain86.summary(self.out))
        self.assertIn("相同", self.run_text("安装孔孔径改为3"))
        with self.assertRaises(ValueError):
            self.run_text("安装孔孔径改为3.5，孔径改为4")
        with self.assertRaises(ValueError):
            self.run_text("安装孔数量改为3.1")
        with self.assertRaises(ValueError):
            self.run_text("安装孔分度圆改为18")

    def test_dispatch_revised_parent(self):
        self.append()
        self.export()
        dest = self.work/"modified"
        def build(specs, path, execute, **kw):
            self.assertEqual(kw["step"],"none")
            self.seed(path,specs[0],b"rebuild")
        def append(args, req, *, replay):
            ctx, step, final = replay
            self.assertTrue(final)
            self.assertTrue(args.step)
            self.materialize(args.out,ctx[0].stamp,ctx,args.say,req,args.name,step,args.part)
        with patch.object(model_job,"build",side_effect=build) as build_mock, \
             patch.object(append85,"run",side_effect=append) as append_mock, \
             patch("native.resolve_tools"), patch("native._session", object()), \
             contextlib.redirect_stdout(StringIO()):
            do85.main(["--next",str(self.out),"--do","筋数改为4","--step",
                       "--out",str(dest),"--execute"])
        self.assertEqual((build_mock.call_count,append_mock.call_count),(1,1))
        seed, chain = chain86.read(dest)
        self.assertEqual(chain["revision"],2)
        self.assertEqual(chain["items"][0]["name"],"安装孔")
        self.assertEqual(design.load_previous(seed.src)[2],1)
        self.assertIn("安装孔",chain86.summary(dest))

    def test_final_only_from_scratch_keeps_editable_handoff(self):
        argv = ["--do",SUPPORT,"--then",ROW,"--name","定位孔",
                "--then","顶面 局部(0,6) D2盲孔深1","--name","工艺孔",
                "--then","筋数改为4","--then","工艺孔深度改为2",
                "--final-only","--out",str(self.job),"--step","--execute"]
        calls = []
        def build(specs,path,execute,**kw):
            self.assertEqual(kw["step"],"none")
            self.seed(path,specs[0],b"final base")
        def append(args,req,*,replay):
            ctx,item,final = replay
            chain86.check_plan(item,geometry.resolve(req,plate()))
            calls.append((args.name,req["depth"],args.step))
            key = digest(args.part/"pack"/self.part)
            self.materialize(args.out,key,ctx,args.say,req,args.name,item,args.part,final)
        with patch.object(model_job,"build",side_effect=build) as built, \
             patch.object(append85,"run",side_effect=append), patch("native.resolve_tools"), \
             patch("native._session",object()),contextlib.redirect_stdout(StringIO()):
            self.assertEqual(quick.main(argv),0)
        self.assertEqual(built.call_count,1)
        self.assertEqual(calls,[("定位孔",0.,False),("工艺孔",2.,True)])
        self.export()
        self.assertIn("深度2→3",self.run_text("工艺孔深度改为3"))
        self.assertIn("直径3→3.5",self.run_text("定位孔孔径改为3.5"))
        self.assertIn("4→3根",self.run_text("筋数改为3"))

    def test_final_only_rebuilds_once_and_replays_named_features(self):
        self.append()
        parent = self.job
        self.job = self.work/"two"
        key = digest(parent/"pack"/self.part)
        say = "顶面 局部(0,6) D2通孔"
        req = geometry.parse(say)
        ctx = chain86.prepare(parent,key,req,"工艺孔")
        self.materialize(self.job,key,ctx,say,req,"工艺孔",parent=parent)
        self.export()
        argv = ["--next",str(self.out),"--do","筋数改为4，倾角改为24度",
                "--then","安装孔孔径改为3.5","--then","工艺孔扩大0.2","--final-only"]
        with contextlib.redirect_stdout(StringIO()) as preview:
            self.assertEqual(quick.main(argv),0)
            self.assertIn("仅建末版",preview.getvalue())
            self.assertIn("重放 2",preview.getvalue())
        # A live directory has a valid prefix which belongs to the old base.
        argv[1] = str(self.job)
        dest = self.work/"merged"
        calls = []
        def build(specs, path, execute, **kw):
            self.assertEqual(kw["step"],"none")
            self.seed(path,specs[0],b"changed")
        def append(args, req, *, replay):
            ctx, item, final = replay
            calls.append((args.name,req["width"],args.step))
            h = digest(args.part/"pack"/self.part)
            self.materialize(args.out,h,ctx,args.say,req,args.name,item,args.part,final)
        with patch.object(model_job,"build",side_effect=build) as built, \
             patch.object(append85,"run",side_effect=append), \
             patch("chain86._checkpoint",side_effect=AssertionError), \
             patch("native.resolve_tools"), patch("native._session",object()), \
             contextlib.redirect_stdout(StringIO()):
            quick.main([*argv,"--out",str(dest),"--step","--execute"])
        self.assertEqual(built.call_count,1)
        self.assertEqual(calls,[("安装孔",3.5,False),("工艺孔",2.2,True)])
        seed,record = chain86.read(dest)
        self.assertEqual(seed.stamp,record["items"][0]["source"])
        self.assertEqual(design.load_previous(seed.src)[2],1)
        self.assertEqual(record["revision"],3)
        self.assertIn("安装孔、工艺孔",chain86.summary(dest))

    def test_final_only_requires_original_design_then_named_dimensions(self):
        self.append()
        self.export()
        dest = self.work/"reject"
        argv = ["--next",str(self.out),"--do","筋数改为4","--then","安装孔孔径改为3.5"]
        with contextlib.redirect_stdout(StringIO()) as preview:
            quick.main(argv)
            self.assertIn("仅预览第一步",preview.getvalue())
        finish = ["--final-only","--execute","--out",str(dest)]
        with patch("native.resolve_tools",side_effect=AssertionError):
            for text in ("工艺孔孔径改为4","这些孔扩大1","第1项孔径改为4","筋数改为5",
                         "安装孔数量改为5","安装孔沿U移动2","顶面 局部(8,0) D2通孔"):
                with self.subTest(text=text), self.assertRaises(ValueError):
                    quick.main([*argv[:-1],text,*finish])
            with self.assertRaises(ValueError):
                quick.main([*argv,"--then","安装孔孔径改为4",*finish])
            with self.assertRaises(ValueError):
                quick.main([*argv[:3],"安装孔孔径改为4","--then","筋数改为4",*finish])
            (self.out/"seed86/pack"/self.part).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                quick.main([*argv,*finish])
        self.assertFalse(dest.exists())

    def test_tamper_geometry_origin(self):
        self.append()
        self.export()
        (self.out/"seed86/pack"/self.part).write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            self.run_text("筋数改为4")

    def test_tamper_replay(self):
        self.append()
        self.export()
        path = self.out/"chain86.json"
        data = chain86._record(self.out, "chain86.json")
        data["items"][0]["request"]["width"] = 4
        path.write_text(json.dumps(data),encoding="utf8")
        with self.assertRaises(ValueError):
            Bundle(self.out).inspect()

    def test_raw_source_does_not_invent_design(self):
        p = self.work/Path(self.part).with_suffix(".stp")
        p.write_bytes(b"STEP")
        self.append(p,say="顶面 PCD12 均布4个D2通孔")
        self.export()
        self.assertIn("PCD12→14", self.run_text("安装孔分度圆从12改到14，孔径不变"))
        self.assertIn("数量4→6", self.run_text("安装孔数量改为6"))
        with self.assertRaisesRegex(ValueError,"--on.*不保留追加链"):
            self.run_text("把分度圆直径80的6个D7孔改为7.2")
        with self.assertRaises(ValueError):
            self.run_text("筋数改为4")
        with self.assertRaisesRegex(ValueError,"原设计"):
            quick.main(["--next",str(self.out),"--do","筋数改为4",
                        "--then","安装孔孔径改为4","--final-only"])
        self.assertIsNone(chain86.prepare(p,digest(p),geometry.parse(ROW),None))

    def test_missing_chain_does_not_fall_back_to_select(self):
        self.append()
        self.export()
        (self.out / chain86.FILE).unlink()
        with self.assertRaises(ValueError):
            self.run_text("安装孔再扩大1")
        with self.assertRaises(ValueError):
            Bundle(self.out).inspect()

    def test_chamfer_values_and_dimensions(self):
        for say, edit, value in (("顶面 局部(2,0) D4通孔", "孔口倒角改为C0.3", .3),
                                 ("顶面 这些孔口倒角C0.2", "倒角改为C0.4", .4),
                                 ("顶面 全部4条直边倒角C0.5", "直边倒角减0.2", .3)):
            item = dict(request=geometry.parse(say),say=say,overrides={},phase=0,name="追加")
            self.assertIn("倒角",chain86.change_item(item,edit))
            self.assertAlmostEqual(item["request"]["chamfer"],value)
        say = "顶面 局部(2,0) D4盲孔深2"
        for edit in ("孔径改为C5", "孔口倒角改为2", "孔口倒角改为D1", "孔径改为4度"):
            with self.assertRaises(ValueError):
                item = dict(request=geometry.parse(say),say=say,overrides={},phase=0,name="追加")
                chain86.change_item(item,edit)

    def test_counterbore_layers_are_distinct(self):
        self.assertFalse(do85._addition("六孔改八孔，沉孔跟随"))
        self.assertFalse(do85._addition("沉孔改为8"))
        say = "顶面 局部(5,0) D2通孔 平底沉孔D4深1"
        item = dict(request=geometry.parse(say),say=say,overrides={},phase=0,name="安装孔")
        self.assertEqual(item["request"]["kind"],10)
        change = chain86._member([item],"安装孔沉孔径改为D4.5，沉孔深改为2")
        self.assertIn("沉孔径4→4.5",chain86.change_item(*change))
        self.assertIn("通孔径2→2.5",chain86.change_item(item,"通孔径改为2.5"))
        self.assertEqual(item["overrides"],{"length":4.5, "depth":2., "width":2.5})
        plan = geometry.resolve(item["request"],plate())
        self.assertEqual(len(append85.reply("a"*40,plan)),140)
        for edit in ("孔径改为4", "通孔径改为5", "沉孔直径改为2.5", "孔口倒角改为C0.3"):
            with self.assertRaises(ValueError):
                chain86.change_item(deepcopy(item),edit)

    def test_phase_when_moving_relative_ring(self):
        say = "顶面 PCD80 均布6个D3通孔 错开30度"
        item = dict(request=geometry.parse(say),say=say,overrides={},phase=60,name="安装孔")
        chain86.change_item(item,"分度圆改为82")
        self.assertFalse(item["request"]["relative"])
        self.assertEqual(item["request"]["angle"],60)
        self.assertEqual(item["request"]["pcd"],82)
        self.assertEqual(item["request"],chain86.request_for(item))

    def test_orientation_and_count_must_match(self):
        req = geometry.parse(ROW)
        plan = geometry.resolve(req, plate())
        item = dict(frame=deepcopy(plan["frame"]),request=req,count=3)
        chain86.check_plan(item,plan)
        plan["frame"]["normal"][2] = 1
        with self.assertRaises(ValueError):
            chain86.check_plan(item,plan)
        plan["frame"]["normal"][2] = -1
        plan["operations"].pop()
        with self.assertRaises(ValueError):
            chain86.check_plan(item,plan)

    def test_ambiguous_hole_edit_names_the_choices(self):
        self.append()
        say = "顶面 局部(0,6) D2通孔"
        req = geometry.parse(say)
        key = digest(self.job/"pack"/self.part)
        ctx = chain86.prepare(self.job,key,req,"工艺孔")
        self.materialize(self.out,key,ctx,say,req,"工艺孔",parent=self.job)
        with self.assertRaisesRegex(ValueError,"安装孔、工艺孔"):
            self.run_text("把孔扩大0.5")
        self.assertIn("直径2→2.5",self.run_text("把工艺孔放大0.5"))

    def test_prefix_is_optional_and_local(self):
        self.append()
        parent = self.job
        for i, v in enumerate((3, 6), 1):
            say = f"顶面 局部(0,{v}) D2通孔"
            req = geometry.parse(say)
            key = digest(parent/"pack"/self.part)
            ctx = chain86.prepare(parent,key,req,None)
            latest = self.work/f"add{i}"
            self.materialize(latest,key,ctx,say,req,None,parent=parent)
            parent = latest
        self.job = latest
        self.export()
        self.assertFalse((self.out/"_prefix").exists())
        self.assertIn("重放 3",self.run_text("第3项孔径改为2.5"))
        ref = latest/"_prefix"
        def preview():
            out = StringIO()
            with contextlib.redirect_stdout(out):
                do85.main(["--next",str(latest),"--do","第3项孔径改为2.5"])
            return out.getvalue()
        self.assertIn("复用前2项",preview())
        dest = self.work/"amend"
        def append(args, req, *, replay):
            ctx, step, final = replay
            self.assertTrue(final)
            self.assertEqual(args.part,ref)
            key = digest(ref/"pack"/self.part)
            self.materialize(args.out,key,ctx,args.say,req,args.name,step,args.part)
        with patch.object(append85,"run",side_effect=append) as once, \
             patch("native.resolve_tools"), contextlib.redirect_stdout(StringIO()):
            do85.main(["--next",str(latest),"--do","第3项孔径改为2.5",
                       "--out",str(dest),"--execute"])
        self.assertEqual(once.call_count,1)
        self.assertEqual(chain86.read(dest)[1]["items"][-1]["request"]["width"],2.5)
        (ref/"select84.json").write_bytes(b"tampered")
        self.assertIn("重放 3",preview())

    def test_manifest_rules(self):
        self.assertTrue(compatible("V8.5","V8.6","append"))
        self.assertTrue(compatible("V8.4","V8.6","design"))
        self.assertFalse(compatible("V8.4","V8.6","named"))
        self.assertFalse(compatible("V8.5","V8.6","append",True))
        self.assertFalse(compatible("V10.0","V8.6","design"))


if __name__ == "__main__":
    unittest.main()
