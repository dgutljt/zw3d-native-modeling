"""Test MCP config generation only. Never start a server or edit client preferences."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "SKILL.md").is_file():
    ROOT = ROOT.parent / "zw3d-native-modeling"
ENTRY = ROOT / "scripts/mcp_config.py"
SERVER = ROOT / "scripts/mcp_server.py"


class Snippets(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.work = self.temp / "本机 作业"
        self.work.mkdir()
        self.config = self.temp / "指定 本机.json"
        self.config.write_text('{"ignored":"never-print-contents"}', encoding="utf8")

    def fragment(self, host, *args, expected=0):
        p = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8",
                            str(ENTRY), "--host", host, *map(str, args)], cwd=self.temp,
                           capture_output=True, timeout=10, encoding="utf8", check=False)
        self.assertEqual(p.returncode, expected, p.stderr)
        if expected:
            self.assertFalse(p.stdout)
            self.assertNotIn("Traceback", p.stderr)
            return
        self.assertFalse(p.stderr)
        self.assertNotIn("never-print-contents", p.stdout)
        if host == "codex":
            server = tomllib.loads(p.stdout)["mcp_servers"]["zw3d"]
        elif host == "dsh":
            # Fixed YAML mapping with JSON strings/arrays. No PyYAML dependency.
            lines = p.stdout.splitlines()
            self.assertEqual(lines[:6], ["- insert:", "    - id: mcp-zw3d",
                                        "      name: '@deepseek-ai/dsh-mcp-client'",
                                        "      config:", "        serverName: zw3d",
                                        "        transport: stdio"])
            server = {}
            for line in lines[6:]:
                self.assertTrue(line.startswith("        "))
                key, value = line.strip().split(": ", 1)
                server[key] = json.loads(value)
            self.assertEqual(server["env"], {})
            self.assertEqual(Path(server["cwd"]), self.work if "--allow-native" in args else ROOT)
        else:
            server = json.loads(p.stdout)["mcpServers"]["zw3d"]
            self.assertEqual(server["type"], "stdio")
        self.assertEqual(Path(server["command"]), Path(sys.executable))
        self.assertEqual(server["args"][:7], ["-I", "-B", "-X", "utf8", str(SERVER), "--host", host])
        return server["args"][7:]

    def test_preview_and_opt_in_for_every_host(self):
        for host in ("codex", "dsh", "workbuddy", "cursor", "claude"):
            with self.subTest(host=host):
                self.assertEqual(self.fragment(host), [])
                args = ["--workspace", str(self.work), "--allow-native", "--config", str(self.config)]
                self.assertEqual(self.fragment(host, *args), args)
        self.assertFalse(list(self.work.iterdir()))
        self.assertEqual(set(self.temp.iterdir()), {self.config, self.work})

    def test_preview_can_reuse_explicit_private_config(self):
        args = ["--config", str(self.config)]
        self.assertEqual(self.fragment("dsh", *args), args)

    def test_fail_closed_before_printing_any_settings(self):
        for args in (["--allow-native"], ["--workspace", self.work],
                     ["--workspace", "."], ["--config", "relative.json"],
                     ["--config", self.temp / "missing.json"], ["--allow-nati", "--workspace", self.work]):
            with self.subTest(args=args):
                self.fragment("workbuddy", *args, expected=2)
        for path in (".", self.config, self.temp / "none", ROOT, self.temp.anchor):
            with self.subTest(path=path):
                self.fragment("codex", "--workspace", path, "--allow-native", expected=2)
        self.fragment("unsupported", expected=2)
        self.assertFalse((self.temp / "none").exists())


if __name__ == "__main__":
    unittest.main()
