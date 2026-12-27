"""Local fixture tests. No native application or installed skill required."""
import contextlib
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import language83_module as lang
import modules82 as mod


class ModuleLanguageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write()

    def write(self, driver="SeatII", n=4, compressed=True, seed=None, z=-1, offset=0):
        # A transferred module, with intentionally obsolete source IDs.
        bore = dict(kind="bore", variable=driver, base=[20, -8, -1], length=12, d=142)
        ops = [bore]
        seed = seed or [(70, -4), (79.1, -4), (79.1, 4), (70, 4)]
        for i in range(n):
            a = i * math.tau / n + offset
            c, s = math.cos(a), math.sin(a)
            xy = [[20 + c*x - s*y, -8 + s*x + c*y] for x, y in seed]
            ops.append(dict(kind="extrude", points=xy, z=z, length=12, cut=True))
        self.group = dict(format=1, source="母件", ids=list(range(68, 69+n)),
                          origin=[20, -8, 0], ops=ops)
        box = dict(kind="box", min=[-100, -100, 0], size=[200, 200, 10])
        self.src = dict(name="检修座", material="待定", operations=[box])
        self.src = mod.apply(self.src, self.group, self.group["origin"], None, n if compressed else 0)
        self.save()

    def save(self):
        (self.root / "input.json").write_text(json.dumps([self.src]), encoding="utf-8-sig")
        (self.root / "module.json").write_text(json.dumps(self.group), encoding="utf8")

    def seat(self):
        base = self.src["operations"][0]
        seat = dict(kind="revolve_at", origin=[1, 2, 0],
                    points=[[0, 0], [0, 36], [5, 35], [5, 0]])
        a = dict(kind="rib", start=[2, 0], end=[12, 0], width=7, z=0,
                 height=-20, root=2, tip=1)
        b = dict(a, start=[2, 20], end=[12, 20])
        self.group.update(ops=[seat, a, b], ids=[11, 12, 15])
        self.src["operations"] = [base, seat, base, a, base, base, b]
        self.save()

    def test_seat_content_not_donor_ids(self):
        self.seat()
        words = "外半径加0.2，筋宽改为8.5，根圆角改为3.6"
        argv = lang.rewrite(self.root, words)
        self.assertEqual(argv[-4:], ["--replace", "2,4,7", "--say", words])
        changed = mod.apply(self.src, mod.tune(self.group, argv[-1]), self.group["origin"], argv[-3])
        after = changed["operations"]
        self.assertEqual([i for i, (a, b) in enumerate(zip(self.src["operations"], after)) if a != b],
                         [1, 3, 6])
        self.assertEqual([p[1] for p in after[1]["points"]], [0, 36.2, 35.2, 0])
        for rib in (after[3], after[6]):
            self.assertEqual((rib["width"], rib["height"], rib["root"], rib["tip"]), (8.5, -20, 3.6, 1))
        self.assertIn("外半径 35～36", lang.describe(self.root))
        self.assertIn("根圆角 2", lang.describe(self.root, "筋"))
        self.assertNotIn("筋宽", lang.describe(self.root, "座"))

    def test_seat_ambiguity_and_stale_input(self):
        for issue in ("duplicate", "missing", "order"):
            self.seat()
            target = self.src["operations"]
            if issue == "duplicate":
                target.append(target[3])
            elif issue == "missing":
                target.pop()
            else:
                target[3], target[6] = target[6], target[3]
            self.save()
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                lang.rewrite(self.root, "筋宽改到8.5")
            with self.assertRaises(ValueError):
                lang.describe(self.root, "筋")
        self.seat()
        for text in ("筋宽改到8.5，额外增加孔", "筋宽改到8.5，筋宽改为8", "外半径改到25"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                lang.rewrite(self.root, text)

    def test_preview_and_focus(self):
        argv = lang.rewrite(self.root, "二轴座孔改为144，四向槽深不变")
        self.assertEqual(argv, ["--module", "--use", str(self.root / "module.json"),
                               "--on", str(self.root), "--replace", "2-4",
                               "--diameter", "144", "--polar", "4"])
        with patch.object(mod, "part", return_value=self.src), \
                patch("model_job.build", side_effect=AssertionError), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            mod.main(argv[1:])
        self.assertIn("4 向原生阵列", out.getvalue())
        for key in ("", "二轴座孔", "槽深", "槽", "SeatII"):
            result = lang.describe(self.root, key)
            self.assertIn("槽深 8.1 mm", result)
            self.assertIn("SeatII Ø142", result)

    def test_other_counts_and_uncompressed(self):
        self.write(n=6, compressed=False, offset=0.33)
        cmd = lang.rewrite(self.root, "保持六向槽深，把第2轴座孔的直径从142改到Φ144.125毫米。")
        self.assertEqual(cmd[-6:], ["--replace", "2-8", "--diameter", "144.125", "--polar", "6"])
        self.assertIn("槽深 8.1 mm", lang.describe(self.root))
        self.write(n=2)
        self.assertEqual(lang.rewrite(self.root, "SeatⅡ=143")[-1], "2")

    def test_transfer_uses_actual_driver(self):
        self.write(driver="PortD")
        self.assertEqual(lang.rewrite(self.root, "portd 改成 146 mm，4向槽深保持不变")[-3], "146")
        for text in ("二轴座孔改为144", "PortD20", "座孔改为14 4"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                lang.rewrite(self.root, text)

    def test_refuse_ambiguous_or_incomplete_edits(self):
        for text in ("三轴座孔改为144", "二轴座孔改为144，六向槽深不变", "座孔144，筋高不变",
                     "座孔144，槽深变为5", "座孔144，座孔145", "槽深保持不变", "座孔改为0",
                     "SeatII改为142", "座孔从1424", "座孔从140改到144", "座孔1.0001", "座孔1"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                lang.rewrite(self.root, text)

    def test_reject_wrong_geometry(self):
        for seed in ([(70, 0), (79, 0), (79, 8), (70, 8)],      # Offset from radius
                     [(72, -4), (79, -4), (79, 4), (72, 4)],  # Detached
                     [(62, -4), (69, -4), (69, 4), (62, 4)]): # Inside bore
            with self.subTest(seed=seed), self.assertRaises(ValueError):
                self.write(seed=seed)
                lang.rewrite(self.root, "座孔144")
        self.write(z=20)
        with self.assertRaises(ValueError):
            lang.rewrite(self.root, "座孔144")

    def test_refuse_stale_geometry_and_multiple_hits(self):
        for field in ("count", "pcd", "variable", "points", "duplicate"):
            self.write()
            ops = self.src["operations"]
            if field in ("count", "pcd"):
                ops[-1][field] += 1
            elif field == "variable":
                ops[1][field] = "SeatI"
            elif field == "points":
                self.group["ops"][-1]["points"][0][0] += 1
            else:
                ops.extend(ops[1:])
            self.save()
            with self.subTest(field=field), self.assertRaises(ValueError):
                lang.rewrite(self.root, "座孔144")


if __name__ == "__main__":
    unittest.main()
