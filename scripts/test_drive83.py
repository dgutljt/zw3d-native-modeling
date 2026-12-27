"""Offline coverage of the parametric disk. No SDK or CAD session."""
import contextlib
import io
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import config82
import drive83 as disk
import quick
from test_drive83_check import sample


def plan(*args):
    return disk.plan(disk.parser().parse_args(args))


def read(stage, v):
    # Synthetic single-part records. The independent sample describes the compact profile.
    rows = [["stage83", stage]]
    for k, x in disk.drivers(v).items():
        rows.append(["var83", stage, k, str(x), str(x)])
    for line in sample():
        line[1] = stage
        if line[0] == "solid83":
            line[4] = str(math.pi*(48484 - (v["centerD"]**2 - 32**2)*6))
        if line[0] == "cyl83":
            if line[2] == "100":
                line[5] = str(v["centerD"]/2)
            if int(line[2]) >= 103:
                for i in [3, 4]:
                    line[i] = str(float(line[i])*v["pcd"]/88)
        rows.append(line)
    return rows


class Drive83Tests(unittest.TestCase):
    def test_profiles(self):
        for profile, count in [("compact", 9), ("adapter", 14)]:
            self.assertFalse(plan("--profile", profile)["trials"])
            data = plan("--profile", profile, "--trial", "all")
            current = disk.drivers(data["values"])
            self.assertEqual(len(current), count)
            self.assertEqual(current.keys(), data["trials"].keys())
            self.assertFalse(set(current) & disk.STRUCTURE)
            for k, x in data["trials"].items():
                self.assertNotEqual(current[k], x)
                disk.validate({**data["values"], k: x}, profile)
            header = disk.header(data, repr)
            self.assertEqual("#define DRIVE83_ADAPTER" in header, profile == "adapter")
            self.assertIn(f"trialCount83={count}", header)
            self.assertNotIn('"holeCount"', header)
            self.assertNotIn('"angleDeg"', header)

    def test_named_inputs(self):
        p = plan("--set", "中心孔=34，止口直径=55;止口高度=12",
                 "--set", "PCD=90,孔数=8,首角=-30", "--trial", "pcd=91,盘厚=16")
        self.assertEqual(p["values"], dict(disk.DEFAULTS["compact"], centerD=34, hubD=55,
                                           hubH=12, pcd=90, holeCount=8, angleDeg=-30))
        self.assertEqual(p["trials"], dict(pcd=91, plateT=16))
        p = plan("--profile", "adapter", "--set", "止口直径=29.6")
        self.assertEqual(p["values"]["pilotD"], 29.6)
        self.assertEqual(p["values"]["hubD"], 56)

    def test_invalid_dimensions(self):
        for item in ("centerD=52", "hubD=74", "holeCount=2", "holeCount=6.5",
                     "pcd=106", "pcd=66", "holeCount=36", "outerD=90", "holeD=14",
                     "cboreDepth=14", "plateT=5", "ANGLEDEG=361", "angleDeg=nan", "plateT=0",
                     "pcd=1e5", "pcd=87.9999", "pcd=80,PCD=88", "centerD=34,中心孔=34",
                     "pilotH=3", "unknown=5", "holeD=8;#include", "outerD=NaN", ""):
            with self.subTest(item=item), self.assertRaises(ValueError):
                plan("--set", item)
        for item in ("pilotD=22", "pilotD=76", "hubC=5", "hubC=4,boreC=14", "rimC=5"):
            with self.subTest(item=item), self.assertRaises(ValueError):
                plan("--profile", "adapter", "--set", item)
        # These three dimensions fit as a group. A Ø33 trial alone would cross the original rim.
        plan("--set", "cboreD=33,outerD=126,pcd=90")
        for item in ("centerD=32", "angleDeg=10", "holeCount=8", "cboreD=33,outerD=126,pcd=90"):
            with self.subTest(item=item), self.assertRaises(ValueError):
                plan("--trial", item)

    def test_preview_never_calls_native(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)/"plan"
            with patch("native.build", side_effect=AssertionError), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(disk.main(["--out", str(out)]), 0)
            self.assertFalse(out.exists())

    def test_trial_isolation(self):
        data = plan("--trial", "centerD=34,pcd=92")
        v = data["values"]
        rows = read("nominal", v)
        for k, x in data["trials"].items():
            rows.append(["set83", k, str(v[k]), str(x)])
            rows += read(k, {**v, k: x})
        rows += read("restored", v)
        proof = disk.verify(rows, data)
        self.assertEqual(proof["nominal"], proof["restored"])
        self.assertEqual(proof["pcd"]["volume_mm3"], proof["nominal"]["volume_mm3"])
        self.assertEqual(proof["pcd"]["cylinders"]["hole1"]["xy_mm"], [46., 0.])
        for tag in ("set83", "stage83", "var83"):
            with self.assertRaises(ValueError):
                disk.verify([r for r in rows if r[0] != tag], data)
        next(r for r in rows if r[:3] == ["var83", "pcd", "centerD"])[3] = "34"
        with self.assertRaises(ValueError):
            disk.verify(rows, data)

    def test_resume_rebuild_and_record_binding(self):
        data = plan("--trial", "none")
        v = data["values"]
        nominal = disk.verify(read("nominal", v), data)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root/"pack").mkdir()
            src = root/"pack"/data["part"]
            src.write_bytes(b"offline test fixture")
            record = dict(drive83=1, profile="compact", passed=True, reopened=True, values=v,
                          requested_mm=disk.drivers(v), parts={src.stem: nominal},
                          files_sha256={src.name: disk.digest(src)})
            meta = root/"verified.json"
            meta.write_text(json.dumps(record), encoding="utf8")
            old = ("--next", str(root))
            self.assertEqual(plan(*old)["action"], "unchanged")
            patch_data = plan(*old, "--set", "centerD=34,pcd=92")
            self.assertEqual(patch_data["action"], "edit")
            self.assertFalse(patch_data["trials"])
            self.assertIn("editCount83=2", disk.header(patch_data, repr))
            rows = read("before", v) + [["set83", "centerD", "32", "34"],
                                       ["set83", "pcd", "88", "92"]] + read("nominal", patch_data["values"])
            proof = disk.verify(rows, patch_data)
            self.assertIn("baseline", proof)
            self.assertNotIn("before", proof)
            self.assertEqual(quick._readbacks([root])[disk.digest(src)]["centerD"]["value"], 32)
            with self.assertRaises(ValueError):
                plan(*old, "--set", "holeCount=8")
            rebuild = plan(*old, "--set", "holeCount=8", "--rebuild")
            self.assertEqual(rebuild["action"], "rebuild")
            self.assertIn("editCount83=0", disk.header(rebuild, repr))
            with self.assertRaises(ValueError):
                plan(*old, "--set", "plateT=16", "--rebuild")
            v["angleDeg"] = 2
            meta.write_text(json.dumps(record), encoding="utf8")
            with self.assertRaises(ValueError):
                plan(*old)
            v["angleDeg"] = 0
            meta.write_text(json.dumps(record), encoding="utf8")
            src.write_bytes(b"external change")
            with self.assertRaises(ValueError):
                plan(*old)

    def test_config_columns(self):
        p = plan()
        keys = list(disk.drivers(p["values"]))
        cols, rows = config82.parse_rows("A:" + ",".join(str(p["values"][k]) for k in keys)
                                         + ";B=A:centerD=34,pcd=92,plateT=16", keys)
        self.assertEqual(cols, keys)
        self.assertEqual(rows["B"]["centerD"], 34)
        self.assertEqual(rows["B"]["cboreDepth"], 6)


if __name__ == "__main__":
    unittest.main()

