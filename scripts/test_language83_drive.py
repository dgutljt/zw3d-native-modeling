"""Test record-backed flange edits without an SDK or drive83 installed."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from assembly import digest
import language83 as language


class DiscLanguageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        (self.root / "pack").mkdir()
        self.part = self.root / "pack" / "样件.Z3PRT"
        self.part.write_bytes(b"fixture")
        values = dict(centerD=30, outerD=122, plateT=17, hubD=52, hubH=10,
                      pcd=86, holeD=8, cboreD=14, cboreDepth=6)
        self.record = dict(drive83=1, profile="compact", passed=True, reopened=True,
                           values=dict(values, holeCount=6, angleDeg=0),
                           requested_mm=values, trials={"plateT": 19},
                           files_sha256={self.part.name: digest(self.part)},
                           parts={"样件": {"nominal": dict(drivers_mm=dict(values), hole_count=6)}})
        self.write(self.record)
        self.prefix = ["--next", str(self.root)]
        self.command = ["--parametric", *self.prefix, "--set"]

    def write(self, data):
        (self.root / "verified.json").write_text(json.dumps(data), encoding="utf-8-sig")

    def test_explicit_and_relative(self):
        for text, fields in (("中心孔改到34", "centerD=34"),
                             ("盘厚加2，孔圈直径改到92", "plateT=19,pcd=92"),
                             ("把样件的中心孔从30改为Φ33.5，盘厚不变", "centerD=33.5")):
            with self.subTest(text=text):
                cmd = language.route([*self.prefix, "--say", text])
                self.assertEqual(cmd, [*self.command, fields])
                self.assertIsNone(language.route(cmd))
                extra = ["--trial", "none", "--step", "--out", "新目录", "--execute"]
                self.assertEqual(language.route(["--next", str(self.root / "pack"), text, *extra]),
                                 [*cmd, *extra])

    def test_scope_and_focus(self):
        self.assertIn("盘厚 17", language.index(self.root))
        self.assertIn("PCD86", language.index(self.root, "孔圈"))
        self.assertIn("centerD)=30", language.index(self.root, "中心孔"))
        self.assertNotIn("凸台", language.index(self.root, "盘厚"))
        for text in ("中心孔改到34，中心孔不变", "盘厚增加2，未知值改为10",
                     "孔数改为8", "孔圈直径改到9 2", "中心孔从29改为34"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                language.route([*self.prefix, "--say", text])
        with self.assertRaises(ValueError):
            language.route([*self.prefix, "盘厚加2", "--set", "plateT=18"])
        self.write({"passed": True, "values": self.record["values"]})
        self.assertIsNone(language.route([*self.prefix, "--say", "盘厚加2"]))

    def test_failed_or_altered_receipts(self):
        for key in ("reopened", "passed", "drive83"):
            self.write(dict(self.record, **{key: False}))
            with self.subTest(key=key), self.assertRaises(ValueError):
                language.route([*self.prefix, "盘厚加2"])
        stale = deepcopy(self.record)
        stale["parts"]["样件"]["nominal"]["drivers_mm"]["plateT"] = 11
        self.write(stale)
        with self.assertRaises(ValueError):
            language.index(self.root)
        self.write(self.record)
        self.part.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            language.route([*self.prefix, "中心孔改到34"])


if __name__ == "__main__":
    unittest.main()
