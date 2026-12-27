"""Offline router acceptance. Synthetic records, no CAD process or compiler."""
from contextlib import redirect_stdout
from io import StringIO
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from assembly import digest
import language83 as lang
import quick


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())) / "上轮 配置"
        source, pack = self.root / "source", self.root / "pack"
        for folder in (source, pack):
            folder.mkdir(parents=True)
            (folder / "A.Z3PRT").write_bytes(b"fixture")
        h = digest(pack / "A.Z3PRT")
        row = {"bR01": 17.5, "bZ02": 38, "bR03": 12.5}
        rows = {"S25": row}
        shape = dict(span_mm=[35, 35, 38], volume_mm3=math.pi * (17.5**2 - 12.5**2) * 38)
        self.write("family.json", dict(format=1, part="A.Z3PRT", active="S25", columns=list(row),
                                       rows=rows, place="S25@0", seed_sha256=h, part_sha256=h))
        self.write("verified.json", dict(active="S25", reopened=True, dimensions_mm=rows,
                                         shapes={"S25": shape}))
        self.start = ["--next", str(self.root)]
        self.text = "把S25的长度改到40"
        self.expected = ["--family", *self.start, "--rows", "S25:bZ02=40"]

    def write(self, leaf, data):
        (self.root / leaf).write_text(json.dumps(data), encoding="utf-8-sig")

    def test_legacy_preview(self):
        req = [*self.start, "--say", self.text]
        orig = list(req)
        command = lang.route(req)
        self.assertEqual(req, orig)
        self.assertEqual(command, self.expected)
        self.assertIsNone(lang.route(command))
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(quick.main(command), 0)
        self.assertIn("1 实例", out.getvalue())
        self.assertIn("预览", out.getvalue())
        self.assertIn("=38", lang.index(self.root, "S25"))

    def test_short_pack_and_options(self):
        for request in (["--next", str(self.root / "pack"), self.text],
                        ["--family", *self.start, "--say=" + self.text],
                        [*self.start, "--say", self.text]):
            with self.subTest(request=request):
                self.assertEqual(lang.route(request), self.expected)
                extra = ["--out", "第二 轮", "--execute"]
                self.assertEqual(lang.route(request + extra), self.expected + extra)
        self.assertEqual(lang.route([*self.start, "--out=新", "--say", self.text]),
                         [*self.expected, "--out=新"])

    def test_old_routes_are_untouched(self):
        for argv in ([], ["--say", self.text], ["--module", "--source", "A"],
                     ["--next", str(self.root / "other"), "--say", self.text],
                     ["--direct", "A.Z3PRT", "--say", "X孔16改为18"],
                     [*self.start, "--then", self.text], [*self.start, "--focus", "S25"],
                     [*self.start, "--rows", "S25:bZ02=40"], ["--index", str(self.root)]):
            with self.subTest(argv=argv):
                self.assertIsNone(lang.route(argv))

    def test_ambiguous_and_invalid(self):
        for args in (["--say"], ["--say", ""], ["--say", self.text, "--say=另一句"],
                     [self.text, "--rows=S25:bZ02=42"], [self.text, "--row", "S25:bZ02=42"],
                     [self.text, "--next", "other"], [self.text, "--out", "--execute"],
                     [self.text, "--out", "one", "--out=two"], [self.text, "--out"],
                     [self.text, "--execute", "--compile"], [self.text + " --execute"],
                     [self.text, "--execute", "--execute"], [self.text, "--focus", "S25"]):
            with self.subTest(args=args), self.assertRaises(ValueError):
                lang.route(self.start + args)
        self.write("module.json", {})
        with self.assertRaises(ValueError):
            lang.route([*self.start, self.text])

    def test_stale_original_still_rejected_by_quick(self):
        (self.root / "pack" / "A.Z3PRT").write_bytes(b"updated")
        with self.assertRaises(ValueError):
            quick.main(lang.route([*self.start, self.text]))

    def test_index_is_separate(self):
        with patch.object(quick, "main", side_effect=AssertionError), redirect_stdout(StringIO()) as out:
            self.assertEqual(lang.main(["--index", str(self.root), "--focus", "S25"]), 0)
        self.assertIn("长度(bZ02)=38", out.getvalue())
        with self.assertRaises(ValueError):
            lang.index(self.root, "S2")

    def test_short_design_and_module_dispatch(self):
        # The individual reader suites test the geometry and guard translations.
        (self.root / "family.json").rename(self.root / "design.json")
        with patch("language83_design.rewrite", return_value=None):
            self.assertIsNone(lang.route([*self.start, "--say", "底板厚度增加1"]))
            self.assertEqual(lang.route([*self.start, "底板厚度增加1", "--fields"]),
                             [*self.start, "--say", "底板厚度增加1", "--fields"])
        (self.root / "design.json").rename(self.root / "module.json")
        legacy = ["--module", "--on", str(self.root), "--diameter", "144", "--polar", "4"]
        with patch("language83_module.rewrite", return_value=legacy) as mod:
            text = "二轴座孔改为144，四向槽深不变"
            self.assertEqual(lang.route([*self.start, "--say", text]), legacy)
            mod.assert_called_once_with(self.root, text)
            with self.assertRaises(ValueError):
                lang.route([*self.start, text, "--replace", "1-3"])


if __name__ == "__main__":
    unittest.main()
