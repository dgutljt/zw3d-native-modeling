"""Offline frame, profile and edge-pick encoding tests."""
import json
import math
import unittest

import features
import spatial


def lower(op):
    rows=[]
    spatial.expand(op,lambda *step:rows.append(step))
    return rows[0]


class SpatialTests(unittest.TestCase):
    def setUp(self):
        self.base=dict(origin=[0,15,8],x_axis=[2,0,0],normal=[0,-2,0],length=6)
        self.rib=dict(self.base,kind="plane_extrude",points=[[0,0],[40,0],[0,35]])
        self.holes=dict(self.base,kind="plane_holes",centers=[[5,4],[19,4]],d=6)

    def test_rib_and_side_holes(self):
        k,a,cut,pts=lower(self.rib)
        self.assertEqual((k,a,cut),(9,[0,15,8,0,-1,0,6,0],False))
        self.assertEqual(pts,[[1,0,0,0],[0,0],[40,0],[0,35]])
        k,a,cut,pts=lower(self.holes)
        self.assertEqual((k,a,cut),(10,[0,15,8,0,-1,0,6,3],True))
        self.assertEqual(pts[1:],self.holes["centers"])

    def test_sloped_arc_cut(self):
        op=dict(self.rib,normal=[0,-3,4],x_axis=[2,0,0],cut=True,
                points=[[0,0],[20,0,25,10],[20,20],[0,20],[0,0]])
        k,a,cut,pts=lower(op)
        self.assertEqual(a[3:6],[0,-.6,.8])
        self.assertAlmostEqual(math.hypot(*a[3:6]),1)
        self.assertTrue(cut)
        self.assertEqual(pts[1:],op["points"][:-1])

    def test_model_space_pick_and_header(self):
        op=dict(kind="edge_fillet",at=[[10,2,4],[11,2,5]],size=1.25)
        kind,args,cut,points=lower(op)
        self.assertEqual((kind,args,cut,points),(11,[1.25],True,[[10,2,4,0],[11,2,5,0]]))
        step=dict(kind=kind,args=args,cut=cut,points=points,variable="")
        info=dict(steps=[step],trial_mm={},name="Edge",material="Steel")
        header=features.header(info,json.dumps)
        self.assertIn("{10,2,4,0,1}",header)
        self.assertEqual(lower(dict(op,kind="edge_chamfer",at=[2,7,1],cut=False)),
                         (12,[1.25],False,[[2,7,1,0]]))

    def test_parallel_sides_with_explicit_count(self):
        spec=dict(kind="parallel",axis=[0,0,-3],length=14,count=4)
        edge=dict(kind="edge_fillet",size=10,select=spec)
        self.assertEqual(lower(edge),(11,[10,1,0,0,-1,14,4],True,[]))
        spec.update(axis=[0,0,3],length=17)
        job=features.plan(dict(name="Base",material="Q355B",operations=[
            dict(kind="box",min=[0,-55,0],size=[150,110,17]),edge]))
        self.assertIn("{11,1,{10,1,0,0,1,17,4},0,0,",features.header(job,json.dumps))

    def test_rim_tracks_changed_frame_and_bore(self):
        for angle,d in ((20,36),(25,36),(25,40),(90,28)):
            a=math.radians(angle)
            axis=[math.cos(a),0,math.sin(a)]
            center=[10+20*axis[0],2,45+20*axis[2]]
            spec=dict(kind="rim",center=center,axis=axis,d=d)
            kind,args,cut,pts=lower(dict(kind="edge_chamfer",size=1.2,select=spec))
            self.assertEqual((kind,args[:2],args[5:],cut),(12,[1.2,2],[d,1],True))
            self.assertEqual(len(pts),8)
            for i,p in enumerate(pts):
                self.assertAlmostEqual(math.dist(center,p[:3]),d/2)
                self.assertAlmostEqual(sum((u-v)*w for u,v,w in zip(p,center,axis)),0)
                self.assertAlmostEqual(math.dist(p,pts[(i+4)%8]),d)

    def test_selector_must_be_unambiguous(self):
        sel=dict(kind="parallel",length=14,axis=[0,0,1],count=4)
        rim=dict(kind="rim",center=[1,2,3],axis=[0,0,1],d=12)
        edge=dict(kind="edge_fillet",size=1.2)
        bad=[None,{},dict(sel,kind="curve"),dict(sel,count=True),dict(sel,count=0),
             dict(sel,count=129),dict(sel,length=-3),dict(sel,axis=[0,0,0]),
             dict(rim,d=0),dict(rim,d=float("inf")),dict(rim,count=1),
             dict(rim,center=[0,1]),dict(rim,axis=[0,0,0])]
        for op in [edge,dict(edge,at=[1,2,3],select=sel),*(dict(edge,select=x) for x in bad)]:
            with self.subTest(op=op),self.assertRaises(ValueError):
                lower(op)

    def test_ambiguous_or_invalid(self):
        edge=dict(kind="edge_chamfer",size=2,at=[[1,2,3],[1,2,3]])
        for op in (dict(self.rib,normal=[0,0,0]),dict(self.rib,x_axis=[0,-1,1]),
                   dict(self.rib,normal=[0,0,float("nan")]),dict(self.rib,length=-3),
                   dict(self.holes,cut=False),dict(self.holes,d=17),edge,
                   dict(edge,at=[]),dict(edge,at=[1,2]),dict(edge,at=[1,2,3],size=True)):
            with self.subTest(op=op),self.assertRaises(ValueError):
                lower(op)


if __name__=="__main__":
    unittest.main()
