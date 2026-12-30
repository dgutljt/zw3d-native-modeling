"""Installer tests. No real profile, live tools or network."""
from contextlib import redirect_stdout, redirect_stderr
import importlib.util
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

tool = Path(__file__).resolve().parents[1]/"tools"/"manage_skill.py"
spec = importlib.util.spec_from_file_location("manage_skill", tool)
manager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manager)


class ReleaseFingerprint(unittest.TestCase):
    def test_current_matches_reviewed_runtime(self):
        """Read only the reviewed runtime files. Do not accept or rewrite a new fingerprint."""
        root = tool.parents[1]
        names = manager.read(manager.MANIFEST).decode("utf-8-sig").splitlines()
        self.assertTrue(names)
        self.assertEqual(len(names), len({n.casefold() for n in names}))
        items = {}
        for name in names:
            self.assertRegex(name, r"^(?:LICENSE|SKILL\.md|agents/openai\.yaml|(?:scripts|assets|references)/[a-zA-Z0-9_-]+\.[a-z]+)\Z")
            items[name] = manager.digest(manager.read(root/name))
        self.assertEqual(manager.fingerprint(items), manager.CURRENT,
                         "Review the runtime changes and manifest before updating tools/manage_skill.py CURRENT.")


class ManageTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.root = Path(temp).resolve()
        self.home = self.root/"模拟 用户"
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.source = self.root/"解压"/manager.NAME
        self.host = "workbuddy"
        self.target = self.home/".workbuddy"/"skills"/manager.NAME
        self.archive = self.home/("."+manager.NAME)/"backups"/self.host
        self.src = ["--host", self.host, "--source", str(self.source)]
        self.apply = ["--apply", self.host]
        self.cfg = json.dumps(dict(home=str(self.root/"sdk"), zig=str(self.root/"zig.exe"),
                                   zig_sha256="a"*64), indent=2).encode("utf-8-sig") + b"\n"
        manifest = self.root/"runtime-files.txt"
        manifest.write_text("SKILL.md\nscripts/run.py\n", encoding="ascii")
        self.enterContext(patch.object(manager, "MANIFEST", manifest))
        new = self.fixture(self.source, b"new")
        old = self.fixture(self.root/"known", b"old", legacy=True)
        self.enterContext(patch.object(manager, "KNOWN", {old:"V5", new:"V8.6"}))
        self.enterContext(patch.object(manager, "CURRENT", new))

    def fixture(self, dest, value, legacy=False):
        entries = {"SKILL.md":value, "scripts/run.py":b"raise AssertionError()"}
        if legacy:
            entries["scripts/test_fixture.py"] = b"test"
        for name, content in entries.items():
            file = dest/name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
        return manager.fingerprint({k:manager.digest(v) for k,v in entries.items()})

    def old(self):
        self.fixture(self.target, b"old", legacy=True)
        (self.target/manager.PIN).write_bytes(self.cfg)

    def command(self, *args, rc=0):
        with redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
            status = manager.main(list(args))
        self.assertEqual(status, rc, stdout.getvalue()+stderr.getvalue())
        self.assertNotIn("a"*64, stdout.getvalue()+stderr.getvalue())

    def rollback(self):
        job, = self.archive.iterdir()
        return ["--host", self.host, "--rollback", job.name]

    def test_preview_and_confirmation_are_explicit_per_host(self):
        for h in manager.HOSTS:
            self.command("--host", h, *self.src[2:])
        for args in (self.src[2:], [*self.src, "--apply", "codex"],
                     ["--host", "../other", *self.src[2:]]):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                manager.main(args)
        self.assertFalse(self.home.exists())

    def test_full_source_fresh_install_and_rollback(self):
        (self.source/"tools").mkdir()
        (self.source/"tools"/manager.MANIFEST.name).write_bytes(manager.MANIFEST.read_bytes())
        (self.source/"scripts"/"test_fixture.py").write_text("raise AssertionError", encoding="ascii")
        self.command(*self.src, *self.apply)
        self.assertFalse((self.target/"scripts/test_fixture.py").exists())
        undo = self.rollback()
        self.command(*undo)
        self.assertTrue(self.target.is_dir())
        self.command(*undo, *self.apply)
        self.assertFalse(self.target.exists())

    def test_all_five_hosts_install_uninstall_and_restore_independently(self):
        expected = {"codex", "workbuddy", "dsh", "claude", "cursor"}
        self.assertEqual(set(manager.HOSTS), expected)
        for host in manager.HOSTS:
            self.command("--host", host, *self.src[2:], "--apply", host)
        shared = self.home/("."+manager.NAME)/manager.PIN
        shared.write_bytes(self.cfg)
        for host in manager.HOSTS:
            with self.subTest(host=host):
                target = self.home/("."+host)/"skills"/manager.NAME
                (target/manager.PIN).write_bytes(self.cfg)
                args = ["--host", host, "--uninstall"]
                self.command(*args)
                self.assertTrue(target.exists())
                self.command(*args, "--apply", host)
                self.assertFalse(target.exists())
                self.assertEqual(shared.read_bytes(), self.cfg)
                backup, = (self.archive.parent/host).glob("*/old")
                self.assertEqual((backup/manager.PIN).read_bytes(), self.cfg)
                undo = ["--host", host, "--rollback", backup.parent.name]
                self.command(*undo)
                self.assertFalse(target.exists())
                self.command(*undo, "--apply", host)
                self.assertEqual((target/manager.PIN).read_bytes(), self.cfg)
                self.assertEqual((target/"SKILL.md").read_bytes(), b"new")
                self.command(*undo, "--apply", host, rc=2)

    def test_uninstall_rejects_modified_or_replaced_install(self):
        remove = ["--host", self.host, "--uninstall", *self.apply]
        self.command(*remove)
        self.assertFalse(self.home.exists())
        self.old()
        title = self.target/"SKILL.md"
        title.write_bytes(b"changed")
        self.command(*remove, rc=2)
        self.assertEqual(title.read_bytes(), b"changed")
        title.write_bytes(b"old")
        self.command(*remove)
        undo = self.rollback()
        self.command(*self.src, *self.apply)
        self.command(*undo, *self.apply, rc=2)
        self.assertEqual(title.read_bytes(), b"new")

    def test_known_upgrade_keeps_pin_byte_for_byte_and_reverts(self):
        self.old()
        self.command(*self.src)
        self.assertFalse(self.archive.exists())
        self.command(*self.src, *self.apply)
        self.assertEqual((self.target/manager.PIN).read_bytes(), self.cfg)
        self.assertFalse((self.target/"scripts/test_fixture.py").exists())
        self.command(*self.src, *self.apply)  # already current
        undo = self.rollback()
        self.command(*undo, *self.apply)
        self.assertEqual((self.target/manager.PIN).read_bytes(), self.cfg)
        self.assertEqual((self.target/"SKILL.md").read_bytes(), b"old")
        self.assertTrue((self.target/"scripts/test_fixture.py").exists())
        self.command(*undo, *self.apply, rc=2)

    def test_user_changes_bad_pins_and_unknown_source_are_preserved(self):
        self.old()
        for path, data in ((self.target/"SKILL.md", b"custom"),
                           (self.target/manager.PIN, b"{}"),
                           (self.source/"scripts/run.py", b"unexpected")):
            original = path.read_bytes()
            path.write_bytes(data)
            self.command(*self.src, *self.apply, rc=2)
            self.assertEqual(path.read_bytes(), data)
            path.write_bytes(original)
        (self.source/"private.dll").write_bytes(b"fixture")
        self.command(*self.src, *self.apply, rc=2)
        self.assertFalse(self.archive.exists())

    def test_busy_target_and_reparse_directory_stop_before_staging(self):
        self.old()
        with patch.object(manager, "available", side_effect=PermissionError("busy")):
            self.command(*self.src, *self.apply, rc=2)
        real = Path.lstat
        def reparse(p):
            obj = real(p)
            if p == self.target.parent:
                from types import SimpleNamespace
                return SimpleNamespace(st_mode=obj.st_mode, st_file_attributes=0x400)
            return obj
        with patch.object(Path, "lstat", reparse):
            self.command(*self.src, *self.apply, rc=2)
        self.assertFalse(self.archive.exists())
        self.archive.mkdir(parents=True)
        (self.archive/".busy").touch()
        self.command(*self.src, *self.apply, rc=2)
        self.assertEqual((self.target/"SKILL.md").read_bytes(), b"old")

    def test_restore_if_second_move_is_denied(self):
        self.old()
        actual = manager.move
        def blocked(src, dest):
            if src.name == "new":
                raise PermissionError("busy")
            return actual(src, dest)
        with patch.object(manager, "move", side_effect=blocked):
            self.command(*self.src, *self.apply, rc=2)
        self.assertEqual((self.target/"SKILL.md").read_bytes(), b"old")
        self.assertEqual((self.target/manager.PIN).read_bytes(), self.cfg)

    def test_rollback_declines_changed_configuration_and_foreign_id(self):
        self.old()
        self.command(*self.src, *self.apply)
        undo = self.rollback()
        self.command("--host", "dsh", *undo[2:], "--apply", "dsh", rc=2)
        (self.target/manager.PIN).write_bytes(self.cfg+b"\n")
        self.command(*undo, *self.apply, rc=2)
        self.assertEqual((self.target/"SKILL.md").read_bytes(), b"new")


if __name__ == "__main__":
    unittest.main()
