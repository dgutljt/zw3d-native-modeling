"""Offline V5A tests. No compiler, network, CAD or project files."""
from copy import deepcopy
import json
import math
from pathlib import Path
import unittest

import edit
import gear
import linkage
import step_probe
import turned


class LinkageTests(unittest.TestCase):
    def setUp(self):
        self.spec=json.loads((Path(__file__).parent.parent/"assets/linkage.json").read_text("utf-8"))

    def test_axle_and_bores(self):
        r=linkage.plan(self.spec)
        self.assertEqual(r["affected"],["shaft","pinion","wheel"])
        self.assertEqual(r["diff"]["/shaft/segments/0/od_mm"],{"before":20,"after":22})
        self.assertEqual(r["changed_values"]["length_mm"],{"before":42,"after":44})
        self.assertAlmostEqual(r["base"]["values"]["center_mm"],84/math.cos(math.radians(15)))
        for phase in ("base","updated"):
            jobs=r[phase]["inputs"]
            shaft=turned.plan(jobs["shaft"])
            for k in ("pinion","wheel"):gear.plan(jobs[k])
            self.assertEqual(jobs["pinion"]["bore_mm"],shaft["diameter_mm"])
            self.assertEqual(shaft["length_mm"],jobs["pinion"]["width_mm"]+24)

    def test_affected_subset_and_no_change(self):
        r=linkage.plan(dict(self.spec,changes={"shaft_mm":24}))
        self.assertEqual(r["affected"],["shaft","pinion"])
        r=linkage.plan(dict(self.spec,changes={}))
        self.assertEqual(r["base"],r["updated"])
        self.assertEqual(r["diff"],{})
        self.assertEqual(r["affected"],[])

    def test_blocked_formulas(self):
        for expr in ("__import__('os')","width_mm.real","open('a')","args[0]","[1,2]","True",
                     "1e999","1/0","2**100000000","missing","sqrt(-1)","(lambda: 0)()",
                     "(-1)**0.5","min(*[1,2])","round(1,5000)","3 if 1 else 2"):
            with self.subTest(expr=expr),self.assertRaises(ValueError):
                linkage.plan({"parameters":{"width_mm":2},"formulas":{"out":expr}})

    def test_bad_jobs_and_inputs(self):
        for update in ({"changes":{"x":1}},{"changes":{"length_mm":42}},
                       {"changes":{"shaft_mm":50}},{"changes":{"shaft_mm":False}},
                       {"formulas":{"left":"right+2","right":"left+1"}},
                       {"models":{"../outside":{"mode":"turn","input":{}}}},
                       {"models":{"safe":{"mode":"turn & bad","input":{}}}},
                       {"models":{"unsafe":{"mode":"turn","input":{"x":"=missing"}}}}):
            with self.subTest(update=update),self.assertRaises(ValueError):
                linkage.plan(dict(self.spec,**update))

    def test_edit_sample(self):
        rows=[["material","before","40Cr"],["var","before","d","5","1","2","3","1","5"],
              ["feature","before","0","sketch","0"],
              ["shape","before","0","1900","-10","-10","0","10","10","8"]]
        out=edit._sample(rows,"before")
        self.assertEqual(out["span_mm"],[20,20,8])
        self.assertEqual(out["variables"]["d"]["editable_mm"],True)
        for i in (1,2,3):
            bad=deepcopy(rows)
            bad[i][-1 if i==2 else 3]="1" if i==2 else "nan"
            with self.assertRaises(ValueError):edit._sample(bad,"before")

    def test_step_turn(self):
        # Minimal edge topology for a cylinder, just the fields the recognizer uses.
        step=b"""ISO-10303-21;
        #1=(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.));
        #2=MANIFOLD_SOLID_BREP('',#3);
        #3=CLOSED_SHELL('',(#4,#5,#6));
        #4=ADVANCED_FACE('',(#7),#8,.T.);
        #5=ADVANCED_FACE('',(#7),#9,.T.);
        #6=ADVANCED_FACE('',(#7),#10,.F.);
        #7=FACE_OUTER_BOUND('',#11,.T.);
        #8=CYLINDRICAL_SURFACE('',#12,5.);
        #9=PLANE('',#12);
        #10=PLANE('',#13);
        #11=EDGE_LOOP('',(#14,#15));
        #12=AXIS2_PLACEMENT_3D('',#16,#17,#18);
        #13=AXIS2_PLACEMENT_3D('',#19,#17,#18);
        #14=ORIENTED_EDGE('',*,*,#20,.T.);
        #15=ORIENTED_EDGE('',*,*,#21,.T.);
        #16=CARTESIAN_POINT('',(0.,0.,3.));
        #17=DIRECTION('',(0.,0.,1.));
        #18=DIRECTION('',(1.,0.,0.));
        #19=CARTESIAN_POINT('',(0.,0.,23.));
        #20=EDGE_CURVE('',#26,#26,#22,.T.);
        #21=EDGE_CURVE('',#27,#27,#23,.T.);
        #22=CIRCLE('',#12,5.);
        #23=CIRCLE('',#13,5.);
        END-ISO-10303-21;"""
        out=step_probe.probe(step)
        self.assertEqual(out["turn"]["segments"],[{"od_mm":10,"length_mm":20}])
        self.assertAlmostEqual(out["expected_volume_mm3"],500*math.pi)
        self.assertEqual(out["origin_mm"],[0,0,3])
        for orig,new in ((b".MILLI.",b".CENTI."),(b"#27,#27",b"#27,#26"),
                         (b"CYLINDRICAL_SURFACE",b"CONICAL_SURFACE"),(b"0.,0.,23.",b"1.,0.,23.")):
            with self.assertRaises(ValueError):step_probe.probe(step.replace(orig,new))


if __name__=="__main__":
    unittest.main()
