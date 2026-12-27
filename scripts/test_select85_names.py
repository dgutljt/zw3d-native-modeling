"""Synthetic named picks, native identity changes and cross-client handoff. No CAD."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from assembly import digest
from test_handoff83 import command, read, write_json
from test_select_live84 import wall
import select84 as sel
import select84_io
import select84_names as names


def geometry(*items):
    return dict(box=[-48,-48,-6,48,48,18],items=list(items),skipped=0)


def resolve(text,geo,state):
    return sel.resolve(sel.parse(text,state.get("names",{})),geo,state)


class NamedSelection85Tests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("client_config.tools"))  # Native dispatch is simulated here.
        self.root=Path(self.enterContext(TemporaryDirectory())).resolve()
        self.job=self.root/"source"
        self.dest=self.root/"transfer"
        self.part=self.root/"plate.Z3PRT"
        self.part.write_bytes(b"fixture, not a model")
        self.geo=geometry(wall(1,-20),wall(2,20),wall(3,0,11),
                          wall(4,-20,12,12),wall(5,20,12,12))
        self.state={"names":{"安装孔":names.anchors(self.geo["items"][:2])}}

    def query(self,text="2个D8孔"):
        def run(native,work,build,requests,state,editing):
            self.assertFalse(editing)
            return [],self.geo,sel.resolve(requests,self.geo,state)
        with patch("native.resolve_tools"),patch("native.build"),patch("native.literal",repr), \
                patch("select84_io.session",side_effect=run):
            return command("codex","--select",self.part,"--say",text,"--name","安装孔",
                           "--out",self.job,"--execute")

    def test_query_only_then_handoff(self):
        self.assertIn("已命名",self.query())
        self.assertEqual(sel.names_at(self.job),("安装孔",))
        command("workbuddy","--handoff",self.job,"--out",self.dest)
        self.assertIn("命名查询",command("dsh","--handoff",self.dest))
        self.assertFalse((self.dest/"verified.json").exists())
        self.assertFalse((self.dest/"pack").exists())
        self.assertIn("2×Z孔8→8.2",command("dsh","--next",self.dest,"--say","安装孔再扩大0.2"))
        self.assertIn("2×Z孔12→12.4",command("codex","--next",self.dest,"--say",
                                            "与安装孔同轴的所有D12孔改为12.4"))
        self.assertIn("安装孔",command("workbuddy","--index",self.dest))
        with self.assertRaises(ValueError):
            command("dsh","--next",self.dest,"--say","D11孔","--name","安装孔")
        (self.dest/"trial"/self.part.name).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            command("workbuddy","--next",self.dest,"--say","安装孔改为9")

    def test_relabel_without_cad(self):
        self.query()
        before=digest(self.job/"select84.json")
        with patch("native.resolve_tools", side_effect=AssertionError("offline only")):
            line=command("dsh","--next",self.job,"--name","工装孔","--out",self.dest,"--execute")
        self.assertIn("沿用实测",line)
        self.assertEqual(read(self.dest/"quick.json")["sessions"],0)
        self.assertEqual(sel.names_at(self.dest),("安装孔","工装孔"))
        self.assertEqual(digest(self.job/"select84.json"),before)
        self.assertIn("2×Z孔8→9",command("workbuddy","--next",self.dest,"--say","工装孔改为9"))

    def test_ambiguous_query_not_named(self):
        with self.assertRaises(AssertionError):
            self.query("D8孔")
        self.assertFalse(sel.names_at(self.job))
        with self.assertRaises(ValueError):
            command("dsh","--handoff",self.job,"--out",self.dest)
        self.assertFalse(self.dest.exists())

    def test_tamper(self):
        self.query()
        path=self.job/"select84.json"
        write_json(path,dict(read(path),names={}))
        with self.assertRaises(ValueError):
            select84_io.source(self.job)
        with self.assertRaises(ValueError):
            command("codex","--handoff",self.job)

    def test_renumbered_subset_and_two_names(self):
        n=geometry(wall(8,0,11),wall(9,20,9),wall(10,-20,8))
        saved,_=names.carry(self.state,self.geo,n,[self.geo["items"][1]],[n["items"][1]],"右支承")
        self.assertEqual(len(saved["names"]),2)
        self.assertNotIn("ids",str(saved["names"]))
        self.assertEqual(resolve("右支承改为10",n,saved)["operations"][0]["before"],9)
        again=geometry(wall(14,20,9),wall(2,-20,8),wall(7,0,11))
        p=resolve("安装孔扩大0.3",again,saved)
        self.assertEqual({o["to"] for o in p["operations"]},{9.3,8.3})
        self.assertEqual({a["ids"][0] for a in p["selected"]},{14,2})
        with self.assertRaises(ValueError):
            resolve("安装孔改为9.2；右支承改为10",again,saved)

    def test_expire_without_guessing(self):
        for geo in [geometry(wall(5,20)),geometry(wall(5,20),wall(7,20),wall(3,-20))]:
            stale,msg=names.carry(self.state,self.geo,geo,[],[],None)
            self.assertIn("需重选",msg)
            with self.assertRaises(ValueError):
                resolve("安装孔改为12",geo,stale)

    def test_names_are_not_queries_or_paths(self):
        for label in ["候选2","所有孔","孔","这些孔","../模型","D10孔","\n","孔改为8","长"*25]:
            with self.assertRaises(ValueError):
                sel.selection_name(label)
