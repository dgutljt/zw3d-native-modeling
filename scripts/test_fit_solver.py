"""End-to-end tests using invented parts, no assembly files or CAD."""
from copy import deepcopy
from importlib.util import find_spec
import json
import unittest

if find_spec("numpy"):
    import numpy as np
    import blind_solver as bs
    import fit_solver as fs
    from test_blind_solver import cylinder, fasteners, instance, part, positions, relocated


def pin(d, length, collar):
    return part((collar, collar, length+4), cylinder(d, length),
                cylinder(collar, 4, z=length/2+2), center=(0, 0, 2), sym="axial")


def solve(parts, rows, mode="partial"):
    return fs.solve(dict(mode=mode, parts=parts, instances=rows))


@unittest.skipUnless(find_spec("numpy"), "NumPy required for geometry fitting")
class TestFitSolver(unittest.TestCase):
    def test_large_unusable_datum_does_not_strand_the_graph(self):
        # Matching hole pitch alone does not guarantee compatible diameters.
        parts={"blank":part((250,250,30),cylinder(40,30,-45,bore=True),cylinder(40,30,45,bore=True)),
               "plate":part((120,25,6),cylinder(8,6,-45,bore=True),cylinder(8,6,45,bore=True)),
               "pin":pin(8,6,14)}
        rows=[instance(k,k)for k in parts]
        result=solve(parts,rows,"anonymous")
        self.assertNotEqual(result["anchor"],"blank")
        self.assertGreaterEqual(sum(r["status"]=="placed" for r in result["instances"]),2)

    def test_different_definitions_cannot_double_book_dense_solids(self):
        a = part((20, 20, 5), cylinder(3, 5, -5, bore=True), cylinder(3, 5, 5, bore=True))
        a["features"].update(volume=1900., nsolid=1)
        g = bs._Part(a, False)
        g.measured = True
        world = fs._World([None])
        world.add(0, bs._Placed("one", g, bs._pose()))
        self.assertEqual(list(world.conflicts(bs._Placed("two", g, bs._pose()))), [0])
        self.assertFalse(list(world.conflicts(bs._Placed("two", g, bs._pose(t=(0, 0, 5))))))

    def test_two_independent_datums_win(self):
        for x in (-27, 32):
            parts = {
                "a": part((110, 18, 10), cylinder(5, 10, -x, bore=True),
                          cylinder(5, 10, x, bore=True)),
                "b": part((110, 18, 10), cylinder(5, 10, x, bore=True)),
                "p": pin(5, 20, 8)}
            rows = [instance("a", 0), instance("b", 1, (0, 0, 10)),
                    instance("p", 2, (700, -200, 42))]
            r = solve(parts, rows)["instances"]
            self.assertEqual(r[-1]["reason"], "multi_host")
            self.assertEqual(positions(r[-1:]), {(x, 0, 5)})
            for i in (0, 1):
                self.assertEqual(rows[i]["matrix"], r[i]["matrix"])

    def test_two_free_equal_slots_preserve_uncertainty(self):
        a = part((125, 35, 6), *(cylinder(6, 6, x, bore=True) for x in (-31, 19)))
        parts = {"a": a, "b": part((22, 8, 6)), "p": pin(6, 6, 10)}
        rows = [instance("a", 0), instance("b", 1, (0, 0, 6)),
                instance("p", 2, (330, -120, 44))]
        out = solve(parts, rows)
        self.assertEqual(out["instances"][-1]["matrix"], rows[-1]["matrix"])
        self.assertNotEqual(out["instances"][-1]["status"], "placed")
        self.assertEqual(out["stats"]["ambiguous"], 1)

    def test_preserve_rigid_island(self):
        parts = {
            "base": part((170, 42, 10), *(cylinder(8, 10, x, bore=True)
                                          for x in (-60, -30, 0, 30, 60))),
            "plug": part((8, 8, 10), cylinder(8, 10)),
            "stem": part((8, 8, 14), cylinder(8, 14)),
            "cap": part((14, 14, 4), cylinder(8, 4, bore=True), cylinder(14, 4))}
        rows = [instance("base", 0)] + [instance("plug", i+1, (x, 0, 0))
                                         for i, x in enumerate((-60, -30, 30, 60))]
        delta = bs._pose(bs._spin(bs._unit([3, -2, 1]), .61), (320, 410, 280))
        for key, z in (("stem", 2), ("cap", 7)):
            m = delta @ bs._pose(t=(0, 0, z))
            rows.append(instance(key, key, m[:3, 3], m[:3, :3]))
        out = solve(parts, rows)["instances"]
        self.assertEqual([x["reason"] for x in out[-2:]], ["group_fit"]*2)
        stem, cap = (bs._read(x["matrix"]) for x in out[-2:])
        np.testing.assert_allclose(bs._inv(stem) @ cap, bs._pose(t=(0, 0, 5)), atol=1.e-7)
        np.testing.assert_allclose(stem[:2, 3], np.zeros(2), atol=1.e-7)
        self.assertEqual([x["matrix"] for x in out[:-2]], [x["matrix"] for x in rows[:-2]])

    def test_recover_repeated_local_frames(self):
        parts = {"h": part((50, 28, 12), cylinder(8, 12, 5, bore=True)),
                 "p": pin(8, 12, 13)}
        rows = [instance("h", i, (x, 0, 0)) for i, x in enumerate((-50, 0, 50))]
        rows += [instance("p", 3, (-45, 0, 0)), instance("p", 4, (5, 0, 0)),
                 instance("p", 5, (-300, -50, 70))]
        r = solve(parts, rows)["instances"][-1]
        self.assertEqual(r["reason"], "peer_frame")
        np.testing.assert_allclose(bs._read(r["matrix"]), bs._pose(t=[55, 0, 0]))

    def test_one_leaf_repair_for_scarce_slot(self):
        parts = {"h": part((100, 25, 10), cylinder(10, 10, -20, bore=True),
                           cylinder(11, 10, 20, bore=True)),
                 "a": pin(10, 10, 15), "b": pin(9.1, 10, 15)}
        rows = [instance(k, k) for k in parts]
        r = solve(parts, rows, "anonymous")
        self.assertEqual(r["stats"]["repairs"], 1)
        self.assertEqual([x["matrix"][3] for x in r["instances"]], [0, 20, -20])

    def test_loose_positions_and_labels_are_not_datums(self):
        parts, rows = fasteners(24)
        expected = positions(rows)
        parts["b"]["name"] = "housing"
        case = dict(mode="anonymous", parts=parts, instances=rows)
        old = deepcopy(case)
        result = fs.solve(case)
        self.assertEqual(case, old)
        json.dumps(result, allow_nan=False)
        self.assertEqual(positions(result["instances"]), expected)
        self.assertEqual(result["stats"]["pairs"], 1)
        for i, row in enumerate(rows):
            row["matrix"] = instance("z", i, (i*20, 50, -32),
                                     bs._spin(bs._unit([3, -1, 1]), .25*i))["matrix"]
        self.assertEqual(result, solve(parts, rows, "named"))

    def test_local_hole_frames_and_external_transform(self):
        holes = [(-18, 12), (15, 13), (4, -8)]
        a, b = [part((60, 44, z), *(cylinder(6, z, x, y, bore=True)
                                     for x, y in holes)) for z in (20, 6)]
        m = bs._pose(bs._spin(bs._unit([1, 2, 3]), .41), (13, 21, -7))
        n = bs._pose(bs._spin(bs._unit([1, 5, 0]), .79), (-22, 17, -6))
        parts = {"a": relocated(a, m), "b": relocated(b, n)}
        r = solve(parts, [instance("a", 0), instance("b", 1)], "anonymous")
        loc = bs._inv(m) @ bs._read(r["instances"][1]["matrix"]) @ n
        np.testing.assert_allclose(loc[:3, :3], np.eye(3), atol=1.e-7)
        np.testing.assert_allclose(abs(loc[:3, 3]), [0, 0, 13], atol=1.e-7)

    def test_no_evidence_or_bad_input(self):
        p = {"a": part((10, 10, 10)), "b": part((5, 4, 3))}
        rows = [instance("a", 0), instance("b", 1, (103, 16, 0))]
        self.assertEqual(solve(p, rows)["stats"]["methods"], {"connected": 2})
        r = solve(p, rows, "anonymous")["instances"][-1]
        self.assertEqual(r["status"], "unresolved")
        self.assertEqual(rows[-1]["matrix"], r["matrix"])
        with self.assertRaises(ValueError):
            solve(p, rows*2)
        rows[-1]["matrix"][0] = -1
        with self.assertRaises(ValueError):
            solve(p, rows, "named")


if __name__ == "__main__":
    unittest.main()
