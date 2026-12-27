"""Small offline routing tests for cross-client commands."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import do85
import recover_seat85


class Intent85Tests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.file = self.root / "轮.stp"
        self.file.write_bytes(b"mock")

    def test_flat(self):
        self.assertEqual(do85.route(["--do", "做一个外径120的法兰盘，厚18，中心孔40"]),
                         ["--compact","零件法兰盘;材料待定;圆盘D120厚18;中心孔D40"])
        self.assertEqual(do85.route(["--do","新建原生止口盘"]),["--parametric"])

    def test_ambiguous(self):
        for text in ["圆盘厚18，外径80，外径70","法兰盘厚10，外径80，均布6个D4孔",
                     "圆盘厚10，外径80，刨去一半","圆盘厚12"]:
            with self.assertRaises(ValueError):
                do85.route(["--do",text])

    def test_roles(self):
        for text,cmd in [("X=15面 这些孔口倒角C0.2","--append"),
                         ("内孔扩大0.4，法兰外端面向外移0.5","--locate"),
                         ("分度圆直径80的6个D7孔改为7.2","--select")]:
            self.assertEqual(do85.route(["--on",str(self.file),"--do",text])[0],cmd)
        with self.assertRaises(ValueError):
            do85.route(["--next",str(self.file),"--do","查结构"])

    def test_design_first(self):
        (self.root/"design.json").write_bytes(b"{}")
        self.assertEqual(do85.route(["--next",str(self.root),"--do","倾角改为24度"])[0],"--next")
        self.assertEqual(do85.route(["--next",str(self.root),"--do","查结构"])[0],"--index")
        with self.assertRaises(ValueError):
            do85.route(["--do","新建原生止口盘","--execute"])

    def test_cut_recovery(self):
        seed=dict(kind="extrude",cut=True,points=[[6,2],[10,2],[10,4],[6,4]])
        group=recover_seat85.expand(dict(base=[2,3,0]),seed)
        self.assertEqual([op["points"][0] for op in group[1:]],[[6,2],[3,7],[-2,4],[1,-1]])
        with self.assertRaises(ValueError):
            recover_seat85.expand(dict(base=[2,3,0]),dict(seed,cut=False))
        with self.assertRaises(ValueError):
            recover_seat85.derive(dict(operations=[seed]*3),"座孔改为16，四向槽深不变")
