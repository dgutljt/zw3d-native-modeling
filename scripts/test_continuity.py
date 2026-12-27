"""Small synthetic examples. The native process is always replaced with a fixture."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import continuity as cont
from assembly import digest
from zw3d import write_json


class ContinuityTests(unittest.TestCase):
    leaf="Body.Z3PRT"

    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.base=self.root/"base"
        (self.base/"pack").mkdir(parents=True)
        path=self.base/"pack"/self.leaf
        path.write_bytes(b"baseline")
        self.original=digest(path)
        self.values={"Inner":12.0,"Outer":20.0,"Length":30.0}
        spec=dict(nominal=dict(material="钢",drivers_mm=self.values,volume_mm3=500,
                               features=3,bounds_mm=[-20,-20,0,20,20,30]))
        write_json(self.base/"verified.json",dict(parts={"Body":spec},files_sha256={self.leaf:self.original}))
        write_json(self.base/"零件别名.json",dict(parts={"壳":"Body"},drivers={"Body":{
            "内腔半径":"Inner","法兰半径":"Outer","法兰长度":"Length"}}))
        write_json(self.base/"复建工序.json",[dict(name="Body",operations=[
            dict(kind="hole_group",centers=[[16,0],[-16,0]],d=2,z=0,length=32),
            dict(kind="hole_group",centers=[[-16,0],[16,0]],d=3,z=25,length=7)])])

    def fake(self,items,args,run):
        request,=items
        self.assertEqual(digest(Path(request["source"])),request["source_sha256"])
        self.assertEqual(request["before_mm"],{k:self.values[k] for k in request["set_mm"]})
        def shot():
            return dict(variables={k:dict(value=v,editable_mm=True,expression=str(v),sdk_type=[0,1,1])
                                   for k,v in self.values.items()},span_mm=[40,40,30],features=["a","b","c"],
                        material="钢",volume_mm3=500,bodies=[{}])
        before=shot()
        self.values.update(request["set_mm"])
        after=shot()
        part=dict(before=before,after=after,source_sha256=request["source_sha256"],
                  changed=list(request["set_mm"]))
        (run/"pack").mkdir(parents=True)
        path=run/"pack"/self.leaf
        path.write_text(json.dumps(self.values),encoding="ascii")
        result=dict(parts={self.leaf:part},files_sha256={self.leaf:digest(path)})
        write_json(run/"verified.json",result)
        return result

    def test_three_rounds_moved_directory(self):
        prior=self.base
        previous=self.original
        with patch.object(cont.quick,"run_native",side_effect=self.fake) as calls,redirect_stdout(StringIO()):
            for n,words in enumerate(["内腔半径从12改到12.03毫米","法兰半径增加0.5毫米","内腔半径再增加10微米"],1):
                out=self.root/str(n)
                self.assertEqual(cont.main([str(prior),"--say",words,"--out",str(out),"--execute"]),0)
                chain=json.loads((out/"continuity.json").read_text("utf8"))
                self.assertEqual(chain["parent_sha256"],previous)
                self.assertEqual(chain["generation"],n)
                self.assertEqual(chain["retained_count"],2)
                previous=chain["sha256"]
                prior=self.root/("copy"+str(n))
                shutil.copytree(out,prior)
            self.assertEqual(calls.call_count,3)
        state=cont.load(prior/"pack","壳")
        self.assertEqual(state["values"],dict(Inner=12.04,Outer=20.5,Length=30))
        self.assertIn("法兰半径(Outer)=20.5",cont.describe(state,"法兰"))
        self.assertIn("2×Ø2/Ø3 对置，中心距32",cont.describe(state,"孔组"))
        self.assertNotIn("PCD",cont.describe(state,"孔组"))
        self.assertEqual(cont.change(state,"再减少0.01毫米"),("Inner",12.04,12.03))
        self.assertEqual(digest(self.base/"pack"/self.leaf),self.original)

    def test_refuse_stale_or_ambiguous(self):
        state=cont.load(self.base,"壳")
        for text in ["内腔半径从11改为13","内腔半径减少13","内腔半径增加0.00001","再增加1毫米",
                     "内腔半径增加1，法兰半径改为22","内腔半径加大一点","不要改内腔半径改成13"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                cont.change(state,text)
        with patch.object(cont.quick,"run_native",side_effect=AssertionError("unexpected SDK job")),redirect_stdout(StringIO()):
            self.assertEqual(cont.main([str(self.base),"--say","壳的内腔半径改为12","--execute"]),0)
            self.assertEqual(cont.main([str(self.base),"--say","法兰半径增加1"]),0)
            (self.base/"pack"/self.leaf).write_bytes(b"stale")
            with self.assertRaisesRegex(ValueError,"不匹配"):
                cont.main([str(self.base),"--say","法兰半径增加1","--execute"])

    def test_multiple_direct_edits(self):
        run=self.root/"two"
        with patch.object(cont.quick,"run_native",side_effect=self.fake) as calls,redirect_stdout(StringIO()):
            cont.main([str(self.base),"--say","内腔半径改为13，法兰半径加0.5毫米","--out",str(run),"--execute"])
            self.assertEqual(calls.call_count,1)
        state=cont.load(run)
        self.assertEqual(state["values"],dict(Inner=13,Outer=20.5,Length=30))
        self.assertIn("20.5",cont.describe(state,"结构"))
        with self.assertRaises(ValueError):cont.change(state,"再加1")

    def test_reject_reverted_previous_driver(self):
        state=cont.load(self.base)
        run=self.root/"edited"
        result=self.fake([dict(source=str(state["path"]),source_sha256=self.original,
                              set_mm={"Outer":21},before_mm={"Outer":20})],None,run)
        result["parts"][self.leaf]["after"]["variables"]["Inner"]["value"]=10
        with self.assertRaises(ValueError):cont.finish(state,run,result,"Outer",21)
        self.assertFalse((run/"continuity.json").exists())
