"""Re-use a single-turning design without relying on STEP labels or client packages."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import compact_model
import design
import import_turn94
import lathe_drawing93
import quick
import turn_cli94


def record():
    return dict(origin=[0,0,0],axis=[0,0,1],rows=[[-3,3],[-3,8],[12,8],[12,3]])


class TurnTransferTests(TestCase):
    def setUp(self):
        self.folder=Path(self.enterContext(TemporaryDirectory())).resolve()
        self.file=self.folder/"斜 轴.txt"
        self.enterContext(patch("native.build",side_effect=AssertionError("offline only")))

    def test_custom_frame_rebuilt_at_new_diameter(self):
        data=record()
        data.update(origin=[12,-32,8],axis=[2/7,-3/7,6/7])
        phrase=import_turn94.design(data)
        self.assertIn("原点(12,-32,8)轴向(0.285714285714,-0.428571428571,0.857142857143)",phrase)
        doc=compact_model._compile(phrase)[1]
        spec=design.revise(doc,"剖面边2外径加4")[2]
        op=spec["operations"][0]
        self.assertEqual(op["origin"],data["origin"])
        self.assertEqual(op["points"][1:3],[[-3,10],[12,10]])
        for v,w in zip(op["axis"],data["axis"]):
            self.assertAlmostEqual(v,w,places=11)
        page=lathe_drawing93.render(spec,html=True)
        seed=page.split(b'id="frame94">')[1].split(b"</script>")[0]
        self.assertEqual(json.loads(seed),[op["origin"],[round(x,12) for x in op["axis"]]])
        op["axis"]=["</script>",0,1]
        with self.assertRaises(ValueError):
            lathe_drawing93.render(spec,html=True)

    def test_omit_axis_noise_and_preserve_final_arc(self):
        data=record()
        data.update(origin=[1e-14,-1e-15,0],axis=[1e-16,0,1])
        data["rows"][-1]+=[5.25,2.123456]
        phrase=import_turn94.design(data)
        self.assertNotIn("轴向",phrase)
        self.assertTrue(phrase.endswith("(12,3)弧经(5.25,2.123456)闭合"))
        self.assertEqual(compact_model._compile(phrase)[0][0]["operations"][0]["points"],data["rows"])

    def test_no_silent_rounding_or_missing_axis(self):
        for bad in [dict(origin=[0,0,100001]),dict(axis=[1,1,1]),dict(axis=[1,float("inf"),0]),
                    dict(rows=[[0,1],[0,2],[5,2.1234561],[5,1]])]:
            with self.assertRaises(ValueError):
                import_turn94.design({**record(),**bad})
        for prefix in ["原点(0,0,0)","轴向(1,0,0)","原点(0,0,0)轴向(0,0,0)"]:
            with self.assertRaises(ValueError):
                compact_model._compile("零件轴;回转剖面"+prefix+"(0,1)(0,2)(4,2)(4,1)闭合")

    def test_share_file_without_ocp(self):
        phrase=import_turn94.design(record()).replace("回转件;","斜套;材料Q235;")
        self.file.write_text(phrase+"\n",encoding="utf-8-sig")
        with patch("import_turn94.convert",side_effect=AssertionError("no loading STEP")):
            with redirect_stdout(StringIO()) as out:
                self.assertEqual(quick.main(["--brief","--turn-file",str(self.file),"--then","剖面边2外径改为20","--final-only"]),0)
            self.assertIn("斜套",out.getvalue())
            self.assertIn("仅建末版",out.getvalue())
            self.assertIn("由剖面文字重建",out.getvalue())

    def test_do_not_accept_extra_actions(self):
        phrase=import_turn94.design(record())
        for bad in [phrase+";其他工序",phrase+"\n"+phrase,phrase+"\x00","--execute",phrase.replace("零件","零件../")]:
            self.file.write_text(bad,encoding="utf8")
            with self.assertRaises(ValueError):
                turn_cli94.prepare(["--turn-file",str(self.file)])
        self.file.write_text(phrase,encoding="utf8")
        for arg in ["--ocp-dir","--turn-text","--ocp-python","--turn-step"]:
            with self.assertRaises(ValueError):
                turn_cli94.prepare(["--turn-file",str(self.file),arg,str(self.file)])

    def test_legacy_paths_stay_at_end_of_result(self):
        out=turn_cli94.describe("R1 OK 已重开，见 D:/test/pack","沿原轴(0,0,1)")
        self.assertTrue(out.endswith("见 D:/test/pack"))
        self.assertEqual(turn_cli94.describe("OK 草图 | 斜轴.html","提示"),"OK 草图；提示 | 斜轴.html")
