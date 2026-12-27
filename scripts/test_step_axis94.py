"""Pure OCP fixtures for complete and interrupted revolutions. No CAD or STEP files."""
import json
import math
import unittest

try:
    import OCP
except ModuleNotFoundError as exc:
    if exc.name!="OCP":
        raise
    OCP = None

if OCP is not None:
    from OCP.BRep import BRep_Builder
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
                                    BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire,
                                    BRepBuilderAPI_Transform)
    from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder,
                                 BRepPrimAPI_MakeRevol, BRepPrimAPI_MakeSphere)
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.Geom import Geom_SurfaceOfRevolution
    from OCP.GeomConvert import GeomConvert
    from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
    from OCP.TopoDS import TopoDS_Compound
    import step_axis94 as axis


def _compound(*parts):
    item = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(item)
    for part in parts:
        builder.Add(item,part)
    return item


def _turn(rows,angle=math.tau):
    def p(pair):
        return gp_Pnt(pair[1],0,pair[0])
    wire = BRepBuilderAPI_MakeWire()
    for a,b in zip(rows,rows[1:]+rows[:1]):
        if len(a)==4:
            arc = GC_MakeArcOfCircle(p(a),p(a[2:]),p(b)).Value()
            edge = BRepBuilderAPI_MakeEdge(arc)
        else:
            edge = BRepBuilderAPI_MakeEdge(p(a),p(b))
        wire.Add(edge.Edge())
    face = BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    return BRepPrimAPI_MakeRevol(face,gp_Ax1(gp_Pnt(),gp_Dir(0,0,1)),angle).Shape()


@unittest.skipUnless(OCP is not None,"optional OCP geometry package")
class AxisTests(unittest.TestCase):
    def test_complete_stations_chamfers_bores_and_rounds(self):
        rows = [[-4,3],[-4,10],[-2,12],[5,12],[5,9],[9,9],[11,7],[11,3]]
        bead = [[0,5],[0,13],[6,13,8,15],[10,13],[10,5]]
        blind = [[0,4],[0,12],[10,12],[10,0],[5,0],[5,4]]
        for profile in (rows,bead,blind):
            with self.subTest(profile=profile):
                result = axis.extract(_turn(profile))
                self.assertEqual(result["rows"],profile)
                self.assertEqual(result["arcs"],sum(len(row)==4 for row in profile))
                self.assertLess(abs(result["delta_mm3"]),result["tolerance_mm3"])
                self.assertEqual(json.loads(json.dumps(result,allow_nan=False)),result)
        section = [[-3,4],[-3,18],[2,18],[2,14,10,13],[18,10],[18,4]]
        result = axis.extract(_turn(section))
        self.assertEqual(result["arcs"],1)
        self.assertEqual([row[:2] for row in result["rows"]],[row[:2] for row in section])

    def test_tilt_and_origin_projection(self):
        part = BRepPrimAPI_MakeCylinder(7,15).Shape()
        transform = gp_Trsf()
        transform.SetRotation(gp_Ax1(gp_Pnt(),gp_Dir(1,0,0)),math.pi/4)
        transform.SetTranslationPart(gp_Vec(13,-4,6))
        placed = BRepBuilderAPI_Transform(part,transform,True).Shape()
        result = axis.extract(placed,direction=(0,-2,2))
        self.assertAlmostEqual(math.dist(result["origin"],[13,1,1]),0)
        self.assertAlmostEqual(math.dist(result["axis"],[0,-math.sqrt(.5),math.sqrt(.5)]),0)
        self.assertEqual(result["rows"][0],[round(5*math.sqrt(2),6),0])
        self.assertAlmostEqual(result["volume_mm3"],math.pi*49*15,places=6)
        reverse = axis.extract(placed,direction=[0,1,-1])
        self.assertEqual(reverse["rows"][0][0],-result["rows"][2][0])
        for v in ([1,0,0],[0,0,0],"Z",[0,1],[0,False,1],[0,1,float("nan")]):
            with self.assertRaises(ValueError):
                axis.extract(placed,direction=v)

    def test_axis_poles(self):
        tip = BRepPrimAPI_MakeCone(7,0,16).Shape()
        cap = BRepPrimAPI_MakeSphere(7,0,math.pi/2).Shape()
        self.assertEqual(axis.extract(tip)["rows"],[[0,0],[0,7],[16,0]])
        self.assertEqual(axis.extract(cap)["arcs"],1)

    def test_report_construction_geometry_reject_extra_bodies_and_faces(self):
        stock = BRepPrimAPI_MakeCylinder(7,15).Shape()
        edge = BRepBuilderAPI_MakeEdge(gp_Pnt(),gp_Pnt(3,2,1)).Edge()
        vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(4,3,2)).Vertex()
        result = axis.extract(_compound(stock,_compound(edge,vertex)))
        self.assertEqual((result["loose_edges"],result["loose_vertices"]),(1,1))
        extra = BRepPrimAPI_MakeCylinder(9,5).Shape()
        face = next(axis._items(extra,axis.TopAbs_FACE))
        for case in (_compound(stock,extra),_compound(stock,face),_compound(edge,vertex),None):
            with self.assertRaises(ValueError):
                axis.extract(case)

    def test_slots_small_eccentric_drills_and_partial_revolutions_are_not_filtered(self):
        stock = BRepPrimAPI_MakeCylinder(15,20).Shape()
        for tool in (
            BRepPrimAPI_MakeBox(gp_Pnt(11,-2,-1),7,4,24),
            BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(5,0,-1),gp_Dir(0,0,1)),.11,24),
            BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-2,2,6),gp_Dir(1,0,0)),.16,25),
            BRepPrimAPI_MakeSphere(gp_Pnt(3,1,10),.6)):
            part = BRepAlgoAPI_Cut(stock,tool.Shape()).Shape()
            with self.assertRaises(ValueError):
                axis.extract(part)
        with self.assertRaises(ValueError):
            axis.extract(_turn([[0,2],[0,6],[7,6],[7,2]],math.pi))

    def test_tensor_verifies_interior_even_when_seam_stays_circular(self):
        ax = gp_Ax1(gp_Pnt(),gp_Dir(0,0,1))
        arc = GC_MakeArcOfCircle(gp_Pnt(14,0,2),gp_Pnt(13,0,10),gp_Pnt(10,0,18)).Value()
        spline = GeomConvert.SurfaceToBSplineSurface_s(Geom_SurfaceOfRevolution(arc,ax))
        curve = BRepAdaptor_Curve(BRepBuilderAPI_MakeEdge(arc).Edge())
        def check():
            surface = BRepAdaptor_Surface(BRepBuilderAPI_MakeFace(spline,1.e-7).Face())
            axis._tensor(axis._Frame(ax,None),surface,curve)
        check()
        p = spline.Pole(2,2)
        p.SetX(p.X()+.05)
        spline.SetPole(2,2,p)
        with self.assertRaisesRegex(ValueError,"控制网"):
            check()

    def test_reject_disproportionate_rounding_loss(self):
        thin = [[0,10],[0,10.00500041],[8,10.00500041],[8,10]]
        with self.assertRaisesRegex(ValueError,"体积差"):
            axis.extract(_turn(thin))
