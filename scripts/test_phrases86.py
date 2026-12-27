"""Equivalent short phrases must produce the same dimensions and placements."""
from contextlib import redirect_stdout
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

import compact_model
import design
import geometry85
import hybrid
import quick
from test_inclined86 import disk, plan, tilted
from test_verify85 import entity


class Phrases86Tests(TestCase):
    def preview(self, *args):
        output = StringIO()
        with redirect_stdout(output), patch("native.build", side_effect=AssertionError):
            self.assertEqual(quick.main(list(args)), 0)
        return output.getvalue()

    def test_bracket_lengths_and_ear_angle(self):
        bracket = ("零件支架;材料Q235;底板170×118×18四角R9;四角孔D11边距16;"
                   "斜耳X-18宽80厚12倾角18轴高72;耳凸台D52高9;双筋厚6间距62长79高52;耳孔D28倒角C1")
        phrase = bracket.replace("170×118×18", "170×118×18mm").replace(
            "X-18宽80厚12倾角18轴高72", "X-18mm宽80毫米厚12mm倾角18°轴高72毫米")
        _, doc = compact_model._compile(phrase)
        self.assertEqual(doc, compact_model._compile(bracket)[1])
        expected = design.revise(doc, "倾角改为27度，安装孔位置不动")
        for words in ("把斜耳倾角调到27度", "耳板的倾斜角调整到27°", "斜耳角度从18度改为27度"):
            self.assertEqual(design.revise(doc, words+"，安装孔位置不动"), expected)
        for words in ("斜耳倾角从17度改为27度", "斜耳倾角改到27mm", "角度改到27度"):
            with self.assertRaises(ValueError):
                design.revise(doc, words)
        for words in ("倾角18mm", "倾角1 8"):
            with self.assertRaises(ValueError):
                compact_model._compile(bracket.replace("倾角18", words))

    def test_row_maps_global_to_local_only_on_known_plane(self):
        for face, step, local in (("底面", "沿X正向间距16", (16,0)),
                                  ("+X端面", "沿Z轴负方向步距12", (0,-12)),
                                  ("-Y端面", "沿+Z间距11", (11,0))):
            text = face+" 局部(-10,4) 4个直径3通孔 "
            self.assertEqual(geometry85.parse(text+step), geometry85.parse(text+f"步距{local}"))
        for step in ("沿Z正向间距14","沿X间距14","沿-X正向间距14"):
            with self.assertRaises(ValueError):
                geometry85.parse("底面 局部(0,0) 2个D3通孔 "+step)

    def test_inclined_hole_anchor_requires_matching_hole_wall(self):
        geo = tilted()
        text = "斜面朝向+X 以直径10孔为中心 U沿+Y 局部(10,5) 钻直径3的盲孔深2"
        with self.assertRaises(ValueError):
            plan(text, geo)
        geo["items"].append(entity("hole", 3, [9,15,23.25], [4,10,18,14,20,28], d=10, axis=-1,
                                   adj=[1], n=[.8,0,.6]))
        ref = "斜面朝+X 以D10圆边为中心 U沿+Y 局部(10,5) D3盲孔深2"
        self.assertEqual(plan(text,geo), plan(ref,geo))
        with self.assertRaises(ValueError):
            plan(text.replace("朝向+X", "朝向-X"),geo)
        with self.assertRaises(ValueError):
            geometry85.parse(text+" 2个 沿X正向间距15")
        geo["items"][-1]["kind"] = "shaft"
        with self.assertRaises(ValueError):
            plan(text,geo)

    def test_center_requires_a_checked_concentric_trim(self):
        geo = disk(3,split=True)
        words = "顶面 以中心孔为基准 开内径10外径16深1的环槽"
        self.assertEqual(plan(words,geo), plan("顶面 以D6孔为中心 环槽外径16内径10深1",geo))
        with self.assertRaises(ValueError):
            plan(words,disk())
        geo["items"][0]["area"] += 5
        with self.assertRaisesRegex(ValueError,"唯一中心孔"):
            plan(words,geo)

    def test_mixed_ports_axes_and_hole_count(self):
        short = "入口134×98，出口直径86，X偏移22，Y偏移-16，长146，壁厚3，两端法兰宽17厚8，四孔直径7"
        alt = ("进口134 x 98，出口Φ86，出口X方向偏移22，出口中心沿Y轴方向偏移-16，"
               "总长146毫米，壁厚3，两端法兰宽17mm、厚8mm，两端法兰各4个直径7的安装孔")
        self.assertEqual(hybrid.change({},short),hybrid.change({},alt))
        self.assertIn("每端4×Ø7",self.preview("--do",alt))
        for holes in ("每端6个直径7的孔", "共4个D7孔", "入口4个D7孔", "每端4个D0孔"):
            with self.assertRaises(ValueError):
                hybrid.change({},short.replace("四孔直径7",holes))
        with self.assertRaises(ValueError):
            hybrid.change({}, "入口120×86，进口150×100")
        with self.assertRaises(ValueError):
            hybrid.change({}, "壁厚3，厚8")

    def test_disk_count_syntax_still_checks_source_count(self):
        args = ["--do","新建原生止口盘","--then"]
        target = self.preview(*args, "盘厚加3，六孔改十孔，沉孔跟随")
        self.assertIn("holeCount=10", target)
        for words in ("把盘厚改到17，安装孔从6个改成10个，沉孔同步",
                      "盘厚增加3mm，通孔数量从六调整为十，沉孔数量同步调整"):
            self.assertEqual(self.preview(*args,words),target)
        for words in ("安装孔从7个改成10个，沉孔同步","通孔从六个改为十个，沉孔个数不变"):
            with self.assertRaises(ValueError):
                self.preview(*args,words)
