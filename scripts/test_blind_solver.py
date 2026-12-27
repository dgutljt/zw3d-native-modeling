"""Synthetic fixtures only. No STEP reader, CAD session or answer files."""
from copy import deepcopy
import json
import math
import unittest

from importlib.util import find_spec
if find_spec("numpy"):
    import numpy as np
    import blind_solver as bs


def cylinder(d, length, x=0, y=0, z=0, bore=False):
    return dict(center=[x, y, z], axis=[0., 0., 1.], d=d, length=length,
                side="inner" if bore else "outer", full=True)


def part(size, *cylinders, center=(0., 0., 0.), name="", sym="none"):
    return dict(name=name, features=dict(center=list(center), size=list(size),
                cylinders=list(cylinders), planes=[], symmetry=dict(kind=sym)))


def instance(key, number, xyz=(0., 0., 0.), r=None):
    return dict(id=str(number), part=key, matrix=bs._pose(r, xyz)[:3].ravel().tolist())


def relocated(p, m):
    p = deepcopy(p)
    f = p["features"]
    f["center"] = bs._at(m, f["center"]).tolist()
    f["size"] = (abs(m[:3,:3]) @ f["size"]).tolist()
    for c in f["cylinders"]:
        c["center"] = bs._at(m, c["center"]).tolist()
        c["axis"] = (m[:3,:3] @ c["axis"]).tolist()
    return p


def fasteners(n=5):
    holes = [(30*math.cos(i*2*math.pi/n), 30*math.sin(i*2*math.pi/n))
             for i in range(n)]
    parts = {"a": part((90, 90, 10), *(cylinder(6.5, 10, x, y, bore=True) for x, y in holes)),
             "b": part((10, 10, 15), cylinder(6, 10), cylinder(10, 5, z=7.5),
                       center=(0, 0, 2.5), sym="axial")}
    return parts, [instance("a", 0)] + [instance("b", i+1, (x, y, 0))
                                         for i, (x, y) in enumerate(holes)]


def positions(rows):
    return {tuple(np.round(bs._read(r["matrix"])[:3, 3], 4)) for r in rows}


@unittest.skipUnless(find_spec("numpy"), "NumPy required for geometry fitting")
class TestBlindSolver(unittest.TestCase):
    def test_partial_ring_keeps_all_neighbours(self):
        parts, rows = fasteners()
        expected = positions(rows)
        rows[2] = instance("b", 2, (314, -179, 28), bs._spin(bs._unit([1, 2, 3]), .43))
        case = dict(mode="partial", parts=parts, instances=rows)
        before = deepcopy(case)
        result = bs.solve(case)
        self.assertEqual(case, before)
        self.assertEqual(positions(result["instances"]), expected)
        for i, r in enumerate(result["instances"]):
            if i == 2:
                self.assertEqual(r["reason"], "array_gap")
            else:
                self.assertEqual(r["matrix"], rows[i]["matrix"])
                self.assertEqual(r["status"], "kept")
        json.dumps(result, allow_nan=False)

    def test_partial_transfers_peer_slot_when_two_holes(self):
        parts, rows = fasteners(2)
        expected = positions(rows)
        rows[-1] = instance("b", 2, (1000, 0, 20))
        result = bs.solve(dict(mode="partial", parts=parts, instances=rows))["instances"]
        self.assertEqual(positions(result), expected)
        self.assertEqual(result[-1]["reason"], "peer_slot")

    def test_line_internal_gap(self):
        parts, rows = fasteners(4)
        for i in range(4):
            x = (i-1.5)*20
            parts["a"]["features"]["cylinders"][i]["center"] = [x, 0, 0]
            rows[i+1] = instance("b", i+1, (x, 0, 0))
        expected = positions(rows)
        rows[2] = instance("b", 2, (400, 0, 0))
        result = bs.solve(dict(mode="partial", parts=parts, instances=rows))["instances"]
        self.assertEqual(positions(result), expected)
        self.assertEqual(result[2]["reason"], "array_gap")

    def test_all_loose_repeated_parts_shared_cache(self):
        parts, rows = fasteners(30)
        expected = positions(rows)
        for i, row in enumerate(rows):
            row["matrix"] = instance("z", 0, (i*50, 0, 73))["matrix"]
        case = dict(mode="named", parts=parts, instances=rows)
        result = bs.solve(case)
        self.assertEqual(result["stats"]["pairs"], 1)
        self.assertEqual(positions(result["instances"]), expected)
        self.assertEqual(result, bs.solve(case))

    def test_stepped_shaft_stop_and_no_double_booking(self):
        a = part((20, 20, 30), cylinder(10, 20, z=10), cylinder(20, 10, z=-5),
                 center=(0, 0, 5))
        b = part((17, 17, 20), cylinder(10, 20, bore=True), cylinder(17, 20))
        result = bs.solve(dict(mode="named", parts={"a": a, "b": b},
                               instances=[instance("a", 0), instance("b", 1, (200, 0, 0)),
                                          instance("b", 2, (210, 0, 0))]))
        rows = result["instances"][1:]
        self.assertEqual(sum(r["status"] == "unresolved" for r in rows), 1)
        self.assertIn((0., 0., 10.), positions(rows))

    def test_short_ring_seats_against_positive_shoulder(self):
        a = part((20, 20, 30), cylinder(10, 20, z=10), cylinder(20, 10, z=-5),
                 center=(0, 0, 5))
        b = part((17, 17, 8), cylinder(10, 8, bore=True), cylinder(17, 8))
        result = bs.solve(dict(mode="named", parts={"a": a, "b": b},
                               instances=[instance("a", 0), instance("b", 1)]))
        self.assertIn((0., 0., 4.), positions(result["instances"]))

    def test_anonymous_hole_group_rotated_local_frames(self):
        corners = [(-20, -17), (20, -12), (7, 20)]
        p = part((85, 85, 20), *(cylinder(8, 20, x, y, bore=True) for x, y in corners))
        q = part((56, 56, 7), *(cylinder(8, 7, x, y, bore=True) for x, y in corners))
        u = bs._pose(bs._spin(bs._unit([1, 4, -3]), .71), (70, -41, 65))
        v = bs._pose(bs._spin(bs._unit([4, 3, -4]), -.24), (-20, 31, 65))
        parts = {"a": relocated(p, u), "b": relocated(q, v)}
        result = bs.solve(dict(mode="anonymous", parts=parts,
                               instances=[instance("a", 0, (0, 0, 20)), instance("b", 1)]))
        r = result["instances"][1]
        self.assertEqual(r["reason"], "hole_group")
        m = bs._inv(u) @ bs._read(r["matrix"]) @ v
        np.testing.assert_allclose(m[:3,:3], np.eye(3), atol=1.e-6)
        np.testing.assert_allclose(abs(m[:3, 3]), [0, 0, 13.5], atol=1.e-6)

    def test_anonymous_oblique_shaft(self):
        a = part((20, 20, 30), cylinder(10, 20, z=10), cylinder(20, 10, z=-5),
                 center=(0, 0, 5))
        b = part((17, 17, 8), cylinder(10, 8, bore=True), cylinder(17, 8))
        for i in range(8):
            u = bs._pose(bs._spin(bs._unit([1, 1, -2]), -.6*i), (30, -20, 12))
            v = bs._pose(bs._spin(bs._unit([3, -1, 1]), .7*i), (-10, 34, 55))
            pa, pb = relocated(a, u), relocated(b, v)
            pa["features"]["volume"], pb["features"]["volume"] = 4700., 1200.
            result = bs.solve(dict(mode="anonymous", parts={"a": pa, "b": pb},
                                   instances=[instance("a", 0), instance("b", 1)]))
            placed = result["instances"][1]
            m = bs._inv(u) @ bs._read(placed["matrix"]) @ v
            self.assertEqual(placed["reason"], "axis_stop")
            np.testing.assert_allclose(m[:3, 3], [0, 0, 4], atol=1.e-6)
            self.assertAlmostEqual(abs(m[2, 2]), 1.)

    def test_partial_rotation_inside_host(self):
        parts, rows = fasteners(5)
        before = positions(rows)
        rows[-1] = instance("b", 5, (5, 2, 1), bs._spin(bs._unit([2, 3, -1]), .7))
        result = bs.solve(dict(mode="partial", parts=parts, instances=rows))
        self.assertEqual(positions(result["instances"]), before)
        self.assertEqual(result["stats"]["methods"]["connected"], 5)

    def test_no_fit_preserves_scatter_and_rejects_mirror(self):
        a, b = part((5, 5, 5)), part((1, 1, 1))
        rows = [instance("p", 0), instance("q", 1, (35, 9, 33))]
        case = dict(mode="anonymous", parts={"p": a, "q": b}, instances=rows)
        r = bs.solve(case)["instances"][1]
        self.assertEqual(r["status"], "unresolved")
        self.assertEqual(r["matrix"], rows[1]["matrix"])
        rows[1]["matrix"][0] = -1.
        with self.assertRaises(ValueError):
            bs.solve(case)


if __name__ == "__main__":
    unittest.main()
