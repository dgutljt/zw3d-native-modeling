"""Advisory static recheck plans. All snapshots are synthetic, no CAD calls."""
from copy import deepcopy
from itertools import combinations
import unittest

import change_impact
import clash
from test_change_review import _snapshot


def _scope(old, new):
    return change_impact.compare(old, new)["recheck_plan"]


class ReviewScopeTests(unittest.TestCase):
    def test_missing_checks_use_instance_paths_and_cover_the_exact_change(self):
        old = _snapshot(["Pin.Z3PRT"] * 25)
        new = _snapshot(["Pin.Z3PRT"] * 25, checks=False)
        moved = set(list(new["world"])[:16])
        for path in moved:
            new["world"][path]["matrix"][3] += 1
        plan = _scope(old, new)
        self.assertEqual(plan["priority_count"], 264)
        self.assertEqual(plan["priority_missing_count"], 264)
        self.assertEqual(plan["outside_priority_missing_count"], 36)
        self.assertEqual(plan["selector_status"], "available")
        self.assertEqual(len(plan["clash_pairs"]), 264)
        spec = clash.plan(dict(root=new["root"], pack="pack", pairs=plan["clash_pairs"]))
        by_id = {p: r["file"] for p, r in new["world"].items()}
        targets, _ = clash._targets(spec, by_id)
        self.assertEqual(targets, {(a, b) for a, b in combinations(sorted(by_id), 2)
                                   if a in moved or b in moved})

    def test_measured_changes_do_not_request_duplicate_checks(self):
        old = _snapshot(["A.Z3PRT", "B.Z3PRT", "C.Z3PRT"])
        new = deepcopy(old)
        new["files"]["A.Z3PRT"] = "changed"
        plan = _scope(old, new)
        self.assertEqual(plan["priority_count"], 2)
        self.assertEqual(plan["selector_count"], 0)
        self.assertIsNone(plan["clash_pairs"])
        new["checks"].pop(1)  # A/C is missing, A/B already checked.
        plan = _scope(old, new)
        self.assertEqual(plan["clash_pairs"], [["-2/55/1", "-2/55/3"]])

    def test_stable_issues_partial_coverage_and_new_issues_are_deduplicated(self):
        old = _snapshot(["A.Z3PRT", "B.Z3PRT", "C.Z3PRT", "D.Z3PRT"])
        new = deepcopy(old)
        old["checks"][0].update(status="interference", volume_mm3=2)
        old["checks"][1].update(status="unknown")
        new["checks"][0].update(status="unknown")  # A/B old and current issue.
        new["checks"][2].update(status="interference", volume_mm3=1)  # A/D moved.
        new["checks"].pop(1)  # A/C old issue, no new evidence.
        new["world"]["-2/55/4"]["matrix"][3] += 1
        plan = _scope(old, new)
        self.assertEqual(plan["priority_count"], 5)
        self.assertEqual(plan["priority_missing_count"], 1)
        self.assertEqual(plan["issue_pair_count"], 3)
        self.assertEqual(plan["clash_pairs"],
                         [["-2/55/1", "-2/55/" + str(i)] for i in (2, 3, 4)])

    def test_lost_clearance_check_requests_review_without_copying_policy(self):
        old = _snapshot(["Pin.Z3PRT", "Wheel.Z3PRT"], 0.5)
        old["checks"][0].update(status="too_close", clearance_mm=0.2)
        new = _snapshot(["Pin.Z3PRT", "Wheel.Z3PRT"])
        plan = _scope(old, new)
        self.assertEqual(plan["clash_pairs"], [["-2/55/1", "-2/55/2"]])
        self.assertEqual(plan["before_request"]["clearance_mm"], 0.5)
        self.assertFalse(plan["after_request"]["measure_gap"])
        self.assertNotIn("allow", plan["before_request"])

    def test_deleted_occurrences_are_never_reassigned(self):
        old = _snapshot(["Pin.Z3PRT"] * 3)
        old["checks"][1].update(status="unknown")
        new = _snapshot(["Pin.Z3PRT"] * 2)
        plan = _scope(old, new)
        self.assertEqual(plan["unmapped_before_count"], 1)
        self.assertEqual(plan["priority_count"], 0)
        self.assertIsNone(plan["clash_pairs"])

    def test_lost_world_or_no_change_cannot_imply_complete_coverage(self):
        old = _snapshot(["A.Z3PRT", "B.Z3PRT"])
        new = _snapshot(["A.Z3PRT", "B.Z3PRT"], checks=False)
        report = change_impact.compare(old, new)
        self.assertEqual(report["recheck_plan"]["outside_priority_missing_count"], 1)
        self.assertIn("incomplete_current_checks", report["review_reasons"])
        del new["world"]
        self.assertIsNone(_scope(old, new))

    def test_large_assemblies_bound_expansion_and_disable_unfiltered_scan(self):
        old = _snapshot(["Pin.Z3PRT"]*12 + ["Plate.Z3PRT"] + ["Bolt.Z3PRT"]*456, checks=False)
        new = deepcopy(old)
        new["files"]["Plate.Z3PRT"] = "changed"
        single = _scope(old, new)
        self.assertFalse(single["unrestricted_scan_supported"])
        self.assertEqual(len(single["clash_pairs"]), 468)
        new["files"]["Pin.Z3PRT"] = "changed"
        plan = _scope(old, new)
        self.assertEqual(plan["selector_count"], 6006)
        self.assertEqual(plan["outside_priority_missing_count"], 103740)
        self.assertEqual(plan["selector_status"], "over_limit")
        self.assertIsNone(plan["clash_pairs"])

    def test_invalid_selector_paths_do_not_yield_a_partial_plan(self):
        old = _snapshot(["Pin.Z3PRT"] * 3, checks=False)
        new = deepcopy(old)
        new["world"]["x/invalid/id"] = new["world"].pop("-2/55/3")
        plan = _scope(old, new)
        self.assertEqual(plan["selector_count"], 2)
        self.assertIsNone(plan["clash_pairs"])
        self.assertEqual(plan["selector_status"], "unsupported_path")


if __name__ == "__main__":
    unittest.main()
