"""Offline cross-client continuation from published parts, never from a checkpoint."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from assembly import digest
import continuity
import direct_edit
import model_job
from test_handoff83 import command, read, write_json


class PortableJobTests(unittest.TestCase):
    def setUp(self):
        work = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.job, self.dest = work / "原作业", work / "跨端 副本"
        self.part = self.job / "pack/安装板.Z3PRT"
        self.part.parent.mkdir(parents=True)
        self.part.write_bytes(b"native")
        self.sha = digest(self.part)
        self.receipt = self.job / "verified.json"
        for name in ("native.build", "native.execute", "native.resolve_tools"):
            self.enterContext(patch(name, side_effect=AssertionError("offline only")))

    def transfer(self, *extra):
        for rel in ("read.log", "guard.log", "_host/guard.log", "plugin.dll", "checkpoint1.Z3PRT",
                    "checkpoints.json", "pack/安装板.stp", "trial/安装板.Z3PRT", "zig-local/cache"):
            (self.job / rel).parent.mkdir(exist_ok=True)
            (self.job / rel).write_bytes(b"not needed")
        before = command("codex", "--handoff", self.job)
        self.assertIn(self.sha[:10], before)
        self.assertEqual(len(before.splitlines()), 1)
        command("workbuddy", "--handoff", self.job / "pack", "--out", self.dest)
        actual = {p.relative_to(self.dest).as_posix() for p in self.dest.rglob("*") if p.is_file()}
        self.assertEqual(actual, {"pack/安装板.Z3PRT", "handoff.json", "verified.json", *extra})
        self.assertEqual(command("dsh", "--handoff", self.dest), before)
        return before

    def refused(self):
        with self.assertRaises(ValueError):
            command("dsh", "--handoff", self.job, "--out", self.dest)
        self.assertFalse(self.dest.exists())

    def selected(self):
        ops = direct_edit.parse("Z孔16改为17@(-20,0,6)；Z孔16改为17@(20,0,6)")
        refs = [dict(kind="hole", ids=[i], axis=2, sign=0, p=[x,0,6], d=17,
                     box=[x-8.5,-8.5,0,x+8.5,8.5,12], n=[0,0,1], area=640.88,
                     adj=[], complete=True) for i,x in enumerate((-20,20),1)]
        geometry = self.job / "geometry84.json"
        write_json(geometry, dict(items=refs, box=[-40,-40,0,40,40,12], skipped=0,
                                  sha256=self.sha, status="edited", selected=refs, candidates=[]))
        state = dict(file=self.part.name, round=2, sha256=self.sha, parent_sha256="0"*64)
        write_json(self.job / "direct.json", dict(state, operations=ops))
        selected = dict(state, schema=1, slot="pack", status="edited", say="D16孔全部改为17",
                        summary="2个孔", selected=refs, candidates=[], total=2, geometry_sha256=digest(geometry))
        write_json(self.job / "select84.json", selected)
        checks = [dict(before_mm=16, after_mm=17, faces=1) for op in ops]
        record = dict(source_sha256=state["parent_sha256"], geometry_references=refs,
                      operations=ops, measurements=checks)
        write_json(self.receipt, dict(mode="select84", passed=True, parts={self.part.name:record},
                                     files_sha256={self.part.name:self.sha}))
        return selected

    def test_selected_holes_survive_transfer(self):
        self.selected()
        line = self.transfer("direct.json", "select84.json", "geometry84.json")
        self.assertIn("--select", line)
        self.assertIn("--next", line)
        words = "这些孔再扩大0.2"
        preview = command("workbuddy", "--select", self.dest, "--say", words)
        self.assertIn("2×Z孔17→17.2", preview)
        self.assertEqual(preview, command("dsh", "--next", self.dest, "--say", words))

    def test_reject_stale_selection_and_geometry(self):
        state = self.selected()
        for change in (dict(status="ambiguous"), dict(slot="trial"), dict(sha256="a"*64),
                       dict(parent_sha256="f"*64), dict(selected=[]), dict(round=3)):
            write_json(self.job / "select84.json", dict(state, **change))
            self.refused()
        write_json(self.job / "select84.json", state)
        write_json(self.job / "geometry84.json", {})
        self.refused()

    def resumed(self, driver=True):
        ops = [dict(kind="cylinder", d=80, length=12, base=[0,0,0]),
               dict(kind="bore" if driver else "hole", d=16, length=14, base=[0,0,-1])]
        if driver:
            ops[1]["variable"] = "Seat"
        specs = [dict(name=self.part.stem, material="钢", operations=ops)]
        jobs = model_job.plan(specs)
        write_json(self.job / "input.json", specs)
        write_json(self.job / "plan.json", jobs)
        shot = dict(material="钢", features=2, volume_mm3=20, bounds_mm=[-40,-40,0,40,40,12],
                    drivers_mm=jobs[0]["drivers_mm"])
        rec = dict(resume84=1, passed=True, input_sha256=digest(self.job / "input.json"),
                   plan_sha256=digest(self.job / "plan.json"), parts={self.part.stem:dict(nominal=shot)},
                   recovery=dict(reused_steps=1, executed_steps=1, total_steps=2, checkpoints=[],
                                 checkpoint_sha256="1"*64), files_sha256={self.part.name:self.sha})
        write_json(self.receipt, rec)
        return rec

    def test_resumed_driver_continues_without_local_checkpoints(self):
        self.resumed()
        line = self.transfer("input.json", "plan.json")
        self.assertIn("Seat=16", line)
        self.assertIn("16→17", command("dsh", "--next", self.dest, "--say", "Seat增加1"))

    def test_resumed_without_driver_points_to_part(self):
        self.resumed(False)
        line = self.transfer("input.json", "plan.json")
        self.assertIn("--select", line)
        self.assertNotIn("--next 目录 --say", line)

    def test_reject_unfinished_stale_or_mixed_build(self):
        rec = self.resumed()
        for change in (dict(passed=False), dict(input_sha256="a"*64), dict(plan_sha256="a"*64),
                       dict(recovery=dict(rec["recovery"], executed_steps=0)), dict(resume84=3)):
            write_json(self.receipt, dict(rec, **change))
            self.refused()
        write_json(self.receipt, rec)
        write_json(self.job / "select84.json", {})
        self.refused()

    def test_next_edit_can_be_handed_off_again(self):
        def shot(d):
            var = dict(value=d, expression=str(d), editable_mm=True, sdk_type=[0,1,1])
            return dict(variables={"Seat":var}, material="钢", features=["Bore"], volume_mm3=500-d,
                        span_mm=[40,40,30], bodies=[{}])
        prior = self.job.parent / self.part.name
        prior.write_bytes(b"original")
        record = dict(source=str(prior), source_sha256=digest(prior), before=shot(16), after=shot(17))
        rec = dict(parts={self.part.name:record}, files_sha256={self.part.name:self.sha})
        write_json(self.receipt, rec)
        state = dict(path=prior, sha256=digest(prior), generation=0, values={"Seat":16}, parts={},
                     labels={"座孔":"Seat"}, holes=[])
        continuity.finish(state, self.job, rec, "Seat", 17)
        self.assertIn("Seat=17", self.transfer("continuity.json"))
        self.assertNotIn("source", read(self.dest / "verified.json")["parts"][self.part.name])
        self.assertIn("17→18", command("workbuddy", "--next", self.dest, "--say", "再加1"))
        self.assertIn("17→18", command("codex", "--next", self.dest, "--say", "座孔改为18"))
        record["after"]["variables"]["Seat"]["value"] = 18
        write_json(self.receipt, rec)
        with self.assertRaises(ValueError):
            command("codex", "--handoff", self.job)


if __name__ == "__main__":
    unittest.main()
