"""Exercise process isolation using synthetic handles, files and command acknowledgements."""
from contextlib import ExitStack
import ctypes as c
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import native
import runtime83


class Runtime83Tests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.run_dir = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.log = self.run_dir / "read.log"
        self.session = b"session\tZTfoo\t42\ttoken\r\n"
        self.begin = b"begin\tZTfoo\r\n"

    def test_session_binding(self):
        self.assertEqual(runtime83.session_status(self.log, "ZTfoo", 42, "token"), (False, False))
        for bad in (self.session.rstrip(), self.session.replace(b"token", b"tokenx"),
                    self.session.replace(b"42", b"412"), self.session + self.begin.replace(b"foo", b"food"),
                    b"junk\n" + self.session + self.begin):
            self.log.write_bytes(bad)
            self.assertEqual(runtime83.session_status(self.log, "ZTfoo", 42, "token"), (False, False))
        self.log.write_bytes(self.session)
        self.assertEqual(runtime83.session_status(self.log, "ZTfoo", 42, "token"), (True, False))
        self.log.write_bytes(self.session + self.begin + b"\xff" * 1000000)
        self.assertEqual(runtime83.session_status(self.log, "ZTfoo", 42, "token"), (True, True))

    def test_private_unicode_environment(self):
        run = self.run_dir / "中文 目录"
        with patch.dict(os.environ, {"TEMP": "parent", "ZW_NATIVE_JOB": "old", "ABC": "x=y"}, clear=True):
            values = runtime83.child_environment(run, "new")[:]
            self.assertTrue(values.endswith("\0\0"))
            fields = values[:-2].split("\0")
            self.assertEqual(fields, sorted(fields))
            self.assertIn("ZW_NATIVE_JOB=new", fields)
            self.assertIn(f"ZW_NATIVE_DIR={run}", fields)
            self.assertIn(f"TEMP={run/'temp'}", fields)
            self.assertIn("ABC=x=y", fields)
            self.assertEqual(os.environ["TEMP"], "parent")
            self.assertEqual(os.environ["ZW_NATIVE_JOB"], "old")

    def test_snapshot_errors_never_look_idle(self):
        kernel = Mock()
        kernel.CreateToolhelp32Snapshot.return_value = 7
        items = iter([("ZW3D.EXE", 42), ("zw3d.exe.backup", 99), ("zw3d.exe", 84)])
        def entry(handle, pointer):
            item = next(items, None)
            if item:
                pointer._obj.exe, pointer._obj.pid = item
            return bool(item)
        kernel.Process32FirstW.side_effect = kernel.Process32NextW.side_effect = entry
        with patch.object(c, "WinDLL", create=True, return_value=kernel), \
             patch.object(c, "WinError", create=True, side_effect=OSError), \
             patch.object(c, "get_last_error", create=True, return_value=18) as code:
            self.assertEqual(runtime83.process_ids(), {42, 84})
            items = iter([("other.exe", 9)])
            code.return_value = 5
            with self.assertRaises(OSError):
                runtime83.process_ids()
            with self.assertRaises(OSError):
                runtime83.process_ids()
            self.assertEqual(kernel.CloseHandle.call_count, 3)
            kernel.CreateToolhelp32Snapshot.return_value = c.c_void_p(-1).value
            with self.assertRaises(OSError):
                runtime83.process_ids()

    def test_phases(self):
        with patch("runtime83.time.perf_counter", side_effect=[0.0, 0.125, 1.0]):
            timer = runtime83.Phases()
            timer.mark("setup")
            timer.mark("zig")
        self.assertEqual(timer.summary(), "elapsed_ms setup=125 zig=875 total=1000")

    def fake_job(self, *, pids=(set(), {42}), ports=(set(), {42}, {42}, set()), mutex=0):
        """Intercept every Win32 boundary. No real desktop, CAD, process or listener."""
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.kernel = Mock()
        self.user = Mock()
        self.remote = Mock()
        self.kernel.CreateMutexW.return_value = 1
        self.user.CreateDesktopW.return_value = 2
        self.delays = []
        def wait(handle, ms):
            if handle.value == 1:
                return mutex
            self.delays.append(ms)
            return 0 if 300000 in self.delays else 258
        self.kernel.WaitForSingleObject.side_effect = wait
        def create(exe, cmd, process, thread, inherit, flags, env, cwd, startup, pi):
            self.assertEqual(flags, 0x400)
            self.assertIn("\0ZW_NATIVE_JOB=token\0", env[:])
            self.assertEqual(startup._obj.desktop, "ZTfoo")
            self.assertEqual(startup._obj.show, 0)
            pi._obj.hp, pi._obj.ht, pi._obj.pid = 3, 4, 42
            self.log.write_bytes(self.session)
            return 1
        self.kernel.CreateProcessW.side_effect = create
        def image(handle, flags, exe, length):
            exe.value = str(self.run_dir / "zw3d.exe")
            return 1
        self.kernel.QueryFullProcessImageNameW.side_effect = image
        def dispatch(*args):
            self.log.write_bytes(self.session + self.begin + b"end\t0\r\n")
            return 0
        self.remote.ZW3dMacro.side_effect = dispatch
        stack.enter_context(patch.dict(os.environ, {"APPDATA": str(self.run_dir), "ZW3D_QUEUE_SECONDS": "2"}))
        stack.enter_context(patch.object(c, "WinDLL", create=True, side_effect=[self.kernel, self.user]))
        stack.enter_context(patch.object(c, "CDLL", return_value=self.remote))
        stack.enter_context(patch.object(os, "add_dll_directory", create=True))
        stack.enter_context(patch("native.process_ids", side_effect=pids))
        stack.enter_context(patch("native.listeners", side_effect=ports))
        stack.enter_context(patch("native.time.sleep", side_effect=AssertionError("unexpected retry")))
        self.dll = self.run_dir / "ZTfoo.dll"
        self.dll.write_bytes(b"offline fixture")
        self.slot = self.run_dir / "ZWSOFT/ZW3D/ZW3D 2026/custom/apilibs" / self.dll.name
        self.slot.parent.mkdir(parents=True)
        return lambda: native.execute(self.run_dir, self.run_dir, "ZTfoo", "token", self.dll, native.digest(self.dll))

    def test_foreign_session(self):
        run = self.fake_job(pids=[{7}])
        with self.assertRaisesRegex(RuntimeError, "already in use"):
            run()
        self.user.CreateDesktopW.assert_not_called()
        self.kernel.CreateProcessW.assert_not_called()
        self.kernel.ReleaseMutex.assert_called_once()

    def test_foreign_port(self):
        run = self.fake_job(ports=[{9}])
        with self.assertRaisesRegex(RuntimeError, "already in use"):
            run()
        self.kernel.CreateProcessW.assert_not_called()
        self.remote.ZW3dMacro.assert_not_called()

    def test_mutex_busy(self):
        run = self.fake_job(mutex=258)
        with self.assertRaisesRegex(RuntimeError, "owns the lock"):
            run()
        self.kernel.CreateProcessW.assert_not_called()
        self.kernel.ReleaseMutex.assert_not_called()

    def test_port_changes_after_start(self):
        run = self.fake_job(ports=[set(), {42}, {42, 99}])
        with self.assertRaisesRegex(RuntimeError, "no command sent"):
            run()
        self.remote.ZW3dMacro.assert_not_called()
        self.kernel.TerminateProcess.assert_not_called()
        self.assertTrue(self.dll.is_file())
        self.assertFalse(self.slot.exists())

    def test_new_user_process_before_dispatch(self):
        run = self.fake_job(pids=[set(), {42, 99}])
        with self.assertRaisesRegex(RuntimeError, "no command sent"):
            run()
        self.remote.ZW3dMacro.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "native log uses Windows mbcs")
    def test_invalid_end_never_retried(self):
        run = self.fake_job()
        def failed(*args):
            self.log.write_bytes(self.session + self.begin + b"end\t1\r\n")
            return 0
        self.remote.ZW3dMacro.side_effect = failed
        with self.assertRaisesRegex(RuntimeError, "SDK action incomplete"):
            run()
        self.remote.ZW3dMacro.assert_called_once()
        self.assertTrue(self.dll.is_file())
        self.assertFalse(self.slot.exists())

    @unittest.skipUnless(os.name == "nt", "native log uses Windows mbcs")
    def test_single_dispatch_and_guard_order(self):
        run = self.fake_job()
        self.assertEqual(run()[-1], ["end", "0"])
        self.remote.ZW3dMacro.assert_called_once()
        self.assertIn(6000, self.delays)
        self.assertTrue(self.dll.is_file())
        self.assertFalse(self.slot.exists())
        events = [r[20:] for r in (self.run_dir / "guard.log").read_text("utf8").splitlines()]
        self.assertTrue(events[0].startswith("started 42 ZTfoo "))
        self.assertEqual(events[1], "temporary plugin returned True")
        self.assertTrue(events[2].startswith("queue_seconds "))
        self.assertTrue(events[-2].startswith("elapsed_ms "))
        self.assertEqual(events[-1], "exit confirmed 42")


if __name__ == "__main__":
    unittest.main()
