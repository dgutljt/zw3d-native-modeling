"""Small, self-contained fixtures. No ZW3D process."""
import copy
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from assembly import digest
import design
import model_job
import quick
from zw3d import write_json


def disk():
    return dict(parameters=dict(t=8,n=6,D=9),labels={"盘厚":"t","孔数":"n","中心孔直径":"D"},
        checks={"留底":"t>2"},direct={"D":"Bore"},
        features={"沉孔":[[3,"centers"]],"孔位":[[2,"centers"]]},
        rings=[dict(name="安装孔",count="n",layers=[2,3],center=[0,0],pcd=56,angle=30)],
        model=dict(name="盘件",material="钢",operations=[
            dict(kind="cylinder",base=[0,0,0],d=80,length="=t"),
            dict(kind="bore",base=[0,0,-1],d="=D",length="=t+2",variable="Bore"),
            dict(kind="hole_group",d=4,z=-1,length="=t+2",centers=[]),
            dict(kind="hole_group",d=7,z="=t-2",length=3,centers=[])]))


class DesignTests(unittest.TestCase):
    def test_packaged_examples(self):
        assets=Path(__file__).resolve().parents[1]/"assets"
        bracket=json.loads((assets/"design_bracket.json").read_text(encoding="utf8"))
        adapter=json.loads((assets/"design_adapter.json").read_text(encoding="utf8"))
        _,_,spec,_,_=design.revise(bracket,"底板四个外角倒R8，孔口倒C1.5，保持底板厚度14毫米")
        self.assertEqual([spec["operations"][i]["size"] for i in (1,8)],[8,1.5])
        self.assertEqual(len(model_job.plan([spec])[0]["steps"]),10)
        doc,_,_,_,_=design.revise(adapter,"盘厚加2，六孔改八孔，沉孔跟随，止口不动")
        _,a,b,c,_=design.revise(doc,"止口直径改为29.6毫米")
        self.assertEqual(design.direct_target(doc,a,b,c),{"bR01":14.8})
        with self.assertRaises(ValueError):design.revise(doc,"盘厚加2，保持盘厚为12")
        with self.assertRaises(ValueError):design.revise(doc,"止口直径改成R8")

    def test_chain_equals_combined(self):
        initial=disk()
        first=design.revise(initial,"盘厚加2毫米")[0]
        second,_,result,_,_=design.revise(first,"六孔改八孔，沉孔跟随")
        combined,_,other,_,_=design.revise(initial,"盘厚从8改到10，6孔改成8孔，沉孔跟随")
        self.assertEqual(second,combined)
        self.assertEqual(other,result)
        self.assertEqual(len(model_job.plan([result])[0]["steps"]),4)
        a,b=result["operations"][2:]
        self.assertEqual((a["length"],b["z"]),(12,8))
        self.assertEqual(len(a["centers"]),8)
        self.assertEqual(a["centers"],b["centers"])
        self.assertEqual(initial,disk())
        self.assertIn("起角30°",design.summarize(second,result,2,"孔组"))

    def test_native_only_when_safe(self):
        src=disk()
        for words,expected in [("中心孔扩大到10",{"Bore":10}),("盘厚加2，中心孔改到10",{})]:
            _,a,b,c,_=design.revise(src,words)
            self.assertEqual(design.direct_target(src,a,b,c),expected)
        item=copy.deepcopy(src)
        item["model"]["operations"][0]["d"]="=D+71"
        _,a,b,c,_=design.revise(item,"中心孔改到10")
        self.assertEqual(design.direct_target(item,a,b,c),{})

    def test_keep_and_follow(self):
        for s in ["盘厚加2，沉孔跟随","六孔改八孔，孔位不动","盘厚加2，盘厚不变","中心孔从8改到10",
                  "八孔改六孔","再增加1毫米","六孔改八孔，未知跟随","盘厚加2，盘厚加2","孔数改为6.5",
                  "盘厚改到1毫米","盘厚增加1度","不要改盘厚加2"]:
            with self.subTest(s=s),self.assertRaises(ValueError):design.revise(disk(),s)
        _,_,_,c,_=design.revise(disk(),"再增加1毫米",{"t":[7,8]})
        self.assertEqual(c,{"t":9})

    def test_angle_and_group(self):
        d=dict(parameters=dict(a_deg=20,t=14),aliases=["支架"],labels={"倾角":"a_deg","底板厚度":"t"},
               model=dict(name="双筋支架",material="钢",operations=[
                  dict(kind="box",min=[0,0,0],size=[20,20,"=t"]),
                  dict(kind="cylinder",base=[4,4,2],length=5,axis=["=cosd(a_deg)",0,"=sind(a_deg)"],d=4)]))
        new,_,_,_,_=design.revise(d,"把支架倾角改为25度，底板加厚3毫米")
        self.assertEqual(new["parameters"],dict(a_deg=25,t=17))
        with self.assertRaises(ValueError):design.revise(d,"倾角改为25毫米")

    def test_direct_bore_respects_unified_step_request(self):
        import live84
        doc = disk()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"job"
            part = root/"pack"/"盘件.Z3PRT"
            part.parent.mkdir(parents=True)
            part.write_bytes(b"fixture")
            sha = digest(part)
            nominal = dict(drivers_mm={"Bore":9},material="钢",features=4,
                           bounds_mm=[-40,-40,0,40,40,8],volume_mm3=1200)
            write_json(root/"input.json",[design.resolve(doc)])
            write_json(root/"design.json",doc)
            write_json(root/"design_state.json",dict(format=1,generation=0,changes={},
                       sha256=sha,design_sha256=design.fingerprint(doc)))
            write_json(root/"verified.json",dict(parts={"盘件":dict(nominal=nominal)},
                       files_sha256={part.name:sha}))
            for step in (False,True):
                cmd = live84.continuation(root,"中心孔改为11",step,unified=True)
                with patch.object(quick,"run_native",side_effect=RuntimeError("offline")) as invoke:
                    with self.assertRaisesRegex(RuntimeError,"offline"):
                        quick.main([*cmd,"--out",str(root.parent/"next"),"--execute"])
                    items,args,_ = invoke.call_args.args
                    self.assertEqual(items[0]["set_mm"],{"Bore":11})
                    self.assertIs(args.step,step)

    def test_portable_and_stale(self):
        doc=disk()
        def fake(specs,run,execute,**kw):
            (run/"pack").mkdir(parents=True)
            path=run/"pack/盘件.Z3PRT"
            path.write_bytes(b"saved")
            n=dict(drivers_mm={"Bore":9},material="钢",bounds_mm=[-40,-40,0,40,40,10],
                   features=4,volume_mm3=1200)
            write_json(run/"input.json",specs)
            write_json(run/"verified.json",dict(files_sha256={path.name:digest(path)},parts={"盘件":dict(nominal=n)}))
        with tempfile.TemporaryDirectory() as temp,redirect_stdout(StringIO()):
            root=Path(temp)
            write_json(root/"d.json",doc)
            with patch.object(model_job,"build",side_effect=fake) as called:
                quick.main(["--design",root.joinpath("d.json").as_posix(),"--say","盘厚加2",
                            "--execute","--out",str(root/"one")])
                (root/"one").rename(root/"two")
                dest=root/"two"
                self.assertEqual(quick.main(["--next",str(dest),"--say","再增加1毫米"]),0)
                self.assertEqual(quick.main(["--next",str(dest),"--say","盘厚改到10毫米","--execute"]),0)
                self.assertEqual(called.call_count,1)
                (dest/"design.json").write_text(json.dumps(doc),encoding="utf8")
                with self.assertRaises(ValueError):design.load_previous(dest)
