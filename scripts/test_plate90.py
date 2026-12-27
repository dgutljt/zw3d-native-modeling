"""Synthetic plate logs only. Never start CAD or invoke the toolchain."""
from contextlib import redirect_stdout
from io import StringIO
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import handoff83
import plate90 as plate


BASE = "--size 120 80 12".split()
PAIR = BASE + "--hole -28 0 12 --hole 28 14 10".split()


def plan(*argv):
    return plate.plan(plate.parser().parse_args(argv))


def sample(stage, v):
    """Model two independent through holes without consulting the production geometry helpers."""
    L, W, T = (v[key] for key in ("plateL", "plateW", "plateT"))
    holes = [(v[k+"X"], v[k+"Y"], v[k+"D"]/2) for k in ("hole", "hole2") if k+"X" in v]
    vol = T * (L*W - math.pi*sum(r*r for x, y, r in holes))
    rows = [["stage83", stage]]
    for k, x in v.items():
        rows.append(["var83", stage, k, str(x), str(x)])
    for i in range(1 + len(holes)):
        rows.append(["feature83", stage, str(i+1), "FtAllExt", "0", "0"])
    rows.append(["solid83", stage, str(1+len(holes)), "0", str(vol),
                 *map(str, (-L/2, -W/2, 0, L/2, W/2, T))])
    for i, (x, y, r) in enumerate(holes):
        rows.append(["cyl83", stage, str(30+i), *map(str, (x, y, r, 0, T, -1))])
    return rows


def records(p):
    old, v = p["previous"], p["values"]
    if old:
        rows = sample("before", old)
        rows.extend(["set83", k, str(old[k]), str(x)] for k, x in p["changes"].items())
    else:
        rows = [["section_constraint", "1", "3", "0", "0"] for _ in range(len(v)//3)]
    rows.extend(sample("nominal", v))
    for k, x in p["trials"].items():
        rows.append(["set83", k, str(v[k]), str(x)])
        rows.extend(sample(k, {**v, k: x}))
    if p["trials"]:
        rows.extend(sample("restored", v))
    return rows


def fake_sdk(run, *job):
    p = json.loads((run/"plan.json").read_text("utf-8"))
    model = run/"pack"/p["part"]
    if p["previous"]:
        assert model.read_bytes() == b"synthetic"
        model.write_bytes(b"edited")
    else:
        model.write_bytes(b"synthetic")
    if p["step"]:
        model.with_suffix(".stp").write_bytes(b"step")
    return records(p)


class PlateTests(unittest.TestCase):
    def test_preview_and_holes(self):
        for n in range(3):
            args = PAIR[:4+n*4]
            p = plan(*args)
            self.assertFalse(p["trials"])
            self.assertIn(f"PLATE90_HOLES {n}", plate.header(p, repr))
            shot = plate.verify(records(p), p)["nominal"]
            self.assertEqual(len(shot["cylinders"]), n)
            self.assertEqual(shot["bounds_mm"], [-60., -40., 0., 60., 40., 12.])
        with patch("native.build", side_effect=AssertionError), redirect_stdout(StringIO()):
            plate.main(PAIR)
        self.assertEqual(plan(*BASE, "--hole", "0", "0", "8")["values"]["holeX"], 0)

    def test_clearance_and_unrecognized_changes(self):
        for args in [PAIR + ["--hole", "1", "1", "6"], BASE + ["--hole", "0", "-34", "12"],
                     BASE + ["--hole", "-55", "0", "10"], PAIR + ["--trial", "hole2Y=-38"],
                     PAIR + ["--trial", "hole2X=0,hole2X=2"], BASE + ["--trial", "holeX=0"],
                     PAIR + ["--set", "plateT=18"], BASE + ["--material", "../steel"],
                     BASE + ["--title", "CoN"], BASE + ["--title", "../板件"],
                     BASE + ["--hole", "0", "0", "0"], ["--size", "45", "60", "0.0001"],
                     BASE + "--hole 12 0 12 --hole 0 0 12".split()]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                plan(*args)

    def test_trials_and_geometry(self):
        p = plan(*PAIR, "--trial", "holeX=0,hole2Y=-20,holeD=16,plateT=16")
        stages = plate.verify(records(p), p)
        self.assertEqual(stages["plateT"]["cylinders"]["hole1"]["z_mm"], [0, 16])
        self.assertEqual(stages["holeX"]["cylinders"]["hole1"]["xy_mm"], [0, 0])
        self.assertEqual(stages["restored"], stages["nominal"])
        for marker, col, bad in [(("cyl83", "holeX", "30"), 3, "-28"),
                                 (("cyl83", "hole2Y", "31"), 4, "14"),
                                 (("cyl83", "plateT", "31"), 7, "12"),
                                 (("cyl83", "holeD", "30"), 5, "6"),
                                 (("section_constraint",), 3, "1"),
                                 (("feature83", "nominal"), 4, "1")]:
            rows = records(p)
            next(r for r in rows if tuple(r[:len(marker)]) == marker)[col] = bad
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                plate.verify(rows, p)

    def test_local_code_page_before_build(self):
        import native
        with patch("native._LOCAL_CODEC", "cp1252"), patch("native.build") as build:
            self.assertEqual(native.local_bytes("Plate-A"), b"Plate-A")
            with self.assertRaisesRegex(RuntimeError, "ASCII"):
                native.literal("定位板")
            with tempfile.TemporaryDirectory() as folder:
                out = Path(folder)/"plate"
                with self.assertRaisesRegex(RuntimeError, "本机编码"):
                    plate.main([*PAIR, "--title", "定位板", "--material", "Q235", "--execute", "--out", str(out)])
                self.assertFalse(out.exists())
                build.assert_not_called()
        with patch("native._LOCAL_CODEC", "cp936"):
            self.assertEqual(native.local_bytes("定位板").decode("cp936"), "定位板")
            with self.assertRaisesRegex(RuntimeError, "本机编码"):
                native.local_bytes("NUL\x00end")

    @patch("native._LOCAL_CODEC", "cp936")
    def test_transfer_and_direct_edits(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()), \
                patch("native.build", return_value=()), patch("native.execute", side_effect=fake_sdk):
            base, copy, edit = [Path(folder)/leaf for leaf in ("base", "copy", "edit")]
            plate.main([*PAIR, "--title", "定位板", "--material", "Q235", "--step", "--execute", "--out", str(base)])
            b = handoff83.Bundle(base)
            self.assertIn("--plate", b.inspect())
            b.export(copy)
            self.assertIn("--plate", handoff83.Bundle(copy).inspect())
            self.assertFalse((copy/"pack"/"定位板.stp").exists())
            args = ["--next", str(copy)]
            self.assertEqual(plan(*args)["action"], "unchanged")
            with self.assertRaises(ValueError):
                plan(*args, "--hole", "1", "1", "6")
            edits = args + ["--set", "plateL=136,plateT=16,holeX=0,hole2Y=-16"]
            p = plan(*edits)
            self.assertEqual(p["action"], "edit")
            self.assertEqual(p["material"], "Q235")
            self.assertEqual(p["part"], "定位板.Z3PRT")
            self.assertIn("editCount83=4", plate.header(p, repr))
            plate.main([*edits, "--out", str(edit), "--step", "--execute"])
            self.assertEqual(plate.previous(edit)[1], p["values"])
            self.assertEqual(plate.previous(copy)[1], p["previous"])
            path = edit/"verified.json"
            data = json.loads(path.read_text("utf-8"))
            data["parts"]["定位板"]["nominal"]["cylinders"]["hole1"]["xy_mm"][0] = -2
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(ValueError):
                plate.previous(edit)
            (copy/"pack"/"定位板.Z3PRT").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                plan(*edits)


if __name__ == "__main__":
    unittest.main()
