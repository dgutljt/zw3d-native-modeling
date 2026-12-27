"""Different synthetic gear and diagram fragments. No existing design or CAD required."""
import math as M
import unittest
from importlib.util import find_spec


_HAS_PDF = find_spec("pymupdf") is not None or find_spec("fitz") is not None
if _HAS_PDF:
    from drawing_views import lookup,ring_pairs
    from from_drawing import edit,brief
    from wheel_math import solve


def fixture():
    z,m,k=60,4,8
    beta,a=map(M.radians,[18,20])
    at=M.atan(M.tan(a)/M.cos(beta))
    d=z*m/M.cos(beta)
    thickness=M.pi*m/2-.08
    span=M.cos(a)*(thickness+m*((k-1)*M.pi+z*(M.tan(at)-at)))
    return dict(teeth=z,mn=m,alpha=20,beta=18,span_count=k,hand="左旋",ha=1,shift=0,
        pitch=d,pitch_ref=d,lead=M.pi*d/M.tan(beta),base=d*M.cos(at),root=d-2.5*m,
        outside=d+2*m,clearance=.25,span_range=[span-.01,span+.01],
        sn_range=[thickness-.015,thickness+.015],phase=0,offset=22.5,tap_count=8,pin_count=8,
        pcd=160,width=46,land=8,land_c=1.5,register=100,through=106,tap_d=8,minor=6.8,
        thread_pitch=1.25,thread_depth=15,drill=19,pin_depth=14,pin_c=.25,pin_d=12)


@unittest.skipUnless(_HAS_PDF, "PDF drawing tests require PyMuPDF")
class Inference(unittest.TestCase):
    def test_two_changes(self):
        p=fixture()
        a,_=edit(p,"轮","齿宽从46改为48，止口深度加2，孔组不变")
        b,keys=edit(a,"轮","首螺孔角加4度，孔圈直径加6，销孔跟随，中面齿中心跟随")
        r=solve(b,1.2,120)
        self.assertEqual((r["seat_length"],r["relief_length"],r["pcd_radius"]),(8.5,38,83))
        self.assertEqual((r["pin_deg"],r["mid_deg"]),(26.5,4))
        self.assertLess(r["face_deg"],4)
        self.assertAlmostEqual(r["sn"],M.pi*2-.08)
        self.assertNotIn("齿厚",brief(b,r,None,keys))
        self.assertEqual(p["width"],46)

    def test_conflicts(self):
        p=fixture()
        for t in ["齿宽从44改为48","齿宽改为48度","孔圈直径加2，孔组不变","首孔角加1，销孔不动"]:
            with self.subTest(t=t),self.assertRaises(ValueError):edit(p,"轮",t)
        for patch in [dict(pitch=260),dict(offset=0),dict(width=18),dict(pcd=110),dict(sn_range=[4,5])]:
            with self.subTest(patch=patch),self.assertRaises(ValueError):solve({**p,**patch},1.2,120)

    def test_find(self):
        data=dict(tables=[dict(rows=[dict(ids=["x","y"],text="20°",name="法向压力角")])],
                  records=[dict(id="a",text="Ø15")])
        self.assertIn("20°",lookup(data,"压力角")["items"][0][1])
        self.assertEqual(lookup(data,"y")["hits"],1)
        self.assertEqual(lookup(data,"Ø15")["hits"],1)

    def test_shared_circle(self):
        g=dict(kind="bolt_circle",page=1,center_pt=[48,84],count=8,pitch_radius_pt=30,
               radius_pt=2,phase_deg=39,ids=["a"])
        h=dict(g,radius_pt=3.5,phase_deg=9,ids=["b"])
        items=list(ring_pairs({"groups":[g,h,dict(h,page=2),dict(h,count=7)]}))
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]['offset_mod_step_deg'],15)


if __name__=="__main__":unittest.main()
