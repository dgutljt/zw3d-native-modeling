# Codex、WorkBuddy、DeepSeek Harness（DSH）、Claude Code 与 Cursor

五端共用同一套本地脚本。已有模型只用可信副本。原生建模需要装有中望 3D 的 Windows 电脑。初次配置可先用[一键环境检查](setup100.md)。

检查结果中的版号属于实际调用的脚本。指定 `--host` 只选择适配方式。要确认客户端自动加载的是哪份，请在会话中核对读取的文件路径和版号。

## 第一次用

在 PowerShell 进入刚解压或当前实际加载的技能目录，确认里面有 `SKILL.md` 和 `scripts`。不清楚版本或 Python 路径时，先运行下面几行。只看当前包标题和常见位置，不执行候选程序。

~~~powershell
Select-String -LiteralPath .\SKILL.md -Pattern '^# '
$paths = @(
    "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe"
    "$env:LOCALAPPDATA\Python\pythoncore-3.*\python.exe"
    "$env:ProgramFiles\Python3*\python.exe"
    "$env:USERPROFILE\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
    "$env:USERPROFILE\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
    "$env:USERPROFILE\miniconda3\python.exe"
    "$env:USERPROFILE\anaconda3\python.exe"
    "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
)
$pyFound = Get-Item -Path $paths -ErrorAction SilentlyContinue
if ($pyFound) { $pyFound.FullName } else { '这些目录中未发现 Python' }
~~~

没有候选也可用宿主提供的解释器绝对路径。请先核实来源，选择可信的 64 位 Python 3.11+。跳过 WindowsApps 占位符，不从 PATH 自动选择。将下面第一行换成本机路径。`workbuddy` 可换为 `dsh`、`codex`、`claude` 或 `cursor`。

~~~powershell
$Py = 'C:\Tools\Python312\python.exe'
$S = (Get-Location).Path
$entry = Join-Path $S 'scripts/client.py'
& $Py -I -B -X utf8 $entry --host workbuddy --welcome
& $Py -I -B -X utf8 $entry --host workbuddy -- --say "做一个轴套，外径42长30，内径20，材料45钢"
~~~

`--welcome` 核对当前入口、Python、五端用户目录中的版本和同名异版，再离线预览一次止口盘改型。某端未发现时仍可从解压目录使用。旧包不识别该选项时用 `--check --require offline` 核对实际路径。第二条调用只预览轴套。两次预览都无需中望和 Zig。作业路径相对当前工作目录。写入任何模型、选改页或导出文件之前，先用 `Set-Location -LiteralPath` 切换到技能目录以外的工作目录，保留上方的绝对入口。Bash 省去 `&`，用双引号保护含空格或中文的参数。

**要生成原生件时**，第一次就可运行 `& $Py -I -B -X utf8 $entry --welcome --require native`，在离线示例之后一起核对中望和 Zig。能定位到中望但缺 SDK 时会列出缺项。未绑定工具时返回 2 并提示下一步。若只找到一对完整候选，先确认工具来源，再沿用 $Py、$entry 复制末行临时检查命令。路径仅本次有效。程序不会运行候选或改动设置。已跑过欢迎示例时，直接用 `--check`。已有可信绑定且文件已定位，可直接沿用。首次缺工具时看下方两种用法。若已有配置失效或摘要变了，请先核实工具来源与配置路径，避免重复写入。

## 首次试做，暂不保存配置

仅用本机受信路径。另一台机器上若尚无编译器，可自行完整解压已核实来源的 Zig 0.13.0 Windows x64 包，保留与 zig.exe 同级的 lib 目录。无需改 PATH。软件许可、中望安装和同版 SDK 仍由本机提供。

~~~powershell
$Zw = 'C:\Program Files\ZWSOFT\ZW3D 2026'
$Zig = 'C:\Tools\zig-windows-x86_64-0.13.0\zig.exe'
$trial = @('--zw3d-home', $Zw, '--zig', $Zig)
& $Py -I -B -X utf8 $entry @trial --check
~~~

以上只检查文件。核对来源、版本、路径和摘要后，按[原生执行要求](runtime.md#每次原生执行)在可写短目录试做。工具参数放在分隔符前，每次调用单独指定。

~~~powershell
& $Py -I -B -X utf8 $entry @trial -- --brief --do "新建原生止口盘" --out .\试盘 --execute
~~~

本次调用不创建工具配置。已有相同绑定时沿用原校验。若与已有绑定或工具环境冲突，或原摘要失效，程序会停止。临时指定与 --config 互斥。试用后如需保存，按下节操作。

## 配置一次，多端共用

可先用 `& $Py -I -B -X utf8 $entry --setup` 查看候选位置。只读候选限已有用户配置、工具环境变量和常见安装路径。自动探测最多查看八个本机固定磁盘的指定位置，跳过链接。不会递归搜索、从 PATH 选取或自动执行候选。未发现时请直接指定已确认的路径。原生工具需先满足[运行要求](runtime.md#首次使用或换机)。将示例路径换成已核实的中望 3D 2026 安装根目录和可信 Zig 0.13.0 编译器。无需预设环境变量。先预览配置位置、SDK 文件和编译器 SHA-256。

~~~powershell
$Zw = 'C:\Program Files\ZWSOFT\ZW3D 2026'
$Zig = 'C:\Tools\zig-0.13.0\zig.exe'
& $Py -I -B -X utf8 $entry --host workbuddy --setup --zw3d-home $Zw --zig $Zig
~~~

预览不写文件、不运行 Zig。摘要只能检测后续变更。核实来源、版本和预览结果后，确认需要保存时才加 `--apply`。首次写入会新建文件，已有配置不会被覆盖。

~~~powershell
& $Py -I -B -X utf8 $entry --host workbuddy --setup --zw3d-home $Zw --zig $Zig --apply
& $Py -I -B -X utf8 $entry --host workbuddy --check
& $Py -I -B -X utf8 $entry --host dsh --check
& $Py -I -B -X utf8 $entry --host codex --check
~~~

同一用户目录下，安装版与解压版的 `client.py` 均读取 `$HOME\.zw3d-native-modeling\local-tools.json`。宿主隔离了用户目录或需要多套工具时，可指定技能包外、仅受信用户可写的本机 JSON 文件。在预览、写入、检查和建模时都传同一绝对路径，建模时放在分隔符前。下例使用**已经生成**的独立配置。

~~~powershell
$Cfg = Join-Path $HOME '.zw3d-native-modeling\tools-2026.json'
& $Py -I -B -X utf8 $entry --host dsh --config $Cfg --check
& $Py -I -B -X utf8 $entry --host codex --config $Cfg -- --say "做一个轴套，外径42长30，内径20，材料45钢"
~~~

`--check` 默认检查原生工具。按任务选 `--require direct` 查直接编辑头文件、`--require pdf` 查矢量 PDF 依赖、`--require fit` 查几何试装依赖。检查不启动中望、不测试许可、不联网。排错可加 `--json`。核对 `entry`、`version`、`tools.source`、`conflicts` 与 `fixes`，本机路径留在本地。会话、选择或续建入口缺失时单列 `missing_entries`，不影响基础检查结果。检查通过只说明相应文件可定位。

## 选一次调用或连续调用

- 只能逐条执行命令时，沿用上面的 `client.py`。分隔符 `--` 后原样传给本包的 `quick.py`。旧命令仍可直接使用。
- 同一零件逐句修改可直接用 [--live](live84.md)，一轮只需一句中文。
- 要看完本轮结果再决定下一步，且能保持前台 Python 子进程和输入输出管道时，可用[短时会话](session.md)。每轮只发 `--` 后的参数列表。等成功回执再发下一轮，结束时确认 `closed` 和退出码。换端先退出，再从作业目录继续。

按[运行要求](runtime.md#每次原生执行)核对授权和环境后，执行时加 `--out 全新短目录 --execute`。每轮使用独立目录。正常工作只读短回执，无须重复自检。下面的单次调用只预览，分别演示[选择孔组](select84.md)和[从已有保存点续建](resume84.md)。

~~~powershell
& $Py -I -B -X utf8 $entry --host workbuddy -- --select ".\法兰.Z3PRT" --say "6个D8孔改为8.2"
& $Py -I -B -X utf8 $entry --host dsh -- --resume ".\修正.json" --from ".\首轮"
~~~

首次选择预览只解释要求。上轮有匹配的几何记录时，可用 `--next 上轮 --say "这些孔再扩大0.2"` 预览续改。实际尺寸须看原生回读。续建从首轮开始用 `--resume` 并保留保存点。失败后待进程退出，另存修正输入，`--from` 指向原作业。

多个独立作业可用 `$env:ZW3D_QUEUE_SECONDS='240'` 等待本工具的锁，支持 0 至 600 整秒，默认 0。等待时间见 `guard.log`。取锁后仍查中望和端口是否空闲。用完恢复原值。

## 避免误用旧包

- WorkBuddy 选择本机任务。可从[技能管理](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)导入单独的技能包并确认启用。核对 `SKILL.md` 旁有 `scripts`、`assets`、`references`。含任务、模型及报告的外层交付包只作本地解压使用。
- DSH 支持项目级 `.dsh/skills/zw3d-native-modeling/SKILL.md` 与用户级技能目录。按[发现顺序](https://deepseek-harness.github.io/deepseek-harness/reference/subsystems/skills)检查项目里的 `.dsh`、`.agents` 同名包和解压多套一层的情况。
- [Claude Code](https://code.claude.com/docs/en/skills) 在本机用 `~/.claude/skills/zw3d-native-modeling/SKILL.md`，项目内可用 `.claude/skills/`。在 `/skills` 核对列表，再用 `/zw3d-native-modeling 只预览新建原生止口盘，报告入口和尺寸` 试用。
- [Cursor](https://cursor.com/docs/context/skills) 本机用 `~/.cursor/skills/zw3d-native-modeling/SKILL.md`，项目内可用 `.cursor/skills/`。在本地 Agent 的 `/` 菜单查找技能。已有 `.agents`、`.claude` 或 `.codex` 副本时先查实际加载路径，避免重复安装。
- 各端安装位置见[运行说明](runtime.md)。出现“同名异版”时核对入口路径与版本，停用冲突副本后重新加载。直接运行 `quick.py`、`zw3d.py` 或 `session.py` 同样读取用户私有配置。需要指定 `--config` 时用 `client.py` 或 `session.py`，逐句操作可接 `-- --live`。
- `--host` 只标记来源。文件检查、宿主自带 Python 运行、客户端真实会话中自动发现及调用要分别记录。仅宿主 Python 成功，尚不能确认对话端工具权限或模型使用效果。

## 同机换端续改

明确指定最近成功的作业目录。已知改动时直接用 [`--next`](continuity.md)。无需复制文件或先查索引。各端工作目录不同就传绝对路径。以下以已有止口盘为例，两条命令都只读上轮记录。

~~~powershell
& $Py -I -B -X utf8 $entry --host workbuddy -- --index .\上轮
& $Py -I -B -X utf8 $entry --host dsh -- --next .\上轮 --say "中心孔改为34"
~~~

需要迁移时按[交接说明](handoff83.md)用 `--handoff .\上轮 --out .\交接` 导出。无需 `--execute`。单独的 STEP 不保留作业状态。交付时只取核验通过的 `pack`。独立作业可查[后台日志](runtime83.md)区分等待、编译和启动。

## 兼容原有流程

- 单次调用可接 [--hybrid](hybrid.md)、[--family](config82.md)、[--module](modules82.md)。多轮已知才用 `--then`。变截面件与原生配置可用 `--next` 续改。查单个配置用 `--next 上轮 --focus S25`。
- 各端只需建模包。动画扩展仅给 Codex，勿在此入口转发。切勿跨机加载旧作业 DLL。

要做几件独立零件时，可用 [--batch](batch98.md)。各端只需传入一次参数，无需保持交互连接。

需要本机 MCP 工具时，[生成所选客户端的连接片段](mcp_clients.md)。未配置 MCP 也能直接运行以上命令。
