"""Offline analytic and log regressions. No CAD runtime or compiler is required."""
import math
import unittest

from drive83_check import verify, volume


COMPACT = dict(centerD=32, outerD=120, plateT=14, hubD=52, hubH=10, pcd=88, holeCount=6,
               holeD=8, cboreD=14, cboreDepth=6, angleDeg=0)
ADAPTER = dict(centerD=22, outerD=100, plateT=10, pilotD=29.8, pilotH=2.4, hubD=56,
               hubH=5, pcd=80, holeD=7, cboreD=11.2, cboreDepth=5.5, rimC=.6, hubC=1,
               boreC=.5, holeCount=6, angleDeg=30)


def sample():
    rows = [["feature83", "read", i, name, 0, 0] for i, name in enumerate(("A", "B", "C"), 1)]
    rows.append(["solid83", "read", 3, 0, math.pi*48484, -60, -60, 0, 60, 60, 24])
    walls = [(0, 0, 16, 0, 24), (0, 0, 60, 0, 14), (0, 0, 26, 14, 24)]
    y = 22*math.sqrt(3)
    for a, b in [(44, 0), (22, y), (-22, y), (-44, 0), (-22, -y), (22, -y)]:
        walls.extend([(a, b, 4, 0, 8), (a, b, 7, 8, 14)])
    for i, wall in enumerate(walls):
        rows.append(["cyl83", "read", 100+i, *wall, (-1)**i])
    return [list(map(str, r)) for r in rows]


class TestDrive83Check(unittest.TestCase):
    def test_volume(self):
        self.assertAlmostEqual(volume(COMPACT), math.pi*48484)
        # Integrate the original meridian as oriented frusta (z, radius).
        points = [(-2.4, 11), (-2.4, 14.9), (0, 14.9), (0, 49.4), (.6, 50),
                  (9.4, 50), (10, 49.4), (10, 28), (14, 28), (15, 27),
                  (15, 11.5), (14.5, 11)]
        gross = sum((b-a)*(r*r+r*s+s*s)/3 for (a, r), (b, s) in zip(points, points[1:]+points[:1]))
        expected = math.pi * (gross - 6 * (3.5**2*4.5 + 5.6**2*5.5))
        self.assertAlmostEqual(volume(ADAPTER), expected)

    def test_split_wall_and_stage_isolation(self):
        rows = sample()
        rows.append(["cyl83", "read", "178", "44", "0", "4", "0", "8", "-1"])
        rows.append(["solid83", "other"])
        read = verify(rows[::-1], "read", COMPACT)
        self.assertEqual(read["cylinders"]["hole1"]["faces"], 2)
        self.assertEqual(len(read["cylinders"]), 15)
        self.assertEqual(read["span_mm"], [120, 120, 24])
        self.assertEqual(read["features"], 3)
        self.assertEqual(read["hole_count"], 6)

    def test_adapter_trims_and_pilot(self):
        rows = sample()[:3]
        rows.append(["solid83", "read", "3", "0", str(volume(ADAPTER)), "-50", "-50", "-2.4",
                     "50", "50", "15"])
        walls = [(0, 0, 11, -2.4, 14.5), (0, 0, 14.9, -2.4, 0),
                 (0, 0, 50, .6, 9.4), (0, 0, 28, 10, 14)]
        x = 20*math.sqrt(3)
        for a, b in [(x, 20), (0, 40), (-x, 20), (-x, -20), (0, -40), (x, -20)]:
            walls.extend([(a, b, 3.5, 0, 4.5), (a, b, 5.6, 4.5, 10)])
        for i, wall in enumerate(walls):
            rows.append(list(map(str, ["cyl83", "read", 100+i, *wall, 1])))
        read = verify(rows, "read", ADAPTER)
        self.assertEqual(read["cylinders"]["pilot"]["z_mm"], [-2.4, 0])
        self.assertEqual(read["span_mm"], [100, 100, 17.4])
        rows[4][7] = "15"
        with self.assertRaises(ValueError):
            verify(rows, "read", ADAPTER)

    def test_motion_at_constant_volume(self):
        for p in [dict(COMPACT, pcd=89), dict(COMPACT, angleDeg=2)]:
            self.assertEqual(volume(p), volume(COMPACT))
            with self.assertRaises(ValueError):
                verify(sample(), "read", p)

    def test_bad_geometry_or_history(self):
        for i, j, val in [(0, 4, "2"), (1, 5, "3"), (3, 3, "1"), (3, 4, "nan"),
                          (3, 5, "-61"), (-1, 5, "7.3"), (-1, 6, "8.4"), (-1, 8, ".97")]:
            with self.subTest(index=(i, j)):
                rows = sample()
                rows[i][j] = val
                with self.assertRaises(ValueError):
                    verify(rows, "read", COMPACT)

    def test_missing_or_duplicate(self):
        rows = sample()
        for broken in [rows[1:], rows[:-1], rows + [rows[-1]], rows + [rows[3]]]:
            with self.assertRaises(ValueError):
                verify(broken, "read", COMPACT)


if __name__ == "__main__":
    unittest.main()
