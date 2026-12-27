"""One-shot input framing. No file creation, converters or CAD processes."""
from pathlib import Path
import unittest
from unittest.mock import patch

import batch_args98 as batch
import example97


PAIR = ["--example","10","--also","--do","原生参数板80×60×8，通孔(0,0)D10"]


class BatchArgsTests(unittest.TestCase):
    def test_preview_and_execute(self):
        original = list(PAIR)
        expected = [(example97.expand(PAIR[:2]),None),(PAIR[3:],None)]
        self.assertEqual(batch.prepare(PAIR),(None,False,False,expected))
        self.assertEqual(PAIR,original)
        with patch("os.path.lexists",return_value=False):
            args = ["--out","新作业","--step","--execute",*PAIR]
            self.assertEqual(batch.prepare(args),(Path("新作业").absolute(),True,True,expected))
        with self.assertRaises(ValueError):
            batch.prepare(["--out",str(Path.cwd()),"--execute",*PAIR])

    def test_only_single_gallery_entries(self):
        out,execute,step,items = batch.prepare(["--step","--example","6.1","--also","--example","9"])
        self.assertEqual((out,execute,step),(None,False,True))
        for command,notice in items:
            self.assertEqual(command[0],"--dxf")
            self.assertTrue(command[1].startswith(":demo-"))
            self.assertNotIn("--step",command)
            self.assertIsNone(notice)
        for id_ in ("01","10.2","9.3","1.2","--execute","x.py"):
            with self.subTest(id_=id_),self.assertRaisesRegex(ValueError,"第3件"):
                batch.prepare([*PAIR,"--also","--example",id_])

    def test_convert_each_file_once(self):
        first = ["--from-step","毛坯.stp","--ocp-dir","OCP","--ocp-python","python.exe"]
        second = ["--design-file","零件.txt"]
        results = [(["--do","板"],"沿原坐标",None),(["--do","轴"],"由设计文字重建",None)]
        with patch("turn_cli94.prepare",side_effect=results) as convert:
            items = batch.prepare([*first,"--also",*second])[-1]
        self.assertEqual([call.args[0] for call in convert.call_args_list],[first,second])
        self.assertEqual(items,[(command,note) for command,note,_ in results])
        with patch("turn_cli94.prepare",side_effect=ValueError("不能转换")),self.assertRaisesRegex(
                ValueError,"第3件 不能转换"):
            batch.prepare([*PAIR,"--also",*first])

    def test_bad_groups_stop_before_conversion(self):
        cases = [[],["--do"],["--do",""],["--do","甲\n乙"],["--do","run.PY"],
                 ["--do","板 --out 作业"],["--do=板"],["--dxf","例.dxf"],["--batch",*PAIR],
                 ["--live","--execute"],["--example","1.2"],["--do","甲","--then","乙"],
                 ["--do","板","--step"],["--do","板","--execute"],["--example","3","--out","件"],
                 ["--design-file","件.txt","--ocp-dir","lib"],["--from-step","a.stp","--ocp-dir=x"],
                 ["--from-step","a.stp","--ocp-dir","lib","--ocp-dir","lib"],
                 ["--from-step","a.stp","--sketch","a.svg"],["--from-step","a.stp","--plugin","x"]]
        with patch("turn_cli94.prepare") as convert:
            for group in cases:
                with self.subTest(group=group),self.assertRaises(ValueError):
                    batch.prepare(["--from-step","a.stp","--also",*group])
            convert.assert_not_called()

    def test_bounds_and_prefix(self):
        dozen = ["--do","甲"]+["--also","--do","乙"]*11
        self.assertEqual(len(batch.prepare(dozen)[-1]),12)
        for args in ([],PAIR[:2],[*dozen,"--also","--do","末件"],["--also",*PAIR],
                     ["--execute",*PAIR],["--out","新目录",*PAIR],["--step","--step",*PAIR],
                     ["--out=新目录","--execute",*PAIR],["--exec",*PAIR]):
            with self.subTest(args=args),self.assertRaises(ValueError):
                batch.prepare(args)


if __name__=="__main__":
    unittest.main()
