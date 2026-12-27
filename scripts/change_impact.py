"""Pure comparison of two verified assembly snapshots. Never authorizes skipping a check."""
from math import comb, isfinite
import re

from assembly import require

# The native template searches the whole selector list for each possible pair.
# Bound the exported list independently of its 128-part limit on unfiltered scans.
SELECTOR_LIMIT = 512


def _number(x):
    return type(x) in (int, float) and isfinite(x)


def _file_diff(old, new):
    common = old.keys() & new.keys()
    changed = sorted(name for name in common if old[name] != new[name])
    return dict(added=sorted(new.keys() - old.keys()), removed=sorted(old.keys() - new.keys()),
                changed=changed, unchanged=sorted(name for name in common if old[name] == new[name]),
                changed_parts=[name for name in changed if name.lower().endswith(".z3prt")])


def _leaves(snapshot):
    """Use complete occurrence paths. An ancestor can change even at identical leaf poses."""
    world = snapshot["world"]
    files = snapshot["files"]
    require(snapshot.get("root") in files, "Missing root fingerprint")
    leaves = {}
    for path, item in world.items():
        require(isinstance(path, str) and path and isinstance(item, dict), "Invalid occurrence")
        name, matrix = item.get("file"), item.get("matrix")
        require(isinstance(name, str) and files.get(name), "Missing occurrence fingerprint: " + path)
        require(isinstance(matrix, (list, tuple)) and len(matrix) == 12 and all(map(_number, matrix)),
                "Invalid world matrix: " + path)
        if name.lower().endswith(".z3prt"):
            leaves[path] = name
    return leaves


def _parents(snapshot, path):
    # A ZW3D world path has an initial id followed by (type, occurrence id) pairs.
    while path.count("/") > 2:
        path = path.rsplit("/", 2)[0]
        parent = snapshot["world"].get(path)
        require(parent and parent["file"].lower().endswith(".z3asm"), "Missing subassembly: " + path)
        yield parent["file"], snapshot["files"][parent["file"]], tuple(parent["matrix"]), parent.get("state")


def _instances(before, after, old, new):
    common = old.keys() & new.keys()
    moved, replaced, relinked = set(), set(), set()
    for path in common:
        left, right = before["world"][path], after["world"][path]
        # Do not round a small measured shift into an unchanged placement.
        if tuple(left["matrix"]) != tuple(right["matrix"]):
            moved.add(path)
        if old[path] != new[path] or before["files"][old[path]] != after["files"][new[path]]:
            replaced.add(path)
        if (before["root"] != after["root"] or left.get("state") != right.get("state")
                or tuple(_parents(before, path)) != tuple(_parents(after, path))):
            relinked.add(path)
    stable = common - moved - replaced - relinked
    return dict(before=len(old), after=len(new), added=sorted(new.keys() - old.keys()),
                removed=sorted(old.keys() - new.keys()), moved=sorted(moved),
                replaced=sorted(replaced), parent_changed=sorted(relinked),
                affected=sorted(new.keys() - stable), stable=sorted(stable))


def _known(policy):
    return (isinstance(policy, dict) and type(policy.get("measure_gap")) is bool
            and _number(policy.get("clearance_mm")) and policy["clearance_mm"] >= 0
            and (policy["measure_gap"] or not policy["clearance_mm"])
            and isinstance(policy.get("allow"), list))


def _clear(row, policy):
    """Require the numerical evidence for the requested check, not just its label."""
    volume, gap = row.get("volume_mm3"), row.get("clearance_mm")
    if (row.get("status") != "clear" or type(row.get("interference_rc")) is not int
            or row["interference_rc"] != 0 or not _number(volume) or not 0 <= volume <= 1.e-6):
        return False
    if not policy["measure_gap"]:
        return gap is None and row.get("distance_rc") == -1
    return (type(row.get("distance_rc")) is int and row["distance_rc"] == 0
            and _number(gap) and gap >= policy["clearance_mm"])


def _index(snapshot, leaves):
    """Index only actual observations. Never materialize the full Cartesian product."""
    checks = snapshot.get("checks")
    if checks is None:
        return {}
    require(isinstance(checks, list), "Expected a list of pair checks")
    index = {}
    for row in checks:
        require(isinstance(row, dict), "Invalid pair record")
        a, b = row.get("a"), row.get("b")
        require(isinstance(a, str) and isinstance(b, str) and a != b and a in leaves and b in leaves,
                "Unknown or repeated occurrence in pair")
        require(row.get("file_a") == leaves[a] and row.get("file_b") == leaves[b],
                "Pair references do not match the observed occurrences")
        key = tuple(sorted((a, b)))
        require(key not in index, "Duplicate pair: " + repr(key))
        index[key] = row
    return index


def _unresolved(previous, current, comparable, identity, policy):
    unresolved = []
    for (a, b), row in previous.items():
        status = row.get("status", "unknown")
        if status in ("clear", "allowed"):
            continue
        now = current.get((a, b))
        if not now:
            reason = "missing_check"
        elif a not in identity or b not in identity:
            reason = "reference_changed"
        elif not comparable or (status == "too_close" and not policy["measure_gap"]):
            reason = "policy_changed_or_unknown"
        elif not _clear(now, policy):
            reason = "not_confirmed_clear"
        else:
            continue
        unresolved.append(dict(a=a, b=b, before=status, after=now.get("status") if now else None,
                               reason=reason))
    return unresolved


def _request(policy):
    if _known(policy):
        return dict(measure_gap=policy["measure_gap"], clearance_mm=policy["clearance_mm"],
                    allowance_count=len(policy["allow"]))
    return None


def _recheck_plan(new, inst, pairs, identity, current, first, second):
    """Prioritize geometry changes and findings. Never decide what may be skipped."""
    affected = set(inst["affected"])
    previous = pairs["unverified_fixes"]
    # Never carry a finding onto a new part that merely inherited an old path.
    issues = {(r["a"], r["b"]) for r in previous if r["a"] in identity and r["b"] in identity}
    unmapped = len(previous) - len(issues)
    issues.update((r["a"], r["b"]) for r in pairs["current_issues"])
    extra = sum(a not in affected and b not in affected for a, b in issues)
    priority = pairs["affected"] + extra
    checked = sum(a in affected or b in affected or (a, b) in issues for a, b in current)
    missing = priority - checked
    # Count the union without generating all O(n²) combinations.
    count = missing + sum(key in current for key in issues)
    plan = dict(priority_count=priority, priority_missing_count=missing,
                outside_priority_missing_count=pairs["missing_after_count"] - missing,
                issue_pair_count=len(issues), unmapped_before_count=unmapped,
                selector_count=count, selector_limit=SELECTOR_LIMIT, clash_pairs=None,
                unrestricted_scan_supported=2 <= len(new) <= 128,
                before_request=_request(first), after_request=_request(second))
    if not count:
        plan["selector_status"] = "no_open_priority_pairs"
    elif count > SELECTOR_LIMIT:
        plan["selector_status"] = "over_limit"
    else:
        # Once count is bounded, work is proportional to available evidence plus
        # the exported list. Never emit [] (an unfiltered native scan).
        selected = set(issues)
        if missing:
            for a in affected:
                for b in new:
                    if a == b or (b in affected and b < a):
                        continue
                    key = (a, b) if a < b else (b, a)
                    if key not in current:
                        selected.add(key)
        require(len(selected) == count, "Recheck pair accounting mismatch")
        if all(re.fullmatch(r"-?[0-9]+(?:/[0-9]+/[0-9]+)+", p) for key in selected for p in key):
            plan["selector_status"] = "available"
            plan["clash_pairs"] = [list(key) for key in sorted(selected)]
        else:
            plan["selector_status"] = "unsupported_path"
    return plan


def compare(before, after):
    """Compare raw files and, when available, trusted world and clash readbacks.

    Counts refer to the new tree. Removed occurrences and unresolved old findings
    stay visible independently. Candidate evidence requires agreement of both runs.
    """
    reasons = []
    result = dict(files=_file_diff(before["files"], after["files"]), instances=None,
                  pairs=None, recheck_plan=None, review_reasons=reasons)
    old = _leaves(before) if before.get("world") else None
    new = _leaves(after) if after.get("world") else None
    previous = _index(before, old) if old is not None else {}
    current = _index(after, new) if new is not None else {}
    if old is None or new is None:
        reasons.append("missing_world")
        result["unverified_fixes"] = _unresolved(previous, {}, False, set(), None)
        return result

    inst = _instances(before, after, old, new)
    result["instances"] = inst
    stable = set(inst["stable"])
    identity = {p for p in old.keys() & new.keys() if old[p] == new[p]} - set(inst["parent_changed"])
    first, second = before.get("policy"), after.get("policy")
    comparable = _known(first) and _known(second) and first == second
    pending = _unresolved(previous, current, comparable, identity, first)
    total = comb(len(new), 2)
    unaffected = comb(len(stable), 2)
    candidates, issues = [], []
    for (a, b), now in current.items():
        prior = previous.get((a, b))
        status = now.get("status", "unknown")
        if status not in ("clear", "allowed") or (status == "clear" and _known(second) and not _clear(now, second)):
            issues.append(dict(a=a, b=b, status="unknown" if status == "clear" else status))
        if (comparable and a in stable and b in stable and prior
                and _clear(prior, first) and _clear(now, second)
                and prior["volume_mm3"] == now["volume_mm3"]
                and prior.get("clearance_mm") == now.get("clearance_mm")):
            candidates.append([a, b])

    remaining = unaffected - len(candidates)
    if (inst["added"] or inst["removed"] or inst["parent_changed"] or before["root"] != after["root"]
            or any(old[p] != new[p] for p in old.keys() & new.keys())):
        reasons.append("occurrence_tree_changed")
    if total and not comparable:
        reasons.append("policy_changed_or_unknown")
    if total > len(current):
        reasons.append("incomplete_current_checks")
    if remaining:
        reasons.append("unconfirmed_stable_pairs")
    if pending:
        reasons.append("unverified_fixes")
    if issues:
        reasons.append("current_issues")
    result["pairs"] = dict(total=total, affected=total-unaffected, unaffected=unaffected,
                           candidate_count=len(candidates), candidates=sorted(candidates),
                           unverified_count=remaining, policy_match=comparable,
                           checked_before=len(previous), checked_after=len(current),
                           missing_after_count=total-len(current), unverified_fixes=pending,
                           current_issues=issues)
    result["recheck_plan"] = _recheck_plan(new, inst, result["pairs"], identity, current, first, second)
    return result
