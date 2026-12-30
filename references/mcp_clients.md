# 在五个客户端连接本机 MCP

沿用[首次使用](clients.md)里的可信 64 位 Python 3.11+ 路径 `$Py` 和技能目录 `$S`。将 `workbuddy` 换成下表对应参数，生成器只打印配置，不写入客户端、不启动服务。

~~~powershell
& $Py -I -B -X utf8 "$S/scripts/mcp_config.py" --host workbuddy
~~~

只在自己信任的本机合并 `zw3d` 这一项，保留其他服务。同名项已有时先核对来源，避免重复注册。片段包含本机绝对路径，勿提交到公共仓库。

| 参数 | 合并位置 |
|---|---|
| [workbuddy](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/MCP-Guide) | 从 WorkBuddy 的 MCP 配置入口打开当前生效的 `mcp.json` 或 `.mcp.json`，合并到 `mcpServers`。 |
| [dsh](https://deepseek-harness.github.io/deepseek-harness/guide/mcp-memory) | 把完整 `- insert:` 项并入 `$DSH_HOME/cordis.patch.yml` 或指定 profile 的补丁。也可将输出另存为 UTF-8 文件，单次用 `dsh web --patch <文件绝对路径>`。 |
| [codex](https://developers.openai.com/codex/mcp) | 默认 `~/.codex/config.toml`，合并 `[mcp_servers.zw3d]` 表。 |
| [claude](https://code.claude.com/docs/en/mcp) | Claude Code 本地可信项目根目录的 `.mcp.json`，合并到 `mcpServers`。 |
| [cursor](https://cursor.com/docs/context/mcp) | `~/.cursor/mcp.json` 或可信项目的 `.cursor/mcp.json`，合并到 `mcpServers`。 |

重载后查看工具列表，默认仅有 `zw3d_check`、`zw3d_preview`。DSH 会显示 `mcp__zw3d__` 前缀。若客户端不能启动本地进程，可继续使用[纯 Skill](clients.md)。

要在本机生成原生件，先按[运行条件](runtime.md)准备技能目录外的独立短目录，核对授权后重新生成并替换原条目。以下路径换成本机已有目录。

~~~powershell
& $Py -I -B -X utf8 "$S/scripts/mcp_config.py" --host dsh --workspace "C:\ZWjobs" --allow-native
~~~

已有独立工具配置时可加 `--config "C:\ZWcfg\tools.json"`，指向技能目录外的本机工具绑定文件。开启原生模式后共六项工具，操作前仍需核对具体授权。详见[调用方式](mcp.md)。恢复只读时用第一条命令的输出替换并重载。
