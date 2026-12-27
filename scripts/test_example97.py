"""Gallery selection in a portable checkout. No CAD or network."""
import io
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
import unittest
from unittest.mock import patch

import example97
import quick


class GalleryTests(unittest.TestCase):
    def test_every_edition(self):
        book = example97._read()
        self.assertEqual((len(book), sum(len(p["states"]) for p in book)),(30,102))
        for i,row in enumerate(book,1):
            for j,_ in enumerate(row["states"],1):
                args = example97.expand(["--example",f"{i}.{j}"])
                self.assertIn(args[0],("--do","--dxf"))
                self.assertFalse({"--out","--execute","--compile","--final-only"} & set(args))
        self.assertIn("10 双阶定位板×4",example97.listing())

    def test_choices(self):
        expand = example97.expand
        self.assertEqual(expand(["--example","15"]),expand(["--example","15.1"]))
        tail = ["--then","孔1直径改为9","--step","--out","新目录","--execute"]
        self.assertEqual(expand(["--example","15",*tail])[-len(tail):],tail)
        for code in ("","1.0","01", "1.1.1","31","4.5","10.-1","1/2"," 8","--execute"):
            with self.assertRaises(ValueError):
                expand(["--example",code])
        for args in (["--do","板"],["--example","2"],["--on=外部.stp"],["--next","旧"]):
            with self.assertRaises(ValueError):
                expand(["--example","15",*args])
        for bad in (["--do","A","--execute","x"],["--do","--out"],["--dxf","my.dxf"]):
            with patch.object(example97,"_read",return_value=[{"states":[bad]}]),self.assertRaises(ValueError):
                expand(["--example","1"])

    def test_live(self):
        with self.assertRaises(ValueError):
            example97.expand(["--example","9.3","--final-only"],live=True)
        with self.assertRaises(ValueError):
            example97.expand(["--example","10.2"],live=True)
        self.assertIn("--then",example97.expand(["--example","10.2","--final-only"],live=True))

    def test_review_without_external_files(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            for n in ("6.2","9.3","10.2","27.2","30.4"):
                f = Path(d)/(n+".html")
                self.assertIn(quick.main(["--example",n,"--sketch",str(f)]),(None,0))
                self.assertGreater(f.stat().st_size,10000)
