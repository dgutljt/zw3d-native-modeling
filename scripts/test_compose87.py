"""Offline planning of fresh final-only jobs. Never load a CAD component."""
import contextlib
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import chain86
import compose87
import do85
import flow86
import quick
from test_bracket85 import SUPPORT


PAD = "底面 局部(-24,-60) D5通孔 直线阵列3个 步距(24,0)"
EAR = "斜面朝-X 以D36圆边为中心 U沿+Y 局部(30,0) D5盲孔深4"
START = ["--do",SUPPORT,"--then",PAD,"--name","定位孔","--then",EAR,"--name","工艺孔"]
EDIT = "倾角改为24度，筋数改为4，安装槽位置不动"
RING = "顶面 以D32孔为中心 环槽外径46内径38深2"


class Compose87Tests(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(TemporaryDirectory())).resolve()/"new"
        self.enterContext(patch("native.resolve_tools",side_effect=AssertionError("offline only")))

    def test_final_dimensions_and_real_axis_confirmation(self):
        cmd = START+["--then",EDIT,"--then","工艺孔深度改为6","--final-only"]
        args = flow86._parse(cmd)
        _,items,notes,_ = compose87.plan(args,do85.create(args.do))
        self.assertEqual([x["name"] for x in items],["定位孔","工艺孔"])
        self.assertEqual(items[1]["overrides"],{"depth":6.})
        self.assertEqual(items[1]["request"],chain86.request_for(items[1]))
        self.assertIn("倾角18→24",notes[0])
        self.assertIn("筋数3→4",notes[0])
        point,axis,_ = items[1]["_target_axis"]
        normal = [-v for v in axis]
        frame = dict(origin=point,normal=normal,u=[0,1,0],v=[-normal[2],0,normal[0]])
        plan = dict(frame=frame,operations=[{}])
        chain86.check_plan(items[1],plan)
        frame["origin"] = [point[0],point[1]+2,point[2]]
        with self.assertRaisesRegex(ValueError,"定位轴"):
            chain86.check_plan(items[1],plan)
        with contextlib.redirect_stdout(StringIO()) as log:
            self.assertEqual(quick.main(cmd+["--out",str(self.out)]),0)
        self.assertIn("1 个基版和 2 项追加",log.getvalue())
        self.assertFalse(self.out.exists())

    def test_disk_builds_final_values(self):
        args = ["--do","新建原生止口盘","--then","盘厚加2，六孔改八孔，沉孔跟随",
                "--then",RING,"--final-only"]
        with patch("drive83.main") as drive:
            _,items,_,builder = compose87.plan(flow86._parse(args),["--parametric"])
            self.assertEqual(items[0]["request"]["kind"],8)
            builder(self.out)
            cmd = drive.call_args.args[0]
            self.assertIn("plateT=16",cmd[1])
            self.assertIn("holeCount=8",cmd[1])
            self.assertNotIn("--step",cmd)
        self.assertFalse(self.out.exists())

    def test_name_cannot_shadow_design_dimensions(self):
        for start,addition,name in ((SUPPORT,PAD,"筋数"),("新建原生止口盘",RING,"盘厚")):
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,"重名"):
                quick.main(["--do",start,"--then",addition,"--name",name,
                            "--then",name+"改为4","--final-only"])

    def test_never_silently_drop_or_reinterpret_a_step(self):
        for task in (START+["--then",s] for s in (
                "这些孔深度改为6","第2项深度改为6","工艺孔沿U移动1","定位孔数量改为4",
                "耳孔改为38","倾角改为24度，忽略孔径","未识别操作","查结构")):
            with self.subTest(task=task[-1]),self.assertRaises(ValueError):
                quick.main(task+["--final-only","--out",str(self.out),"--execute"])
        for step in ("顶面 以D32孔为中心 PCD40 均布4个D3通孔 错开45度",
                     "顶面 这些孔口倒角C0.2", "这个面 局部(0,0) D2通孔"):
            with self.subTest(step=step),self.assertRaises(ValueError):
                quick.main(["--do","新建原生止口盘","--then",step,"--name","定位孔",
                            "--final-only","--out",str(self.out),"--execute"])
        with self.assertRaisesRegex(ValueError,"基准"):
            quick.main(["--do","新建原生止口盘","--then",RING,"--then","中心孔改为34",
                        "--final-only","--out",str(self.out),"--execute"])
        self.assertFalse(self.out.exists())
