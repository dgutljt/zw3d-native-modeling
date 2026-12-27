"""No CAD, no networking. Run with unittest discovery."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import client
import config82
import features
import modules82 as mod
import quick
import series82
from argparse import Namespace


class RevisionTests(unittest.TestCase):
    def test_video_stays_outside_other_clients(self):
        import os,explode
        with tempfile.TemporaryDirectory() as temp,patch.dict(os.environ,{},clear=True):
            path=Path(temp)/"scene.json"
            path.write_text(json.dumps({"pack":"unknown","video":True}),encoding="utf8")
            with self.assertRaisesRegex(ValueError,"Codex"):
                explode.prepare(path,Path(temp)/"out")

    def test_batch_edits_accumulate(self):
        data=Namespace(compact="零件支撑;底板170×118×18四角R9;四角孔D11边距16",
                       then=["底板厚度改成19","Z通孔8@(0,0,19)"])
        rows,source=series82.revisions(data)
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[0][1]["parameters"]["t"],18)
        self.assertEqual(rows[-1][2]["operations"][-1]["length"],21)
        self.assertIsNone(source)
        data.then[-1]="Z通孔8@(0,0,18)"
        with self.assertRaises(ValueError):series82.revisions(data)

    def test_native_family_patch(self):
        cols,rows=config82.parse_rows("S1:a=4,b=5;S2=S1:b=6")
        self.assertEqual(rows["S2"],{"a":4,"b":6})
        _,updated=config82.parse_rows("S1:a=3",cols,rows,"S2")
        self.assertEqual(updated,{"S1":{"a":3,"b":5}})
        self.assertEqual(rows["S1"]["a"],4)
        with self.assertRaises(ValueError):config82.parse_rows("S3=S5:a=6",cols,rows)

    def test_preview_three_clients(self):
        with patch("native.build",side_effect=AssertionError):
            for host in ("codex","workbuddy","dsh"):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    client.main(["--host",host,"--","--hybrid","--say",
                                "入口120×90，出口直径60，长160，壁厚2","--then","偏移15"])
                self.assertIn("2 版",out.getvalue())

    def test_reuse_saved_group_on_new_part(self):
        src=dict(name="母件",material="待定",operations=[
            dict(kind="box",min=[0,0,0],size=[30,30,10]),
            dict(kind="bore",base=[10,10,-1],length=12,d=6,variable="D")])
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp); f=folder/"母件.json";g=folder/"g.json"
            f.write_text(json.dumps(src),encoding="utf8")
            with contextlib.redirect_stdout(io.StringIO()):
                quick.main(["--module","--source",str(f),"--take","2","--origin","10","10","0","--save",str(g)])
            group=json.loads(mod.read(g))
            target=mod.apply(src,mod.bind(group,"1.d=7"),[20,20,0],None,driver="D2")
            self.assertEqual(target["operations"][-1]["base"],[20,20,-1])
            self.assertEqual(features.plan(target)["drivers_mm"],{"D":6,"D2":7})
            self.assertEqual(len(src["operations"]),2)
            with self.assertRaises(ValueError):mod.indices("2-6",2)

    def test_resume_does_not_restore_seed_location_or_name(self):
        src=dict(name="母件",operations=[dict(kind="bore",base=[10,10,-1],length=12,d=6,variable="D")])
        group=mod.located(mod.pack(src,"1",[10,10,0]),[80,80,0],"PortD")
        first=mod.bind(group,"1.d=8")
        obj=mod.located(first,first["origin"])["ops"][0]
        self.assertEqual((obj["base"],obj["variable"],obj["d"]),([80,80,-1],"PortD",8))

    def test_offset_ring(self):
        spec=dict(name="A",material="待定",operations=[
            dict(kind="box",min=[0,0,0],size=[90,90,10]),
            dict(kind="bolt_circle",count=6,pcd=32,d=4,z=-1,length=12)])
        group=mod.bind(mod.pack(spec,"2",[0,0,0]),"1.count=8")
        result=mod.apply(spec,group,[40,40,0],"2")
        steps=features.plan(result)["steps"]
        self.assertEqual(steps[-2]["args"][:2],[56,40])
        self.assertEqual(steps[-1]["args"],[8,32,40,40])
        with self.assertRaises(ValueError):mod.bind(group,"1.count=8.5")

    def test_shared_rib_dimensions(self):
        obj=dict(ops=[dict(kind="rib",height=-10,width=5,root=2),
                      dict(kind="revolve_at",points=[[0,0],[0,12],[3,12],[3,0]])])
        new=mod.tune(obj,"筋高加1，外半径加0.5，根圆角2.5")
        self.assertEqual(new["ops"][0]["height"],-11)
        self.assertEqual(new["ops"][1]["points"][-2],[3,12.5])
        with self.assertRaises(ValueError):mod.tune(obj,"根圆角3，根圆角4")

    def test_native_ring_rejects_asymmetric_inputs(self):
        a=dict(kind="bore",base=[0,0,-1],length=12,d=6,variable="D")
        b=dict(kind="extrude",z=-1,length=12,points=[[2,-1],[4,-1],[4,1],[2,1]],cut=True)
        c=dict(b,points=[[-2,1],[-4,1],[-4,-1],[-2,-1]])
        self.assertEqual(mod.radial([a,b,c],2)["pcd"],6)
        c["points"][0][0]=-3
        with self.assertRaises(ValueError):mod.radial([a,b,c],2)


if __name__=="__main__":
    unittest.main()
