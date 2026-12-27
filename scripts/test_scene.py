"""Offline checks for the V4 assembly, drive and movie adapters."""
import json
import unittest
from pathlib import Path
from copy import deepcopy
from unittest import skipUnless
from importlib.util import find_spec

import assembly,assemble
import explode,movie,studio,seats


class SceneTests(unittest.TestCase):
    def setUp(self):
        self.drive=json.loads((Path(__file__).parent.parent/'assets/movie.json').read_text("utf-8"))
        self.spec=dict(root='A.Z3ASM',pack='pack')
        self.parts=[dict(id=f"-2/55/{i}",file="Bearing.Z3PRT" if i!=1 else "Box.Z3PRT",
                   matrix=assemble._placement({"xyz_mm":[0,0,x]}),
                   bounds=[[-10,10],[-10,10],b])
                    for i,(x,b) in enumerate([(-8,[-8,-4]),(-10,[-10,10]),(4,[4,8])])]

    def test_auto_explosion(self):
        p=explode.plan(dict(self.spec,axis="Z",gap_mm=5))
        moves=explode.movements(self.parts,p)
        poses,_=explode.arrange(self.parts,moves)
        self.assertEqual([m[11] for m in poses[2]],[-19,-10,15])
        self.assertEqual(poses[-1],poses[0])
        rows=[["stage",str(i),str(j),*map(str,m)] for i,frame in enumerate(poses) for j,m in enumerate(frame)]
        self.assertEqual(explode.audit(rows,poses)[1:],(0,0))
        for bad in [rows[:-1],rows[::-1],rows+rows[:1]]:
            with self.assertRaises(ValueError):explode.audit(bad,poses)
        rows[-1][-1]="4.001"
        with self.assertRaises(ValueError):explode.audit(rows,poses)

    def test_reuse_and_manual(self):
        steps=[dict(members=['Bearing.Z3PRT'],label='pair',offset_mm=[4,0,0]),
               dict(members=['-2/55/0'],label='single',offset_mm=[0,2,0])]
        p=explode.plan(dict(self.spec,steps=steps))
        moves=explode.movements(self.parts,p)
        frames,_=explode.arrange(self.parts,moves)
        self.assertEqual(frames[2][0][3::4],[4,2,-8])
        self.assertEqual(frames[2][2][3::4],[4,0,4])
        steps[1]['members'].append('Bearing.Z3PRT')
        with self.assertRaises(ValueError):explode.movements(self.parts,p)
        steps[1]['members']=['Missing']
        with self.assertRaises(ValueError):explode.movements(self.parts,p)

    def test_bad_video(self):
        for change in [dict(axis="Y",video=dict(switch_side=True)),dict(snapshot="A.Z3ASM"),
                       dict(gap_mm=0),dict(axis=""),dict(axis="Z",steps=[]),
                       dict(video=dict(eye=[0,1,0])),dict(video=dict(fps=True)),dict(video=dict(width=0))]:
            with self.assertRaises(ValueError):explode.plan(dict(self.spec,**change))

    def test_gear_aliasing(self):
        for n in (24,36,48,49,128):
            p=movie.plan(dict(self.drive,steps=n,turns=1))
            self.assertGreater(p["steps"],48)
            self.assertEqual(p["steps"]%n,0)
            self.assertEqual(p["requested_steps"],n)
            self.assertEqual(p["duration_s"],.5)
        self.assertEqual(movie.plan(self.drive)["steps"],150)

    def test_tree_omissions(self):
        m=assemble._placement({})
        part=("A.Z3PRT",[],m)
        sub=("Sub.Z3ASM",[],m)
        t=dict(local={("Root.Z3ASM","3"):sub,("Root.Z3ASM","5"):sub,("Sub.Z3ASM","4"):part},
               world={("-2/55/3",):sub,("-2/55/5",):sub,("-2/55/3/55/4",):part,("-2/55/5/55/4",):part})
        assembly.verify_tree(t,"Root.Z3ASM",[["recursive","4"]])
        t["world"].popitem()
        for n in (3,4):
            with self.assertRaises(ValueError):assembly.verify_tree(t,"Root.Z3ASM",[["recursive",str(n)]])

    def test_bearing_fit(self):
        h=dict(shaft_count=1,nominal=dict(openings={
            "Seat1_front":dict(diameter_mm=62,bounds_mm=[1,2,-18,63,64,10]),
            "Seat1_rear":dict(diameter_mm=62,bounds_mm=[1,2,150,63,64,178])}))
        a=dict(model="6206",envelope_mm=[30,62,16],
               nominal=dict(variables_mm=dict(sBore=30,sOD=62,sWidth=16)))
        def run():
            return seats.layout("Main.Z3ASM",("Case.Z3PRT",h),[("R.Z3PRT",a)])["assemblies"][0]["components"]
        self.assertEqual([r["xyz_mm"] for r in run()[1:]],[[32,33,-18],[32,33,162]])
        h["nominal"]["openings"]["Seat1_rear"]["diameter_mm"]=63
        with self.assertRaises(ValueError):run()

    @skipUnless(find_spec("numpy"),"Optional video library not installed")
    def test_orbit(self):
        p=explode.plan(self.spec)
        frames,_=explode.arrange(self.parts,explode.movements(self.parts,p))
        timeline=list(studio.angles(frames,7,25,1,13))
        self.assertEqual(len(timeline),1+7*4+25+24)
        self.assertEqual(sum(r[-1] for r in timeline),24)
        self.assertEqual(timeline[-1][-2],0)
        self.assertEqual(timeline[-1][2].tolist(),frames[0])


if __name__=='__main__':
    unittest.main()
