"""Self-contained synthetic vector PDF checks. No CAD, fonts or example files needed."""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from importlib.util import find_spec

import drawing_views as dv

_HAS_PDF = find_spec("pymupdf") is not None or find_spec("fitz") is not None


class TestIndex(unittest.TestCase):
    def test_lookup_without_site_packages(self):
        with tempfile.TemporaryDirectory() as folder:
            data = dict(tables=[], records=[dict(id="P1T1", text="M12")])
            (Path(folder)/"views.json").write_text(json.dumps(data), "utf-8")
            out = subprocess.check_output([sys.executable, "-I", "-B", "-S", "-X", "utf8",
                                           dv.__file__, "--from", folder, "--find", "M12"])
            self.assertEqual(json.loads(out), {"hits": 1, "items": [["P1T1", "M12"]]})


@unittest.skipUnless(_HAS_PDF, "PDF drawing tests require PyMuPDF")
class TestViews(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "sample.pdf"
        self.doc = dv._pdf().open()
        self.addCleanup(self.doc.close)
        self.p = self.doc.new_page(width=640, height=400)

    def read(self, **options):
        self.doc.save(self.path)
        data = dv.read_views(self.path, **options)
        self.assertEqual(data["sha256"], hashlib.sha256(self.path.read_bytes()).hexdigest())
        return data

    def test_notation(self):
        parse = dv.parse_label
        self.assertEqual(parse("8xM6×0.75-6g"),dict(kind="thread", value=6, pitch=.75, fit="6g", count=8))
        self.assertEqual(parse("4-Φ32H7(+0.025/0)")["tolerance"],dict(upper=.025,lower=0))
        self.assertEqual(parse("φ56 +0.01/−0.01")["value"],56)
        self.assertEqual(parse("（⌀52）")["reference"],True)
        self.assertEqual(parse("30°±0.5°")["kind"],"angle")
        self.assertEqual(parse("2×R1.5")["count"],2)
        self.assertEqual(parse("3×45°")["factors"],[3,45])
        self.assertEqual(parse("GB/T 1804—2000")["kind"],"standard")
        self.assertEqual(parse("Ra0.3～0.6")["limits"],[.3,.6])
        for raw in ("42 61", "3×45°", "1:5", "2Cr13", "AB-02-123", "5级", "H7", "123.5.."):
            self.assertNotIn("value",parse(raw))

    def test_split_direction_and_stack(self):
        p = self.p
        p.insert_text((32,50),"Ø",fontsize=12)
        p.insert_text((42,50),"32",fontname="cour",fontsize=12)
        p.insert_text((80,220),"Ø64",fontsize=12,rotate=90)
        p.insert_text((75,196),"+0.04",fontsize=9,rotate=90)
        p.insert_text((84,196),"0.00",fontsize=9,rotate=90)
        p.insert_text((420,210),"键槽",fontname="china-s")
        p.insert_text((460,210),"7654321098765")
        p.set_rotation(90)
        data = self.read()
        rows = {r["text"]:r for r in data["records"]}
        self.assertEqual(set(rows),{"Ø32","Ø64","键槽"})
        self.assertEqual(rows["Ø64"]["direction"],[0,-1])
        self.assertEqual(rows["Ø64"]["tolerance"],dict(upper=.04,lower=0))
        self.assertEqual(dv.read_views(self.path,1,(70,197,90,230))["records"],[rows["Ø64"]])
        self.assertFalse(dv.read_views(self.path,1,(70,162,90,196))["records"])
        self.assertNotIn("7654321098765",json.dumps(data))

    def test_table_region_preserves_row(self):
        p = self.p
        for x in [30,150,210,350]:
            p.draw_line((x,40),(x,130))
        for y in [40,70,100,130]:
            p.draw_line((30,y),(350,y))
        for i, (name,symbol,value) in enumerate([("齿数","z","36"),("模数","mn","2.5"),("压力角","a","20°")]):
            y = 61+30*i
            p.insert_text((40,y),name,fontname="china-s")
            p.insert_text((160,y),symbol)
            p.insert_text((226,y),value)
        result = self.read(box=[212,70,345,100])
        self.assertFalse(result["records"])
        rows = result["tables"][0]["rows"]
        self.assertEqual([(r["name"],r["symbol"],r["value"]) for r in rows],[("模数","mn",2.5)])

    def test_paper_geometry_is_not_a_part_dimension(self):
        p = self.p
        p.draw_circle((190,190),110)
        p.draw_circle((190,190),30)
        for i in range(6):
            ang = math.radians(10+60*i)
            p.draw_circle((190+80*math.cos(ang),190-80*math.sin(ang)),6)
        p.draw_oval(dv._pdf().Rect(360,200,420,310))
        result = self.read()
        self.assertEqual(len(result["circles"]),8)
        self.assertFalse(result["records"])
        self.assertTrue(result["warnings"])
        g = next(g for g in result["groups"] if g["kind"]=="bolt_circle")
        self.assertEqual(g["count"],6)
        self.assertAlmostEqual(g["phase_deg"],10,places=2)
        self.assertNotIn("value",g)
        self.assertFalse(any(g["kind"]=="bolt_circle" for g in
            dv.read_views(self.path,box=[0,0,195,400])["groups"]))

    def test_invalid_and_empty_views(self):
        self.doc.new_page()
        self.assertTrue(self.read(page=2)["warnings"])
        for args in [dict(page=0),dict(page=3),dict(box=(2,2,1,1)),dict(box=(800,900,901,902))]:
            with self.assertRaises(ValueError):
                dv.read_views(self.path,**args)

    def test_aligned_diameters_are_ordered_without_assigning_lengths(self):
        for i, text in enumerate(("Ø28", "Ø40", "Ø28")):
            self.p.insert_text((90+i*50,160),text,rotate=90)
        self.p.insert_text((60,235),"Ø10",rotate=90)
        self.p.insert_text((300,245),"35CrMo")
        self.p.insert_text((300,270),"ZX-02-15")
        self.p.insert_text((300,295),"1:3")
        result = self.read()
        refs = {r["id"]:r for r in result["records"]}
        row = next(g for g in result["groups"] if g["kind"]=="diameter_row")
        self.assertEqual([refs[k]["value"] for k in row["ids"]],[28,40,28])
        self.assertEqual(row["direction"],[1,0])
        self.assertEqual({r["kind"] for r in refs.values()},{"diameter","material","drawing_no","ratio"})


if __name__ == "__main__":
    unittest.main()
