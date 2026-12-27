"""Offline checks for the compact feature vocabulary and generated edit bindings."""
from contextlib import redirect_stdout
from io import StringIO
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import compact_model as cm
from assembly import digest
import continuity
import design
import model_job
from zw3d import write_json


PLATE = "零件支撑;底板170×118×18四角R9;四角孔D11边距16"
ARM = (PLATE+";斜耳X-18宽80厚12倾角18轴高72;耳凸台D52高9;"
       "双筋厚6间距62长79高52;耳孔D28倒角C1")
HUB = "零件试盘;圆盘D100厚15;中心凸台D44高8;中心孔D25;孔圈PCD78均布6孔D6沉孔D11深5"
SERIES = "零件滑套；材料45钢；轴套内径16、20、24壁厚3.5长度为内径的1.25倍"


class CompactTests(unittest.TestCase):
    def test_sleeve_batch(self):
        jobs = model_job.plan(cm.compile_text(SERIES))
        self.assertEqual([j["name"] for j in jobs],["滑套_D16","滑套_D20","滑套_D24"])
        for job,d in zip(jobs,[16,20,24]):
            self.assertEqual(job["drivers_mm"],dict(bR03=d/2,bR01=d/2+3.5,bZ02=d*1.25))
            self.assertAlmostEqual(job["expected"]["volume_mm3"],math.pi*((d+7)**2-d**2)/4*d*1.25)
        fixed=cm.compile_text("零件间隔套;轴套内径19.5壁厚4长27")
        self.assertEqual(fixed[0]["name"],"间隔套_D19p5")
        self.assertEqual(model_job.plan(fixed)[0]["drivers_mm"]["bZ02"],27)

    def test_rim_and_lean(self):
        specs,doc = cm._compile(ARM)
        self.assertEqual([s["kind"] for s in model_job.plan(specs)[0]["steps"]],
                         [1,11,7,9,2,9,9,10,12])
        _,_,part,_,touched = design.revise(doc,"倾角改为27度，耳孔直径改为30，安装孔位置不动")
        self.assertEqual(touched,["双筋"])
        boss,braces,eye,rim=part["operations"][-4:]
        self.assertEqual(eye["d"],30)
        self.assertEqual(rim["select"]["d"],30)
        self.assertEqual(rim["select"]["axis"],boss["axis"])
        self.assertAlmostEqual(boss["base"][0],-18-72*math.tan(math.radians(27)))
        self.assertEqual(braces["axis"],"y")
        for i,x in enumerate(rim["select"]["center"]):
            self.assertAlmostEqual(x,boss["base"][i]+boss["axis"][i]*boss["length"])

    def test_native_pattern_and_continuation(self):
        _,doc=cm._compile(HUB)
        new,a,b,changes,_=design.revise(doc,"中心孔增大2毫米")
        self.assertEqual(design.direct_target(doc,a,b,changes),{"centerD":27})
        next_doc,a,b,changes,touched=design.revise(new,"盘厚加1，六孔改八孔，沉孔跟随")
        self.assertFalse(design.direct_target(new,a,b,changes))
        job=model_job.plan([b])[0]
        self.assertEqual([s["args"][0] for s in job["steps"] if s["kind"]==3],[8,8])
        self.assertIn("8×Ø6/Ø11",design.summarize(next_doc,b,2,"孔组"))
        self.assertEqual(job["drivers_mm"],{"centerD":27})
        self.assertIn("沉孔",touched)
        with self.assertRaises(ValueError):
            design.revise(new,"中心孔改为46")
        new["rings"][0]["angle"]=5
        with self.assertRaises(ValueError):
            design.resolve(new)

    def test_slots_and_local_features(self):
        specs,doc=cm._compile(PLATE+";腰孔X-32Y8长30宽10沿Y;腰形孔X42Y0长26宽12沿X;"
                             "凸台X20Y20D16高7;通孔X-10Y-20D7;筋从X5Y0到X5Y40宽5高3拔模2度")
        ops=specs[0]["operations"]
        self.assertEqual(ops[3]["points"][0],[-27,-2])
        self.assertEqual(ops[4]["points"][0],[35,-6])
        self.assertTrue(ops[3]["cut"])
        _,_,part,_,_=design.revise(doc,"腰孔2长度增加2，凸台1高度改到8")
        self.assertEqual(part["operations"][4]["points"][0],[34,-6])
        self.assertEqual(len(model_job.plan([part])[0]["steps"]),10)
        with self.assertRaises(ValueError):
            design.revise(doc,"腰孔2长度改为200")

    def test_reject_before_native(self):
        for text in [PLATE+";切去一半",PLATE+";双筋厚4间距10长40高16",
                     HUB.replace("沉孔D11","沉孔D22"),HUB.replace("深5","深15"),
                     ARM.replace("倾角18","倾角95"),PLATE+";腰孔X0Y0长4宽5沿X",
                     PLATE+";通孔X83Y10D8",PLATE+";通孔X79Y54D9",PLATE+";中心孔D5;中心孔D8",
                     SERIES+";未知",SERIES.replace("20、24","20、20"),"零件a;轴套内径13.333壁厚3长20"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                cm.compile_text(text)

    def test_utf8_preview(self):
        with TemporaryDirectory() as temp, patch.object(model_job,"build") as native:
            p=Path(temp)/"简写.txt"
            p.write_text(ARM.replace(";","\n"),encoding="utf-8-sig")
            out=StringIO()
            with redirect_stdout(out):
                self.assertEqual(cm.main(["--file",str(p)]),0)
            native.assert_not_called()
            self.assertIn("9 步",out.getvalue())
            with self.assertRaises(ValueError):cm.main([ARM,"--file",str(p)])

    def test_restore_after_native_directory_switch(self):
        from contextlib import chdir
        def build(specs,run,*args,**kwargs):
            self.assertTrue(run.is_absolute())
            (run/"pack").mkdir(parents=True)
            write_json(run/"input.json",specs)
            parts,hashes={},{}
            for job in model_job.plan(specs):
                path=run/"pack"/(job["name"]+".Z3PRT")
                path.write_bytes(b"offline fixture")
                hashes[path.name]=digest(path)
                parts[job["name"]]=dict(nominal=dict(drivers_mm=job["drivers_mm"],
                    material=job["material"],features=9,bounds_mm=[0,0,0,8,8,8],volume_mm3=100))
            write_json(run/"verified.json",dict(parts=parts,files_sha256=hashes))
            import os
            os.chdir(run/"pack")
        with TemporaryDirectory() as temp, patch.object(model_job,"build",side_effect=build):
            for i,(s,extra) in enumerate([(ARM,["--say","倾角改为21度，安装孔位置不动"]),
                                          (SERIES,["--part","滑套_D16","--say","长度增加2"])]):
                root=Path(temp)/str(i)
                with chdir(temp),redirect_stdout(StringIO()):
                    cm.main([s,"--execute","--out",str(i)])
                    self.assertEqual(continuity.main([str(root),*extra]),0)


if __name__=="__main__":
    unittest.main()
