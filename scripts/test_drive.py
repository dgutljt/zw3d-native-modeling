"""Offline synthetic matrix tests. No SDK or model needed."""
import csv
import json
import math
from pathlib import Path
import tempfile
import unittest

import drive


def pose(j, delta):
    a = math.radians([177.,-172.5][j]+delta)
    c,s = math.cos(a),math.sin(a)
    return (c,-s,0,10+90*j,s,c,0,20,0,0,1,3*j)


def receipt(p):
    z = [p[k]["teeth"] for k in drive.ROLES]
    def rows(tag,i,d):
        for j,angle in enumerate((d,-d*z[0]/z[1])):
            yield [tag,str(i),str(j),*map(str,pose(j,angle))]
    for i in range(p["steps"]+1):
        yield from rows("trace",i,p["driver_deg"]*i/p["steps"])
    for i,d in enumerate(p["probe_driver_deg"]):
        yield from rows("sample",i,d)
        yield ["interference",str(i),"0","0"]
    yield from rows("reset",0,0)


class DriveTests(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads((Path(__file__).parent.parent/"assets/drive.json").read_text("utf-8"))
        self.start = [pose(j,0) for j in range(2)]

    def test_bidirectional(self):
        for rpm in (120,-180):
            p = drive.plan(dict(self.spec,rpm=rpm,turns=2.5,center_mm=90))
            rows = list(receipt(p))
            stats,data = drive._trace(p,self.start,rows)
            self.assertAlmostEqual(stats["measured_rpm"]["driver"],rpm)
            self.assertAlmostEqual(stats["measured_rpm"]["driven"],-rpm/2)
            self.assertAlmostEqual(stats["measured_driven_per_driver"],-.5)
            self.assertEqual(stats["frames"],49)
            self.assertEqual(data[0][6:8],["",""])
            self.assertAlmostEqual(data[-1][1],150/abs(rpm))
            self.assertAlmostEqual(data[-1][4],math.copysign(900,rpm))
            self.assertAlmostEqual(data[-1][5],-math.copysign(450,rpm))
            self.assertEqual(len(drive._interference(p,rows)),5)
            self.assertAlmostEqual(abs(p["probe_driver_deg"][2]),7.5)

    def test_bad_inputs(self):
        for bad in (dict(rpm=0),dict(turns=-1),dict(steps=2),dict(steps=True),
                    dict(check_interference=1),dict(center_mm=float("nan")),
                    dict(driven=self.spec["driver"]),dict(root="../pair.Z3ASM"),
                    dict(driven=dict(file="B.Z3PRT",teeth=0)),dict(units="rad")):
            with self.assertRaises(ValueError):
                drive.plan(dict(self.spec,**bad))

    def test_detect_drift_and_collisions(self):
        p = drive.plan(self.spec)
        for n,j,v in [(0,6,"10.01"),(3,4,"0.1"),(1,7,"nan"),(-1,14,"3.02")]:
            rows = list(receipt(p))
            rows[n][j]=v
            with self.assertRaises(ValueError):
                drive._trace(p,self.start,rows)
        rows = list(receipt(p))
        with self.assertRaises(ValueError):
            drive._trace(p,self.start,rows[:-2])
        row = next(v for v in rows if v[0]=="interference")
        row[-2:] = ["1","0.016"]
        with self.assertRaises(ValueError):
            drive._interference(p,rows)

    @unittest.skipUnless(__import__("os").name=="nt","Assembly logs use absolute Windows paths")
    def test_reopen_and_restore(self):
        with tempfile.TemporaryDirectory() as temp:
            f = Path(temp).resolve()
            src,run = f/self.spec["pack"],f/"sdk"
            src.mkdir(parents=True)
            for name in [self.spec["root"], *(self.spec[r]["file"] for r in drive.ROLES)]:
                (src/name).write_bytes(b"unit-test")
            spec = f/"drive.json"
            spec.write_text(json.dumps(self.spec),encoding="utf8")
            p = drive.prepare(spec,run)
            pack = run/"pack"
            root = p["root"]
            rows = list(receipt(p))+[["assembly",root,"2"],["active",root,str(pack)]]
            for j,k in enumerate(drive.ROLES):
                name = p[k]["file"]
                uid = str(24+j)
                m = list(map(str,self.start[j]))
                path = str(pack/name)
                rows += [["initial",str(j),name,uid,"1",*m],
                         ["active",name,str(pack)],["body",name,"1","0","400"],
                         ["local",root,uid,name,"0","1","0","0","0","0","2",path,*m],
                         ["world","-1/1/"+uid,name,"0","0","2",path,*m],
                         ["mates",root,uid,"0","0"],["display",root,uid,name,"Root","0","Root"]]
            rows.append(["end","0"])
            expected={r:list(self.start[j]) for j,r in enumerate(drive.ROLES)}
            p.update(drive.plan(dict(self.spec,initial_matrices=expected)))
            p["initial_matrices"]["driven"]=list(pose(1,0.01))
            with self.assertRaisesRegex(ValueError,"Design pose"):
                drive.verify(p,run,rows)
            p["initial_matrices"]["driven"]=list(pose(1,0))
            result=drive.verify(p,run,rows)
            self.assertTrue(result["source_and_copy_unchanged"])
            self.assertEqual(result["max_design_delta"],0.)
            with (run/"drive.csv").open(encoding="utf-8-sig",newline="") as records:
                self.assertEqual(len(list(csv.DictReader(records))),49)
            (pack/root).write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError,"Modified"):
                drive.verify(p,run,rows)


if __name__=="__main__":
    unittest.main()
