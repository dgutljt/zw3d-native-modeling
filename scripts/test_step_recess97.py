"""Pure in-memory OCP checks for one-sided plate cuts, no input files."""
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
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
                                   BRepBuilderAPI_MakeWire, BRepBuilderAPI_Transform)
    from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone,
                                BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism)
    from OCP.GC import GC_MakeArcOfCircle
    from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
    from step_axis94 import _volume, _single
    from step_recess97 import extract


def _box():
    return BRepPrimAPI_MakeBox(50,30,8).Shape()


def _cyl(x,y,r,z=-1,end=9):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x,y,z),gp_Dir(0,0,1)),r,end-z).Shape()


def _cut(part,*tools):
    for tool in tools:
        part = BRepAlgoAPI_Cut(part,tool).Shape()
    return part


def _slot():
    a,b,c,d = [gp_Pnt(x,y,5) for x,y in [(9,19),(19,19),(19,25),(9,25)]]
    wire = BRepBuilderAPI_MakeWire()
    wire.Add(BRepBuilderAPI_MakeEdge(a,b).Edge())
    wire.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(b,gp_Pnt(22,22,5),c).Value()).Edge())
    wire.Add(BRepBuilderAPI_MakeEdge(c,d).Edge())
    wire.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(d,gp_Pnt(6,22,5),a).Value()).Edge())
    return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wire.Wire()).Face(),gp_Vec(0,0,4)).Shape()


def _fixture():
    window = BRepPrimAPI_MakeBox(gp_Pnt(32,18,-1),12,8,10).Shape()
    return _cut(_box(),_cyl(9,8,2),_cyl(9,8,4,5),_cyl(25,7,3,4),
                _cyl(39,7,2),_slot(),window)


@unittest.skipUnless(OCP is not None,"optional OCP geometry package")
class StepRecessTests(unittest.TestCase):
    def test_mixed_cuts_and_preserved_input(self):
        shape = _fixture()
        before = _volume(_single(shape)[0])
        r = extract(shape)
        self.assertEqual(r["holes"],[dict(center=[39,7],d=4),
                                     dict(center=[9,8],d=4,counterbore=dict(d=8,depth=3))])
        self.assertEqual(r["blind_holes"],[dict(center=[25,7],d=6,depth=4)])
        self.assertEqual(r["windows"],[[[32,18],[44,18],[44,26],[32,26]]])
        points = [[9,19],[19,19,22,22],[19,25],[9,25,6,22]]
        self.assertEqual(r["pockets"],[dict(points=points,depth=3)])
        wanted = (50*30-12*8)*8-60*3-math.pi*(2*4*8+12*3+9*4+9*3)
        self.assertAlmostEqual(r["rebuilt_mm3"],wanted,places=6)
        self.assertAlmostEqual(r["volume_mm3"],wanted,places=6)
        self.assertEqual(_volume(_single(shape)[0]),before)
        self.assertEqual(json.loads(json.dumps(r,allow_nan=False)),r)

    def test_bottom_side_uses_its_own_unit_frame(self):
        r = extract(_cut(_box(),_cyl(14,7,4,-1,3),_cyl(36,18,3)))
        self.assertEqual(r["origin"],[0,0,8])
        self.assertEqual(r["normal"],[0,0,-1])
        self.assertEqual(r["u"],[1,0,0])
        self.assertEqual(r["v"],[0,-1,0])
        self.assertEqual(r["holes"],[dict(center=[36,-18],d=6)])
        self.assertEqual(r["blind_holes"],[dict(center=[14,-7],d=8,depth=3)])

    def test_tilted_negative_normal(self):
        t = gp_Trsf()
        t.SetRotation(gp_Ax1(gp_Pnt(),gp_Dir(1,0,0)),math.atan2(3,-4))
        t.SetTranslationPart(gp_Vec(7,-6,-8))
        r = extract(BRepBuilderAPI_Transform(_fixture(),t,True).Shape())
        for field,target in (("origin",[0,-6,-8]),("normal",[0,-.6,-.8]),("v",[0,-.8,.6])):
            self.assertLess(math.dist(r[field],target),1.e-10)
        self.assertEqual(r["holes"][1],dict(center=[16,8],d=4,counterbore=dict(d=8,depth=3)))
        self.assertEqual(r["pockets"][0]["points"][1],[26,19,29,22])
        self.assertEqual(r["blind_holes"],[dict(center=[32,7],d=6,depth=4)])
        self.assertLess(abs(r["delta_mm3"]),1.e-6)

    def test_machined_axis_beats_thinnest_dimension(self):
        blank = BRepPrimAPI_MakeBox(10,18,25).Shape()
        pocket = BRepPrimAPI_MakeBox(gp_Pnt(2,5,21),6,9,6).Shape()
        r = extract(_cut(blank,pocket))
        self.assertEqual(r["thickness"],25)
        self.assertEqual(r["normal"],[0,0,1])
        self.assertEqual(r["pockets"],[dict(points=[[2,5],[8,5],[8,14],[2,14]],depth=4)])

    def test_unrepresented_geometry_is_rejected(self):
        taper = BRepPrimAPI_MakeCone(gp_Ax2(gp_Pnt(16,12,3),gp_Dir(0,0,1)),2,4,6).Shape()
        cases = dict(plain=(),two_sides=(_cyl(9,8,2,5),_cyl(24,8,4,-1,4)),
                     eccentric=(_cyl(9,8,2),_cyl(10,8,4,5)),
                     nested=(_cyl(9,8,2,3),_cyl(9,8,4,5)),
                     open_edge=(_cyl(2,10,4,4),),taper=(taper,),
                     precision=(_cyl(24,8,4,5.0002),))
        for name,tools in cases.items():
            with self.subTest(name=name),self.assertRaises(ValueError):
                extract(_cut(_box(),*tools))


if __name__=="__main__":
    unittest.main()
