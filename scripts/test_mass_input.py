"""Offline mass adapters. Synthetic receipts and optional in-memory STEP geometry."""
from contextlib import redirect_stdout, redirect_stderr
from importlib.util import find_spec
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import math
import unittest

import mass_input as source
from mass_properties import calculate
from test_change_review import _fake_job
from test_step_xcaf import _fixture

MATERIAL = dict(material="40Cr", density=7800, density_unit="kg/m3", density_source="fixture table")
IDENTITY = [1,0,0,0, 0,1,0,0, 0,0,1,0]
TURN = [0,-1,0,100, 1,0,0,20, 0,0,1,-5]


class MassInputTests(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.work=Path(d.name).resolve()

    def job(self):
        job=_fake_job(self.work/"old")
        path=job/"read.log"
        evidence=("attr\tPin.Z3PRT\t0\t40Cr\t0\t\n"
                  "body\tPin.Z3PRT\t1\t0\t100\t0\t0\t0\t10\t10\t1\n"
                  "body\tPin.Z3PRT\t2\t0\t50\t0\t0\t2\t10\t5\t3\n")
        path.write_text(path.read_text("ascii").replace("recursive\t",evidence+"recursive\t"),encoding="ascii")
        return dict(mode="job",job="old",verified_sha256=source.file_hash(job/"verified.json"),
                    parts={"Pin.Z3PRT":dict(MATERIAL,quantity=2)})

    def test_rotation_translation_and_bad_transform(self):
        self.assertEqual(source.world_point(TURN,[1,2,3]),[98,21,-2])
        for broken in (IDENTITY[:-1],[-1]+IDENTITY[1:],[2]+IDENTITY[1:],[math.nan]+IDENTITY[1:]):
            with self.assertRaises(ValueError):
                source.world_point(broken,[0,0,0])

    def test_legacy_volume_once_per_instance_no_manufactured_centroid(self):
        spec=self.job()
        data,measure=source.from_job(spec,self.work,"ascii")
        self.assertEqual(measure["Pin.Z3PRT"]["solids"],2)
        self.assertEqual(measure["Pin.Z3PRT"]["volume_mm3"],150)
        self.assertEqual({r["id"] for r in data["instances"]},{"-2/55/1","-2/55/2"})
        result=calculate(data)
        self.assertEqual(result["status"],"mass_only")
        self.assertIsNone(result["centroid_mm"])
        self.assertAlmostEqual(result["mass_kg"],2*150*7800e-9)
        spec["parts"]["Pin.Z3PRT"]["material"]="incorrect"
        result=calculate(source.from_job(spec,self.work,"ascii")[0])
        self.assertEqual(result["status"],"incomplete")
        self.assertIsNone(result["mass_kg"])

    def test_old_receipt_missing_or_mismatched(self):
        spec=self.job()
        with self.assertRaises(ValueError):
            source.from_job(dict(spec,verified_sha256="0"*64),self.work,"ascii")
        with self.assertRaises(ValueError):
            source.from_job(dict(spec,parts={"Ghost.Z3PRT":MATERIAL}),self.work,"ascii")
        (self.work/"old/guard.log").unlink()
        with self.assertRaises(ValueError):
            source.from_job(spec,self.work,"ascii")

    def test_manifest_provenance_and_output_isolation(self):
        spec=self.job()
        manifest=self.work/"input.json"
        manifest.write_text(json.dumps(spec),encoding="utf8")
        out=self.work/"measured"
        def measure(target):
            return source.main([str(manifest),"--encoding","ascii","--out",str(target)])
        with redirect_stdout(StringIO()),redirect_stderr(StringIO()):
            self.assertEqual(measure(self.work/"old/write"),1)
            self.assertFalse((self.work/"old/write").exists())
            self.assertEqual(measure(out),0)
            self.assertEqual(measure(out),1)
        p=source.read_json(out/"input.json")["provenance"]
        self.assertEqual(p["manifest_sha256"],source.file_hash(manifest))
        self.assertEqual(p["measurements_sha256"],source.file_hash(out/"measurements.json"))

    def test_reject_modified_step_and_non_solid_assignment(self):
        p=self.work/"test.stp"
        p.write_bytes(b"synthetic")
        spec=dict(frame="world",step=p.name,step_sha256="0"*64,by_id={"0":MATERIAL})
        with patch.object(source.step_xcaf,"read_step",side_effect=AssertionError):
            with self.assertRaises(ValueError):
                source.from_step(spec,self.work)
        spec["step_sha256"]=source.file_hash(p)
        wire=(dict(id=0,nsolid=0,part="wire",occurrence="0"),None)
        solid=(dict(id=1,nsolid=1,part="box",occurrence="1"),None)
        with patch.object(source.step_xcaf,"read_step",return_value=[wire,solid]):
            with self.assertRaises(ValueError):
                source.from_step(spec,self.work)
        with patch.object(source.step_xcaf,"read_step",return_value=[wire]):
            with self.assertRaises(ValueError):
                source.from_step(dict(spec,by_id={}),self.work)

    def test_non_mm_declarations_cannot_be_silently_lost(self):
        for reader in (source.from_job,source.from_library,source.from_step):
            for bad in ({"unit":"m"},{"volume_unit":"cm3"},{"centroid_unit":"in"}):
                with self.subTest(reader=reader.__name__,bad=bad),self.assertRaises(ValueError):
                    reader(bad,self.work)

    def test_library_rejects_instance_overrides_before_measurement(self):
        base=dict(id="p1",part="p",matrix=IDENTITY)
        for bad in (dict(quantity=2),dict(quantity=True),dict(centroid_mm=[0,0,0]),
                    dict(volume_mm3=100),dict(material="override")):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                source.from_library(dict(instances=[dict(base,**bad)],parts={},frame="world"),self.work)

    def test_library_native_source_verification_and_tolerance(self):
        step,native=self.work/"p.step",self.work/"p.Z3PRT"
        step.write_bytes(b"STEP fixture")
        native.write_bytes(b"native fixture")
        item=dict(MATERIAL,step=step.name,step_sha256=source.file_hash(step),
                  native=native.name,native_sha256=source.file_hash(native),native_volume_mm3=101,
                  volume_source="fixture native reading")
        spec=dict(parts={"p":item},instances=[dict(id="p1",part="p",matrix=TURN)],
                  frame="world",volume_basis="native",max_volume_relative_difference=.02)
        with patch.object(source.step_xcaf,"read_step",return_value=[({"nsolid":1},None)]), \
             patch.object(source,"_measure",side_effect=lambda shapes:
                          dict(volume_mm3=100.,centroid_mm=[1,2,3],solids=1)):
            data,measure=source.from_library(spec,self.work)
            self.assertEqual(measure["p"]["volume_mm3"],100.)
            self.assertEqual(data["parts"]["p"]["volume_mm3"],101)
            self.assertEqual(data["instances"][0]["centroid_mm"],[98,21,-2])
            with self.assertRaises(ValueError):
                source.from_library(dict(spec,max_volume_relative_difference=.001),self.work)
            native.write_bytes(b"other")
            with self.assertRaises(ValueError):
                source.from_library(spec,self.work)


@unittest.skipUnless(find_spec("OCP"),"Optional OCP geometry unavailable")
class MassGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.step=_fixture()

    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.work=Path(d.name).resolve()
        path=self.work/"fixture.stp"
        path.write_bytes(self.step)
        self.base=dict(step=path.name,step_sha256=source.file_hash(path))

    def point(self,actual,reference):
        self.assertLess(math.dist(actual,reference),1e-6)

    def test_step_reused_subassemblies_and_missing_density(self):
        assignment={str(i):dict(MATERIAL) for i in range(3)}
        spec=dict(self.base,frame="world",by_id=assignment)
        data,measures=source.from_step(spec,self.work)
        self.assertEqual(len(measures),3)
        for inst,c in zip(data["instances"],([12,3,7],[27,3,-2],[0,0,.5]),strict=True):
            self.point(inst["centroid_mm"],c)
        report=calculate(data)
        self.assertEqual(report["status"],"complete")
        self.assertAlmostEqual(report["mass_kg"],57*math.pi*7800e-9,places=11)
        self.point(report["centroid_mm"],[936/57,144/57,124.5/57])
        assignment["1"]["occurrence"]="wrong/path"
        with self.assertRaises(ValueError):
            source.from_step(spec,self.work)
        del assignment["1"]
        self.assertEqual(calculate(source.from_step(spec,self.work)[0])["status"],"incomplete")

    def test_uniform_compound_requires_explicit_confirmation_and_world_rotation(self):
        p=dict(MATERIAL,**self.base,quantity=2)
        spec=dict(parts={"set":p},frame="world",instances=[
            dict(id=1,part="set",group="first",matrix=IDENTITY),
            dict(id=2,part="set",group="second",matrix=TURN)])
        with self.assertRaises(ValueError):
            source.from_library(spec,self.work)
        p["uniform_compound"]=True
        data,measures=source.from_library(spec,self.work)
        report=calculate(data)
        self.assertEqual(measures["set"]["solids"],3)
        self.assertEqual(report["quantity"],2)
        self.assertEqual(len(report["groups"]),2)
        self.assertAlmostEqual(report["mass_kg"],2*57*math.pi*7800e-9,places=11)
        x,y,z=936/57,144/57,124.5/57
        self.point(data["instances"][1]["centroid_mm"],[100-y,x+20,z-5])
        self.point(report["centroid_mm"],[(100+x-y)/2,(x+y+20)/2,z-2.5])

    def test_surface_excluded_from_volume_and_center(self):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.TopAbs import TopAbs_FACE
        box=BRepPrimAPI_MakeBox(1,2,3).Shape()
        face=next(source.step_xcaf._subshapes(box,TopAbs_FACE))
        with self.assertRaises(ValueError):
            source._measure([face])
        result=source._measure([face,box])
        self.assertAlmostEqual(result["volume_mm3"],6.)
        self.point(result["centroid_mm"],[.5,1,1.5])


if __name__=="__main__":
    unittest.main()
