"""Horizontal and vertical plate slots. All SDK records are synthetic."""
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
import sketch88
from test_plate90 import BASE, plan, sample as simple
from test_gridmix91 import stage as mixed


SLOT = "--slot 0 0 44 12 X".split()
MIX = ("--size 180 140 16 --corner 12 --grid 4 4 42 26 10 "
       "--hole 0 0 30 --hole 72 0 8 --slot 0 55 48 10 X").split()
COMMAND = ("原生参数板180×140×16，四角R12，中心孔D30，定位孔(72,0)D8，"
           "居中孔阵4列4行，孔距42×26，D10，长圆通槽(0,55)总长48宽10沿X")
EDIT = "槽总长改为54，槽宽加2，槽下移2，孔距不变"


def stage(name, values):
    v = dict(values)
    axis = v.pop("slotAxis")
    rows = (mixed if "gridD" in v else simple)(name,v)
    rows.append(["feature83",name,"400","FtAllExt","0","0"])
    solid = next(r for r in rows if r[0]=="solid83")
    solid[2] = str(int(solid[2])+1)
    d = v["slotW"]
    t = v["plateT"]
    solid[4] = str(float(solid[4])-t*(v["slotL"]*d-(1-math.pi/4)*d**2))
    for i,sign in enumerate((1,-1)):
        pos=[v["slotX"],v["slotY"]]
        pos[axis]+=sign*(v["slotL"]/2-d/2)
        rows.append(["cyl83",name,str(501+i),*map(str,(*pos,d/2,0,t,sign))])
    return rows


def records(p):
    v,old=p["values"],p["previous"]
    if old:
        rows=stage("before",old)
        rows.extend(["set83",k,str(old[k]),str(x)] for k,x in p["changes"].items())
    else:
        groups=[1 for k in ("holeX","hole2X") if k in v]
        if "gridD" in v:
            groups.append(v["gridCols"]*v["gridRows"])
        rows=[["section_constraint","1","5","0","0"] for _ in range(2+len(groups))]
        rows.extend(["plate_bore_cut",str(size)] for size in groups)
        rows.append(["plate_slot_cut","XY"[v["slotAxis"]],str(v["slotL"]),str(v["slotW"])])
    rows.extend(stage("nominal",v))
    for k,x in p["trials"].items():
        rows.append(["set83",k,str(v[k]),str(x)])
        rows.extend(stage(k,{**v,k:x}))
    if p["trials"]:
        rows.extend(stage("restored",v))
    return rows


def fake_sdk(run,*_):
    p=json.loads((run/"plan.json").read_text("utf-8"))
    part=run/"pack"/p["part"]
    if p["previous"]:
        assert part.read_bytes()==b"create"
    part.write_bytes(p["action"].encode("ascii"))
    if p["step"]:
        part.with_suffix(".stp").write_bytes(b"step")
    return records(p)


class NativeSlotTests(unittest.TestCase):
    def test_both_directions_and_combined_capacity(self):
        for nx,ny in ((2,8),(8,2),(4,4)):
            for axis in ("X","Y"):
                at=["0","96"] if axis=="X" else ["-96","0"]
                args=["--size","240","240","12","--corner","12","--hole","0","0","10",
                      "--hole","70","0","8","--grid",str(nx),str(ny),"20","20","6",
                      "--slot",*at,"44","12",axis]
                p=plan(*args)
                h=plate.header(p,repr)
                self.assertIn("#define PLATE92_SLOT",h)
                self.assertIn("#define PLATE90_HOLES 18",h)
                got=plate.verify(records(p),p)["nominal"]
                self.assertEqual(got["hole_count"],18)
                self.assertEqual(len(got["corners"]),4)
                self.assertEqual(len(got["slot_ends"]),2)
                self.assertEqual(len(got["drivers_mm"]),17)
                self.assertNotIn("slotAxis",got["drivers_mm"])
                self.assertEqual(got["slot_ends"]["slotB"]["xy_mm"],[16,96] if axis=="X" else [-96,16])
        self.assertNotIn("PLATE92_SLOT",plate.header(plan(*BASE),repr))

    def test_clearance_straight_ends_and_rounded_stock(self):
        for x,y in (("0","10.02"),("26.02","0"),("-26.02","0")):
            plan(*BASE,*SLOT,"--hole",x,y,"8")
        plan(*BASE,*"--slot 37.98 0 44 12 X".split())
        plan(*BASE,*"--corner 8 --slot 45 36 25.96 5.96 X".split())
        plan(*BASE,*"--slot 0 0 8.02 8 X".split())
        for bad in ("--hole 0 0 8","--hole 0 10.019 8","--hole 26.019 0 8",
                    "--hole 0 10.02 8 --trial slotY=0.001","--trial slotAxis=1",
                    "--trial slotL=120","--trial slotW=44","--slot 0 -25 22 5 Y"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                plan(*BASE,*SLOT,*bad.split())
        for bad in ("--slot 0 0 44 12 Z","--slot 0 0 44 0 X","--slot 0 0 8.019 8 X",
                    "--slot 37.981 0 44 12 X","--slot 0 -20 44 12 Y",
                    "--slot 0 0 44 12 Y --hole 10.019 0 8",
                    "--corner 8 --slot 45 36 25.962 5.962 X",
                    "--slot 0 0 52 10 X --grid 3 3 20 20 6"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                plan(*BASE,*bad.split())

    def test_independent_drivers_and_actual_caps(self):
        p=plan(*BASE,*SLOT,"--trial","slotX=-10,slotY=8,slotL=54,slotW=16,plateT=16")
        got=plate.verify(records(p),p)
        self.assertEqual(got["nominal"],got["restored"])
        self.assertEqual(got["slotW"]["slot_ends"]["slotA"]["xy_mm"],[-14,0])
        self.assertEqual(got["slotL"]["slot_ends"]["slotB"]["xy_mm"],[21,0])
        self.assertEqual(got["slotX"]["slot_ends"]["slotB"]["xy_mm"],[6,0])
        self.assertEqual(got["slotY"]["slot_ends"]["slotB"]["xy_mm"],[16,8])
        for key,col,bad in (("slotL",3,"16"),("slotW",5,"6"),("plateT",7,"12")):
            rows=records(p)
            next(r for r in rows if r[:3]==["cyl83",key,"501"])[col]=bad
            with self.assertRaises(ValueError):
                plate.verify(rows,p)
        with self.assertRaises(ValueError):
            plate.verify(records(p)[1:],p)
        with self.assertRaises(ValueError):
            plate.verify([r for r in records(p) if r[:3]!=["cyl83","nominal","502"]],p)

    def test_language_and_guards(self):
        v=plan(*MIX)["values"]
        self.assertEqual(plan(*words.create(COMMAND)[1:])["values"],v)
        self.assertEqual(words.revised(v,EDIT),dict(v,slotL=54,slotW=12,slotY=53))
        self.assertEqual(words.revised(v,"槽1中心X改为-4，长圆槽宽度减2，槽总长不变"),dict(v,slotX=-4,slotW=8))
        self.assertEqual(words.revised(v,"槽移到(5,-56)，槽尺寸不动"),dict(v,slotX=5,slotY=-56))
        self.assertEqual(words.revised(v,"槽不动，板厚加1"),dict(v,plateT=17))
        for phrase in ("槽下移1，槽位保持不变","槽长加1，槽不变","槽1宽加1，槽宽加2","槽2宽改为8",
                       "槽深改为6","槽宽改为D12","槽旋转90度","槽宽改为48","槽移到(0,0)"):
            with self.subTest(phrase=phrase),self.assertRaises(ValueError):
                words.revised(v,phrase)
        for token in ("长圆槽(0,0)长40宽10","水平长圆通槽(0,0)长40宽10沿Y",
                      "长圆槽(0,0)长40宽10沿X深4","腰形槽(0,0)长40宽10沿U"):
            with self.subTest(token=token),self.assertRaises(ValueError):
                words.create("参数板120×80×12，"+token)
        with self.assertRaises(ValueError):
            words.revised(plan(*BASE)["values"],"槽宽改为8")
        self.assertIsNone(words.create("轮廓厚10(0,0)(80,0)(80,40)(0,40)闭合;长圆槽(40,20)长20宽6沿U"))

    def test_diagram_uses_overall_length_and_tangent_arcs(self):
        for token,axis in (("水平长圆通槽","X"),("竖直腰形槽","Y")):
            text=f"参数板140×120×12，{token}(-6,8)总长44宽12"
            v=plan(*words.create(text)[1:])["values"]
            spec,_=words.sketch(v)
            _,rows,_=sketch88.render(spec,interactive=True)
            self.assertEqual(rows[0][:3],("槽1","44 × 12","贯通"))
            self.assertTrue(plate.close(rows[0][3],(-6,8),1.e-9))
            edges=sketch88._edges(spec["operations"][-1]["points"])
            box = (-28,2,16,14) if axis=="X" else (-12,-14,0,30)
            self.assertTrue(plate.close(sketch88._bounds(edges),box,1.e-9))
            for i in (1,3):
                arc=edges[i]
                self.assertAlmostEqual(arc.span,math.pi)
                self.assertAlmostEqual(arc.r,6)
                self.assertAlmostEqual((edges[i-1].unit.conjugate()*(arc.a-arc.center)).real,0)
                self.assertAlmostEqual((edges[(i+1)%4].unit.conjugate()*(arc.b-arc.center)).real,0)

    @patch("native._LOCAL_CODEC","cp936")
    def test_cross_axes_and_handoff(self):
        for axis in ("X","Y"):
            with self.subTest(axis=axis),tempfile.TemporaryDirectory() as folder, redirect_stdout(StringIO()), \
                    patch("native.build",return_value=()),patch("native.execute",side_effect=fake_sdk):
                base,copy,edit=[Path(folder)/k for k in ("base","copy","edit")]
                quick.main(["--plate","--size","140","100","12","--slot","-16","12","44","10",axis,
                            "--out",str(base),"--execute"])
                quick.main(["--handoff",str(base),"--out",str(copy)])
                quick.main(["--next",str(copy),"--do","槽移到(15,-13)，槽长改为50，槽宽加2",
                            "--out",str(edit),"--execute"])
                actual=json.loads((edit/"verified.json").read_text("utf-8"))["parts"]["Plate90"]
                self.assertEqual(actual["baseline"]["templates"],actual["nominal"]["templates"])
                ends=actual["nominal"]["slot_ends"]
                points=[[-4,-13],[34,-13]] if axis=="X" else [[15,-32],[15,6]]
                self.assertEqual([ends[k]["xy_mm"] for k in ("slotA","slotB")],points)
                self.assertEqual(plate.previous(base)[1]["slotX"],-16)
                self.assertEqual(plate.previous(copy)[1]["slotY"],12)
                self.assertEqual(plate.previous(edit)[1]["slotX"],15)

    @patch("native._LOCAL_CODEC","cp936")
    def test_batch_and_live_share_slot_edits(self):
        def dispatch(argv):
            return quick.main(argv[argv.index("--")+1:])
        with tempfile.TemporaryDirectory() as folder,redirect_stdout(StringIO()) as log, \
                patch("native.build",return_value=()),patch("native.execute",side_effect=fake_sdk) as sdk, \
                patch("session.Session"),patch("session.client.main",side_effect=dispatch):
            batch,live=[Path(folder)/k for k in ("batch","live")]
            quick.main(["--do",COMMAND,"--then",EDIT,"--out",str(batch),"--step","--execute"])
            self.assertEqual(plate.previous(batch/"r01")[1]["slotW"],10)
            self.assertEqual(plate.previous(batch/"r02")[1]["slotW"],12)
            with patch("live84.queue.Queue") as inbox,patch("live84.threading.Thread"),patch("live84.sys.stdin"):
                inbox.return_value.get.side_effect=["查槽1","槽移到(12,-8)，槽长加4",":q"]
                quick.main(["--live","--out",str(live),"--execute","--","--plate",*BASE,*SLOT])
            self.assertIn("(0,0)总长44宽12沿X",log.getvalue())
            self.assertFalse((live/"r02").exists())
            self.assertIn("(12,-8)总长48宽12沿X",words.summary(live/"r03","槽1"))
            self.assertEqual(sdk.call_count,4)

    @patch("native._LOCAL_CODEC","cp936")
    def test_final_only_handoff_resume_and_guard(self):
        with tempfile.TemporaryDirectory() as folder,redirect_stdout(StringIO()), \
                patch("native.build",return_value=()),patch("native.execute",side_effect=fake_sdk) as sdk:
            base,copy,edit=[Path(folder)/k for k in ("base","copy","edit")]
            quick.main(["--do",COMMAND,"--then",EDIT,"--final-only","--step","--out",str(base),"--execute"])
            bundle=handoff83.Bundle(base)
            self.assertIn("--plate",bundle.inspect())
            bundle.export(copy)
            self.assertIn("(0,53)总长54宽12沿X",words.summary(copy,"槽1"))
            index=StringIO()
            with redirect_stdout(index):
                quick.main(["--index",str(copy/"pack"),"--focus","槽1"])
                quick.main(["--next",str(copy),"--do","查看槽1"])
            self.assertEqual(index.getvalue().count("(0,53)总长54宽12沿X"),2)
            quick.main(["--next",str(copy/"pack"),"--do","槽宽减2，槽上移2",
                        "--then","槽长减6","--final-only","--execute","--out",str(edit)])
            self.assertEqual(plate.previous(edit)[1],plan(*MIX)["values"])
            self.assertEqual(plate.previous(copy)[1]["slotL"],54)
            with self.assertRaises(ValueError):
                plan("--next",str(copy),"--set","slotAxis=1")
            with self.assertRaises(ValueError):
                plan("--next",str(copy),*SLOT)
            with self.assertRaisesRegex(ValueError,"第 2 步"):
                quick.main(["--do",COMMAND,"--then","槽下移16","--then","槽上移16","--final-only"])
            self.assertEqual(sdk.call_count,2)
            path=edit/"verified.json"
            report=json.loads(path.read_text("utf-8"))
            report["parts"]["Plate90"]["nominal"]["slot_ends"]["slotB"]["radius_mm"]=99
            path.write_text(json.dumps(report),encoding="utf-8")
            with self.assertRaises(ValueError):
                plate.previous(edit)


if __name__=="__main__":
    unittest.main()
