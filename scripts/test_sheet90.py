"""The two views describe the same profile, without exposing paths or arbitrary strings."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from xml.etree import ElementTree as ET
import json
from contextlib import redirect_stdout
from io import StringIO

import compact_model
import design
import model_job
import quick
import sheet90
import sketch88

WORDS = ("零件定位片;轮廓厚12(0,0)(174,0)(174,112)(0,112)闭合;"
         "开窗(20,20)(55,20)弧经(70,35)至(55,50)(20,50)闭合;"
         "通孔(18,90)D10沉孔D16深5;凹腔深4(96,18)(148,18)(148,48)(118,48)(118,58)(96,58)闭合;"
         "长圆槽(80,88)长34宽8沿U深3;通孔组(154,90)(136,79)D12")


class Picker90(TestCase):
    def setUp(self):
        self.doc = compact_model._compile(WORDS)[1]
        self.spec = design.resolve(self.doc)

    def test_numbering_and_two_layer_lookup(self):
        plain = ET.fromstring(sketch88.render(self.spec))
        self.assertEqual(len(plain.findall("{*}circle")),4)
        text = " ".join(plain.itertext())
        for token in ("3 孔","1 槽","1 窗","1 腔","Ø10 / Ø16","沉深 5"):
            self.assertIn(token,text)
        self.assertNotIn("script",text)
        svg,info = sheet90.describe(self.spec,self.doc)
        self.assertEqual([c["name"] for c in info["cards"]],
                         ["板厚","窗1","孔1","腔1","槽1","孔组2"])
        self.assertEqual(svg.count("data-part="),5)
        self.assertEqual(info["cards"][1]["fields"],[])
        self.assertEqual([f["target"] for f in info["cards"][2]["fields"]],
                         ["孔1直径","孔1中心U","孔1中心V","孔1沉孔直径","孔1沉孔深度"])
        self.assertEqual(info["cards"][-1]["fields"][0]["target"],"孔组2直径")
        self.assertNotIn("data-part=",sketch88.render(self.spec).decode("utf8"))

    def test_resolved_values_and_offline_copy(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        target = root/"切口选改.html"
        request = ["--do",WORDS,"--then","板厚改为15，孔1中心U改为24，腔1深度改为6",
                   "--sketch",str(target)]
        with redirect_stdout(StringIO()):
            self.assertEqual(quick.main(request),0)
        html = target.read_text("utf8")
        obj = json.JSONDecoder().raw_decode(html.split("const model=")[1])[0]
        self.assertEqual(obj["thickness"],15)
        self.assertEqual(obj["cards"][3]["fields"][0]["value"],6)
        self.assertEqual(obj["cards"][2]["fields"][1]["value"],24)
        with self.assertRaises(ValueError):
            quick.main(request)
        self.assertEqual([target],list(root.iterdir()))

    def test_packaged_data_is_numeric_only(self):
        expected=sheet90.render(self.spec,self.doc)
        doc=deepcopy(self.doc)
        doc["parameters"]["extra"]='</script>bad-source'
        self.spec["name"]='</script>bad-name'
        self.spec["material"]='</script>bad-metal'
        result=sheet90.render(self.spec,doc)
        self.assertEqual(result,expected)
        self.assertIn(b"default-src 'none'",result)
        for token in (b"bad-",b"fetch(",b"<script src",b"localStorage",b"innerHTML"):
            self.assertNotIn(token,result)
        self.assertEqual(result.count(b"</script>"),1)

    def test_mixed_cuts_stay_in_order(self):
        doc=compact_model._compile(
            "零件工装;轮廓厚10(0,0)(170,0)(170,140)(0,140)闭合;"
            "孔阵列(14,14)8列6行列距20行距20D6;孔25沉孔D12深4;"
            "开窗(74,122)(130,122)(130,135)(74,135)闭合")[1]
        spec=design.resolve(doc)
        steps=model_job.plan([spec])[0]["steps"]
        self.assertEqual([s["kind"] for s in steps],[9,10,10,10,10,9])
        self.assertEqual([s["source_index"] for s in steps],[0,1,25,25,26,49])
        self.assertEqual([s["args"][7] for s in steps[2:4]],[3,6])
        self.assertEqual(steps[2]["points"],steps[3]["points"])
        plain=model_job.plan([spec],pack_planes=False)[0]["steps"]
        self.assertEqual(len(plain),51)
        _,info=sheet90.describe(spec,doc)
        self.assertEqual(info["cards"][-1]["ids"],list(range(1,49)))
        self.assertEqual(len(info["cards"][-1]["fields"]),3)
