"""Serial batch contract. A failed preview must not create jobs or open CAD."""
import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import batch98
import session
import quick


class BatchTests(TestCase):
    def setUp(self):
        self.log = self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()/"批处理"
        self.real = ["--batch","--step","--out",str(self.root),"--execute"]
        self.tasks = ["--example","10","--also","--example","9","--also","--example","30"]

    def test_all_gallery_openers(self):
        with patch.object(session,"Session",side_effect=AssertionError):
            for first in (1,11,21):
                opts = []
                for j in range(first,first+10):
                    if opts:
                        opts.append("--also")
                    opts.extend(["--example",str(j)])
                self.assertEqual(quick.main(["--batch","--step",*opts]),0)
        self.assertIn("预览 10 件",self.log.getvalue())

    def test_last_invalid_stops_before_start(self):
        with patch.object(session,"Session",side_effect=AssertionError),self.assertRaisesRegex(ValueError,"第4件"):
            quick.main(self.real+self.tasks+["--also","--do","不要猜尺寸"])
        self.assertFalse(self.root.exists())

    def build(self, controller, host, message, capture):
        argv,out = session.request(message)
        self.assertEqual(argv.count("--step"),1)
        self.assertTrue(out.is_relative_to(self.root))
        (out/"pack").mkdir(parents=True)
        (out/"verified.json").write_text("{}",encoding="utf8")
        for suffix in ("Z3PRT","stp"):
            (out/"pack"/("零件."+suffix)).write_text("sample",encoding="utf8")
        controller.jobs = 1

    def test_one_session_one_folder_per_part(self):
        with patch.object(session,"Session") as launch,patch.object(session,"invoke",side_effect=self.build) as invoke:
            self.assertEqual(quick.main(self.real+self.tasks),0)
        launch.assert_called_once()
        launch.return_value.close.assert_called_once()
        self.assertEqual(invoke.call_count,3)
        data = json.loads((self.root/"batch98.json").read_text("utf8"))
        self.assertEqual([r["folder"] for r in data["parts"]], ["p01","p02","p03"])
        self.assertFalse((self.root/"sequence86.json").exists())

    def test_stop_and_close_on_failure(self):
        def fail(controller,host,message,log):
            if "--dxf" in message["argv"]:
                raise RuntimeError("中断")
            self.build(controller,host,message,log)
        with patch.object(session,"Session") as launch,patch.object(session,"invoke",side_effect=fail):
            with self.assertRaisesRegex(ValueError,"第2件停止，已完成1件"):
                batch98.main(self.real[1:]+self.tasks)
        launch.return_value.close.assert_called_once()
        self.assertTrue((self.root/"p01"/"verified.json").exists())
        self.assertFalse((self.root/"p03").exists())
        self.assertFalse((self.root/"batch98.json").exists())

    def test_close_failure_no_success_record(self):
        with patch.object(session,"Session") as launch,patch.object(session,"invoke",side_effect=self.build):
            launch.return_value.close.side_effect = RuntimeError("close failure")
            with self.assertRaisesRegex(RuntimeError,"close failure"):
                batch98.main(self.real[1:]+self.tasks)
        self.assertFalse((self.root/"batch98.json").exists())

    def test_batch_final_is_not_a_json_session_option(self):
        cmd = ["--do","原生参数板80×60×8","--then","板厚加2","--final-only"]
        with self.assertRaises((ValueError,RuntimeError)):
            session.request({"argv":cmd})
        with self.assertRaises((ValueError,RuntimeError)):
            session.request({"argv":cmd,"batch_final":True})
        self.assertEqual(session.request({"argv":cmd},batch_final=True),(cmd,None))
        for args in [cmd[:-1], cmd+["--final-only"],cmd+["--execute"],cmd+["--name","甲"],
                     ["--do","甲","--then","--execute","--final-only"],
                     ["--dxf","local.dxf",*cmd[2:]],["--next","x",*cmd],
                     ["--do","甲","--then=乙","--final-only"],cmd+["--step","--step"]]:
            with self.subTest(args=args),self.assertRaises((ValueError,RuntimeError)):
                session.request({"argv":args},batch_final=True)

    def test_preset_family_and_user_revision(self):
        with patch.object(session,"Session",side_effect=AssertionError):
            quick.main(["--batch","--example","10.2","--then","孔1沉孔直径改为14",
                        "--also","--example","9.3","--also","--example","30.4"])
        self.assertIn("预览 3 件",self.log.getvalue())
        self.assertIn("沉孔直径14",self.log.getvalue())
        self.assertIn("仅建末版",self.log.getvalue())

    def test_family_is_not_an_independent_part(self):
        with patch.object(session,"Session",side_effect=AssertionError),self.assertRaisesRegex(ValueError,"第2件"):
            quick.main(self.real+["--example","10","--also","--do","零件衬套;材料45钢;轴套内径20、30壁厚4长30"])
        self.assertFalse(self.root.exists())
