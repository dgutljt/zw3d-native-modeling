"""Read-only starting point for a live session. Never publish the source as a round."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import os
from pathlib import Path

from assembly import digest, require
from client_config import _absolute
from flow86 import latest
from handoff83 import Bundle


HELP = "基版先用 :try 修改要求，:apply 应用，:cancel 放弃，:i 查结构，:q 退出"


class Base:
    def __init__(self, value, output):
        require(value and not value.startswith("-") and value.isprintable(), "--next 请指定完整作业或交接目录")
        root = _absolute(Path(value).absolute(), "基版")
        require(root.is_dir(), "基版需为已保存的作业目录")
        if root.name.casefold()=="pack" and (root.parent/"verified.json").is_file():
            root = root.parent
        if output is not None:
            require(not _absolute(output.absolute(), "--out").is_relative_to(root),
                    "请在基版作业之外指定新目录")
        self.root = root
        self.job, self.summary, self.stamp = self._read()

    def _read(self):
        root = _absolute(self.root, "基版")
        sequence = _absolute(root/"sequence86.json", "批次记录")
        job = _absolute(Path(latest(root)), "基版")
        require(not os.path.lexists(job/"sequence86.json") and
                (job == root or not any(os.path.lexists(root/f) for f in ("handoff.json","verified.json"))),
                "请指定唯一基版，不能混用交接与批次记录")
        proof = _absolute(job/"verified.json", "基版记录")
        require(proof.is_file() and 0 < proof.stat().st_size <= 8_000_000, "基版缺少有效的成功记录")
        manifest = _absolute(job/"handoff.json", "交接记录")
        if os.path.lexists(manifest):
            require(manifest.is_file() and manifest.stat().st_size <= 8_000_000, "交接记录有误")
        try:
            bundle = Bundle(job)
            summary = bundle.inspect().rsplit("｜续改 ",1)[0]
            require(bundle.root==job and not bundle.query_only, "请指定已通过核验的单件基版")
        except (OSError,LookupError,TypeError,AttributeError,ArithmeticError,RecursionError) as exc:
            raise ValueError("请核对原生件、作业记录和交接版本") from exc
        # Handoffs intentionally omit optional STEP exports and build artifacts.
        # Only pin continuation data, the actual proof and the entry used to reach it.
        stamp = (digest(sequence) if job!=root else None, digest(proof),
                 digest(manifest) if manifest.is_file() else None, bundle.kind, bundle.files)
        return job, summary, stamp

    def check(self):
        require(self._read()==(self.job,self.summary,self.stamp), "基版记录或入口已变更，请重新选择")

    def query(self, args):
        import quick
        self.check()
        output = StringIO()
        with redirect_stdout(output),redirect_stderr(output):
            rc = quick.main(args)
        require(rc in (None,0), "无法查询基版")
        return output.getvalue().strip()
