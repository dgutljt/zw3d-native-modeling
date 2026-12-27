"""Synthetic OCP plates only; no file import, CAD, or external test fixtures."""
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
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeVertex,
                                   BRepBuilderAPI_MakeWire, BRepBuilderAPI_NurbsConvert, BRepBuilderAPI_Transform)
    from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder,
                                BRepPrimAPI_MakePrism)
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
    from OCP.TopoDS import TopoDS_Compound
    from step_profile95 import extract


OUTSIDE = [[0,0],[40,0,50,10],[40,20],[0,20]]
WINDOW = [[6,3],[12,3,15,6],[12,9],[6,9,3,6]]


def _plate(points=OUTSIDE,vector=(0,0,5)):
    wire = BRepBuilderAPI_MakeWire()
    def p(row):
        return gp_Pnt(row[0],row[1],0)
    for a,b in zip(points,points[1:]+points[:1]):
        if len(a)==4:
            arc = GC_MakeArcOfCircle(p(a),p(a[2:]),p(b)).Value()
            edge = BRepBuilderAPI_MakeEdge(arc)
        else:
            edge = BRepBuilderAPI_MakeEdge(p(a),p(b))
        wire.Add(edge.Edge())
    face = BRepBuilderAPI_MakeFace(wire.Wire(),True).Face()
    return BRepPrimAPI_MakePrism(face,gp_Vec(*vector)).Shape()


def _cut(stock,tool):
    return BRepAlgoAPI_Cut(stock,tool).Shape()


def _drill(x,y,radius=1.75,length=9):
    axis = gp_Ax2(gp_Pnt(x,y,-1),gp_Dir(0,0,1))
    return BRepPrimAPI_MakeCylinder(axis,radius,length).Shape()


def _compound(*parts):
    item = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(item)
    for part in parts:
        builder.Add(item,part)
    return item


@unittest.skipUnless(OCP is not None,"optional OCP geometry package")
class PlateProfileTests(unittest.TestCase):
    def test_arcs_holes_and_winding(self):
        plate = _cut(_plate(),_plate(WINDOW,(0,0,8)))
        for x,y in ((26,14),(36,4),(20,4)):
            plate = _cut(plate,_drill(x,y))
        record = extract(plate)
        self.assertEqual(record["candidates"],1)
        self.assertEqual(record["outer"],OUTSIDE)
        self.assertEqual(record["windows"],[WINDOW])
        self.assertEqual(record["holes"],[dict(center=xy,d=3.5) for xy in ([20,4],[36,4],[26,14])])
        self.assertEqual(record["u"],[1,0,0])
        self.assertEqual(record["v"],[0,1,0])
        self.assertEqual(record["thickness"],5)
        self.assertAlmostEqual(record["rebuilt_mm3"],record["volume_mm3"],places=6)
        self.assertEqual(json.loads(json.dumps(record,allow_nan=False)),record)

    def test_placed_workplane(self):
        plate = _cut(_plate(),_drill(26,14))
        t = gp_Trsf()
        t.SetRotation(gp_Ax1(gp_Pnt(),gp_Dir(1,0,0)),math.atan2(3,4))
        t.SetTranslationPart(gp_Vec(3,-9,12))
        record = extract(BRepBuilderAPI_Transform(plate,t,True).Shape())
        for field,target in (("origin",[0,-9,12]),("normal",[0,-.6,.8]),("v",[0,.8,.6])):
            self.assertLess(math.dist(record[field],target),1.e-10)
        self.assertEqual(record["outer"][1],[43,0,53,10])
        self.assertEqual(record["holes"],[dict(center=[29,14],d=3.5)])

    def test_centered_annulus_and_two_edge_profile(self):
        ring = _cut(BRepPrimAPI_MakeCylinder(6,5).Shape(),_drill(0,0,1.5))
        record = extract(ring)
        self.assertEqual(record["holes"],[dict(center=[0,0],d=3)])
        self.assertEqual(len(record["outer"]),4)
        self.assertTrue(all(len(p)==4 for p in record["outer"]))
        self.assertAlmostEqual(record["rebuilt_mm3"],math.pi*(36-2.25)*5,places=7)
        cap = extract(_plate([[0,0],[12,0,6,6]]))
        self.assertEqual(len(cap["outer"]),3)
        self.assertEqual(sum(len(p)==4 for p in cap["outer"]),2)

    def test_box_prefers_thin_direction_and_reports_ambiguity(self):
        thin = extract(BRepPrimAPI_MakeBox(2,10,18).Shape())
        self.assertEqual((thin["candidates"],thin["normal"],thin["thickness"]),(3,[1,0,0],2))
        cube = extract(BRepPrimAPI_MakeBox(5,5,5).Shape())
        self.assertEqual((cube["candidates"],cube["normal"]),(3,[0,0,1]))

    def test_construction_geometry_and_multiple_solids(self):
        solid = _plate()
        edge = BRepBuilderAPI_MakeEdge(gp_Pnt(),gp_Pnt(1,2,4)).Edge()
        vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(3,2,1)).Vertex()
        result = extract(_compound(solid,_compound(edge,vertex)))
        self.assertEqual((result["loose_edges"],result["loose_vertices"]),(1,1))
        with self.assertRaises(ValueError):
            extract(_compound(solid,_plate()))

    def test_no_blind_pockets_tapers_splines_or_rounding_loss(self):
        stock = _plate()
        for bad in (_cut(stock,_drill(6,6,length=4)),
                    _cut(stock,BRepPrimAPI_MakeBox(gp_Pnt(2,2,4),8,4,2).Shape()),
                    _cut(stock,_drill(6,6,radius=2.03112)),
                    BRepPrimAPI_MakeCone(4,3,6).Shape(),
                    BRepBuilderAPI_NurbsConvert(stock,True).Shape(),
                    _plate(vector=(1,2,5)),_plate(vector=(0,0,4.12345))):
            with self.assertRaises(ValueError):
                extract(bad)
