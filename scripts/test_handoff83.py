"""Portable job fixtures. No CAD or external dependencies."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from assembly import digest
import client
import config82
import design
import direct_edit
import handoff83
import hybrid
import model_job
import modules82


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), "utf8")


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def command(host, *args):
    with redirect_stdout(StringIO()) as stream:
        result = client.main(["--host", host, "--", *map(str, args)])
    assert result == 0
    return stream.getvalue().strip()


class HandoffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.job, self.dest = self.work / "原作业", self.work / "交接 1"
        self.part = self.job / "pack/盘.Z3PRT"
        self.part.parent.mkdir(parents=True)
        self.part.write_bytes(b"native")
        self.sha = digest(self.part)
        self.receipt = self.job / "verified.json"
        self.no_cad = patch("native.build", side_effect=AssertionError("unexpected SDK build"))
        self.no_cad.start()
        self.addCleanup(self.no_cad.stop)

    def family(self):
        seed = self.job / "source" / self.part.name
        seed.parent.mkdir()
        seed.write_bytes(b"seed")
        rows = {"S25":{"d":25}, "S30":{"d":30}}
        write_json(self.job / "family.json",
                   dict(format=1, part=self.part.name, seed_sha256=digest(seed), part_sha256=self.sha,
                        columns=["d"], rows=rows, active="S25", place="S25@0"))
        write_json(self.receipt, dict(reopened=True, active="S25", dimensions_mm=rows,
                                    shapes={k:{"volume_mm3":20,"span_mm":[1,2,3]} for k in rows},
                                    instances=[["S25",0,0,0]]))
        return seed

    def export(self):
        before = command("codex", "--handoff", self.job)
        self.assertEqual(len(before.splitlines()), 1)
        self.assertNotIn(str(self.work), before)
        self.assertIn(self.sha[:10], before)
        command("workbuddy", "--handoff", self.job / "pack", "--out", self.dest)
        self.assertEqual(command("dsh", "--handoff", self.dest), before)
        return before

    def test_family_minimal_copy_and_separate_seed(self):
        seed = self.family()
        for path in ("read.log", "plugin.dll", "pack/Family.Z3ASM", "pack/盘.stp", "source/a.z3bak"):
            (self.job / path).write_bytes(b"unnecessary")
        self.assertIn("当前 S25", self.export())
        names = {p.relative_to(self.dest).as_posix() for p in self.dest.rglob("*") if p.is_file()}
        self.assertEqual(names, {"family.json","verified.json","source/盘.Z3PRT","pack/盘.Z3PRT","handoff.json"})
        with redirect_stdout(StringIO()) as out:
            config82.main(["--next",str(self.dest),"--drop","S25","--active","S30","--place","-"])
        self.assertIn("S30", out.getvalue())
        seed.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "source"):
            handoff83.main([str(self.job)])

    def test_corruption_manifest_version_and_refuse_overwrite(self):
        self.family()
        self.export()
        for output in (self.dest, self.job/"new"):
            with self.assertRaises(ValueError):
                handoff83.main([str(self.job),"--out",str(output)])
        stamp = self.dest / "handoff.json"
        meta = read(stamp)
        write_json(stamp, dict(meta, skill_version="V1.0"))
        with self.assertRaisesRegex(ValueError,"版本"):
            handoff83.main([str(self.dest)])
        write_json(stamp, meta)
        f = self.dest / "verified.json"
        write_json(f, dict(read(f), seconds=1))
        with self.assertRaisesRegex(ValueError,"文件校验"):
            handoff83.main([str(self.dest)])
        self.part.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"pack"):
            handoff83.main([str(self.job)])

    def test_refuse_unknown_failed_and_path_records(self):
        write_json(self.receipt, {})
        with self.assertRaisesRegex(ValueError,"仅支持"):
            handoff83.main([str(self.job)])
        write_json(self.receipt, dict(passed=False))
        with self.assertRaisesRegex(ValueError,"通过"):
            handoff83.main([str(self.job)])
        self.family()
        f = self.job / "family.json"
        for part in ("../盘.Z3PRT", "C:/private/x.Z3PRT", "a:b.Z3PRT", "a.dll"):
            write_json(f, dict(read(f), part=part))
            with self.assertRaises(ValueError):
                handoff83.main([str(self.job),"--out",str(self.dest)])
            self.assertFalse(self.dest.exists())

    def test_direct_no_source_path_and_repeat_edit(self):
        ops = direct_edit.parse("X孔16改为16.4")
        write_json(self.job / "direct.json",
                   dict(file=self.part.name, round=2, sha256=self.sha, parent_sha256="0"*64, operations=ops))
        rec = dict(source=r"C:\private\disk.Z3PRT", source_sha256="0"*64,
                   measurements=[dict(index=0,phase=p,mm=v) for p,v in (("before",16),("after",16.4))])
        write_json(self.receipt, dict(passed=True, files_sha256={self.part.name:self.sha},
                                     parts={self.part.name:rec}))
        self.assertIn("16→16.4", self.export())
        self.assertIn("private", self.receipt.read_text("utf8"))
        self.assertNotIn("private", (self.dest/"verified.json").read_text("utf8"))
        self.assertIn("16.5", command("dsh","--direct",self.dest,"--say","再加0.1"))

    def test_last_hybrid_only_and_plan_hash(self):
        self.part = self.part.rename(self.part.with_name("过渡接头_R02.Z3PRT"))
        (self.part.parent / "过渡接头_R01.Z3PRT").write_bytes(b"old")
        d = dict(inlet=[80],outlet=[60],wall=3,dx=0,dy=0,rim=0,depth=0,bolt=0,length=100,via=[])
        jobs = [dict(revision=i,name=f"过渡接头_R{i:02d}",method=1,profiles=hybrid.sections(d, False),
                     design=d,step=False) for i in (1,2)]
        plan = self.job / "plan.json"
        write_json(plan, dict(jobs=jobs))
        write_json(self.receipt, dict(variants={self.part.stem:{"reopened":{"volume":1}}},
                   plan_sha256=digest(plan), files_sha256={self.part.name:self.sha}))
        self.assertIn("R02", self.export())
        self.assertEqual(len(list((self.dest / "pack").iterdir())), 1)
        self.assertIn("3.5", command("codex","--hybrid","--next",self.dest,"--say","壁厚3.5"))
        write_json(plan, dict(jobs=jobs[:1]))
        with self.assertRaisesRegex(ValueError,"方案"):
            handoff83.main([str(self.job)])

    def test_path_job_does_not_become_hybrid(self):
        import path83
        jobs = path83.revisions(path83.load(path83.DEMO), 1, [None])
        self.part = self.part.rename(self.part.with_name(jobs[-1]["name"] + ".Z3PRT"))
        plan = self.job / "plan.json"
        write_json(plan, dict(mode=path83.SCHEMA, jobs=jobs))
        result = {"measure":{"reopened":{"volume":1}}}
        write_json(self.receipt, dict(mode=path83.SCHEMA, passed=True, results={self.part.stem:result},
                                     plan_sha256=digest(plan), files_sha256={self.part.name:self.sha}))
        self.assertIn("--path --next", self.export())
        self.assertEqual(path83.resume(self.dest), (jobs[-1]["design"], 2))

    def test_parametric_preserves_driver_readback(self):
        import drive83
        v = drive83.DEFAULTS["compact"]
        self.part = self.part.rename(self.part.with_name(drive83.filename("compact")))
        row = drive83.drivers(v)
        nominal = dict(drivers_mm=row, hole_count=v["holeCount"], cylinders={"hole1":{"xy_mm":[v["pcd"]/2,0]}})
        rec = dict(drive83=1, profile="compact", values=v, requested_mm=row, passed=True, reopened=True,
                   parts={self.part.stem:{"nominal":nominal}}, files_sha256={self.part.name:self.sha})
        write_json(self.receipt, rec)
        self.assertIn("--parametric --next", self.export())
        self.assertEqual(drive83.previous(self.dest)[1], v)
        rec["requested_mm"]["centerD"] += 1
        write_json(self.receipt, rec)
        with self.assertRaises(ValueError):
            handoff83.main([str(self.job)])

    def recipe(self):
        doc = dict(parameters=dict(d=6), labels={"中心孔直径":"d"},
                   model=dict(name="盘",material="钢",operations=[
                       dict(kind="cylinder", d=80, length=12, base=[0,0,0]),
                       dict(kind="bore", d="=d", length=14, base=[0,0,-1], variable="Bore")]))
        spec = design.resolve(doc)
        write_json(self.job / "input.json", [spec])
        nominal = dict(material="钢", features=2, volume_mm3=20, bounds_mm=[-40,-40,0,40,40,12],
                       drivers_mm={"Bore":6})
        write_json(self.receipt, dict(parts={"盘":{"nominal":nominal}},files_sha256={self.part.name:self.sha}))
        return doc, spec

    def test_series_skips_history_preserves_design(self):
        doc, _ = self.recipe()
        write_json(self.job / "design.json", doc)
        write_json(self.job / "design_state.json", dict(format=1, generation=3, sha256=self.sha,
                   design_sha256=design.fingerprint(doc), changes={"d":[5,6]}))
        (self.job / "history").mkdir()
        self.assertIn("中心孔直径6", self.export())
        self.assertFalse((self.dest / "history").exists())
        self.assertEqual(design.load_previous(self.dest)[2:], (3, {"d":[5,6]}))

    def test_module_append_resolves_current_slots(self):
        _, spec = self.recipe()
        group = modules82.pack(spec,"2",[0,0,0])
        group["ids"] = [22]  # Number in the donor, not in the new target.
        write_json(self.job / "module.json", group)
        write_json(self.job / "placement.json", dict(at=group["origin"],replace=None,polar=0,driver=None))
        write_json(self.job / "plan.json", model_job.plan([spec]))
        self.assertTrue(self.export().endswith("--replace 2"))
        self.assertEqual(modules82.part(self.dest), spec)
        group["ops"][0]["d"] += 1
        write_json(self.job / "module.json", group)
        with self.assertRaisesRegex(ValueError,"模块"):
            handoff83.main([str(self.job)])


if __name__ == "__main__":
    unittest.main()
