"""Offline checks of geometry requests and the reopen contract. No SDK session."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import locate83 as loc


class Locate83(unittest.TestCase):
    def test_relative_and_absolute(self):
        a, b = loc.parse("内孔扩大 0.4 mm，法兰外端面向外移0.5毫米")
        self.assertEqual((a["kind"], a["relative"], a["value"]), (2, 1, .4))
        self.assertEqual((b["kind"], b["axis"], b["relative"]), (1, -1, 1))
        self.assertEqual(loc.parse("孔径减小.3")[0]["relative"], -1)
        self.assertEqual(loc.parse("中心孔扩大至Ø20")[0]["relative"], 2)
        self.assertEqual(loc.parse("内径改为20")[0]["relative"], 0)
        self.assertEqual(loc.parse("-y端面向内移0.1")[0]["sign"], -1)

    def test_drilling(self):
        a = loc.parse("法兰外端面距轴心-Y12钻直径1通孔")[0]
        self.assertEqual((a["kind"], a["offset_axis"], a["offset"]), (3, 1, -12.))
        a = loc.parse("+Z端面中心打通孔D6")[0]
        self.assertEqual((a["kind"], a["axis"], a["sign"], a["value"]), (3, 2, 1, 6.))

    def test_incomplete_or_ambiguous(self):
        for phrase in ["", "内孔扩大", "法兰端面移动0.5", "法兰外端面移1", "端面中心打通孔D3",
                       "内孔缩小-1", "内孔扩大0", "内孔扩大0.1，内径增加0.2", "+X面移到2",
                       "法兰外端面中心打通孔D8", "内孔扩大1，保持槽深", "+X面中心打通孔D6，内孔扩大1",
                       "法兰外端面距轴心12打通孔D1", "法兰外端面向外移1.1234567"]:
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                loc.parse(phrase)

    def test_preview_is_offline_and_blocks_assembly(self):
        with tempfile.TemporaryDirectory() as tmp:
            leaf = Path(tmp)/"test.step"
            out = Path(tmp)/"unused"
            leaf.write_text("ISO-10303-21;\nEND-ISO-10303-21;", encoding="ascii")
            argv = [str(leaf), "--say", "内孔扩大0.25", "--out", str(out)]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(loc.main(argv), 0)
            self.assertFalse(out.exists())
            for marker in ("NEXT_ASSEMBLY_USAGE_OCCURRENCE()", "EXTERNAL_SOURCE()"):
                leaf.write_text(f"ISO-10303-21;\n{marker};\nEND-ISO-10303-21;", encoding="ascii")
                with self.assertRaises(ValueError):
                    loc.main(argv)

    def test_header_contains_no_assumed_axis_or_source_diameter(self):
        req = loc.parse("内孔扩大0.25")
        h = loc.header(Path("sample.Z3PRT"), req, False, False, json.dumps)
        self.assertIn("{2,-1,0,1,0.25,-1,0.0}", h)
        self.assertIn("stepMaterial=NULL", h)
        self.assertIn("stepLeaf=NULL", h)

    def test_negative_normal_and_reopen(self):
        req = loc.parse("内孔扩大0.4，法兰外端面向外移0.5")
        # A translated part with a Y axis and its flange facing -Y.
        rows = [
            ["resolved83", "0", "1", "0", "22", "22.4", "10", "5", "-6"],
            ["resolved83", "1", "1", "-1", "-7", "-7.5", "10", "-7", "-6"]]
        for phase, d, low, vol in (("before", "22", "-7", "1000"), ("after", "22.4", "-7.5", "997")):
            rows.extend([["edit_root", phase, "part"], ["direct", phase, "0", d, "2"],
                         ["direct", phase, "1", low, "1"], ["feature", phase, "0", "Shape", "0"],
                         ["material", phase, "m"], ["shape", phase, "0", vol, "-5", low, "-21", "25", "17", "9"]])
        record = loc.verify(rows, req)
        self.assertEqual(record["geometry_references"][0]["axis"], "Y")
        self.assertEqual(record["operations"][1]["to"], -7.5)
        rows[-1][5] = "-6.5"
        with self.assertRaises(ValueError):
            loc.verify(rows, req)
        rows[1][3] = "1"
        with self.assertRaises(ValueError):
            loc.decode(rows, req)

    def test_reject_wrong_direction(self):
        rows = [["resolved83", "0", "2", "0", "26", "22", "1", "2", "3"]]
        with self.assertRaises(ValueError):
            loc.decode(rows, loc.parse("内孔扩大到22"))
        with self.assertRaises(ValueError):
            loc.decode(rows, loc.parse("内孔改为24"))


if __name__ == "__main__":
    unittest.main()

