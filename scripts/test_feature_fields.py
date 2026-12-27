"""Synthetic history rows only. Never starts CAD or touches a native file."""
import unittest

import feature_fields as ff


def sample(stage="nominal",value=10,volume=3500,mode="evaluated"):
    return [
        ["field_head",stage,"2","FtFillet2","圆角1",mode,"0"],
        ["field_value",stage,"2","6","半径","mm",str(value),"1"],
        ["field_value",stage,"2","3","选项","number","2","0"],
        ["field_body",stage,"7",str(volume)],
    ]


class FeatureFieldsTests(unittest.TestCase):
    def test_reopen_probe(self):
        rows=sample()+sample("after",8,3550)
        records=ff.parse_fields(rows)
        self.assertEqual(ff.brief(records),"2 圆角1  半径[6]=10mm")
        self.assertEqual(ff.select(records,2,2,"圆角1"),records)
        self.assertEqual(ff.select(records,1),[])
        self.assertEqual(ff.select(records,2,3),[])
        change=ff.target(records,6,8)
        self.assertEqual(ff.verify_trial(rows,change)["volumes_mm3"],[3500.,3550.])
        code=ff.header("test.Z3PRT",lambda s:repr(s),2,2,change)
        self.assertIn("wantedOrder=2",code)
        self.assertIn("wantedField=6",code)

    def test_cached_and_unavailable(self):
        rows=sample(mode="cached")
        r=ff.parse_fields(rows)
        self.assertIn("上次求值",ff.brief(r))
        with self.assertRaises(ValueError):ff.target(r,6,8)
        r=ff.parse_fields([["field_head","nominal","3","FtAllExt","","unavailable","-1"]])
        self.assertIn("无法读取",ff.brief(r))

    def test_refuse(self):
        records=ff.parse_fields(sample())
        for inputs in [(records*2,6,8),(records,3,8),(records,6,10),(records,6,-1)]:
            with self.assertRaises(ValueError):ff.target(*inputs)
        change=ff.target(records,6,8)
        for rows in (sample("after",8,3500),sample("after",7,3600)):
            with self.assertRaises(ValueError):ff.verify_trial(sample()+rows,change)
        with self.assertRaises(ValueError):ff.parse_fields(sample(value="nan"))
        with self.assertRaises(ValueError):ff.parse_fields(sample()[1:])


if __name__=="__main__":
    unittest.main()
