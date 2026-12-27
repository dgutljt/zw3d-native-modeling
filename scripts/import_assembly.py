"""Bridge imported definitions to a static assemble plan without opening any files."""
from collections import defaultdict
import math

import assemble
from assembly import NATIVE, require


def _matrix(raw, where):
    require(isinstance(raw, (tuple, list)), "Missing 3x4 matrix at " + where)
    try:
        return assemble._vector(list(raw), 12)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Invalid 3x4 matrix at " + where) from exc


def _cross(a, b):
    return [a[i-2]*b[i-1] - a[i-1]*b[i-2] for i in range(3)]


def _delta(a, b):
    return max(abs(x-y) for x,y in zip(a, b, strict=True))


def _rigid(raw, where):
    """Repair rounding in the rotation only. Never turn a reflection into a rotation."""
    m = _matrix(raw, where)
    a, b, c = m[:3], m[4:7], m[8:11]
    error = "Non-rigid local transform at " + where
    require(max(map(abs, a+b+c)) <= 1 + assemble.TOL, error)
    normal = _cross(a, b)
    det = sum(x*y for x,y in zip(normal, c))
    require(det >= 0, "Mirrored local transform at " + where)
    require(det > 0.5, error)
    u = [x / math.hypot(*a) for x in a]
    w = [x / math.hypot(*normal) for x in normal]
    v = _cross(w, u)
    clean = m.copy()
    for i,row in zip((0,4,8), (u,v,w)):
        clean[i:i+3] = [0.0 if abs(x) < 1e-15 else x for x in row]
    require(_delta(m, clean) <= assemble.TOL, error)
    return clean


def plan(root, nodes, parts_dir="pack"):
    """Map definition IDs to files, preserving each ordered occurrence under its parent.

    nodes[id] = {"file": name, "children": [{"ref": id, "matrix": local}, ...]}.
    A part can omit children. Matrices are parent-relative, row-major 3x4 in mm.
    A world-space STEP leaf table alone cannot recover these local placements.
    """
    require(isinstance(parts_dir, str) and parts_dir.strip() and parts_dir.isprintable(),
            "Invalid parts_dir")
    require(isinstance(nodes, dict) and isinstance(root, str) and root in nodes,
            "Missing assembly root")
    files = {}
    for key,node in nodes.items():
        require(isinstance(key, str) and key.strip() and isinstance(node, dict),
                "Expected a definition with a string ID")
        name = files[key] = assemble._name(node.get("file"), NATIVE)
        require(len(name.encode("utf-8")) <= 120, "Shorten component filename: " + name)
        children = node.get("children", [])
        require(isinstance(children, (tuple, list)) and
                bool(children) == name.lower().endswith(".z3asm"),
                "Only assemblies must have children: " + name)
    require(len(set(map(str.casefold, files.values()))) == len(files), "Filename collision")
    require(files[root].lower().endswith(".z3asm"), "Expected a Z3ASM root")
    definitions = []
    for key,node in nodes.items():
        if not node.get("children"):
            continue
        placements = []
        for index,child in enumerate(node["children"]):
            where = f"{files[key]}[{index}]"
            require(isinstance(child, dict) and isinstance(child.get("ref"), str)
                    and child["ref"] in files, "Missing reference at " + where)
            placements.append(dict(file=files[child["ref"]], mode="fixed",
                                   matrix=_rigid(child.get("matrix"), where)))
        definitions.append(dict(file=files[key], components=placements))
    spec = dict(root=files[root], parts_dir=parts_dir, assemblies=definitions)
    info = assemble.plan(spec)
    require(len(info["parts"]) + len(info["order"]) == len(nodes), "Unreachable part")
    return spec


def summary(spec):
    """Count expanded occurrences bottom-up without materializing the tree."""
    info = assemble.plan(spec)
    counts = {}
    for name,children in info["assemblies"].items():
        require(all(c["mode"] == "fixed" for c in children), "Expected static placements")
        counts[name] = sum(counts.get(c["file"], 1) for c in children)
    return dict(root=info["root"], assemblies=len(counts), parts=len(info["parts"]),
                part_instances=counts[info["root"]], expected_nodes=info["expected_nodes"],
                mode="fixed")


def world(spec):
    """Return (part filename, world matrix) in depth-first occurrence order."""
    info = assemble.plan(spec)
    result = []

    def visit(name, frame):
        for c in info["assemblies"][name]:
            pose = assemble._compose(frame, c["matrix"])
            require(all(map(math.isfinite, pose)), "Non-finite world matrix: " + c["file"])
            if c["file"] in info["assemblies"]:
                visit(c["file"], pose)
            else:
                result.append((c["file"], pose))

    visit(info["root"], assemble._placement({}))
    return result


def _match(name, expected, measured, tol):
    """Assign each measured pose once, including coincident or nearly coincident copies."""
    require(len(expected) == len(measured), "Changed quantity: " + name)
    peak = max(map(_delta, expected, measured))
    if peak <= tol:
        return peak
    # A greedy match can consume the only valid candidate for a later occurrence.
    paired = {}
    for start in range(len(expected)):
        queue, back = [start], {start: None}
        for i in queue:
            for j,pose in enumerate(measured):
                if _delta(expected[i], pose) > tol:
                    continue
                if j not in paired:
                    while True:
                        paired[j] = i
                        if i == start:
                            break
                        i,j = back[i]
                    break
                k = paired[j]
                if k not in back:
                    back[k] = i,j
                    queue.append(k)
            else:
                continue
            break
        else:
            raise ValueError(f"Changed world placement: {name}[{start}]")
    return max(_delta(expected[i], measured[j]) for j,i in paired.items())


def verify(spec, rows, tol=assemble.TOL):
    """Check independent (file, world matrix) leaf rows, in any order.

    Native reference, hierarchy and constraint checks remain in assemble.verify.
    """
    require(assemble._number(tol) >= 0, "Invalid tolerance")
    expected, measured = defaultdict(list), defaultdict(list)
    for name,pose in rows:
        measured[assemble._name(name, {".z3prt"})].append(_matrix(pose, name))
    count = summary(spec)["part_instances"]
    require(sum(map(len, measured.values())) == count, "Changed part instance count")
    for name,pose in world(spec):
        expected[name].append(pose)
    require(expected.keys() == measured.keys(), "Changed part filenames")
    peak = max(_match(name, poses, measured[name], tol) for name,poses in expected.items())
    return dict(part_instances=count, max_world_delta=peak)
