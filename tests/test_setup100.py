"""First-use checks with inert files in a temporary profile, no installed programs."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "SKILL.md").is_file():
    ROOT = ROOT.parent / "zw3d-native-modeling"
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import setup100 as setup
finally:
    sys.path.pop(0)


class LocalSetup(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.user = self.base / "private"
        self.sdk = self.base / "Program Files/ZWSOFT/ZW3D 2026"
        self.zig = self.user / "AppData/Local" / setup.cfg.NAME / "tools/zig-0.13.0/zig.exe"
        self.config = self.user / ("." + setup.cfg.NAME) / "local-tools.json"
        self.make(self.sdk, setup.cfg.SDK)
        self.make(self.zig.parent, ["zig.exe", "lib/std/std.zig", "lib/zig.h"])
        self.enterContext(patch.dict(os.environ, {"PATH": str(self.base)}, clear=True))
        self.enterContext(patch.object(Path, "home", return_value=self.user))
        self.enterContext(patch.object(setup.cfg, "_fixed_roots", return_value=[self.base]))
        self.enterContext(patch.object(sys, "platform", "win32"))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("never execute")))
        self.enterContext(patch("shutil.which", side_effect=AssertionError("never use PATH")))

    def make(self, base, files):
        for rel in files:
            item = base / rel
            item.parent.mkdir(parents=True, exist_ok=True)
            item.write_bytes(b"inert fixture")

    def run_cli(self, *args, answers=AssertionError("must be read-only"), code=2):
        with redirect_stdout(io.StringIO()) as out, patch("builtins.input", side_effect=answers):
            self.assertEqual(setup.main(list(args)), code, out.getvalue())
        return out.getvalue()

    def test_default_never_accepts_hints(self):
        text = self.run_cli()
        self.assertIn(str(self.sdk), text)
        self.assertIn(str(self.zig), text)
        data = json.loads(self.run_cli("--json"))
        self.assertEqual(set(data), {"offline", "native", "message"})
        self.assertTrue(data["offline"])
        self.assertFalse(data["native"])
        self.assertNotIn(str(self.base), data["message"])
        self.run_cli("--apply", answers=[""])
        self.run_cli("--apply", answers=EOFError)
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            setup.main(["--apply", "--json"])
        self.assertFalse(self.config.parent.exists())

    def test_create_once_reuse_and_fail_closed(self):
        self.run_cli("--apply", answers=["YES"], code=0)
        pin = self.config.read_bytes()
        self.assertEqual(set(json.loads(pin)), {"home", "zig", "zig_sha256"})
        selected = setup.cfg.select(ROOT)
        self.assertEqual(selected["home"], str(self.sdk))
        self.assertEqual(selected["zig"], str(self.zig))
        self.assertTrue(setup.status(self.config)["native"])
        self.run_cli("--apply")
        self.zig.write_bytes(b"replaced")
        with patch.object(setup.cfg, "suggestions", side_effect=AssertionError("no fallback")):
            self.assertFalse(setup.status()["native"])
            self.assertNotIn(str(self.zig), setup.status()["message"])
            self.run_cli("--apply")
        self.assertEqual(self.config.read_bytes(), pin)

    def test_explicit_config_is_not_a_discovery_or_write_target(self):
        external = self.base / "separate.json"
        setup.cfg.setup(ROOT, self.sdk, self.zig, external, True)
        self.assertTrue(setup.status(external)["native"])
        self.assertFalse(setup.status()["native"])
        self.assertFalse(self.config.exists())

    def test_changed_after_preview_is_rejected(self):
        def swap(_):
            self.zig.write_bytes(b"replaced before confirmation")
            return "YES"
        self.assertIn("SHA-256", self.run_cli("--apply", answers=swap))
        self.assertFalse(self.config.exists())

    def test_multiple_candidates_require_choice(self):
        second = self.user / "tools/zig-0.13.0/zig.exe"
        self.make(second.parent, ["zig.exe", "lib/std/std.zig", "lib/zig.h"])
        self.run_cli("--apply", answers=[""])
        self.assertFalse(self.config.exists())
        self.run_cli("--apply", answers=["1", "YES"], code=0)
        self.assertEqual(setup.cfg.select(ROOT)["zig"], str(second))

    def test_partial_install_and_invalid_python(self):
        (self.sdk / "api/inc/VxApi.h").unlink()
        (self.zig.parent / "lib/std/std.zig").unlink()
        output = self.run_cli("--apply")
        self.assertIn("VxApi.h", output)
        self.assertIn("lib", output)
        self.assertFalse(self.config.exists())
        with patch.object(sys, "maxsize", 2**31-1):
            self.assertFalse(setup.status()["offline"])
        with patch.object(sys, "platform", "linux"):
            data = setup.status()
            self.assertTrue(data["offline"])
            self.assertFalse(data["native"])
        self.assertTrue(setup._zig_issue(self.base/"zig-0.14.1/zig.exe"))
