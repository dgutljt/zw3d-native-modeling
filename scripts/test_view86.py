"""No CAD, optional packages or real geometry required for these entry tests."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import quick
import view86


HEADER = b"ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n"
FOOTER = b"\nENDSEC;\nEND-ISO-10303-21;\n"
RAW = HEADER+b"#1=PRODUCT('A','A','',());"+FOOTER


class View86Tests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.job = self.root/"r01"
        self.pack = self.job/"pack"
        self.pack.mkdir(parents=True)
        self.part = self.pack/"中文.STEP"
        self.part.write_bytes(RAW)
        self.out = self.root/"图.png"
        self.proof = self.job/"verified.json"
        self.proof.write_text(json.dumps({"files_sha256": {
            self.part.name: hashlib.sha256(RAW).hexdigest()}}), "utf-8")

    def call(self, source, *opts):
        with redirect_stdout(StringIO()), patch("native.build", side_effect=AssertionError):
            return quick.main(["--view", str(source), "--out", str(self.out), *opts])

    def test_drives_and_help_do_not_import_renderer(self):
        with patch.dict(sys.modules, {"view86_render": None}), redirect_stdout(StringIO()):
            self.assertEqual(quick.main(["--do","新建原生止口盘"]), 0)
            with self.assertRaises(SystemExit) as end:
                quick.main(["--view", "--help"])
            self.assertEqual(end.exception.code, 0)
            with self.assertRaisesRegex(ValueError, "OCP"):
                self.call(self.job)
        self.assertFalse(self.out.exists())

    def test_last_verified_or_explicit_and_angle(self):
        (self.root/"sequence86.json").write_text(json.dumps(dict(
            format=1, end="r01", sha256=hashlib.sha256(self.proof.read_bytes()).hexdigest())), "utf-8")
        with patch("view86.image", return_value=b"png") as render:
            self.assertEqual(self.call(self.root, "--back"), 0)
            render.assert_called_once_with(RAW, (135,-34), None)
        self.assertEqual(self.out.read_bytes(), b"png")
        self.assertEqual(view86.source(self.pack), RAW)
        self.assertEqual(view86.source(self.part), RAW)
        self.proof.write_text("{}", "utf-8")
        with self.assertRaisesRegex(ValueError, "批次"):
            view86.source(self.root)

    def test_html_selects_one_or_pairs_old_then_new(self):
        old = self.root/"old.stp"
        before = RAW.replace(b"'A'", b"'B'")
        old.write_bytes(before)
        with patch("view86.image", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "HTML"):
                self.call(self.job, "--before", str(old))
        self.out = self.root/"compare.html"
        with patch("view86.image", return_value=b"html") as render:
            self.assertEqual(self.call(self.job, "--before", str(old)), 0)
            render.assert_called_once_with((before,RAW), (-45,34), None)
            self.assertEqual(self.out.read_bytes(), b"html")
            self.out = self.root/"one.html"
            self.assertEqual(self.call(self.part), 0)
            render.assert_called_with((RAW,), (-45,34), None)
        self.out = self.root/"missing.html"
        with patch("view86.image", side_effect=AssertionError):
            self.part.write_bytes(RAW+b" ")
            with self.assertRaisesRegex(ValueError, "摘要"):
                self.call(old, "--before", str(self.job))
        self.assertFalse(self.out.exists())

    def test_portable_html_minimal_mesh_and_shared_frame(self):
        try:
            import numpy as np
            from PIL import Image
        except ImportError:
            self.skipTest("Requires optional preview dependencies")
        from base64 import b64decode
        import review87
        def mesh(raw, info, extents):
            info.update(extent=[2, 1, .5], lines=[0,1])
            return (np.array([[0.,0,0],[2.,0,0],[0.,1,0]])+[int(raw),0,0],
                    np.array([[0.,0,1]]*3), np.array([[0,1,2]]))
        r = SimpleNamespace(_mesh=mesh, _raster=lambda *a:(None,None),
                            _shade=lambda *a: Image.new("RGB",(4,4)))
        html, _ = review87.build((b"0",b"3"),(-45,34),r)
        self.assertNotIn(b"__MODEL__",html)
        self.assertIn(b"Content-Security-Policy",html)
        self.assertNotIn(b"<script src",html)
        doc = json.JSONDecoder().raw_decode(html.split(b"const data=",1)[1].decode())[0]
        xyz = [np.frombuffer(b64decode(p["v"]),"<i2").reshape(-1,3) for p in doc["items"]]
        self.assertLess(xyz[0][:,0].max(),xyz[1][:,0].min())
        self.assertEqual(doc["items"][0]["extent"],[2,1,.5])
        self.assertEqual(np.frombuffer(b64decode(doc["items"][0]["lines"]),"<u2").tolist(),[0,1])
        with patch.object(review87, "HTML_LIMIT", len(html)-1):
            smaller, _ = review87.build((b"0",b"3"),(-45,34),r)
        self.assertLess(len(smaller),len(html))
        stripped = json.JSONDecoder().raw_decode(smaller.split(b"const data=",1)[1].decode())[0]
        for item in doc["items"]:
            item.pop("lines")
        self.assertEqual(doc, stripped)
        with self.assertRaisesRegex(ValueError, "相距过远"):
            review87.build((b"0",b"9999"), (0,0), r)

    def test_never_overwrite_or_write_partial(self):
        def raced(*args):
            self.out.write_bytes(b"keep")
            return b"rendered"
        with patch("view86.image", side_effect=raced):
            with self.assertRaises(FileExistsError):
                self.call(self.part)
        with patch("view86.image", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "未使用"):
                self.call(self.job)
        self.assertEqual(self.out.read_bytes(), b"keep")

    def test_no_guessing_missing_or_changed_deliverable(self):
        self.part.write_bytes(RAW+b"\n")
        with self.assertRaisesRegex(ValueError, "摘要"):
            self.call(self.job)
        (self.pack/"other.stp").write_bytes(RAW)
        with self.assertRaisesRegex(ValueError, "多个候选"):
            self.call(self.job)
        self.part.rename(self.job/self.part.name)
        (self.pack/"other.stp").rename(self.job/"other.stp")
        with self.assertRaisesRegex(ValueError, "--step"):
            self.call(self.job)
        self.assertFalse(self.out.exists())

    def test_ocp_dir_must_be_explicit_absolute_and_compatible(self):
        before = sys.path[:]
        with self.assertRaisesRegex(ValueError, "Python"):
            self.call(self.part, "--ocp-dir", "OCP")
        self.assertEqual(before, sys.path)
        self.assertFalse(self.out.exists())

    def test_coarse_notice_only_on_retry(self):
        for retry in (False, True):
            def render(raw, az, el, info):
                info.update(coarsened=retry, angular_rad=.23, linear_mm=.11, max_deflection_mm=.14)
                return b"png"
            with patch.dict(sys.modules, view86_render=SimpleNamespace(render=render)), redirect_stderr(StringIO()) as log:
                self.assertEqual(view86.image(RAW, (20, 10), None), b"png")
            if retry:
                self.assertRegex(log.getvalue(), r"0\.23 rad.*0\.11 mm.*0\.14 mm.*不能用于量测")
            else:
                self.assertEqual(log.getvalue(), "")

    def test_view_extents_ignore_loose_construction_edges(self):
        try:
            import view86_render as renderer
            from OCP.BRep import BRep_Builder
            from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
            from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
            from OCP.TopoDS import TopoDS_Compound
            from OCP.gp import gp_Pnt
        except ImportError:
            self.skipTest("Requires optional preview dependencies")
        compound = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(compound)
        edge = BRepBuilderAPI_MakeEdge(gp_Pnt(0,0,-1),gp_Pnt(5,5,-1)).Edge()
        builder.Add(compound,edge)
        with self.assertRaisesRegex(ValueError, "没有可预览"):
            renderer._single_solid(compound)
        body = BRepPrimAPI_MakeBox(100,32,16).Shape()
        builder.Add(compound,body)
        self.assertTrue(renderer._single_solid(compound).IsSame(body))
        builder.Add(compound,BRepPrimAPI_MakeBox(12,8,3).Shape())
        with self.assertRaisesRegex(ValueError, "多个实体"):
            renderer._single_solid(compound)

    def test_optional_shared_edges_skip_face_diagonals_and_cylinder_seam(self):
        try:
            import view86_render as renderer
            from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
        except ImportError:
            self.skipTest("Requires optional preview dependencies")

        def mesh(shape):
            with patch.object(renderer, "STEPControl_Reader") as reader:
                r = reader.return_value
                r.ReadStream.return_value = renderer.IFSelect_RetDone
                r.NbRootsForTransfer.return_value = r.TransferRoots.return_value = r.NbShapes.return_value = 1
                r.OneShape.return_value = shape
                info = {}
                xyz, _, _ = renderer._mesh(b"", info, extents=True)
                return xyz, info["lines"]

        box = BRepPrimAPI_MakeBox(10.,8.,5.).Shape()
        self.assertEqual(len(mesh(box)[1]), 2*12)
        with patch.object(renderer, "MAX_EDGE_NODES", 1):
            self.assertEqual(mesh(box)[1], [])
        xyz, edges = mesh(BRepPrimAPI_MakeCylinder(5.,8.).Shape())
        self.assertTrue(edges)
        self.assertTrue((xyz[edges[::2],2] == xyz[edges[1::2],2]).all())

    def test_optional_real_mesh_retries_only_on_overflow(self):
        try:
            import view86_render as renderer
            from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        except ImportError:
            self.skipTest("Requires optional preview dependencies")

        def mesh():
            info = {}
            faces = renderer._meshed_faces(BRepPrimAPI_MakeCylinder(1., 10.).Shape(), .02, info)
            self.assertEqual(len(faces), 3)
            self.assertEqual(info["linear_mm"], .02)
            return info, sum(t.NbTriangles() for _, _, t in faces), sum(t.NbNodes() for _, _, t in faces)

        info, triangles, nodes = mesh()
        self.assertFalse(info["coarsened"])
        for limit, total in (("MAX_TRIANGLES", triangles), ("MAX_NODES", nodes)):
            with patch.object(renderer, limit, total-1):
                reduced, nt, nv = mesh()
                self.assertTrue(reduced["coarsened"])
                self.assertLess(nt, triangles)
                self.assertLess(nv, nodes)
            with patch.object(renderer, limit, 1), self.assertRaisesRegex(ValueError, "曲面过于复杂"):
                mesh()

    def test_external_assembly_size_and_angle_rejected_before_import(self):
        with patch("view86.image", side_effect=AssertionError):
            for record in (b"EXTERNAL_SOURCE('a')", b"DOCUMENT_FILE('a')",
                           b"NEXT_ASSEMBLY_USAGE_OCCURRENCE('x')", b"EXTERNAL_REFERENCE('a')"):
                self.part.write_bytes(HEADER+b"#1="+record+b";"+FOOTER)
                with self.assertRaises(ValueError):
                    self.call(self.part)
            with patch("view86.LIMIT", 2), self.assertRaisesRegex(ValueError, "MiB"):
                self.call(self.part)
            with self.assertRaisesRegex(ValueError, "仰角"):
                self.call(self.part, "--angle", "90", "91")
        self.assertFalse(self.out.exists())
