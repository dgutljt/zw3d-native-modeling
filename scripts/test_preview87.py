"""Compact design previews must match the executable parameter prefix."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import quick
from test_language83_design import BRACKET
from test_profile87 import ARM


DISK = "做一个外径120的法兰盘，厚18，中心孔40"


class Preview87Tests(TestCase):
    def setUp(self):
        self.new = Path(self.enterContext(TemporaryDirectory())).resolve()/"job"
        self.enterContext(patch("native.build",side_effect=AssertionError("preview only")))
        self.enterContext(patch("session.Session",side_effect=AssertionError("no host")))

    def preview(self, *args):
        log = StringIO()
        with redirect_stdout(log):
            self.assertEqual(quick.main(["--brief","--do",*args]),0)
        self.assertFalse(self.new.exists())
        return log.getvalue().strip()

    def test_first_part_echoes_real_values(self):
        for phrase,expected in [(DISK,"外径Ø120，盘厚18，中心孔Ø40"),
                                ("外径240的法兰盘，厚33，中心孔80","外径Ø240，盘厚33，中心孔Ø80")]:
            self.assertIn(expected,self.preview(phrase))
        ring = self.preview(DISK+"，分度圆直径84，均布6个D8通孔")
        self.assertIn("PCD84 6×Ø8",ring)
        self.assertNotIn("中心孔",self.preview("外径120的法兰盘，厚18"))

    def test_relative_edits_use_the_current_design(self):
        args = [DISK,"--then","盘厚加2","--then","盘厚加1，中心孔改为34"]
        for suffix in ([],["--final-only"]):
            self.assertIn("外径Ø120，盘厚21，中心孔Ø34",self.preview(*args,*suffix))
        self.assertIn("中心孔Ø34",self.preview(DISK,"--then","中心孔改为32","--then","再加2"))

    def test_disk_aliases_are_local_and_explicit_names_win(self):
        import compact_model
        import design_cn
        ring = DISK+"，分度圆直径84，均布6个D8通孔"
        result = self.preview(ring,"--then","外径改为130，厚度改为20，中心孔径改为42，分度圆改为86")
        self.assertIn("外径Ø130，盘厚20，中心孔Ø42，PCD86 6×Ø8",result)
        custom = {"labels":{"圆盘直径":"disk","盘厚":"t","外径":"boss"},
                  "parameters":{"disk":120,"t":18,"boss":44}}
        self.assertEqual(design_cn._key(custom,"外径",()),"boss")
        _,bracket = compact_model._compile(BRACKET)
        with self.assertRaises(ValueError):
            design_cn._key(bracket,"外径",())

    def test_certain_errors_before_any_session_or_output(self):
        for step,edits in ((2,["--then","中心孔改为150"]),(2,["--then","盘厚改为0"]),
                           (3,["--then","盘厚加2","--then","中心孔改为150"])):
            for flags in ([],["--out",str(self.new),"--execute"]):
                with self.subTest(edits=edits,flags=flags),self.assertRaisesRegex(ValueError,f"第 {step} 步"):
                    quick.main(["--do",DISK,*edits,"--then","顶面 局部(30,0) D4通孔",*flags])
                self.assertFalse(self.new.exists())

    def test_final_profile_echoes_the_changed_dimensions_once(self):
        answer = self.preview(ARM,"--then","槽深改为5","--then","厚度改为14","--final-only")
        self.assertIn("槽1深度5mm",answer)
        self.assertIn("轮廓厚度14mm",answer)

    def test_stop_at_measured_step(self):
        result = self.preview(DISK,"--then","盘厚加2","--then","顶面 局部(30,0) D4通孔",
                              "--name","定位孔","--then","定位孔孔径改为4.5")
        self.assertIn("前 2 步参数已预检，余下 2 步待实测定位",result)
        self.assertIn("第3步=定位孔",result)
        self.assertIn("盘厚20",result)
        self.assertNotIn("4.5",result)
        self.assertIn("仅预览第一步",self.preview(DISK,"--then","顶面 局部(30,0) D4通孔"))

    def test_existing_bracket_aliases_and_profile_dimensions(self):
        result=self.preview(BRACKET,"--then","倾角30°，耳孔Ø38，安装孔保持原样")
        self.assertIn("倾角30°",result)
        self.assertIn("耳孔直径38mm",result)
        self.assertIn("5mm",self.preview(ARM,"--then","槽深改为5"))
