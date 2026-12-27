"""Offline routing and scope tests with synthetic parts."""
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
import holes83
import library83
import modules82
import quick
import seat83
import language83_drive as disk


class Local83Tests(unittest.TestCase):
    def setUp(self):
        self.p=dict(kind="hole_group",centers=[[45,3],[12,5]],z=3,length=20,d=10)
        self.src=dict(operations=[self.p,dict(self.p,d=20,length=3)])
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def test_size(self):
        spec,u=holes83.plan(self.src,"2个安装孔由10改到11，孔位不变")
        self.assertEqual(u["axes"],[[45,3,13],[12,5,13]])
        self.assertEqual([11,20],[o["d"] for o in spec["operations"]])
        self.assertEqual(self.p["d"],10)

    def test_exclusive(self):
        for s in ["2个安装孔由10改到20","2个孔10改22","2个孔10改11，沉孔也改",
                  "3个安装孔10改11","2个安装孔10改10","2个安装孔10改0"]:
            with self.assertRaises(ValueError):holes83.plan(self.src,s)
        self.src["operations"].append(dict(self.p))
        with self.assertRaises(ValueError):holes83.plan(self.src,"2个安装孔10改为11")
        self.assertIn("×2组",holes83.describe(self.src))

    def test_names(self):
        for n in range(6):
            doc=dict(format=1,origin=[0,0,0],ids=[3],ops=[self.p])
            (self.root/f"套筒{n}.json").write_text(json.dumps(doc),encoding="utf8")
        self.assertIn("缩小范围",library83.search(self.root,"套筒"))
        self.assertIn("套筒3.json",library83.search(self.root,"套筒3"))
        with self.assertRaises(ValueError):library83.search(self.root,"无关")

    def test_no_blind_reassignment(self):
        bore=dict(kind="bore",base=[0,0,1],variable="Ax",length=18,d=20)
        seed=dict(kind="extrude",z=0,length=21,cut=True,points=[[8,-2],[14,-2],[14,2],[8,2]])
        group=dict(ops=[bore,seed,{}, {}, {}])
        target=dict(ops=[dict(bore,d=22),dict(seed,points=[[9,-2],[15,-2],[15,2],[9,2]]),{}, {}, {}])
        src=dict(name="A",operations=[bore,seed,dict(kind="polar_feature",count=4,center=[0,0])])
        dest=dict(src,operations=[target["ops"][0],*src["operations"][1:]])
        def try_update():
            return seat83.can_update(self.root,group,target,src,dest,[1,2,3])
        self.assertIsNone(try_update())
        note=dict(parts=dict(A=dict(nominal=dict(drivers_mm=dict(Ax=20),templates=["FtPtnFtr"]))))
        (self.root/"verified.json").write_text(json.dumps(note),encoding="utf8")
        self.assertEqual(try_update()["depth"],4)
        target["ops"][0]["d"]=36
        self.assertIsNone(try_update())
        target["ops"][0]["d"]=22
        target["ops"][1]["length"]=22
        self.assertIsNone(try_update())
        target["ops"][1]["length"]=21
        dest["operations"].append(self.p)
        self.assertIsNone(try_update())

    def test_count(self):
        doc=dict(parameters={"plateT":12},model={"name":"A"},labels={"盘厚":"plateT"})
        with patch.object(disk,"_record",return_value=(doc,{"holeCount":5})):
            plan=disk.rewrite(self.root,"盘厚加2，五孔改七孔，沉孔跟随")
            self.assertEqual(plan[-2:],["plateT=14,holeCount=7","--rebuild"])
            with self.assertRaises(ValueError):disk.rewrite(self.root,"六孔改八孔")

    def make_module(self,near=False):
        # Independent driver and mounting axes. No actual model or SDK is needed.
        group=[dict(kind="bore",variable="PortB",base=[0,0,-1],length=18,d=40)]
        points=[[16,-2],[24,-2],[24,2],[16,2]]
        for _ in range(4):
            group.append(dict(kind="extrude",points=points,z=-1,length=18,cut=True))
            points=[[-y,x] for x,y in points]
        block=dict(kind="box",min=[-60,-70,0],size=[120,140,16])
        recipe=dict(format=1,source="检修板",origin=[0,0,0],ops=group,ids=list(range(9,14)))
        src=dict(name="独立座",material="待定",operations=[block])
        src=modules82.apply(src,recipe,[0,0,0],None,4)
        src["operations"].append(dict(kind="hole_group",d=8,z=-1,length=18,
                                      centers=[[25 if near else 40,0],[-40,0]]))
        part=self.root/"pack"/"独立座.Z3PRT"
        part.parent.mkdir()
        part.write_bytes(b"deterministic unit test placeholder")
        nominal=dict(drivers_mm=dict(PortB=40),templates=["FtPtnFtr","FtHoles"],features=2,
                     material="待定",volume_mm3=200000,bounds_mm=[-60,-70,0,60,70,16])
        receipt=dict(passed=True,files_sha256={part.name:seat83.digest(part)},
                     parts={"独立座":dict(nominal=nominal)})
        for k,v in [("input",[src]),("verified",receipt),("module",recipe)]:
            (self.root/(k+".json")).write_text(json.dumps(v),encoding="utf8")
        return src,receipt

    def test_group_joint_preview(self):
        src,_=self.make_module()
        text="PortB改为42，四向槽深不变，2个安装孔从8改到9，孔位不变"
        result=StringIO()
        with patch("native.build",side_effect=AssertionError("offline")),redirect_stdout(result):
            self.assertEqual(quick.main(["--next",str(self.root),"--do",text]),0)
        self.assertIn("合并局改",result.getvalue())
        args=holes83._split("2个安装孔从8改到9，孔位不变，PortB改为42，保持槽深")
        new,u,h,group,span=holes83.combined(self.root,src,*args)
        self.assertEqual((u["old"],u["new"],u["depth"],h["old"],h["new"]),(40,42,4,8,9))
        self.assertEqual((group["ops"][0]["d"],span),(42,"2-4"))
        self.assertEqual(new["operations"][-1]["centers"],src["operations"][-1]["centers"])
        self.assertEqual(src["operations"][-1]["d"],8)
        self.assertEqual(new["operations"][-1]["d"],9)
        self.assertEqual(group["ops"][1]["points"][1],[25,-2])

    def test_reject_partial_or_inconsistent(self):
        src,_=self.make_module()
        text="PortB改为42，四向槽深不变，2个安装孔从8改到9，孔位不变"
        for phrase in [text+"，削薄底板1",text+"，2个孔从8改到10",text.replace("四向","三向"),
                       text.replace("8改到","7改到"),text.replace("PortB","PortA"),
                       text.replace("孔位不变","孔位向右移1"),text.replace("42","4 2")]:
            with self.subTest(phrase=phrase),self.assertRaises(ValueError):
                holes83.combined(self.root,src,*holes83._split(phrase))

    def test_reject_overlapping_groups(self):
        src,_=self.make_module(near=True)
        with self.assertRaisesRegex(ValueError,"范围相交"):
            holes83.combined(self.root,src,"PortB改为42，四向槽深不变","2个孔从8改到9")

    def test_fast_preflight_needs_bound_result(self):
        src,r=self.make_module()
        name=src["name"]
        sha=next(iter(r["files_sha256"].values()))
        old=dict(PortB=40)
        fn=seat83._verified_before
        value=fn(r,name,sha,old)
        self.assertIsNotNone(value)
        self.assertIsNone(fn(r,name,sha+"0",old))
        self.assertIsNone(fn(r,name,sha,dict(PortB=41)))
        self.assertIsNone(fn(dict(r,passed=False),name,sha,old))
        sample=dict(features=value["templates"],material=value["material"],volume_mm3=value["volume_mm3"],
                    bodies=[dict(box_mm=value["bounds_mm"])])
        seat83._match_before(sample,value)
        with self.assertRaises(ValueError):
            seat83._match_before(dict(sample,volume_mm3=200002),value)
        del r["passed"]
        self.assertIsNone(fn(r,name,sha,old))
        r["parts"][name].update(measured_at_end=True,completed_steps=2)
        self.assertEqual(fn(r,name,sha,old),value)

    def test_group_feature_count(self):
        rec=dict(before=dict(features=["FtPtnFtr"]),after=dict(features=["FtPtnFtr","FtDeOffset"]))
        log=[["seat_slots","offset"]]
        with self.assertRaises(ValueError):
            seat83._slot_method(log,rec,"offset",True)
        rec["after"]["features"].append("FtDeOffset")
        self.assertEqual(seat83._slot_method(log,rec,"offset",True),"offset")
