"""Chinese native corner edits and XY diagrams, including creation and continuation."""
from contextlib import redirect_stdout
from io import StringIO
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

import plate90
import plate_words90 as words
import quick
import sketch88
from test_corner91 import fake_sdk
from test_plate90 import BASE, plan


PLATE = "原生参数板168×120×14，四角R12，居中孔阵4列4行，孔距42×28，D10，材料Q235，命名联动孔板"
EDIT = "四角R改为16，板厚加2，孔距不变"


class CornerWordsTests(unittest.TestCase):
    def test_shared_radius_aliases_and_guards(self):
        v=plan(*BASE,"--corner","12")["values"]
        for token in ("四个角R12","四角倒圆R12","四角圆角半径12毫米","四角均为r12","圆角R12"):
            self.assertEqual(plan(*words.create("参数板120×80×12，"+token)[1:])["values"],v)
        for phrase in ("四角R改为16","圆角半径从12改为16","四角改为R16","四角R从R12改为R16",
                       "四角R加4","圆角半径增加4毫米","四角倒圆设为r16"):
            self.assertEqual(words.revised(v,phrase),dict(v,cornerR=16))
        self.assertEqual(words.revised(v,"圆角保持不变，板厚加2"),dict(v,plateT=14))
        for token in ("四角12","四角R8，四角R10","左上角R10","四角倒角C4","四角R-12"):
            with self.subTest(token=token),self.assertRaises(ValueError):
                words.create("参数板120×80×12，"+token)
        for phrase in ("四角不动，圆角半径减2","四角R加1，圆角半径加1","圆角半径从11改为16",
                       "四角R改为D16","左上圆角改为16","四角R改为0","四角R改为40"):
            with self.subTest(phrase=phrase),self.assertRaises(ValueError):
                words.revised(v,phrase)
        plain=plan(*BASE)["values"]
        with self.assertRaisesRegex(ValueError,"直角板"):
            words.revised(plain,"四角R改为16")
        self.assertEqual(words.sketch(plain)[0]["operations"][0]["points"],
                         [[-60,-40],[60,-40],[60,40],[-60,40]])

    def test_first_final_only_preserves_group_and_metadata(self):
        with patch("native.build",side_effect=AssertionError),patch("plate90.main",return_value=0) as run:
            quick.main(["--do",PLATE,"--then",EDIT,"--final-only","--execute","--out","fresh"])
        run.assert_called_once()
        got=plan(*run.call_args.args[0])
        self.assertEqual(got["part"],"联动孔板.Z3PRT")
        self.assertEqual(got["material"],"Q235")
        self.assertEqual(got["values"],dict(plateL=168,plateW=120,plateT=16,cornerR=16,
                          gridCols=4,gridRows=4,pitchX=42,pitchY=28,holeD=10))
        with self.assertRaisesRegex(ValueError,"第 2 步"):
            quick.main(["--do",PLATE,"--then","四角R改为60","--then","四角R改为12","--final-only"])

    def test_diagram_tangent_arcs(self):
        v=words.revised(plan(*words.create(PLATE)[1:])["values"],EDIT)
        spec,_=words.sketch(v)
        edges=sketch88._edges(spec["operations"][0]["points"])
        self.assertEqual(len(edges),8)
        for i,center in enumerate((68-44j,68+44j,-68+44j,-68-44j)):
            line,arc=edges[2*i:2*i+2]
            self.assertIsNone(line.center)
            self.assertAlmostEqual(arc.center,center)
            self.assertAlmostEqual(arc.r,16)
            self.assertAlmostEqual(arc.span,math.pi/2)
            self.assertAlmostEqual((line.unit.conjugate()*(arc.a-center)).real,0)
        with tempfile.TemporaryDirectory() as folder,redirect_stdout(StringIO()), \
                patch("native.build",side_effect=AssertionError):
            svg=Path(folder)/"plate.svg"
            quick.main(["--do",PLATE,"--then",EDIT,"--sketch",str(svg)])
            image=ET.parse(svg).getroot()
            self.assertEqual(len(image.findall(".//{*}circle")),16)
            self.assertTrue(any(p.get("d").count("A")==4 and p.get("d").count("L")==4
                                for p in image.findall(".//{*}path")))

    @patch("native._LOCAL_CODEC","cp936")
    def test_existing_plate_revision_and_sketch(self):
        with tempfile.TemporaryDirectory() as folder,redirect_stdout(StringIO()), \
                patch("native.build",return_value=()),patch("native.execute",side_effect=fake_sdk) as sdk:
            base,after,svg=[Path(folder)/k for k in ("base","after","plate.svg")]
            quick.main(["--do",PLATE.replace("4列4行","3列2行"),"--execute","--out",str(base)])
            quick.main(["--next",str(base/"pack"),"--do",EDIT,"--then","圆角半径加1",
                        "--final-only","--execute","--out",str(after)])
            self.assertEqual(json.loads((after/"plan.json").read_text("utf-8"))["changes"],
                             {"plateT":16,"cornerR":17})
            self.assertEqual(plate90.previous(base)[1]["cornerR"],12)
            self.assertIn("四角R17",words.summary(after))
            quick.main(["--next",str(after),"--do","四角R减2","--sketch",str(svg)])
            self.assertTrue(any(p.get("d").count("A")==4 for p in ET.parse(svg).findall(".//{*}path")))
            self.assertEqual(sdk.call_count,2)


if __name__ == "__main__":
    unittest.main()
