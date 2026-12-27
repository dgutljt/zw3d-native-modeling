"""离线路线、截面、输入与验收回归。仅用合成记录，不运行 CAD。"""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native
import path83 as model


class Path83Tests(unittest.TestCase):
    def setUp(self):
        self.d = model.load(model.DEMO)

    def test_oblique_sections_and_port_lands(self):
        rows = model.profiles(self.d)
        self.assertEqual(len(rows), 11)
        self.assertAlmostEqual(rows[-1]["s"], 62+48+58+math.radians(50)*128+math.radians(35)*116)
        for i, j in ((0, 1), (-1, -2)):
            a, b = rows[i], rows[j]
            self.assertAlmostEqual(math.dist(a["p"], b["p"]), 30)
            for k in ("w", "h", "r", "u", "v", "n"):
                self.assertEqual(a[k], b[k])
        self.assertTrue(all(abs(v) > .1 for v in rows[-1]["n"]))
        self.assertEqual([r["ref"] for r in rows if r.get("mid")], ["一弯", "二弯"])

    def test_named_binding_survives_route_edit(self):
        self.d["sections"]["一弯"] = [69, 51, 11]
        self.d["roll"]["一弯"] = 7
        jobs = model.revisions(self.d, 2, [None, "第1弯半径加30，壁厚增加0.5", "筋高9，出口扭角减2"], True)
        self.assertEqual([j["revision"] for j in jobs], [3, 4, 5])
        self.assertEqual([j["step"] for j in jobs], [False, False, True])
        self.assertEqual([j["design"]["wall"] for j in jobs], [3, 3.5, 3.5])
        fixed = [next(r for r in j["profiles"] if r["ref"] == "一弯") for j in jobs]
        self.assertNotEqual(fixed[0]["p"], fixed[1]["p"])
        for r in fixed:
            self.assertEqual((r["w"], r["h"], r["r"], r["roll"]), (69, 51, 11, 7))
        self.assertEqual(jobs[-1]["profiles"][-1]["roll"], 10)
        self.assertEqual(self.d["route"][1]["arc"][0], 128)

    def test_no_rim_mixed_and_parallel_transport(self):
        self.d.update(route=[{"arc": [110, 90, 90]}], sections={"start": [72, 45], "end": [54]},
                      depth=0, rim=0, bolt=0, ribLen=0, ribHeight=0, ribThick=0)
        rows = model.profiles(self.d)
        self.assertTrue(rows[-1]["circle"])
        self.assertFalse(rows[0]["circle"])
        self.assertLess(math.dist(rows[-1]["n"], [0, 1, 0]), 1e-10)
        self.assertEqual(len(rows), 5)

    def test_unsupported_curvature_alias_or_invalid_dimension(self):
        for patch_data in ({"bolt": 14}, {"wall": math.nan}, {"wall": True}, {"ribLen": 0},
                           {"ribHeight": 18}, {"ribThick": 50}, {"roll": {"end": 355}},
                           {"roll": {"缺站": 0}}, {"route": [{"line": 59}]},
                           {"sections": {"start": [62, 36, 18], "end": [54, 32, 5]}},
                           {"sections": {"start": [62, 36, 8], "end": [54]}},
                           {"sections": {"start": [60], "end": [70], "出直段": [73]}},
                           {"sections": {"start": [60], "end": [70], "无引用": [73]}},
                           {"route": model.route_text("L65;A32,45,0;L65")},
                           {"route": model.route_text("L65;A120,340,0;L65")}, {"x": 0}):
            with self.subTest(patch_data=patch_data), self.assertRaises(ValueError):
                model.profiles({**self.d, **patch_data})

    def test_change_scope(self):
        d = model.change(self.d, "第2弯朝向-20，第2直段长增加12，第1弯角改为35，筋厚4，孔径7")
        self.assertEqual(d["route"][3]["arc"], [116, 35, -20])
        self.assertEqual(d["route"][2]["line"], 60)
        self.assertEqual(d["route"][1]["arc"], [128, 35, 0])
        for invalid in ["第0弯半径10", "第3弯角20", "筋高1，筋高2", "壁厚加-2", "", "出口偏移2"]:
            with self.assertRaises(ValueError):
                model.change(self.d, invalid)
        with self.assertRaises(ValueError):
            model.revisions(self.d, 0, [None]*17)

    def test_preview_script(self):
        with tempfile.TemporaryDirectory() as td, redirect_stdout(StringIO()) as out, \
                patch("native.build", side_effect=AssertionError):
            folder = Path(td).resolve()/"preview"
            argv = ["--demo", "--route", "L62;A130,60,10;L85", "--section", "end=72,52,11",
                    "--say", "第1弯半径增加10", "--then", "壁厚3.5", "--out", str(folder)]
            self.assertEqual(model.main(argv), 0)
            self.assertIn("2 版", out.getvalue())
            saved = model.load(folder/"plan.json")["jobs"]
            self.assertEqual(saved[-1]["design"]["route"][1]["arc"], [140, 60, 10])
            self.assertEqual(saved[-1]["profiles"][-1]["w"], 72)
            self.assertFalse((folder/"pack").exists())
            with self.assertRaises(ValueError):
                model.main(argv)
            with patch("native.literal", return_value='"ascii"'):
                header = model.header(saved)
            self.assertTrue(header.isascii())
            self.assertEqual(header.count("const Profile"), 2)

    def test_verified_plan_and_model_integrity(self):
        jobs = model.revisions(self.d, 3, [None])
        stem = jobs[0]["name"]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root/"pack").mkdir()
            file = root/"pack"/(stem+".Z3PRT")
            file.write_bytes(b"test")
            plan = root/"plan.json"
            model.write_json(plan, dict(mode="path83", jobs=jobs))
            model.write_json(root/"verified.json", dict(mode="path83", passed=True, results={stem: {}},
                files_sha256={file.name: native.digest(file)}, plan_sha256=native.digest(plan)))
            self.assertEqual(model.resume(root), (self.d, 4))
            file.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                model.resume(root)
            file.write_bytes(b"test")
            plan.write_text("{}", encoding="utf8")
            with self.assertRaises(ValueError):
                model.resume(root)

    def test_require_reopened_evidence(self):
        job = model.revisions(self.d, 0, [None])[0]
        seq = job["profiles"]
        guide = [(i, 2 if s["mid"] else 1) for i, s in enumerate(seq) if "mid" in s]
        mass = {k: dict(volume=v, bounds=[0, 1, 0, 2, 0, 3]) for k, v in
                [("wall", 10), ("flanges", 14), ("built", 15), ("reopened", 15)]}
        checks = [(a, i, sign) for a in ("u", "v") for i in range(1, len(seq)-1) for sign in (-1, 1)]
        for side in (0, 1):
            checks.extend((kind, side, 0) for kind in ("land", "portU", "portV"))
            checks.extend(("bolt", side, i) for i in range(4))
            checks.extend(("rib", side, sign) for sign in (-1, 1))
        result = dict(features=["loft"], guide=guide, measure=mass, mouths=[0, 1],
                      rays=[[*row, 1, 1] for row in checks])
        model.check_result(job, result)
        for key in ("rays", "mouths", "features", "guide"):
            trial = deepcopy(result)
            trial[key].pop()
            with self.assertRaises(ValueError):
                model.check_result(job, trial)
        result["measure"]["reopened"]["volume"] += .03
        with self.assertRaises(ValueError):
            model.check_result(job, result)


if __name__ == "__main__":
    unittest.main()
