"""Explicit constraints in independent audits. Offline only, no SDK or renderer."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
import json
import sys
import unittest

import assemble
import assembly
import audit
import change_review
from test_change_review import _fake_job


ROOT = "Main.Z3ASM"
PART = "Pin.Z3PRT"
PATH = "-2/55/1"


def _criteria(*items):
    return dict(root=ROOT, pack="pack", required={PART:len(items)}, strict=True,
                expected=[dict(file=PART, **item) for item in items])


def _link(uid="1", code="4", mates=("0","0"), parent=ROOT):
    return (parent, uid, ("0",code,"0","0","0","0","2"), mates)


def _leaf(*state):
    return dict(file=PART, matrix=assemble._placement({}), state=state)


def _typed_example(kind):
    base,child=(ROOT,"9"),(ROOT,"1")
    if kind=="journal":
        mode,ids,ops="2",("0","2","97","174"),[["concentric","97"],["plane","174","0"]]
    else:
        mode,ids,ops="3",("0","1","97"),[["lock","97"]]
    table={"local":{base:("S1.Z3PRT",_link("9","4",ids)[2],()),
                    child:(PART,_link("1",mode,ids)[2],())},
           "mates":{base:ids,child:ids}}
    rows=[["placed",ROOT,"0","9","S1.Z3PRT"],["placed",ROOT,"1","1",PART],*ops]
    return table,rows,{PATH:_leaf(_link("1",mode,ids))}


class AuditModeTests(unittest.TestCase):
    def test_no_implicit_fixed_and_no_claim_from_pose_alone(self):
        rows=[(PART,assemble._placement({}))]
        self.assertTrue(audit.check(_criteria({}),rows)["passed"])
        self.assertTrue(audit.check(_criteria({}),world={PATH:_leaf(_link(code="1"))})["passed"])
        spec=_criteria(dict(mode="fixed"))
        audit.validate(spec)
        result=audit.check(spec,rows)
        self.assertFalse(result["passed"])
        self.assertEqual(result["constraint_checks"][0]["status"],"unverified")

    def test_same_pose_different_mode(self):
        for expected in ("fixed","free","lock","journal"):
            with self.subTest(expected=expected):
                result=audit.check(_criteria(dict(mode=expected)),world={PATH:_leaf(_link())})
                self.assertEqual(result["passed"],expected=="fixed")
                self.assertFalse(result["dof_verified"])
                self.assertEqual(result["constraint_checks"][0]["path"],PATH)

    def test_missing_state_incomplete_mates_and_unknown_mode(self):
        for state in ((),(_link(code="0"),),(_link(mates=()),),(_link(mates=("0","2","3")),)):
            with self.subTest(state=state):
                result=audit.check(_criteria(dict(mode="fixed")),world={PATH:_leaf(*state)})
                self.assertFalse(result["passed"])
                self.assertEqual(result["constraint_checks"][0]["status"],"unverified")
        free=_criteria(dict(mode="free"))
        self.assertTrue(audit.check(free,world={PATH:_leaf(_link(code="1"))})["passed"])
        self.assertFalse(audit.check(free,world={PATH:_leaf(_link(code="1",mates=("0","1","3")))})["passed"])

    def test_mate_type_requires_matching_creation_and_reopen_ids(self):
        for kind in ("journal","lock"):
            with self.subTest(kind=kind):
                table,rows,world=_typed_example(kind)
                spec=_criteria(dict(mode=kind))
                receipt=audit.mate_receipts(table,rows)
                self.assertTrue(audit.check(spec,world=world,receipts=receipt)["passed"])
                for broken in (rows[:-1],rows[1:],rows[:2]+[[rows[2][0],"19"]]+rows[3:]):
                    receipt=audit.mate_receipts(table,broken)
                    result=audit.check(spec,world=world,receipts=receipt)
                    self.assertFalse(result["passed"])
                    self.assertEqual(result["constraint_checks"][0]["reason"],"missing_mate_type_receipt")
                table["mates"][(ROOT,"9")]=("0","0")
                self.assertFalse(audit.mate_receipts(table,rows))

    def test_equal_poses_require_path_for_unique_matching(self):
        second="-2/55/2"
        world={PATH:_leaf(_link()), second:_leaf(_link("2","1"))}
        spec=_criteria(dict(mode="fixed"),dict(mode="free"))
        report=audit.check(spec,world=world)
        self.assertFalse(report["passed"])
        self.assertTrue(all(c["status"]=="unverified" for c in report["constraint_checks"]))
        self.assertIn("ambiguous_occurrence",report["errors"][0])
        spec["expected"][1]["path"]=second
        audit.validate(spec)
        self.assertTrue(audit.check(spec,world=world)["passed"])
        spec["expected"][1]["path"]=PATH
        self.assertFalse(audit.check(spec,world=world)["passed"])
        spec["expected"][1]["path"]="-2/55/99"
        self.assertFalse(audit.check(spec,world=world)["passed"])

    def test_moving_ancestor_requires_explicit_scope(self):
        path=PATH+"/55/1"
        world={path:_leaf(_link(code="1"),_link(parent="Sub.Z3ASM"))}
        spec=_criteria(dict(mode="fixed",path=path))
        result=audit.check(spec,world=world)
        self.assertFalse(result["passed"])
        self.assertEqual(result["constraint_checks"][0]["reason"],"declare_parent_modes")
        spec["expected"][0]["parent_modes"]=["fixed"]
        self.assertFalse(audit.check(spec,world=world)["passed"])
        spec["expected"][0]["parent_modes"]=["free"]
        audit.validate(spec)
        self.assertTrue(audit.check(spec,world=world)["passed"])

    def test_invalid_paths_and_parent_modes(self):
        for spec in (_criteria(dict(path=PATH),dict(path=PATH)),
                     _criteria(dict(path="../elsewhere")),_criteria(dict(path="-2/55")),
                     _criteria(dict(mode="unknown")),_criteria(dict(parent_modes=["fixed"])),
                     _criteria(dict(path=PATH,mode="fixed",parent_modes=["free"]))):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                audit.validate(spec)

    def test_offline_criteria_and_native_verifier_share_mode_check(self):
        # Reuse an archived synthetic session. Mock disk verification and rendering
        # only for the native audit path, keeping its real parser and mode checks.
        with TemporaryDirectory() as tmp:
            work=Path(tmp).resolve()
            old,new=_fake_job(work/"old"),_fake_job(work/"new",bound=True)
            path=work/"criteria.json"
            rows=[s.split("\t") for s in (new/"read.log").read_text("ascii").splitlines()]
            root=Path(r"C:\archive\run")
            for mode in ("fixed","free"):
                spec=_criteria(dict(mode=mode,xyz_mm=[1,0,0]),dict(xyz_mm=[2,0,0]))
                path.write_text(json.dumps(spec),encoding="utf8")
                review=change_review.review(old,new,criteria=path)
                checked=review["criteria"]["result"]
                self.assertEqual(checked["passed"],mode=="fixed")
                self.assertEqual("criteria_failed" in review["review_reasons"],mode=="free")
                info=dict(root=ROOT,criteria=spec,missing_inputs=[])
                with patch.object(assembly,"verify",return_value={}), \
                     patch.dict(sys.modules,views=Mock()),patch("builtins.print"):
                    native=audit.verify(info,root,rows)
                self.assertEqual(native["passed"],checked["passed"])
                self.assertEqual(native["constraint_checks"],checked["constraint_checks"])


if __name__=="__main__":
    unittest.main()
