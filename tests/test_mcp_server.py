"""Exercise the real offline entry and a controlled, local substitute for native work."""
import hashlib
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT/"scripts"))
try:
    import mcp_server as m
finally:
    sys.path.pop(0)


def proof(job, ordinal):
    part = job/f"r{ordinal:02d}"
    folder = part/"pack"
    folder.mkdir(parents=True)
    files = {}
    for suffix in (".Z3PRT", ".stp"):
        leaf = folder/("试件"+suffix)
        leaf.write_bytes(str(ordinal).encode())
        files[leaf.name] = hashlib.sha256(leaf.read_bytes()).hexdigest()
    data = {"passed": True, "files_sha256": files}
    (part/"verified.json").write_text(json.dumps(data), encoding="utf-8")
    return part


class Child:
    def __init__(self, cmd, cwd, **opts):
        self.cmd = cmd
        self.job = cwd/cmd[cmd.index("--out")+1]
        self.stdin = StringIO()
        self.stdout = StringIO("R1 OK 首版\nR2 OK 第二版\n")
        self.returncode = None
        self.bad_exit = False
        self.final = proof(self.job, 1)

    def poll(self):
        return self.returncode

    def communicate(self):
        from flow86 import save_latest
        self.returncode = int(self.bad_exit)
        if not self.bad_exit:
            save_latest(self.job, self.final, live=True)
        return f"CLOSED close | {self.final}/pack\n", None


class Tools(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.path = patch.object(sys, "path", [str(_ROOT/"scripts"), *sys.path])
        self.enterContext(self.path)
        self.args = dict(instruction="试做一个止口盘", confirm=True)
        self.active = m.Bridge(root=self.folder, allow=True)

    def test_default_is_preview_only(self):
        tool = m.Bridge()
        self.assertEqual(set(tool.schemas), {"zw3d_check", "zw3d_preview"})
        args = dict(instruction="试做止口盘", then=["中心孔改为34", "盘厚加2，六孔改八孔，沉孔跟随"])
        result = tool.call("zw3d_preview", args)
        for token in ("Ø120×16", "中心Ø34", "8×Ø8"):
            self.assertIn(token, result)
        for name in ("zw3d_create", "zw3d_modify", "zw3d_export"):
            with self.assertRaises(ValueError):
                tool.call(name, self.args)
        with self.assertRaises(ValueError):
            tool.call("zw3d_preview", dict(args, edit=True))
        self.assertFalse(list(self.folder.iterdir()))

    def test_both_guards_and_strict_argument_types(self):
        for flags in (dict(root=self.folder), dict(allow=True), dict(allow=True, root=_ROOT),
                      dict(allow=True, root=self.folder/".."), dict(allow=True, root=".")):
            with self.assertRaises(ValueError):
                m.Bridge(**flags)
        with patch.object(m.subprocess, "Popen") as start:
            for bad in (False, 1, "true", None):
                with self.assertRaises(ValueError):
                    self.active.call("zw3d_create", dict(self.args, confirm=bad))
            for bad in (":q", "：apply", "退出", "结束", "查结构", "-h", "a\n:q", "图 --out A", "图－－execute", [], "x"*513):
                with self.assertRaises(ValueError):
                    self.active.call("zw3d_create", dict(self.args, instruction=bad))
            for extra in (dict(then=[]), dict(then="改板厚"), dict(then=["-h"]), dict(then=["x"]*9), dict(edit=1)):
                with self.assertRaises(ValueError):
                    self.active.call("zw3d_preview", dict(instruction="止口盘", **extra))
            for extra in (dict(out="C:/temp"), dict(config="secret"), dict(edit=True), dict(host="codex")):
                with self.assertRaises(ValueError):
                    self.active.call("zw3d_create", dict(self.args, **extra))
            with self.assertRaises(ValueError):
                self.active.call("zw3d_modify", self.args)
            start.assert_not_called()

    def _create(self):
        start = self.enterContext(patch.object(m.subprocess, "Popen", side_effect=Child))
        self.active.call("zw3d_create", self.args)
        child = self.active.proc
        self.assertIn("--live", child.cmd)
        return child, start

    def test_multiple_edits_on_one_controller_and_verified_close(self):
        child, start = self._create()
        with self.assertRaises(ValueError):
            self.active.call("zw3d_create", self.args)
        child.final = proof(child.job, 2)
        self.active.call("zw3d_modify", dict(instruction="中心孔改为36", confirm=True))
        self.assertIn("r02/pack", self.active.call("zw3d_export", {}))
        self.assertEqual(child.stdin.getvalue(), "中心孔改为36\n:q\n")
        self.assertEqual(start.call_count, 1)
        self.assertIn(".stp", self.active.call("zw3d_export", {}))
        (child.final/"pack/试件.stp").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.active.call("zw3d_export", {})

    def test_export_needs_clean_shutdown(self):
        child, _ = self._create()
        child.bad_exit = True
        with self.assertRaises(ValueError):
            self.active.call("zw3d_export", {})
        self.assertIsNone(self.active.current)

    def test_failed_restart_retains_last_verified_part(self):
        child, start = self._create()
        previous = self.active.call("zw3d_export", {})
        def fail(*a, **kw):
            p = Child(*a, **kw)
            p.stdout = StringIO("R1 ERR 缺少参数\n")
            p.bad_exit = True
            return p
        start.side_effect = fail
        with self.assertRaises(ValueError):
            self.active.call("zw3d_modify", dict(instruction="修改", confirm=True))
        self.assertEqual(previous, self.active.call("zw3d_export", {}))
        self.assertEqual(child.final, self.active.current)
