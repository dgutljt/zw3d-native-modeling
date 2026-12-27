"""Exercise V8.3 bracket wording against the real V8.2 design resolver, offline."""
from pathlib import Path
import unittest
from unittest.mock import patch

import compact_model
import design
import language83_design as language


BRACKET = ("零件悬臂座;材料Q355B;底板190×128×18四角R10;四角孔D12边距18;"
           "斜耳X-24宽88厚14倾角25轴高82;耳凸台D58高11;双筋厚8间距68长90高61;耳孔D36倒角C1.2")


class BracketWords(unittest.TestCase):
    def setUp(self):
        self.root = Path("上轮")
        _, self.doc = compact_model._compile(BRACKET)
        self.load = self.enterContext(patch.object(
            design, "load_previous", return_value=(self.doc, {}, 2, {})))

    def revise(self, words):
        argv = language.rewrite(self.root, words)
        self.assertEqual(argv[:3], ["--next", str(self.root), "--say"])
        self.assertIsNone(language.rewrite(self.root, argv[-1]))
        return design.revise(self.doc, argv[-1])

    def test_full_and_short(self):
        for text in ("倾角改到30度，耳孔改为38，安装孔保持不动",
                     "倾角30°，耳孔Ø38，安装孔保持原样",
                     "斜耳倾角30，耳孔D38，保留四角孔",
                     "把悬臂座的倾角调为30度，耳孔的直径调到38毫米，地脚孔不动"):
            with self.subTest(text=text):
                _, a, b, changes, linked = self.revise(text)
                self.assertEqual(changes, {"tilt_deg": 30, "eye": 38})
                self.assertEqual(a["operations"][2], b["operations"][2])
                self.assertEqual(linked, ["双筋"])

    def test_keep_single_dimension(self):
        _, a, b, _, _ = self.revise("安装孔改为14，安装孔位置保持不动")
        self.assertEqual(a["operations"][2]["centers"], b["operations"][2]["centers"])
        self.assertEqual(b["operations"][2]["d"], 14)
        _, a, b, _, _ = self.revise("边距改到19，安装孔孔径保持原样")
        self.assertNotEqual(a["operations"][2]["centers"], b["operations"][2]["centers"])
        self.assertEqual(b["operations"][2]["d"], 12)

    def test_reject_conflicts_and_unrecognized_clauses(self):
        for words in ("底板长度增加2，安装孔保持不动", "安装孔直径改为13，安装孔别动",
                      "耳孔38，耳孔改到39", "倾角30毫米，安装孔不动",
                      "倾角30度，另加两个未知孔", "耳孔38，安装孔保持不动，边距改为17",
                      "耳孔60，地脚孔不变", "倾角D30，安装孔不变"):
            with self.subTest(words=words), self.assertRaises(ValueError):
                language.rewrite(self.root, words)

    def test_incomplete_guard_binding(self):
        self.doc["features"].pop("安装孔位置")
        with self.assertRaises(ValueError):
            language.rewrite(self.root, "倾角30，安装孔不动")

    def test_conflicting_custom_labels(self):
        self.doc["labels"]["地脚孔直径"] = "eye"
        with self.assertRaises(ValueError):
            language.rewrite(self.root, "倾角30，地脚孔保持不动")
        with self.assertRaises(ValueError):
            language.rewrite(self.root, "地脚孔14")

    def test_index_and_old_syntax(self):
        self.assertIsNone(language.rewrite(self.root, "底板厚度增加1"))
        self.load.assert_not_called()
        self.assertIsNone(language.rewrite(self.root, "倾角改为26度，安装孔位置不动"))
        summary = language.describe(self.root)
        for needle in ("悬臂座", "25°", "耳孔 Ø36", "4×Ø12", "双筋"):
            self.assertIn(needle, summary)
        focus = language.describe(self.root, "安装孔")
        self.assertIn("(77,46)", focus)
        self.assertNotIn("耳孔", focus)
        self.assertIn("耳孔直径", language.describe(self.root, "耳孔"))

    def test_other_design(self):
        _, doc = compact_model._compile("零件试盘;圆盘D100厚15;中心孔D25")
        self.load.return_value = doc, {}, 1, {}
        self.assertIsNone(language.rewrite(self.root, "中心孔改为27"))
        self.assertIsNone(language.rewrite(self.root, "耳孔改为38，安装孔保持不动"))
        self.assertIn("中心孔直径", language.describe(self.root, "中心孔"))


if __name__ == "__main__":
    unittest.main()
