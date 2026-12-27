"""One-shot group edits. All sketches and job records are synthetic."""
from contextlib import redirect_stdout
from io import StringIO
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from assembly import digest
import chain86
import compact_model
import design
import model_job
import quick
from zw3d import write_json


BASE = "零件法兰;回转剖面(0,20)(0,60)(18,60)(18,20)闭合"
SIX = BASE+"".join(f";端面孔Z0到18({u},{v})D8" for u,v in
                   [(-21,-36.373067),(21,-36.373067),(-42,0),(42,0),(-21,36.373067),(21,36.373067)])
EDIT = "分布圆直径改为90，端面孔直径改为10"
ALIAS = "PCD改为90，孔组孔径改为10"


def ring(n):
    text = BASE
    for i in range(n-1,-1,-1):
        a = math.tau*i/n+.17
        u,v = [round(f(a)*42,6) for f in (math.cos,math.sin)]
        text += f";端面孔Z0到18({u},{v})D2"
    return text


class CircleTests(TestCase):
    def setUp(self):
        self.enterContext(patch("native.build",side_effect=AssertionError("offline only")))
        (self.spec,),self.doc = compact_model._compile(SIX)

    def preview(self,*args):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(quick.main(list(map(str,args))),0)
        return output.getvalue()

    def test_equivalent_commands_unchanged_order_and_independent_edits(self):
        new,before,after,edits,_ = design.revise(self.doc,EDIT,history=True)
        self.assertEqual(before,self.spec)
        self.assertEqual(new,design.revise(self.doc,ALIAS)[0])
        self.assertEqual(new,design.revise(self.doc,"PCD从84改为90，端面孔直径加2")[0])
        self.assertEqual(edits["bore1V"],[-36.373067,-38.971143])
        self.assertEqual(edits["bore3U"],[-42,-45])
        self.assertEqual(edits["bore6"],[8,10])
        self.assertEqual(new["parameters"].keys(),self.doc["parameters"].keys())
        self.assertEqual(len(model_job.plan([after])[0]["steps"]),2)
        self.assertFalse(design.revise(new,ALIAS)[3])
        new,_,changed,_,_ = design.revise(new,"孔3直径改为9，剖面边3Z改为20")
        self.assertIn("孔径不等",design.summarize(new,changed,2,"孔阵"))
        with self.assertRaisesRegex(ValueError,"直径不一致"):
            design.revise(new,"孔组孔径改为8")
        new,_,changed,_,_ = design.revise(new,"PCD改为84")
        self.assertEqual([op["d"] for op in changed["operations"][1:]],[10,10,9,10,10,10])
        self.assertEqual(changed["operations"][3]["length"],22)
        with self.assertRaisesRegex(ValueError,"均布"):
            design.revise(design.revise(new,"孔1右移0.01")[0],"PCD改到90")

    def test_only_whole_concentric_groups_and_valid_final_geometry(self):
        for text in (SIX.rsplit(";",1)[0],SIX.replace("(-42,0)","(-40,0)"),
                     SIX.replace("(-42,0)","(0,-42)"),SIX+";端面孔Z0到18(0,30)D4",
                     SIX+";端面孔Z0到18(30,0)D4;端面孔Z0到18(-15,25.980762)D4;端面孔Z0到18(-15,-25.980762)D4",
                     SIX.split(";端面孔Z0到18(-42,0)")[0]):
            _,doc=compact_model._compile(text)
            with self.subTest(text=text),self.assertRaisesRegex(ValueError,"均布"):
                design.revise(doc,ALIAS)
        for s in ("PCD改为120","孔组孔径改为42","PCD改为0","端面孔直径改为0",
                  "PCD改为90，孔1右移1","孔1直径改为8，孔组孔径改为10",
                  "PCD改为90，孔位不变","PCD改为90，PCD改为88","孔阵数量改为8"):
            with self.subTest(s=s),self.assertRaises(ValueError):
                design.revise(self.doc,s)
        self.assertEqual(design.resolve(self.doc),self.spec)

    def test_rotated_group_repeated_revisions_and_short_receipts(self):
        for n in (3,7,64):
            text = ring(n)
            specs,doc = compact_model._compile(text)
            for pcd in (92,70,84):
                doc,_,after,_,_ = design.revise(doc,f"PCD改为{pcd}")
                self.assertIn(f"{n}孔 PCD{pcd} ",design.summarize(doc,after,0,"孔阵"))
                for i,op in enumerate(after["operations"][1:],1):
                    x,y = specs[0]["operations"][i]["centers"][0]
                    self.assertLess(math.dist(op["centers"][0],[x*pcd/84,y*pcd/84]),3e-6)
        for options in ([],["--final-only"]):
            message = self.preview("--do",text,"--then","PCD改为90，孔组孔径改为3",*options)
            self.assertIn("64孔 PCD90、孔径3",message)
            self.assertLess(len(message),120)

    def test_next_query_and_appended_chain_preview(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        leaf = root/"pack"/"法兰.Z3PRT"
        leaf.parent.mkdir()
        leaf.write_bytes(b"offline")
        nominal = dict(drivers_mm={},material="待定",features=2,bounds_mm=[-60,-60,0,60,60,18],volume_mm3=1)
        write_json(root/"input.json",[self.spec])
        write_json(root/"design.json",self.doc)
        write_json(root/"design_state.json",dict(format=1,generation=0,changes={},sha256=digest(leaf),
                                               design_sha256=design.fingerprint(self.doc)))
        write_json(root/"verified.json",dict(parts={"法兰":dict(nominal=nominal)},files_sha256={leaf.name:digest(leaf)}))
        self.assertIn("6孔 PCD84 mm，孔径8",self.preview("--next",root,"--do","查孔阵"))
        self.assertIn("6孔 PCD84→90、孔径8→10",self.preview("--next",root,"--do",ALIAS))
        msg,_ = chain86._base_edit(SimpleNamespace(kind="design",src=root),EDIT,[])
        self.assertIn("6孔 PCD84→90、孔径8→10",msg)
