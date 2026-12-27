"""Single-job opt-in: synthetic CAD readbacks, no tools, user configuration or process."""
from contextlib import nullcontext, redirect_stdout, redirect_stderr
from io import BytesIO, StringIO
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPTS = str(Path(__file__).resolve().parents[1]/"scripts")
sys.path.insert(0, SCRIPTS)
try:
    import client
    import lean89
    import model_job
    import native
    import session_bridge
    from test_plate90 import fake_sdk
finally:
    sys.path.pop(0)


@unittest.skipUnless(os.name == "nt", "Windows SDK wrapper")
class SingleHostTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(sys, "path", [SCRIPTS, *sys.path]))
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.out = self.base/"run"
        self.enterContext(patch("native._LOCAL_CODEC","cp936"))
        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(redirect_stderr(StringIO()))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("offline test")))
        self.enterContext(patch.object(client.client_config, "tools", return_value=nullcontext()))
        self.enterContext(patch.object(native, "resolve_tools", return_value=(self.base, self.base)))
        self.compile = self.enterContext(patch.object(native, "_compile", return_value=()))
        self.execute = self.enterContext(patch.object(native, "execute", side_effect=fake_sdk))
        self.factory = self.enterContext(patch.object(session_bridge, "Session"))
        self.host = self.factory.return_value
        self.host.close.side_effect = self.unpublished
        self.args = ["--", "--plate", "--size", "120", "80", "12", "--out", str(self.out), "--execute"]

    def unpublished(self):
        self.assertFalse((self.out/"verified.json").exists())
        self.assertIsNone(native._session)

    def test_client_closes_before_receipt(self):
        self.assertEqual(client.main(["--fast", *self.args]), 0)
        self.host.begin.assert_called_once_with(self.out)
        self.host.register.assert_called_once()
        self.host.finish.assert_called_once()
        self.host.close.assert_called_once()
        self.assertTrue((self.out/"verified.json").is_file())
        self.assertIn("ZWSessionTask", (self.out/"plugin.cpp").read_text("utf8"))
        self.assertIsNone(native._lean.get())

    def test_cleanup_only_after_successful_close(self):
        self.host.configure_mock(closed=False, close_error=None, failed=False, pending=None, _sdk_pch=None)
        pch = self.out/"temp"/"sdk.pch"
        files = [pch]
        def compile_header(args, private):
            obj = private/"o"/("c"*32)/"sdk.obj"
            obj.parent.mkdir(parents=True)
            files.append(obj)
            for path in files:
                path.write_bytes(b"synthetic sdk")
            return 0
        def build(run, *args):
            pch.parent.mkdir()
            flags = native._session_pch(run, ["mock"], compile_header, BytesIO())
            self.assertEqual(flags, ["-include-pch", str(pch)])
            return ()
        def close():
            self.unpublished()
            self.assertTrue(all(p.is_file() for p in files))
            self.host.closed = True
        self.compile.side_effect = build
        self.host.close.side_effect = close
        client.main(["--fast", "--lean", *self.args])
        self.assertTrue((self.out/"verified.json").is_file())
        self.assertFalse(any(p.exists() for p in files))

    def test_legacy_and_lean_only_keep_original_plugin(self):
        for flags in ([], ["--lean"]):
            self.out = self.base/("lean" if flags else "default")
            client.main([*flags, *self.args[:-2], str(self.out), "--execute"])
            self.assertNotIn("ZWSessionTask", (self.out/"plugin.cpp").read_text("utf8"))
        self.factory.assert_not_called()

    def test_existing_host_and_subdirectories(self):
        outer = Mock()
        def invoke():
            with native.foreground(outer), native.single_host(self.out):
                self.assertIs(native._session, outer)
            for folder in (self.out/"child", self.base/"other"):
                with native.single_host(folder):
                    self.assertIsNone(native._session)
        lean89.run(self.args[1:], invoke, fast=True)
        outer.close.assert_not_called()
        self.factory.assert_not_called()

    def test_shutdown_failure_not_retried(self):
        self.host.close.side_effect = RuntimeError("unconfirmed")
        with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
            client.main(["--fast", *self.args])
        self.execute.assert_called_once()
        self.unpublished()
        self.assertIsNone(native._lean.get())

    def test_failed_action_releases_controller(self):
        self.execute.side_effect = RuntimeError("task failed")
        with self.assertRaisesRegex(RuntimeError, "task failed"):
            client.main(["--fast", *self.args])
        self.execute.assert_called_once()
        self.host.close.assert_called_once()
        self.host.finish.assert_not_called()
        self.unpublished()

    def test_preview_compile_and_existing_out(self):
        for tail in ([], ["--compile"]):
            with self.assertRaisesRegex(ValueError, "--fast"):
                client.main(["--fast", *self.args[:-1], *tail])
        self.out.mkdir()
        with self.assertRaisesRegex(ValueError, "--fast"):
            client.main(["--fast", *self.args])
        self.compile.assert_not_called()
        self.factory.assert_not_called()

    def test_plain_model_job(self):
        def readback(run):
            for ext in (".Z3PRT", ".stp"):
                (run/"pack"/("BoxA"+ext)).write_bytes(b"synthetic")
            return [["make_start","0"], ["building","0","1"], ["step","0","100"],
                    ["feature","nominal","1","Box","0"],
                    ["solid","nominal","1","M","100","-5","-5","0","5","5","1"],
                    ["make_done","0"], ["end","0"]]
        self.execute.side_effect = readback
        client.main(["--fast", "--", "--do", "零件BoxA;材料M;底板10×10×1", "--step",
                     "--out", str(self.out), "--execute"])
        self.host.register.assert_called_once_with(self.out, "feature_batch", ())
        self.host.close.assert_called_once()
        self.assertTrue((self.out/"quick.json").is_file())

    def test_profile_final_only_can_use_single_host(self):
        self.compile.side_effect = RuntimeError("test host")
        with self.assertRaisesRegex(RuntimeError, "test host"):
            client.main(["--fast","--","--do","零件壳;轮廓厚8(0,0)(100,0)(100,60)(0,60)闭合",
                         "--then","板厚改为10","--final-only","--out",str(self.out),"--execute"])
        self.host.begin.assert_called_once_with(self.out/"history")
        self.host.close.assert_called_once()
        self.compile.assert_called_once()
        self.execute.assert_not_called()

    def test_disk_uses_same_host_without_retry(self):
        self.compile.side_effect = RuntimeError("offline")
        with self.assertRaisesRegex(RuntimeError, "offline"):
            client.main(["--fast", "--", "--parametric", "--out", str(self.out), "--execute"])
        self.host.begin.assert_called_once_with(self.out)
        self.host.close.assert_called_once()
        self.compile.assert_called_once()
        self.execute.assert_not_called()

    def test_field_readback_and_recovery_do_not_switch(self):
        spec = dict(name="BoxA", material="M", operations=[dict(kind="box", min=[0]*3, size=[10,10,1])])
        self.compile.side_effect = RuntimeError("stop before execution")
        for name, extra in [("fields",dict(fields=True)), ("checkpoint",dict(checkpoint_every=2)),
                            ("resume",dict(resume_from=self.base/"base"))]:
            dest = self.base/name
            with self.subTest(name=name), patch("resume84.Recovery") as recovery:
                recovery.return_value.macros.return_value = []
                with self.assertRaisesRegex(RuntimeError,"stop before execution"):
                    lean89.run(["--execute","--out",str(dest)],
                               lambda: model_job.build([spec], dest, True, **extra), fast=True)
                self.assertNotIn("ZWSessionTask", (dest/"plugin.cpp").read_text("utf8"))
        self.factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
