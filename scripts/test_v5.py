"""Offline integration checks. Only synthetic local inputs, no hosted service or GUI."""
from pathlib import Path
import unittest,tempfile,json
import audit,assemble,automatch,drawing,review_drawing,reducer

class IntegrationTests(unittest.TestCase):
    def test_train(self):
        a=reducer.train({})
        b=reducer.train({"changes":{"z4":62}})
        self.assertEqual(a["parameters"]["ratio"],6.25)
        self.assertEqual(b["parameters"]["a2"],107.58)
        self.assertEqual(set(b["affected"]),{"g4","case"})
        self.assertEqual(sum(b["audit"]["required"].values()),25)
        self.assertEqual(a["parameters"]["a1"],b["parameters"]["a1"])
        self.assertNotEqual(a["layout"],b["layout"])
        self.assertEqual(a["inputs"]["s3"],b["inputs"]["s3"])
        with self.assertRaises(ValueError):reducer.train({"changes":{"z4":22}})

    def test_missing_and_misplaced(self):
        a=reducer.train({})["audit"]
        self.assertEqual([c["mode"] for c in a["expected"]],["fixed"]*25)
        # This legacy fixture provides only geometry. Mode checks require a readback.
        for c in a["expected"]:
            c.pop("mode")
        rows=[(t["file"],assemble._placement(t)) for t in a["expected"]]
        self.assertTrue(audit.check(a,rows)["passed"])
        self.assertFalse(audit.check(a,rows[:-1])["passed"])
        self.assertFalse(audit.check(a,rows+[rows[0]])["passed"])
        rows[5][1][11]+=12
        self.assertFalse(audit.check(a,rows)["passed"])

    def test_structure_preflight(self):
        a=reducer.train({})["audit"]
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)
            a["expected"][0]["xyz"]=[190,0,0]
            (p/"a.json").write_text(json.dumps(a))
            with self.assertRaisesRegex(ValueError,"expected pose"):audit.prepare(p/"a.json",p/"trial")
            self.assertFalse((p/"trial").exists())

    def test_shoulder(self):
        s=dict(nominal=dict(drivers_mm=dict(sOD1=20,sLen1=56,sOD2=24,sLen2=8)))
        q=dict(nominal=dict(drivers_mm=dict(sBore=20),length_mm=38))
        ask=dict(segment=1,side="end")
        a=automatch.sleeve_mate(s,{"X.Z3PRT":q},ask)
        self.assertEqual(a["xyz_mm"],[0,0,18])
        self.assertEqual(a["mode"],"journal")
        self.assertFalse(a["mate"]["axis_same"])
        self.assertFalse(a["mate"]["plane_same"])
        with self.assertRaises(ValueError):automatch.sleeve_mate(s,{"X":q,"Y":q},ask)
        with self.assertRaises(ValueError):automatch.sleeve_mate(s,{"X":q},dict(ask,side="start"))

    def test_match_and_deviations(self):
        d=[dict(entity="DIMENSION",id=str(i),text=t) for i,t in enumerate(["φ42+0.03^0.00","64±0.01","64±0.01"])]
        p=[dict(id=str(i),text=t) for i,t in enumerate(["Ø42+0.03","0.00","64 ± 0.01","64±0.02"])]
        c=drawing.compare(d,p)
        self.assertEqual(c["same_label"],2)
        self.assertTrue(c["dimensions"][2]["review"])
        self.assertEqual(drawing.identify("2×M16×2-6H")["kind"],"thread")
        self.assertEqual(drawing.identify("30°")["kind"],"angle")
        self.assertTrue(drawing.identify("(Ø35)")["reference"])

    def test_binding(self):
        text="Ø42±0.02"
        data=dict(sha256={"cad":"A"},cad=dict(units_code=4,records=[dict(id="D8",entity="DIMENSION",text=text,
                                 subtype=0,measurement=42.,scale=1,**drawing.identify(text))]))
        ask=dict(confirmed=True,sha256={"cad":"A"},unit="mm",fields=dict(bore_mm=dict(id="D8",label=text,value=42)))
        self.assertEqual(drawing.bind(data,ask),{"parameters":{"bore_mm":42}})
        with self.assertRaises(ValueError):drawing.bind(data,dict(ask,confirmed=False))
        data["cad"]["records"][0]["measurement"]=40
        with self.assertRaises(ValueError):drawing.bind(data,ask)

    def test_literal_text(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)
            review_drawing.index(dict(pdf=dict(records=[dict(id="P4",text="<script>alert(1)</script>",page=1)])),p)
            s=(p/"review.html").read_text("utf8")
            self.assertNotIn("<script>",s)
            self.assertIn("&lt;script&gt;",s)
