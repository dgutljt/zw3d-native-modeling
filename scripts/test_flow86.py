"""Batch composition, correction and receipt checks without a CAD process."""
import contextlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import flow86
import live84
import quick
import select84
from assembly import digest
from replies86 import Replies


class Flow86Tests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()

    def test_batch_receipts_keep_distinction_between_first_and_last(self):
        import brief85
        for words, phrase, size in (("中心孔改为34", "末版如下", "中心Ø34"),
                                    ("顶面 局部(22,0) D3通孔", "仅预览第一步", "中心Ø32")):
            with self.subTest(words=words), contextlib.redirect_stdout(StringIO()) as out:
                quick.main(["--do","新建原生止口盘","--then",words])
                text=out.getvalue()
                short=brief85.receipt(text)
                self.assertIn(phrase,short)
                self.assertIn(size,short)
                self.assertNotIn("angleDeg=",short)
                self.assertLess(len(short),len(text))
                self.assertIn("额外参数",brief85.receipt(text+"额外参数"))

    def test_no_implicit_execution(self):
        out = self.root / "new"
        output = StringIO()
        with contextlib.redirect_stdout(output), patch("native.build", side_effect=AssertionError):
            code=quick.main(["--do","新建原生止口盘","--then","中心孔改为34","--then",
                             "盘厚加2，六孔改八孔，沉孔跟随","--out",str(out),"--final-only"])
        self.assertEqual(code,0)
        self.assertIn("centerD=34",output.getvalue())
        self.assertIn("holeCount=8",output.getvalue())
        self.assertFalse(out.exists())

    def test_invalid_step_does_not_build(self):
        with patch("native.build",side_effect=AssertionError):
            for words in ("中心孔改为140","--execute","中心孔改为三棵树",""):
                with self.subTest(words=words), self.assertRaises((ValueError,SystemExit)), \
                        contextlib.redirect_stderr(StringIO()):
                    quick.main(["--do","新建原生止口盘","--then",words,"--then","中心孔改为34",
                                "--final-only","--out",str(self.root/"fail"),"--execute"])
        self.assertFalse((self.root/"fail").exists())

    def test_file_branch_cannot_be_silently_rebuilt(self):
        with self.assertRaisesRegex(ValueError,"关联设计"):
            quick.main(["--on",str(self.root/"file.stp"),"--do","D3孔改为3.2",
                        "--then","这些孔再扩大0.2","--final-only"])

    def test_mixed_steps_need_measured_rounds(self):
        args = ["--do","新建原生止口盘","--then","中心孔改为34",
                "--then","顶面 局部(22,0) D3通孔"]
        preview = StringIO()
        with contextlib.redirect_stdout(preview), patch("native.build",side_effect=AssertionError):
            self.assertEqual(quick.main(args),0)
            self.assertIn("仅预览第一步",preview.getvalue())
            with self.assertRaisesRegex(ValueError,"去掉 --final-only"):
                quick.main([*args,"--final-only"])

    def test_final_only_step_is_opt_in(self):
        args = ["--do","做一个外径120的法兰盘，厚18，中心孔40",
                "--then","盘厚改为22","--final-only"]
        for flags,expected in (([],"none"),(["--step"],"last")):
            with patch("series82.main",return_value=0) as build:
                self.assertEqual(quick.main(args+flags),0)
                task=build.call_args.args[0]
                self.assertEqual(task[task.index("--step")+1],expected)

    def test_invalid_link_never_escapes_directory(self):
        info=self.root/"sequence86.json"
        entry=self.root/"r03"
        entry.mkdir()
        proof=entry/"verified.json"
        proof.write_bytes(b"{}")
        for name in ("../r03","r00","r17","r03\\..","r03.exe","r03"):
            info.write_text(json.dumps(dict(format=1,end=name,sha256=digest(proof))),encoding="utf8")
            if name=="r03":
                self.assertEqual(flow86.latest(str(self.root)),str(entry))
            else:
                with self.assertRaises(ValueError):
                    flow86.latest(str(self.root))
        proof.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            flow86.latest(str(self.root))

    def test_live_allows_twentieth_round_only_with_proof(self):
        part=self.root/"r20"
        (part/"pack").mkdir(parents=True)
        proof=part/"verified.json"
        proof.write_bytes(b"{}")
        flow86.save_latest(self.root,part,live=True)
        self.assertEqual(flow86.latest(str(self.root)),str(part))
        proof.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            flow86.latest(str(self.root))

    def test_names(self):
        for text in ("工艺孔","定位孔","安装孔"):
            self.assertEqual(select84.selection_name(text),text)
        for text in ("顶面","D4孔","候选1","--out"):
            with self.assertRaises(ValueError):
                select84.selection_name(text)

    def test_summary_and_ancestry(self):
        info=Replies()
        for n in range(1,4):
            dest=self.root/f"r{n:02}"
            pack=dest/"pack"
            pack.mkdir(parents=True)
            (pack/"长名字.Z3PRT").touch()
            (dest/"verified.json").write_bytes(b"{}")
            prev=self.root/"r01"
            args=["--next",str(prev),"--out",str(dest),"--execute"]
            msg=info.result(args,f"长名字 X孔7→7.2 mm，已重开 | {pack}",n)
            self.assertEqual("长名字" in msg,n!=2)
            self.assertIn("7→7.2",msg)
            self.assertNotIn(str(self.root),msg)
        self.assertIn(str(dest),info.closed("close"))
        self.assertIn("保留这个提示",info.result([],"保留这个提示",4,ask=True))

    def test_info_and_repair_in_live(self):
        out=self.root/"live"
        answers=iter(["查结构","输错","中心孔改为34",":q"])
        inbox=SimpleNamespace(get=lambda timeout:next(answers))
        controller=Mock(failed=False,jobs=0,pending=None)
        calls=[]
        def invoke(ctrl,host,req,stream,**kwargs):
            args=req["argv"]
            calls.append(args)
            if args[0]=="--index":
                stream.write("中心孔32")
                return False
            if "输错" in args:
                raise ValueError("请重述")
            d=Path(args[args.index("--out")+1])
            (d/"pack").mkdir(parents=True)
            (d/"verified.json").write_bytes(b"{}")
            stream.write("修改完成")
            return False
        log=StringIO()
        with patch('session.Session',return_value=controller),patch('session.invoke',side_effect=invoke), \
             patch('live84.queue.Queue',return_value=inbox),patch('live84.threading.Thread'), \
             patch('live84.sys.stdin') as stdin,contextlib.redirect_stdout(log):
            stdin.fileno.return_value=0
            rc=live84.main(["--brief","--out",str(out),"--execute","--","--do","新建原生止口盘","--step"])
        self.assertEqual(rc,0)
        self.assertEqual(calls[1],["--index",str(out/"r01")])
        self.assertEqual(calls[-1][:5],["--next",str(out/"r01"),"--do","中心孔改为34","--step"])
        self.assertEqual([x.split()[1] for x in log.getvalue().splitlines()[:-1]],["OK","INFO","ASK","OK"])
        self.assertEqual({x.name for x in out.iterdir()},{"r01","r04","sequence86.json"})
        self.assertEqual(flow86.latest(str(out)),str(out/"r04"))
        controller.close.assert_called_once()

    def test_no_old_result_after_unresolved_live_edit(self):
        for action in ("未明确选择","输入无效","失败"):
            out=self.root/action
            answers=iter([action,":q"])
            inbox=SimpleNamespace(get=lambda timeout:next(answers))
            controller=Mock(failed=False,jobs=0,pending=None)
            def invoke(ctrl,host,req,stream,**kwargs):
                args=req["argv"]
                d=Path(args[args.index("--out")+1])
                if action in args:
                    if action=="输入无效":
                        raise ValueError("请重述")
                    if action=="失败":
                        raise RuntimeError("失败")
                    d.mkdir()
                    stream.write("需明确选择")
                    return True
                (d/"pack").mkdir(parents=True)
                (d/"pack"/"样件.Z3PRT").touch()
                (d/"verified.json").write_bytes(b"{}")
                stream.write("修改完成")
                return False
            log=StringIO()
            with patch('session.Session',return_value=controller),patch('session.invoke',side_effect=invoke), \
                 patch('live84.queue.Queue',return_value=inbox),patch('live84.threading.Thread'), \
                 patch('live84.sys.stdin') as stdin,contextlib.redirect_stdout(log):
                stdin.fileno.return_value=0
                rc=live84.main(["--brief","--out",str(out),"--execute","--","--do","新建原生止口盘"])
            self.assertEqual(rc,int(action=="失败"))
            self.assertNotIn("pack",log.getvalue().splitlines()[-1])
            self.assertFalse((out/"sequence86.json").exists())
            with self.assertRaisesRegex(ValueError,"rNN"):
                flow86.latest(str(out))
