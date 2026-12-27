"""Through-slot recognition, independent replay and conservative fallbacks."""
from copy import deepcopy
import math
from unittest import TestCase

import compact_model
import design
from import_profile95 import design as phrase
from profile_seed95 import seed
from test_import_profile95 import board


BASE = "零件轮廓板;轮廓厚8(-80,-30)(80,-30)(80,30)(-80,30)闭合"
PLANE = "平面原点(0,-13.44,17.92)法向(0,-0.6,0.8)U沿+X"
WINDOW = "开窗(-10,-3)(10,-3)弧经(13,0)至(10,3)(-10,3)弧经(-13,0)闭合"


def pair(text):
    specs,doc = compact_model._compile(text)
    return specs[0],doc


def windings(rows):
    flipped = [rows[i][:2]+rows[i-1][2:] for i in reversed(range(len(rows)))]
    for path in (rows,flipped):
        for i in range(len(path)):
            yield path[i:]+path[:i]


class SlotTests(TestCase):
    def test_all_starts_and_directions(self):
        outer = pair(BASE)[0]["operations"][0]["points"]
        for direction in ("沿U","沿V","角度30°","角度-45°","角度12.345678°"):
            slot = f"长圆槽(-4.25,3.5)长24宽8{direction}贯通"
            points = pair(BASE+";"+slot)[0]["operations"][1]["points"]
            rows = [[round(v,6) for v in row] for row in points]
            for loop in windings(rows):
                record = board(outer=outer,thickness=8,holes=[],windows=[loop])
                before = deepcopy(record)
                self.assertEqual(phrase(record),BASE+";"+slot)
                self.assertEqual(before,record)

    def test_true_semicircles_allow_other_witness_positions(self):
        loop = [[34,-5],[66,-5,69,4],[66,5],[34,5,30,-3]]
        for path in windings(loop):
            text = phrase(board(windows=[path]))
            self.assertTrue(text.endswith(";长圆槽(50,0)长42宽10沿U贯通"))
            self.assertEqual(seed(*pair(text)),text)

    def test_tilted_plate_from_optional_ocp(self):
        import test_step_profile95 as occ
        if occ.OCP is None:
            self.skipTest("optional OCP geometry package")
        target = "长圆槽(-4.25,3.5)长24宽8角度30°贯通"
        base,cut = pair(BASE+";"+target)[0]["operations"]
        shape = occ._cut(occ._plate(base["points"]),occ._plate(cut["points"],(0,0,8)))
        frame = occ.gp_Trsf()
        frame.SetRotation(occ.gp_Ax1(occ.gp_Pnt(),occ.gp_Dir(1,0,0)),math.atan2(3,4))
        frame.SetTranslationPart(occ.gp_Vec(3,-9,12))
        record = occ.extract(occ.BRepBuilderAPI_Transform(shape,frame,True).Shape())
        text = phrase(record)
        self.assertIn("法向(0,-0.6,0.8)U沿+X",text)
        self.assertTrue(text.endswith(target.replace("-4.25","-1.25")))
        self.assertEqual(seed(*pair(text)),text)

    def test_near_misses_stay_windows(self):
        loop = board()["windows"][0]
        cases = [
            [[34,-5],[66,-5,61,0],[66,5],[34,5,39,0]], # concave semicircles
            [[34,-5],[66,-5,71,0],[66.1,5],[34.1,5,29,0]], # sheared
            [[34,-5],[66,-5,69,4.000001],[66,5],[34,5,30,-3]],
            [[34,-5],[66.0001,-5,71.0001,0],[66.0001,5],[34,5,29,0]],
            [[34,-5],[66,-5],[66,5],[34,5]],
        ]
        for i,row in enumerate(loop):
            for j in range(len(row)):
                changed = deepcopy(loop)
                changed[i][j] += .000001
                cases.append(changed)
        for window in cases:
            with self.subTest(window=window):
                data = board(windows=[window])
                text = phrase(data)
                self.assertIn(";开窗",text)
                self.assertEqual(text,phrase(data,recognize_slots=False))
                self.assertEqual(seed(*pair(text)),text)

    def test_tilted_mixed_slots_and_existing_window_keep_their_numbers(self):
        first = BASE.replace(";",";"+PLANE+";")
        text = ";".join([first,"通孔(0,20)D4","长圆槽(-45,0)长30宽6角度-90°贯通",
                         WINDOW,"长圆槽(45,0)长20宽8角度51.25°贯通"])
        spec,doc = pair(text)
        self.assertEqual(seed(spec,doc),text)
        for words in ("槽1宽改为8，槽2长改为22，槽2角度改为35度","窗1右移1",
                      "窗1经点2右移1","槽1移到(-48,1)，槽2上移2，厚度加1"):
            doc,_,spec,_,_ = design.revise(doc,words)
            saved = seed(spec,doc)
            self.assertIn(PLANE,saved)
            self.assertEqual(pair(saved)[0],spec)
        self.assertIn("长圆槽(-48,1)长30宽8角度-90°贯通",saved)
        self.assertIn("长圆槽(45,2)长22宽8角度35°贯通",saved)
        self.assertIn("开窗(-9,-3)(11,-3)弧经(15,0)",saved)

    def test_decline_different_bindings_and_blind_tools(self):
        slot = ";长圆槽(0,0)长24宽8沿U"
        spec,doc = pair(BASE+slot+"贯通")
        for field,patch in (("formulas",{"slot1Cos":"1"}),("checks",{"额外约束":"slot1W < 9"}),
                            ("parameters",{"other":12})):
            changed = deepcopy(doc)
            changed[field].update(patch)
            self.assertIsNone(seed(spec,changed))
        changed = deepcopy(doc)
        changed["model"]["operations"][1]["points"][0][0] = -8.
        self.assertIsNone(seed(spec,changed))
        self.assertIsNone(seed(*pair(BASE+slot+"深3")))
        mix = BASE+slot+"贯通;凹腔深2(26,0)(45,0)(45,12)(26,12)闭合"
        self.assertEqual(seed(*pair(mix)),mix)
