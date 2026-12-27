"""Offline configuration translation. No native files, CAD session or temp files."""
from copy import deepcopy
import math
from pathlib import Path
import unittest
from unittest.mock import patch

from config82 import parse_rows
import language83_config as cfg


class ConfigLanguageTests(unittest.TestCase):
    root = Path("上轮配置")

    def setUp(self):
        self.records = {}
        self.family({"S20": {"bR01": 15, "bZ02": 30, "bR03": 10},
                     "S25": {"bR01": 17.5, "bZ02": 37.5, "bR03": 12.5}})
        self.verified["shapes"] = {
            n: {"span_mm": [2*r["bR01"], 2*r["bR01"], r["bZ02"]],
                "volume_mm3": math.pi * (r["bR01"]**2 - r["bR03"]**2) * r["bZ02"]}
            for n, r in self.data["rows"].items()}
        reader = patch.object(cfg, "_read", side_effect=lambda p: self.records[p])
        reader.start()
        self.addCleanup(reader.stop)

    def family(self, rows):
        active = next(iter(rows))
        self.data = dict(format=1, active=active, columns=list(rows[active]), rows=rows)
        self.verified = dict(reopened=True, active=active, dimensions_mm=deepcopy(rows))
        self.records[self.root / "family.json"] = self.data
        self.records[self.root / "verified.json"] = self.verified

    def test_named_sparse_patch(self):
        for text in ("把S25的长度改到40", "请将规格 s25 长度调整为 40.0 毫米", "S25长40mm", "S25 bZ02=40"):
            with self.subTest(text=text):
                argv = cfg.rewrite(self.root, text)
                self.assertEqual(argv, ["--family", "--next", str(self.root), "--rows", "S25:bZ02=40"])
                _, rows = parse_rows(argv[-1], self.data["columns"], self.data["rows"])
                self.assertEqual(rows["S25"], {"bR01": 17.5, "bZ02": 40, "bR03": 12.5})
                self.assertEqual(rows["S20"], self.data["rows"]["S20"])
                self.assertEqual(self.data["rows"]["S25"]["bZ02"], 37.5)

    def test_multiple_requests(self):
        argv = cfg.rewrite(self.root, "S25长度改为40，内径改到25.5，外径不变；S20外半径改为16")
        self.assertEqual(argv[-1], "S25:bZ02=40,bR03=12.75;S20:bR01=16")

    def test_reject_partial_ambiguous_and_invalid(self):
        for text in ("长度改到40", "S250长40", "S25长度40，另外加槽", "S25长度不变",
                     "S25长度40，长度不动", "S25长40，S25 bZ02=42", "S25内径35",
                     "S25长度40cm", "S25内径25.0000001", "S25长度改为0", "S25长度改为-3",
                     "S25长4 0", "S25 bZ020=40", "S25 bZ020", "S25长度NaN", "S25直径20"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                cfg.rewrite(self.root, text)

    def test_unknown_driver_never_inferred(self):
        for key in ("custom", "bZ02", "someLength", "L"):
            self.family({"S25": {key: 37.5}})
            with self.subTest(key=key), self.assertRaises(ValueError):
                cfg.rewrite(self.root, "把S25的长度改到40")
            self.assertEqual(cfg.rewrite(self.root, f"S25的{key}=40")[-1], f"S25:{key}=40")

    def test_other_geometry(self):
        self.verified["shapes"]["S20"]["volume_mm3"] += 100
        with self.assertRaises(ValueError):
            cfg.rewrite(self.root, "把S25的长度改到40")
        self.assertNotIn("长度", cfg.describe(self.root, "S25"))
        self.family({"D34": {"centerD": 34}})
        self.assertEqual(cfg.rewrite(self.root, "D34中心孔直径改为35")[-1], "D34:centerD=35")
        with self.assertRaises(ValueError):
            cfg.rewrite(self.root, "D34的长度改到40")

    def test_summary_and_stale_readback(self):
        self.assertIn("当前 S20", cfg.describe(self.root))
        self.assertIn("长度(bZ02)=37.5", cfg.describe(self.root, "s25"))
        with self.assertRaises(ValueError):
            cfg.describe(self.root, "S2")
        self.verified["dimensions_mm"]["S25"]["bZ02"] = 36
        with self.assertRaises(ValueError):
            cfg.rewrite(self.root, "S25长40")
        with self.assertRaises(ValueError):
            cfg.describe(self.root, "S25")


if __name__ == "__main__":
    unittest.main()
