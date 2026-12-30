"""Hermetic first-run checks. No compiler, CAD, desktop or user profile required."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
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
    import client
    import client_config
    import doctor
    import native
    import quick
finally:
    sys.path.pop(0)


class FirstRun(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.user = root / "模拟 用户"
        self.project = root / "项目"
        self.project.mkdir()
        (self.project / ".git").mkdir()
        self.sdk = root / "中望 3D"
        for name in ("zw3d.exe", "ZW3D.lib", "ZW3D_Remote.dll", "api/inc/VxApi.h"):
            f = self.sdk / name
            f.parent.mkdir(exist_ok=True, parents=True)
            f.write_bytes(b"offline fixture")
        self.zig = root / "工具 目录" / "zig.exe"
        self.zig.parent.mkdir()
        self.zig.write_bytes(b"fixture only, never run")
        self.config = self.user / ".zw3d-native-modeling" / "local-tools.json"
        self.flags = ["--setup", "--zw3d-home", str(self.sdk), "--zig", str(self.zig)]
        self.enterContext(patch.object(Path, "home", return_value=self.user))
        self.enterContext(patch.object(Path, "cwd", return_value=self.project))
        self.enterContext(patch.dict(os.environ, {"PATH": str(self.project)}, clear=True))
        self.enterContext(patch.object(sys, "platform", "win32"))
        for name in ("native.build", "native.execute", "subprocess.Popen", "shutil.which"):
            self.enterContext(patch(name, side_effect=AssertionError(name)))
        self.enterContext(patch.object(doctor.runtime, "candidates", return_value={}))

    def report(self, *args, host="workbuddy", status=0, command=client.main):
        prefix = ["--host", host] if command is client.main else []
        with redirect_stdout(StringIO()) as output:
            actual = command([*prefix, *map(str, args), "--json"])
        self.assertEqual(actual, status, output.getvalue())
        return json.loads(output.getvalue())

    def test_welcome_uses_only_the_local_offline_sample(self):
        other = self.user / ".dsh" / "skills" / client.NAME
        other.mkdir(parents=True)
        (other / "SKILL.md").write_text("# Demo V1.2\n", encoding="utf8")
        (other / "client.py").write_text("raise AssertionError", encoding="utf8")
        with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]), \
             patch.object(client_config, "select", side_effect=AssertionError), \
             patch.object(client_config, "suggestions", side_effect=AssertionError), \
             redirect_stdout(StringIO()) as buf:
            self.assertEqual(client.main(["--host", "workbuddy", "--welcome"]), 0)
        for token in (str(client.HERE / "client.py"), sys.executable, "codex 未发现", "workbuddy 未发现",
                      "dsh V1.2", "claude 未发现", "cursor 未发现", str(other),
                      "未启动中望", "中心Ø34", "Ø120×16", "8×Ø8", "--check"):
            self.assertIn(token, buf.getvalue())
        self.assertFalse(self.config.exists())

    def test_welcome_reports_incomplete_sdk_without_running_candidates(self):
        entry = self.sdk / "api/inc/VxApi.h"
        with patch.object(sys,"path",[str(ROOT / "scripts"),*sys.path]), \
             patch.object(client_config,"_fixed_roots",return_value=[]), \
             patch.dict(os.environ,{"ZW3D_HOME":str(self.sdk),"ZW3D_ZIG":str(self.zig)}):
            incomplete = entry.with_name("unused.h")
            entry.rename(incomplete)
            self.assertNotIn("partial",client_config.suggestions())
            with redirect_stdout(StringIO()) as buf:
                self.assertEqual(client.main(["--welcome","--require","native"]),2)
            text = buf.getvalue()
            for token in ("中心Ø34","已找到中望",str(self.sdk),"VxApi.h","Zig 候选",str(self.zig)):
                self.assertIn(token,text)
            self.assertIn("补齐同版 SDK",text)
            self.assertNotIn("--setup",text)
            self.assertNotIn("--zw3d-home",text)
            incomplete.rename(entry)
            with redirect_stdout(StringIO()) as buf:
                self.assertEqual(client.main(["--welcome","--require","native"]),0)
            self.assertIn("已定位中望",buf.getvalue())
            self.assertNotIn("中望候选",buf.getvalue())
            self.assertFalse(self.config.exists())

    def _native_hint(self, homes, zigs):
        hints = dict(home=list(map(str,homes)),zig=list(map(str,zigs)),partial={})
        with patch.object(client_config,"suggestions",return_value=hints),redirect_stdout(StringIO()) as buf:
            self.assertEqual(client.first_native("workbuddy"),2)
        return buf.getvalue()

    def test_native_hint_quotes_one_unbound_pair_and_does_not_run_it(self):
        home = self.sdk.parent / "张's $() & 中望"
        self.sdk.rename(home)
        zig = self.zig.with_name("Dev's $HOME")/"zig.exe"
        zig.parent.mkdir()
        self.zig.rename(zig)
        with patch.object(client_config,"validated",side_effect=AssertionError):
            text = self._native_hint([home],[zig])
        h,z = (str(p).replace("'","''") for p in (home,zig))
        self.assertEqual(text.splitlines()[-1],
                         f"& $Py -I -B -X utf8 $entry --zw3d-home '{h}' --zig '{z}' --check")
        self.assertNotIn("--apply",text)
        self.assertNotIn("--execute",text)
        self.assertFalse(self.config.exists())
        self.assertEqual(self.report("--check","--zw3d-home",home,"--zig",zig)["tools"]["source"],
                         "arguments")

    def test_native_hint_refuses_ambiguous_or_unsafe_paths_and_incomplete_zig(self):
        for homes,zigs in (([],[self.zig]),([self.sdk],[]),([self.sdk,self.project],[self.zig]),
                           ([self.sdk],[self.zig,self.project/"zig.exe"]),
                           ([self.sdk/"x’ $(test) ‘"],[self.zig])):
            text = self._native_hint(homes,zigs)
            self.assertNotIn("& $Py",text)
            self.assertNotIn("--setup",text)
        portable = self.project/"zig-0.13.0"/"zig.exe"
        portable.parent.mkdir()
        portable.write_bytes(b"test")
        text = self._native_hint([self.sdk],[portable])
        self.assertIn("lib",text)
        self.assertNotIn("& $Py",text)

    def test_native_hint_does_not_bypass_a_broken_binding(self):
        with patch.dict(os.environ,{"ZW3D_HOME":str(self.sdk)}):
            text = self._native_hint([self.sdk],[self.zig])
            self.assertNotIn("& $Py",text)
            self.assertIn("--check",text)
        self.report(*self.flags,"--apply")
        before = self.config.read_bytes()
        self.zig.write_bytes(b"unverified replacement")
        text = self._native_hint([self.sdk],[self.zig])
        self.assertNotIn("& $Py",text)
        self.assertNotIn("--setup",text)
        self.assertNotIn(str(self.config),text)
        self.assertIn("未切换",text)
        self.assertEqual(before,self.config.read_bytes())

    def test_welcome_rejects_other_commands_and_wrong_python(self):
        with patch.object(quick, "main", side_effect=AssertionError), redirect_stderr(StringIO()):
            for extra in (["--setup"], ["--check"], ["--json"], ["--config", "x"],
                          ["--apply"], ["--", "--do", "板件", "--execute"]):
                with self.assertRaises(SystemExit) as exc:
                    client.main(["--welcome", *extra])
                self.assertEqual(exc.exception.code, 2)
            with patch.object(sys, "maxsize", 2**31-1), redirect_stdout(StringIO()) as buf:
                self.assertEqual(client.main(["--welcome"]), 2)
            self.assertIn("64 位 Python 3.11+", buf.getvalue())
        self.assertFalse(self.config.exists())

    def test_setup_and_check_report_all_missing_files_together(self):
        incomplete = self.project / "中望 2026"
        incomplete.mkdir()
        (incomplete / "zw3d.exe").write_bytes(b"fixture")
        pair = ["--zw3d-home", incomplete, "--zig", self.project / "zig.exe"]
        with patch.object(hashlib, "file_digest", side_effect=AssertionError):
            for mode in ("--setup", "--check"):
                message = " ".join(self.report(mode, *pair, status=2)["missing"])
                for name in ("ZW3D.lib", "ZW3D_Remote.dll", "api/inc/VxApi.h", "zig.exe"):
                    self.assertIn(name, message)
                self.assertNotIn("zw3d.exe", message)
            self.report("--check", *pair[:3], self.zig, status=2)
        self.assertFalse(self.config.exists())

    def test_trial_pair_is_one_call_only_for_all_clients(self):
        pair = self.flags[1:]
        command = ["--do", "新建原生止口盘", "--execute"]
        before = dict(os.environ)
        def build(argv):
            self.assertEqual(argv, command)
            self.assertEqual(native.resolve_tools(), (self.sdk, self.zig))
            with client_config.tools(ROOT) as nested:
                self.assertEqual(nested["source"], "arguments")
                self.assertEqual(nested["zig_sha256"], hashlib.sha256(self.zig.read_bytes()).hexdigest())
                self.assertEqual(os.environ["ZW3D_ZIG"], str(self.zig))
            return 0
        for host in client.HOSTS:
            info = self.report(*pair, "--check", host=host)
            self.assertTrue(info["located"])
            self.assertEqual(info["tools"]["source"], "arguments")
            self.assertIsNone(info["tools"]["config"])
            with patch.object(quick, "main", side_effect=build):
                self.assertEqual(client.main(["--host", host, *pair, "--", *command]), 0)
            self.assertEqual(dict(os.environ), before)
        with patch.object(quick, "main", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                client.main([*pair, "--", *command])
        self.assertEqual(dict(os.environ), before)
        self.assertRaisesRegex(ValueError, "--setup", native.resolve_tools)
        self.assertFalse(self.user.exists())

    def test_trial_pair_never_overrides_or_weakens_existing_pins(self):
        pair = self.flags[1:]
        alt = self.project / "zig.exe"
        alt.write_bytes(b"other fixture")
        other = [*pair[:-1], str(alt)]
        self.report(*self.flags, "--apply")
        original = self.config.read_bytes()
        self.assertEqual(self.report("--check", *pair)["tools"]["source"], "user")
        with patch.object(quick, "main", side_effect=AssertionError("must not dispatch")):
            with self.assertRaisesRegex(ValueError, "冲突"):
                client.main([*other, "--", "--do", "x", "--execute"])
            with patch.dict(os.environ, {"ZW3D_ZIG": str(alt)}):
                self.assertIn("冲突", " ".join(self.report("--check", *pair, status=2)["missing"]))
            self.zig.write_bytes(b"changed")
            for flags in (pair, other):
                self.assertIn("SHA-256", " ".join(self.report(*flags, "--check", status=2)["missing"]))
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    client.main([*flags, "--", "--do", "x", "--execute"])
            self.assertEqual(self.config.read_bytes(), original)

    def test_trial_invalid_options_and_env_stop_before_dispatch(self):
        pair = self.flags[1:]
        with patch.object(quick, "main", side_effect=AssertionError("must not dispatch")):
            for args in (pair[:2], pair[2:], [*pair, "--config",str(self.config)],
                         [*pair, "--apply"], [*pair, "--zig=" + str(self.zig)],
                         [*pair, "--zw3d-home", str(self.sdk)], ["--", "--do", "x", *pair]):
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as err:
                    client.main([*args, "--", "--do", "x", "--execute"])
                self.assertEqual(err.exception.code, 2)
            for zig in ("zig.exe", str(self.project/".."/"zig.exe"), str(self.project/"missing.exe")):
                self.assertRaises(ValueError, client.main, [*pair[:-1], zig, "--", "--do", "x", "--execute"])
            with patch.dict(os.environ, {"ZW3D_HOME": str(self.sdk)}):
                self.assertIn("ZW3D_ZIG", " ".join(self.report("--check", *pair, status=2)["missing"]))
            with patch.dict(os.environ, {"ZW3D_HOME": str(self.sdk), "ZW3D_ZIG": str(self.zig)}):
                self.assertEqual(self.report("--check", *pair)["tools"]["source"], "environment")
        self.assertFalse(self.user.exists())

    def test_portable_zig_lib_advisory_only(self):
        portable = self.project/"zig-windows-x86_64-0.13.0"/"zig.exe"
        portable.parent.mkdir()
        portable.write_bytes(b"unexecuted")
        flags = [*self.flags[1:-1], str(portable)]
        self.assertNotIn("lib", " ".join(self.report("--check", *self.flags[1:])["fixes"]))
        for mode in ("--setup", "--check"):
            data = self.report(mode, *flags)
            self.assertTrue(data["located"])
            self.assertIn("lib", " ".join(data["fixes"]))
        (portable.parent/"lib").mkdir()
        self.assertNotIn("lib", " ".join(self.report("--check", *flags)["fixes"]))
        self.assertFalse(self.user.exists())

    def test_preview_and_apply_share_one_pin_across_hosts(self):
        preview = self.report(*self.flags)
        self.assertFalse(preview["applied"])
        self.assertFalse(self.user.exists())
        self.assertEqual(Path(preview["config"]), self.config)
        self.assertTrue(self.report(*self.flags, "--apply")["applied"])
        original = self.config.read_bytes()
        self.assertEqual(json.loads(original), {
            "home": str(self.sdk), "zig": str(self.zig),
            "zig_sha256": hashlib.sha256(self.zig.read_bytes()).hexdigest()})
        self.report(*self.flags, "--apply", status=2)
        self.assertEqual(self.config.read_bytes(), original)
        for host in client.HOSTS:
            info = self.report("--check", host=host)
            self.assertTrue(info["located"])
            self.assertEqual(info["tools"]["source"], "user")
            self.assertEqual(Path(info["entry"]), ROOT / "scripts/client.py")
            self.assertEqual(info["version"], doctor.entry_version(ROOT))
        data = self.report("--require", "native", command=doctor.main)
        self.assertEqual(set(data["hosts"]), {"."+h for h in client.HOSTS})
        self.assertEqual(data["native_paths"]["ZW3D_ZIG"], str(self.zig))
        self.assertNotIn("ZW3D_ZIG", os.environ)
        self.assertNotIn("ZW3D_HOME", os.environ)

    def test_native_direct_uses_shared_config_and_stops_on_invalid_pins(self):
        (self.project / "zig.exe").write_bytes(b"not trusted")
        with self.assertRaisesRegex(ValueError, "--setup"):
            native.resolve_tools()
        # A portable checkout cannot opt in to a project-local tools file.
        (self.project / "local-tools.json").write_text("{}", encoding="utf-8")
        with patch.object(native, "__file__", str(self.project / "scripts/native.py")):
            with self.assertRaisesRegex(ValueError, "--setup"):
                native.resolve_tools()
        self.report(*self.flags, "--apply")
        os.environ.update(ZW3D_HOME="relative", ZW3D_ZIG="zig.exe")
        self.assertEqual(native.resolve_tools(), (self.sdk, self.zig))
        self.zig.write_bytes(b"modified after selection")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            native.resolve_tools()

    def test_native_direct_preserves_environment_pair_and_install_pin(self):
        os.environ["ZW3D_HOME"] = str(self.sdk)
        with self.assertRaisesRegex(ValueError, "ZW3D_ZIG"):
            native.resolve_tools()
        os.environ["ZW3D_ZIG"] = str(self.zig)
        self.assertEqual(native.resolve_tools(), (self.sdk, self.zig))
        del os.environ["ZW3D_ZIG"], os.environ["ZW3D_HOME"]
        old = self.user / ".workbuddy/skills/zw3d-native-modeling"
        old.mkdir(parents=True)
        (old / "local-tools.json").write_text(
            json.dumps(client_config.validated(self.sdk, self.zig)), encoding="utf-8")
        with patch.object(native, "__file__", str(old / "scripts/native.py")):
            self.assertEqual(native.resolve_tools(), (self.sdk, self.zig))
        with self.assertRaisesRegex(ValueError, "--setup"):
            native.resolve_tools()

    def test_explicit_choice_wins_inside_doctor_and_nested_dispatch(self):
        self.report(*self.flags, "--apply")
        other = self.project / "trusted" / "zig.exe"
        other.parent.mkdir()
        other.write_bytes(b"second fixture only")
        config = self.user / "other.json"
        self.report("--setup", "--apply", "--zw3d-home", self.sdk, "--zig", other,
                    "--config", config)
        result = self.report("--require", "native", "--config", config, command=doctor.main)
        self.assertEqual(Path(result["native_paths"]["ZW3D_ZIG"]), other)
        with client_config.tools(ROOT, config):
            self.assertEqual(native.resolve_tools(), (self.sdk, other))
            with client_config.tools(ROOT):
                self.assertEqual(native.resolve_tools(), (self.sdk, other))
        self.assertEqual(native.resolve_tools(), (self.sdk, self.zig))
        self.assertNotIn("ZW3D_ZIG", os.environ)

    def test_read_only_hints_never_become_configuration(self):
        fake = self.project / "fixed"
        compiler = fake / "Tools/zig-0.13.0/zig.exe" if os.name == "nt" else fake / "tools/zig-0.13.0/zig.exe"
        compiler.parent.mkdir(parents=True)
        compiler.write_bytes(b"candidate only")
        ignored = fake / "Downloads/private/zig.exe"
        ignored.parent.mkdir(parents=True)
        ignored.write_bytes(b"never scan")
        sdk = fake / "Program Files/ZWSOFT/ZW3D 2026"
        for name in client_config.SDK:
            target = sdk / name
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(b"candidate only")
        with patch.object(client_config, "_fixed_roots", return_value=[fake]):
            result = self.report("--setup")
        self.assertFalse(result["applied"])
        self.assertEqual(list(map(Path, result["candidates"]["zig"])), [compiler])
        self.assertEqual(list(map(Path, result["candidates"]["home"])), [sdk])
        self.assertFalse(self.config.exists())
        with self.assertRaisesRegex(ValueError, "--setup"):
            native.resolve_tools()

    def test_no_project_or_path_fallback(self):
        (self.project / "zig.exe").write_bytes(b"do not run")
        local = self.project / "local-tools.json"
        local.write_text(json.dumps(dict(home=str(self.sdk), zig=str(self.zig),
                          zig_sha256=hashlib.sha256(self.zig.read_bytes()).hexdigest())), encoding="utf-8")
        with patch.object(native, "resolve_tools", side_effect=AssertionError):
            info = self.report("--check", status=2)
            self.assertIn("--setup", " ".join(info["fixes"]))
            self.assertFalse(self.report("--require", "native", command=doctor.main,
                                         status=2)["checks"]["native"])
            with self.assertRaises(ValueError):
                client_config.select(self.project)
            os.environ["ZW3D_HOME"] = str(self.sdk)
            self.report("--check", status=2)
            os.environ["ZW3D_ZIG"] = "zig.exe"
            self.report("--check", status=2)
            self.assertTrue(self.report("--check", "--require", "offline")["located"])

    def test_explicit_pin_precedence_and_restoration_even_on_failure(self):
        alt = self.user / "另一组工具.json"
        self.report(*self.flags, "--config", alt, "--apply")
        self.assertFalse(self.config.exists())
        os.environ.update(ZW3D_ZIG="bogus", ZW3D_HOME="missing")
        before = dict(os.environ)
        info = self.report("--check", "--config", alt)
        self.assertEqual(info["tools"]["source"], "explicit")
        self.assertEqual(set(info["tools"]["ignored_env"]), {"ZW3D_HOME", "ZW3D_ZIG"})
        self.assertTrue(self.report("--require", "native", "--config", alt,
                                    command=doctor.main)["located"])
        command = ["--say", "轴套", "--execute"]
        def stop(argv):
            self.assertEqual(argv, command)
            self.assertEqual(native.resolve_tools(), (self.sdk, self.zig))
            raise RuntimeError("stop before build")
        with patch.object(quick, "main", side_effect=stop):
            with self.assertRaisesRegex(RuntimeError, "stop before build"):
                client.main(["--host", "dsh", "--config", str(alt), "--", *command])
        self.assertEqual(dict(os.environ), before)
        self.report("--check", status=2)
        self.assertFalse(self.config.exists())

    def test_invalid_pin_fails_closed_even_with_complete_environment(self):
        self.report(*self.flags, "--apply")
        os.environ.update(ZW3D_HOME=str(self.sdk), ZW3D_ZIG=str(self.zig))
        self.zig.write_bytes(b"changed")
        with patch.object(native, "resolve_tools", side_effect=AssertionError):
            self.assertIn("SHA-256", " ".join(self.report("--check", status=2)["missing"]))
            self.report("--require", "native", command=doctor.main, status=2)
            for content in ('{}', '{"zig":"a","zig":"b"}', '[]', 'x' * 16385):
                self.config.write_text(content, encoding="utf-8")
                self.report("--check", status=2)
            self.assertTrue(self.report("--check", "--require", "offline")["located"])

    def test_execution_requires_a_trusted_pair_before_dispatch(self):
        with patch.object(quick, "main", side_effect=AssertionError("must not dispatch")):
            for option in ("--execute", "--compile"):
                with self.assertRaises(ValueError):
                    client.main(["--", "--say", "轴套", option])
            for option in ("--exec", "--execute=true", "--comp"):
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                    client.main(["--", "--say", "轴套", option])
                self.assertEqual(error.exception.code, 2)

    def test_environment_and_legacy_compatibility(self):
        old = self.user / ".workbuddy/skills/zw3d-native-modeling"
        old.mkdir(parents=True)
        record = dict(home=str(self.sdk), zig=str(self.zig),
                      zig_sha256=hashlib.sha256(self.zig.read_bytes()).hexdigest())
        (old / "local-tools.json").write_text(json.dumps(record), encoding="utf-8-sig")
        self.assertEqual(client_config.select(old)["source"], "legacy")
        self.report("--check", status=2)
        os.environ.update(ZW3D_HOME=str(self.sdk), ZW3D_ZIG=str(self.zig))
        self.assertEqual(self.report("--check")["tools"]["source"], "environment")
        self.assertEqual(client_config.select(old)["source"], "environment")
        self.assertEqual(self.report("--require", "native", "--zw3d-home", self.sdk, "--zig",
                                     self.zig, command=doctor.main)["tools"]["source"], "arguments")
        self.assertFalse(self.config.exists())

    def test_no_implicit_write_or_unsafe_target(self):
        for path in ("relative.json", ROOT / "local-tools.json", self.user / "bad.txt",
                     self.user / ".." / "bad.json"):
            self.report(*self.flags, "--config", path, status=2)
        for flags in (["--apply"], ["--check", "--apply"], [*self.flags, "--", "--execute"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                client.main(flags)
            self.assertEqual(error.exception.code, 2)
        (self.sdk / "ZW3D.lib").unlink()
        info = self.report(*self.flags, "--apply", status=2)
        self.assertIn("ZW3D.lib", " ".join(info["missing"]))
        self.assertFalse(self.user.exists())

    def test_conflict_is_diagnosed_without_loading_other_installation(self):
        for host in client.HOSTS:
            with self.subTest(host=host):
                skill = Path("."+host)/"skills"/client.NAME
                other = self.project/skill
                other.mkdir(parents=True)
                (other/"SKILL.md").write_text("# Old V1.0\n", encoding="utf-8")
                (other/"client.py").write_text("raise AssertionError", encoding="utf-8")
                current = self.user/skill
                (current/"scripts").mkdir(parents=True)
                (current/"SKILL.md").write_text("# Current V2.0\n", encoding="utf-8")
                (current/"scripts/quick.py").touch()
                with patch.object(client, "HERE", current/"scripts"):
                    info = self.report("--check", "--require", "offline", host="auto")
                self.assertEqual(info["host"], host)
                self.assertEqual(info["installed"][host], "V2.0")
                self.assertIn("project-"+host, info["mismatch"])
                self.assertEqual(info["installed"]["project-"+host], "V1.0")
                self.assertTrue(info["fixes"])


if __name__ == "__main__":
    unittest.main()
