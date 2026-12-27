"""No SDK, external binaries or optional dependencies are executed in these tests."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import sys
import unittest
from unittest.mock import patch

import doctor
import runtime_check as runtime


class RuntimeCheckTests(unittest.TestCase):
    def probe(self, *args):
        stream=StringIO()
        with redirect_stdout(stream):
            rc=doctor.main(["--json",*args])
        return rc,json.loads(stream.getvalue())

    def test_offline_does_not_inspect_other_tools(self):
        with patch.object(runtime,"located",side_effect=AssertionError), \
             patch.object(runtime,"candidates",side_effect=AssertionError), \
             patch.object(doctor,"_native",side_effect=AssertionError):
            rc,d=self.probe("--require","offline")
        self.assertEqual(rc,0)
        self.assertEqual(d["checks"],{"offline":True})

    def test_legacy_ocp_explicit_parent_without_import(self):
        with TemporaryDirectory() as d:
            dep=Path(d).resolve()
            (dep/"OCP").mkdir()
            (dep/"OCP/__init__.py").write_text("raise AssertionError('do not import')",encoding="ascii")
            with patch.object(runtime,"located",side_effect=AssertionError):
                rc,r=self.probe("--require","step","--ocp-dir",str(dep))
            self.assertEqual(rc,0)
            self.assertEqual(r["configuration"]["ocp_dir"],str(dep))
            (dep/"OCP/OCP.cp999-unavailable.pyd").touch()
            self.assertEqual(self.probe("--require","step","--ocp-dir",str(dep))[0],2)

    def test_step_unavailable_is_scoped(self):
        with patch.object(runtime,"located",return_value=False), \
             patch.object(runtime,"candidates",side_effect=AssertionError):
            rc,d=self.probe("--require","step")
        self.assertEqual(rc,2)
        self.assertEqual(d["checks"],{"offline":True,"step":False})
        with self.assertRaises(ValueError):
            runtime.explicit(Path("relative"),directory=True)

    def test_missing_native_does_not_block_drawing_inventory(self):
        with patch.object(doctor,"_native",side_effect=RuntimeError("no native")), \
             patch.object(runtime,"located",side_effect=lambda name:name=="pymupdf"), \
             patch.object(runtime,"candidates",return_value={}):
            rc,d=self.probe("--require","pdf")
            rc2,d2=self.probe("--require","video")
        self.assertEqual(rc,0)
        self.assertFalse(d["checks"]["native"])
        self.assertFalse(d["checks"]["dxf"])
        self.assertEqual(rc2,2)
        self.assertFalse(d2["checks"]["video"])

    def test_dwg_requires_explicit_trusted_installation_before_creating_output(self):
        import client_config
        import drawing
        with TemporaryDirectory() as tmp, patch.dict(os.environ), \
             patch.dict(sys.modules, {"dwg_host":None}), \
             patch("subprocess.Popen", side_effect=AssertionError("offline test")):
            os.environ.pop("ZWCAD_HOME", None)
            home = Path(tmp).resolve()
            source, out = home/"mock.dwg", home/"output"
            source.write_bytes(b"test only")
            argv = ["drawing.py", "--cad", str(source), "--out", str(out), "--execute"]
            with patch.object(sys, "argv", argv), redirect_stderr(StringIO()) as stderr, \
                 self.assertRaises(SystemExit) as error:
                drawing.main()
            self.assertEqual(error.exception.code, 2)
            self.assertIn("ZWCAD_HOME", stderr.getvalue())
            self.assertFalse(out.exists())
            for value in ("relative", home/".." /"tools", "//remote/share"):
                with self.assertRaises(ValueError):
                    client_config.zwcad_install(value)
            with self.assertRaisesRegex(ValueError, "ZWCAD.exe"):
                client_config.zwcad_install(home)
            (home/"ZWCAD.exe").write_bytes(b"not a Windows executable")
            with self.assertRaisesRegex(ValueError, "Windows"):
                client_config.zwcad_install(home)

    def test_dwg_checks_both_programs_and_keeps_one_shot_override_local(self):
        import client_config
        with TemporaryDirectory() as tmp, patch.dict(os.environ), \
             patch.object(sys,"platform","win32"), \
             patch.object(doctor, "_selection", side_effect=ValueError("no SDK needed")), \
             patch.object(runtime, "located", return_value=True), \
             patch.object(runtime, "candidates", return_value={}), \
             patch("subprocess.Popen", side_effect=AssertionError("offline test")):
            home = Path(tmp).resolve()
            os.environ.pop("ZWCAD_HOME", None)
            rc, record = self.probe("--require", "dwg")
            self.assertEqual(rc, 2)
            self.assertIn("ZWCAD_HOME", record["errors"])
            self.assertIsNone(record["zwcad_path"])
            # Synthetic signatures only. No code, section data or executable content.
            stub = b"MZ" + bytes(58) + bytes([64, 0, 0, 0]) + b"PE" + bytes(20) + bytes([2, 0])
            (home/"ZWCAD.exe").write_bytes(stub)
            with self.assertRaisesRegex(ValueError, "ZwcadmStart.exe"):
                client_config.zwcad_install(home)
            launcher = home/"Zwcadm"/"ZwcadmStart.exe"
            launcher.parent.mkdir()
            launcher.write_bytes(stub[:-1] + bytes([32]))
            with self.assertRaisesRegex(ValueError, "Windows"):
                client_config.zwcad_install(home)
            launcher.write_bytes(stub)
            rc, record = self.probe("--require", "dwg", "--zwcad-home", str(home))
            self.assertEqual(rc, 0)
            self.assertEqual(Path(record["zwcad_path"]), launcher)
            self.assertNotIn("ZWCAD_HOME", os.environ)
            os.environ["ZWCAD_HOME"] = str(home)
            self.assertEqual(client_config.zwcad_install(), home)

    def test_tool_configuration_does_not_persist(self):
        prior=os.environ.get("ZW3D_ZIG")
        def fake():
            self.assertEqual(os.environ["ZW3D_ZIG"],"temporary")
            raise RuntimeError("invalid pin")
        with patch("native.resolve_tools",side_effect=fake):
            with self.assertRaisesRegex(RuntimeError,"invalid pin"):
                doctor._native({"ZW3D_ZIG":"temporary"})
        self.assertEqual(os.environ.get("ZW3D_ZIG"),prior)

    def test_candidates_skip_windows_alias_and_empty_executables(self):
        with TemporaryDirectory() as d:
            root=Path(d).resolve()
            stub=root/"WindowsApps/python.exe"
            stub.parent.mkdir()
            stub.write_bytes(b"alias")
            empty=root/"empty.exe"
            empty.touch()
            real=root/"python.exe"
            real.write_bytes(b"only a path fixture")
            self.assertEqual(runtime._files([stub,empty,real,real]),[str(real)])

    def test_wrapper_uses_selected_script_and_restores_process(self):
        argv=sys.argv
        dirs=list(sys.path)
        with TemporaryDirectory() as d:
            dep=Path(d).resolve()
            (dep/"OCP").mkdir()
            (dep/"OCP/__init__.py").touch()
            def fake(path,run_name):
                self.assertEqual(run_name,"__main__")
                self.assertEqual(Path(path),runtime.SCRIPTS/"step_study.py")
                self.assertEqual(sys.argv[1:],["reference.step","--no-axes"])
                self.assertEqual(sys.path[:2],[str(runtime.SCRIPTS),str(dep)])
                raise SystemExit(2)
            with patch.object(runtime.runpy,"run_path",side_effect=fake):
                with self.assertRaises(SystemExit) as e:
                    runtime.main(["--ocp-dir",str(dep),"step_study.py","reference.step","--no-axes"])
                self.assertEqual(e.exception.code,2)
        self.assertIs(sys.argv,argv)
        self.assertEqual(sys.path,dirs)

    def test_wrapper_does_not_run_missing_or_arbitrary_files(self):
        with TemporaryDirectory() as d, redirect_stderr(StringIO()), \
             patch.object(runtime,"SCRIPTS",Path(d).resolve()), \
             patch.object(runtime.runpy,"run_path",side_effect=AssertionError):
            self.assertEqual(runtime.main(["feature_probe.py"]),2)
            for name in ("zw3d.py","../custom.py","drawing.py"):
                with self.assertRaises(SystemExit):
                    runtime.main([name])


if __name__=="__main__":
    unittest.main()
