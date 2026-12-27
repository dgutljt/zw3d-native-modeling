"""Synthetic feature-only joint tests. No CAD, geometry files or known poses."""
import unittest

from importlib.util import find_spec
if find_spec("numpy"):
    import numpy as np
    import blind_solver as bs
    from fit_joints import propose


def band(x, y, lo, hi, d, inner=True, full=True):
    return dict(center=[x, y, (lo+hi)/2], axis=[0, 0, 1], d=d,
                length=hi-lo, side="inner" if inner else "outer", full=full)


def end(z, side, area=100.):
    return dict(center=[0, 0, z], normal=[0, 0, side], area=area)


def part(cylinders, planes=(), origin=(0, 0, 0), frame=None, sym="none"):
    m = np.eye(4) if frame is None else frame
    r = m[:3, :3]
    data = dict(center=bs._at(m, origin), com=bs._at(m, origin), size=[80, 80, 30],
                cylinders=[dict(c, center=bs._at(m, c["center"]), axis=r @ c["axis"])
                           for c in cylinders],
                planes=[dict(f, center=bs._at(m, f["center"]), normal=r @ f["normal"])
                        for f in planes], symmetry=dict(kind=sym))
    return bs._Part(dict(features=data), False)


def frames():
    yield np.eye(4), np.eye(4)
    yield (bs._pose(bs._spin(bs._unit([1, 2, -3]), .93), [12, -20, 3]),
           bs._pose(bs._spin(bs._unit([2, -3, 1]), 2.17), [-5, 11, 30]))
    yield (bs._pose(bs._spin(np.array([0, 1, 0]), np.pi/2), [0, 90, 40]),
           bs._pose(bs._spin(np.array([1, 0, 0]), np.pi), [0, 0, -10]))


@unittest.skipUnless(find_spec("numpy"), "NumPy required for geometric joints")
class JointTest(unittest.TestCase):
    def test_staggered_lands_need_both_pitch_and_depth(self):
        for a, b in frames():
            support = part([band(0, 0, -8, 0, 4), band(17, 0, -5, 3, 8)],
                           [end(0, 1), end(3, 1)], frame=a)
            for step in (3, 2):
                plug = part([band(0, 0, -4, 0, 4, False),
                             band(17, 0, step-4, step, 8, False)],
                            [end(0, -1), end(step, -1)], frame=b)
                rigid = [m for _, why, m in propose(support, plug) if why == "joint_register"]
                if step == 3:
                    self.assertEqual(len(rigid), 1)
                    np.testing.assert_allclose(rigid[0], a @ bs._inv(b), atol=1.e-7)
                else:
                    self.assertEqual(rigid, [])

    def test_coplanar_conflicting_boss_vetoes_hole_chord(self):
        holes = [band(x, 0, -10, 0, d) for x, d in [(0, 4), (10, 9), (25, 6)]]
        support = part(holes, [end(0, 1)])
        plate = part([band(0, 0, 0, 10, 4), band(10, 0, 0, 10, 9),
                      band(25, 0, -5, 0, 8, False)], [end(0, -1)])
        self.assertFalse(any(why == "joint_group" and np.allclose(m, np.eye(4))
                             for _, why, m in propose(support, plate)))

    def test_off_axis_register_and_chamfered_mouth(self):
        # Two distinct screws and a pilot on an asymmetric flange. The bore
        # ends are chamfered, so joining band endpoints would leave a gap.
        holes = [(7, 15, 4), (4, -11, 6)]
        support = [band(x, y, -10, -.12, d+.3) for x, y, d in holes]
        support.append(band(-6, 3, -8, -.18, 9.01))
        plate = [band(x, y, .15, 5, d) for x, y, d in holes]
        plate.extend([band(-6, 3, -4, 0, 9, False), band(-6, 3, 0, 5, 15, False)])
        for a, b in frames():
            s = part(support, [end(0, 1)], (0, 0, -5), a)
            p = part(plate, [end(0, -1)], (0, 0, 2), b)
            for left, right, target in [(s, p, a @ bs._inv(b)), (p, s, b @ bs._inv(a))]:
                hits = propose(left, right)
                self.assertEqual(hits[0][1], "joint_register")
                np.testing.assert_allclose(hits[0][2], target, atol=1.e-7)
                self.assertEqual([v[0] for v in hits], sorted([v[0] for v in hits], reverse=True))
                for _, _, m in hits:
                    np.testing.assert_allclose(m @ bs._inv(m), np.eye(4), atol=1.e-7)
                    self.assertAlmostEqual(np.linalg.det(m[:3, :3]), 1.)

    def test_hole_group_faces_and_pitch(self):
        holes = [(1, 1, 5), (10, 0, 4), (2, 15, 6)]
        for a, b in frames():
            base = part([band(x, y, -5, -.2, d) for x, y, d in holes],
                        [end(0, 1)], (0, 0, -2), a)
            cover = part([band(x, y, .1, 10, d+.2) for x, y, d in holes],
                         [end(0, -1)], (0, 0, 5), b)
            score, why, m = propose(base, cover)[0]
            self.assertEqual(why, "joint_group")
            self.assertGreater(score, 74.)
            np.testing.assert_allclose(m, a @ bs._inv(b), atol=1.e-7)

    def test_counterbore_head_and_multilayer(self):
        bolt = [band(0, 0, -15, 0, 5, False), band(0, 0, 0, 4, 9, False)]
        for a, b in frames():
            screw = part(bolt, [end(0, -1)], (0, 0, -3), b, "axial")
            base = part([band(0, 0, 0, 4, 10), band(0, 0, -6, 0, 5.4),
                         band(0, 0, -12, -7, 5.4)],
                        [end(0, 1), end(-12, -1)], frame=a)
            _, why, m = propose(base, screw)[0]
            self.assertEqual(why, "joint_stack")
            local = bs._inv(a) @ m @ b
            np.testing.assert_allclose(local[:3, 3], 0., atol=1.e-7)
            np.testing.assert_allclose(local[:3, 2], [0, 0, 1], atol=1.e-7)

    def test_shoulder_with_bearing(self):
        ring = part([band(0, 0, 0, 5, 12), band(0, 0, 0, 5, 18, False)],
                    [end(0, -1), end(5, 1)], (0, 0, 2.5), sym="axial")
        shaft = part([band(0, 0, -4, 0, 16, False), band(0, 0, 0, 12, 12, False)],
                     [end(0, 1)], sym="axial")
        hits = propose(shaft, ring)
        self.assertTrue(hits)
        self.assertTrue(all(why == "joint_shoulder" for _, why, _ in hits))
        self.assertTrue(all(abs(bs._at(m, ring.com)[2]-2.5) < .001 for _, _, m in hits))

    def test_same_length_is_not_two_layers(self):
        shaft = part([band(0, 0, -5, 0, 7, False), band(0, 0, 0, 2, 10, False)])
        sleeve = part([band(0, 0, -5, 0, 7), band(0, 0, -5, 0, 7.3)], [end(0, 1)])
        self.assertEqual(propose(sleeve, shaft)[0][1], "joint_shoulder")

    def test_transverse_flat_resolves_roll_modulo_half_turn(self):
        flat = dict(normal=[0, 1, 0], center=[0, 5, 0], area=25.)
        for a, b in frames():
            base = part([band(0, 0, -6, 0, 8)], [end(0, 1), flat], frame=a)
            pin = part([band(0, 0, -5, 0, 8, False), band(0, 0, 0, 4, 14, False)],
                       [end(0, -1), flat], frame=b)
            choices = [bs._inv(a) @ m @ b for _, _, m in propose(base, pin)]
            self.assertTrue(any(np.allclose(m, np.eye(4), atol=1.e-7) for m in choices))
            self.assertTrue(all(abs(m[1, 1]) > .999999 for m in choices))

    def test_no_recess_penetration_or_blocked_shank(self):
        screw = part([band(0, 0, -10, 0, 6, False), band(0, 0, 0, 4, 11, False)])
        for obstacle in (band(0, 0, 0, 5, 9), band(0, 0, -10, -5, 4)):
            host = part([band(0, 0, -5, 0, 6.3), obstacle], [end(0, 1)])
            for _, _, m in propose(host, screw):
                self.assertFalse(abs(m[2, 3]) < .01 and m[2, 2] > .99)

    def test_no_invented_seat_or_recounted_counterbore(self):
        free = part([band(0, 0, 0, 8, 5, False)], [end(0, -1), end(8, 1)])
        bore = part([band(0, 0, 0, 5, 5), band(0, 0, 5, 7, 8)], [end(0, -1)])
        self.assertEqual(propose(bore, free), [])
        self.assertEqual(propose(bore, bore), [])
        self.assertEqual(propose(part([]), free), [])

    def test_bounded_distinct_results(self):
        plate = part([band(10*i, 10*j, -6, 0, 4.2) for i in range(10) for j in range(10)],
                     [end(0, 1, 10000.), end(-6, -1, 10000.)])
        pin = part([band(0, 0, -5, 0, 4, False), band(0, 0, 0, 1, 7, False)])
        hits = propose(plate, pin)
        self.assertEqual(len(hits), 64)
        self.assertEqual(len({tuple(m.round(5).flat) for _, _, m in hits}), len(hits))


if __name__ == "__main__":
    unittest.main()
