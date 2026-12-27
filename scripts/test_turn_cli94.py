"""Synthetic converter and readbacks. No CAD, OCP, SDK or compiler."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest import TestCase
from unittest.mock import Mock, patch

from assembly import digest
import client
import flow86
import native
import quick
from zw3d import write_json


PHRASE = "零件回转件;回转剖面(0,12)(0,28)(6,28)(6,24)(36,18)(36,12)闭合"
NOTICE = "原轴 X，起点归零，长36，最大外径56"
EDIT = "剖面顶点5外径改为40"


class TurnEntryTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.src = self.root/"校 对.STEP"
        self.src.write_bytes(b"synthetic")
        self.cmd = ["--turn-step",str(self.src)]
        self.out = self.root/"run"
        module = ModuleType("import_turn94")
        self.convert = module.convert = Mock(return_value=(PHRASE,NOTICE))
        self.enterContext(patch.dict(sys.modules,{"import_turn94":module}))
        for name in ("native.resolve_tools","native.execute","native.build"):
            self.enterContext(patch(name,side_effect=AssertionError("offline only")))

    def run_cli(self, *args, expected=0):
        with redirect_stdout(StringIO()) as log:
            rc = quick.main(list(map(str,args)))
        self.assertEqual(rc,expected,log.getvalue())
        self.assertEqual(self.src.read_bytes(),b"synthetic")
        return log.getvalue()

    def test_preview_and_utf8_command(self):
        target = self.root/"完整 草案.txt"
        log = self.run_cli("--brief",*self.cmd,"--ocp-dir",self.root,"--turn-text",target)
        self.convert.assert_called_once_with(self.src,self.root)
        self.assertEqual(target.read_bytes(),(PHRASE+"\n").encode("utf8"))
        self.assertEqual(len(log.splitlines()),1)
        for s in ("OK 预览","Z0～36",NOTICE,str(target)):
            self.assertIn(s,log)
        self.assertNotIn("(0,12)",log)
        self.assertEqual(set(self.root.iterdir()),{self.src,target})

    def test_batch_merged_and_offline_sketch(self):
        for tail in ([],["--final-only"]):
            log = self.run_cli(*self.cmd,"--then",EDIT,*tail)
            self.assertIn("剖面顶点5半径20mm",log)
            self.assertIn(NOTICE,log)
        for suffix in (".html",".svg"):
            target = self.root/("草案"+suffix)
            log = self.run_cli(*self.cmd,"--then",EDIT,"--sketch",target)
            self.assertIn(NOTICE,log)
            self.assertTrue(target.stat().st_size)
        self.assertEqual(self.convert.call_count,4)

    def test_other_modes_and_duplicate_switches_rejected_before_conversion(self):
        target = str(self.root/"草案.txt")
        text = [*self.cmd,"--turn-text",target]
        for extra in (["--execute","--out",str(self.out)],["--then",EDIT],["--step"],
                      ["--sketch","test.svg"],["--out",str(self.out)],["--turn-text",target]):
            with self.assertRaises(ValueError):
                quick.main(text+extra)
        for cmd in (["--turn-text",target],["--do",PHRASE,"--turn-text",target],
                    ["--next",str(self.root),*self.cmd],[*self.cmd,"--step","--step"],
                    [*self.cmd,*self.cmd],[*self.cmd,"--do",PHRASE],[*self.cmd,"--compile"],
                    [*self.cmd,"--then=--execute"],[*self.cmd,"--final-only"],
                    [*self.cmd,"--ocp-dir","."],[*self.cmd,"--out=--execute"],
                    [*self.cmd,"--execute","--out",str(self.root)]):
            with self.assertRaises(ValueError,msg=cmd):
                quick.main(cmd)
        with patch("session.Session",side_effect=AssertionError):
            for cmd in (text,[*self.cmd,"--sketch","test.svg"],[*self.cmd,"--then",EDIT]):
                log = self.run_cli("--live","--brief","--out",self.out,"--execute","--",*cmd,expected=1)
                self.assertEqual(log.splitlines()[-1],"CLOSED failure")
        self.convert.assert_not_called()
        self.assertEqual(list(self.root.iterdir()),[self.src])

    def test_no_overwrite_even_after_conversion_and_no_failed_draft(self):
        target = self.root/"base.txt"
        target.write_bytes(b"keep")
        for p in (target,self.src,self.root/"bad.py",self.root/"missing"/"base.txt"):
            with self.assertRaises(ValueError):
                self.run_cli(*self.cmd,"--turn-text",p)
        self.convert.assert_not_called()
        self.assertEqual(target.read_bytes(),b"keep")
        other = self.root/"new.txt"
        self.convert.return_value = ("零件回转件;回转剖面(1,2)闭合",NOTICE)
        with self.assertRaises(ValueError):
            self.run_cli(*self.cmd,"--turn-text",other)
        self.assertFalse(other.exists())
        def race(*_):
            other.write_bytes(b"mine")
            return PHRASE,NOTICE
        self.convert.side_effect = race
        with self.assertRaises(FileExistsError):
            self.run_cli(*self.cmd,"--turn-text",other)
        self.assertEqual(other.read_bytes(),b"mine")

    def test_execution_routes_through_do_with_export_and_live_preview_remains_offline(self):
        with patch("flow86.sequence",return_value=0) as seq:
            tail = ["--then",EDIT,"--final-only","--step","--out",str(self.out),"--execute"]
            self.run_cli(*self.cmd,*tail)
            seq.assert_called_once_with(["--do",PHRASE,*tail])
        with patch("session.Session",side_effect=AssertionError):
            log = self.run_cli("--live","--brief","--",*self.cmd,"--step")
            self.assertIn("OK 预览",log)
            self.assertIn(NOTICE,log)
            self.assertEqual(len(log.splitlines()),1)
        self.assertFalse(self.out.exists())

    def test_live_converts_once_then_reuses_native_record(self):
        self.enterContext(patch("session_bridge.Host")).return_value.pid = None
        self.enterContext(patch("live84.queue.Queue")).return_value.get.side_effect = [":i",EDIT,":q"]
        self.enterContext(patch("live84.threading.Thread"))
        self.enterContext(patch("live84.sys.stdin"))
        def convert(*_):
            print("debug output")
            return PHRASE,NOTICE+"\n归一化"
        self.convert.side_effect = convert
        builds = []
        def build(specs,path,execute,*,quiet,step="all",**kw):
            self.assertTrue(execute)
            self.assertEqual(step,"all")
            self.assertIsNotNone(native._session)
            builds.append(native._session)
            part = path/"pack"/"回转件.Z3PRT"
            part.parent.mkdir(parents=True)
            part.write_bytes(path.name.encode())
            nominal = dict(drivers_mm={},material="待定",features=1,bounds_mm=[-28,-28,0,28,28,36],volume_mm3=1)
            write_json(path/"input.json",specs)
            write_json(path/"verified.json",dict(parts={"回转件":dict(nominal=nominal)},files_sha256={part.name:digest(part)}))
        with patch("session.client.main",side_effect=lambda argv:quick.main(argv[3:])),patch("model_job.build",side_effect=build):
            log = self.run_cli("--live","--brief","--out",self.out,"--execute","--",*self.cmd,"--step")
        self.assertEqual(len(builds),2)
        self.assertIs(builds[0],builds[1])
        self.convert.assert_called_once_with(self.src,None)
        self.assertEqual([l.split()[0] for l in log.splitlines()],["R1","R2","R3","CLOSED"])
        self.assertIn(NOTICE,log.splitlines()[0])
        self.assertNotIn("debug output",log)
        self.assertEqual(flow86.latest(str(self.out)),str(self.out/"r03"))

    def test_no_ocp_does_not_block_normal_do(self):
        with patch.dict(sys.modules,{"import_turn94":None}), redirect_stdout(StringIO()) as log:
            self.assertEqual(client.main(["--host","dsh","--","--brief","--do",PHRASE]),0)
            self.assertIn("OK 预览",log.getvalue())
            self.assertEqual(client.main(["--host","workbuddy","--","--brief",*self.cmd]),1)
            self.assertIn("OCP",log.getvalue())
