"""Merged first live turn, isolated from CAD, user settings and stdin."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import chain86
import flow86
import live84
import native
import quick
import session
from test_compose87 import START, EDIT

OPEN = START + ["--then", EDIT, "--then", "工艺孔深度改为6", "--final-only", "--step"]


class Live88Tests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(TemporaryDirectory())).resolve()/"edit"
        self.enterContext(patch("native.resolve_tools",side_effect=AssertionError("offline only")))
        self.command = ["--brief","--out",str(self.out),"--execute","--"]

    def test_preview(self):
        for cmd, expected in ((OPEN,"工艺孔 深度4→6"),
                              (["--do","新建原生止口盘","--then=中心孔改为34",
                                "--then","盘厚加2，六孔改八孔，沉孔跟随","--final-only"],"止口盘")):
            with patch("session.Session",side_effect=AssertionError), redirect_stdout(StringIO()) as log:
                self.assertEqual(live84.main(["--brief","--",*cmd]),0)
            self.assertIn(expected,log.getvalue())

    def test_ambiguous_edit_and_changed_reference_rejected_before_session(self):
        for phrase in ("这些孔深度改为7","耳孔改为38"):
            with patch("session.Session",side_effect=AssertionError), redirect_stdout(StringIO()) as log:
                rc = live84.main([*self.command,*OPEN[:-3],phrase,"--final-only"])
            self.assertEqual(rc,1)
            self.assertIn("R1 ERR 第 5 步",log.getvalue())
            self.assertIn("CLOSED failure",log.getvalue())
            self.assertFalse(self.out.exists())

    def test_no_nested_batch_or_json_bypass(self):
        for args in (OPEN[:-2],["--do","x","--then=y"],["--select","x",*OPEN],
                     ["--next",*OPEN],["--on","x",*OPEN],[*OPEN,"--out=z"],
                     [*OPEN,"--final-only"],[*OPEN,"--live"],[*OPEN,"--plugin","x"]):
            with self.assertRaises(ValueError):
                live84.first(args)
        msg = {"argv":[*OPEN,"--out",str(self.out),"--execute"]}
        self.assertRaises(RuntimeError,session.request,msg)
        self.assertRaises(RuntimeError,session.request,dict(msg,live_start=True))
        self.assertRaises(RuntimeError,session.invoke,Mock(round=1),"codex",msg,StringIO(),live_start=True)
        self.assertRaises(RuntimeError,session.request,{"argv":OPEN},live_start=True)
        nxt = ["--next","prev","--do","倾角改为25度","--then","工艺孔深度改为7","--final-only"]
        self.assertEqual(live84.first(nxt),nxt)
        self.out.mkdir()
        self.assertRaises(RuntimeError,session.request,msg,live_start=True)

    def test_dxf_live_rejects_nonpart_commands_before_output(self):
        args = ["--dxf","part.dxf","--thickness","12"]
        for extra in (["--layers"],["--sketch=other.dxf"],["--then","厚度改为20"],
                      ["--then=厚度改为20","--final-only"],["--unknown"],["--thickness=16"]):
            self.assertRaises(ValueError,live84.first,args+extra)
            self.assertRaises(RuntimeError,session.request,{"argv":args+extra})
        with patch("session.Session",side_effect=AssertionError), redirect_stdout(StringIO()) as log:
            missing = ["--dxf",str(self.out.parent/"missing.dxf"),"--thickness","12"]
            self.assertEqual(live84.main([*self.command,*missing]),1)
        self.assertIn("R1 ERR",log.getvalue())
        self.assertFalse(self.out.exists())

    def test_dxf_read_then_index_and_change_without_reopening_source(self):
        from assembly import digest
        from zw3d import write_json
        src = self.out.parent/"part.dxf"
        circles = "".join(f"0\nCIRCLE\n8\n{layer}\n10\n0\n20\n0\n40\n{r}\n"
                          for layer,r in (("OUTLINE",36),("HOLES",11)))
        src.write_text("0\nSECTION\n2\nENTITIES\n"+circles+"0\nENDSEC\n0\nEOF\n",encoding="ascii")
        cmd = ["--dxf",str(src),"--thickness","12","--outline-layer","OUTLINE",
               "--holes-layer","HOLES","--title","圆盘","--mm","--step"]
        host = self.enterContext(patch("session_bridge.Host")).return_value
        host.pid = None
        inbox = self.enterContext(patch("live84.queue.Queue")).return_value
        inbox.get.side_effect = ["查结构","厚度改为16，通孔1直径改为24","查结构",":q"]
        self.enterContext(patch("live84.threading.Thread"))
        self.enterContext(patch("live84.sys.stdin"))
        builds = []
        def build(specs,path,execute,*,quiet,step="all",**kw):
            self.assertEqual((execute,quiet,step),(True,True,"all"))
            self.assertIsNotNone(native._session)
            builds.append(native._session)
            if len(builds)==1:
                src.unlink()
            part = path/"pack"/"圆盘.Z3PRT"
            part.parent.mkdir(parents=True)
            part.write_bytes(path.name.encode())
            nominal = dict(drivers_mm={},material="待定",features=2,bounds_mm=[-36,-36,0,36,36,12],volume_mm3=1)
            write_json(path/"input.json",specs)
            write_json(path/"verified.json",dict(parts={"圆盘":dict(nominal=nominal)},files_sha256={part.name:digest(part)}))
        with patch("session.client.main",side_effect=lambda argv:quick.main(argv[3:])), \
                patch("model_job.build",side_effect=build), redirect_stdout(StringIO()) as log:
            rc = live84.main([*self.command,*cmd],"dsh")
        self.assertEqual(rc,0,log.getvalue())
        self.assertEqual(len(builds),2)
        self.assertIs(builds[0],builds[1])
        self.assertIn("R2 INFO",log.getvalue())
        info = next(line for line in log.getvalue().splitlines() if line.startswith("R4 INFO"))
        self.assertIn("厚16",info)
        self.assertIn("孔1 Ø24",info)
        self.assertEqual(flow86.latest(str(self.out)),str(self.out/"r03"))

    def run_live(self,phrases,fail=False):
        host = self.enterContext(patch("session_bridge.Host")).return_value
        host.pid = None
        controller = session.Session()
        send = self.enterContext(patch.object(controller,"_send"))
        factory = self.enterContext(patch("session.Session",return_value=controller))
        self.enterContext(patch("live84.queue.Queue")).return_value.get.side_effect = phrases
        self.enterContext(patch("live84.threading.Thread"))
        self.enterContext(patch("live84.sys.stdin"))
        self.enterContext(patch("session_bridge.Session",side_effect=AssertionError("nested")))
        calls = []

        def build(out,items,options,make):
            self.assertEqual([i["name"] for i in items],["定位孔","工艺孔"])
            self.assertEqual(items[1]["overrides"]["depth"],6)
            with chain86._controller(out,3):
                self.assertIs(native._session,controller)
                host.pid = 42
                save(out,3)

        def save(out,jobs):
            controller.jobs = jobs
            (out/"pack").mkdir(parents=True)
            (out/"pack"/"支座.Z3PRT").touch()
            (out/"verified.json").write_bytes(b"{}")

        def client(argv):
            self.assertIs(native._session,controller)
            self.assertEqual(argv[:3],["--host","workbuddy","--"])
            args = argv[3:]
            calls.append(args)
            if args[0]=="--do":
                return quick.main(args)
            if args[0]=="--index":
                print("可改 定位孔、工艺孔")
            elif args[3]=="输错":
                raise ValueError("请重述")
            else:
                if fail:
                    controller.failed = True
                    raise RuntimeError("callback failed")
                save(controller.out,1)
                print(f"支座 工艺孔深度7，已重开 | {controller.out/'pack'}")
            return 0

        with patch("session.client.main",side_effect=client), patch("chain86._build_chain",build), \
                redirect_stdout(StringIO()) as log:
            rc = live84.main([*self.command,*OPEN],"workbuddy")
        factory.assert_called_once_with()
        send.assert_called_once_with(2)
        host.release.assert_called_once()
        self.assertIsNone(native._session)
        self.assertTrue(controller.closed)
        return rc,calls,log.getvalue()

    def test_reuse_across_info_retry_and_named_edit(self):
        rc,calls,log = self.run_live(["查结构","输错","工艺孔深度改为7","查结构",":q"])
        self.assertEqual(rc,0,log)
        for line in ("R1 OK","R2 INFO","R3 ASK","R4 OK","R5 INFO","CLOSED close"):
            self.assertIn(line,log)
        self.assertEqual(calls[1],["--index",str(self.out/"r01")])
        self.assertEqual(calls[3],["--next",str(self.out/"r01"),"--do","工艺孔深度改为7",
                                   "--step","--out",str(self.out/"r04"),"--execute"])
        self.assertEqual(calls[4],["--index",str(self.out/"r04")])
        self.assertEqual(flow86.latest(str(self.out)),str(self.out/"r04"))
        self.assertFalse((self.out/"r02").exists())
        self.assertFalse((self.out/"r03").exists())

    def test_failed_followup_closes_without_stale_delivery(self):
        rc,calls,log = self.run_live(["工艺孔深度改为7"],fail=True)
        self.assertEqual(rc,1,log)
        self.assertEqual(len(calls),2)
        self.assertIn("CLOSED failure",log)
        self.assertFalse((self.out/"sequence86.json").exists())
