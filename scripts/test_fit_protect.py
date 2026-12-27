"""Pure synthetic geometry. No models, reference placements or CAD interfaces."""
from importlib.util import find_spec
import json
import unittest

if find_spec("numpy"):
    import numpy as np
    import blind_solver as bs
    import fit_protect as fp


def band(d, length, inner=False, x=0.):
    return dict(center=[x, 0., 0.], axis=[0., 0., 1.], d=d, length=length,
                side="inner" if inner else "outer")


def shape(size, *bands):
    return bs._Part(dict(features=dict(center=[0., 0., 0.], size=size,
                                       cylinders=bands)), False)


def rack():
    slots = (-50., -25., 0., 25., 50.)
    host = shape([140, 60, 10], *(band(8, 10, True, x) for x in slots))
    peg = shape([8, 8, 10], band(8, 10))
    return [bs._Placed("p", host, bs._pose())] + [
        bs._Placed("q", peg, bs._pose(t=(x, 0, 0))) for x in slots]


def move(p, m):
    return bs._Placed(p.part, p.g, m @ p.m)


@unittest.skipUnless(find_spec("numpy"), "NumPy required for geometry fitting")
class TestFitProtect(unittest.TestCase):
    def test_islands_on_parallel_stations_are_not_spare_parts(self):
        frame=rack()
        cap=bs._Placed("cap",shape([14,14,4],band(8,4,True),band(14,4)),bs._pose(t=[0,0,5]))
        stem=bs._Placed("stem",shape([8,8,14],band(8,14)),bs._pose())
        for x in (260,420):
            frame.extend(move(p,bs._pose(t=[x,0,0])) for p in [stem,cap])
        result=fp.protect(frame)
        self.assertEqual(result["locked"],set(range(len(frame))))
        self.assertFalse(result["groups"])
        self.assertFalse(result["suspect"])

    def test_keep_whole_and_ambiguous(self):
        frame = rack()
        distant = bs._pose(t=(900, -200, 5))
        for items in ([], frame[:1], frame, frame + [move(p, distant) for p in frame],
                      [frame[0], move(frame[1], distant)]):
            result = fp.protect(items)
            self.assertEqual(result["locked"], set(range(len(items))))
            self.assertFalse(result["suspect"] or result["groups"])
            json.dumps(result["evidence"], allow_nan=False)
        self.assertFalse(fp.accept(1, frame[2], frame, fp.protect(frame), "peer_slot"))

    def test_arbitrary_displacement_and_frame(self):
        rng = np.random.default_rng(112)
        for _ in range(30):
            def transform():
                z = bs._unit(rng.normal(size=3))
                return bs._pose(bs._spin(z, rng.uniform(-3, 3)),
                                500*bs._unit(rng.normal(size=3)))
            root = transform()
            items = [move(p, root) for p in rack()]
            correct = items[3]
            items[3] = move(correct, root @ transform() @ bs._inv(root))
            initial = np.array([p.m.copy() for p in items])
            proof = fp.protect(items)
            self.assertEqual(proof["suspect"], {3})
            self.assertEqual(proof["locked"], {0, 1, 2, 4, 5})
            self.assertTrue(fp.accept(3, correct, items, proof, "axis_fit"))
            self.assertFalse(fp.accept(3, items[2], items, proof, "peer_slot"))
            shift = bs._pose(t=(0, 2, 0))
            self.assertFalse(fp.accept(3, move(correct, shift), items, proof, "array_gap"))
            np.testing.assert_array_equal(initial, [p.m for p in items])

    def test_skew_repeated_and_unfamiliar(self):
        items = rack()
        correct = items[3]
        tilt = bs._pose(bs._spin(bs._unit([1, -3, 2]), .91), [2, -4, 1])
        items[3] = move(correct, tilt)
        other = bs._pose(bs._spin(bs._unit([-1, -1, 3]), 1.4), [-37, 0, 1])
        items.append(bs._Placed("r", shape([2, 2, 2], band(2, 2)), other))
        proof = fp.protect(items)
        self.assertEqual(proof["suspect"], {3})
        self.assertTrue(fp.accept(3, correct, items, proof, "peer_slot"))
        mirror = np.diag([-1., 1., 1., 1.])
        self.assertFalse(fp.accept(3, move(correct, mirror), items, proof, "axis_fit"))

    def test_parallel_single_offset_in_large_host(self):
        items = rack()
        correct = items[3]
        items[3] = move(correct, bs._pose(t=(1.2, -3.5, 0)))
        proof = fp.protect(items)
        self.assertEqual(proof["suspect"], {3})
        self.assertTrue(fp.accept(3, correct, items, proof, "array_gap"))
        items[4] = move(items[4], bs._pose(t=(-4, 4, 0)))
        self.assertFalse(fp.protect(items)["suspect"])

    def test_dense_slot_beyond_first_tracks(self):
        xs = 15*np.arange(-25, 26)
        host = shape([800, 50, 10], *(band(8, 10, True, x) for x in xs))
        peg = shape([8, 8, 10], band(8, 10))
        items = [bs._Placed("p", host, bs._pose())] + [
            bs._Placed("q", peg, bs._pose(t=(x, 0, 0))) for x in xs]
        self.assertFalse(fp.protect(items)["suspect"])
        expected = items[-1]
        items[-1] = move(expected, bs._pose(t=(5, 300, 170)))
        proof = fp.protect(items)
        self.assertTrue(fp.accept(51, expected, items, proof, "axis_fit"))

    def test_only_whole_rigid_group(self):
        items = rack()
        items.pop(3)
        shift = bs._pose(bs._spin(bs._unit([2, 4, -1]), -.85), [270, -310, 680])
        stem = bs._Placed("s", shape([8, 8, 14], band(8, 14)), bs._pose(t=[0, 0, 2]))
        cap = bs._Placed("t", shape([14, 14, 4], band(8, 4, True), band(14, 4)),
                         bs._pose(t=[0, 0, 7]))
        items.extend([move(p, shift) for p in (stem, cap)])
        proof = fp.protect(items)
        self.assertEqual(proof["groups"], [[5, 6]])
        self.assertEqual(proof["locked"], set(range(7)))
        self.assertFalse(fp.accept(5, stem, items, proof, "axis_fit"))
        back = bs._inv(shift)
        self.assertTrue(fp.accept_group([5, 6], back, items, proof, "axis_fit"))
        self.assertFalse(fp.accept_group([5], back, items, proof, "axis_fit"))
        self.assertFalse(fp.accept_group([5, 6], bs._pose(), items, proof, "axis_fit"))
        for x in (25., 1.2):
            offset = bs._pose(t=[x, 0, 0]) @ back
            self.assertFalse(fp.accept_group([5, 6], offset, items, proof, "axis_fit"))

    def test_no_group_without_internal_mate(self):
        items = rack()
        for x in (800, 808):
            items.append(move(items[3], bs._pose(t=(x, 0, 0))))
        proof = fp.protect(items)
        self.assertFalse(proof["suspect"] or proof["groups"])

    def test_holes_need_distinct_axes(self):
        items = rack()
        far = bs._pose(t=[10, 90, 500])
        for holes, accepted in [([band(8, 6, True), band(8, 6, True)], False),
                                ([band(8, 6, True, x) for x in (-25, 25)], True)]:
            p = bs._Placed("u", shape([80, 30, 6], *holes), bs._pose(t=[0, 0, 8]))
            case = items + [move(p, far)]
            self.assertEqual(fp.accept(6, p, case, fp.protect(case), "hole_group"), accepted)

    def test_array_label_cannot_override_missing_geometry(self):
        items = rack()
        items[0] = bs._Placed("w", shape([140, 60, 10]), bs._pose())
        expected = items[3]
        items[3] = move(expected, bs._pose(t=[0, 350, -700]))
        proof = fp.protect(items)
        self.assertTrue(fp.accept(3, expected, items, proof, "array_gap"))
        self.assertFalse(fp.accept(3, expected, items, proof, "peer_slot"))
        wrong = move(expected, bs._pose(t=[1., 0, 0]))
        self.assertFalse(fp.accept(3, wrong, items, proof, "array_gap"))


if __name__ == "__main__":
    unittest.main()
