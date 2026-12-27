"""Offline regressions for pattern guards and explicit old-to-new dimensions."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import hybrid
import path83_plan
import quick


class Semantics86Tests(TestCase):
    def preview(self, *args):
        output = StringIO()
        with redirect_stdout(output), patch("native.build", side_effect=AssertionError):
            self.assertEqual(quick.main(list(args)), 0)
        return output.getvalue()

    def disk(self, words):
        return self.preview("--do", "新建原生止口盘", "--then", words, "--final-only")

    def test_same_pattern_can_keep_both_counterbore_dimensions(self):
        target = self.disk("盘厚加2，六孔改八孔，沉孔跟随")
        self.assertIn("holeCount=8", target)
        for guard in ("沉孔尺寸不动", "沉孔的尺寸保持不变", "沉孔直径不变，沉孔深度不变", "沉孔数量跟随"):
            with self.subTest(guard=guard):
                self.assertEqual(self.disk("盘厚加2，六孔改八孔，"+guard), target)
        self.assertIn("plateT=16", self.disk("盘厚加2，沉孔不动"))

    def test_whole_counterbore_is_not_a_diameter_lock(self):
        for words in ("六孔改八孔，沉孔不动", "六孔改八孔，保持沉孔不变",
                      "孔圈直径改为85，沉孔不动", "六孔改八孔，通孔不动"):
            with self.subTest(words=words), self.assertRaisesRegex(ValueError,"尺寸不动"):
                self.disk(words)
        for guard in ("沉孔个数不动", "沉孔数量不变", "沉孔数不动"):
            with self.assertRaisesRegex(ValueError,"共用阵列"):
                self.disk("六孔改八孔，"+guard)
        for words in ("沉孔深度改为7，沉孔不动", "沉孔深改为7，沉孔尺寸不变",
                      "沉孔直径改为13，沉孔尺寸不变", "六孔改八孔，沉孔位置不变"):
            with self.assertRaises(ValueError):
                self.disk(words)

    def test_hybrid_checks_prior_and_uses_only_the_target(self):
        start = "入口150×104，出口直径90，X偏移-2，长170，壁厚3"
        text = "出口直径90mm改为94mm，壁厚3改为4，X偏移从-2改成28，入口150×104改为160×110"
        before = hybrid.change({}, start)
        after = hybrid.change(before, text)
        self.assertEqual(after, hybrid.change({}, "入口160×110，出口直径94，X偏移28，长170，壁厚4"))
        self.assertEqual(before["outlet"], [90.])
        self.assertIn("末版壁厚 4", self.preview("--hybrid","--say",start,"--then",text))
        self.assertEqual(hybrid.change(before,"出口直径改为94，壁厚增加1，X偏移=28，入口设为160×110"),after)

    def test_hybrid_rejects_old_mismatch_or_spliced_digits(self):
        for phrase in ("出口直径89改为94","壁厚4改成5","入口150×103改为160×110",
                       "壁厚3=4","壁厚3 4","壁厚3mm4","出口直径90改为94改成96"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                hybrid.change(dict(outlet=[90.], inlet=[150.,104.], wall=3.), phrase)
        with self.assertRaisesRegex(ValueError,"原值"):
            self.preview("--do","入口150×104，出口直径90改为94，长170，壁厚4")

    def test_path_checks_the_selected_segment_and_dimension(self):
        start = json.loads((Path(__file__).resolve().parents[1]/"assets/path83.json").read_text("utf-8-sig"))
        text = "第1弯半径128改为140，第2弯角从35改为40，壁厚3mm改成4mm，出口扭角12改为8"
        after = path83_plan.change(start, text)
        direct = "第1弯半径140，第2弯角增加5，壁厚=4，出口扭角减4"
        self.assertEqual(after, path83_plan.change(start, direct))
        self.assertEqual(start["route"][1]["arc"][0],128)
        self.assertIn("壁厚 4", self.preview("--path","--demo","--then",text))
        for phrase in ("第2弯半径128改为140", "壁厚4改成5", "第1直段长60改为66", "壁厚3 4",
                       "壁厚3mm4", "壁厚3=4", "壁厚3改成4改为5", "第1弯角30改成40"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                path83_plan.change(start, phrase)
