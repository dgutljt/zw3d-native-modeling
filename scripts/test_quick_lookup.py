"""Small offline tests. No CAD installation or real model is needed."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quick_lookup import affected_variables, list_drivers, resolve_driver, resolve_key, resolve_part


def _driver(x):
    return dict(value=x, expression=f"{x}.mm", editable_mm=True, sdk_type=[0, 1, 1])


class QuickLookupTests(unittest.TestCase):
    def test_shallow_lookup_and_aliases_without_opening_parts(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            part = root / "XH_PlateA.Z3PRT"
            part.write_bytes(b"one")
            (root / "nested").mkdir()
            (root / "nested" / part.name).write_bytes(b"ignored")
            (root / "XH_PlateA.stp").write_bytes(b"ignored")
            self.assertEqual(resolve_part(root), part)
            (root / "XI_SealPlate01A.Z3PRT").write_bytes(b"two")
            with patch.object(Path, "open", side_effect=AssertionError("unexpected file read")):
                for query in ("xh_platea.z3prt", "XH_PlateA", "PlateA"):
                    self.assertEqual(resolve_part(root, query), part)
                self.assertEqual(resolve_part(part), part)
                self.assertEqual(resolve_part(root, "近侧板", {"近侧板": "xh_platea"}), part)
                for query in (None, "plate", "PlateA.Z3PRT", "../XH_PlateA", ""):
                    with self.assertRaises(ValueError):
                        resolve_part(root, query)
                with self.assertRaises(ValueError):
                    resolve_part(root, "近侧板", {"近侧板": "PlateA"})
                with self.assertRaises(ValueError):
                    resolve_part(root, "XH_PlateA", {"xh_plateA": "XI_SealPlate01A"})

    def test_exact_keys_and_conflicts(self):
        variables = {"DiaII": _driver(122), "DiaIII": _driver(172)}
        self.assertEqual(resolve_driver(variables, "diaiii"), "DiaIII")
        self.assertEqual(resolve_driver(variables, "孔径", {"孔径": "diaIII"}), "DiaIII")
        for query, aliases in [("Dia", None), ("diaii", {"DiaII": "DiaIII"}),
                               ("D", {"D": "DiaII", "d": "DiaIII"})]:
            with self.assertRaises(ValueError):
                resolve_driver(variables, query, aliases)
        variables["diaiii"] = _driver(171)
        with self.assertRaises(ValueError):
            resolve_driver(variables, "DiaIII")
        self.assertEqual([r["name"] for r in list_drivers(variables)], ["DiaII"])

    def test_hints_formulas_and_unconfirmed_units_cannot_grant_writes(self):
        for changed in [dict(sdk_type=[0, 1, True]), dict(sdk_type=[0, 1, 2]),
                        dict(sdk_type=None), dict(editable_mm=1), dict(editable_mm=False),
                        dict(expression=None), dict(expression="D/2"), dict(expression="20 cm"),
                        dict(expression="19.mm"), dict(value=float("nan")), dict(value=True)]:
            variables = {"R": dict(_driver(20), **changed)}
            with self.subTest(change=changed):
                self.assertEqual(resolve_key(variables, "r"), "R")
                self.assertFalse(list_drivers(variables))
                with self.assertRaises(ValueError):
                    resolve_driver(variables, "r")

    def test_compact_ranking_and_transitive_references(self):
        variables = {"D": _driver(42), "D1": _driver(50), "PilotLen": _driver(4.62),
                     "bZ02": dict(expression="D+PilotLen"), "草图1_d2": dict(expression="bZ02"),
                     "bZ04": dict(expression="PilotLen+0.35"), "草图1_d4": dict(expression="bZ04")}
        self.assertEqual(list_drivers(variables, 1),
                         [dict(name="PilotLen", value_mm=4.62, affected_count=4)])
        self.assertEqual(len(list_drivers(variables, None)), 3)
        self.assertEqual(affected_variables(variables, "pilotlen"),
                         ["bZ02", "bZ04", "草图1_d2", "草图1_d4"])
        self.assertEqual(affected_variables(variables, ["D", "PilotLen"]),
                         affected_variables(variables, "PilotLen"))
        self.assertEqual(affected_variables(variables, "D1"), [])


if __name__ == "__main__":
    unittest.main()
