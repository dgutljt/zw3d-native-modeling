"""Request translation only. Never launches the SDK."""
from contextlib import redirect_stdout
from io import StringIO
import unittest

from plain_cn import parse
import quick


class PlainChineseTests(unittest.TestCase):
    aliases = ({"侧板": "Plate", "销": "Pin"}, {"plate": {"座孔": "D"}, "pin": {"导向长": "L"}})

    def test_show(self):
        for text in ["请查一下侧板和销的可改参数", "侧板、销有哪些尺寸能改？", "查看 侧板 及 销 的变量"]:
            with self.subTest(text=text):
                self.assertEqual(parse(text), {"mode": "show", "argv": ["--show", "侧板", "销"]})
        self.assertEqual(parse("查参")["argv"], ["--show"])

    def test_multi_part_aliases(self):
        for text in ["请帮我把侧板的座孔改到42毫米，销的导向长改为4.62",
                     "侧板座孔设为４．２厘米；销导向长调至4620μm",
                     "侧板.座孔=42 mm 并将销 导向长设置成0.462公分。"]:
            with self.subTest(text=text):
                self.assertEqual(parse(text, self.aliases),
                                 {"mode": "edit", "argv": ["侧板.座孔=42", "销.导向长=4.62"]})
        self.assertEqual(parse("A.D=1英寸，L=0.01米")["argv"], ["A.D=25.4", "A.L=10"])
        self.assertEqual(parse("将孔径修改为Φ20")["argv"], ["孔径=20"])

    def test_turn_to_preview(self):
        for text in ["做一个阶梯轴套，命名为定位套，外径32长18，外径42长8，通孔20，材料45钢",
                     "创建名为定位套的阶梯轴套，第一段Φ32×18，第二段长度8外径42，内径20，材质为45钢",
                     "请新建阶梯轴套，单位厘米，名称定位套，3.2x1.8，4.2×0.8，通孔2，材料45钢"]:
            with self.subTest(text=text):
                result = parse(text)
                self.assertEqual(result, {"mode": "turn", "argv":
                    ["--turn", "定位套", "32x18", "42x8", "--bore", "20", "--material", "45钢"]})
                with redirect_stdout(StringIO()) as stream:
                    self.assertEqual(quick.main(result["argv"]), 0)
                self.assertIn("总长 26", stream.getvalue())
        self.assertEqual(parse("新建一个垫环，外径58毫米，厚4，内径50，材料40Cr 调质")["argv"],
                         ["--turn", "垫环", "58x4", "--bore", "50", "--material", "40Cr 调质"])

    def test_ambiguity(self):
        for text in ["A.D从20改到22", "A.D=23，a.d=24", "D改成1.0001", "D=0",
                     "A.D改成20左右", "D改成10？", "A.D=20，B.L=22，Z=3", "A.D=3，B.L增加2",
                     "创建轴套，32×18", "建实心轴，外径30，长10，通孔12", "做轴，30×2cm",
                     "创建轴，外径42", "创建轴，30x5，材料45钢，材料铝", "创建轴套，20x18，内径21",
                     "创建阶梯轴，第一段20×18，第三段32×10", "做轴，32×18，倒角1"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse(text)

    def test_no_options_or_paths(self):
        for text in ["D=10 --execute", "查看--show", "查../x参数", "做轴，32×18，名称C:模型",
                     "做轴，32×18，材料--out", "查A\n--execute", "把-x.D改到3", "A.D=2;B.L=4",
                     "A.D=2，另存为其它文件", "做轴，32×18，材料45钢 & run"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse(text)


if __name__ == "__main__":
    unittest.main()
