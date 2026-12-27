"""Short-command behaviour and reuse of real file revisions, without a native session."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from assembly import digest
import quick


class QuickTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root/"Side_A.Z3PRT"
        self.source.write_bytes(b"source")
        self.job = self.root/"job"
        (self.job/"pack").mkdir(parents=True)
        self.edited = self.job/"pack"/self.source.name
        self.edited.write_bytes(b"edited")
        def snap(d):
            row = dict(value=d, editable_mm=True, expression=str(d), sdk_type=[0,1,1])
            return dict(features=["Boss"], bodies=[{}], variables={"D":row,"R":{"expression":"D/2"}})
        self.part = dict(source_sha256=digest(self.source), before=snap(40), after=snap(42))
        self.files = {self.edited.name:digest(self.edited)}
        quick.write_json(self.job/"verified.json",
                         dict(parts={self.edited.name:self.part}, files_sha256=self.files))
        quick.write_json(self.job/"quick.json", {})
        self.alias = self.root/"names.json"
        quick.write_json(self.alias, dict(parts={"侧板":"Side_A"}, drivers={"Side_A":{"孔径":"D"}}))

    def output(self, *args):
        stream = StringIO()
        with patch("quick.run_native", side_effect=AssertionError("Unexpected SDK job")), redirect_stdout(stream):
            self.assertEqual(quick.main(list(map(str,args))),0)
        return stream.getvalue()

    def test_alias_reuse_and_noop(self):
        preview = self.output(self.root,"侧板.孔径=42mm","--alias",self.alias,"--reuse",self.job)
        self.assertIn("D 40→42",preview)
        self.assertIn("公式关联 1",preview)
        self.assertIn("D=42",self.output(self.edited,"--execute"))
        self.assertIn("跳过",self.output(self.edited,"D=42","--execute"))
        self.assertFalse((self.root/"pack").exists())

    def test_old_edit_and_changed_source(self):
        f = self.root/"old.json"
        quick.write_json(f, dict(self.part, files_sha256=self.files))
        self.assertIn("D=40",self.output(self.source,"--reuse",f))
        self.assertIn("D=42",self.output(self.edited,"--reuse",f))
        self.source.write_bytes(b"another revision")
        with self.assertRaisesRegex(ValueError, "版本"):
            self.output(self.source,"D=41","--reuse",f,"--execute")

    def test_reject_mistakes_before_native(self):
        for values in [["D=42","孔径=43"],["d=42","D=43"],["R=20"],["D=0"],["D=3cm"]]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.output(self.source,*values,"--alias",self.alias,"--reuse",self.job,"--execute")
        self.alias.write_text('{"parts":{},"parts":{}}',encoding="utf8")
        with self.assertRaises(ValueError):
            self.output(self.source,"--alias",self.alias)

    def test_unknown_value_preview_is_read_only(self):
        new = self.root/"unused"
        self.assertIn("D→42",self.output(self.source,"D=42","--out",new))
        self.assertFalse(new.exists())
        self.assertIn("待原生读取",self.output(self.source,"--show"))

    def test_build_shortcuts(self):
        self.assertIn("总长 38",self.output("--turn","套","32x18","42×8","30x12","--bore",20))
        preview = self.output("--assemble","架",self.root,"A@0,0,0","A@0,0,10,0,0,90")
        self.assertIn("1 种 2 件",preview)
        self.assertIn("Side_A × 2",preview)
        with self.assertRaises(ValueError):
            self.output("--turn","套","12x30","--bore",12)
        with self.assertRaises(ValueError):
            self.output("--assemble","架",self.root,"A@0,5")

    def test_build_translates_into_existing_commands(self):
        def capture(argv):
            self.assertEqual(argv[-1],"--execute")
            data=json.loads(Path(argv[1]).read_text(encoding="utf8"))
            if argv[0]=="assemble":
                self.assertEqual(data["assemblies"][0]["components"][0]["file"],self.source.name)
                self.assertEqual(data["parts_dir"],str(self.root))
            else:
                self.assertEqual(data["segments"],[dict(od_mm=40,length_mm=20)])
            Path(argv[3]).mkdir()
        with patch("zw3d.main", side_effect=capture) as calls:
            self.output("--turn","筒","40x20","--execute","--out",self.root/"shaft")
            self.output("--assemble","架",self.root,"A@10,0,0","--execute","--out",self.root/"fixed")
            self.assertEqual(calls.call_count,2)


if __name__=="__main__":
    unittest.main()
