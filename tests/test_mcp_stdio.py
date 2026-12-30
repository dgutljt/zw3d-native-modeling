"""MCP protocol fixtures. No external libraries or CAD calls."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "SKILL.md").is_file():
    ROOT = ROOT.parent / "zw3d-native-modeling"
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import mcp_stdio as rpc
finally:
    sys.path.pop(0)


TOOLS = [{"name": "size", "inputSchema": {"type": "object"}}]
READY = {"jsonrpc": "2.0", "method": "notifications/initialized"}


def req(i, method, **params):
    return dict(jsonrpc="2.0", id=i, method=method, params=params)


def init(version="2025-11-25"):
    return req(0, "initialize", protocolVersion=version, capabilities={},
               clientInfo={"name": "fixture", "version": "1"})


def wire(*messages):
    return b"".join((m if isinstance(m, bytes) else json.dumps(m, ensure_ascii=False).encode())
                    + b"\r\n" for m in messages)


def exchange(*messages, call=None, sink=None):
    inp, out = BytesIO(wire(*messages)), sink or BytesIO()
    with patch.object(sys, "stdin", SimpleNamespace(buffer=inp)), \
            patch.object(sys, "stdout", SimpleNamespace(buffer=out)):
        rpc.serve("demo", "1", TOOLS, call)
    return [json.loads(line) for line in out.getvalue().splitlines()]


class Transport(unittest.TestCase):
    def test_negotiation_and_readiness(self):
        for version in (*rpc.VERSIONS, "2099-01-01"):
            with self.subTest(version=version):
                msgs = exchange(req(-1, "ping"), init(version), req(1, "tools/list"),
                                READY, req(2, "tools/list"), req("x", "ping"))
                self.assertEqual(msgs[0]["result"], {})
                response = msgs[1]["result"]
                self.assertEqual(response["protocolVersion"],
                                 version if version in rpc.VERSIONS else "2025-11-25")
                self.assertIn("tools", response["capabilities"])
                self.assertEqual(response["serverInfo"], {"name": "demo", "version": "1"})
                self.assertEqual(msgs[2]["error"]["code"], -32002)
                self.assertEqual(msgs[3]["result"]["tools"], TOOLS)
                self.assertEqual(msgs[4], dict(jsonrpc="2.0", id="x", result={}))

    def test_invalid_requests_and_notifications_do_not_run_tools(self):
        seen = []
        requests = [req(-1, "initialize"), init(), READY,
                    dict(jsonrpc="2.0", method="tools/call", params=dict(name="size")),
                    req(None, "tools/call", name="size"), req(False, "ping"),
                    req(1, "missing"), req(2, "tools/call", name="private name"),
                    req(3, "tools/call", name="size", arguments=[]),
                    req(4, "tools/call", name="size", unexpected=True),
                    req(4, "tools/call", name="size"), req(5, "initialize"),
                    [req(6, "tools/call", name="size")],
                    dict(req(7, "tools/call", name="size"), result={}),
                    req(8, "tools/call", name="size", _meta="invalid")]
        rows = exchange(*requests, call=lambda *args: seen.append(args))
        self.assertEqual([row.get("error", {}).get("code") for row in rows],
                         [-32602, None, -32600, -32600, -32601, -32602,
                          -32602, -32602, -32600, -32600, -32600, -32600, -32602])
        self.assertNotIn("private name", str(rows))
        self.assertEqual(seen, [])

    def test_bad_frames_resynchronize(self):
        too_long = b" " * (rpc.MAX_LINE + 1) + wire(req(2, "ping")).strip()
        frames = [too_long, b"\xff", b"{", b"[" * 5000, b'{"id":1,"id":2}',
                  b"NaN", b"1e1000"]
        rows = exchange(*frames, req("ok", "ping"))
        self.assertEqual([item["error"]["code"] for item in rows[:-1]], [-32700] * len(frames))
        self.assertEqual(rows[-1]["id"], "ok")

    def test_closed_input_and_bounded_session(self):
        stream = Mock()
        stream.readline.side_effect = BrokenPipeError
        self.assertEqual(list(rpc._read(stream)), [])
        with patch.object(rpc, "MAX_REQUESTS", 2):
            rows = exchange(init(), READY, req(1, "ping"), req(2, "tools/list"))
        self.assertEqual(rows[2]["error"]["code"], -32000)

    def test_march_batch_and_private_failures(self):
        def call(name, args):
            if "bad" in args:
                raise ValueError("缺少孔径")
            raise RuntimeError("private diagnostics")
        rows = exchange(init("2025-03-26"), READY, [req(1, "ping"), READY,
                        req(2, "tools/call", name="size", arguments={"bad": True}),
                        req(3, "tools/call", name="size")], call=call)
        batch = rows[1]
        self.assertEqual([row["id"] for row in batch], [1, 2, 3])
        self.assertTrue(all(row["result"]["isError"] for row in batch[1:]))
        self.assertIn("缺少孔径", str(batch))
        self.assertNotIn("private", str(batch))

    def test_ping_replies_during_work_and_eof_drains(self):
        waiting, complete = Event(), Event()
        seen = []

        class Sink(BytesIO):
            def write(self, line):
                if json.loads(line)["id"] == 3:
                    waiting.set()
                return super().write(line)

        def call(name, args):
            seen.append(name)
            if not waiting.wait(timeout=3):
                raise ValueError("timeout")
            complete.set()
            return "完成"

        rows = exchange(init(), READY, req(1, "tools/call", name="size"),
                        req(2, "tools/call", name="size"), req(3, "ping"), sink=Sink(), call=call)
        self.assertEqual([r["id"] for r in rows], [0, 2, 3, 1])
        self.assertTrue(rows[1]["result"]["isError"])
        self.assertFalse(rows[-1]["result"]["isError"])
        self.assertTrue(complete.is_set())
        self.assertEqual(seen, ["size"])

    def test_isolated_process_utf8_no_logging_on_stdout(self):
        script = """
import sys
sys.path.insert(0, sys.argv[1])
from mcp_stdio import serve
def call(name, args):
    print('private')
    print('private', file=sys.stderr)
    return args['label']
serve('demo', '1', [{'name': 'size', 'inputSchema': {'type': 'object'}}], call)
"""
        label = "中心孔 Ø40\n不改"
        proc = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", script, str(ROOT / "scripts")],
                              input=wire(init(), READY, req("x", "tools/call", name="size",
                                         arguments={"label": label})), timeout=8,
                              capture_output=True, check=True)
        self.assertEqual(proc.stderr, b"")
        rows = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["result"]["content"], [{"type": "text", "text": label}])


if __name__ == "__main__":
    unittest.main()
