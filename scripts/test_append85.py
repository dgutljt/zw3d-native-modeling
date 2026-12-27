"""Portable parser and placement tests on measured planar fixtures."""
import copy
import unittest

import geometry85 as g


def plan(s, geo, state=None):
    return g.resolve(g.parse(s), geo, state)


def plate():
    box = [0., 3., -2., 50., 23., 4.]
    items = []
    for k in range(3):
        for sign in (-1, 1):
            b = list(box)
            b[k] = b[k+3] = box[k + (3 if sign > 0 else 0)]
            p = [(x+y)/2 for x, y in zip(b[:3], b[3:])]
            items.append(dict(kind="plane", axis=k, sign=sign, ids=[len(items)+1], p=p,
                              box=b, adj=[], d=0., complete=False))
    for side in items[:4]:
        k, b = 1-side["axis"], list(side["box"])
        b[2] = b[5]
        p = [(x+y)/2 for x, y in zip(b[:3], b[3:])]
        items.append(dict(kind="line", axis=k, sign=0, ids=[len(items)+1], p=p,
                          box=b, adj=[6, side["ids"][0]], d=0., complete=False))
    return dict(box=box, items=items, skipped=0)


class Offline(unittest.TestCase):
    def test_all_axes(self):
        for selector, p, sign in (
            ("X=0面", [0, 14, 3], -1), ("X=50面", [50, 14, 3], 1),
            ("Y=3面", [27, 3, 2], -1), ("Y=23面", [27, 23, 2], 1),
            ("顶面", [26, 15, 4], 1), ("底面", [26, 15, -2], -1)):
            q = plan(selector+"局部(1,2) 圆凸台D1高2", plate())
            self.assertEqual(q["operations"][0]["p"], p)
            self.assertEqual(q["operations"][0]["sign"], sign)

    def test_rectangles(self):
        for text, kind in (("矩形凸台20×8×3", 3), ("矩形切除长20宽8深3", 4), ("长圆槽长20宽8深3", 5)):
            op = plan("顶面 "+text, plate())["operations"][0]
            self.assertEqual((op["kind"], op["length"], op["width"], op["depth"]), (kind, 20, 8, 3))
        with self.assertRaises(ValueError):
            plan("顶面 长圆槽长20宽8深3 旋转90度", plate())

    def test_linear_and_mirror(self):
        q = plan("顶面 局部(-12,0) D3通孔 直线阵列3个 步距(12,0)", plate())
        self.assertEqual([o["p"][0] for o in q["operations"]], [13, 25, 37])
        q = plan("顶面 局部(12,0) D3通孔 关于U=0镜像", plate())
        self.assertEqual([o["p"][0] for o in q["operations"]], [37, 13])
        q = plan("顶面 局部(12,0) 矩形槽长8宽3深1 旋转30度 关于U=0镜像", plate())
        self.assertEqual([o["angle"] for o in q["operations"]], [30, -30])
        for bad in ("顶面 D3通孔 关于U=0镜像", "顶面 D3通孔 直线阵列3个 步距(2,0)"):
            with self.assertRaises(ValueError):
                plan(bad, plate())

    def test_edges(self):
        q = plan("顶面 局部(1,10)直边倒角C0.5", plate())
        self.assertEqual(q["operations"][0]["p"], [25, 23, 4])
        q = plan("顶面 全部4条直边倒角C0.5", plate())
        self.assertEqual([op["angle"] for op in q["operations"]], [90, 90, 0, 0])
        for bad in ("顶面 局部(25,10)直边倒角C0.5", "顶面 局部(1,9)直边倒角C0.5",
                    "顶面 全部3条直边倒角C0.5", "顶面 直边倒角C0.5"):
            with self.assertRaises(ValueError):
                plan(bad, plate())

    def test_bad_input(self):
        for bad in ("", "顶面", "顶面 D0通孔", "顶面 D-1通孔", "顶面 D4孔", "顶面 D4通孔深3",
                    "顶面 D4孔深3倒角C4", "顶面 D3孔深0", "顶面 D3孔 深1 深3", "顶面 D3孔深3 任意文字",
                    "顶面 PCD12均布65个D3通孔", "顶面 PCD12均布6个D3通孔 错开20度",
                    "顶面 长圆槽长4宽6深2", "顶面 圆凸台D3", "顶面 直边倒角C0", "顶面 长圆槽长20宽6深11"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plan(bad, plate())

    def test_face_reference(self):
        geo = plate()
        saved = copy.deepcopy(geo["items"][5])
        saved["ids"] = [999]
        state = dict(selected=[saved], candidates=[saved])
        for name in ("上轮选中的面", "这个面", "候选1"):
            q = plan(name+" D3通孔", geo, state)
            self.assertEqual(q["face"]["ids"], [6])
        geo["items"].append(copy.deepcopy(geo["items"][5]))
        with self.assertRaises(ValueError):
            plan("顶面 D3通孔", geo)

    def test_datum_translation(self):
        geo = plate()
        geo["items"].append(dict(kind="hole", ids=[11], axis=2, d=4., p=[32., 14., 1.],
                                 adj=[6], box=[30., 12., -2., 34., 16., 4.], complete=True))
        q = plan("顶面 以D4孔为中心 PCD12 均布4个D2通孔", geo)
        self.assertEqual(q["frame"]["origin"], [32., 14., 4.])
        self.assertEqual(q["operations"][0]["p"], [38., 14., 4.])


if __name__ == "__main__":
    unittest.main()
