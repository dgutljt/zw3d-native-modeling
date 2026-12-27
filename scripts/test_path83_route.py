"""Independent checks of port frames and analytic route geometry. No SDK."""
import math
import unittest

from path83_route import frames


def run_route(*segments):
    return frames([0, 0, 0], [0, 0, 1], [1, 0, 0], list(segments))


class PathRouteTests(unittest.TestCase):
    def close(self, a, b):
        self.assertLess(math.dist(a, b), 1e-9)

    def test_two_bend_planes(self):
        rows = run_route(dict(line=40), dict(arc=[100, 90, 0], ref="上弯"),
                         dict(arc=[100, 90, 90]), dict(line=50))
        self.assertEqual([r["ref"] for r in rows if "mid" in r],
                         ["S1", "上弯", "S3", "S4"])
        self.assertEqual(len(rows), 11)
        self.assertIsNone(rows[1]["mid"])
        self.assertEqual(rows[2]["ref"], "上弯.1")
        self.close(rows[5]["p"], [100, 0, 140])
        self.close(rows[5]["mid"], rows[3]["p"])
        self.close(rows[-1]["p"], [200, 150, 140])
        self.close(rows[-1]["u"], [0, 0, -1])
        self.close(rows[-1]["n"], [0, 1, 0])
        self.assertAlmostEqual(rows[-1]["s"], 90 + math.pi*100)

    def test_reverse_bend_transports_without_roll(self):
        rows = run_route(dict(arc=[60, 90, 0]), dict(arc=[60, 90, 180]))
        self.close(rows[-1]["p"], [120, 0, 120])
        for axis in ("u", "v", "n"):
            self.close(rows[0][axis], rows[-1][axis])

    def test_midpoint_of_major_arc_with_odd_steps(self):
        rows = run_route(dict(arc=[20, 270, -90], steps=7))
        self.assertEqual(len(rows), 8)
        self.close(rows[-1]["p"], [0, -20, -20])
        self.close(rows[-1]["mid"], [0, -20 - 10*math.sqrt(2), 10*math.sqrt(2)])
        self.close(rows[-1]["n"], [0, 1, 0])
        self.assertAlmostEqual(rows[-1]["s"], 30*math.pi)

    def test_oblique_origin_circle_and_frame(self):
        rows = frames([4, -9, 12], [1, 1, 1], [-3, 3, 0],
                      [dict(arc=[55, 180, 37])])
        p, q = rows[0]["p"], rows[-1]["p"]
        centre = [(x+y)/2 for x, y in zip(p, q)]
        for r in rows:
            self.assertAlmostEqual(math.dist(r["p"], centre), 55)
            a, b, c = r["u"]
            x, y, z = r["v"]
            self.close([b*z-c*y, c*x-a*z, a*y-b*x], r["n"])
            for axis in ("u", "v", "n"):
                self.assertAlmostEqual(math.hypot(*r[axis]), 1)
            radial = [x-y for x, y in zip(r["p"], centre)]
            self.assertAlmostEqual(sum(x*y for x, y in zip(radial, r["n"])), 0)

    def test_ref_uniqueness_and_syntax(self):
        for name in ["", "start", "S1", "S1.1", "A B", "a"*65, None, ["x"]]:
            with self.subTest(ref=name), self.assertRaises(ValueError):
                run_route(dict(arc=[10, 60, 0]), dict(line=3, ref=name))

    def test_bad_frames(self):
        for u, n in [([0, 0, 1], [0, 0, 1]), ([0, 0, 0], [0, 1, 0]),
                     ([0, 0, 1], [0, math.nan, 0]), ([0, 1, 0], [0, 1])]:
            with self.subTest(u=u, n=n), self.assertRaises(ValueError):
                frames([0, 0, 0], n, u, [dict(line=1)])

    def test_route_bounds(self):
        many = [dict(line=1)] * 63
        self.assertEqual(len(run_route(*many)), 64)
        with self.assertRaises(ValueError):
            run_route(*many, dict(line=1))
        with self.assertRaises(ValueError):
            run_route(*many[:-1], dict(arc=[5, 90, 0]))
        with self.assertRaises(ValueError):
            run_route()

    def test_malformed_segments(self):
        for bad in [None, {}, dict(line=True), dict(line=-5), dict(line=float("inf")),
                    dict(line=4, steps=2), dict(line=1, arc=[5, 30, 0]),
                    dict(arc=[1, 30, 0], step=1), dict(arc=[1, 10, 0], steps=True),
                    dict(arc=[1, 46, 0], steps=1), dict(arc=[20, 30, 0], steps=2.1),
                    dict(arc=[10, 30]), dict(arc=[10, 30, 361]), dict(arc=[0, 90, 0]),
                    dict(arc=[2, 0, 0]), dict(arc=[2, 360, 0]), dict(arc=[2, .001, 0])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                run_route(bad)


if __name__ == "__main__":
    unittest.main()
