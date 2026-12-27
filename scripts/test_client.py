"""Host adapter tests. No desktop, SDK, network, compiler or CAD session."""
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import client
import quick


class ClientTests(unittest.TestCase):
    def test_only_requested_dependencies_are_checked(self):
        with patch.object(client.runtime_check, "located", side_effect=AssertionError), \
             patch("native.resolve_tools", side_effect=AssertionError):
            out = client.inspect("auto", "offline")
        self.assertTrue(out["located"])
        self.assertEqual(out["version"], client.entry_version(client.HERE.parent))
        with patch.object(client.runtime_check, "located", return_value=False):
            self.assertEqual(client.inspect("dsh", "fit")["missing"], ["numpy", "OCP"])
            self.assertEqual(client.inspect("workbuddy", "pdf")["missing"], ["pymupdf"])

    def test_shadowed_versions_and_portable_root(self):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            cwd = home / "repo" / "图纸"
            cwd.mkdir(parents=True)
            (cwd.parent / ".git").mkdir()
            for base in (home / ".workbuddy", cwd.parent / ".dsh"):
                old = base / "skills" / client.NAME
                old.mkdir(parents=True)
                (old / "SKILL.md").write_text("# Old copy V1.1\n", encoding="utf8")
            buf = StringIO()
            with patch.object(Path, "home", return_value=home), \
                 patch.object(Path, "cwd", return_value=cwd), redirect_stdout(buf):
                rc = client.main(["--host", "dsh", "--check", "--require", "offline", "--json"])
            data = json.loads(buf.getvalue())
            self.assertEqual(rc, 0)
            self.assertEqual(data["mismatch"], ["workbuddy", "project-dsh"])
            self.assertEqual(data["installed"]["dsh"], "not found")
            self.assertEqual(data["root"], str(client.HERE.parent))
            self.assertEqual(data["host"], "dsh")

    def test_direct_header_only_for_direct_edits(self):
        with TemporaryDirectory() as folder:
            sdk = Path(folder)
            with patch.object(sys, "platform", "win32"), \
                 patch.object(client.client_config, "tools", return_value=nullcontext({})), \
                 patch("native.resolve_tools", return_value=(sdk, None)):
                self.assertTrue(client.inspect("dsh", "native")["located"])
                self.assertFalse(client.inspect("dsh", "direct")["located"])
                (sdk / "api/inc").mkdir(parents=True)
                (sdk / "api/inc/zwapi_cmd_direct_edit.h").touch()
                self.assertTrue(client.inspect("dsh", "direct")["located"])

    def test_forward_unchanged_and_return_status(self):
        command = ["--next", "中文 空格", "--say", "法兰加厚 2，孔数不动"]
        with patch.object(quick, "main", return_value=2) as run:
            for tag in client.HOSTS:
                self.assertEqual(client.main(["--host", tag, "--", *command]), 2)
                run.assert_called_with(command)
            self.assertEqual(run.call_count, len(client.HOSTS))

    def test_portable_check_is_not_a_host_load_test(self):
        with TemporaryDirectory() as home:
            buf = StringIO()
            with patch.object(Path, "home", return_value=Path(home)), \
                 patch.object(Path, "cwd", return_value=Path(home)), redirect_stdout(buf):
                self.assertEqual(client.main(["--host","workbuddy","--check","--require","offline"]),0)
            self.assertIn("未确认客户端加载", buf.getvalue())

    def test_check_cannot_execute(self):
        with patch.object(quick, "main", side_effect=AssertionError), redirect_stderr(StringIO()):
            for argv in (["--host", "dsh", "--check", "--", "--execute"],
                         ["--json", "--", "--execute"], ["--execute"], ["--"]):
                with self.assertRaises(SystemExit) as err:
                    client.main(argv)
                self.assertEqual(err.exception.code, 2)

    def test_isolated_preview_with_different_cwd(self):
        with TemporaryDirectory() as tmp:
            cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(client.HERE / "client.py"),
                   "--host", "workbuddy", "--", "--say", "做一个轴套，外径42长30，内径20，材料45钢"]
            answer = subprocess.run(cmd, cwd=tmp, capture_output=True, encoding="utf8", timeout=20)
            self.assertEqual(answer.returncode, 0, answer.stderr)
            self.assertIn("轴套", answer.stdout)
            self.assertIn("42", answer.stdout)
            self.assertEqual(list(Path(tmp).iterdir()), [])


class QueueTest(unittest.TestCase):
    def test_wait_is_opt_in_and_bounded(self):
        import native
        from unittest.mock import patch
        with patch.dict(native.os.environ, {}, clear=True):
            self.assertEqual(native.queue_ms(),0)
            native.os.environ["ZW3D_QUEUE_SECONDS"]="600"
            self.assertEqual(native.queue_ms(),600000)
            for invalid in ("-1","601","infinite","0.3",""):
                native.os.environ["ZW3D_QUEUE_SECONDS"]=invalid
                with self.assertRaises(RuntimeError):
                    native.queue_ms()


if __name__ == "__main__":
    unittest.main()
