"""Small local MCP stdio transport for a fixed set of text-result tools.

The caller owns the tool schemas, argument validation and execution policy.
Only intentionally public tool messages may be raised as plain ValueError.
"""
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import json
import math
import sys
from threading import Lock


VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_LINE = 256 * 1024
MAX_REQUESTS = 16384


def _error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _result(rid, result):
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def _text(rid, text, failed=False):
    return _result(rid, {"content": [{"type": "text", "text": text}], "isError": failed})


def _invoke(rid, call, name, arguments):
    # A helper's print() or argument parser must not share the protocol channel.
    # Child processes used by tools must separately capture their own output.
    with redirect_stdout(None), redirect_stderr(None):
        try:
            text = call(name, arguments)
        except (Exception, SystemExit) as exc:
            if type(exc) is ValueError and exc.args and type(exc.args[0]) is str:
                return _text(rid, exc.args[0][:1024] or "工具参数无效", True)
            return _text(rid, "工具执行异常，请在本机检查作业状态后再试", True)
    if type(text) is not str or len(text) > 65536:
        return _text(rid, "工具未返回有效短文本，请在本机检查作业状态", True)
    return _text(rid, text)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _finite(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError
    return value


def _read(stream):
    # Limit each allocation. A fragment of an oversized line cannot become a call.
    while True:
        try:
            line = stream.readline(MAX_LINE + 1)
            if not line:
                return
            if len(line) > MAX_LINE:
                while line and not line.endswith(b"\n"):
                    line = stream.readline(MAX_LINE + 1)
                yield _error(None, -32700, "Frame too long"), None
                continue
        except OSError:
            return  # A disconnected host can close its pipe instead of sending EOF.
        try:
            obj = json.loads(line.decode("utf-8"), object_pairs_hook=_unique,
                             parse_float=_finite, parse_constant=_finite)
        except (ValueError, RecursionError):
            yield _error(None, -32700, "Parse error"), None
        else:
            yield None, obj


class _Session:
    def __init__(self, name, version, tools, call):
        self.info = dict(name=name, version=version)
        self.tools = tools
        self.names = {tool["name"] for tool in tools}
        self.call = call
        self.protocol = None
        self.ready = False
        self.ids = set()

    def dispatch(self, msg, busy):
        """Return None for a notification, a reply, or a single deferred tool call."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return _error(None, -32600, "Invalid Request")
        method, rid, params = msg.get("method"), msg.get("id"), msg.get("params", {})
        if not isinstance(method, str):
            if "id" in msg and ("result" in msg or "error" in msg):
                return None  # No server-to-client requests are issued.
            return _error(None, -32600, "Invalid Request")
        if "id" not in msg:
            if self.protocol and method == "notifications/initialized" and isinstance(params, dict):
                self.ready = True
            return None  # Even a tools/call notification must never execute a job.
        if type(rid) not in (int, str) or len(str(rid)) > 256:
            return _error(None, -32600, "Invalid request id")
        if rid in self.ids:
            return _error(rid, -32600, "Duplicate request id")
        if len(self.ids) >= MAX_REQUESTS:
            return _error(rid, -32000, "Session full, reconnect")
        self.ids.add(rid)
        if "result" in msg or "error" in msg:
            return _error(rid, -32600, "Invalid Request")
        if not isinstance(params, dict) or not isinstance(params.get("_meta", {}), dict):
            return _error(rid, -32602, "Expected named parameters")
        if method == "ping":
            return _result(rid, {})
        if method == "initialize":
            if self.protocol:
                return _error(rid, -32600, "Already initialized")
            requested, client = params.get("protocolVersion"), params.get("clientInfo")
            if (not isinstance(requested, str) or not isinstance(params.get("capabilities"), dict)
                    or not isinstance(client, dict) or not isinstance(client.get("name"), str)
                    or not isinstance(client.get("version"), str)):
                return _error(rid, -32602, "Invalid initialize parameters")
            self.protocol = requested if requested in VERSIONS else VERSIONS[0]
            return _result(rid, {"protocolVersion": self.protocol, "serverInfo": self.info,
                                 "capabilities": {"tools": {"listChanged": False}}})
        if not self.ready:
            return _error(rid, -32002, "Server not initialized")
        if method == "tools/list":
            if params.get("cursor"):
                return _error(rid, -32602, "Invalid cursor")
            return _result(rid, {"tools": self.tools})
        if method != "tools/call":
            return _error(rid, -32601, "Method not found")
        name, args = params.get("name"), params.get("arguments", {})
        if not isinstance(name, str) or name not in self.names:
            return _error(rid, -32602, "Unknown tool")
        if not isinstance(args, dict) or set(params) - {"name", "arguments", "_meta"}:
            return _error(rid, -32602, "Invalid tools/call parameters")
        if busy:
            return _text(rid, "已有作业在运行，本次未执行。请等待上一条结果", True)
        return lambda: _invoke(rid, self.call, name, args)


def serve(name: str, version: str, tools: list[dict],
          call: Callable[[str, dict], str]) -> None:
    """Serve one local connection, serializing tools but allowing pings during a job."""
    session = _Session(name, version, tools, call)
    source, sink = sys.stdin.buffer, sys.stdout.buffer
    lock = Lock()
    busy = closed = False

    def write(reply):
        nonlocal closed
        try:
            line = json.dumps(reply, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            sink.write(line.encode("utf-8", errors="replace") + b"\n")
            sink.flush()
        except OSError:
            closed = True

    def finish(replies, batch):
        nonlocal busy
        done = [r() if callable(r) else r for r in replies]
        with lock:
            # Mark idle and publish the complete line as one critical section.
            busy = False
            if not closed:
                write(done if batch else done[0])

    # EOF drains the active job before exit. Do not enqueue speculative CAD work.
    with ThreadPoolExecutor(max_workers=1) as worker:
        for error, msg in _read(source):
            with lock:
                if closed:
                    break
                if error:
                    write(error)
                    continue
                batch = isinstance(msg, list)
                # Only the March 2025 revision mandates JSON-RPC batch receipt.
                if batch and (session.protocol != "2025-03-26" or not 1 <= len(msg) <= 16):
                    write(_error(None, -32600, "Invalid batch"))
                    continue
                replies = [session.dispatch(item, busy) for item in (msg if batch else [msg])]
                replies = [r for r in replies if r is not None]
                if any(callable(r) for r in replies):
                    busy = True
                    worker.submit(finish, replies, batch)
                elif replies:
                    write(replies if batch else replies[0])
