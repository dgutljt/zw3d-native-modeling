"""Centered plate groups. Synthetic SDK records only, including misshapen copies."""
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
import plate_words90 as words
import quick
from test_plate90 import BASE, plan


GRID = "--grid 3 2 38 42 10".split()
COMMAND = "原生参数板120×80×12，居中孔阵3列2行，孔距38×42，D10，命名孔阵板"
DRIVERS = ("plateL", "plateW", "plateT", "pitchX", "pitchY", "holeD")


def sample(stage, v, features):
    """Independent 3×2 fixture, reversed topology order, centers in signed XY."""
    a,b,t,u,w,d = (v[k] for k in DRIVERS)
    rows = [["stage83", stage]]
    for k in DRIVERS:
        rows.append(["var83",stage,k,str(v[k]),str(v[k])])
    for i in range(features):
        rows.append(["feature83",stage,str(i+1),"FtAllExt","0","0"])
    vol=t*(a*b-6*math.pi*(d/2)**2)
    rows.append(["solid83",stage,str(features),"0",str(vol),*map(str,(-a/2,-b/2,0,a/2,b/2,t))])
    for x in (u,0,-u):
        for y in (w/2,-w/2):
            rows.append(["cyl83",stage,str(len(rows)),*map(str,(x,y,d/2,0,t,1))])
    return rows


def records(p, features=2):
    prev,v = p["previous"],p["values"]
    if prev:
        rows = sample("before",prev,features)
        rows.extend(["set83",k,str(prev[k]),str(x)] for k,x in p["changes"].items())
    else:
        rows = [["section_constraint","1","3","0","0"] for _ in range(2)]
        rows.append(["plate_bore_cut","6"])
    rows.extend(sample("nominal",v,features))
    for k,x in p["trials"].items():
        rows.append(["set83",k,str(v[k]),str(x)])
        rows.extend(sample(k,{**v,k:x},features))
    if p["trials"]:
        rows.extend(sample("restored",v,features))
    return rows


def fake_sdk(run,*_):
    p=json.loads((run/"plan.json").read_text("utf-8"))
    (run/"pack"/p["part"]).write_bytes(p["action"].encode("ascii"))
    for name in p["trials"]:
        (run/"trial"/f"Trial_{name}.Z3PRT").write_bytes(b"trial")
    return records(p)


class GridTests(unittest.TestCase):
    def test_geometry_and_order(self):
        for args,xy in [("2 2 32 32 8",(16,16)),("3 2 38 42 10",(38,21)),
                        ("4 4 30.001 20.123 8",(45.0015,30.1845)),("8 2 12 12 6",(42,6))]:
            p=plan(*BASE,"--grid",*args.split())
            v=p["values"]
            h=plate90.header(p,repr)
            self.assertIn("#define PLATE90_GRID",h)
            drivers=next(s for s in h.splitlines() if "drivers83[]" in s)
            self.assertEqual(drivers.count('{"'),6)
            self.assertNotIn("gridCols",drivers)
            self.assertNotIn("gridRows",drivers)
            holes=list(plate90.holes(v).values())
            self.assertEqual(len(holes),v["gridCols"]*v["gridRows"])
            for actual,expected in zip(holes[-1][:2],xy):
                self.assertAlmostEqual(actual,expected)
            self.assertEqual(holes[0][:2],tuple(-n for n in holes[-1][:2]))
            self.assertEqual(len(words.sketch(v)[0]["operations"]),1+len(holes))

    def test_bad_dimensions_rejected(self):
        cases=[GRID+["--hole","0","21","8"],GRID*2,
               GRID+["--trial","gridRows=3"],GRID+["--trial","pitchX=55"],
               GRID+["--trial","pitchY=-42"],GRID+["--trial","holeD=38"]]
        cases.extend(["--grid",*s.split()] for s in ("0 2 20 20 5","2 1 20 20 5","2.5 2 20 20 5",
                     "4 5 20 10 5","2 3 0 30 6","2 2 -10 50 8","3 2 10 35 10","2 2 35 71 10"))
        for args in cases:
            with self.subTest(args=args),self.assertRaises(ValueError):
                plan(*BASE,*args)

    def test_all_holes_respond_to_trial_dimensions(self):
        p=plan(*BASE,*GRID,"--trial","pitchX=40,pitchY=46,holeD=12,plateT=16")
        stages=plate90.verify(records(p),p)
        self.assertEqual(stages["nominal"],stages["restored"])
        for stage,col,bad in [("pitchX",3,"38"),("pitchY",4,"21"),("holeD",5,"5"),("plateT",7,"12")]:
            rows=records(p)
            next(r for r in rows if r[:2]==["cyl83",stage])[col]=bad
            with self.subTest(stage=stage), self.assertRaises(ValueError):
                plate90.verify(rows,p)
        rows=records(p)
        rows.pop(0)
        with self.assertRaises(ValueError):
            plate90.verify(rows,p)

    def test_chinese_create_and_limits(self):
        three=words.create(COMMAND)
        self.assertEqual(three,["--plate",*BASE,*GRID,"--title","孔阵板"])
        for form in ("居中孔阵3×2，X孔距38，Y孔距42，孔径10","居中矩形孔阵3列2行孔距38×42D10"):
            self.assertEqual(three,words.create("原生参数板120×80×12，"+form+"，命名孔阵板"))
        for bad in ("居中孔阵3列2行，孔距3，8×42，D10","孔阵3列2行孔距38×42D10","居中孔阵3列2行孔距42D10"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                words.create("原生参数板120×80×12，"+bad)
        v=plan(*BASE,*GRID)["values"]
        for phrase in ("孔1直径加2","孔1左移2","孔距不变，列距加2","孔径不变，孔径加1","X孔距改为-40","孔距改为40×46，Y距加2"):
            with self.subTest(phrase=phrase),self.assertRaises(ValueError):
                words.revised(v,phrase)
        self.assertEqual(words.revised(v,"x孔距改为40，行距加4，孔径不变"),{**v,"pitchX":40,"pitchY":46})

    def test_single_grid_cut_and_preserved_legacy_history(self):
        p=plan(*BASE,*GRID)
        self.assertEqual(plate90.verify(records(p),p)["nominal"]["features"],2)
        for bad in ([],[["plate_bore_cut","5"]],[["plate_bore_cut","1"]]*6):
            rows=records(p)
            rows[2:3]=bad
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                plate90.verify(rows,p)
        # A prior one-sketch-per-hole part remains editable on its own history.
        base=p["values"]
        revised={**base,"pitchX":40}
        older=dict(p,action="edit",previous=base,values=revised,changes={"pitchX":40})
        tested=plate90.verify(records(older,features=7),older)
        self.assertEqual(tested["baseline"]["templates"],["FtAllExt"]*7)
        self.assertEqual(tested["nominal"]["features"],7)
        self.assertEqual(tested["nominal"]["cylinders"]["hole6"]["xy_mm"],[40,21])

    @patch("native._LOCAL_CODEC", "cp936")
    def test_group_guards_and_unchanged(self):
        v=plan(*BASE,*GRID)["values"]
        self.assertEqual(words.revised(v,"孔距保持不变，板厚加2，孔径不动"),{**v,"plateT":14})
        self.assertEqual(words.revised(v,"孔位不动，孔径从10改为12"),{**v,"holeD":12})
        for phrase in ("孔位保持不变，Y孔距加1","孔距不动，孔距改为40×40","孔1位置保持不变，孔径加1",
                       "X距改为40，孔1直径加1","X孔距不动，列距加1","Y孔距从38改为40","孔位不动，行距加1"):
            with self.subTest(phrase=phrase),self.assertRaises(ValueError):
                words.revised(v,phrase)
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()), \
                patch("native.build",return_value=()),patch("native.execute",side_effect=fake_sdk) as sdk:
            base=Path(folder)/"base"
            quick.main(["--do",COMMAND,"--execute","--out",str(base)])
            with self.assertRaisesRegex(ValueError,"末版尺寸"):
                quick.main(["--next",str(base),"--do","孔径加1","--then","孔径减1","--final-only"])
            with self.assertRaisesRegex(ValueError,"第 2 步"):
                quick.main(["--do",COMMAND,"--then","孔距改为55×42","--then","板长加60","--final-only"])
            self.assertEqual(sdk.call_count,1)

    def test_html_all_members_point_to_a_single_editable_card(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()), \
                patch("native.build",side_effect=AssertionError):
            target=Path(folder)/"group.html"
            quick.main(["--do",COMMAND,"--then","X孔距改为40","--sketch",str(target)])
            html=target.read_text("utf-8")
        view=json.JSONDecoder().raw_decode(html.split("const model=")[1])[0]
        self.assertTrue(view["native"])
        self.assertEqual(html.count("data-part="),6)
        self.assertEqual([c["name"] for c in view["cards"]],["板尺寸","孔阵"])
        group=view["cards"][1]
        self.assertEqual(group["ids"],list(range(1,7)))
        self.assertEqual((group["cols"],group["rows"]),(3,2))
        self.assertEqual([(f["target"],f["value"]) for f in group["fields"]],
                         [("X孔距",40),("Y孔距",42),("孔径",10)])
        old=plan(*BASE,*GRID)["values"]
        changes="，".join(f["target"]+"改为"+str(x) for f,x in zip(group["fields"],[40,46,12]))
        self.assertEqual(words.revised(old,changes),{**old,"pitchX":40,"pitchY":46,"holeD":12})
        self.assertNotIn("孔1直径",html)
        self.assertNotIn("孔阵板",html)

    @patch("native._LOCAL_CODEC", "cp936")
    def test_final_only_transfer_and_edit(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()), \
                patch("native.build",return_value=()),patch("native.execute",side_effect=fake_sdk) as sdk:
            base,copy,edit=[Path(folder)/x for x in ("base","copy","edit")]
            quick.main(["--do",COMMAND,"--then","孔距改为40×46","--then","板厚改为16，孔径加2",
                        "--final-only","--execute","--out",str(base)])
            self.assertEqual(sdk.call_count,1)
            self.assertEqual(plate90.previous(base)[1],plan(*"--size 120 80 16 --grid 3 2 40 46 12".split())["values"])
            self.assertIn("孔6 Ø12 (40,23)",words.summary(base,"孔6"))
            bundle=handoff83.Bundle(base)
            self.assertIn("居中孔阵",bundle.inspect())
            bundle.export(copy)
            self.assertIn("居中孔阵",handoff83.Bundle(copy).inspect())
            self.assertEqual(plate90.previous(base)[1],plate90.previous(copy)[1])
            for bad in (["--set","gridCols=4"],["--set","holeX=1"],GRID):
                with self.assertRaises(ValueError):
                    plan("--next",str(copy),*bad)
            quick.main(["--next",str(copy),"--do","板厚减4，孔距改为38×42，孔径减2","--execute","--out",str(edit)])
            self.assertEqual(plate90.previous(edit)[1],plan(*BASE,*GRID)["values"])
            self.assertEqual((copy/"pack"/"孔阵板.Z3PRT").read_bytes(),b"create")
            self.assertEqual((edit/"pack"/"孔阵板.Z3PRT").read_bytes(),b"edit")
            path=edit/"verified.json"
            data=json.loads(path.read_text("utf-8"))
            data["values"]["gridRows"]=3
            path.write_text(json.dumps(data),encoding="utf-8")
            with self.assertRaises(ValueError):
                plate90.previous(edit)


if __name__=="__main__":
    unittest.main()
