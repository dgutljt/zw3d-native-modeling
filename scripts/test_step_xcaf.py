"""In-memory STEP fixtures. Run with Python and optional cadquery-ocp-novtk."""
from importlib.util import find_spec
from io import BytesIO
import math
import unittest

import step_xcaf


class StepInputTests(unittest.TestCase):
    def test_incomplete_or_external_input(self):
        for data in (b"", b"ISO-10303-21;HEADER;",
                     b"ISO-10303-21;DATA;#1=DOCUMENT_FILE ('x');ENDSEC;END-ISO-10303-21;",
                     b"ISO-10303-21;REFERENCE;ENDSEC;END-ISO-10303-21;"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                step_xcaf._read_bytes(data)


def _fixture():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.STEPControl import STEPControl_AsIs
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    def move(x, y, z, quarter_turn=False):
        tr = gp_Trsf()
        if quarter_turn:
            tr.SetRotation(gp_Ax1(gp_Pnt(0,0,0), gp_Dir(0,1,0)), math.pi/2)
        tr.SetTranslationPart(gp_Vec(x,y,z))
        return TopLoc_Location(tr)

    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    leaf = tool.AddShape(BRepPrimAPI_MakeCylinder(2,6).Shape(), False)
    group = tool.NewShape()
    tool.AddComponent(group, leaf, move(2,3,4))
    main = tool.NewShape()
    tool.AddComponent(main, group, move(10,0,0))
    tool.AddComponent(main, group, move(20,0,0,quarter_turn=True))
    tool.AddShape(BRepPrimAPI_MakeCylinder(3,1).Shape(), False)
    tool.UpdateAssemblies()
    writer = STEPCAFControl_Writer()
    buf = BytesIO()
    if not writer.Transfer(doc, STEPControl_AsIs) or writer.WriteStream(buf) != IFSelect_RetDone:
        raise ValueError("Cannot generate STEP test fixture")
    return buf.getvalue()


@unittest.skipUnless(find_spec("OCP"), "Optional OpenCascade Python bindings unavailable")
class StepXcafTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = _fixture()
        cls.nodes = step_xcaf._read_bytes(cls.data)

    def test_multi_root_repeated_subassembly(self):
        a,b,c = [row for row,shape in self.nodes]
        self.assertEqual([a["occurrence"],b["occurrence"],c["occurrence"]], ["0/0/0","0/1/0","1"])
        self.assertEqual(a["definition"],b["definition"])
        self.assertNotEqual(c["definition"],a["definition"])
        self.assertEqual(a["matrix"][3::4], [12,3,4])
        for value,expected in zip(b["bounds_mm"], [24,1,-4,30,5,0], strict=True):
            self.assertAlmostEqual(value, expected)
        self.assertAlmostEqual(a["volume_mm3"], 24*math.pi)

    def test_axis_in_world_coordinates(self):
        axis, = step_xcaf.axes(self.nodes[1][1])
        for value,expected in zip(axis["direction"]+axis["origin_mm"], [1,0,0,0,3,-2], strict=True):
            self.assertAlmostEqual(value, expected)
        self.assertEqual(axis["radii_mm"], [2])
        self.assertEqual(axis["cylinder_faces"], 1)

    def test_metre_model_transfers_to_mm(self):
        data = self.data.replace(b"SI_UNIT(.MILLI.,.METRE.)", b"SI_UNIT($,.METRE.)")
        row,shape = step_xcaf._read_bytes(data)[0]
        self.assertEqual(row["matrix"][3::4], [12000,3000,4000])
        self.assertEqual(step_xcaf.axes(shape)[0]["radii_mm"], [2000])
        self.assertAlmostEqual(row["volume_mm3"]/1e9, 24*math.pi)

    def test_multiple_solids_and_open_face(self):
        from OCP.BRep import BRep_Builder
        from OCP.TopAbs import TopAbs_FACE
        from OCP.TopoDS import TopoDS_Compound

        builder, group = BRep_Builder(), TopoDS_Compound()
        builder.MakeCompound(group)
        for _,shape in self.nodes[:2]:
            builder.Add(group,shape)
        count,volume = step_xcaf._volume(group)
        self.assertEqual(count,2)
        self.assertAlmostEqual(volume,48*math.pi)
        surface = next(step_xcaf._subshapes(group, TopAbs_FACE))
        self.assertEqual(step_xcaf._volume(surface), (0,None))


if __name__ == "__main__":
    unittest.main()
