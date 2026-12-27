"""Small analytic solids for offline acceptance and V8.4 continuation tests."""
import math
import unittest

import select84
from verify85 import verify


BOX = [-20,-15,0,20,15,8]


def entity(kind, ident, p, box, *, d=0, axis=2, sign=0, area=0, adj=(), n=None):
    return dict(kind=kind, ids=[ident], p=p, box=box, sign=sign, axis=axis,
                d=d, area=area, complete=kind in ("hole","shaft"),
                adj=list(adj), n=n or [0,0,sign])


def plane(ident, z, sign, area=1200):
    return entity("plane", ident, [0,0,z], [-20,-15,z,20,15,z], sign=sign, area=area)


def wall(ident, lo, hi, *, x=0, adj=(1,2), kind="hole"):
    return entity(kind, ident, [x,0,(lo+hi)/2], [x-2,-2,lo,x+2,2,hi], d=4,
                  area=4*math.pi*(hi-lo), adj=adj)


def operation(kind=1, **kw):
    op = dict(kind=kind, p=[0,0,8], axis=2, sign=1, width=4, length=0,
              depth=10, angle=0, through=int(kind==1), chamfer=0)
    op.update(kw)
    return op


def rows(delta, box=BOX):
    data = [["append85","0","102"]]
    for phase, vol, extent in (("before",9600,BOX), ("after",9600+delta,box)):
        data += [["material",phase,"steel"], ["edit_root",phase,"plate"],
                 ["feature",phase,"0","FtAllExt","0"],
                 ["shape",phase,"0",str(vol),*map(str,extent)]]
    return data + [["feature","after","1","FtHole","0"]]


def inspect(op, items, delta, prior=(), box=BOX, log=None):
    old = dict(box=BOX, items=[plane(1,8,1),plane(2,0,-1),*prior])
    new = dict(box=box, items=[plane(1,8,1),plane(2,0,-1),*items])
    return verify(rows(delta,box) if log is None else log, dict(operations=[op]), old, new)


class Verify85Tests(unittest.TestCase):
    def test_through_and_reacquire(self):
        refs, rec = inspect(operation(), [wall(9,0,8)], -32*math.pi)
        self.assertEqual(rec["measurements"][0]["depth_mm"], 8)
        new = dict(box=BOX, items=[wall(90,0,8)], skipped=0)
        plan = select84.resolve(select84.parse("这些孔再扩大0.2"), new, dict(selected=refs))
        self.assertEqual(plan["operations"][0]["to"], 4.2)
        self.assertEqual(plan["selected"][0]["ids"], [90])

    def test_reject_shift_blind_lost_wall_or_wrong_volume(self):
        for bore, delta, prior in [(wall(9,0,8,x=.1), -32*math.pi, []),
                                    (wall(9,1,8), -28*math.pi, []),
                                    (wall(9,0,8), -30*math.pi, []),
                                    (wall(9,0,8), -32*math.pi, [wall(6,0,8,x=10)])]:
            with self.assertRaises(ValueError):
                inspect(operation(), [bore], delta, prior)

    def test_boss_and_blind(self):
        box = BOX[:5]+[10]
        refs, _ = inspect(operation(2,depth=2),
                          [wall(8,8,10,kind="shaft",adj=[1,3]),plane(3,10,1)],8*math.pi,box=box)
        self.assertEqual(refs[0]["kind"],"shaft")
        inspect(operation(depth=2,through=0),
                [wall(8,6,8,adj=[1,3]),plane(3,6,1)],-8*math.pi)
        with self.assertRaises(ValueError):
            inspect(operation(depth=1,through=0), [wall(8,6,8,adj=[1,3]),plane(3,6,1)],-8*math.pi)

    def test_chamfer(self):
        op = operation(6,chamfer=.5,depth=0)
        cone = entity("cone", 12, [0,0,7.75], [-2.5,-2.5,7.5,2.5,2.5,8],
                      adj=[9,1],area=math.pi*4.5*math.sqrt(.5))
        delta = -math.pi*.25*(2+.5/3)
        bore = wall(9,0,7.5,adj=[2,12])
        refs, rec = inspect(op, [bore,cone], delta, [wall(17,0,8)])
        self.assertEqual(refs,[bore])
        self.assertEqual(rec["measurements"][0]["chamfer_mm"],.5)
        with self.assertRaises(ValueError):
            inspect(op, [bore,dict(cone,area=1)], delta, [wall(17,0,8)])

    def test_slot_and_pocket(self):
        for kind in (4,5):
            radius = 2 if kind == 5 else 0
            length = 12-2*radius
            area = length*4+math.pi*radius**2
            sides = [plane(3,5,1,area)]
            for q, side in enumerate((-1,1)):
                y = 2*side
                sides.append(entity("line", 10+q, [0,y,8], [-length/2,y,8,length/2,y,8],
                                    axis=0,adj=[1,5+q]))
                sides.append(entity("plane", 5+q, [0,y,6.5], [-length/2,y,5,length/2,y,8],
                                    axis=1,sign=-side,adj=[1,3]))
                if kind == 5:
                    sides.append(dict(wall(20+q,5,8,x=side*length/2,adj=[1,3]),complete=False))
            op = operation(kind,length=12,depth=3)
            refs, _ = inspect(op, sides, -3*area)
            self.assertEqual(refs[0]["ids"],[3])
            with self.assertRaises(ValueError):
                inspect(dict(op,angle=90),sides,-3*area)

    def test_edge(self):
        op = operation(7,p=[0,15,8],width=0,length=40,depth=0,chamfer=1)
        bevel = entity("plane", 12, [0,14.5,7.5], [-20,14,7,20,15,8],
                       axis=-1,n=[0,math.sqrt(.5),math.sqrt(.5)],area=40*math.sqrt(2))
        cut = [bevel,entity("line", 13, [0,14,8], [-20,14,8,20,14,8],axis=0,adj=[1,12]),
               entity("line", 14, [0,15,7], [-20,15,7,20,15,7],axis=0,adj=[4,12])]
        inspect(op, cut, -20)
        with self.assertRaises(ValueError):
            inspect(dict(op,chamfer=.5),cut,-20)

    def test_missing_event(self):
        with self.assertRaises(ValueError):
            inspect(operation(), [wall(9,0,8)], -32*math.pi, log=rows(-32*math.pi)[1:])

    def test_boolean_without_new_shape(self):
        # The Boolean reuses the body. Its new history feature still needs
        # a real ID, and the saved result must extend the negative face.
        op = operation(2,p=[0,0,0],sign=-1,depth=2)
        box = BOX[:2]+[-2]+BOX[3:]
        data = rows(8*math.pi,box)
        data[-1][3] = "FtAllExt"
        data.insert(0,["extrude85","0","90","1","2","102","FtAllExt"])
        post = [wall(8,-2,0,kind="shaft",adj=[2,3]),plane(3,-2,-1)]
        _, rec = inspect(op, post, 8*math.pi, box=box, log=data)
        self.assertEqual(rec["measurements"][0]["feature_id"],102)
        data[1][2] = "0"
        with self.assertRaises(ValueError):
            inspect(op, post, 8*math.pi, box=box, log=data)


if __name__ == "__main__":
    unittest.main()
