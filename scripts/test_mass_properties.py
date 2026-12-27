"""No dependency on CAD, STEP readers, or user models."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

import mass_properties as mass


def sample():
    return dict(frame="W0",parts={
        "S":dict(material="Steel",density=7.8,density_unit="kg/L",density_source="BOM",
                 volume_mm3=1e6,quantity=2,default_density_kg_m3=2700),
        "P":dict(material="Al",density=2700,density_unit="kg/m³",density_source="BOM",
                 volume_mm3=2e6,quantity=1,default_density_kg_m3=2700)},
        instances=[dict(id=i,part=n,centroid_mm=p,group=g) for i,n,p,g in [
            ("sub1/pin","S",[0,0,0],"a"),("sub2/pin","S",[10,0,0],"a"),
            ("plate","P",[0,-20,9],"b")]])


class MassPropertyTests(unittest.TestCase):
    def test_repeat_units_default_and_groups(self):
        r=mass.calculate(sample())
        self.assertEqual(r["status"],"complete")
        self.assertAlmostEqual(r["mass_kg"],21)
        self.assertEqual(r["default_mismatch_parts"],["S"])
        self.assertAlmostEqual(r["default_mass_kg"],10.8)
        self.assertAlmostEqual(r["project_minus_default_kg"],10.2)
        self.assertEqual([p["part"] for p in r["parts"]],["S","P"])
        self.assertAlmostEqual(r["parts"][0]["mass_kg"],15.6)
        self.assertAlmostEqual(r["groups"][0]["centroid_mm"][0],5)
        for x,y in zip(r["centroid_mm"],[78/21,-108/21,48.6/21]):
            self.assertAlmostEqual(x,y)

    def test_density_scales(self):
        for unit,x in (("kg/m3",7800),("g/cm³",7.8),("kg/L",7.8),
                       ("kg/mm3",7.8e-6),("g/mm3",.0078)):
            a=sample()
            a["parts"]["S"].update(density=x,density_unit=unit)
            self.assertAlmostEqual(mass.calculate(a)["mass_kg"],21)

    def test_unverified_density_or_volume_never_makes_total(self):
        for update in [dict(material="待定"),dict(density_unit="g/m"),dict(volume_mm3=0),
                       dict(density=False),dict(density=None),dict(mixed=True),
                       dict(density_source=""),dict(declared_material="Other"),
                       dict(volume_unit="m3")]:
            with self.subTest(update=update):
                a=sample()
                a["parts"]["S"].update(update)
                r=mass.calculate(a)
                self.assertTrue(r["issues"])
                self.assertEqual(r["status"],"incomplete")
                self.assertAlmostEqual(r["known_mass_kg"],5.4)
                self.assertIsNone(r["mass_kg"])
                self.assertIsNone(r["centroid_mm"])
                self.assertIsNone(r["project_minus_default_kg"])

    def test_missing_values_do_not_fall_back_to_defaults(self):
        a=sample()
        del a["parts"]["S"]["density_source"]
        del a["parts"]["P"]
        r=mass.calculate(a)
        self.assertEqual(r["known_quantity"],0)
        self.assertIsNone(r["mass_kg"])
        self.assertIn("missing_part_definition",{x["code"] for x in r["issues"]})

    def test_quantity_and_identity(self):
        a=sample()
        a["instances"].pop()
        self.assertIsNone(mass.calculate(a)["mass_kg"])
        a["instances"]*=2
        with self.assertRaises(ValueError):mass.calculate(a)
        a=sample()
        a["instances"][1]["quantity"]=2
        with self.assertRaises(ValueError):mass.calculate(a)
        a=sample()
        a["instances"][1]["material"]="Brass"
        self.assertIsNone(mass.calculate(a)["mass_kg"])

    def test_mass_only_no_assumed_world_origin(self):
        a=sample()
        del a["instances"][1]["centroid_mm"]
        del a["parts"]["P"]["default_density_kg_m3"]
        r=mass.calculate(a)
        self.assertEqual(r["status"],"mass_only")
        self.assertAlmostEqual(r["mass_kg"],21)
        self.assertIsNone(r["centroid_mm"])
        self.assertEqual(r["missing_centroid_ids"],["sub2/pin"])
        self.assertEqual(r["default_unverified_parts"],["P"])
        self.assertIsNone(r["default_mass_kg"])

    def test_compare_frames_and_mass_deltas(self):
        a=mass.calculate(sample())
        b=sample()
        b["parts"]["S"].update(density=3.9,density_basis="effective")
        b=mass.calculate(b)
        self.assertEqual(b["effective_parts"],["S"])
        diff=mass.compare(a,b)
        self.assertAlmostEqual(diff["delta_kg"],-7.8)
        self.assertEqual(diff["parts"][0]["part"],"S")
        self.assertIsNotNone(diff["centroid_delta_mm"])
        self.assertIsNone(mass.compare(a,dict(b,frame="other"))["centroid_delta_mm"])
        with self.assertRaises(ValueError):mass.compare(a,dict(b,mass_kg=99))
        with self.assertRaises(ValueError):mass.compare(a,dict(b,status="incomplete"))

    def test_new_output_only(self):
        with tempfile.TemporaryDirectory() as root, redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            root=Path(root).resolve()
            a=sample()
            a["instances"][0]["group"]="=SUM(A)"
            src=root/"source.json"
            out=root/"result"
            src.write_text(json.dumps(a),"utf-8")
            before=src.read_bytes()
            self.assertEqual(mass.main([str(src),"--out",str(out)]),0)
            self.assertEqual(src.read_bytes(),before)
            self.assertEqual(mass.main([str(src),"--out",str(out)]),1)
            self.assertIn("'=SUM(A)",(out/"groups.csv").read_text("utf-8-sig"))
            a["instances"][0].pop("centroid_mm")
            src.write_text(json.dumps(a),"utf-8")
            out2=root/"result2"
            self.assertEqual(mass.main([str(src),"--baseline",str(out/"mass.json"),
                                        "--require-centroid","--out",str(out2)]),2)
            result=json.loads((out2/"mass.json").read_text("utf-8"))
            self.assertEqual(result["comparison"]["delta_kg"],0)


if __name__=="__main__":
    unittest.main()
