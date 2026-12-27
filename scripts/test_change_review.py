"""Offline change review regressions. No project files, SDK calls or CAD sessions."""
from copy import deepcopy
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import assemble
import change_impact
import change_review
import clash
import reducer


def _digest(label):
    return sha256(label.encode("utf-8")).hexdigest()


def _snapshot(names, clearance=0.0, *, checks=True):
    """Synthetic file receipts and occurrence-level readbacks in the V5 format."""
    root = "Main.Z3ASM"
    files = {name: _digest(name) for name in [root, *names]}
    world = {
        f"-2/55/{i}": dict(file=name, matrix=assemble._placement({"xyz_mm": [i, 0, 0]}))
        for i, name in enumerate(names, 1)
    }
    result = dict(root=root, files=files, world=world)
    if checks:
        result["policy"] = dict(measure_gap=clearance > 0, clearance_mm=clearance, allow=[])
        result["checks"] = [
            dict(a=a, b=b, file_a=world[a]["file"], file_b=world[b]["file"],
                 volume_mm3=0.0, interference_rc=0, status="clear", suggestion="",
                 distance_rc=0 if clearance else -1, clearance_mm=1.0 if clearance else None)
            for a, b in combinations(world, 2)
        ]
    return result


class ChangeReviewTests(unittest.TestCase):
    def test_unchanged_unordered_pairs(self):
        old = _snapshot(["轴.Z3PRT", "轮.Z3PRT", "销.Z3PRT"])
        new = deepcopy(old)
        new["checks"].reverse()
        row = new["checks"][0]
        row["a"], row["b"] = row["b"], row["a"]
        row["file_a"], row["file_b"] = row["file_b"], row["file_a"]
        review = change_impact.compare(old, new)
        self.assertEqual(review["instances"]["affected"], [])
        self.assertEqual(review["pairs"]["candidate_count"], 3)
        self.assertEqual(review["pairs"]["unverified_count"], 0)

    def test_train_changed_files_and_moved_reused_parts(self):
        def train(teeth):
            parts = reducer.train({"changes": {"z4": teeth}})["audit"]["expected"]
            snapshot = _snapshot([p["file"] for p in parts])
            for row, part in zip(snapshot["world"].values(), parts, strict=True):
                row["matrix"] = assemble._placement(part)
            return snapshot

        old, new = train(60), train(62)
        rebuilt = {"G4.Z3PRT", "H5_Body.Z3PRT", "H5_Lid.Z3PRT"}
        for name in rebuilt | {new["root"]}:
            new["files"][name] = _digest(name + " v2")
        review = change_impact.compare(old, new)
        self.assertEqual(set(review["files"]["changed_parts"]), rebuilt)
        inst, pairs = review["instances"], review["pairs"]
        self.assertEqual((len(inst["moved"]), len(inst["affected"])), (14, 16))
        moved_names = [new["world"][k]["file"] for k in inst["moved"]]
        self.assertIn("S3.Z3PRT", moved_names)
        self.assertEqual(moved_names.count("Bolt6.Z3PRT"), 8)
        self.assertEqual((pairs["total"], pairs["affected"], pairs["candidate_count"]), (300, 264, 36))
        stable = set(new["world"]) - set(inst["affected"])
        self.assertCountEqual([tuple(sorted(pair)) for pair in pairs["candidates"]],
                              combinations(sorted(stable), 2))

    def test_rotation_or_mate_change_invalidates_unmoved_origin(self):
        old = _snapshot(["Pin.Z3PRT", "Wheel.Z3PRT"])
        path = "-2/55/1"
        old["world"][path]["state"] = ["fixed"]
        for change in ("rotation", "mate"):
            with self.subTest(change=change):
                new = deepcopy(old)
                if change == "rotation":
                    new["world"][path]["matrix"] = assemble._placement(
                        {"xyz_mm": [1, 0, 0], "rpy_deg": [0, 0, 90]})
                else:
                    new["world"][path]["state"] = ["journal"]
                review = change_impact.compare(old, new)
                self.assertEqual(review["instances"]["affected"], [path])
                self.assertEqual(review["instances"]["moved"], [path] if change == "rotation" else [])
                self.assertEqual(review["pairs"]["candidate_count"], 0)

    def test_repeated_pin_and_single_plate_without_pair_logs(self):
        old = _snapshot(["Pin.Z3PRT"] * 12 + ["Plate.Z3PRT"] + ["Bolt.Z3PRT"] * 456, checks=False)
        for name, count, affected in (("Pin.Z3PRT", 12, 5550), ("Plate.Z3PRT", 1, 468)):
            with self.subTest(part=name):
                new = deepcopy(old)
                new["files"][name] = _digest(name + " v2")
                review = change_impact.compare(old, new)
                inst, pairs = review["instances"], review["pairs"]
                self.assertEqual(inst["moved"], [])
                self.assertEqual(len(inst["affected"]), count)
                self.assertEqual((pairs["total"], pairs["affected"]), (109746, affected))
                self.assertEqual(pairs["candidate_count"], 0)
                self.assertEqual(pairs["unverified_count"], 109746 - affected)

    def test_renumbered_occurrence_is_not_matched_by_filename(self):
        old = _snapshot(["Pin.Z3PRT"] * 2)
        new = deepcopy(old)
        world = new["world"]
        world["-2/55/99"] = world.pop("-2/55/1")
        new["checks"][0]["a"] = "-2/55/99"
        review = change_impact.compare(old, new)
        self.assertEqual(review["instances"]["removed"], ["-2/55/1"])
        self.assertEqual(review["instances"]["added"], ["-2/55/99"])
        self.assertEqual(review["pairs"]["candidate_count"], 0)

    def test_subassembly_changes_affect_descendants_only(self):
        old = _snapshot(["A.Z3PRT", "B.Z3PRT"], checks=False)
        old["files"]["Group.Z3ASM"] = _digest("group")
        old["world"]["-2/55/1/55/1"] = old["world"].pop("-2/55/1")
        old["world"]["-2/55/1"] = dict(file="Group.Z3ASM", matrix=assemble._placement({}))
        new = deepcopy(old)
        new["files"]["Group.Z3ASM"] = _digest("changed group")
        review = change_impact.compare(old, new)
        self.assertEqual(review["instances"]["after"], 2)
        self.assertEqual(review["instances"]["affected"], ["-2/55/1/55/1"])
        self.assertEqual(review["pairs"]["total"], 1)

    def test_missing_world_is_not_zero_changes(self):
        old = _snapshot(["A.Z3PRT", "B.Z3PRT"])
        old["checks"][0].update(status="interference", volume_mm3=2)
        new = dict(root=old["root"], files=old["files"].copy())
        new["files"]["A.Z3PRT"] = _digest("A v2")
        review = change_impact.compare(old, new)
        self.assertEqual(review["files"]["changed_parts"], ["A.Z3PRT"])
        self.assertIsNone(review["instances"])
        self.assertIsNone(review["pairs"])
        self.assertEqual(len(review["unverified_fixes"]), 1)

    def test_lost_clearance_evidence_cannot_resolve_a_previous_failure(self):
        names = ["A.Z3PRT", "B.Z3PRT"]
        old = _snapshot(names, 0.5)
        old["checks"][0].update(status="too_close", clearance_mm=0.1)
        for new in (_snapshot(names, checks=False), _snapshot(names), _snapshot(names, 0.05)):
            with self.subTest(policy=new.get("policy")):
                pairs = change_impact.compare(old, new)["pairs"]
                self.assertEqual(pairs["candidate_count"], 0)
                self.assertEqual(len(pairs["unverified_fixes"]), 1)
                issue = pairs["unverified_fixes"][0]
                self.assertEqual({issue["a"], issue["b"]}, set(old["world"]))
        repaired = change_impact.compare(old, _snapshot(names, 0.5))["pairs"]
        self.assertEqual(repaired["unverified_fixes"], [])
        self.assertEqual(repaired["candidate_count"], 0)

    def test_unknown_missing_or_incompatible_pair_measurements(self):
        new = _snapshot(["A.Z3PRT", "B.Z3PRT", "C.Z3PRT"])
        for state in ("missing", "unknown"):
            with self.subTest(state=state):
                old = deepcopy(new)
                if state == "missing":
                    old["checks"].pop()
                else:
                    old["checks"][0].update(status="unknown", interference_rc=1)
                pairs = change_impact.compare(old, new)["pairs"]
                self.assertEqual((pairs["candidate_count"], pairs["unverified_count"]), (2, 1))
        measured = _snapshot(["A.Z3PRT", "B.Z3PRT", "C.Z3PRT"], 0.5)
        self.assertEqual(change_impact.compare(new, measured)["pairs"]["candidate_count"], 0)

    def test_clear_label_without_valid_gap_is_not_evidence(self):
        old = _snapshot(["A.Z3PRT", "B.Z3PRT"], 0.5)
        for updates in ({"clearance_mm": None}, {"clearance_mm": 0.1}, {"distance_rc": -1}):
            with self.subTest(updates=updates):
                new = deepcopy(old)
                new["checks"][0].update(updates)
                pairs = change_impact.compare(old, new)["pairs"]
                self.assertEqual(pairs["candidate_count"], 0)
                self.assertEqual(pairs["current_issues"][0]["status"], "unknown")

    def test_broken_receipts_are_rejected(self):
        old = _snapshot(["A.Z3PRT", "B.Z3PRT"])
        for fault in ("duplicate", "wrong_file", "missing_path", "nan", "short_matrix"):
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                new = deepcopy(old)
                row = new["checks"][0]
                matrix = new["world"][row["a"]]["matrix"]
                if fault == "duplicate":
                    new["checks"].append(row.copy())
                elif fault == "wrong_file":
                    row["file_a"] = row["file_b"]
                elif fault == "missing_path":
                    row["a"] = "-2/55/99"
                elif fault == "nan":
                    matrix[3] = float("nan")
                else:
                    matrix.pop()
                change_impact.compare(old, new)

    def test_previous_variant_implicit_reset_blocks_sdk(self):
        with TemporaryDirectory() as folder:
            work = Path(folder)
            previous = work / "old"
            previous.mkdir()
            params = reducer.train({"changes": {"z4": 62}})["parameters"]
            reducer.put(previous / "verified.json", dict(assembly=dict(part_instances=25), parameters=params))
            reducer.put(previous / "reuse.json", {})
            for name, changes in (("implicit", {"delta": 0.1}),
                                  ("reset", {"delta": 0.1, "z4": 60}),
                                  ("retain", {"delta": 0.1, "z4": 62})):
                with self.subTest(variant=name):
                    source = work / (name + ".json")
                    reducer.put(source, dict(previous="old", changes=changes))
                    info = reducer.prepare(source, work / name)
                    self.assertEqual(info["implicit_resets"], ["z4"] if name == "implicit" else [])
                    if name == "retain":
                        self.assertNotIn("z4", info["previous_diff"])
                    else:
                        self.assertEqual(info["previous_diff"]["z4"], {"before": 62, "after": 60})
                        self.assertEqual(info["previous_diff"]["tip4"], {"before": 160, "after": 155})
                    if name == "implicit":
                        sdk = Mock(side_effect=AssertionError("unexpected SDK dispatch"))
                        with self.assertRaisesRegex(ValueError, "z4"):
                            reducer.pipeline(info, work / name, sdk, compile_only=False)
                        sdk.assert_not_called()
                    else:
                        reducer.check_resets(info)



def _fake_job(run, *, bound=False):
    """Minimal on-disk pair fixture. The historical folder need not exist now."""
    root, part = "Main.Z3ASM", "Pin.Z3PRT"
    folder = r"C:\archive\run"
    pack = folder + r"\pack"
    (run/"pack").mkdir(parents=True)
    files = {}
    for name in (root, part):
        (run/"pack"/name).write_bytes(name.encode())
        files[name] = _digest(name)
    plan = dict(root=root, files=files, pack="pack", pairs=[], allow=[],
                measure_gap=False, clearance_mm=0.0)
    reducer.put(run/"plan.json", plan)
    for name in clash.METHOD_FILES:
        (run/name).write_bytes(name.encode())
    events = [f"started 42 ABC {folder} C:\\CAD", "temporary plugin returned True",
              "verified pid, exe, private desktop, token, work directory and TCP owner 42",
              "dispatch 1 0", "exit confirmed 42"]
    (run/"guard.log").write_text("".join("2026-01-01 00:00:00 "+e+"\n" for e in events), encoding="utf8")
    rows = [["session", "ABC", 42, "unit"], ["begin", "ABC"], ["active", root, pack],
            ["assembly", root, 2], ["active", part, pack], ["recursive", 2]]
    for i in (1, 2):
        m = assemble._placement({"xyz_mm":[i,0,0]})
        path = f"-2/55/{i}"
        rows.extend([
            ["local", root, i, part, 0,4,0,0,0,0,2, pack+"\\"+part, *m],
            ["display", root, i, part, "Pin", 0, "Pin"], ["mates", root, i, 0, 0],
            ["world", path, part, 0,0,2, pack+"\\"+part, *m], ["position", path, part, *m]])
    rows.extend([["pairStatus", "-2/55/1", "-2/55/2", 0, 0, 0, -1, -1], ["end", 0]])
    (run/"read.log").write_text("".join("\t".join(map(str,r))+"\n" for r in rows), encoding="ascii")
    verified = dict(root=root, files_sha256=files, checked_pairs=1, issues=[], all_pairs=True,
                    accepted_pairs=0, parts=2, requested_clearance_mm=0, passed=True,
                    checks=_snapshot([part,part])["checks"])
    if bound:
        verified["readback_sha256"] = {n:sha256((run/n).read_bytes()).hexdigest()
                                       for n in ("plan.json","read.log","guard.log",*clash.METHOD_FILES)}
    reducer.put(run/"verified.json", verified)
    return run


class JobReviewTests(unittest.TestCase):
    def setUp(self):
        context = TemporaryDirectory()
        self.addCleanup(context.cleanup)
        self.work = Path(context.name).resolve()
        self.old = _fake_job(self.work/"baseline")
        self.new = _fake_job(self.work/"variant", bound=True)

    def test_legacy_and_bound_readbacks(self):
        spec = self.work/"criteria.json"
        reducer.put(spec, dict(pack="pack", root="Main.Z3ASM", required={"Pin.Z3PRT":2}, strict=True))
        report = change_review.review(self.old, self.new, criteria=spec)
        self.assertEqual(report["status"], "compared")
        self.assertFalse(report["before"]["bound"])
        self.assertTrue(report["after"]["bound"])
        self.assertTrue(report["criteria"]["result"]["passed"])
        self.assertFalse(report["criteria"]["rendered"])
        self.assertEqual(report["pairs"]["candidate_count"], 1)
        self.assertFalse(report["automatic_skip"])
        self.assertEqual(report["new_cad_sessions"], 0)

    def test_declared_requirement_missing_rejects_complete_clash(self):
        spec = self.work/"criteria.json"
        reducer.put(spec, dict(pack="pack", root="Main.Z3ASM",
                               required={"Pin.Z3PRT":2, "Side.Z3PRT":2}))
        report = change_review.review(self.old, self.new, criteria=spec)
        self.assertIn("criteria_failed",report["review_reasons"])
        self.assertIn("Side.Z3PRT",report["criteria"]["result"]["errors"][0])

    def test_lost_legacy_guard_only_allows_file_comparison(self):
        (self.old/"guard.log").unlink()
        report = change_review.review(self.old, self.new)
        self.assertEqual(report["status"], "review_required")
        self.assertIsNone(report["instances"])
        self.assertEqual(report["before"]["evidence"],"files_only")

    def test_changed_pack_and_bound_receipts_are_invalid(self):
        for name in ("pack/Pin.Z3PRT","read.log","guard.log","plan.json",*clash.METHOD_FILES):
            with self.subTest(file=name):
                path = self.new/name
                content = path.read_bytes()
                path.write_bytes(content+b" ")
                with self.assertRaises(ValueError):
                    change_review.review(self.old,self.new)
                path.write_bytes(content)

    def test_legacy_method_changed_or_missing_requires_review(self):
        path = self.old/"inspect.inc"
        for content in (b"other", None):
            with self.subTest(content=content):
                if content is None:
                    path.unlink()
                else:
                    path.write_bytes(content)
                report = change_review.review(self.old, self.new)
                self.assertIn("policy_changed_or_unknown", report["review_reasons"])
                self.assertEqual(report["pairs"]["candidate_count"], 0)

    def test_unbound_guard_and_pair_contradictions_are_rejected(self):
        for filename, old, new in (("guard.log","exit confirmed 42","exit confirmed 41"),
                                  ("read.log","end\t0","end\t1"),
                                  ("read.log","0\t0\t0\t-1\t-1","0\t1\t5\t-1\t-1"),
                                  ("read.log","C:\\archive\\run\\pack\\Pin","C:\\outside\\pack\\Pin")):
            with self.subTest(fault=new):
                path = self.old/filename
                original = path.read_text("ascii")
                path.write_text(original.replace(old,new),encoding="ascii")
                with self.assertRaises(ValueError):
                    change_review.review(self.old,self.new)
                path.write_text(original,encoding="ascii")

if __name__ == "__main__":
    unittest.main()
