"""Exercise live control lines with synthetic jobs and no external tools."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import flow86
import live84
import live_try92 as trial
import native
import plate90
import quick
from test_plate90 import fake_sdk
from test_select_live84 import wall


BOARD = "原生参数板120×80×12，通孔(-28,0)D12，通孔(28,14)D10，命名试板"


class Try92Tests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()/"L"
        self.enterContext(patch("native.resolve_tools",side_effect=AssertionError("offline only")))
        self.enterContext(patch("native._LOCAL_CODEC","cp936"))
        self.calls = []

    def live(self,lines,*,step=True,brief=True,expected=0):
        self.enterContext(patch("live84.queue.Queue")).return_value.get.side_effect = lines
        self.enterContext(patch("live84.threading.Thread"))
        self.enterContext(patch("live84.sys.stdin"))
        self.enterContext(patch("session_bridge.Host")).return_value.pid = None
        sdk = self.enterContext(patch("native.execute",side_effect=fake_sdk))
        self.enterContext(patch("native.build",return_value=()))
        def invoke(args):
            self.assertEqual(args[:3],["--host","workbuddy","--"])
            self.assertIsNotNone(native._session)
            self.calls.append(args[3:])
            return quick.main(args[3:])
        cmd = ["--out",str(self.root),"--execute","--","--do",BOARD]
        if step:
            cmd.append("--step")
        if brief:
            cmd.insert(0,"--brief")
        with patch("session.client.main",side_effect=invoke),redirect_stdout(StringIO()) as out:
            rc = live84.main(cmd,"workbuddy")
        self.assertEqual(rc,expected,out.getvalue())
        self.assertEqual(sdk.call_count,sum("--execute" in c for c in self.calls))
        return out.getvalue()

    def test_preview_then_apply_once_retains_step_and_verified_cursor(self):
        log = self.live([":try 板厚加2",":help","查结构",":apply",":apply",":q"])
        rows = log.splitlines()
        self.assertIn("R2 INFO 试改",rows[1])
        self.assertIn("120×80×14",rows[1])
        self.assertIn(":cancel",rows[2])
        self.assertIn("120×80×12",rows[3])
        self.assertIn("R5 OK",rows[4])
        self.assertIn("R6 ASK",rows[5])
        self.assertIn("CLOSED close",rows[-1])
        self.assertEqual(len(self.calls),3)
        self.assertEqual(self.calls[-1],["--next",str(self.root/"r01"),"--do","板厚加2","--step",
                                         "--out",str(self.root/"r05"),"--execute"])
        self.assertEqual(flow86.latest(str(self.root)),str(self.root/"r05"))
        self.assertEqual(plate90.previous(self.root/"r05")[1]["plateT"],14)
        self.assertTrue((self.root/"r05"/"pack"/"试板.stp").is_file())
        self.assertEqual(sorted(p.name for p in self.root.glob("r*")),["r01","r05"])

    def test_invalid_replacement_cancel_and_unknown_clear_without_output(self):
        lines = [":try 板厚加2",":try 孔1右移200",":apply",
                 ":try 板厚加1",":cancel",":apply",
                 ":try 板厚加3",":apply extra",":apply",
                 ":try 查孔1",":try 板厚改为12",":try 板厚加4",":q"]
        log = self.live(lines)
        for pos in (3,4,7,9,10,11,12):
            self.assertIn(f"R{pos} ASK ",log)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(flow86.latest(str(self.root)),str(self.root/"r01"))
        self.assertEqual(list(self.root.glob("r*")),[self.root/"r01"])
        self.assertIn(str(self.root/"r01"/"pack"),log.splitlines()[-1])

    def test_plain_text_keeps_direct_edits_and_invalidates_preview(self):
        log = self.live([":try 板厚加2","孔1右移3",":apply",":q"],step=False,brief=False)
        self.assertIn("请先用 :try",log)
        self.assertEqual(len(self.calls),2)
        self.assertNotIn("--step",self.calls[-1])
        v = plate90.previous(self.root/"r03")[1]
        self.assertEqual((v["plateT"],v["holeX"]),(12,-25))

    def test_replacements_use_the_saved_version_and_never_export(self):
        calls = []
        original = plate90.plan
        def capture(args):
            if native._session is None and args.next:
                calls.append(args)
            return original(args)
        with patch("plate90.plan",side_effect=capture):
            log = self.live([":try 板厚加1",":try 板厚加2",":apply",":q"])
        self.assertIn("120×80×13",log.splitlines()[1])
        self.assertIn("120×80×14",log.splitlines()[2])
        self.assertEqual(plate90.previous(self.root/"r04")[1]["plateT"],14)
        self.assertEqual(len(calls),2)
        for args in calls:
            self.assertEqual(args.next, self.root/"r01")
            self.assertFalse(args.execute or args.compile or args.step or args.out or args.trial)
            self.assertEqual(len(args.set), 1)

    def test_unauthorised_live_does_not_open_an_input_loop(self):
        with patch("session.Session",side_effect=AssertionError),redirect_stdout(StringIO()) as out:
            self.assertEqual(live84.main(["--brief","--","--do",BOARD]),0)
        self.assertIn("预览",out.getvalue())
        self.assertFalse(self.root.exists())

    def test_uncommitted_preview_keeps_last_delivery_on_eof(self):
        log = self.live([":try 板厚加2",None])
        self.assertIn("CLOSED eof",log)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(flow86.latest(str(self.root)),str(self.root/"r01"))
        self.assertEqual(plate90.previous(self.root/"r01")[1]["plateT"],12)

    def test_switches_nested_commands_stale_and_final_turn(self):
        self.root.mkdir()
        (self.root/"verified.json").touch()
        old = (self.root,"板厚加2")
        bad = (":try --execute",":try --out other",":try --sketch 图.html",":try --compile",
               ":try 板厚加2 --step",":try ：apply",":try :q",":try －－save",":try -h",
               ":try bad.py",":try 板厚加2\n:apply",":try",":apply --execute","：apply")
        with patch("quick.main",side_effect=AssertionError("unguarded command")):
            for line in bad:
                draft,actual,note = trial.command(line,old,self.root,True,True)
                self.assertIsNone(draft,line)
                self.assertIsNone(actual,line)
                self.assertTrue(note.startswith("ASK "),line)
            self.assertIsNone(trial.command(":apply",old,self.root/"other",True,True)[1])
            self.assertIsNone(trial.command(":try 板厚加2",old,self.root,True,True,final=True)[0])
            for option in ("--out","--execute","--sketch","--save","--compile","--unknown"):
                cmd = ["--next",str(self.root),"--say","板厚加2",option]
                with patch("do85.route",return_value=cmd):
                    self.assertIsNone(trial.command(":try 板厚加2",old,self.root,True,True)[0])
        self.assertEqual(list(self.root.iterdir()),[self.root/"verified.json"])

    def test_selection_needs_cached_geometry_and_a_resolved_edit(self):
        self.root.mkdir()
        (self.root/"select84.json").touch()
        geo = dict(items=[wall(1,-12),wall(2,12)],box=[-32,-32,-8,32,32,8],skipped=0)
        def ask(phrase):
            return trial.command(":try "+phrase,None,self.root,True,False)
        with patch("select84_io.source",return_value=(None,None,0,None,None,None)):
            self.assertIsNone(ask("D8孔改为9")[0])
        with patch("select84_io.source",return_value=(None,None,0,None,{"names":{}},geo)):
            for words in ("D8孔","D8孔改为9","D12孔改为14"):
                self.assertIsNone(ask(words)[0])
            draft,actual,note = ask("所有D8孔改为9")
            self.assertEqual(draft,(self.root,"所有D8孔改为9"))
            self.assertIsNone(actual)
            self.assertIn("2×Z孔8→9",note)

    def test_branch_from_parent_then_reselect_other_branch_for_next(self):
        log=self.live([":i","板厚加2",":history",":back",":try 板厚加4",":apply",
                       ":history",":back",":i",":use 3",":q"])
        self.assertIn("R1、R3←1、R7←1 | 当前 R7",log)
        self.assertIn("R9 INFO 当前 R1",log)
        self.assertIn("120×80×12",log.splitlines()[9])
        self.assertIn(str(self.root/"r03"/"pack"),log.splitlines()[-1])
        self.assertEqual(flow86.latest(str(self.root)),str(self.root/"r03"))
        self.assertEqual(len(self.calls),5)
        self.assertEqual(self.calls[3][:4],["--next",str(self.root/"r01"),"--do","板厚加4"])
        self.assertIn("--step",self.calls[3])
        self.assertEqual([plate90.previous(self.root/r)[1]["plateT"] for r in ("r01","r03","r07")],
                         [12,14,16])
        with redirect_stdout(StringIO()) as out:
            quick.main(["--next",str(self.root),"--do","板厚加1"])
        self.assertIn("120×80×15",out.getvalue())

    def test_switch_clears_draft_rejects_nonversions_and_never_reads_user_paths(self):
        log=self.live([":back","板厚加2",":try 板厚加4",":use 1",":apply",
                       ":use 2",":use 19",":use ../r01",":use 1 --execute",":use 01",None],step=False)
        self.assertIn("R5 INFO 当前 R1",log)
        for i in (2,6,7,8,9,10):
            self.assertIn(f"R{i} ASK ",log)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(flow86.latest(str(self.root)),str(self.root/"r01"))
        self.assertEqual(sorted(p.name for p in self.root.glob("r*")),["r01","r03"])

    def test_changed_round_is_not_selectable_and_does_not_displace_valid_cursor(self):
        def lines():
            yield "板厚加2"
            proof=self.root/"r01"/"verified.json"
            original=proof.read_bytes()
            proof.write_bytes(original+b" ")
            yield ":use 1"
            proof.write_bytes(original)
            (self.root/"r01"/"pack"/"试板.stp").write_bytes(b"other")
            yield ":back"
            yield ":q"
        log=self.live(lines())
        self.assertIn("R3 ASK",log)
        self.assertIn("R4 ASK",log)
        self.assertEqual(flow86.latest(str(self.root)),str(self.root/"r02"))

    def test_altered_restored_file_cannot_be_published(self):
        def lines():
            yield "板厚加2"
            yield ":back"
            (self.root/"r01"/"pack"/"试板.Z3PRT").write_bytes(b"changed")
            yield ":q"
        log=self.live(lines(),expected=1)
        self.assertIn("R3 INFO 当前 R1",log)
        self.assertEqual(log.splitlines()[-1],"CLOSED failure")
        self.assertFalse((self.root/"sequence86.json").exists())
