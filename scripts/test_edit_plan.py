"""Offline tests for planning an edit on a single native-file revision."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import edit_plan


def _row(value,expr,editable=False):
    return dict(value=value,expression=expr,editable_mm=editable,sdk_type=[0,1,1])


class EditPlanTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work=Path(folder.name).resolve()
        self.source=self.work/"Source.Z3PRT"
        self.source.write_bytes(b"synthetic revision 1")
        self.sha=hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.variables={"D":_row(20,"20mm",True),"D1":_row(40,"40",True),
                        "R":_row(10,"D/2"),"草图1_d3":_row(11,"R+1"),
                        "Other":_row(20,"D1/2")}
        self.verified=dict(before=dict(variables=self.variables,features=["FtAllRev"],
                                       bodies=[{}],volume_mm3=500),source_sha256=self.sha)
        self.request=dict(source=self.source.name,name="New",set_mm={"D":24},
                          instances=[dict(part=self.source.name,id=f"root/{i}") for i in range(3)]
                                    +[dict(part="Other.Z3PRT",id="root/other")])

    def plan(self):
        return edit_plan.plan(self.verified,self.request,self.work)

    def test_saved_mm_values_and_invalid_suffixes(self):
        for expr in ("20.mm","20.00.mm","2e1.mm","20 mm"):
            self.variables["D"]=_row(20,expr,True)
            self.assertEqual(self.plan()[0]["status"],"ready")
        for expr in ("19.99.mm","20..mm","20 cm","D1/2.mm","20.mm+1","20.0."):
            self.variables["D"]=_row(20,expr,True)
            self.assertEqual(self.plan()[0]["status"],"blocked")

    def test_preserve_name_requires_explicit_opt_in_and_exact_name(self):
        self.request["name"]="Source"
        with self.assertRaises(ValueError):self.plan()
        self.request["preserve_name"]=True
        _,recipe=self.plan()
        self.assertTrue(recipe["preserve_name"])
        self.assertEqual(recipe["source_sha256"],self.sha)
        for key,value in [("name","Other"),("preserve_name",1)]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                edit_plan.plan(self.verified,{**self.request,key:value},self.work)

    def test_targeted_variables_and_repeated_parts(self):
        p,recipe=self.plan()
        self.assertEqual(p["status"],"ready")
        self.assertEqual(p["affected_variables"],["R","草图1_d3"])
        self.assertEqual(p["predictions"]["草图1_d3"],dict(before=11,predicted=13))
        self.assertEqual(p["affected_instances"],["root/0","root/1","root/2"])
        self.assertFalse(p["geometry_verified"])
        self.assertEqual(recipe["source_sha256"],self.sha)
        self.assertEqual(recipe["set_mm"],{"D":24})

    def test_inventory_flags_cannot_grant_sdk_write(self):
        self.verified=dict(source_sha256=self.sha,
                           rows=[dict(name=k,**v) for k,v in self.variables.items()])
        p,recipe=self.plan()
        self.assertEqual(p["status"],"needs_discovery")
        self.assertEqual(recipe,dict(source=str(self.source),source_sha256=self.sha))
        self.assertEqual(p["predictions"]["R"]["predicted"],12)
        self.verified["rows"].append(self.verified["rows"][0])
        with self.assertRaises(ValueError):self.plan()

    def test_missing_metadata_only_offers_discovery(self):
        del self.variables["D"]["sdk_type"]
        self.assertEqual(self.plan()[0]["status"],"needs_discovery")

    def test_never_modify_expressions_even_with_false_flags(self):
        self.variables["R"]["editable_mm"]=True
        for targets in ({"D":24,"R":12},{"lost":2},{"R":12}):
            self.request["set_mm"]=targets
            p,recipe=self.plan()
            self.assertEqual(p["status"],"blocked")
            self.assertIsNone(recipe)
            self.assertFalse(p["predictions"])

    def test_identity_guard(self):
        self.source.write_bytes(b"revision two")
        with self.assertRaises(ValueError):self.plan()

    def test_wrong_units_out_of_range_or_unchanged(self):
        self.variables["D"]["sdk_type"]=[0,1,2]
        self.assertEqual(self.plan()[0]["status"],"blocked")
        self.request["set_mm"]={"D1":40}
        self.assertEqual(self.plan()[0]["status"],"unchanged")
        for bad in [0,1.0001,float("nan"),-1,True]:
            self.request["set_mm"]={"D1":bad}
            with self.assertRaises(ValueError):self.plan()

    def test_unresolved_functions_cycles_and_wrong_baseline_not_projected(self):
        for expr in ["D+R","__import__('os').getcwd()+D","D/Unknown","D/4"]:
            self.variables["R"]["expression"]=expr
            p,_=self.plan()
            self.assertEqual(set(p["unprojected_variables"]),{"R","草图1_d3"})
            self.assertFalse(p["predictions"])

    def test_cli_creates_recipe_once(self):
        source=self.work/"evidence.json"
        source.write_text(json.dumps(self.verified),"utf-8")
        req=self.work/"request.json"
        req.write_text(json.dumps(self.request),"utf-8")
        out=self.work/"new"
        with redirect_stderr(io.StringIO()),redirect_stdout(io.StringIO()):
            args=[str(source),str(req),"--out",str(out)]
            self.assertEqual(edit_plan.main(args),0)
            self.assertEqual(edit_plan.main(args),1)
        self.assertEqual({p.name for p in out.iterdir()},{"edit.json","plan.json"})
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(),self.sha)

    @unittest.skipUnless(sys.platform=="win32","edit.prepare uses the Windows model code page")
    def test_same_name_is_a_separate_hash_bound_copy(self):
        import edit
        self.request.update(name="Source",preserve_name=True)
        _,recipe=self.plan()
        path=self.work/"recipe.json"
        stage=self.work/"stage"
        path.write_text(json.dumps(recipe),"utf-8")
        ready=edit.prepare(path,stage)
        self.assertTrue(ready["preserve_name"])
        self.assertFalse((stage/"source"/self.source.name).samefile(self.source))
        self.assertFalse(any((stage/"pack").iterdir()))
        for key in ("source_sha256","preserve_name"):
            path.write_text(json.dumps({k:v for k,v in recipe.items() if k!=key}),"utf-8")
            with self.assertRaises(ValueError):edit.prepare(path,self.work/key)
            self.assertFalse((self.work/key).exists())

    @unittest.skipUnless(sys.platform=="win32","edit.prepare uses the Windows model code page")
    def test_edit_preparation_checks_fingerprint_for_both_recipes(self):
        import edit
        for i in range(2):
            if i==1:
                self.variables["D"].pop("sdk_type")
            _,recipe=self.plan()
            path=self.work/f"recipe{i}.json"
            path.write_text(json.dumps(recipe),"utf-8")
            stage=self.work/f"stage{i}"
            ready=edit.prepare(path,stage)
            self.assertEqual(ready["source_sha256"],self.sha)
            self.assertEqual(ready["set_mm"],{"D":24.0} if not i else {})
            self.source.write_bytes(b"changed after planning")
            rejected=self.work/f"wrong{i}"
            with self.assertRaisesRegex(ValueError,"Source changed"):
                edit.prepare(path,rejected)
            self.assertFalse(rejected.exists())
            self.source.write_bytes(b"synthetic revision 1")


if __name__=="__main__":
    unittest.main()
