"""Offline tests of the free meridian entry, its immutable job and indexed edits."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from assembly import digest
import compact_model
import design
import model_job
import quick
from zw3d import write_json


CONE = "零件锥套;材料45钢;回转剖面(0,12)(0,28)(6,28)(6,24)(36,18)(36,12)闭合"
ARC = "零件弧套；回转剖面（-2，12）(-2,28)(6,28)(6,24)弧经(21,23)至(36,18)(36,12)闭合"
EDIT = "剖面顶点5外径改为40"
MOVE = "剖面经点4移到（19，24）"


class LatheTests(TestCase):
    def setUp(self):
        self.enterContext(patch("native.build",side_effect=AssertionError("offline only")))

    def preview(self,*args):
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(quick.main(list(map(str,args))),0)
        return out.getvalue()

    def test_one_step_explicit_station_only(self):
        specs,doc = compact_model._compile(CONE)
        job = model_job.plan(specs)[0]
        self.assertEqual(job["drivers_mm"],{})
        self.assertEqual([s["kind"] for s in job["steps"]],[5])
        self.assertEqual(specs[0]["material"],"45钢")
        new,before,after,changes,linked = design.revise(doc,EDIT,history=True)
        self.assertEqual(linked,["回转剖面"])
        self.assertEqual(design.direct_target(doc,before,after,changes),{})
        self.assertEqual(changes,{"turnV5R":[18,20]})
        with self.assertRaisesRegex(ValueError,"半径或外径"):
            design.revise(new,"再加2",changes)
        expected = deepcopy(specs[0])
        expected["operations"][0]["points"][4] = [36,20]
        self.assertEqual(after,expected)
        self.assertEqual(design.resolve(doc),specs[0])
        self.assertEqual(design.resolve(new),expected)
        _,_,after,_,_ = design.revise(new,"剖面顶点2R减1，剖面顶点3半径不变")
        self.assertEqual(after["operations"][0]["points"][1:3],[[0,27],[6,28]])

    def test_z_sign_axis_contact_and_arc_extremum(self):
        _,doc = compact_model._compile("零件轴;回转剖面(-6,4)(-6,18)(16,14)(16,4)")
        _,_,part,_,_ = design.revise(doc,"剖面顶点1移到(-8,0)，剖面顶点4半径改为0")
        self.assertEqual(part["operations"][0]["points"],[[-8,0],[-6,18],[16,14],[16,0]])
        cap = "零件弧环;回转剖面(-10,12)(-10,20)弧经(-6,28)至(10,20)(10,12)(0,12)闭合"
        self.assertIn("最大外径Ø60",self.preview("--do",cap))
        with self.assertRaisesRegex(ValueError,"最外缘"):
            design.revise(compact_model._compile(cap)[1],"剖面顶点5外径改为26")

    def test_reject_axis_crossing_intersections_and_ambiguous_targets(self):
        for path in ("(0,1)(0,8)(8,-1)","(0,1)(8,8)(0,8)(8,2)",
                     "(0,1)(0,8)弧经(6,8)至(12,8)(12,1)","(0,1)(8,1)弧经(4,5)闭合",
                     "(0,1)(0,8)(8,8)(8,1)闭合;通孔(1,2)D3"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.preview("--do","零件挡环;回转剖面"+path)
        doc = compact_model._compile(CONE)[1]
        for words in ("剖面顶点5R改为-1","剖面顶点6移到(0,12)","剖面顶点4移到(0,27)",
                      "剖面经点1移到(1,16)","剖面顶点7Z改为15","外径改为40","剖面顶点1外径改为24",
                      "剖面顶点5外径改为42，剖面顶点5Z改为6",EDIT+"，剖面顶点5R改为21"):
            with self.subTest(words=words), self.assertRaises(ValueError):
                design.revise(doc,words)
        path = "零件槽套;回转剖面(0,2)(0,14)(20,14)(20,2)弧经(10,1)闭合"
        with self.assertRaisesRegex(ValueError,"跨越"):
            self.preview("--do",path,"--then","剖面经点4移到(1,1)","--then","剖面经点4Z改为10","--final-only")

    def test_batch_and_saved_job_queries(self):
        for extra in ((),("--final-only",)):
            out = self.preview("--do",ARC,"--then",EDIT,"--then",MOVE,*extra)
            self.assertIn("剖面经点4Z19",out)
            self.assertIn("剖面顶点5半径20",out)
        specs,doc = compact_model._compile(ARC)
        new,_,spec,_,_ = design.revise(doc,MOVE)
        self.assertEqual(spec["operations"][0]["points"][3],[6,24,19,24])
        _,_,next_spec,_,_ = design.revise(new,"剖面经点4Z加2，剖面顶点1轴向位置改为-3")
        self.assertEqual(next_spec["operations"][0]["points"][3],[6,24,21,24])
        self.assertEqual(next_spec["operations"][0]["points"][0],[-3,12])
        work = Path(self.enterContext(TemporaryDirectory())).resolve()
        root,copy = work/"原作业",work/"交接"
        leaf = root/"pack"/"弧套.Z3PRT"
        leaf.parent.mkdir(parents=True)
        leaf.write_bytes(b"offline")
        nominal = dict(drivers_mm={},material="待定",features=1,bounds_mm=[-28,-28,-2,28,28,36],volume_mm3=1)
        write_json(root/"input.json",specs)
        write_json(root/"design.json",doc)
        write_json(root/"design_state.json",dict(format=1,generation=0,changes={},sha256=digest(leaf),
                                               design_sha256=design.fingerprint(doc)))
        write_json(root/"verified.json",dict(parts={"弧套":dict(nominal=nominal)},files_sha256={leaf.name:digest(leaf)}))
        self.assertIn("Z-2～36",self.preview("--index",root))
        self.assertIn("顶点4(6,24)起弧",self.preview("--index",root,"--focus","剖面顶点4"))
        self.assertIn("经点4(21,23)",self.preview("--next",root,"--do","查剖面经点4"))
        self.assertIn("关联重建",self.preview("--next",root,"--do",EDIT))
        self.assertIn("仅建末版",self.preview("--next",root,"--do",EDIT,"--then",MOVE,"--final-only"))
        self.preview("--handoff",root,"--out",copy)
        leaf.write_bytes(b"changed")
        self.assertIn("剖面经点4半径 23→24",self.preview("--next",copy,"--do",MOVE))
        with self.assertRaises(ValueError):
            self.preview("--next",root,"--do",EDIT)
