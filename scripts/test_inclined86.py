"""Synthetic, translated trims, interrupted holes and oblique plane frames."""
from copy import deepcopy
import math
import struct
import unittest

import geometry85 as geom
import inclined86
import verify85
from test_verify85 import entity, plane, operation, inspect, wall


def disk(inner=0, split=False):
    # The untrimmed support has an eccentric, oversized face box.
    support = plane(1, 8, 1, math.pi*(100-inner**2))
    support.update(p=[-1,2,8], box=[-16,-18,8,14,22,8])
    rings = [entity("shaft", 2, [4,2,7], [-6,-8,6,14,12,8], d=20, adj=[1])]
    rings.append(entity("circle", 4, [4,2,8], [-6,-8,8,14,12,8], d=20, adj=[1,2]))
    if split:
        rings[-1]["box"][4]=2.
        rings.append(entity("circle", 5, [4,2,8], [-6,2,8,14,12,8], d=20, adj=[1,2]))
    if inner:
        rings.append(entity("hole", 3, [4,2,6],
                            [4-inner,2-inner,4,4+inner,2+inner,8], d=2*inner, adj=[1]))
        rings.append(entity("circle", 6, [4,2,8],
                            [4-inner,2-inner,8,4+inner,2+inner,8], d=2*inner, adj=[1,3]))
    return dict(box=[-20,-20,0,20,20,8], items=[support, *rings], skipped=0)


def tilted():
    normal = [.8, 0, .6]
    p = [10,15,24]
    face = entity("plane", 1, p, [-2,-5,8,22,35,40], axis=-1, n=normal)
    circle = entity("circle", 2, p, [7,10,20,13,20,28], axis=-1, d=10, adj=[1,3])
    return dict(items=[face,circle], box=[-12,-5,0,22,35,40], skipped=0)


def plan(s, geo):
    return geom.resolve(geom.parse(s), geo)


class Trim86Tests(unittest.TestCase):
    def test_explicit_countersink_keeps_its_mouth_when_pilot_changes(self):
        from test_append85 import plate
        t = "顶面 局部(12,0) D4通孔 锥形沉头D10夹角90度 关于U=0镜像"
        request = geom.parse(t)
        self.assertEqual(request["chamfer"],0)
        for diameter, setback in [(4,3),(5,2.5)]:
            ops = geom.resolve(dict(request,width=diameter),plate())["operations"]
            self.assertEqual(len(ops),2)
            self.assertTrue(all(x["chamfer"]==setback and x["csk90"]==10 for x in ops))
        for bad in (t.replace("90度","82度"), t.replace("夹角90度",""), t+" 倒角C1",
                    t.replace("D10","D4"),t.replace("12,0","4,0"),t.replace("通孔","盲孔深4")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plan(bad,plate())

    def test_countersink_checks_actual_mouth_and_included_angle(self):
        cone = entity("cone",12,[0,0,7],[-4,-4,6,4,4,8],adj=[9,1],
                      area=math.pi*6*math.sqrt(2)*2)
        bore = wall(9,0,6,adj=[2,12])
        rim = entity("circle",13,[0,0,8],[-4,-4,8,4,4,8],d=8,adj=[12,1])
        op = operation(chamfer=2,csk90=8)
        delta = -math.pi*(32+4*(2+2/3))
        _,rec = inspect(op,[bore,cone,rim],delta)
        self.assertAlmostEqual(rec["measurements"][0]["included_angle_deg"],90.)
        for bad in (dict(rim,d=7),dict(rim,adj=[12,2]),dict(rim,p=[1,0,8])):
            with self.assertRaises(ValueError):
                inspect(op,[bore,cone,bad],delta)

    def test_counterbore_pattern_uses_large_diameter_for_clearance(self):
        from test_append85 import plate
        req = "顶面 局部(-12,0) D4通孔 平底沉孔D10深2 直线阵列3个 步距(12,0)"
        ops = plan(req,plate())["operations"]
        self.assertEqual(len(ops),3)
        self.assertEqual([o["p"][0] for o in ops],[13,25,37])
        self.assertEqual((ops[0]["kind"],ops[0]["width"],ops[0]["length"],ops[0]["depth"]),
                         (10,4,10,2))
        for bad in (req.replace("步距(12","步距(10"), req.replace("-12,0","-12,6"),
                    req.replace("D10","D4"), req.replace("深2","深6"), req.replace("深2",""),
                    req.replace("通孔","盲孔深3"), req+"孔口倒角C0.5"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plan(bad,plate())

    def test_counterbore_on_annular_face(self):
        req = "顶面 以D6孔为中心 PCD13 均布4个D2通孔 沉孔D4深1"
        ops = plan(req,disk(3))["operations"]
        self.assertEqual(len(ops),4)
        self.assertAlmostEqual(ops[0]["p"][0],10.5)
        for bad in (req.replace("13","10"),req.replace("13","16")):
            with self.assertRaises(ValueError):
                plan(bad,disk(3))

    def test_counterbore_shoulder_must_be_linked_at_specified_depth(self):
        op = operation(10,width=4,length=8,depth=2,through=1)
        shelf = plane(3,6,1,12*math.pi)
        outer = entity("hole",4,[0,0,7],[-4,-4,6,4,4,8],d=8,adj=[1,3])
        inner = wall(5,0,6,adj=[2,3])
        parts = [outer,inner,shelf]
        delta = -56*math.pi
        refs, rec = inspect(op,parts,delta)
        self.assertEqual(refs,[inner])
        self.assertEqual(rec["measurements"][0]["counterbore_depth_mm"],2)
        for bad in ([outer,inner], [outer,dict(inner,adj=[2]),shelf],
                    [outer,dict(inner,p=[.1,0,3]),shelf], [outer,inner,dict(shelf,area=1)],
                    [dict(outer,d=7),inner,shelf], [outer,wall(5,1,6,adj=[2,3]),shelf]):
            with self.assertRaises(ValueError):
                inspect(op,bad,delta)
        with self.assertRaises(ValueError):
            inspect(dict(op,depth=3), parts, delta)
        with self.assertRaises(ValueError):
            inspect(op,parts,delta-5)

    def test_annular_groove_uses_measured_axis_and_keeps_both_lands(self):
        geo = disk(3, split=True)
        text = "顶面 以D6孔为中心 环槽外径16内径10深1"
        op = plan(text, geo)["operations"][0]
        self.assertEqual((op["kind"],op["width"],op["length"],op["depth"]), (8,16,10,1))
        self.assertEqual(op["p"],[4,2,8])
        for bad in ("顶面 环槽外径16内径10深1", text.replace("16","20"),text.replace("10","6"),
                    text.replace("16","8"), text.replace("深1","贯通"),text+" 偏心2"):
            with self.assertRaises(ValueError):
                plan(bad,geo)
        geo["items"].append(entity("circle",8,[11,2,8],[10,1,8,12,3,8],d=2,adj=[1,9]))
        with self.assertRaises(ValueError):
            plan(text,geo)

    def test_annular_readback_requires_two_walls_and_floor(self):
        op = operation(8,width=14,length=10,depth=2)
        area = math.pi*(7**2-5**2)
        floor = plane(3,6,1,area)
        outer = entity("hole",4,[0,0,7],[-7,-7,6,7,7,8],d=14,adj=[1,3])
        inner = entity("shaft",5,[0,0,7],[-5,-5,6,5,5,8],d=10,adj=[1,3])
        _,rec = inspect(op,[outer,inner,floor],-2*area)
        self.assertEqual(rec["measurements"][0]["depth_mm"],2)
        for bad in ([outer,floor],[outer,dict(inner,p=[.1,0,7]),floor],
                    [outer,inner,dict(floor,area=area*.95)],[outer,dict(inner,adj=[1]),floor]):
            with self.assertRaises(ValueError):
                inspect(op,bad,-2*area)

    def test_straight_round_selection(self):
        from test_append85 import plate
        op = plan("顶面 局部(1,10) 直边圆角R1.5",plate())["operations"][0]
        self.assertEqual((op["kind"],op["width"],op["chamfer"]), (9,1.5,0))
        self.assertEqual(len(plan("顶面 全部4条直边圆角R1",plate())["operations"]),4)
        for text in ("顶面 全部4条直边圆角R8", "顶面 全部4条直边圆角R1 倒角C1",
                     "顶面 直边圆角R0", "顶面 圆角R1", "顶面 全部3条直边圆角R1"):
            with self.assertRaises(ValueError):
                plan(text,plate())

    def test_straight_round_readback(self):
        op = operation(9,p=[0,15,8],width=1,length=40,depth=0)
        blend = entity("shaft",21,[0,14,7],[-20,14,7,20,15,8],axis=0,d=2,
                       adj=[1,3],area=20*math.pi)
        blend["complete"]=False
        side = entity("plane",3,[0,15,4],[-20,15,0,20,15,7],axis=1,sign=1)
        entry = entity("line",22,[0,14,8],[-20,14,8,20,14,8],axis=0,adj=[1,21])
        down = entity("line",23,[0,15,7],[-20,15,7,20,15,7],axis=0,adj=[3,21])
        parts = [blend,side,entry,down]
        delta = -40*(1-math.pi/4)
        _,rec = inspect(op,parts,delta)
        self.assertEqual(rec["measurements"][0]["radius_mm"],1)
        for bad,vol in [(parts[:-1],delta),(parts,2*delta),
                        ([dict(blend,d=3),*parts[1:]],delta)]:
            with self.assertRaises(ValueError):
                inspect(op,bad,vol)

    def test_pad_disk_local_origin_and_binding(self):
        geo = disk()
        old = deepcopy(geo)
        out = plan("顶面 局部(0,0) 长圆槽长16宽5深1", geo)
        self.assertEqual(out["operations"][0]["p"], [4,2,8])
        self.assertEqual(out["face"],old["items"][0])
        self.assertEqual(geo, old)

    def test_annular_trim_preserves_inner_and_outer_boundaries(self):
        for split in (False, True):
            geo = disk(5, split)
            ops = plan("顶面 局部(7,0) D3通孔 关于U=0镜像",geo)["operations"]
            self.assertEqual([o["p"] for o in ops], [[11,2,8],[-3,2,8]])
            for pos in ("6,0", "6,6", "7,7"):
                with self.assertRaises(ValueError):
                    plan(f"顶面 局部({pos}) D4通孔", geo)

    def test_skip_uncertain_trims(self):
        for change in ("area", "missing", "half"):
            geo = disk(4)
            if change == "area":
                geo["items"][0]["area"] += 4
            elif change == "missing":
                geo["skipped"] = 1
            else:
                geo["items"][-1]["box"][4] = 2
            with self.assertRaises(ValueError):
                plan("顶面 局部(7,0) D2通孔",geo)

    def test_joint_drill_chamfer(self):
        cone = entity("cone", 12, [0,0,7.75], [-2.5,-2.5,7.5,2.5,2.5,8],
                      adj=[9,1],area=math.pi*4.5*math.sqrt(.5))
        hole = wall(9,0,7.5,adj=[2,12])
        delta = -math.pi*(32+.25*(2+.5/3))
        op = operation(chamfer=.5)
        _,rec = inspect(op,[hole,cone],delta)
        self.assertEqual(rec["measurements"][0]["chamfer_mm"],.5)
        with self.assertRaises(ValueError):
            inspect(op,[hole],delta)

    def test_interrupted_bore_reports_position(self):
        op = operation(p=[4,0,8])
        with self.assertRaisesRegex(ValueError, r"通孔 \(4,0,8\).*出口"):
            inspect(op,[dict(wall(9,0,8,x=4),complete=False)],-32*math.pi)


class Inclined86Tests(unittest.TestCase):
    base = "斜面朝+X 以D10圆边为中心 U沿+Y "

    def test_oblique_frame_does_not_reuse_sdk_ids(self):
        geo = tilted()
        out = plan(self.base+"局部(10,5) D3盲孔深2", geo)
        self.assertEqual(out["operations"][0]["p"], [7,25,28])
        self.assertEqual(out["frame"]["normal"], [.8,0,.6])
        self.assertEqual(out["frame"]["v"], [-.6,0,.8])
        cmd = inclined86.reply_inclined("a"*40,out)
        self.assertEqual(len(cmd), 44+18*8)
        self.assertEqual(struct.unpack_from("<3d", cmd, 44), (1,-1,1))
        for item in geo["items"]:
            item["ids"] = [10+x for x in item["ids"]]
            item["adj"] = [10+x for x in item["adj"]]
        out2 = plan("斜面 法向(4,0,3) 基点(10,15,24) U沿Y 局部(10,5) D3孔深2",geo)
        self.assertEqual(cmd, inclined86.reply_inclined("a"*40,out2))
        out2["operations"][0]["u"]=[1,0,0]
        with self.assertRaises(ValueError):
            inclined86.reply_inclined("a"*40,out2)

    def test_mirror_and_unknown_requests(self):
        req = self.base+"局部(12,0) 圆凸台D4高3 关于U=0镜像"
        self.assertEqual([o["p"] for o in plan(req,tilted())["operations"]], [[10,27,24],[10,3,24]])
        for text in (req.replace("+X","-X"),req.replace("D10","D9"),req.replace("12,0","40,0"),
                     req.replace("12,0","18.5,0"), req.replace("12,0","6.5,0"),
                     self.base+"局部(1,0) D4盲孔深2 关于U=0镜像",self.base+"局部(8,0) D4通孔",
                     self.base+"局部(8,0) 矩形槽长8宽4深2",self.base+"D4盲孔深2"):
            with self.assertRaises(ValueError):
                plan(text,tilted())
        geo=tilted()
        geo["items"].append(deepcopy(geo["items"][0]))
        with self.assertRaises(ValueError):
            plan(req,geo)

    def test_oblique_readback_uses_both_rims_and_wall(self):
        for kind in (1,2):
            geo=tilted()
            action="D4盲孔深5" if kind==1 else "圆凸台D4高5"
            op=plan(self.base+"局部(10,0) "+action,geo)["operations"][0]
            n=op["normal"]
            p=op["p"]
            end=inclined86._step(p,n,5 if kind==2 else -5)
            b=geo["box"]
            geo["items"].extend([
                entity("plane",4,end,b,axis=-1,n=n),
                entity("hole" if kind==1 else "shaft",5,p,b,d=4,axis=-1,n=n,area=20*math.pi),
                entity("circle",6,p,b,d=4,axis=-1,adj=[1,5]),
                entity("circle",7,end,b,d=4,axis=-1,adj=[4,5])])
            _,m,v=inclined86.verify_round(op,geo,list(b))
            self.assertEqual(m["depth_mm"],5)
            self.assertAlmostEqual(v,20*math.pi)
            geo["items"][-1]["adj"]=[1,5]
            with self.assertRaises(ValueError):
                inclined86.verify_round(op,geo,list(b))


if __name__ == "__main__":
    unittest.main()
