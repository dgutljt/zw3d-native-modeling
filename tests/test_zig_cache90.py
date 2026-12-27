"""Only synthetic paths, with the Zig subprocess intercepted before launch."""
import ctypes
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
try:
    import client
    import client_config
    import native
    import quick
finally:
    sys.path.pop(0)


@unittest.skipUnless(os.name=="nt","Windows local volume checks")
class ExplicitCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.user = self.tmp/"用户"
        self.cache = self.tmp/"专用 缓存"
        self.cache.mkdir()
        self.out = self.tmp/"jobs"/"one"
        sdk = self.tmp/"sdk"
        self.zig = self.tmp/"compiler"/"zig.exe"
        for f in (self.zig,*(sdk/rel for rel in client_config.SDK)):
            f.parent.mkdir(exist_ok=True,parents=True)
            f.write_bytes(b"offline fixture")
        self.pair = ["--zw3d-home",str(sdk),"--zig",str(self.zig)]
        self.flags = ["--zig-cache",str(self.cache),*self.pair]
        self.cmd = ["--","--do","测试","--out",str(self.out),"--execute"]
        self.enterContext(patch.dict(os.environ,{},clear=True))
        self.enterContext(patch.object(Path,"home",return_value=self.user))
        self.enterContext(patch.object(Path,"cwd",return_value=self.tmp))
        for name in ("native.build","native.execute","subprocess.Popen"):
            self.enterContext(patch(name,side_effect=AssertionError(name)))

    def report(self,path):
        with redirect_stdout(StringIO()) as buf:
            rc = client.main(["--check",*self.pair,"--zig-cache",str(path),"--json"])
        result = json.loads(buf.getvalue())
        self.assertEqual(rc,0 if result["located"] else 2)
        return result

    def child_cache(self,run,host=False):
        run.mkdir(parents=True,exist_ok=True)
        fake = SimpleNamespace(c_size_t=ctypes.c_size_t,byref=ctypes.byref,
            windll=SimpleNamespace(kernel32=SimpleNamespace(GetProcessAffinityMask=lambda *a:0)))
        class Captured(Exception):
            pass
        with patch.object(native,"c",fake),patch.object(native.sp,"run",side_effect=Captured) as child:
            with self.assertRaises(Captured):
                native._compile(run,self.tmp,self.zig,"fixture","test",native.Phases(),host=host)
        env = child.call_args.kwargs["env"]
        self.assertEqual(Path(env["ZIG_LOCAL_CACHE_DIR"]),run/"zig-local")
        return Path(env["ZIG_GLOBAL_CACHE_DIR"])

    def test_lean_and_nested_tasks_share_only_explicit_child_environment(self):
        self.assertEqual(self.report(self.cache)["zig_cache"],str(self.cache))
        for host in client.HOSTS:
            def exercise(args):
                self.assertIsNotNone(native._lean.get())
                for leaf in ("r01/_replay/b","r01/_replay/b/_host","r01","r03"):
                    self.assertEqual(self.child_cache(self.out/host/leaf,leaf.endswith("_host")),self.cache)
                    self.assertNotIn("ZIG_GLOBAL_CACHE_DIR",os.environ)
                return 0
            with patch.object(quick,"main",side_effect=exercise):
                argv = ["--host",host,*self.flags,"--lean",*self.cmd[:-2],str(self.out/host),"--execute"]
                self.assertEqual(client.main(argv),0)
            self.assertIsNone(client_config.compiler_cache(self.out))
        self.assertEqual(self.child_cache(self.out/"ordinary"),self.out/".zw-zig-cache")
        self.assertEqual(self.child_cache(self.out/"ordinary"/"_host",True),self.out/".zw-zig-cache")
        self.assertFalse(self.user.exists())
        self.assertEqual(list(self.cache.iterdir()),[])

    def test_explicit_conflicts_and_exception_restoration(self):
        os.environ["ZIG_GLOBAL_CACHE_DIR"] = str(self.cache)
        with patch.object(quick,"main",side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError,"interrupted"):
                client.main([*self.flags,"--","--parametric","--compile","--out",str(self.out)])
        self.assertIsNone(client_config.compiler_cache(self.out))
        self.assertEqual(os.environ["ZIG_GLOBAL_CACHE_DIR"],str(self.cache))
        os.environ["ZIG_GLOBAL_CACHE_DIR"] = str(self.tmp/"other")
        with patch.object(quick,"main",side_effect=AssertionError):
            self.assertRaisesRegex(ValueError,"冲突",client.main,[*self.flags,*self.cmd])
            self.assertFalse(self.report(self.cache)["located"])
        self.assertFalse(self.out.exists())

    def test_no_unsafe_paths_or_redirected_parent(self):
        missing = self.tmp/"absent"
        for path in ("relative",self.tmp/".."/"bad",missing,self.zig,ROOT,ROOT/"assets",
                     str(self.cache)+":stream",r"\\server\share\zig"):
            with self.subTest(path=path):
                self.assertFalse(self.report(path)["located"])
        self.assertFalse(missing.exists())
        old = Path.lstat
        def redirected(p):
            if p==self.cache.parent:
                return SimpleNamespace(st_mode=old(p).st_mode,st_file_attributes=0x400)
            return old(p)
        with patch.object(Path,"lstat",redirected):
            self.assertRaisesRegex(ValueError,"重定向",client_config.cache_path,self.cache)
        with client_config.use_cache(ROOT,str(self.cache),[]):
            self.cache.rename(self.tmp/"first")
            self.cache.mkdir()
            self.assertRaisesRegex(ValueError,"已变化",client_config.compiler_cache,self.out)

    def test_reject_job_overlap_duplicates_and_offline_misuse(self):
        with patch.object(quick,"main",side_effect=AssertionError):
            for cmd in (["--out",str(self.cache)],["--out="+str(self.cache/"dest")],
                        ["--next",str(self.tmp)],["--on",str(self.cache/"input.stp")]):
                self.assertRaisesRegex(ValueError,"作业目录",client.main,
                                       [*self.flags,"--",*cmd,"--do","test","--execute"])
            for args in (["--setup"],["--","--index"],["--zig-cache="+str(self.cache),*self.cmd]):
                with redirect_stderr(StringIO()):
                    self.assertRaises(SystemExit,client.main,[*self.flags,*args])
        self.assertFalse(self.user.exists())
