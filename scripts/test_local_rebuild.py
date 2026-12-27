"""Regression tests for bounded local edits without CAD sessions."""
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import math
import unittest
from unittest.mock import patch

import local_rebuild as loc
import step_bore
from step_prepare import source_precision_mm


def _band():
    return dict(id=0,origin_mm=[0,0,0],direction=[0,0,1],surface="inner",diameter_mm=4,
                length_mm=10,span_mm=[0,10],area_mm2=40*math.pi,full_ring=True)


class RebuildTests(unittest.TestCase):
    def test_intersection_routing_requires_explicit_interrupted_review(self):
        spec=dict(operation="enlarge_bore",ids=[0],allow_interrupted=True)
        old=dict(cylinders=[dict(_band(),full_ring=False)])
        self.assertEqual(loc._route(old,spec,"step","auto"),"analytic")
        self.assertEqual(loc._route(old,spec,"step","boolean"),"boolean")
        self.assertEqual(loc._route(old,spec,"brep","auto"),"boolean")
        for kind,op in [("brep","enlarge_bore"),("step","extend_pilot")]:
            with self.assertRaises(ValueError):
                loc._route(old,dict(spec,operation=op),kind,"analytic")
        old["cylinders"][0]["full_ring"]=True
        self.assertEqual(loc._route(old,spec,"step","auto"),"boolean")
        with self.assertRaises(ValueError):loc._route(old,spec,"step","analytic")

    def test_conic_trim_both_directions(self):
        record=("B_SPLINE_CURVE(2,(#1,#2,#3),.HYPERBOLIC_ARC.,.F.,.F.)"
                "B_SPLINE_CURVE_WITH_KNOTS((3,3),(0.,1.),.UNSPECIFIED.)"
                "RATIONAL_B_SPLINE_CURVE((1.,2.,1.))")
        pts=[(1.,0.,0.),(2.,0.,1.),(3.,0.,0.)]
        mid=(2.,0.,2./3.)
        for rev in (False,True):
            a,b=(pts[2],mid) if rev else (mid,pts[2])
            text,p=step_bore.trim_conic(record,pts[::-1] if rev else pts,a,b,lambda v:v[0],2.)
            self.assertLess(math.dist(p[0],a)+math.dist(p[2],b),1e-10)
            self.assertIn("(3,3)",text)
            self.assertIn("(0.,0.5)" if rev else "(0.5,1.)",text)
        for new in (3.,4.):
            with self.assertRaises(ValueError):
                step_bore.trim_conic(record,pts,mid,pts[2],lambda v:v[0],new)
        with self.assertRaises(ValueError):
            step_bore.trim_conic(record,pts,pts[0],pts[2],lambda v:v[0],2.)

    def test_no_analytic_transfer_without_mm_context(self):
        with self.assertRaisesRegex(ValueError,"millimetre"):
            step_bore.build(b"ISO-10303-21;DATA;ENDSEC;END-ISO-10303-21;",{}, {})

    def test_only_explicit_global_mm_uncertainty(self):
        src=(b"#1=(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.));\n"
             b"#9=UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-02),#1,'','');\n"
             b"#10=(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#9))"
             b"GLOBAL_UNIT_ASSIGNED_CONTEXT((#1,#2,#3)) REPRESENTATION_CONTEXT('',''));")
        self.assertEqual(source_precision_mm(src),.01)
        for bad in [src+src,b"/*"+src+b"*/",b"'"+src+b"'",src.replace(b'.MILLI.',b'$'),
                    src.replace(b'(#9)',b'(#8)'),src.replace(b'(#1,',b'(#4,'),
                    src.replace(b'),#1,',b'),#3,'),src.replace(b'1.E-02',b'-1.E-02'),
                    src.replace(b'1.E-02',b'1E999')]:
            self.assertIsNone(source_precision_mm(bad))

    def test_invalid_cut(self):
        data=dict(cylinders=[_band()])
        for update in [dict(ids=[0,0]),dict(diameter_mm=5),dict(new_diameter_mm=3),
                       dict(new_diameter_mm=float("nan")),dict(end_allowance_mm=[-1,0]),
                       dict(end_allowance_mm=[6,0]),dict(extra=True)]:
            spec=dict(operation="enlarge_bore",ids=[0],diameter_mm=4,new_diameter_mm=6)
            with self.assertRaises(ValueError):
                loc._profile(None,data,{**spec,**update})

    def test_interrupted_is_opt_in(self):
        data=dict(cylinders=[dict(_band(),full_ring=False)])
        spec=dict(operation="enlarge_bore",ids=[0],diameter_mm=4,new_diameter_mm=6)
        with self.assertRaisesRegex(ValueError,"Interrupted"):loc._profile(None,data,spec)
        spec["allow_interrupted"]=True
        self.assertEqual(loc._profile(None,data,spec)[2]["diameter_mm"],6)

    def test_changed_source_stops_before_read(self):
        with TemporaryDirectory() as d:
            f=Path(d)/"dummy.stp"
            f.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"Source changed"):
                loc.run(f,dict(source_sha256="old"))

    def test_non_target_check(self):
        data=dict(cylinders=[_band(),dict(_band(),id=1,diameter_mm=7)],end_slots=[])
        new=dict(cylinders=[dict(_band(),diameter_mm=6)],end_slots=[])
        with self.assertRaisesRegex(ValueError,"Non-target"):
            loc._verify(data,new,dict(ids=[0],operation="enlarge_bore"),dict(diameter_mm=6))


@unittest.skipUnless(find_spec("OCP"), "Optional STEP kernel unavailable")
class RebuildGeometryTests(unittest.TestCase):
    def setUp(self):
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.f=Path(tmp.name)/"Original.stp"
        ring=BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(10,10).Shape(),
                            BRepPrimAPI_MakeCylinder(2,10).Shape()).Shape()
        self.f.write_bytes(loc._write_bytes(ring))
        self.req=dict(source_sha256=loc.file_hash(self.f),operation="enlarge_bore",ids=[0],
                      diameter_mm=4,new_diameter_mm=6,expected_removed_mm3=50*math.pi)

    def test_build_and_reopen_both(self):
        for kind in ("step","brep"):
            r,b=loc.run(self.f,self.req,build=True,kind=kind)
            self.assertTrue(b)
            self.assertAlmostEqual(r["removed_mm3"],50*math.pi,places=5)
            self.assertEqual(r["checks"]["other_cylinders_checked"],1)
            self.assertEqual(r["status"],kind+"_reopened")
            self.assertFalse(r["native_edited"])
            self.assertEqual(loc.file_hash(self.f),self.req["source_sha256"])

    def test_transfer_keeps_source_uncertainty_and_checks_prepared_solid(self):
        from step_prepare import prepare_step_copy
        original=loc._solid(loc.step_xcaf.read_step(self.f))
        with self.assertRaisesRegex(ValueError,"changed the solid"):
            prepare_step_copy(original,1.)
        self.f.write_bytes(loc._write_bytes(original,.01))
        self.req["source_sha256"]=loc.file_hash(self.f)
        result,b=loc.run(self.f,self.req,build=True)
        self.assertEqual(source_precision_mm(b),.01)
        self.assertEqual(result["step_transfer"]["bounded_pcurves"],0)
        self.assertAlmostEqual(result["before_exchange_mm3"],result["step_transfer"]["prepared_volume_mm3"])

    def test_plan_and_false_quantity(self):
        r,b=loc.run(self.f,self.req)
        self.assertIsNone(b)
        self.assertEqual(r["status"],"planned")
        with self.assertRaisesRegex(ValueError,"Unexpected removal"):
            loc.run(self.f,dict(self.req,expected_removed_mm3=9),build=True)

    def test_bad_exchange_stops(self):
        old=loc._solid(loc.step_xcaf.read_step(self.f))
        with patch.object(loc,"_roundtrip",return_value=(b"bad",old)):
            with self.assertRaisesRegex(ValueError,"Volume changed"):
                loc.run(self.f,self.req,build=True)

    def test_pilot(self):
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        from OCP.gp import gp_Pnt,gp_Ax2,gp_Dir
        lo=BRepPrimAPI_MakeCylinder(4,6).Shape()
        hi=BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0,0,6),gp_Dir(0,0,1)),6,8).Shape()
        self.f.write_bytes(loc._write_bytes(BRepAlgoAPI_Fuse(lo,hi).Shape()))
        spec=dict(source_sha256=loc.file_hash(self.f),operation="extend_pilot",ids=[0,1],
                  diameter_mm=8,length_mm=6,new_length_mm=7)
        result,_=loc.run(self.f,spec,build=True)
        self.assertAlmostEqual(result["removed_mm3"],20*math.pi,places=5)
        with self.assertRaises(ValueError):loc.run(self.f,dict(spec,new_length_mm=14),build=True)


if __name__=="__main__":
    unittest.main()
