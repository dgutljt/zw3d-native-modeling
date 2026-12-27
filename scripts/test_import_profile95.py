"""Offline reconstruction, workplane precision and edits. No STEP engine or CAD."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import math
from unittest import TestCase
from unittest.mock import patch

import compact_model
import design
from import_profile95 import design as phrase
import quick
import spatial


def board(**overrides):
    data = dict(origin=[0,0,0],normal=[0,0,1],u=[1,0,0],v=[0,1,0],thickness=12,
                outer=[[0,-16],[100,-16,116,0],[100,16],[0,16,-16,0]],
                holes=[dict(center=[0,0],d=14),dict(center=[100,0],d=14)],
                windows=[[[34,-5],[66,-5,71,0],[66,5],[34,5,29,0]]])
    data.update(overrides)
    return data


def world(o,u,v,n,x,y,z):
    return [p+a*x+b*y+c*z for p,a,b,c in zip(o,u,v,n)]


class ProfileImportTests(TestCase):
    def setUp(self):
        for target in ("native.build","native.execute","native.resolve_tools"):
            self.enterContext(patch(target,side_effect=AssertionError("offline")))

    def test_both_closing_arcs_and_independent_edits(self):
        data = board(name="另件;通孔(7,9)D3",loose_edges=2)
        old = deepcopy(data)
        text = phrase(data,recognize_slots=False)
        self.assertEqual(data,old)
        self.assertEqual(text,"零件轮廓板;轮廓厚12(0,-16)(100,-16)弧经(116,0)至(100,16)(0,16)弧经(-16,0)闭合;"
                              "通孔(0,0)D14;通孔(100,0)D14;开窗(34,-5)(66,-5)弧经(71,0)至(66,5)(34,5)弧经(29,0)闭合")
        specs,doc = compact_model._compile(text)
        base,_,_,cut = specs[0]["operations"]
        self.assertEqual((base["points"],cut["points"]),(data["outer"],data["windows"][0]))
        update = "孔1直径改为12，孔1右移1，板厚改为16"
        doc,_,spec,_,_ = design.revise(doc,update)
        base,a,b,cut = spec["operations"]
        self.assertEqual((base["length"],a["d"],a["centers"],b["d"]),(16,12,[[1,0]],14))
        self.assertEqual((cut["length"],cut["profile_cut"]),(18,"window"))
        doc,_,spec,_,_ = design.revise(doc,"窗1右移2")
        self.assertEqual(spec["operations"][3]["points"][-1],[36,5,31,0])
        _,_,spec,_,_ = design.revise(doc,"窗1经点2右移1")
        self.assertEqual(spec["operations"][3]["points"][1],[68,-5,74,0])
        with redirect_stdout(StringIO()) as log:
            self.assertEqual(quick.main(["--do",text,"--then",update,"--then","窗1右移2","--final-only"]),0)
        self.assertIn("窗1",log.getvalue())

    def test_high_precision_inclined_origin_and_axes_preserve_world_coordinates(self):
        n = [i/math.sqrt(14) for i in (1,2,3)]
        u = [i/math.sqrt(182) for i in (13,-2,-3)]
        v = [i/math.sqrt(13) for i in (0,3,-2)]
        o = [k*41.123456789123 for k in n]
        with self.assertRaises(ValueError):
            spatial.frame(dict(origin=o,normal=[round(k,6) for k in n],x_axis=[round(k,6) for k in u]))
        record = board(origin=o,u=u,v=v,normal=n)
        text = phrase(record)
        self.assertIn("平面原点",text)
        base,a,_,cut = compact_model.compile_text(text)[0]["operations"]
        for op,lift in ((base,0),(a,-1),(cut,-1)):
            po,pu,pn = spatial.frame(op)
            pv = [pn[1]*pu[2]-pn[2]*pu[1],pn[2]*pu[0]-pn[0]*pu[2],pn[0]*pu[1]-pn[1]*pu[0]]
            for x,y,*_ in op.get("points",op.get("centers")):
                for z in (0,op["length"]):
                    self.assertLess(math.dist(world(o,u,v,n,x,y,z+lift),world(po,pu,pv,pn,x,y,z)),3e-10)
        self.assertNotIn("e-",text)

    def test_grid_stays_independent_and_numbered(self):
        holes = [dict(center=[14+i*20,14+j*20],d=6) for j in range(6) for i in range(8)]
        data = board(outer=[[0,0],[168,0],[168,128],[0,128]],holes=holes,windows=[])
        text = phrase(data)
        self.assertEqual(text.count("通孔"),48)
        _,doc = compact_model._compile(text)
        _,_,spec,_,_ = design.revise(doc,"孔25右移2，孔25直径改为8")
        for i,op in enumerate(spec["operations"][1:],1):
            self.assertEqual(op["centers"][0],[16,74] if i==25 else holes[i-1]["center"])
            self.assertEqual(op["d"],8 if i==25 else 6)

    def test_invalid_frames_precision_and_unsupported_features(self):
        for case in (dict(v=[0,-1,0]),dict(u=[0,0,1]),dict(origin=[0,float("nan"),0]),
                     dict(normal=[0,0,False]),dict(thickness=1.0001),dict(thickness=0),
                     dict(holes=[dict(center=[0,0],d=2.0001)]),dict(holes=[dict(center=[0,0],d=2,depth=1)]),
                     dict(holes=[dict(center=[100,0.0000001],d=1)]),dict(holes=[dict(center=[0,0],d="6")]),
                     dict(holes=[dict(center=[0,0],d=6)]*65),dict(pockets=[1]),
                     dict(outer=[[0,0],[1,1,2],[1,0]]),dict(outer=[[0,0],[1,0],[0,1],[0,0]]),
                     dict(outer=[[0,0],[1,0]]),dict(outer=[[0,0]]*129),dict(windows=[[[1,0],[2,0],[1,1]]])):
            with self.subTest(case=list(case)), self.assertRaises(ValueError):
                phrase(board(**case))
        with self.assertRaises(ValueError):
            phrase({"origin":[0,0,0]})
        large = [[i+0.123456,0.123456,0.234567,2.987654] for i in range(128)]
        with self.assertRaisesRegex(ValueError,"4096"):
            phrase(board(outer=large))
