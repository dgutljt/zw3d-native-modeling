"""Offline acceptance tests. Synthetic data only. No CAD or network."""
from copy import deepcopy
import json
import math
from pathlib import Path, PureWindowsPath
import unittest
import sys

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import assembly
import turned


def load_tests(loader, tests, pattern):
    """Run this file's acceptance cases as well as every packaged test_*.py."""
    suite = loader.discover(str(_SCRIPTS), pattern="test_*.py", top_level_dir=str(_SCRIPTS))
    tests.addTests(suite)
    return tests


class Tests(unittest.TestCase):
    def setUp(self):
        self.spec=json.loads((Path(__file__).parent.parent/"assets/sleeve.json").read_text("utf-8"))
        self.new=PureWindowsPath("C:/new/pack")

    def test_sleeve_solid(self):
        for bore in [20,0]:
            self.spec["bore_mm"]=bore
            p=turned.plan(self.spec)
            ref=math.pi*(32**2*18+42**2*8+30**2*12-38*bore**2)/4
            self.assertAlmostEqual(p["volume_mm3"],ref)
            self.assertAlmostEqual(p["trial_volume_mm3"],ref+math.pi*0.9*(32**2-bore**2)/4)
            self.assertEqual([e[0] for e in p["edges"]],[0,0,18,18,26,26,38,38])
            self.assertEqual(p["edges"][-1][2],"sBore/2" if bore else "fix_y")

    def test_bad_input(self):
        for key,value in [("name","../unsafe"),("name","NUL"),("bore_mm",30),
                          ("bore_mm",float("nan")),("segments",[]),("units","inch")]:
            with self.assertRaises(ValueError):
                turned.plan({**self.spec,key:value})
        for value in [-1,0,math.inf,0.0001]:
            with self.assertRaises(ValueError):turned.dimension(value)
        with self.assertRaises(ValueError):
            turned.plan({**self.spec,"segments":[self.spec["segments"][0]]*2})

    def rows(self,root,name):
        eye="1 0 0 0 0 1 0 0 0 0 1 0".split()
        tree="M_总装.Z3ASM"
        file=str(root/name)
        stem=PureWindowsPath(name).stem
        return [
          ["active",tree,str(root)],["active",name,str(root)],["assembly",tree,"1"],
          ["local",tree,"7",name,"0","4","0","0","0","0","2",file,*eye],
          ["display",tree,"7",name,stem,"0",stem],["mates",tree,"7","0","0"],
          ["world","-2/7",name,"0","0","2",file,*eye],["end","0"]]

    def test_migration(self):
        before=self.rows(PureWindowsPath("C:/old/pack"),"Pin.Z3PRT")
        after=self.rows(self.new,"Pin_轴.Z3PRT")
        a=assembly.parse(before)[0]
        def compare(rows):
            b,stats,_=assembly.parse(rows,self.new,{"Pin_轴.Z3PRT":"Pin.Z3PRT"},True)
            self.assertEqual(stats["part_instances"],1)
            return assembly.compare(a,b,1e-8)
        self.assertEqual(compare(after),0)
        cases=[(3,11,"C:/old/pack/Pin_轴.Z3PRT"),(6,10,"1"),(6,10,"nan"),
               (3,9,"1"),(4,6,"Wrong"),(5,4,"2"),(7,1,"1")]
        for row,col,bad in cases:
            r=deepcopy(after)
            r[row][col]=bad
            with self.assertRaises(ValueError):
                compare(r)
        with self.assertRaises(ValueError):compare(after[:-2]+after[-1:])



    def sample(self,name):
        return json.loads((Path(__file__).parent.parent/"assets"/(name+".json")).read_text("utf-8"))

    def test_gear(self):
        import gear
        g=self.sample("gear")
        a,b,c=[gear.plan({**g,"helix_deg":x}) for x in [15,-15,0]]
        self.assertAlmostEqual(a["pitch_mm"],60/math.cos(math.pi/12))
        self.assertAlmostEqual(a["twist_deg"],-b["twist_deg"])
        self.assertGreater(a["twist_deg"],0)
        self.assertEqual(c["twist_deg"],0)
        for bad in [{"teeth":1},{"bore_mm":80},{"helix_deg":50},{"shift":0.5}]:
            with self.assertRaises(ValueError):
                gear.plan({**g,**bad})

    def test_features(self):
        import features
        spec=self.sample("features")
        p=features.plan(spec)
        self.assertEqual(len(p["steps"]),9)
        self.assertEqual(p["drivers_mm"],{"HubBore":20})
        self.assertEqual(p["trial_mm"],{"HubBore":20.1})
        spec["operations"][4]["count"]=0
        with self.assertRaises(ValueError):
            features.plan(spec)

    def test_assembly_plan(self):
        import assemble
        spec=self.sample("assemble")
        p=assemble.plan(spec)
        self.assertEqual(p["expected_nodes"],6)
        self.assertEqual(p["order"],["Pair.Z3ASM","Main.Z3ASM"])
        parent,child=[p["assemblies"][n][1]["matrix"] for n in reversed(p["order"])]
        t=assemble._compose(parent,child)
        self.assertAlmostEqual(t[0],-math.sqrt(.5))
        self.assertEqual(t[3::4],[80,0,45])
        spec["assemblies"][0]["components"][0]["file"]=spec["root"]
        with self.assertRaises(ValueError):
            assemble.plan(spec)

    def test_rename(self):
        import tempfile, rename
        with tempfile.TemporaryDirectory() as t:
            home=Path(t)
            spec=self.sample("rename")
            source=home/spec["source"]
            source.mkdir()
            for name in spec["mapping"]:
                (source/name).write_bytes(b"test-only")
            src=home/"rename.json"
            src.write_text(json.dumps(spec),encoding="utf-8")
            out=home/"out"
            # Windows runners can have an ANSI code page that cannot represent
            # the sample targets. Check the rejection, then exercise the same
            # assembly order and collision rules with representable new names.
            encoding="mbcs" if sys.platform=="win32" else "gbk"
            try:
                "".join(spec["mapping"].values()).encode(encoding)
            except UnicodeEncodeError:
                with self.assertRaises(UnicodeEncodeError):
                    rename.prepare(src,out)
                spec["require_chinese"]=False
                spec["mapping"]={name:f"Renamed{i}{Path(name).suffix}"
                                 for i,name in enumerate(spec["mapping"])}
                src.write_text(json.dumps(spec),encoding="utf-8")
            data=rename.prepare(src,out)
            rows=[["local","Main.Z3ASM","1","Pair.Z3ASM"],
                  ["local","Pair.Z3ASM","2","Demo_阶梯轴套.Z3PRT"]]
            commands,_=rename.operations(data,rows,out)
            self.assertEqual([c[2] for c in commands if c[0]=="edit"],["Pair.Z3ASM","Main.Z3ASM"])
            for bad in ("../主装.Z3ASM","Main.Z3ASM",spec["mapping"]["Pair.Z3ASM"],
                        "错误类型.Z3PRT","MainNew.Z3ASM"):
                spec["require_chinese"]=bad in ("Main.Z3ASM","MainNew.Z3ASM")
                spec["mapping"]["Main.Z3ASM"]=bad
                src.write_text(json.dumps(spec),encoding="utf-8")
                with self.assertRaises(ValueError):
                    rename.prepare(src,home/"invalid")


if __name__=="__main__":
    unittest.main()
