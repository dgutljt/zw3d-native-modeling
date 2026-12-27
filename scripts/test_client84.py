"""Offline entry points. Never discover an interpreter or call the CAD SDK."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from assembly import digest
import client
import drive83


class Client84Tests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(TemporaryDirectory())).resolve()
        for name in ("native.resolve_tools", "native.build", "native.execute"):
            self.enterContext(patch(name, side_effect=AssertionError(name)))

    def test_incomplete_copy_does_not_fall_back_to_installed_files(self):
        scripts = self.work / "新版 副本" / "scripts"
        scripts.mkdir(parents=True)
        (scripts.parent / "SKILL.md").write_text("# 本地 V8.4\n", encoding="utf8")
        for name in ("quick.py", "live84.py", "session.py", "select84.py"):
            (scripts / name).touch()
        installed = self.work / ".workbuddy" / "skills" / client.NAME
        (installed / "scripts").mkdir(parents=True)
        (installed / "SKILL.md").write_text("# 旧包 V8.3\n", encoding="utf8")
        (installed / "scripts" / "resume84.py").touch()
        with patch.object(client, "HERE", scripts), patch.object(Path, "home", return_value=self.work):
            info = client.inspect("workbuddy", "offline")
            self.assertTrue(info["located"])
            self.assertEqual(info["missing"], [])
            self.assertEqual(info["missing_entries"], ["resume84.py"])

    def preview(self, host, *args):
        with patch.object(client, "installation_roots", side_effect=AssertionError), \
             redirect_stdout(StringIO()) as out:
            self.assertEqual(client.main(["--host", host, "--", *map(str, args)]), 0)
        return out.getvalue()

    def test_same_job_across_hosts_and_changed_source(self):
        job = self.work / "止口盘 上轮"
        part = job / "pack" / drive83.filename("compact")
        part.parent.mkdir(parents=True)
        part.write_bytes(b"offline fixture")
        v = dict(drive83.DEFAULTS["compact"], centerD=33)
        row = drive83.drivers(v)
        nominal = dict(drivers_mm=row, hole_count=v["holeCount"],
                       cylinders={"hole1": {"xy_mm": [v["pcd"]/2, 0]}})
        record = dict(drive83=1, profile="compact", values=v, requested_mm=row,
                      passed=True, reopened=True, parts={part.stem: {"nominal": nominal}},
                      files_sha256={part.name: digest(part)})
        receipt = job / "verified.json"
        receipt.write_text(json.dumps(record), encoding="utf-8-sig")
        original = digest(receipt)
        self.assertIn("33", self.preview("codex", "--index", job, "--focus", "中心孔"))
        args = ("--next", job, "--say", "中心孔加1")
        self.assertIn("centerD=34", self.preview("workbuddy", *args))
        self.assertIn("centerD=34", self.preview("dsh", *args))
        self.assertEqual(digest(receipt), original)
        self.assertEqual(digest(part), record["files_sha256"][part.name])
        part.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "原件已变化"):
            self.preview("dsh", *args)

    def test_select_preview(self):
        part = self.work / "测试 法兰.Z3PRT"
        part.write_bytes(b"preview only")
        for host in client.HOSTS:
            with self.subTest(host=host):
                self.assertIn("预览", self.preview(host, "--select", part, "--say", "所有孔"))
        self.assertEqual(set(self.work.iterdir()), {part})

    def test_resume_preview(self):
        spec = self.work / "测试 工序.json"
        op = dict(kind="cylinder", base=[0, 0, 0], d=60, length=12)
        spec.write_text(json.dumps([dict(name="法兰", material="45钢", operations=[op])]), encoding="utf8")
        for host in client.HOSTS:
            with self.subTest(host=host):
                self.assertIn("预览", self.preview(host, "--resume", spec, "--every", "0"))
        self.assertEqual(set(self.work.iterdir()), {spec})
