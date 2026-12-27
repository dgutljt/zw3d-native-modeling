"""Offline plate corner trials. Analytic circular walls, no CAD or compiler."""
from contextlib import redirect_stdout
from io import StringIO
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import handoff83
import plate90
from test_grid90 import GRID, records as grid_rows
from test_plate90 import BASE, PAIR, plan, records as simple_rows


def records(p):
    """Add four independently measured quarter cylinders to the same base extrusion."""
    v = p["values"]
    grid = "gridCols" in v
    rows = grid_rows(p) if grid else simple_rows(p)
    for row in list(rows):
        if row[0] != "solid83":
            continue
        stage = row[1]
        at = p["previous"] if stage == "before" else dict(v)
        if stage in p["trials"]:
            at[stage] = p["trials"][stage]
        r,t = at["cornerR"],at["plateT"]
        x,y = at["plateL"]/2-r,at["plateW"]/2-r
        row[4] = str(float(row[4])-t*4*(r*r-math.pi*r*r/4))
        if grid:
            rows.append(["var83",stage,"cornerR",str(r),str(r)])
        for i,(u,w) in enumerate(((x,y),(-x,-y),(x,-y),(-x,y)),1):
            rows.append(["cyl83",stage,str(900+i),*map(str,(u,w,r,0,t,1))])
    return rows


def fake_sdk(run,*_):
    p = json.loads((run/"plan.json").read_text("utf-8"))
    (run/"pack"/p["part"]).write_bytes(p["action"].encode("ascii"))
    return records(p)


class CornerTests(unittest.TestCase):
    def test_plain_independent_and_grid(self):
        for args,n in [(BASE,0),(PAIR,2),(BASE+GRID,6),(BASE+"--hole 52 32 8".split(),1)]:
            with self.subTest(args=args):
                p = plan(*args,"--corner","8","--trial","cornerR=12,plateT=16,plateL=136")
                self.assertIn("#define PLATE90_CORNER",plate90.header(p,repr))
                got = plate90.verify(records(p),p)
                self.assertEqual(got["nominal"]["hole_count"],n)
                self.assertEqual(got["nominal"],got["restored"])
                self.assertEqual(len(got["nominal"]["corners"]),4)
                self.assertEqual(got["cornerR"]["corners"]["corner3"]["xy_mm"],[48,28])
                self.assertEqual(got["plateL"]["corners"]["corner3"]["xy_mm"],[60,32])
                self.assertEqual(got["plateT"]["corners"]["corner3"]["z_mm"],[0,16])
        self.assertNotIn("#define PLATE90_CORNER",plate90.header(plan(*BASE),repr))

    def test_tangencies_and_collisions(self):
        for bad in ("--corner 0","--corner -2","--corner 0.01","--corner 39.991",
                    "--corner 40","--corner 4 --corner 8","--trial cornerR=5",
                    "--corner 8 --hole 56 36 7","--corner 8 --hole -56 -36 7",
                    "--corner 8 --grid 2 2 112 72 7","--corner 8 --trial plateW=16",
                    "--corner 2 --hole 56 36 7 --trial cornerR=8"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                plan(*BASE,*bad.split())
        plan(*BASE,"--corner","39.99")
        # The nearest arc point is 8 - hypot(3,4) = 3 mm away.
        plan(*BASE,"--corner","8","--hole","55","36","5.96")
        with self.assertRaisesRegex(ValueError,"圆角"):
            plan(*BASE,"--corner","8","--hole","55","36","5.962")
        plan(*BASE,"--corner","8","--hole","56","36","4.64")

    def test_stale_rounded_edges_do_not_pass(self):
        p=plan(*BASE,*GRID,"--corner","8","--trial","cornerR=12")
        for i,bad in ((3,"52"),(5,"8"),(7,"11")):
            rows=records(p)
            next(r for r in rows if r[:3]==["cyl83","cornerR","901"])[i]=bad
            with self.assertRaises(ValueError):
                plate90.verify(rows,p)
        rows=[r for r in records(p) if r[:3]!=["cyl83","nominal","902"]]
        with self.assertRaises(ValueError):
            plate90.verify(rows,p)

    @patch("native._LOCAL_CODEC","cp936")
    def test_transfer_and_edit(self):
        with tempfile.TemporaryDirectory() as root, redirect_stdout(StringIO()), \
                patch("native.build",return_value=()), patch("native.execute",side_effect=fake_sdk):
            base,copy,edit=[Path(root)/k for k in ("base","copy","edit")]
            plate90.main([*BASE,*GRID,"--corner","8","--out",str(base),"--execute"])
            bundle=handoff83.Bundle(base)
            self.assertIn("四角R8",bundle.inspect())
            bundle.export(copy)
            for args in [["--corner","10"],["--set","cornerR=0"],["--set","cornerR=40"]]:
                with self.assertRaises(ValueError):
                    plan("--next",str(copy),*args)
            plate90.main(["--next",str(copy),"--set","cornerR=14,plateL=136,pitchX=40",
                          "--out",str(edit),"--execute"])
            self.assertEqual(plate90.previous(copy)[1]["cornerR"],8)
            self.assertEqual(plate90.previous(edit)[1]["cornerR"],14)
            path=edit/"verified.json"
            rec=json.loads(path.read_text("utf-8"))
            rec["parts"]["Plate90"]["nominal"]["corners"].pop("corner1")
            path.write_text(json.dumps(rec),encoding="utf-8")
            with self.assertRaises(ValueError):
                plate90.previous(edit)


if __name__=="__main__":
    unittest.main()
