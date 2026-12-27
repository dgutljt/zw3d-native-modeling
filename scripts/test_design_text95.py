"""Check that imported designs stay data, not a second command line."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from assembly import digest
import compact_model
import design
import design_text95
import quick
import turn_cli94


STEP="零件轮廓板;平面原点(0,-13.44,17.92)法向(0,-0.6,0.8)U沿+X;轮廓厚8(12,-28.2)(57,-28.2)(57,-8.2)(12,-8.2)弧经(2,-18.2)闭合;通孔(12,-18.2)D6;通孔(46,-18.2)D8"
MOD="孔1直径改为8，孔2中心U改为43"
TURN="零件回转件;回转剖面(0,1)(0,6)(10,6)(10,1)闭合"


class PortableTests(TestCase):
    def setUp(self):
        self.cwd=Path(self.enterContext(TemporaryDirectory())).resolve()
        self.input=self.cwd/"自选板件.step"
        self.input.write_bytes(b"ISO-10303-21;END-ISO-10303-21;")
        self.out=self.cwd/"设计.txt"
        self.enterContext(patch("native.build",side_effect=AssertionError("no CAD")))

    def run_cli(self,*args,rc=0):
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(quick.main(["--brief",*map(str,args)]),rc,out.getvalue())
        return out.getvalue()

    def test_auto_once_including_save_and_no_overwrite(self):
        before=digest(self.input)
        with patch("import_turn94.convert",return_value=(STEP,"等截面板")) as reader:
            text=self.run_cli("--from-step",self.input,"--save-design",self.out)
            self.assertIn("等截面板",text)
            self.assertEqual(self.out.read_text(encoding="utf8"),STEP+"\n")
            self.run_cli("--from-step",self.input,"--save-design",self.out,rc=1)
            self.run_cli("--from-step",self.input,"--turn-text",self.cwd/"a.txt",
                         "--save-design",self.cwd/"b.txt",rc=1)
            self.run_cli("--from-step",self.input,"--save-design",self.input,rc=1)
            reader.assert_called_once_with(self.input,None,None,entry="auto")
        self.assertEqual(before,digest(self.input))

    def test_open_sheet_resolve_patch_once_then_continue(self):
        self.out.write_text(STEP+"\n改型 "+MOD+"\n",encoding="utf-8-sig")
        with patch("import_turn94.convert",side_effect=AssertionError("file must not call reader")):
            path=self.cwd/"new.html"
            self.run_cli("--design-file",self.out,"--sketch",path)
            html=path.read_text("utf8")
            self.assertIn('"seed95":',html)
            self.assertIn("通孔(12,-18.2)D8",html)
            self.assertIn("通孔(43,-18.2)D8",html)
            text=self.run_cli("--design-file",self.out,"--then","孔1直径加1，板厚加2","--final-only")
            self.assertIn("孔1直径9",text)
            self.assertIn("轮廓厚度10",text)
            self.run_cli("--turn-file",self.out,rc=1)

    def test_reject_extra_commands_and_unrepresentable_changes(self):
        for value in ("--execute",STEP+"\n--out new",STEP+"\n改型 "+MOD+"\n改型 板厚加1",
                      STEP+";凹腔深1(15,0)(20,0)(20,4)闭合",STEP+"\n改型 孔1移到(46,-18.2)",
                      STEP+"\n改型 --execute",TURN+"\n改型 剖面边2外径加1",TURN+";未知",
                      STEP+";通孔(1,2)D3\n改型 <script>"):
            with self.subTest(value=value[-24:]),self.assertRaises(ValueError):
                design_text95.saved(value)

    def test_use_same_portable_entry_for_turned_parts(self):
        self.out.write_text(TURN,encoding="utf8")
        text=self.run_cli("--design-file",self.out,"--then","剖面边2外径加4")
        self.assertIn("回转件",text)
        with patch("import_turn94.convert",return_value=(TURN,"沿原轴")):
            text=self.run_cli("--from-step",self.input)
            self.assertIn("沿原轴",text)
            self.assertIn("回转剖面",text)

    def test_outer_alias_and_query(self):
        d=compact_model._compile(STEP)[1]
        a=design.revise(d,"外轮廓经点4左移2")[2]
        b=design.revise(d,"轮廓经点4左移2")[2]
        self.assertEqual(a,b)
        self.assertEqual(design.summarize(d,a,2,"外轮廓经点4"),design.summarize(d,b,2,"轮廓经点4"))

    def test_conflicting_sources_do_not_start_a_session(self):
        with patch("import_turn94.convert",side_effect=AssertionError("do not convert")):
            for tail in [("--design-file",self.out),("--turn-step",self.input),("--do",TURN),
                         ("--save-design",self.out,"--execute"),("--ocp-python",self.input)]:
                with self.assertRaises(ValueError):
                    turn_cli94.prepare(["--from-step",str(self.input),*map(str,tail)])
