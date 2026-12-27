"""Local configuration command checks. Does not load ZW3D or run a compiler."""
import unittest
from config82 import parse_rows, placements, header, check_result


class FamilyTests(unittest.TestCase):
    def setUp(self):
        self.cols, self.table = parse_rows("A:outer=23,length=18;B=A:outer=27")

    def test_incremental(self):
        cols, table = parse_rows("B:length=50;C:31,27", self.cols, self.table)
        self.assertEqual(table["C"], {"outer":31., "length":27.})
        self.assertEqual(table["B"], {"outer":27., "length":50.})
        self.assertEqual(self.table["B"]["length"], 18.)
        self.assertEqual(parse_rows(None, cols, table, "B,C")[1], {"A":self.table["A"]})

    def test_reject(self):
        for line in ("A:1,2;A:2,3", "C:length=4", "C=unknown:length=8", "a:4,8",
                     "B:outer=nan", "B:length=23/0", "A:unknown=1", "B:length=3,length=5"):
            with self.subTest(line=line), self.assertRaises(ValueError):
                parse_rows(line, self.cols, self.table)
        with self.assertRaises(ValueError):
            placements("C@10", self.table)

    def test_manifest(self):
        parts = placements("B@-50;A@100,50", self.table)
        self.assertEqual(parts, [["B",-50.,0.,0.],["A",100.,50.,0.]])
        data = dict(part="a.Z3PRT", columns=self.cols, rows=self.table, active="B")
        cols, table = parse_rows("B:length=28", self.cols, self.table)
        generated = header(dict(data, rows=table), parts, data, lambda s: '"'+s+'"')
        self.assertIn('{"A",1,0},{"B",1,1}', generated)
        self.assertIn('{1,-50,0,0},{0,100,50,0}', generated)
        with self.assertRaises(ValueError):
            check_result([], data, parts)


if __name__ == "__main__":
    unittest.main()
