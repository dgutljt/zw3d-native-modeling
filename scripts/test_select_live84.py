"""Portable V8.4 examples. No workstation, customer models or CAD required."""
from pathlib import Path
from tempfile import TemporaryDirectory
import math
import unittest
from unittest.mock import patch

import live84
import select84
import select84_geometry as geom


def wall(i, x, d=8, z=0):
    return dict(kind="hole", ids=[i], axis=2, sign=0, d=d, p=[x,0,z],
                box=[x-d/2,-d/2,z-6,x+d/2,d/2,z+6], area=math.pi*d*12,
                complete=True, adj=[], n=[0,0,1])


def pick(text, items, state=None):
    g=dict(items=items,box=[-32,-32,-8,32,32,8],skipped=0)
    return select84.resolve(select84.parse(text),g,state)


class Selector84Tests(unittest.TestCase):
    def test_reacquire_group(self):
        def polar(i,y):
            f=wall(i,0)
            f["p"][1]=y
            f["box"][1],f["box"][4]=y-4,y+4
            return f
        holes=[wall(1,-20),wall(2,20),wall(3,0,11),polar(4,-20),polar(5,20)]
        first=pick("分度圆直径40的4个D8孔",holes)
        self.assertEqual(first["total"],4)
        second=pick("这些孔再扩大0.3",[wall(9,20),wall(8,-20),wall(1,0,11),polar(6,20),polar(7,-20)],first)
        self.assertEqual({o["to"] for o in second["operations"]},{8.3})
        self.assertEqual({a["ids"][0] for a in second["selected"]},{6,7,8,9})
        with self.assertRaises(ValueError):
            pick("这些孔再扩大0.3",[wall(1,-19),wall(2,20)],first)

    def test_choice_and_counts(self):
        items=[wall(8,-12),wall(4,12)]
        first=pick("D8孔改为9",items)
        self.assertEqual(first["status"],"ambiguous")
        self.assertFalse(first["operations"])
        self.assertFalse(pick("3个D8孔改为9",items)["operations"])
        choice=pick("候选2改为9",list(reversed(items)),first)
        self.assertEqual(choice["selected"],[first["candidates"][1]])
        self.assertEqual(len(choice["operations"]),1)

    def test_rim_and_area(self):
        def checked(factor=1,missing=False):
            a=wall(1,10)
            a.update(box=[4,-6,-7,16,6,7],complete=False,area=a["area"]*factor)
            edges=[dict(kind="circle",axis=2,d=8,ids=[i],adj=[1,i],p=[10,0,z],
                        box=[6,-4,z,14,4,z]) for i,z in [(8,-6),(9,6)]]
            geom._trim_wall(a,{1:edges[:1] if missing else edges})
            return a
        self.assertEqual(checked()["box"],[6,-4,-6,14,4,6])
        self.assertFalse(checked(.8)["complete"])
        self.assertFalse(checked(missing=True)["complete"])

    def test_open_rim(self):
        geom.closed_edges(dict(items=[dict(kind="circle",adj=[1,2])]))
        with self.assertRaises(ValueError):
            geom.closed_edges(dict(items=[dict(kind="circle",adj=[1])]))

    def test_counterbore(self):
        items=[wall(1,0,8),wall(2,0,12,12)]
        a=pick("D12孔改为13",items)
        self.assertTrue(a["operations"][0]["offset"])
        self.assertFalse(pick("D8孔改为9",items)["operations"][0].get("offset"))

    def test_axis_and_relation(self):
        items=[wall(2,0,11,-7),wall(7,0,8,7)]
        a=pick("轴线",items)
        self.assertEqual(a["total"],1)
        self.assertEqual(pick("与它同轴的D8孔",items,a)["selected"],[items[1]])


class Live84Tests(unittest.TestCase):
    def test_step_only_after_choice(self):
        first=["--select","a.stp","--say","D8孔","--step"]
        self.assertEqual(live84.dispatch(first),first[:-1])
        with TemporaryDirectory() as d:
            root=Path(d)
            (root/"select84.json").touch()
            second=live84.continuation(root,"候选2改为8.2",True)
            self.assertEqual(live84.dispatch(second),["--select",d,"--say","候选2改为8.2","--step"])
            with self.assertRaises(ValueError):
                live84.continuation(root,"--out path")

    def test_preview(self):
        with patch("quick.main",return_value=0) as run:
            self.assertEqual(live84.main(["--","--parametric"]),0)
            run.assert_called_once_with(["--parametric"])
        for argv in (["--parametric","--execute"],["--select","a.stp","--out=x"],["--make"]):
            with self.assertRaises(ValueError):
                live84.first(argv)

    def test_request_bounds(self):
        import session
        self.assertEqual(session.request({"argv":["--parametric"]})[1],None)
        for args in (["--select","x.stp","--execute"],["--live"],["--then"],["--select","t.dll"]):
            with self.assertRaises(RuntimeError):
                session.request({"argv":args})
