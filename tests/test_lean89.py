"""Only generated, isolated scratch data. No compiler, CAD or user configuration."""
from contextlib import redirect_stderr
from io import BytesIO, StringIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
try:
    import client
    import native
    import lean89
finally:
    sys.path.pop(0)


@unittest.skipUnless(os.name == "nt","Windows file identity and disposition")
class LeanTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch("subprocess.Popen",side_effect=AssertionError))
        self.out = self.base/"new"
        self.cmd = ["--","--live","--out",str(self.out),"--execute","--","--do","测试"]

    def exercise(self, mode):
        root = self.out/mode
        run = root/"r01"/"_replay"/"b"
        owner = SimpleNamespace(closed=False,failed=False,pending=None,close_error=None)
        pch = run/"temp"/"sdk.pch"
        guard = run/"zig-local"/"o"/("f"*32)/"sdk.obj"
        payload = b"private mock header"
        obj = None
        def compile_header(args,private=None):
            nonlocal obj
            self.assertEqual(args[-1],str(pch))
            pch.write_bytes(payload)
            if mode=="default":
                self.assertIsNone(private)
                return 0
            self.assertIsNotNone(private)
            self.assertEqual(private.parent,pch.parent)
            obj = private/"o"/("c"*32)/"sdk.obj"
            obj.parent.mkdir(parents=True)
            obj.write_bytes(payload)
            if mode in ("extra","empty"):
                spare = private/"o"/("b"*32)
                spare.mkdir()
                if mode=="extra":
                    (spare/"sdk.obj").write_bytes(payload)
            if mode=="unrelated":
                obj.write_bytes(b"x"*len(payload))
            return 0

        def dispatch(*args,**kwargs):
            pch.parent.mkdir(parents=True)
            guard.parent.mkdir(parents=True)
            guard.write_bytes(payload)
            with native.foreground(owner):
                expected = ["-include-pch",str(pch)]
                self.assertEqual(native._session_pch(run,["compiler"],compile_header,BytesIO()), expected)
                self.assertEqual(native._session_pch(root/"r02",["compiler"],None,BytesIO()), expected)
            self.assertTrue(pch.exists())
            if mode!="default":
                self.assertTrue(obj.exists())
            if mode=="hardlink":
                os.link(pch,root/"another")
            if mode=="swapped":
                obj.rename(root/"backup")
                obj.write_bytes(payload)
            if mode=="locked":
                self.enterContext(obj.open("rb"))
            if mode=="changed":
                stamp = pch.stat()
                pch.write_bytes(b"x"*len(payload))
                os.utime(pch,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
            owner.closed = mode!="active"
            owner.failed = mode=="failed"
            if mode=="invalid":
                owner._sdk_pch = False
            if mode=="close_error":
                owner.close_error = "mock failure"
            if mode!="no_receipt":
                (root/"sequence86.json").write_bytes(b"{}")
            if mode=="exception":
                raise RuntimeError("stop")
            return int(mode=="nonzero")

        args = [str(root) if k==str(self.out) else k for k in self.cmd]
        with patch.object(client,"dispatch",side_effect=dispatch),redirect_stderr(StringIO()):
            if mode=="exception":
                self.assertRaisesRegex(RuntimeError,"stop",client.main,["--lean",*args])
            else:
                flags = [] if mode=="default" else ["--lean"]
                self.assertEqual(client.main([*flags,*args]),int(mode=="nonzero"))
        self.assertIsNone(native._lean.get())
        self.assertEqual(pch.exists(),mode not in ("ok","empty"))
        if obj:
            self.assertEqual(obj.exists(),mode not in ("ok","empty"))
        self.assertEqual(guard.read_bytes(),payload)
        self.assertTrue(pch.parent.is_dir())
        self.assertTrue((pch.parent/"sdk.h").is_file())

    def test_opt_in_preserves_reuse_and_ordinary_cache(self):
        self.exercise("default")
        self.exercise("ok")
        self.exercise("empty")

    def test_skip_changed_ambiguous_or_busy_files(self):
        for mode in ("extra","unrelated","hardlink","swapped","changed","locked"):
            with self.subTest(mode=mode):
                self.exercise(mode)

    def test_skip_incomplete_or_failed(self):
        for mode in ("nonzero","active","failed","close_error","invalid","no_receipt","exception"):
            with self.subTest(mode=mode):
                self.exercise(mode)

    def test_cannot_target_existing_directory_or_preview(self):
        self.out.mkdir()
        with patch.object(client,"dispatch",side_effect=AssertionError):
            self.assertRaises(ValueError,client.main,["--lean",*self.cmd])
            self.assertRaises(ValueError,client.main,["--lean","--","--index"])
            self.assertRaises(ValueError,client.main,["--lean","--","--out",str(self.base/"other"),"--compile"])
            with redirect_stderr(StringIO()):
                self.assertRaises(SystemExit,client.main,["--lean","--check"])
