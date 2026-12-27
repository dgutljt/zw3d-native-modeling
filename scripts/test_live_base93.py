"""Resume verified single parts with synthetic readbacks and no CAD."""
from contextlib import nullcontext, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import client
import flow86
import handoff83
import live84
import plate90
import quick
from test_plate90 import PAIR, fake_sdk, records


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


class BaseTests(TestCase):
    def setUp(self):
        work = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.prev, self.copy, self.out = work/"旧 作业", work/"交接", work/"新作业"
        self.prev.mkdir()
        self.job = self.prev/"r03"
        self.enterContext(patch("native.resolve_tools",side_effect=AssertionError("offline")))
        self.enterContext(patch("native._LOCAL_CODEC","cp936"))
        self.enterContext(patch("native.build",return_value=()))
        with patch("native.execute",side_effect=fake_sdk),redirect_stdout(StringIO()):
            plate90.main([*PAIR,"--title","试板","--step","--execute","--out",str(self.job)])
        flow86.save_latest(self.prev,self.job,live=True)
        b = handoff83.Bundle(self.job)
        b.inspect()
        b.export(self.copy)
        self.host = self.enterContext(patch("session_bridge.Host"))
        self.host.return_value.pid = None
        self.enterContext(patch("live84.threading.Thread"))
        self.enterContext(patch("live84.sys.stdin"))
        self.enterContext(patch("client_config.tools",side_effect=lambda *a,**kw:nullcontext()))

    def live(self, source, lines, *, step=False, execute=True, fast=False, expected=0):
        opts = ["--live","--brief","--out",str(self.out)]
        if execute:
            opts.append("--execute")
        opts += ["--","--next",str(source)]
        if step:
            opts.append("--step")
        with patch("live84.queue.Queue") as inbox,redirect_stdout(StringIO()) as log:
            inbox.return_value.get.side_effect = lines
            rc = client.main(["--host","dsh","--fast","--",*opts]) if fast else quick.main(opts)
            self.assertEqual(rc,expected,log.getvalue())
            return log.getvalue()

    def test_read_only_open_cancel_fast_and_unapproved_exit(self):
        before = snapshot(self.prev)
        with patch("session.Session",side_effect=AssertionError("no session")), \
             patch("native.execute",side_effect=AssertionError("no tasks")):
            log = self.live(self.prev,[":help",":i","查孔1",":try 板厚加2",":cancel",":q"],fast=True)
            self.assertIn("R1 INFO 基版",log)
            self.assertIn("R5 INFO 试改",log)
            self.assertIn("CLOSED close",log)
            log = self.live(self.job/"pack",[":try 板厚加2",None])
            self.assertIn("CLOSED eof",log)
            log = self.live(self.prev,[":apply"],execute=False)
            self.assertEqual(len(log.splitlines()),1)
            self.assertTrue(log.startswith("INFO 基版"))
        self.assertEqual(snapshot(self.prev),before)
        self.assertFalse(self.out.exists())
        self.host.assert_not_called()

    def test_only_staged_request_can_start_session(self):
        log = self.live(self.copy,[":use 1",":back",":try 板厚加2","板厚加2",":apply",
                                  ":try --execute",":try 板厚加2 --out x",":try ：apply",
                                  ":try 板厚加2",":apply --step",":apply",":q"])
        for n in (2,3,5,6,7,8,9,11,12):
            self.assertIn(f"R{n} ASK",log)
        self.assertFalse(self.out.exists())
        self.host.assert_not_called()

    def test_handoff_without_optional_step_and_branch_stays_in_new_root(self):
        self.assertFalse((self.copy/"pack"/"试板.stp").exists())
        before = snapshot(self.copy)
        def edit(path,*_):
            data = json.loads((path/"plan.json").read_text("utf8"))
            part = path/"pack"/data["part"]
            part.write_bytes(part.read_bytes()+b"edited")
            if data["step"]:
                part.with_suffix(".stp").write_bytes(b"step")
            return records(data)
        with patch("native.execute",side_effect=edit) as sdk:
            log = self.live(self.copy,[":try 板厚加2",":apply",":back",":use 1",
                                      "板厚加3",":history",":back",":q"],step=True,fast=True)
        self.assertEqual(sdk.call_count,2)
        self.assertIn("R4 ASK",log)
        self.assertIn("R5 ASK",log)
        self.assertIn("R3、R6←3",log)
        self.assertTrue(log.rstrip().endswith(str(self.out/"r03"/"pack")))
        self.assertEqual(flow86.latest(str(self.out)),str(self.out/"r03"))
        for n,thickness in (("r03",14),("r06",17)):
            self.assertEqual(plate90.previous(self.out/n)[1]["plateT"],thickness)
            self.assertTrue((self.out/n/"pack"/"试板.stp").is_file())
        self.assertEqual(snapshot(self.copy),before)

    def test_batch_latest_without_step(self):
        before = snapshot(self.prev)
        with patch("native.execute",side_effect=fake_sdk):
            log = self.live(self.prev,[":try 板厚加2",":apply",":q"])
        self.assertIn("R3 OK",log)
        self.assertFalse((self.out/"r03"/"pack"/"试板.stp").exists())
        self.assertEqual(snapshot(self.prev),before)

    def test_base_changed_after_try_must_fail_before_session(self):
        for source, file in ((self.prev,self.prev/"sequence86.json"),(self.copy,self.copy/"handoff.json"),
                             (self.copy,self.copy/"verified.json"),(self.job,self.job/"pack"/"试板.Z3PRT")):
            original = file.read_bytes()
            def lines():
                yield ":try 板厚加2"
                file.write_bytes(original+b" ")
                yield ":apply"
            log = self.live(source,lines(),expected=1)
            self.assertIn("R2 INFO 试改",log)
            self.assertIn("CLOSED failure",log)
            file.write_bytes(original)
            self.assertFalse(self.out.exists())
        self.host.assert_not_called()

    def test_incomplete_mixed_or_untrusted_base_and_nested_outputs(self):
        self.live(self.out.parent,[],expected=1)
        (self.copy/"handoff.json").write_bytes(b"{}")
        self.live(self.copy,[],expected=1)
        (self.prev/"handoff.json").write_bytes(b"{}")
        self.live(self.prev,[],expected=1)
        self.out = self.prev/"new"
        self.live(self.prev,[],expected=1)
        self.assertFalse(self.out.exists())
        self.host.assert_not_called()

    def test_opening_controls_and_output_race(self):
        for tail in (["--step","--step"],["--step=1"],["--next","more"],["--handoff","x"],
                     ["--execute"],["--out=other"],["--compile"],["--save","x"]):
            with self.assertRaises(ValueError):
                live84.first(["--next",str(self.job),*tail])
        def lines():
            yield ":try 板厚加2"
            self.out.mkdir()
            yield ":apply"
        log = self.live(self.prev,lines(),expected=1)
        self.assertIn("CLOSED failure",log)
        self.assertEqual(snapshot(self.out),{})
        self.host.assert_not_called()
