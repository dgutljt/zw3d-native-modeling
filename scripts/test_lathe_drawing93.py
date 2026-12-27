"""The two offline views share one resolved, fully checked set of meridian points."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree as ET

import compact_model
import design
import lathe_drawing93 as drawing
import quick
from test_lathe93 import ARC, EDIT, MOVE


class DrawingTests(TestCase):
    def setUp(self):
        self.enterContext(patch("native.build",side_effect=AssertionError("offline only")))
        self.enterContext(redirect_stdout(StringIO()))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        _,self.doc = compact_model._compile(ARC)
        second = design.revise(self.doc,EDIT)[0]
        self.spec = design.revise(second,MOVE)[2]

    def test_final_svg_and_reject_invalid_turn(self):
        path = self.root/"弧套.svg"
        cmd = ["--do",ARC,"--then",EDIT,"--then",MOVE,"--sketch",str(path)]
        self.assertEqual(quick.main(cmd),0)
        self.assertEqual(path.read_bytes(),drawing.render(self.spec))
        text = "".join(ET.parse(path).getroot().itertext())
        for item in ("轴向长 38","最大外径 Ø56","弧经点4　Z 19　R 24","顶点5　Z 36　R 20","内腔"):
            self.assertIn(item,text)
        with self.assertRaises(ValueError):
            quick.main(cmd)
        bad = self.root/"bad.svg"
        with self.assertRaises(ValueError):
            quick.main(["--sketch",str(bad),"--do",ARC,"--then","剖面顶点1R改为-1","--then",EDIT])
        self.assertFalse(bad.exists())

    def test_next_html_only_numbers_and_one_marker(self):
        path,template = self.root/"new.html",self.root/"page.html"
        page = b"<!doctype html>\r\n"+drawing._INITIAL+b"\r\n"
        template.write_bytes(page)
        self.enterContext(patch.object(drawing,"_TEMPLATE",template))
        with patch("design.load_previous",return_value=(self.doc,None,1,{})):
            quick.main(["--next",str(self.root),"--do",EDIT,"--then",MOVE,"--sketch",str(path)])
        numbers = json.dumps(self.spec["operations"][0]["points"],separators=(",",":")).encode()
        self.assertEqual(path.read_bytes(),page.replace(b"null",numbers))
        self.spec["name"] = self.spec["material"] = "</script>"
        self.assertEqual(drawing.render(self.spec,html=True),path.read_bytes())
        template.write_bytes(page*2)
        with self.assertRaises(ValueError):
            drawing.render(self.spec,html=True)
        template.write_bytes(page)
        for invalid in ("</script>",True,float("nan")):
            self.spec["operations"][0]["points"][0][0] = invalid
            with self.assertRaises(ValueError):
                drawing.render(self.spec,html=True)
