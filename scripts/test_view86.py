"""No CAD, optional packages or real geometry required for these entry tests."""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import quick
import view86


HEADER = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n"
FOOTER = b"\nENDSEC;\nEND-ISO-10303-21;\n"
RAW = HEADER+b"#1=PRODUCT('A','A','',());"+FOOTER


class View86Tests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.job = self.root/"r01"
        self.pack = self.job/"pack"
        self.pack.mkdir(parents=True)
        self.part = self.pack/"中文.STEP"
        self.part.write_bytes(RAW)
        self.out = self.root/"图.png"
        self.proof = self.job/"verified.json"
        self.proof.write_text(json.dumps({"files_sha256": {
            self.part.name: hashlib.sha256(RAW).hexdigest()}}), "utf-8")

    def call(self, source, *opts):
        with redirect_stdout(StringIO()), patch("native.build", side_effect=AssertionError):
            return quick.main(["--view", str(source), "--out", str(self.out), *opts])

    def test_drives_and_help_do_not_import_renderer(self):
        with patch.dict(sys.modules, {"view86_render": None}), redirect_stdout(StringIO()):
            self.assertEqual(quick.main(["--do","新建原生止口盘"]), 0)
            with self.assertRaises(SystemExit) as end:
                quick.main(["--view", "--help"])
            self.assertEqual(end.exception.code, 0)
            with self.assertRaisesRegex(ValueError, "OCP"):
                self.call(self.job)
        self.assertFalse(self.out.exists())

    def test_last_verified_or_explicit_and_angle(self):
        (self.root/"sequence86.json").write_text(json.dumps(dict(
            format=1, end="r01", sha256=hashlib.sha256(self.proof.read_bytes()).hexdigest())), "utf-8")
        with patch("view86.image", return_value=b"png") as render:
            self.assertEqual(self.call(self.root, "--back"), 0)
            render.assert_called_once_with(RAW, (135,-34), None)
        self.assertEqual(self.out.read_bytes(), b"png")
        self.assertEqual(view86.source(self.pack), RAW)
        self.assertEqual(view86.source(self.part), RAW)
        self.proof.write_text("{}", "utf-8")
        with self.assertRaisesRegex(ValueError, "批次"):
            view86.source(self.root)

    def test_never_overwrite_or_write_partial(self):
        def raced(*args):
            self.out.write_bytes(b"keep")
            return b"rendered"
        with patch("view86.image", side_effect=raced):
            with self.assertRaises(FileExistsError):
                self.call(self.part)
        with patch("view86.image", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "未使用"):
                self.call(self.job)
        self.assertEqual(self.out.read_bytes(), b"keep")

    def test_no_guessing_missing_or_changed_deliverable(self):
        self.part.write_bytes(RAW+b"\n")
        with self.assertRaisesRegex(ValueError, "摘要"):
            self.call(self.job)
        (self.pack/"other.stp").write_bytes(RAW)
        with self.assertRaisesRegex(ValueError, "多个候选"):
            self.call(self.job)
        self.part.rename(self.job/self.part.name)
        (self.pack/"other.stp").rename(self.job/"other.stp")
        with self.assertRaisesRegex(ValueError, "--step"):
            self.call(self.job)
        self.assertFalse(self.out.exists())

    def test_ocp_dir_must_be_explicit_absolute_and_compatible(self):
        before = sys.path[:]
        with self.assertRaisesRegex(ValueError, "Python"):
            self.call(self.part, "--ocp-dir", "OCP")
        self.assertEqual(before, sys.path)
        self.assertFalse(self.out.exists())

    def test_external_assembly_size_and_angle_rejected_before_import(self):
        with patch("view86.image", side_effect=AssertionError):
            for record in (b"EXTERNAL_SOURCE('a')", b"DOCUMENT_FILE('a')",
                           b"NEXT_ASSEMBLY_USAGE_OCCURRENCE('x')", b"EXTERNAL_REFERENCE('a')"):
                self.part.write_bytes(HEADER+b"#1="+record+b";"+FOOTER)
                with self.assertRaises(ValueError):
                    self.call(self.part)
            with patch("view86.LIMIT", 2), self.assertRaisesRegex(ValueError, "MiB"):
                self.call(self.part)
            with self.assertRaisesRegex(ValueError, "仰角"):
                self.call(self.part, "--angle", "90", "91")
        self.assertFalse(self.out.exists())
