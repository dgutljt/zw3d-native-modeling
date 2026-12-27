"""Synthetic in-memory through-hole tests. Plain Python placement works without OCP."""
import json
import math
import unittest

from flange_math96 import basis,stations

try:
    import OCP
except ModuleNotFoundError as exc:
    if exc.name!="OCP":
        raise
    OCP = None

if OCP is not None:
    from OCP.BRep import BRep_Builder
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_Transform
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax1, gp_Ax2, gp_Pnt, gp_Dir, gp_Vec, gp_Trsf
    from OCP.TopoDS import TopoDS_Compound
    from step_flange96 import extract
    from step_axis94 import _volume


def _hole(x,y,d):
    return dict(center=[x,y],d=d)


class PlacementTests(unittest.TestCase):
    def test_unit_basis_and_axis_serialization(self):
        self.assertEqual(basis([0,0,1]),([1,0,0],[0,1,0]))
        self.assertEqual(basis([0,0,-1]),([1,0,0],[0,-1,0]))
        self.assertEqual(basis([1,0,0]),([0,1,0],[0,0,1]))
        axis = [.9,0,math.sqrt(.19)]
        u,v = basis(axis)
        other = basis([round(x,12) for x in axis])
        self.assertLess(max(math.dist(u,other[0]),math.dist(v,other[1])),1.e-10)
        self.assertAlmostEqual(math.hypot(*u),1.)
        self.assertAlmostEqual(math.hypot(*v),1.)
        with self.assertRaises(ValueError):
            basis([0,0,0])

    def test_follow_same_lands_and_reject_overlap(self):
        rows = [[0,2],[0,12],[6,12],[6,9],[10,9],[10,2]]
        h = _hole(10.5,0,1)
        self.assertEqual(stations(rows,[h]),(0,6,0,2))
        rows[2][0] = rows[3][0] = 7
        self.assertEqual(stations(rows,[h]),(0,7,0,2))
        for invalid in ([],[h,_hole(-6,0,1)],[h,_hole(10.5,1,1)],[_hole(0,0,1)],
                        [_hole(9,0,1)],[_hole(11.5,0,1)],[_hole(8,0,float("nan"))]):
            with self.assertRaises(ValueError):
                stations(rows,invalid)

    def test_sweep_can_intrude_between_the_three_supplied_points(self):
        # All supplied outer radii are >=10 but the waist reaches below 9.4.
        rows = [[0,4],[0,12,2,10],[10,12],[10,4]]
        self.assertEqual(stations(rows,[_hole(7,0,1)]),(0,10,0,2))
        with self.assertRaises(ValueError):
            stations(rows,[_hole(9.5,0,.2)])


def _cylinder(x,y,z,r,h):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x,y,z),gp_Dir(0,0,1)),r,h).Shape()


def _cut(part,x,y,r,z=-1,h=20):
    return BRepAlgoAPI_Cut(part,_cylinder(x,y,z,r,h)).Shape()


def _shoulder():
    return BRepAlgoAPI_Fuse(_cylinder(0,0,0,18,7),_cylinder(0,0,7,8,6)).Shape()


@unittest.skipUnless(OCP is not None,"optional OCP geometry package")
class FlangeTests(unittest.TestCase):
    def test_real_centers_distinct_sizes_and_retained_coaxial_bore(self):
        plate = _cut(_cylinder(0,0,0,18,7),0,0,3)
        holes = [_hole(-6.25,-5.5,2.5),_hole(8.125,1.25,1.123456),_hole(0,10,2.5)]
        for h in holes[::-1]:
            plate = _cut(plate,*h["center"],h["d"]/2)
        original = _volume(plate)
        result = extract(plate)
        self.assertEqual(result["holes"],holes)
        self.assertEqual(result["rows"],[[0,3],[0,18],[7,18],[7,3]])
        self.assertEqual((result["start_index"],result["end_index"]),(0,2))
        self.assertAlmostEqual(result["volume_mm3"],original)
        self.assertAlmostEqual(result["rebuilt_mm3"],original,places=6)
        self.assertAlmostEqual(result["base_volume_mm3"],7*math.pi*(18**2-3**2))
        self.assertEqual(json.loads(json.dumps(result,allow_nan=False)),result)
        self.assertEqual(_volume(plate),original)

    def test_tilt_and_reverse_axis_keep_world_openings(self):
        part = _cut(_shoulder(),12,-3,1.5)
        t = gp_Trsf()
        t.SetRotation(gp_Ax1(gp_Pnt(),gp_Dir(1,2,3)),.77)
        t.SetTranslationPart(gp_Vec(-5,11,17))
        placed = BRepBuilderAPI_Transform(part,t,False).Shape()
        first = extract(placed)
        second = extract(placed,direction=[-x for x in first["axis"]])
        for result in (first,second):
            self.assertEqual(len(result["holes"]),1)
            self.assertAlmostEqual(result["end"]-result["start"],7)
            x,y = result["holes"][0]["center"]
            centers = [[o+z*n+x*u+y*v for o,n,u,v in zip(
                       result["origin"],result["axis"],result["u"],result["v"])]
                       for z in (result["start"],result["end"])]
            for z in (0,7):
                p = gp_Pnt(12,-3,z).Transformed(t).Coord()
                self.assertLess(min(math.dist(p,q) for q in centers),1.e-6)
            self.assertLess(abs(result["delta_mm3"]),result["tolerance_mm3"])

    def test_refuse_blind_partial_counterbored_and_mixed_station_holes(self):
        plain = _shoulder()
        first = _cut(plain,12,-3,1.5)
        for invalid in (plain,_cut(plain,0,0,2),_cut(plain,12,-3,1.5,h=5),
                        _cut(plain,17,0,2),_cut(first,12,-3,2.5,z=5),
                        _cut(first,-4,0,1),_cut(first,13,0,2)):
            with self.assertRaises(ValueError):
                extract(invalid)

    def test_loose_edges_are_counted_not_used_as_holes(self):
        part = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(part)
        builder.Add(part,_cut(_shoulder(),12,-3,1.5))
        builder.Add(part,BRepBuilderAPI_MakeEdge(gp_Pnt(),gp_Pnt(3,9,7)).Edge())
        result = extract(part)
        self.assertEqual(result["loose_edges"],1)
        self.assertEqual(result["holes"],[_hole(12,-3,3)])
