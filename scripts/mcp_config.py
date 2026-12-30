"""Print one local MCP connection. Never install a server or edit host settings."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if sys.path[:1] != [str(HERE)]:
    sys.path.insert(0, str(HERE))

import client_config
from mcp_server import workspace


def _json(value):
    # JSON strings also escape Windows paths correctly in TOML and YAML.
    return json.dumps(value, ensure_ascii=False)


def snippet(host, work=None, config=None, allow_native=False):
    if host not in client_config.HOSTS:
        raise ValueError("未知宿主")
    if allow_native != (work is not None):
        raise ValueError("原生服务必须同时指定 --workspace 和 --allow-native")
    command = sys.executable
    server = HERE / "mcp_server.py"
    args = ["-I", "-B", "-X", "utf8", str(server), "--host", host]
    cwd = HERE.parent
    if allow_native:
        cwd = workspace(work)
        if cwd is None:
            raise ValueError("--workspace 需要已存在的本机独立短目录")
        args += ["--workspace", str(cwd), "--allow-native"]
    if config is not None:
        private = client_config.location(HERE.parent, config)
        if not private.is_file():
            raise ValueError("--config 请选择已有的私有工具配置文件")
        args += ["--config", str(private)]
    if any("${" in s or not s.isprintable() for s in (command, *args)):
        raise ValueError("请选择无控制字符、无变量占位符的本机路径")
    if host == "codex":
        return ("[mcp_servers.zw3d]\n"
                f"command = {_json(command)}\n"
                f"args = {_json(args)}" + ("\ntool_timeout_sec = 300" if allow_native else ""))
    if host == "dsh":
        return ("- insert:\n"
                "    - id: mcp-zw3d\n"
                "      name: '@deepseek-ai/dsh-mcp-client'\n"
                "      config:\n"
                "        serverName: zw3d\n"
                "        transport: stdio\n"
                f"        command: {_json(command)}\n"
                f"        args: {_json(args)}\n"
                "        env: {}\n"
                f"        cwd: {_json(str(cwd))}")
    local = {"type": "stdio", "command": command, "args": args}
    return json.dumps({"mcpServers": {"zw3d": local}}, ensure_ascii=False, indent=2)


def main(argv=None):
    parser = argparse.ArgumentParser(description="只打印本机 MCP 配置片段，不写文件、不启动服务。",
                                     allow_abbrev=False)
    parser.add_argument("--host", required=True, choices=client_config.HOSTS)
    parser.add_argument("--workspace", help="已有的独立作业短目录绝对路径")
    parser.add_argument("--allow-native", action="store_true", help="生成支持原生建模的配置")
    parser.add_argument("--config", help="已有的本机工具配置 JSON 绝对路径")
    args = parser.parse_args(argv)
    try:
        print(snippet(args.host, args.workspace, args.config, args.allow_native))
    except (ValueError, RuntimeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
