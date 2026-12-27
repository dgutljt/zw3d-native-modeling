"""Chinese native plate routing. All CAD work is replaced with synthetic readbacks."""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import plate90
import plate_words90 as words
import quick
from test_plate90 import fake_sdk

PLATE = "请建一块原生参数板120×80×12，通孔（−28，0）Φ12，孔(28,14)直径10，命名试板，材料Q235"


class PlateWordsTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.base = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch("native._LOCAL_CODEC", "cp936"))
        self.build = stack.enter_context(patch("native.build", return_value=()))
        stack.enter_context(patch("native.execute", side_effect=fake_sdk))

    def cli(self, *args):
        log = StringIO()
        with redirect_stdout(log):
            self.assertEqual(quick.main(list(map(str, args))), 0)
        return log.getvalue()

    def create(self):
        root = self.base/"a"
        self.cli("--do", PLATE, "--out", root, "--execute")
        return root

    def test_create_and_single_hole_edits(self):
        self.assertIsNone(words.create("底板120×80×12"))
        text = "新建参数化矩形板 长110宽70厚8毫米；孔（0，0）D8"
        cmd = words.create(text)
        self.assertEqual(cmd, ["--plate", "--size", "110", "70", "8", "--hole", "0", "0", "8"])
        v = plate90.plan(plate90.parser().parse_args(cmd[1:]))["values"]
        changed = words.revised(v, "孔向左移动12.5毫米，孔径从8改为10，板厚加0.2")
        self.assertEqual(changed, dict(v, holeX=-12.5, holeD=10., plateT=8.2))
        self.assertIn("110×70×8", self.cli("--do", text))
        self.build.assert_not_called()

    def test_incomplete_and_ambiguous_inputs(self):
        for text in ("参数板100×60", "参数板10 0×70×6", "参数板100×70×6，四孔均布",
                     "参数板100×70×6，材料Q235，材质Q355", PLATE + "，孔(0,0)D5"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.cli("--do", text)
        self.build.assert_not_called()

    def test_guard_and_current_value_checks(self):
        v = plate90.previous(self.create())[1]
        self.assertEqual(words.revised(v, "孔1位置保持不变，孔2移到(-4,-3)，孔径不动"),
                         dict(v, hole2X=-4., hole2Y=-3.))
        for phrase in ("孔径改为10", "孔向右移2", "孔1向左移4，孔位不动", "孔1位置不变，孔1中心Y改成3",
                       "孔径不变，孔2直径增加1", "板厚从13改为14", "板厚加1，厚度加2",
                       "孔2移到(-28,0)", "孔1移到(-58,0)", "孔1直径减小-2", "板厚不变"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                words.revised(v, phrase)

    def test_offline_sketch_and_editable_html(self):
        svg, html = self.base/"s.svg", self.base/"s.html"
        self.cli("--do", PLATE, "--then", "板长改为150", "--sketch", svg)
        self.assertIn("外形 150 × 80", svg.read_text("utf8"))
        with self.assertRaises(ValueError):
            self.cli("--do", PLATE, "--sketch", svg)
        self.build.assert_not_called()
        root = self.create()
        self.cli("--next", root/"pack", "--do", "孔1位置改为(0,0)", "--then", "孔2下移18", "--sketch", html)
        page = html.read_text("utf8")
        self.assertIn("孔2中心Y", page)
        self.assertIn("中心 (28, -4)", page)
        self.assertNotIn(str(root), page)
        self.assertEqual(self.build.call_count, 1)

    def test_query_and_next(self):
        root = self.create()
        self.assertIn("试板 原生参数板", self.cli("--index", root))
        focus = self.cli("--index", root/"pack", "--focus", "孔2")
        self.assertIn("Ø10 (28,14)", focus)
        self.assertEqual(self.cli("--next", root, "--do", "查看孔2"), focus)
        with self.assertRaises(ValueError):
            self.cli("--index", root, "--focus", "孔3")
        self.assertIn("120×80×15", self.cli("--next", root, "--say", "厚度加3"))
        self.assertEqual(self.build.call_count, 1)
        (root/"pack"/"试板.Z3PRT").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.cli("--index", root)

    def test_final_only_from_new_and_previous(self):
        root, edited = self.base/"f", self.base/"g"
        args = ["--do", PLATE, "--then", "孔1中心X从-28改为0，板厚加2", "--then", "孔2直径减2", "--final-only"]
        self.assertIn("120×80×14", self.cli(*args))
        self.cli(*args, "--out", root, "--step", "--execute")
        self.assertTrue((root/"pack"/"试板.stp").is_file())
        self.assertEqual(self.build.call_count, 1)
        old = plate90.previous(root)[1]
        self.assertEqual((old["plateT"], old["holeX"], old["hole2D"]), (14., 0., 8.))
        self.cli("--next", root/"pack", "--do", "孔2向右移4", "--then", "板厚从14改为9",
                 "--then", "孔2右移1", "--final-only", "--out", edited, "--execute")
        plan = json.loads((edited/"plan.json").read_text("utf8"))
        self.assertEqual((plan["action"], plan["material"]), ("edit", "Q235"))
        self.assertEqual(plan["changes"], {"plateT": 9., "hole2X": 33.})
        self.assertEqual(self.build.call_count, 2)
        self.assertEqual(plate90.previous(root)[1], old)

    def test_noop_and_invalid_intermediate_fail_before_build(self):
        root, unused = self.create(), self.base/"b"
        for options in ([], ["--execute", "--out", unused]):
            with self.assertRaisesRegex(ValueError, "末版尺寸与原版相同"):
                self.cli("--next", root, "--do", "板厚加2", "--then", "板厚减2", "--final-only", *options)
            with self.assertRaisesRegex(ValueError, "第 2 步"):
                self.cli("--do", PLATE, "--then", "板宽改为10", "--then", "板宽改为80", "--final-only", *options)
        self.assertFalse(unused.exists())
        self.assertEqual(self.build.call_count, 1)

    def test_rounds_and_live_keep_native_entry(self):
        def dispatch(argv):
            return quick.main(argv[argv.index("--")+1:])
        batch, live = self.base/"b", self.base/"l"
        with patch("session.Session"), patch("session.client.main", side_effect=dispatch):
            self.cli("--do", PLATE, "--then", "板厚加2", "--out", batch, "--step", "--execute")
            self.assertIn("120×80×14", self.cli("--index", batch))
            self.assertFalse((batch/"r01"/"pack"/"试板.stp").exists())
            self.assertTrue((batch/"r02"/"pack"/"试板.stp").exists())
            # Synthetic inbox, no input thread or live controller.
            with patch("live84.queue.Queue") as inbox, patch("live84.threading.Thread"), patch("live84.sys.stdin"):
                inbox.return_value.get.side_effect = ["查孔1", "孔1左移2", ":q"]
                message = self.cli("--live", "--out", live, "--execute", "--", "--plate",
                                   "--size", "100", "60", "9", "--hole", "0", "0", "8", "--step")
            self.assertIn("Ø8 (0,0)", message)
            self.assertIn("Ø8 (-2,0)", self.cli("--index", live, "--focus", "孔1"))
            self.assertFalse((live/"r02").exists())
            self.assertTrue((live/"r03"/"pack"/"Plate90.stp").is_file())
            self.assertEqual(self.build.call_count, 4)


if __name__ == "__main__":
    unittest.main()
