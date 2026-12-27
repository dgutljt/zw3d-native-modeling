"""Offline catalogue, geometry, assignment, evidence and bounded search checks."""
import copy
import json
import math
from pathlib import Path
import unittest

import automatch
import clash
import refit
import standard


def sample(name):
    return json.loads((Path(__file__).resolve().parents[1]/"assets"/(name+".json")).read_text("utf-8"))


class StandardTests(unittest.TestCase):
    def test_catalogue(self):
        rows=standard.find()
        self.assertGreaterEqual(len(rows),500)
        seen=set()
        for r in rows:
            key=r["family"],r["size"],r.get("length_mm")
            self.assertNotIn(key,seen)
            seen.add(key)
            spec={k:v for k,v in r.items() if k in ("family","size","length_mm")}
            result=standard.plan(dict(name="Std",**spec))
            self.assertEqual(result["record"],r)
            self.assertTrue(result["geometry"])
            body=result["body"]
            if result["mode"]=="turn":
                self.assertGreater(body["volume_mm3"],0)
            elif result["mode"]=="features":
                self.assertGreater(body["expected"]["volume_mm3"],0)
            else:
                self.assertEqual(result["mode"],"bearing")
                self.assertGreater(body["ball_volume_mm3"],0)
        self.assertEqual(len(seen),len(rows))

    def test_bolt(self):
        body=standard.plan(sample("standard"))["body"]
        self.assertEqual(body["expected"]["bounds_mm"],[-5,-5,0,5,5,18])
        self.assertAlmostEqual(body["expected"]["volume_mm3"],math.pi*258-37.5*math.sqrt(3))
        cuts=body["steps"]
        self.assertEqual([s["kind"] for s in cuts],[2,2,6])
        self.assertEqual(cuts[2]["args"][0],15)
        self.assertEqual(len(cuts[2]["points"]),6)
        self.assertAlmostEqual(max(p[1] for p in cuts[2]["points"]),2.5)

    def test_nut_seal_and_pin(self):
        nut=standard.plan(sample("standard_nut"))["body"]
        self.assertEqual(len(nut["steps"][0]["points"]),6)
        self.assertAlmostEqual(nut["expected"]["volume_mm3"],(50*math.sqrt(3)-math.pi*9)*5.2)
        seal=standard.plan(sample("standard_seal"))["body"]
        self.assertEqual(seal["steps"][0]["kind"],5)
        self.assertEqual(len(seal["steps"][0]["points"]),4)
        self.assertAlmostEqual(seal["expected"]["volume_mm3"],math.pi**2*(18.64+3.53)*1.765**2)
        pin=standard.plan(sample("standard_pin"))["body"]
        self.assertAlmostEqual(pin["volume_mm3"],75*math.pi)

    def test_lookups(self):
        self.assertEqual(standard.find(family="DGBB",bore_mm=25,od_mm=47)[0]["size"],"6005")
        self.assertEqual(standard.find(family="ACBB",size="7206")[0]["od_mm"],62)
        self.assertEqual(standard.find(family="ISO7089",size="M8")[0]["bore_mm"],8.4)
        self.assertEqual(standard.find(family="AS568",size="210")[0]["width_mm"],3.53)
        for spec in (dict(length_mm=7),dict(length_mm=-1),dict(length_mm=True),
                     dict(size=6),dict(size="M18"),dict(name="../A"),dict(foo=1)):
            with self.assertRaises(ValueError):
                standard.plan({**sample("standard"),**spec})
        s=sample("standard")
        del s["length_mm"]
        with self.assertRaises(ValueError):
            standard.plan(s)

    def test_patterns(self):
        case=dict(kind="axial_split_housing",bolt_z_mm=[-6,6],bolt_d_mm=6,dowel_d_mm=5,
                  bolt_xy_mm=[[10,5],[26,7]],dowel_xy_mm=[[11,17],[22,23]])
        a=automatch.hardware(case,"Bolt6.Z3PRT","Pin5.Z3PRT")
        self.assertEqual([c["xyz_mm"] for c in a],[[10,5,-6],[26,7,-6],[11,17,-6],[22,23,-6]])
        for change in (dict(dowel_d_mm=4.1),dict(bolt_z_mm=[-6,7]),dict(bolt_xy_mm=[[9,3],[10,4]])):
            with self.assertRaises(ValueError):
                automatch.hardware(dict(case,**change),"Bolt6.Z3PRT","Pin5.Z3PRT")
        with self.assertRaises(ValueError):
            automatch.hardware(case,"Bolt6.Z3PRT",None,records={"Bolt6.Z3PRT":{}})

    def test_seats(self):
        case=dict(seat_bores_mm=[42,47],seat_z_mm=[[-18,0],[70,88]],
                  cavity_envelope_xyr_mm=[[0,0,35],[70.08,0,57]])
        pool={"B.Z3PRT":[25,47,12],"A.Z3PRT":[20,42,12],"C.Z3PRT":[20,47,14]}
        layout=automatch.seats(case,pool,[20,25])
        self.assertEqual([c["file"] for c in layout],["A.Z3PRT","B.Z3PRT"]*2)
        self.assertEqual(layout[-1]["xyz_mm"],[70.08,0,76])
        with self.assertRaises(ValueError):
            automatch.seats(case,pool)
        with self.assertRaises(ValueError):
            automatch.seats(case,pool,[20,30])

    def test_journal(self):
        data=dict(nominal=dict(length_mm=37,drivers_mm=dict(sOD1=20,sLen1=16,sOD2=25,sLen2=21)))
        pool={"A.Z3PRT":(20,42,12),"B.Z3PRT":(25,47,12)}
        fit=automatch.journals(data,pool,[dict(segment=1),dict(segment=2,side="end")])
        self.assertEqual([c["xyz_mm"][2] for c in fit],[0,25])
        for requests in ([dict(segment=1,od_mm=45)],[dict(segment=0)],[dict(segment=1)]*2):
            with self.assertRaises(ValueError):
                automatch.journals(data,pool,requests)

    def test_real_gap_required(self):
        pair=["A.Z3PRT","B.Z3PRT"]
        p=clash.plan(dict(root="Fit.Z3ASM",pack="pack",pairs=[pair],clearance_mm=.25))
        self.assertTrue(p["measure_gap"])
        by_id={"-2/1/1":pair[0],"-2/1/2":pair[1]}
        r=["pairStatus",*by_id,"0","0","0","0","0.24"]
        result=clash.evaluate(p,by_id,[r])
        self.assertFalse(result["passed"])
        self.assertEqual(result["issues"][0]["status"],"too_close")
        r[-1]="0.25"
        self.assertTrue(clash.evaluate(p,by_id,[r])["passed"])
        r[-2]="42"
        self.assertEqual(clash.evaluate(p,by_id,[r])["issues"][0]["status"],"unknown")
        for rows in ([],[r,r]):
            with self.assertRaises(ValueError):
                clash.evaluate(p,by_id,rows)

    def test_allowance_is_instance_specific(self):
        a,b="-2/1/1","-2/1/2"
        by_id={a:"Bolt.Z3PRT",b:"Frame.Z3PRT","-2/1/3":"Bolt.Z3PRT"}
        rule=dict(pair=[a,b],max_mm3=5,reason="指定座孔过盈")
        p=clash.plan(dict(pack="pack",root="Fit.Z3ASM",pairs=[[a,b]],allow=[rule]))
        r=["pairStatus",b,a,"0","1","5","-1","-1"]
        self.assertEqual(clash.evaluate(p,by_id,[r])["accepted_pairs"],1)
        r[5]="5.01"
        self.assertEqual(clash.evaluate(p,by_id,[r])["issues"][0]["status"],"interference")
        r[3]="-152"
        self.assertFalse(clash.evaluate(p,by_id,[r])["passed"])
        rule["pair"][0]=by_id[a]
        with self.assertRaises(ValueError):
            clash.evaluate(p,by_id,[r])

    def test_bounded_refit(self):
        spec=sample("refit")
        p=refit.plan(spec)
        original=copy.deepcopy(p)
        moved=refit._trial(p,1)["assemblies"][0]["components"]
        self.assertEqual(moved[0]["matrix"][11],0)
        self.assertEqual(moved[1]["matrix"][11],39)
        self.assertEqual(p,original)
        with self.assertRaises(ValueError):
            refit._trial(p,2)
        for change in (dict(component=0),dict(max_steps=9),dict(axis=[2,0,0]),dict(step_mm=0)):
            with self.assertRaises(ValueError):
                refit.plan(dict(spec,**change))
        spec["layout"]["assemblies"][0]["components"][1]["mode"]="free"
        with self.assertRaises(ValueError):
            refit.plan(spec)


if __name__=="__main__":
    unittest.main()
