"""The interactive drawing and the saved design must agree on editable dimensions."""
from unittest import TestCase

import compact_model
import design
import plate_words90
import sheet90
from test_gridmix91 import MIX
from test_hull89 import LINK
from test_plate90 import plan
from test_point90 import BOARD


def model(phrase):
    doc = compact_model._compile(phrase)[1]
    return sheet90.describe(design.resolve(doc), doc)[1]


class Drawing91(TestCase):
    def test_arc_handles_belong_to_the_start_vertex(self):
        loops = model(BOARD)["loops"]
        self.assertEqual([(loop["name"], len(loop["points"])) for loop in loops],
                         [("轮廓", 5), ("窗1", 4), ("腔1", 6), ("腔2", 4)])
        self.assertEqual(loops[1]["points"][1], [55, 20, 70, 35])
        self.assertEqual(loops[1]["points"][2], [55, 50])
        self.assertEqual(model(LINK)["loops"], [])

    def test_native_pattern_and_independent_bores_have_distinct_controls(self):
        v = plan(*MIX)["values"]
        info = sheet90.describe(*plate_words90.sketch(v))[1]
        self.assertEqual(info["loops"], [])
        base, grid, one, two = info["cards"]
        self.assertIn("cornerR", [f["key"] for f in base["fields"]])
        self.assertEqual(grid["ids"], list(range(3, 19)))
        self.assertEqual((one["ids"], two["ids"]), ([1], [2]))
        self.assertEqual({f["key"]: f["target"] for f in grid["fields"]}["gridD"], "孔阵孔径")
        for card, key in [(one, "holeD"), (two, "hole2D")]:
            self.assertIn(key, [f["key"] for f in card["fields"]])
