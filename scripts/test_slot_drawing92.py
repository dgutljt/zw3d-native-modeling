"""Keep dimensions on the drawing, spoken modifications and compact receipts aligned."""
import unittest

import plate90
import plate_words90 as words
import sheet90
from test_plate90 import plan


class PlateControls(unittest.TestCase):
    def test_independent_slot_and_grid(self):
        v = plan(*("--size 180 140 16 --corner 12 --hole 0 0 30 --hole 72 0 8 "
                   "--grid 4 4 42 26 10 --slot 0 55 48 10 X").split())["values"]
        svg, data = sheet90.describe(*words.sketch(v))
        self.assertEqual(svg.count("data-part="), 19)
        base, grid, center, locator, slot = data["cards"]
        self.assertEqual(grid["ids"], list(range(3,19)))
        self.assertEqual((slot["axis"], slot["ids"]), (0, [19]))
        self.assertEqual([f["target"] for f in slot["fields"]],
                         ["槽总长", "槽宽", "槽中心X", "槽中心Y"])
        after = words.revised(v, "槽总长改为54，槽宽改为12，槽中心Y改为53")
        self.assertEqual(after, words.revised(v, "槽整体往下移2，槽长加6，槽宽加2，孔阵不变"))
        edit = dict(values=after,previous=v,changes={k:x for k,x in after.items() if v[k]!=x})
        self.assertEqual(plate90.changed(edit), "槽中心(0,53)，槽总长54，槽宽12")
        with self.assertRaisesRegex(ValueError, "孔16 与长圆通槽"):
            words.revised(after, "槽下移14")

    def test_vertical_slot_can_cross_both_axes(self):
        v = plan(*"--size 140 120 12 --slot -36 0 54 12 Y".split())["values"]
        _, data = sheet90.describe(*words.sketch(v))
        self.assertEqual(data["cards"][-1]["axis"], 1)
        changed = words.revised(v, "槽中心X改为36，槽中心Y改为-8，槽总长改为60，槽宽改为16")
        self.assertEqual(list(plate90.slot_ends(changed).values()), [(36,-30,8), (36,14,8)])

    def test_shared_hole_diameter_is_not_the_first_independent_hole(self):
        v = plan(*"--size 120 80 12 --grid 2 2 42 40 10".split())["values"]
        after = words.revised(v, "孔径加2，孔距不变")
        self.assertEqual(plate90.changed(dict(previous=v,values=after,changes={"holeD":12})), "孔阵D12")
