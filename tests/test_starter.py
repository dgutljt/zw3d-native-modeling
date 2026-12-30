"""Starter packaging needs neither a release gallery nor a CAD host."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
try:
    import package_starter as kit
finally:
    sys.path.pop(0)


class StarterLayout(TestCase):
    def test_repository_template_and_guides_link_to_bundled_files(self):
        with TemporaryDirectory() as folder:
            gallery = Path(folder).resolve()/"gallery.html"
            gallery.write_bytes(b"<!doctype html><title>Offline fixture</title>")
            data = kit.build(gallery, hashlib.sha256(gallery.read_bytes()).hexdigest())
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            prefix = "ZW3D-Starter/"
            start = archive.read(prefix+"START.html").decode("utf-8")
            self.assertNotIn("__VERSION__", start)
            license_text = (kit.runtime.SOURCE / "LICENSE").read_bytes()
            self.assertEqual(archive.read(prefix+"LICENSE"), license_text)
            self.assertEqual(archive.read(prefix+kit.runtime.NAME+"/LICENSE"), license_text)
            links = re.findall(r'href="\./([^"#]+)', start)
            self.assertIn("ZW3D-examples.html", links)
            for name in ("NOTICE.md", "UPGRADE.md"):
                guide = archive.read(prefix+name).decode("utf-8")
                links.extend(re.findall(r"\]\((?!https?://)([^)#]+)", guide))
            for link in links:
                self.assertIn(prefix+link.removeprefix("./"), archive.namelist())


class StarterTests(TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(TemporaryDirectory())).resolve()
        root = self.work/"repo"
        for folder in ("docs", "tools", "references", "assets", "scripts", "agents"):
            (root/folder).mkdir(parents=True)
        self.root = root
        self.enterContext(patch.object(kit.runtime, "REPO", root))
        self.enterContext(patch.object(kit.runtime, "SOURCE", root))
        names = sorted(kit.runtime.REQUIRED | {"references/clients.md", "assets/demo.json"})
        for name in names:
            (root/name).write_bytes(b"{}\n")
        (root/"SKILL.md").write_bytes("# 技能 V12.3.4\n\nPrevious V2\n".encode())
        (root/"tools/runtime-files.txt").write_bytes(("\n".join(names)+"\n").encode())
        (root/"tools/setup_windows.ps1").write_bytes(b"# dry check\n")
        (root/"tools/manage_skill.py").write_bytes(b"raise AssertionError('must only copy')\n")
        (root/"docs/start.html").write_bytes(b"<!doctype html><title>__VERSION__</title>__VERSION__")
        (root/"UPGRADE.md").write_bytes(
            b"[Start](README.md) [Settings](references/clients.md)\n--source . --apply dsh\n`--source .`\n")
        (root/"NOTICE.md").write_bytes(b"[Examples](examples/README.md)\n")
        (root/"local-tools.json").write_bytes(b"PRIVATE")
        self.gallery = self.work/"gallery.html"
        self.gallery.write_bytes(b"<!doctype html>\r\n<title>Offline</title>\n")
        self.digest = hashlib.sha256(self.gallery.read_bytes()).hexdigest()

    def test_layout_bytes_links_and_reproducibility(self):
        data = kit.build(self.gallery, self.digest)
        (self.root/"docs/other.txt").write_bytes(b"PRIVATE")
        self.assertEqual(data, kit.build(self.gallery, self.digest.upper()))
        runtime = kit.runtime.build(self.root, self.root/"tools/runtime-files.txt")
        prefix = "ZW3D-Starter/"
        extras = {"LICENSE", "START.html", "UPGRADE.md", "NOTICE.md", "ZW3D-examples.html",
                  "tools/manage_skill.py", "tools/runtime-files.txt", "tools/setup_windows.ps1"}
        with zipfile.ZipFile(io.BytesIO(data)) as archive, zipfile.ZipFile(io.BytesIO(runtime)) as base:
            self.assertEqual(archive.namelist(), sorted(prefix+p for p in extras|set(base.namelist())))
            self.assertTrue(all(i.date_time==(1980,1,1,0,0,0) and i.compress_type==zipfile.ZIP_STORED
                                for i in archive.infolist()))
            for name in base.namelist():
                self.assertEqual(archive.read(prefix+name), base.read(name))
            for name in ("tools/manage_skill.py", "tools/runtime-files.txt", "tools/setup_windows.ps1"):
                self.assertEqual(archive.read(prefix+name), (self.root/name).read_bytes())
            self.assertEqual(archive.read(prefix+"ZW3D-examples.html"), self.gallery.read_bytes())
            self.assertEqual(archive.read(prefix+"START.html").count(b"V12.3.4"), 2)
            upgrade = archive.read(prefix+"UPGRADE.md").decode()
            self.assertIn("(START.html)", upgrade)
            self.assertIn("(zw3d-native-modeling/references/clients.md)", upgrade)
            self.assertEqual(upgrade.count(r"--source .\zw3d-native-modeling"), 2)
            self.assertIn(b"(ZW3D-examples.html)", archive.read(prefix+"NOTICE.md"))

    def test_cli_requires_pinned_gallery_writes_digest_and_never_replaces(self):
        output = self.work/"test kit.zip"
        command = ["--examples", str(self.gallery), "--output", str(output)]
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            for tail in ([], ["--sha256", "ab"], ["--sha256", "0"*64]):
                with self.assertRaises(SystemExit):
                    kit.main(command+tail)
                self.assertFalse(output.exists())
            command.extend(["--sha256", self.digest])
            kit.main(command)
            data = output.read_bytes()
            self.assertEqual(output.with_suffix(".zip.sha256").read_bytes(),
                             f"{hashlib.sha256(data).hexdigest()}  {output.name}\n".encode())
            with self.assertRaises(SystemExit):
                kit.main(command)
            self.assertEqual(output.read_bytes(), data)

    def test_incomplete_inputs_do_not_build(self):
        with patch.object(kit, "_read", side_effect=AssertionError("no remote reads")):
            with self.assertRaisesRegex(ValueError, "local"):
                kit.build(Path("//example.invalid/share/library.html"), self.digest)
        (self.root/"docs/start.html").write_bytes(b"<html>stale</html>")
        with self.assertRaisesRegex(ValueError, "version"):
            kit.build(self.gallery, self.digest)
        (self.root/"scripts/private.py").write_bytes(b"pass")
        with self.assertRaisesRegex(ValueError, "Review"):
            kit.build(self.gallery, self.digest)
