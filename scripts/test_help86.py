"""Offline command discovery through the shared local entry."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import client


class Help86Tests(TestCase):
    def call(self, *args, rc=0):
        stream = StringIO()
        with redirect_stdout(stream), redirect_stderr(stream), patch("native.build", side_effect=AssertionError):
            try:
                code = client.main(["--", "--brief", *args])
            except SystemExit as exc:
                code = exc.code
        reply = stream.getvalue().strip()
        self.assertEqual(code, rc, reply)
        self.assertEqual(len(reply.splitlines()), 1)
        return reply

    def test_help_never_resolves_a_job(self):
        with patch("flow86.latest", side_effect=AssertionError):
            guide = self.call("--index")
            self.assertLess(len(guide), 400)
            for word in ("--name", "--on", "--next", "--then", "--hybrid", "--append", "--import", "--fit"):
                self.assertIn(word, guide)
            for cmd, word in (("--index","--then"), ("--do","--final-only"), ("--on","--append"),
                              ("--next","--do"), ("--hybrid","入口"), ("--append","平底沉孔")):
                self.assertIn(word, self.call(cmd, "-h"))
                self.assertIn(word, self.call(cmd, "--help"))

    def test_index_with_directory_still_reads_its_record(self):
        path = Path(self.enterContext(TemporaryDirectory()))
        (path/"chain86.json").write_text("{}", encoding="utf8")
        with patch("chain86.summary", return_value="定位孔 D5"):
            self.assertEqual(self.call("--index", str(path)), "OK 定位孔 D5")
        self.assertIn("作业目录", self.call("--index", str(path/"missing"), rc=1))

    def test_examples_preview_and_keep_shape_errors(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        part = root/"单件.stp"
        part.write_bytes(b"ISO-10303-21;\nEND-ISO-10303-21;")
        add = ["--on", str(part), "--do"]
        name = ["--name", "定位孔"]
        hole = "顶面 局部(18,0) D5通孔"
        self.assertIn("预览", self.call(*add, hole, *name))
        self.assertIn("编号12", self.call(*add, hole+" 编号12", *name, rc=1))
        self.assertIn("--append", self.call("--do", hole, rc=1))
        self.assertIn("最大直径", self.call("--do", "法兰盘，外径88，厚10，最大直径100", rc=1))
        self.assertIn("预览", self.call("--do", "外径120的法兰盘，厚18，中心孔40"))
        self.assertIn("2 步", self.call("--do", "新建原生止口盘", "--then", "中心孔改为34"))
        self.assertEqual(list(root.iterdir()), [part])

    def test_hybrid_hint_and_example(self):
        for words in ("做一个圆转方接头", "入口160×100，出口直径90，长180"):
            self.assertIn("--hybrid", self.call("--do", words, rc=1))
        args = ["--hybrid", "--say", "入口160×100，出口直径90，长180，壁厚3"]
        self.assertIn("末版壁厚 4", self.call(*args, "--then", "壁厚4"))
        self.assertIn("高度70", self.call(*args, "--then", "高度70", rc=1))
