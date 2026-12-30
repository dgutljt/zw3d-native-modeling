"""Optional local ZW3D MCP tools. The CLI owns every native session and its guards."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import unicodedata

HERE = Path(__file__).resolve().parent
if sys.path[:1] != [str(HERE)]:
    sys.path.insert(0, str(HERE))

import client_config
from doctor import entry_version


def workspace(value):
    if value is None:
        return None
    root = client_config._absolute(value, "--workspace")
    if not root.is_dir() or root == root.parent or root.is_relative_to(HERE.parent):
        raise ValueError("--workspace 需要已存在、位于技能之外的本机短目录")
    return root


def _tool(name, description, **params):
    required = [k for k in params if k not in ("edit", "then")]
    schema = dict(type="object", properties=params, additionalProperties=False)
    if required:
        schema["required"] = required
    return dict(name="zw3d_"+name, description=description, inputSchema=schema)


_TEXT = dict(type="string", minLength=1, maxLength=512)
_YES = dict(type="boolean", const=True)
_THEN = dict(type="array", items=_TEXT, minItems=1, maxItems=8)
READ = [
    _tool("check", "只查本机预览与原生工具，不启动中望。"),
    _tool("preview", "中文预览新件，then 可追加改型。不写入。", instruction=_TEXT, then=_THEN),
]
NATIVE = [
    _tool("preview", "中文预览新件，改当前件加 edit=true。then 可追加改型。", instruction=_TEXT,
          edit=dict(type="boolean"), then=_THEN),
    _tool("create", "获用户授权新建单件，confirm=true。结束上件后再新建。", instruction=_TEXT, confirm=_YES),
    _tool("modify", "获用户授权续改当前件，confirm=true。另存，保留原件。", instruction=_TEXT, confirm=_YES),
    _tool("query", "查询当前件结构和尺寸。"),
    _tool("export", "结束当前会话，核对并交付末版 Z3PRT 和可用的 STEP。"),
]


def _instruction(value):
    if type(value) is not str or not 1 <= len(value) <= 512 or not value.isprintable():
        raise ValueError("请提供单行中文建模要求，最多 512 字")
    text = unicodedata.normalize("NFKC", value).strip()
    if (not text or text.startswith(("-", ":", "查", "索引", "看结构"))
            or text in ("结束", "退出") or "--" in text):
        raise ValueError("只写建模要求，不加命令、开关或控制字符")
    return value.strip()


def _safe(line):
    # Do not send absolute tool paths, diagnostics or arbitrary log content to the client.
    if re.search(r"(?i)[a-z]:[\\/]|\\\\|(?:^|\s)/(?:home|tmp|Users|var|mnt)/", line):
        return "请在本机查作业记录或用 client.py --check 检查环境"
    return " ".join(line.split())[:560]


def _offline(args):
    import client
    out = StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        rc = client.main(["--", "--brief", *args])
    result = _safe(out.getvalue())
    if rc or not result.startswith("OK "):
        raise ValueError(result or "无法预览，请补齐参数")
    return result


class Bridge:
    """One stdio connection, one cursor. Only this process can choose filesystem paths."""
    def __init__(self, *, host="auto", root=None, allow=False, config=None, cache=None, idle=120):
        if bool(allow) != (root is not None):
            raise ValueError("--allow-native 和 --workspace 必须一起指定")
        self.root = workspace(root)
        self.identity = self.root.stat() if self.root else None
        self.tools = READ[:1] + NATIVE if allow else list(READ)
        self.schemas = {t["name"]: t["inputSchema"] for t in self.tools}
        self.command = [sys.executable, "-I", "-B", "-X", "utf8", str(HERE/"client.py"),
                        "--host", host, "--fast"]
        self.config = config
        if config:
            self.command += ["--config", str(config)]
        if cache:
            self.command += ["--zig-cache", str(cache)]
        self.command += ["--", "--live", "--brief", "--idle", str(idle)]
        self.proc = self.job = self.current = self.stamp = None
        self.closed = False

    def _root(self):
        if not os.path.samestat(self.identity, workspace(self.root).stat()):
            raise ValueError("工作目录已改变，请重新连接")

    def _verify(self):
        if not self.current:
            raise ValueError("本连接没有已核验的零件，请先新建")
        self._root()
        if self.current.parent != self.job or self.job.parent != self.root:
            raise ValueError("当前作业位置不符")
        client_config._absolute(self.current, "当前作业")
        from live84 import _restore
        _restore({1: (self.current, None, self.stamp)}, 1)
        return self.current

    def _done(self, *, request=True):
        """A receipt alone does not guarantee a clean exit. Require the published end record."""
        p = self.proc
        if not p:
            return
        self.proc = None
        self.closed = False
        try:
            if request and p.poll() is None:
                try:
                    p.stdin.write(":q\n")
                    p.stdin.flush()
                except (BrokenPipeError, OSError):
                    pass
            tail, _ = p.communicate()
            if p.returncode != 0 or not self.current:
                raise ValueError("中望作业未正常结束，请核对本机记录")
            from flow86 import latest
            if (not re.search(r"(?m)^CLOSED (?:close|idle|limit|eof) \| ", tail)
                    or Path(latest(str(self.job))) != self._verify()):
                raise ValueError("未确认最终交付记录，暂停续改")
            self.closed = True
        except (ValueError, OSError, RuntimeError, KeyError, TypeError, AttributeError) as exc:
            self.current = self.stamp = None
            raise ValueError("未确认完整退出和末版，检查作业 "+self.job.name) from exc

    def shutdown(self):
        if self.proc:
            try:
                self._done()
            except (OSError, ValueError, RuntimeError):
                print("上次会话未确认交付，请在本机核对。", file=sys.stderr)

    def _start(self, words, edit):
        # Never let tool arguments set a path, select a compiler or append switches.
        self._root()
        base = ["--next", str(self._verify())] if edit else []
        job = self.root / ("z" + secrets.token_hex(4))
        if os.path.lexists(job):
            raise ValueError("新作业目录冲突")
        cmd = [*self.command, "--out", job.name, "--execute", "--", *base, "--do", words, "--step"]
        proc = subprocess.Popen(cmd, cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.proc, self.job = proc, job
        self.current = self.stamp = None
        self.closed = False

    def _build(self, words, edit):
        if self.proc and self.proc.poll() is not None:
            self._done(request=False)
        if self.proc and not edit:
            raise ValueError("先用 zw3d_export 结束当前零件")
        if edit:
            self._verify()
        previous = (self.job, self.current, self.stamp) if self.closed else None
        try:
            if self.proc:
                self.proc.stdin.write(words+"\n")
                self.proc.stdin.flush()
            else:
                self._start(words, edit)
            line = self.proc.stdout.readline().strip()
            m = re.fullmatch(r"R([1-9]|1\d|20) OK (.+)", line)
            if m:
                from live84 import _proof
                path = self.job/f"r{int(m[1]):02d}"
                self.stamp = _proof(path)
                self.current = path
                self._verify()
                return _safe(line)
            if line.startswith("CLOSED "):
                self.current = self.stamp = None
            if re.match(r"R\d+ ASK ", line) and self.current:
                raise Retry(_safe(line))
            raise ValueError(_safe(line) if re.match(r"R\d+ (ASK|ERR) ", line) else "未取得成功回执，请先调用 zw3d_check 核对环境，再查本机作业")
        except Retry as e:
            raise ValueError(str(e)) from e
        except Exception:
            self.shutdown()
            if previous:
                self.job, self.current, self.stamp = previous
                self._verify()
                self.closed = True
            raise

    def _deliver(self):
        self._done()
        if not self.closed:
            raise ValueError("没有已正常结束的会话")
        part = self._verify()
        pack = part/"pack"
        outputs = [f.name for f in pack.iterdir() if f.suffix.lower() in (".z3prt", ".stp", ".step")]
        note = "" if any(f.lower().endswith((".step", ".stp")) for f in outputs) else "（本件未导出 STEP）"
        return f"OK {pack.relative_to(self.root).as_posix()} | " + "、".join(sorted(outputs)) + note

    def call(self, name, args):
        schema = self.schemas.get(name)
        if not schema or not isinstance(args, dict) or set(args)-schema["properties"].keys() or (
                set(schema.get("required", ())) - args.keys()):
            raise ValueError("工具未启用或参数不符")
        if "edit" in args and type(args["edit"]) is not bool:
            raise ValueError("edit 应为布尔值")
        if "confirm" in args and args["confirm"] is not True:
            raise ValueError("取得用户建模授权后才可传 confirm=true")
        words = _instruction(args["instruction"]) if "instruction" in args else None
        try:
            if name == "zw3d_check":
                import setup100
                return json.dumps(dict(setup100.status(self.config), mode="native" if self.root else "preview"), ensure_ascii=False, separators=(",", ":"))
            if name == "zw3d_preview":
                base = ["--next", str(self._verify())] if args.get("edit") else []
                steps = args.get("then", [])
                if "then" in args and (type(steps) is not list or not 1 <= len(steps) <= 8):
                    raise ValueError("then 只接受 1 至 8 条后续改型")
                extra = [s for item in steps for s in ("--then", _instruction(item))]
                return _offline([*base, "--do", words, *extra])
            if name == "zw3d_query":
                return _offline(["--index", str(self._verify())])
            if name == "zw3d_export":
                return self._deliver()
            return self._build(words, name == "zw3d_modify")
        except ValueError as exc:
            raise ValueError(_safe(str(exc))) from exc
        except (OSError, RuntimeError, SystemExit) as exc:
            raise ValueError("本机入口或交付核验失败，请检查工作目录和本机配置") from exc


class Retry(Exception):
    """The controller asked for clarification without committing a write."""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--host", choices=("auto", *client_config.HOSTS), default="auto")
    parser.add_argument("--workspace")
    parser.add_argument("--allow-native", action="store_true")
    parser.add_argument("--config")
    parser.add_argument("--zig-cache")
    parser.add_argument("--idle", type=int, default=120)
    opts = parser.parse_args(argv)
    if not 1 <= opts.idle <= 600:
        parser.error("--idle 取值 1 到 600 秒")
    if opts.zig_cache and not opts.allow_native:
        parser.error("--zig-cache 仅用于本机原生模式")
    try:
        bridge = Bridge(host=opts.host, root=opts.workspace, allow=opts.allow_native,
                        config=opts.config, cache=opts.zig_cache, idle=opts.idle)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    from mcp_stdio import serve
    try:
        serve("zw3d-native-modeling", entry_version(HERE.parent).lstrip("V"), bridge.tools, bridge.call)
    finally:
        bridge.shutdown()


if __name__ == "__main__":
    main()
