"""Static previews of local profiles. No renderer, CAD or input files required."""
from unittest import TestCase
from xml.etree import ElementTree as ET

import compact_model
import design
import sketch88


ROCKER = ("零件摇臂;轮廓厚12(0,-16)(84,-16)弧经(100,0)至(93.6,12.8)"
          "(9.6,75.8)弧经(0,79)至(-16,63)(-16,0)弧经(-12.8,-9.6)闭合;"
          "通孔(0,0)D22;通孔(84,0)D12;通孔(0,63)D14;通孔(28,21)D36")
ARM = ("零件斜面臂;平面原点(15,-20,8)法向(0,3,4)U沿+X;轮廓厚14"
       "(0,-18)(90,-18)弧经(108,0)至(90,18)(32,18)弧经(20,30)至(32,42)"
       "(32,72)弧经(0,104)至(-32,72)(-32,0)闭合;通孔(90,0)D14;通孔(0,72)D24;"
       "长圆槽(50,0)长38宽10沿U;长圆槽(0,24)长42宽12沿V深6")


def profile(words):
    return design.resolve(compact_model._compile(words)[1])


class SketchTests(TestCase):
    def test_rocker_sweeps_dimensions_and_static_content(self):
        spec = profile(ROCKER)
        raw = sketch88.render(spec)
        spec["name"] = '</text><script>alert(1)</script>'
        self.assertEqual(sketch88.render(spec), raw)
        root = ET.fromstring(raw)
        self.assertEqual(len(root.findall("{*}circle")), 4)
        self.assertEqual(raw.count(b" A"), 3)
        self.assertIn("116 × 95", "".join(root.itertext()))
        self.assertIn("厚度 12 mm", "".join(root.itertext()))
        self.assertNotIn(b"href", raw)
        spec["operations"][1]["d"] = float("nan")
        with self.assertRaises(ValueError):
            sketch88.render(spec)

    def test_inclined_arm_slots_and_local_extrema(self):
        root = ET.fromstring(sketch88.render(profile(ARM)))
        lines = list(root.itertext())
        self.assertIn("140", lines)
        self.assertIn("122", lines)
        self.assertIn("38 × 10", lines)
        self.assertIn("42 × 12", lines)
        self.assertIn("深 6", lines)
        self.assertEqual(lines.count("贯通"), 3)
        self.assertEqual(lines.count("槽2"), 2)

    def test_dense_holes_keep_all_geometry_but_share_one_legend(self):
        points = "".join(f"({x},{y})" for x in range(10,151,20) for y in range(5,76,10))
        spec = profile(f"零件排孔;轮廓厚6(0,0)(160,0)(160,80)(0,80)闭合;通孔{points}D6")
        root = ET.fromstring(sketch88.render(spec))
        self.assertEqual(len(root.findall("{*}circle")), 64)
        self.assertEqual(list(root.itertext()).count("孔1"), 1)
        self.assertIn("64 × Ø6", list(root.itertext()))
