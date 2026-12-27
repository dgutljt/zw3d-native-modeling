"""Offline round trips for stepped plates and their portable edit sheets."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import design
import quick
import sheet90
from design_text95 import saved
from import_recess97 import _circle, _pocket
from profile_seed95 import seed
from test_profile_seed95 import pair


MIX = ("零件轮廓板;平面原点(1,-13.44,17.92)法向(0,-0.6,0.8)U沿+X;"
       "轮廓厚12(0,0)(140,0)(140,90)(0,90)闭合;"
       "凹腔深4(15,20)(40,20)(40,30)弧经(26,35)至(15,30)闭合;"
       "通孔(80,40)D10沉孔D18深4;开窗(70,65)(100,65)(100,74)(70,74)闭合;"
       "通孔(120,40)D4;长圆槽(40,60)长24宽8沿U贯通")


class SteppedSeedTests(TestCase):
    def setUp(self):
        for target in ("native.build","native.execute","native.resolve_tools"):
            self.enterContext(patch(target,side_effect=AssertionError("offline")))

    def test_sheet_to_design_file_and_back(self):
        spec,doc = pair(MIX.replace("零件轮廓板","零件测试板;材料45钢"))
        self.assertEqual(seed(spec,doc),MIX)
        self.assertIn('"seed95":"'+MIX+'"',sheet90.render(spec,doc).decode())
        words = "孔1沉孔深度改为5，腔1深度改为6，孔1中心U改为79.123456，槽1角度改为8.123456度"
        text = MIX+"\n改型 "+words
        current = saved(text)
        self.assertIn("凹腔深6",current)
        self.assertIn("通孔(79.123456,40)D10沉孔D18深5",current)
        self.assertIn("角度8.123456°贯通",current)
        self.assertEqual(seed(*pair(current)),current)
        with TemporaryDirectory() as d:
            src,html = Path(d)/"plate.txt",Path(d)/"sheet.html"
            src.write_text(text,encoding="utf-8")
            with redirect_stdout(StringIO()) as output:
                rc = quick.main(["--brief","--design-file",str(src),"--sketch",str(html)])
            self.assertEqual(rc,0,output.getvalue())
            self.assertIn('"seed95":"'+current+'"',html.read_text(encoding="utf-8"))
            self.assertEqual(src.read_text(encoding="utf-8"),text)

    def test_current_point_bindings_depth_and_floor(self):
        circle = _circle(dict(center=[110,16],d=8,depth=3))
        text = MIX+";"+_pocket(circle,3)
        spec,doc = pair(text)
        self.assertEqual(seed(spec,doc),text)
        for words in ("腔1整体沿+V移动2","腔1顶点2U改为42","板厚改为14，腔2深度改为7"):
            doc,_,spec,_,_ = design.revise(doc,words)
            self.assertEqual(pair(seed(spec,doc))[0],spec)
        self.assertIn("凹腔深4(15,22)(42,22)",seed(spec,doc))
        self.assertIn("凹腔深7",seed(spec,doc))

    def test_only_canonical_bindings_and_real_floor(self):
        spec,doc = pair(MIX)
        for i in (1,2):
            altered = deepcopy(doc)
            op = altered["model"]["operations"][i]
            if i==1:
                op["origin"][0] += "+0"
            else:
                op["counterbore"]["depth"] = "=pocket1D"
            self.assertIsNone(seed(spec,altered))
        spec["operations"][1]["origin"][1] += .001
        self.assertIsNone(seed(spec,doc))

    def test_frame_normalization_round_off_only(self):
        frame = ("平面原点(1,2,3)法向(-0.175384341677,0.916965077156,-0.358350917359)"
                 "U沿(0.982195673417,0.18786074396,0)")
        for sub in ("平面原点(0,0,0)法向+ZU沿+X",frame):
            text = MIX.replace(MIX.split(";")[1],sub)
            spec,doc = pair(text)
            restored = seed(spec,doc)
            self.assertIsNotNone(restored)
            self.assertEqual(restored.split("轮廓厚")[1],text.split("轮廓厚")[1])
