"""Mixed native plates. All SDK calls are mocked and geometric logs are synthetic."""
from contextlib import redirect_stdout
from io import StringIO
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import handoff83
import plate90 as plate
import plate_words90 as words
import quick
from test_plate90 import BASE, PAIR, plan
from test_grid90 import GRID


MIX = ("--size 168 120 14 --corner 12 --grid 4 4 42 28 10 "
       "--hole 0 0 30 --hole 70 0 8").split()
COMMAND = ("原生参数板168×120×14，四角R12，居中孔阵4列4行，孔距42×28，D10，"
           "中心孔D30，定位孔(70,0)D8，材料Q235，命名联动孔板")
EDIT = "中心孔直径改为32，孔2右移3，孔阵孔径加2，孔距不变"


def stage(name,v):
    """Independent synthetic measurements, with array members before singles."""
    nx,ny = v["gridCols"],v["gridRows"]
    length,width,t = (v[k] for k in ("plateL","plateW","plateT"))
    px,py,d = (v[k] for k in ("pitchX","pitchY","gridD"))
    grid = [((i-(nx-1)/2)*px,(j-(ny-1)/2)*py,d) for i in range(nx) for j in range(ny)]
    singles = [(v[b+"X"],v[b+"Y"],v[b+"D"]) for b in ("hole","hole2") if b+"X" in v]
    r = v.get("cornerR",0)
    area = length*width-4*(r*r-math.pi*r*r/4)-sum(math.pi*(dia/2)**2 for _,_,dia in grid+singles)
    rows = [["stage83",name]]
    for k,x in v.items():
        if k not in ("gridCols","gridRows"):
            rows.append(["var83",name,k,str(x),str(x)])
    count = 2+len(singles)
    for i in range(count):
        rows.append(["feature83",name,str(i+1),"FtAllExt","0","0"])
    rows.append(["solid83",name,str(count),"0",str(area*t),
                 *map(str,(-length/2,-width/2,0,length/2,width/2,t))])
    rounds = [(x*(length/2-r),y*(width/2-r),2*r) for x in (-1,1) for y in (-1,1) if r]
    for i,(x,y,dia) in enumerate(grid+singles+rounds,1):
        rows.append(["cyl83",name,str(i),*map(str,(x,y,dia/2,0,t,1))])
    return rows


def records(p):
    old,v = p["previous"],p["values"]
    if old:
        rows = stage("before",old)
        rows.extend(["set83",k,str(old[k]),str(x)] for k,x in p["changes"].items())
    else:
        cuts = [1]*(1+int("hole2X" in v))+[v["gridCols"]*v["gridRows"]]
        rows = [["section_constraint","1","3","0","0"] for _ in range(len(cuts)+1)]
        rows.extend(["plate_bore_cut",str(n)] for n in cuts)
    rows.extend(stage("nominal",v))
    for k,x in p["trials"].items():
        rows.append(["set83",k,str(v[k]),str(x)])
        rows.extend(stage(k,{**v,k:x}))
    if p["trials"]:
        rows.extend(stage("restored",v))
    return rows


def fake_sdk(run,*_):
    p = json.loads((run/"plan.json").read_text("utf-8"))
    part = run/"pack"/p["part"]
    if p["previous"]:
        assert part.read_bytes()==b"create"
    part.write_bytes(p["action"].encode("ascii"))
    if p["step"]:
        part.with_suffix(".stp").write_bytes(b"step")
    return records(p)


class MixedPlateTests(unittest.TestCase):
    def test_names_and_numbering(self):
        p=plan(*MIX)
        v=p["values"]
        self.assertEqual((v["holeD"],v["hole2D"],v["gridD"]),(30,8,10))
        points=plate.holes(v)
        self.assertEqual([points[k] for k in ("hole1","hole2","hole3","hole18")],
                         [(0,0,15),(70,0,4),(-63,-42,5),(63,42,5)])
        self.assertIn("孔3–18",plate.describe(v))
        header=plate.header(p,repr)
        self.assertIn("#define PLATE90_HOLES 18",header)
        self.assertIn("#define PLATE90_SINGLES 2",header)
        self.assertIn("#define PLATE90_GRID 16",header)
        self.assertEqual(plan(*words.create(COMMAND)[1:])["values"],v)
        spec,_=words.sketch(v)
        self.assertEqual([op["centers"][0] for op in spec["operations"][1:]],
                         [[x,y] for x,y,_ in points.values()])
        solo=plan(*BASE,"--hole","0","0","18",*GRID)
        self.assertEqual(plate.verify(records(solo),solo)["nominal"]["hole_count"],7)
        self.assertEqual(plan(*BASE,*GRID)["values"]["holeD"],10)
        self.assertEqual(plan(*PAIR)["values"]["holeD"],12)
        for malformed in (dict(v,hole3X=4),{k:x for k,x in v.items() if k!="gridD"},
                          dict(plan(*PAIR)["values"],gridD=12)):
            with self.assertRaises(ValueError):
                plate.validate(malformed)

    def test_cross_group_clearance(self):
        grid="--grid 2 2 40 40 10".split()
        at_limit=["--hole","30.02","20","10"]
        plan(*BASE,*grid,*at_limit)
        for extra in (["--hole","30.019","20","10"], at_limit+["--trial","pitchX=40.01"],
                      at_limit+["--trial","gridD=10.002"], at_limit+["--trial","holeD=10.002"],
                      at_limit+["--hole","39","20","10"],["--corner","8","--hole","56","36","7"]):
            with self.subTest(extra=extra),self.assertRaises(ValueError):
                plan(*BASE,*grid,*extra)
        with self.assertRaises(ValueError):
            plan(*BASE,*"--grid 3 3 30 20 8 --hole 0 0 6".split())

    def test_shared_and_independent_edits(self):
        v=plan(*MIX)["values"]
        self.assertEqual(words.revised(v,EDIT),dict(v,holeD=32,hole2X=73,gridD=12))
        self.assertEqual(words.revised(v,"孔阵不变，孔1直径加2，孔2左移3"),dict(v,holeD=32,hole2X=67))
        self.assertEqual(words.revised(v,"孔径不变，X孔距改为40，孔2移到(72,2)"),
                         dict(v,pitchX=40,hole2X=72,hole2Y=2))
        for bad in ("孔径改为14","孔向右移1","孔3直径加2","孔18右移2","孔位不动，孔2左移1",
                    "孔径不动，孔1直径加2","孔径不变，孔阵孔径加2","孔阵不动，Y距改为26",
                    "中心孔不动，孔1下移1","中心孔直径加1，孔1直径加2","孔1移到(63,42)"):
            with self.subTest(phrase=bad),self.assertRaises(ValueError):
                words.revised(v,bad)
        other=words.revised(v,"孔1右移1")
        with self.assertRaises(ValueError):
            words.revised(other,"中心孔直径加1")

    def test_one_cut_per_group_and_independent_reopen_trials(self):
        p=plan(*MIX,"--trial","holeD=32,hole2X=73,gridD=12")
        stages=plate.verify(records(p),p)
        self.assertEqual(stages["nominal"],stages["restored"])
        self.assertEqual(stages["nominal"]["hole_count"],18)
        self.assertEqual(stages["holeD"]["cylinders"]["hole1"]["radius_mm"],16)
        self.assertEqual(stages["gridD"]["cylinders"]["hole18"]["radius_mm"],6)
        self.assertEqual(stages["hole2X"]["cylinders"]["hole2"]["xy_mm"],[73,0])
        for label,index,value in ((["plate_bore_cut","16"],1,"18"),(["cyl83","gridD","17"],5,"6"),
                                  (["cyl83","holeD","1"],5,"16"),(["cyl83","hole2X","18"],3,"70")):
            rows=records(p)
            next(r for r in rows if r[:len(label)]==label)[index]=value
            with self.subTest(label=label),self.assertRaises(ValueError):
                plate.verify(rows,p)

    @patch("native._LOCAL_CODEC","cp936")
    def test_first_and_next_final_only_handoff(self):
        with tempfile.TemporaryDirectory() as folder,redirect_stdout(StringIO()), \
                patch("native.build",return_value=()),patch("native.execute",side_effect=fake_sdk) as sdk:
            base,copy,edit=[Path(folder)/k for k in ("base","copy","edit")]
            quick.main(["--do",COMMAND,"--then",EDIT,"--final-only","--step","--execute","--out",str(base)])
            bundle=handoff83.Bundle(base)
            self.assertIn("孔3–18",bundle.inspect())
            bundle.export(copy)
            self.assertIn("孔阵成员",words.summary(copy,"孔18"))
            self.assertIn("独立孔",words.summary(copy,"孔2"))
            self.assertEqual(plate.previous(copy)[1],dict(plan(*MIX)["values"],holeD=32,hole2X=73,gridD=12))
            with self.assertRaisesRegex(ValueError,"第 2 步"):
                quick.main(["--do",COMMAND,"--then","孔1移到(63,42)","--then","孔1移到(0,0)","--final-only"])
            quick.main(["--next",str(copy/"pack"),"--do","孔阵直径减2，孔2左移3",
                        "--then","中心孔直径减2，孔阵不变","--final-only","--execute","--out",str(edit)])
            self.assertEqual(plate.previous(edit)[1],plan(*MIX)["values"])
            self.assertEqual(plate.previous(copy)[1]["gridD"],12)
            self.assertEqual(sdk.call_count,2)
            self.assertFalse((copy/"pack"/"联动孔板.stp").exists())


if __name__=="__main__":
    unittest.main()
