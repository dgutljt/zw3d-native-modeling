"""Offline checks of section input and one-sketch hole grouping."""
import unittest
import features
import freeform


def _expand(op):
    steps = []
    freeform.expand(op, lambda *args: steps.append(args))
    return steps


class FreeformTests(unittest.TestCase):
    def test_combine_native_steps(self):
        section = [[-3, 0], [-3, 20], [1, 20, 2, 19], [3, 20], [3, 0], [-3, 0]]
        xy = [[0, 0], [1, 0], [1, 1], [0, 1, -.5, .5]]
        centers = [[0, 10], [10, 0], [-9, -3]]
        ops = [dict(kind="revolve", points=section),
               dict(kind="extrude", z=2, length=3, points=xy),
               dict(kind="hole_group", centers=centers, z=-4, length=8, d=4)]
        info = features.plan(dict(name="盘", material="45钢", operations=ops))
        steps = info["steps"]
        self.assertEqual([s["kind"] for s in steps], [5, 6, 7])
        self.assertEqual([s["cut"] for s in steps], [False, False, True])
        self.assertEqual(steps[0]["points"], section[:-1])
        self.assertEqual(steps[1]["points"], xy)
        self.assertEqual(steps[2]["args"], [-4, 8, 2])
        self.assertEqual(steps[2]["points"], centers)
        self.assertEqual(len(section), 6)
        with self.assertRaises(ValueError):
            features.plan(dict(name="盘", material="45钢", operations=[ops[-1]]))

    def test_sections_and_arc_direction(self):
        good = [[0, 1, 2, 3], [4, 1], [4, 0], [0, 0]]
        self.assertEqual(_expand(dict(kind="revolve", points=good, cut=True))[0],
                         (5, [], True, good))
        for bad in ([[0, 1, .4, .2], [4, 1], [4, 3], [0, 3]],
                    [[4, 1, .4, .2], [0, 1], [0, 3], [4, 3]],
                    [[0, 0, 1, 1], [2, 2], [2, 0]], [[0, 0], [1, -1], [2, 1]],
                    [[0, 1], [1, 1], [2, 1]], [[0, 0], [1, 1], [0, 0]],
                    [[0, 0], [1, 1], [1, 1], [1, 2]], [[0, 0], [1, 1], [2, True]]):
            with self.subTest(points=bad), self.assertRaises(ValueError):
                _expand(dict(kind="revolve", points=bad))

    def test_group_and_extrusion_dimensions(self):
        group = dict(kind="hole_group", centers=[[0, 0], [4, 0]], d=3, z=-3, length=8)
        for change in [dict(centers=[]), dict(centers=[[2, 3, 4]]), dict(cut=False),
                       dict(d=4), dict(length=0), dict(extra=True), dict(z=float("nan"))]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                _expand(dict(group, **change))
        with self.assertRaises(ValueError):
            _expand(dict(kind="extrude", points=[[0, 0], [1, 2], [-1, 2]], z=0, length=-1))


if __name__ == "__main__":
    unittest.main()
