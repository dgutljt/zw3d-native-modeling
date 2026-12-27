"""Analytic and portable design checks for opt-in circular envelopes."""
from contextlib import redirect_stdout
from io import StringIO
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from assembly import digest
import compact_model
import design
import dxf88
import model_job
from profile87_outline import loop
import quick
from test_dxf88 import circle,drawing
from test_profile87 import ROD
from test_sketch88 import ROCKER
from zw3d import write_json


LINK = ("零件连杆;材料45钢;轮廓厚12包络孔1R16、孔2R16;通孔(0,0)D14;通孔(100,0)D12;"
        "长圆槽(50,0)长42宽10沿U")
LEVER = ("零件摇臂;轮廓厚12包络孔3R16、孔1R16、孔2R16;"
         "通孔(0,0)D22;通孔(84,0)D12;通孔(0,63)D14;通孔(28,21)D36")
ANGLE = ("零件斜板;平面原点(12,-28,7)法向(0,-3,4)U沿+X;轮廓厚9外包络孔3R16、孔2R21、孔1R12;"
         "通孔(-35,14)D8;通孔(53,-18)D12;通孔(23,61)D14;长圆槽(12,15)长24宽8角度25度深4")


def edges(spec):
    return loop(spec["operations"][0]["points"])


class EnvelopeTests(TestCase):
    def setUp(self):
        self.enterContext(patch("native.build",side_effect=AssertionError))

    def check_tangency(self,spec,anchors):
        path = edges(spec)
        self.assertEqual(len(path),2*len(anchors))
        self.assertAlmostEqual(sum(e.span for e in path if e.center is not None),math.tau)
        left = anchors.copy()
        for j,e in enumerate(path):
            if e.center is None:
                # Every prescribed circle must fit on the left of each tangent.
                for z,r in anchors.items():
                    self.assertGreaterEqual((e.unit.conjugate()*(z-e.a)).imag,r-1.e-7)
            else:
                key = min(left,key=lambda z:abs(z-e.center))
                self.assertLess(abs(e.center-key),1.e-7)
                self.assertAlmostEqual(e.r,left.pop(key))
                self.assertGreater(e.sign,0)
                for line,point in [(path[j-1],e.a),(path[(j+1)%len(path)],e.b)]:
                    self.assertAlmostEqual((line.unit.conjugate()*(point-e.center)).real,0)
        self.assertFalse(left)

    def test_same_profiles_as_manual_coordinates(self):
        for old,new in ((ROD,LINK),(ROCKER,LEVER)):
            original, = compact_model.compile_text(old)
            spec, = compact_model.compile_text(new)
            self.assertEqual(original["operations"][1:],spec["operations"][1:])
            self.assertEqual(len(edges(original)),len(edges(spec)))
            for a,b in zip(edges(original),edges(spec)):
                for field in ("a","b","center"):
                    self.assertAlmostEqual(getattr(a,field),getattr(b,field))
                if a.center is not None:
                    self.assertAlmostEqual(a.span,b.span)
                    self.assertEqual(a.sign,b.sign)

    def test_two_different_radii_vertical_or_diagonal_include_major_arc(self):
        for x,y in ((0,63),(0,-80),(-68,-43),(72,19)):
            spec, = compact_model.compile_text(
                f"零件臂;轮廓厚8包络(通孔2外半径22.5,孔1R13);通孔(0,0)D10;通孔({x},{y})D12")
            self.check_tangency(spec,{0j:13,complex(x,y):22.5})
            self.assertTrue(any(e.r>22 and e.span>math.pi for e in edges(spec) if e.center is not None))

    def test_shuffled_hole_indices_and_command_order(self):
        holes = [(60,60,8),(0,0,10),(60,0,12),(0,60,9)]
        def build(order):
            refs = "、".join(f"孔{i}R{holes[i-1][2]}" for i in order)
            circles = ";".join(f"通孔({x},{y})D6" for x,y,r in holes)
            return compact_model._compile(f"零件角板;轮廓厚8包络{refs};{circles}")
        specs,doc = build((3,2,4,1))
        self.assertEqual((specs,doc),build((1,2,3,4)))
        self.check_tangency(specs[0],{complex(x,y):r for x,y,r in holes})
        refs = "、".join(f"孔{i}R8" for i in range(1,9))
        pts = [(40,0),(-40,0),(0,40),(0,-40),(28,28),(28,-28),(-28,28),(-28,-28)]
        spec, = compact_model.compile_text("零件八边板;轮廓厚8包络"+refs+"".join(f";通孔({x},{y})D4" for x,y in pts))
        self.check_tangency(spec,{complex(x,y):8 for x,y in pts})

    def test_revisions_link_centres_and_outer_radii_only(self):
        _,doc = compact_model._compile(LEVER)
        new,_,_,_,touched = design.revise(doc,"孔2右移12，轮廓跟随")
        self.assertEqual(set(touched),{"轮廓","孔位"})
        new,_,spec,_,touched = design.revise(new,"孔3外半径改为R21，孔位不变")
        self.assertEqual(touched,["轮廓"])
        self.check_tangency(spec,{0j:16,96+0j:16,63j:21})
        for edit in ("孔3直径改为10，轮廓不变","孔4移到(29,20)，轮廓不变"):
            new,_,after,_,_ = design.revise(new,edit)
            self.assertEqual(after["operations"][0],spec["operations"][0])
        for bad in ("孔2左移96","孔3外半径改为5","孔3外半径改为180","孔3移到(70,-30)",
                    "孔3外半径从16改为20","孔4外半径改为20","孔2上移4，轮廓不动"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                design.revise(new,bad)

    def test_invalid_or_hidden_supports_are_not_silently_dropped(self):
        for requested in ("孔1R15","孔1R20、孔1R21","孔2R10、孔6R20","孔1D40、孔2D24","孔1R0、孔2R16",
                          "孔1R12、孔2R105","孔1R16、孔2R16、孔3R16、孔4R19","孔1R16、孔2R16、"):
            with self.subTest(requested=requested),self.assertRaises(ValueError):
                compact_model.compile_text(LEVER.replace("孔3R16、孔1R16、孔2R16",requested))
        for bad in (LEVER.replace("(0,63)","(48,0)"),LEVER.replace("(0,63)","(0,0)"),
                    LINK.replace("通孔(0,0)","通孔组(0,0)(40,0)")):
            with self.assertRaises(ValueError):
                compact_model.compile_text(bad)

    def test_old_profiles_and_dxf_do_not_start_dragging_the_outline(self):
        _,manual = compact_model._compile(ROD)
        raw = drawing(circle(r=35,layer="边界"),circle())
        imported,_,_ = dxf88.compile_profile(raw,"圆板",10,holes_layer="通孔")
        for doc in (manual,imported):
            _,before,after,_,_ = design.revise(doc,"孔1右移2，轮廓不变")
            self.assertEqual(before["operations"][0],after["operations"][0])
            with self.assertRaises(ValueError):
                design.revise(doc,"孔1外半径改为18")

    def test_tilted_plane_sketch_and_serialized_job_replay(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        specs,doc = compact_model._compile(ANGLE)
        self.check_tangency(specs[0],{-35+14j:12,53-18j:21,23+61j:16})
        self.assertEqual([s["kind"] for s in model_job.plan(specs)[0]["steps"]],[9,10,10,10,9])
        leaf = root/"pack"/"斜板.Z3PRT"
        leaf.parent.mkdir()
        leaf.write_bytes(b"offline fixture")
        write_json(root/"input.json",specs)
        write_json(root/"design.json",doc)
        nominal = dict(drivers_mm={},material="待定",features=5,bounds_mm=[0,0,0,8,8,8],volume_mm3=1)
        write_json(root/"verified.json",dict(parts={"斜板":dict(nominal=nominal)},files_sha256={leaf.name:digest(leaf)}))
        write_json(root/"design_state.json",dict(format=1,generation=0,changes={},sha256=digest(leaf),
                                               design_sha256=design.fingerprint(doc)))
        with redirect_stdout(StringIO()) as log:
            self.assertEqual(quick.main(["--do",ANGLE]),0)
            self.assertEqual(quick.main(["--next",str(root),"--do","查孔2"]),0)
            cmd = ["--next",str(root),"--do","孔1移到(-43,10)，轮廓跟随","--then","孔3外半径改为18"]
            self.assertEqual(quick.main(cmd+["--final-only"]),0)
            self.assertEqual(quick.main(cmd+["--sketch",str(root/"view.svg")]),0)
        self.assertIn("包络随孔心移动",log.getvalue())
        self.assertIn("外R21",log.getvalue())
        self.assertIn("仅建末版",log.getvalue())
        self.assertIn("U -43",(root/"view.svg").read_text("utf-8"))
