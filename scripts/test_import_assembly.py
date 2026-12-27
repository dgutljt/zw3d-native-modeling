"""In-memory checks for the STEP/native definition bridge. No CAD or OCP required."""
from copy import deepcopy
from importlib.util import find_spec
import json
import math
import unittest

import assemble
import import_assembly as bridge


def move(x=0, y=0, z=0):
    return [1,0,0,x, 0,1,0,y, 0,0,1,z]


def turn(x, y=0, z=0):
    return [0,0,1,x, 0,1,0,y, -1,0,0,z]


class ImportAssemblyTests(unittest.TestCase):
    def setUp(self):
        # Same two frames as test_step_xcaf._fixture, plus a repeated direct part.
        self.nodes = {
            "r": dict(file="总成.Z3ASM", children=[
                dict(ref="g", matrix=move(10)),
                dict(ref="g", matrix=turn(20)),
                dict(ref="p", matrix=move(-2))]),
            "g": dict(file="子组.Z3ASM", children=[
                dict(ref="p", matrix=tuple(move(2,3,4))),
                dict(ref="q", matrix=move(0,0,5))]),
            "p": dict(file="轴.Z3PRT"),
            "q": dict(file="套.z3prt", children=[])}
        self.rows = [("轴.Z3PRT", move(12,3,4)), ("套.z3prt", move(10,0,5)),
                     ("轴.Z3PRT", turn(24,3,-2)), ("套.z3prt", turn(25)),
                     ("轴.Z3PRT", move(-2))]

    def test_round_trip_and_parent_frames(self):
        before = deepcopy(self.nodes)
        spec = bridge.plan("r", self.nodes, "pieces")
        self.assertEqual(self.nodes, before)
        self.assertEqual(spec["parts_dir"], "pieces")
        info = assemble.plan(json.loads(json.dumps(spec, allow_nan=False)))
        self.assertEqual(info["order"], ["子组.Z3ASM", "总成.Z3ASM"])
        self.assertEqual(info["assemblies"]["子组.Z3ASM"][0]["matrix"], move(2,3,4))
        self.assertEqual(assemble.header(info, json.dumps).count("static Placement items"), 2)
        self.assertEqual(bridge.summary(spec), dict(root="总成.Z3ASM", assemblies=2,
                         parts=2, part_instances=5, expected_nodes=7, mode="fixed"))
        self.assertEqual(bridge.world(spec), self.rows)
        self.assertEqual(bridge.verify(spec, reversed(self.rows)),
                         dict(part_instances=5, max_world_delta=0))

    @unittest.skipUnless(find_spec("OCP"), "Optional OpenCascade Python bindings unavailable")
    def test_independent_xcaf_world_poses(self):
        import step_xcaf
        from test_step_xcaf import _fixture

        # Keep both STEP roots under one synthetic parent. The fixture's child
        # frames are known independently of the world rows read back from XCAF.
        self.nodes["r"]["children"].pop()
        self.nodes["g"]["children"].pop()
        self.nodes["all"] = dict(file="两根.Z3ASM", children=[
            dict(ref="r", matrix=move()), dict(ref="q", matrix=move())])
        spec = bridge.plan("all", self.nodes)
        rows = [row for row,_ in step_xcaf._read_bytes(_fixture())]
        self.assertEqual(rows[0]["definition"], rows[1]["definition"])
        self.assertNotEqual(rows[0]["definition"], rows[2]["definition"])
        names = {rows[0]["definition"]: "轴.Z3PRT", rows[2]["definition"]: "套.z3prt"}
        result = bridge.verify(spec, [(names[r["definition"]], r["matrix"]) for r in rows])
        self.assertEqual(result["part_instances"], 3)
        self.assertLess(result["max_world_delta"], 1e-10)

    def test_only_rounding_is_repaired(self):
        c = 0.70710678
        raw = [c,-c,0,1e-14, c,c,0,2.5, 0,0,1,9]
        self.nodes["r"]["children"][0]["matrix"] = raw
        spec = bridge.plan("r", self.nodes)
        self.assertEqual(spec["parts_dir"], "pack")
        clean = assemble.plan(spec)["assemblies"][spec["root"]][0]["matrix"]
        self.assertAlmostEqual(clean[0], math.sqrt(.5), places=14)
        self.assertEqual(clean[3::4], raw[3::4])
        self.assertEqual(raw[0], c)

    def test_invalid_placements(self):
        child = self.nodes["g"]["children"][0]
        child["matrix"] = [-1] + move()[1:]
        with self.assertRaisesRegex(ValueError, r"Mirrored.*子组.Z3ASM\[0\]"):
            bridge.plan("r", self.nodes)
        for m in [None, [], move()[:-1], move()+[0], move(math.nan), move(math.inf),
                  move(True), move("3"), [0]*12, [1.001]+move()[1:], [1,.01]+move()[2:]]:
            child["matrix"] = m
            with self.subTest(m=m), self.assertRaises(ValueError):
                bridge.plan("r", self.nodes)

    def test_invalid_definitions(self):
        for key,node in [("p", dict(file="../a.Z3PRT")), ("p", dict(file="套.Z3PRT")),
                         ("q", dict(file="p.Z3ASM", children=[])),
                         ("q", dict(file="p.Z3PRT", children=[dict(ref="p", matrix=move())])),
                         ("q", dict(file="q.Z3ASM", children=[dict(ref="r", matrix=move())])),
                         ("extra", dict(file="extra.Z3PRT")),
                         ("p", dict(file="轴"*40+".Z3PRT"))]:
            with self.subTest(key=key, node=node), self.assertRaises(ValueError):
                bridge.plan("r", {**self.nodes, key: node})
        for key in ("p", "missing"):
            with self.assertRaises(ValueError):
                bridge.plan(key, self.nodes)
        del self.nodes["q"]
        with self.assertRaisesRegex(ValueError, "Missing reference"):
            bridge.plan("r", self.nodes)

    def test_changed_world_rows(self):
        spec = bridge.plan("r", self.nodes)
        for extra in [[], [self.rows[0]], [("other.Z3PRT", move(-2))],
                      [("套.z3prt", move(-2))], [("轴.Z3PRT", move(math.nan))],
                      [("轴.Z3PRT", move(-2.001))], [("轴.Z3PRT", turn(-2))]]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                bridge.verify(spec, self.rows[:-1]+extra)
        self.rows[-1][1][3] += 1e-8
        self.assertAlmostEqual(bridge.verify(spec, self.rows)["max_world_delta"], 1e-8, places=14)

    def test_overlapping_pose_tolerances_use_each_row_once(self):
        self.nodes["r"]["children"] = [dict(ref="p", matrix=move(x)) for x in (0, 1.5e-7, 0)]
        del self.nodes["g"], self.nodes["q"]
        spec = bridge.plan("r", self.nodes)
        rows = [("轴.Z3PRT", move(x)) for x in (8e-8, 0, 0)]
        self.assertEqual(bridge.verify(spec, rows)["part_instances"], 3)
        with self.assertRaises(ValueError):
            bridge.verify(spec, [rows[1]]*3)

    def test_summary_does_not_expand_large_reused_tree(self):
        nodes = {"0": dict(file="p.Z3PRT")}
        for i in range(1, 25):
            nodes[str(i)] = dict(file=f"A{i}.Z3ASM", children=[
                dict(ref=str(i-1), matrix=move(x)) for x in (0,1)])
        spec = bridge.plan("24", nodes)
        self.assertEqual(bridge.summary(spec)["part_instances"], 2**24)
        with self.assertRaises(ValueError):
            bridge.verify(spec, [])


if __name__ == "__main__":
    unittest.main()
