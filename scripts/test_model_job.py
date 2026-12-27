"""Offline tests for the short Chinese interface and multi-part construction."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from assembly import digest
import model_job
import plate_cn
import quick
import quick_cn


class ModelJobTests(unittest.TestCase):
    def test_make_table(self):
        part={"material":"钢","ops":[["rev",0,[],[[1,3],[1,8],[10,8],[10,3]]],
                                    ["cyl",1,[5,0,0,1,12,0,0,1],[]],
                                    ["cyl",1,[-5,0,0,1,12,0,0,1],[]]]}
        table={"A":part,"B":part}
        text="按参数表重建 A 和 B，回转截面全约束。同一件"
        with self.assertRaises(ValueError):quick_cn._request(text,table)
        text=text.split("。")[0]+"。A 在 Z1 到 10 标记 M16×2 外螺纹，从高端起。"
        specs=quick_cn._request(text,table)
        jobs=model_job.plan(specs)
        self.assertEqual([s["kind"] for s in jobs[0]["steps"]],[5,7,8])
        self.assertEqual([s["kind"] for s in jobs[1]["steps"]],[5,7])
        header=model_job.header(jobs,json.dumps)
        self.assertEqual(header.count("#undef SECTION_DRIVEN"),2)
        self.assertEqual(header.count('::task()'),2)
        self.assertNotIn("drive",part)
        with self.assertRaises(ValueError):model_job.plan(specs+specs)
        with self.assertRaises(ValueError):model_job.from_table("X",dict(part,ops=[["other",1,[],[]]]))

    def test_batch_limits(self):
        a=dict(kind="hole",base=[0,0,1],d=2,length=20)
        b=dict(a,base=[4,0,1])
        self.assertEqual(len(model_job.grouped([a,b])),1)
        for other in (a,dict(b,base=[2,0,1]),dict(b,d=3),dict(b,length=19),
                      dict(b,axis=[1,0,0]),dict(b,base=[4,0,-1])):
            self.assertEqual(model_job.grouped([a,other]),[a,other])

    def test_dimensions_plate_and_flange(self):
        flange=plate_cn.parse("做个法兰，外径160，厚20，中心孔80，材料40Cr 调质，在直径130的分度圆上均布8个直径9的通孔，起始角15度，上面沉孔直径15深6")
        self.assertEqual(flange["material"],"40Cr 调质")
        plan=model_job.plan([flange])[0]
        self.assertEqual(plan["drivers_mm"],{"CenterD":80})
        self.assertEqual(plan["steps"][-1]["args"],[14,7,7.5])
        plate=plate_cn.parse("做一块底板，120×80×12，四角R4，在(20,20)、(100,60)各打Ø8通孔，下面沉孔直径15深5")
        plan=model_job.plan([plate])[0]
        self.assertEqual(plan["steps"][-1]["args"],[-1,6,7.5])
        self.assertEqual(plan["steps"][1]["points"],[[20,20],[100,60]])
        self.assertIsNone(plate_cn.parse("把轴套的外径改成25"))

    def test_unclear_requests(self):
        for text in ["做法兰，厚8","做法兰，外径90，内径100，厚5","做法兰，外径100厚8，带加强筋",
                     "做底板，120×80×10，在(2,2)打直径10通孔","做法兰，外径80厚5，PCD75均布4个Ø9通孔",
                     "做法兰，外径80厚5，沉孔直径6深2","做底板，长20宽30厚4，厚3"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                plate_cn.parse(text)

    def test_reuse_generated_part(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            pack=root/"pack"
            pack.mkdir()
            part=pack/"Shell.Z3PRT"
            part.write_bytes(b"first")
            info=dict(nominal=dict(features=7,volume_mm3=420,drivers_mm={"bR05":32}))
            data=dict(parts={"Shell":info},files_sha256={part.name:digest(part)})
            (root/"verified.json").write_text(json.dumps(data),encoding="utf8")
            (root/"quick.json").write_text("{}",encoding="utf8")
            alias=root/"labels.json"
            alias.write_text(json.dumps(dict(parts={"壳":"Shell"},drivers={"Shell":{"内半径":"bR05"}})),encoding="utf8")
            with patch("quick.run_native",side_effect=AssertionError("unexpected SDK job")), redirect_stdout(StringIO()) as out:
                args=["--source",str(pack),"--alias",str(alias)]
                quick.main(["--say","查一下壳的参数",*args,"--execute"])
                quick.main(["--say","壳的内半径是多少？",*args,"--execute"])
                self.assertIn("Shell 内半径(bR05)=32 mm",out.getvalue())
                quick.main(["--say","壳的内半径改到33",*args])
                quick.main(["--say","壳的内半径改到32",*args,"--execute"])
                self.assertIn("内半径(bR05)=32",out.getvalue())
                self.assertIn("32→33",out.getvalue())
                self.assertIn("跳过",out.getvalue())
                part.write_bytes(b"new")
                with self.assertRaisesRegex(ValueError,"版本"):
                    quick.main(["--say","查一下壳的参数",*args,"--reuse",str(root)])
