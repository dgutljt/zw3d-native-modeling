"""Constraint plans only. No SDK or local model files needed."""
import json
import math
import unittest

import section_drive


class SectionDriveTests(unittest.TestCase):
    def test_tangent_fillet_and_negative_station(self):
        q = math.sqrt(.5)
        points = [(-2, 1), (-2, 5), (6, 5, 6+q, 4+q), (7, 4), (7, 1)]
        plan = section_drive.plan(points)
        self.assertEqual(plan["drivers_mm"], {"bZ00": 2, "bR01": 5, "Fillet02": 1,
                                              "bZ03": 7, "bR04": 1})
        self.assertEqual(plan["edges"][2][2:], ["", "", "Fillet02"])
        header = section_drive.header(json.loads(json.dumps(plan)), json.dumps)
        self.assertTrue(header.isascii())
        for text in ("#define SECTION_DRIVEN 1", "sectionDrivers[]", "sectionEdges[]", '"Fillet02"'):
            self.assertIn(text, header)

    def test_radius_sharing_is_explicit(self):
        pts = [[1,2],[1,5],[3,5],[3,6],[7,6],[7,5],[9,5],[9,2]]
        independent = section_drive.plan(pts)
        shared = section_drive.plan(pts, share_radii=True)
        self.assertEqual(independent["drivers_mm"]["bR05"], 5)
        self.assertNotIn("bR05", shared["drivers_mm"])
        self.assertEqual(shared["edges"][1][3], shared["edges"][5][3])
        self.assertEqual(shared["edges"][5][3], "bR01")

    def test_axis_and_zero_station_are_geometric_constraints(self):
        plan = section_drive.plan([[0,0],[0,5],[8,5],[8,0]])
        self.assertEqual(plan["drivers_mm"], {"bR01":5,"bZ02":8})
        self.assertEqual(plan["edges"][0][2],"0")
        self.assertEqual(plan["edges"][3][3],"0")

    def test_reject_unsupported_constraints(self):
        cases = [
            [[0,2],[0,6],[1,6,2,5],[2,5],[2,2]],
            [[0,2],[0,6],[1,6,2,5],[3,5],[3,2]],
            [[0,2],[0,6],[1,6],[2,6],[2,2]],
            [[0,2],[0,6],[1,6],[1,2],[0,2]],
            [[0,2],[0,6],[math.nan,6],[2,2]],
            [[0,-1],[0,6],[2,6],[2,2]],
            [[0,2],[0,6],[True,6],[2,2]],
        ]
        for pts in cases:
            with self.subTest(pts=pts), self.assertRaisesRegex(ValueError, "全约束回转截面"):
                section_drive.plan(pts)


if __name__ == "__main__":
    unittest.main()
