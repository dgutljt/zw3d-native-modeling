"""Synthetic, in-memory checks only. No files, STEP reader or CAD session."""
import json
import math
import unittest

import blind_features as bf

try:
    from OCP.BRep import BRep_Builder
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox,BRepPrimAPI_MakeCylinder,
                                BRepPrimAPI_MakeSphere)
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS_Compound
    from OCP.gp import gp_Ax1,gp_Ax2,gp_Dir,gp_Pnt,gp_Trsf,gp_Vec
except ModuleNotFoundError as exc:
    if exc.name!="OCP":
        raise
    BRep_Builder=None


def _cyl(radius,length,x=0,y=0,z=0,angle=math.tau):
    axis=gp_Ax2(gp_Pnt(x,y,z),gp_Dir(0,0,1))
    return BRepPrimAPI_MakeCylinder(axis,radius,length,angle).Shape()


def _trsf():
    t=gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(),gp_Dir(2,4,5)),1.234)
    t.SetTranslationPart(gp_Vec(-12,523,154))
    return t


def _point(*p):
    return gp_Pnt(*p).Transformed(_trsf()).Coord()


def _drill(points):
    body=_cyl(47,5)
    for x,y in points:
        body=BRepAlgoAPI_Cut(body,_cyl(3,7,x,y,-1)).Shape()
    return body


def _compound(parts):
    body=TopoDS_Compound()
    builder=BRep_Builder()
    builder.MakeCompound(body)
    for part in parts:
        builder.Add(body,part)
    return body


@unittest.skipUnless(BRep_Builder is not None,"OCP unavailable")
class BlindFeatures(unittest.TestCase):
    def measure(self,shape):
        result=bf.extract(shape.Moved(TopLoc_Location(_trsf())))
        self.assertEqual(result["skipped"],0)
        json.dumps(result,allow_nan=False)
        return result

    def test_ring_axis_and_end_planes(self):
        ring=BRepAlgoAPI_Cut(_cyl(20,10),_cyl(10,12,z=-1)).Shape()
        for body in (ring,ring.Reversed()):
            f=self.measure(body)
            self.assertAlmostEqual(f["volume"],3000*math.pi,places=5)
            self.assertIn("ring",f["hints"])
            self.assertTrue(f["symmetry"]["flip"])
            self.assertEqual(f["symmetry"]["kind"],"axial")
            self.assertEqual([(b["side"],b["d"]) for b in f["cylinders"]],
                             [("outer",40),("inner",20)])
            for b in f["cylinders"]:
                self.assertTrue(b["full"])
                for field,z in (("p0",0),("center",5),("p1",10)):
                    self.assertLess(math.dist(b[field],_point(0,0,z)),1.e-6)
            self.assertEqual(len(f["planes"]),2)
            for p in f["planes"]:
                s=bf._dot(p["normal"],b["axis"])
                self.assertAlmostEqual(abs(s),1.)
                self.assertLess(math.dist(p["center"],b["p1" if s>0 else "p0"]),1.e-6)
                self.assertAlmostEqual(p["area"],300*math.pi)

    def test_split_and_partial_bands(self):
        half=_cyl(8,9,angle=math.pi)
        partial=self.measure(half)
        self.assertFalse(partial["cylinders"][0]["full"])
        self.assertAlmostEqual(partial["cylinders"][0]["coverage"],.5)
        self.assertEqual(partial["symmetry"]["kind"],"none")
        t=gp_Trsf()
        t.SetRotation(gp_Ax1(gp_Pnt(),gp_Dir(0,0,1)),math.pi)
        second=half.Moved(TopLoc_Location(t))
        separate=self.measure(_compound([half,second]))
        self.assertEqual(len(separate["cylinders"]),2)
        self.assertFalse(any(b["full"] for b in separate["cylinders"]))
        fused=self.measure(BRepAlgoAPI_Fuse(half,second).Shape())
        self.assertEqual(len(fused["cylinders"]),1)
        self.assertTrue(fused["cylinders"][0]["full"])

    def test_steps_and_off_axis_bore(self):
        body=BRepAlgoAPI_Fuse(_cyl(10,30),_cyl(15,5,z=30)).Shape()
        f=self.measure(body)
        self.assertIn("stepped",f["hints"])
        self.assertEqual(f["symmetry"]["kind"],"axial")
        self.assertFalse(f["symmetry"]["flip"])
        drilled=BRepAlgoAPI_Cut(body,_cyl(1,37,x=4,z=-1)).Shape()
        self.assertEqual(self.measure(drilled)["symmetry"]["kind"],"none")

    def test_circles_grid_and_line(self):
        six=[(20*math.cos(i*math.pi/3),20*math.sin(i*math.pi/3)) for i in range(6)]
        grid=[(x,y) for x in (-20,20) for y in (-15,0,15)]
        line=[(x,0) for x in (-30,-15,0,15,30)]
        for pts,kind in ((six,"circle"),(grid,"grid"),(line,"line")):
            f=self.measure(_drill(pts))
            self.assertEqual(f["symmetry"]["kind"],"none")
            pattern,=f["patterns"]
            self.assertEqual((pattern["kind"],pattern["count"],pattern["d"]),(kind,len(pts),6))
            self.assertLess(math.dist(pattern["center"],_point(0,0,2.5)),1.e-6)
            self.assertEqual(set(pattern["ids"]),{b["id"] for b in f["cylinders"]
                                                   if b["side"]=="inner"})
            if kind=="circle":
                self.assertAlmostEqual(pattern["pcd"],40.)
                self.assertIn("flange",f["hints"])
        self.assertFalse(self.measure(_drill(six[:-1]))["patterns"])

    def test_plate_principal_frame_and_loose_face(self):
        plate=BRepPrimAPI_MakeBox(80,60,4).Shape()
        far=_cyl(50,500,x=1000)
        face=next(bf.step_xcaf._subshapes(far,TopAbs_FACE))
        with self.assertRaises(ValueError):
            bf.extract(face)
        f=self.measure(_compound([plate,face]))
        self.assertEqual(f["bbox"],self.measure(plate)["bbox"])
        self.assertEqual((f["nsolid"],f["nface"]),(1,6))
        self.assertIn("plate",f["hints"])
        self.assertFalse(f["cylinders"])
        self.assertLess(math.dist(f["com"],_point(40,30,2)),1.e-6)
        self.assertEqual(f["inertia_values"],sorted(f["inertia_values"]))
        x,y,z=f["inertia_axes"]
        self.assertAlmostEqual(bf._dot(bf._cross(x,y),z),1.)
        self.assertAlmostEqual(abs(bf._dot(z,f["planes"][0]["normal"])),1.)

    def test_ball_and_multi_solid(self):
        ball=BRepPrimAPI_MakeSphere(gp_Pnt(3,0,0),1).Shape()
        f=self.measure(ball)
        self.assertEqual(f["symmetry"]["kind"],"sphere")
        self.assertLess(math.dist(f["symmetry"]["center"],_point(3,0,0)),1.e-6)
        balls=[BRepPrimAPI_MakeSphere(gp_Pnt(x,y,0),1).Shape()
               for x,y in ((3,0),(-3,0),(0,3),(0,-3))]
        ring=BRepAlgoAPI_Cut(_cyl(6,4,z=-2),_cyl(5,6,z=-3)).Shape()
        f=self.measure(_compound([ring,*balls]))
        self.assertEqual(f["nsolid"],5)
        self.assertEqual(f["symmetry"]["kind"],"none")
        self.assertIn("bearing_like",f["hints"])
        self.assertAlmostEqual(f["volume"],math.pi*(44+16/3))

    def test_complex_output_bound(self):
        body=_compound([BRepPrimAPI_MakeBox(gp_Pnt(3*i,0,0),1,1,1).Shape()
                        for i in range(50)])
        f=self.measure(body)
        self.assertTrue(f["bbox_fast"] and f["truncated"])
        self.assertEqual(f["nface"],300)
        self.assertLessEqual(len(f["planes"]),128)


if __name__=="__main__":
    unittest.main()
