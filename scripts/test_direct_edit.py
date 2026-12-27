import json
import tempfile
import unittest
from pathlib import Path
from assembly import digest
from direct_edit import source,parse,header,verify


class Direct(unittest.TestCase):
    def test_move_and_radial(self):
        a,b=parse("Z面 18 移至 22mm；x孔 Ø20 增加 0.5 毫米 @(15，0，0)")
        self.assertEqual((a["kind"],a["axis"],a["to"]),(1,2,22))
        self.assertEqual((b["kind"],b["axis"],b["to"],b["side"]),(2,0,20.5,1))
        self.assertEqual(parse("Y外径12减0.2")[0]["side"],2)
        self.assertIn('NULL',header(Path('A.Z3PRT'),[a,b],False,json.dumps))

    def test_again(self):
        result=parse("再加2",parse("Z面-4移至-2@(0,0,-4)"))
        self.assertEqual(result[0]["point"],[0.,0.,-2.])
        self.assertEqual(result[0]["to"],0)
        h=parse("再改为4",parse("新增X通孔6@(14,3,2)"))[0]
        self.assertEqual((h["kind"],h["before"],h["side"]),(2,6,1))

    def test_radial_slots(self):
        ops=parse("Y孔40改为42@(2,0,5)四向槽深3不变")
        self.assertEqual([(o["axis"],o["before"],o["to"]) for o in ops[1:]],
                         [(0,25,26),(0,-21,-22),(2,28,29),(2,-18,-19)])
        self.assertEqual(len(parse("X孔20加1@(0,0,0)-Z键槽深3不变")),2)

    def test_refuse(self):
        for s in ["再加2", "Y孔24改为-1", "Z面1加0","Z面1加1@(0,0,0)",
                  "Z通孔-6@(1,2,3)", "Z通孔6","Y孔20改为30四向槽深4不变",
                  "Z孔20改为24@(0,0,0)+Z槽深1不变","X孔4改为6；X孔4改为6",
                  "X孔12减-2", "Z面10加2，孔随动"]:
            with self.subTest(s=s), self.assertRaises(ValueError):parse(s)

    def test_pin(self):
        with tempfile.TemporaryDirectory() as d:
            job=Path(d)
            file=job/"pack"/"part.Z3PRT"
            file.parent.mkdir()
            file.write_bytes(b"test")
            state=dict(file=file.name,sha256=digest(file))
            (job/"direct.json").write_text(json.dumps(state),encoding="utf8")
            self.assertEqual(source(job)[1],digest(file))
            file.write_bytes(b"changed")
            with self.assertRaises(ValueError):source(job)

    def test_reopened(self):
        ops=parse("X孔20改为21")
        rows=[]
        for phase,d,v in (("before","20","100"),("after","21","90")):
            rows.extend([["edit_root",phase,"P"],["direct",phase,"0",d,"2"],
                         ["material",phase,"m"],["feature",phase,"0","shape","0"],
                         ["shape",phase,"0",v,"0","0","0","10","10","10"]])
        self.assertEqual(verify(rows,ops)["after"]["volume_mm3"],90)
        rows[6][3]="20"
        with self.assertRaises(ValueError):verify(rows,ops)
