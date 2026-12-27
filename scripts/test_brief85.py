"""Offline protocol checks. No model, SDK or application startup."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import brief85
import live84
import session


class Brief85Tests(unittest.TestCase):
    def test_no_spurious_lines(self):
        t = "6孔 Ø7→7.2，已重开，2.20 秒 | 工作  目录/pack"
        self.assertEqual(brief85.receipt(t, 1), "R1 OK 6孔 Ø7→7.2，已重开 | 工作  目录/pack")
        err = brief85.receipt(t, 2, error="失败\nCLOSED close\x00")
        self.assertEqual(err.splitlines(), [err])
        self.assertTrue(err.startswith("R2 ERR "))
        self.assertIn("工作  目录/pack", err)
        self.assertIn("R2 ASK ",brief85.receipt("需明确选择。候选1 X=7；候选2 X=8",2))

    def test_preview_dimensions_preserved(self):
        output = StringIO()
        with redirect_stdout(output):
            rc=brief85.once(["--parametric", "--set", "盘厚=22"])
        self.assertEqual(rc, 0)
        text=output.getvalue()
        self.assertEqual(len(text.splitlines()), 1)
        self.assertIn("预览", text)
        self.assertIn("22", text)
        self.assertIn("未启动中望",text)
        self.assertIn("非默认值",brief85.receipt("预览 孔组\ncenterD=32，非默认值\n理论体积 99"))

    def test_once_error(self):
        output=StringIO()
        with redirect_stdout(output):
            self.assertNotEqual(brief85.once(["--brief"]), 0)
            self.assertNotEqual(brief85.once(["--live"]), 0)
        self.assertTrue(all(s.startswith("ERR ") for s in output.getvalue().splitlines()))

    def test_entries_and_dispatch(self):
        for args in (["--do", "做轴套"], ["--append","a.stp","--say","加凸台"],
                     ["--on","a.stp","--do","选孔"], ["--next","r01","--do","扩大0.2"]):
            self.assertEqual(session.request({"argv":args}),(args,None))
            self.assertEqual(live84.first(args),args)
        for opt in ("--out=bad","--execute","--brief"):
            with self.assertRaises(ValueError):
                live84.first(["--do","加孔",opt])
        with tempfile.TemporaryDirectory() as d:
            job=Path(d)
            (job/"select84.json").touch()
            args=live84.continuation(job,"加长圆槽",True,unified=True)
            self.assertEqual(live84.dispatch(args),["--next",d,"--do","加长圆槽","--step"])
            with self.assertRaises(ValueError):
                live84.continuation(job,"--execute",unified=True)

    def test_choice_needs_verified_trial(self):
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d).resolve()/"copy"
            msg={"argv":["--select","a.stp","--execute","--out",str(dest)]}
            ctrl=Mock(failed=False,jobs=1)
            def pretend(_):
                dest.mkdir()
                (dest/"select84.json").touch()
                return 2
            data={"status":"ambiguous","slot":"trial"}
            with patch("session.client.main",side_effect=pretend), \
                    patch("select84_io.source",return_value=(data,None)):
                self.assertTrue(session.invoke(ctrl,"dsh",msg,StringIO(),allow_choice=True))
                ctrl.finish.assert_called_once()
            for failed,slot in ((True,"trial"),(False,"pack")):
                ctrl.failed=failed
                data["slot"]=slot
                msg["argv"][-1]=str(Path(d).resolve()/slot)
                dest=Path(msg["argv"][-1])
                with patch("session.client.main",side_effect=pretend), \
                        patch("select84_io.source",return_value=(data,None)):
                    with self.assertRaises(RuntimeError):
                        session.invoke(ctrl,"dsh",msg,StringIO(),allow_choice=True)
            ctrl.finish.assert_called_once()

    def test_pipe_formats(self):
        def run(options, item):
            s=json.dumps(item,ensure_ascii=False)+'\n{"op":"close"}\n'
            cmd=[sys.executable,"-I","-B","-X","utf8",str(Path(session.__file__).resolve()),"--host","dsh",*options]
            r=subprocess.run(cmd,input=s,capture_output=True,text=True,encoding="utf8",timeout=20)
            return r.returncode,r.stdout.splitlines()
        item={"argv":["--parametric"]}
        rc,normal=run([],item)
        self.assertEqual(rc,0)
        self.assertEqual([json.loads(x)["event"] for x in normal],["ready","result","closed"])
        rc,small=run(["--brief"],item)
        self.assertEqual(rc,0)
        self.assertEqual((small[0],small[-1]),("READY","CLOSED close"))
        self.assertTrue(small[1].startswith("R1 OK 预览 "))
        self.assertLess(len(small[1].encode("utf8")),len(normal[1].encode("utf8")))
        rc,bad=run(["--brief"],{"argv":["--parametric","--execute"]})
        self.assertNotEqual(rc,0)
        self.assertTrue(bad[1].startswith("R1 ERR "))
        self.assertEqual(bad[-1],"CLOSED failure")

    def test_unified_live_continuation(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as root:
            out=Path(root).resolve()/"new"
            commands=[]
            def simulate(controller,host,req,sink,**kw):
                arg=req["argv"]
                self.assertEqual(host,"workbuddy")
                job=Path(arg[arg.index("--out")+1])
                job.mkdir()
                (job/"verified.json").touch()
                commands.append(arg)
                sink.write(f"盘厚已改 | {job}/pack\n")
            lines=iter(["盘厚加2",":q"])
            inbox=SimpleNamespace(get=lambda timeout:next(lines))
            proc=Mock()
            stream=StringIO()
            with patch("session.Session",return_value=proc), patch("session.invoke",side_effect=simulate), \
                    patch("live84.queue.Queue",return_value=inbox), patch("live84.threading.Thread"), \
                    patch("live84.sys.stdin") as pipe, redirect_stdout(stream):
                pipe.fileno.return_value=0
                rc=live84.main(["--brief","--out",str(out),"--execute","--","--do","新建止口盘","--step"],host="workbuddy")
            self.assertEqual(rc,0)
            self.assertEqual(commands[1][:5],["--next",str(out/"r01"),"--do","盘厚加2","--step"])
            self.assertEqual([s.split()[0] for s in stream.getvalue().splitlines()],["R1","R2","CLOSED"])
            proc.close.assert_called_once()

    def test_incomplete_close_not_success(self):
        proc=Mock()
        proc.close.side_effect=RuntimeError("exit unknown")
        with tempfile.TemporaryDirectory() as root:
            stream=StringIO()
            with patch("session.Session",return_value=proc),patch("session.invoke",side_effect=ValueError("bad request")), \
                    redirect_stdout(stream),self.assertRaises(RuntimeError):
                live84.main(["--brief","--out",str(Path(root).resolve()/"new"),"--execute","--","--parametric"])
            self.assertEqual(stream.getvalue().splitlines(),["R1 ERR bad request","CLOSE_ERR exit unknown"])
