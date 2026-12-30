# 一键检查本机环境

只看离线示例，在一体包打开 `START.html` 即可。想让助手预览尺寸，需要可信的 64 位 Python 3.11 或更新版。生成原生件还要有 Windows x64、已授权的中望 3D 2026、同版 C++ SDK 和 Zig 0.13.0。这些软件、许可和编译工具需要自备。

## 第一次使用

完整解压并核对来源。在 `ZW3D-Starter` 或源码根目录打开 PowerShell，运行以下命令。选择已核实的 Python 编号，直接回车可取消。

~~~powershell
.\tools\setup_windows.ps1
~~~

只想列出常用位置的 Python，可加 `-List`。候选也包括部分版本的 Codex、WorkBuddy 和 DSH 自带解释器。程序不会自行选择或运行候选。找不到时，用 `-Python $Py` 指定已核实的本机 `python.exe` 绝对路径。WindowsApps 占位符、链接和网络目录不适用于此入口。

- **预览可用** 时，就能先[试改尺寸](clients.md)。此时原生环境可以未配置。
- **找到候选** 时，请核对中望安装目录、同版 SDK 和 Zig 来源及版本。确认后重新运行下面的命令。若有多组工具，按编号选定。核对完整路径和工具摘要，输入 `YES` 才会新建本机共用配置。
- **已定位** 时，沿用当前配置即可。助手只检查文件，不启动中望、编译器或验证许可。实际建模仍需按[原生运行要求](runtime.md#每次原生执行)单独授权。

~~~powershell
.\tools\setup_windows.ps1 -Apply
~~~

新配置位于 `$HOME\.zw3d-native-modeling\local-tools.json`，仅记录中望目录、Zig 路径和 Zig 文件摘要。已有绑定不会被这条命令替换。摘要用于检测文件变化，首次选择的来源由你核实。无需修改 PATH。请勿公开此文件或本机路径。

## 已有 Python 或仅有运行包

如果本机策略不允许运行 PowerShell 脚本，不必更改策略。将 `$Py` 设为已核实的解释器绝对路径，`$S` 设为包含 `SKILL.md` 的目录，直接运行以下命令。第二条返回简短 JSON，不含路径。需要新建配置时仅在第一条末尾加 `--apply`，在本机交互确认。

~~~powershell
& $Py -I -B -S -X utf8 "$S/scripts/setup100.py"
& $Py -I -B -S -X utf8 "$S/scripts/setup100.py" --json
~~~

返回码 0 表示已定位所需基础文件或已新建配置。返回码 2 表示原生环境未就绪、未执行写入或参数有误，可另看 `offline` 判断预览是否可用。检查已有自选配置可加 `--config $Cfg`，其中 `$Cfg` 是技能目录外私有 JSON 的绝对路径。

## 缺项怎么办

- 找到中望但缺 SDK 时，核对同一根目录下的 `zw3d.exe`、`ZW3D.lib`、`ZW3D_Remote.dll` 和 `api/inc/VxApi.h`。缺哪个文件，助手会列出来。
- Zig 便携版需保留 `zig.exe` 和同级完整的 `lib`。常见位置包括 `$HOME\tools\zig-windows-x86_64-0.13.0\zig.exe`。目录名称只能提供版本线索。
- 自定义安装目录可[手动指定两条工具路径](clients.md)。已有配置失效时先核对旧路径和编译器来源，再另选私有配置文件。
