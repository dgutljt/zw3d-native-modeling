# 运行与隔离

日常沿用本机已核实的解释器和工具。只做离线规划或[改型对照](change_review.md)时无需中望、Zig 和视频组件。要调用中望，先核下节。首次、换机或安装环境变化时再做完整自检。

## 每次原生执行

1. 确认任务授权和宿主权限涵盖本地进程与临时插件写入。只用可信完整副本，排除未知插件或自动执行内容。外部绝对引用可能被中望解析，重开后核实实际根目录和引用均在副本内。
2. 在与 `APPDATA` 同盘的可写短路径运行，检查剩余空间。`--out` 指向不存在的新目录，无链接、重定向或 `..`。运行路径与文件名须能按系统 ANSI 代码页无损往返，含各级子作业的运行路径须小于 152 字节。路径过长另选短目录，不移动源件。
3. 后台串行。已有中望 3D 会话、8000 端口占用、锁被占用或身份无法确认，停止对应动作。运行器的互斥锁只协调自身，其他自动化须协调串行。禁止模拟键鼠、接管、切换或关闭现有程序。
4. `zw3d.py` 默认仅规划，`inspect` 也会复制原生文件。`--compile` 只编译到作业目录。`--execute` 从模板重新编译，临时将随机命名的本次 DLL 放入用户中望 2026 的 `custom/apilibs`，在独立隐藏桌面启动并核对会话，再将插件归还作业目录。不预装、分发或复用会话 DLL。`pair` 等组合命令包含多个独立会话，逐个检查。
5. `quick.py` 默认为离线预览。原生批改与查参会核对会话、回调、退出和零件回读。成功后按终端摘要或 `quick.json` 核对任务，只在排错或指定验收时展开日志。完整命令逐作业核对 `guard.log`、本机编码的 `read.log` 末行 `end` 返回 0、`verified.json` 及实际文件。主目录 `pack/` 才是候选件，`inspect` 的 `pack` 仅为核查副本。日志、缓存、DLL 和本机路径不混入交付。

**节省连续建模作业空间**　需要时在入口分隔符前加 `--lean`，例如 `client.py --lean -- --live --brief --out .\试盘 --execute -- --do "新建原生止口盘"`。仅接受本次显式新建的作业目录。会话正常结束并产生成功记录后，尝试移除这一轮的两份 SDK 预编译缓存。所有版本、交接数据、模型、日志和共享编译缓存均保留。文件被占用或身份不符时会跳过。单件任务如果没有生成预编译缓存，大小不变。默认保留全部文件。

**单次启动加速**　用 `client.py --fast -- --plate --size 120 80 12 --out .\试板 --execute`。对新目录下的普通建模、参数板和参数盘，收到中望启动通知后先确认会话身份并探测就绪。没收到通知时按原时限等待。保存和重开检查照常执行，确认退出后才写成功记录。实际耗时受编译缓存和机器负载影响。

`--fast` 包含 `--lean` 的缓存精简，作业里仍会保留 `_host` 诊断文件。已有会话继续复用。查特征字段、保存点和恢复任务沿用原流程。去掉 `--fast` 即恢复默认方式。

## 首次使用或换机

五端共用一套文件。`$S` 取实际读取的 `SKILL.md` 所在目录，旁边应有 `scripts`、`assets`、`references`。若收到发布包，先核对应版本摘要，再解压到新目录，保留原安装。宿主未发现时检查实际技能目录和多套一层的问题，也可从可信解压目录读入口并直接调用脚本。默认位置如下。

| 宿主 | 技能目录 |
|---|---|
| Codex | `$HOME\.codex\skills\zw3d-native-modeling` |
| DSH | `$HOME\.dsh\skills\zw3d-native-modeling` |
| WorkBuddy | `$HOME\.workbuddy\skills\zw3d-native-modeling` |
| Claude Code | `$HOME\.claude\skills\zw3d-native-modeling` |
| Cursor | `$HOME\.cursor\skills\zw3d-native-modeling` |

记录当前宿主是否自动发现、是否手动读取、是否能在目标机执行命令、实测了哪些操作。仅有聊天或云端权限时可提供计划，标明本机步骤未测。本机多目录测试不能证明 DeepSeek 异机可用。

- 核实 64 位 Python 3.11+。若 `python` 指向 WindowsApps 占位符，先查用户目录 `AppData\Local\Programs\Python` 和已知安装目录，核实后用解释器绝对路径。示例中的 `python` 均替换为同一可信解释器。
- 原生目标为 Windows x64、有效许可的中望 **3D** 2026、同版 C++ SDK、Zig 0.13.0。安装根目录应含 `zw3d.exe`、`ZW3D.lib`、`ZW3D_Remote.dll`、`api/inc/VxApi.h`。其他版本须另核 SDK。
- 使用[配置助手](clients.md#配置一次多端共用)预览。仅在核实工具来源和版本后加 `--apply` 新建私有配置。只用本机绝对路径，不用链接、重定向或 `..`。同一用户可从多个解压目录共用配置。文件仅含 `home`、`zig`、`zig_sha256`。摘要用于比对编译器文件，不能验证首次选择的程序或整个工具链。
- `client.py` 的原生调用按顺序选用显式 `--config`、`$HOME\.zw3d-native-modeling\local-tools.json`、成对设置的 `ZW3D_HOME` 和 `ZW3D_ZIG`、当前标准安装目录内的旧版 `local-tools.json`。不自动采用项目配置或 PATH 中的 Zig。已选配置无效、摘要变化或环境变量不完整时停止。核实原因后可在用户私有目录另选新文件重新配置。
- 配置只在本次调用时为原生运行器设置工具变量，退出后恢复。直接运行 `quick.py`、`zw3d.py` 或 `session.py` 也使用同一套配置优先级，不搜索 PATH。自选配置路径时请通过 `client.py` 或 `session.py` 指定 `--config`。无需修改系统 PATH 或全局设置。不打包本机配置、许可、SDK、编译器、编码器或私有项目。脚本不会自动安装依赖。

### 首次核查

将 `$Py` 设为已核实的解释器绝对路径。完整检查时看所在目录及三个默认目录的版本、各模块文件和缺项，不能由此判定宿主已自动加载。`--json` 便于只取需要的字段，结果可能含本机路径，留在本地。

~~~powershell
$Check = & $Py -I -B -X utf8 "$S/scripts/doctor.py" --json | ConvertFrom-Json
$Check.checks
$Check.errors
$Check.candidates_not_executed
~~~

候选只查当前解释器和常用安装目录，不执行找到的文件。中望候选包括 C～J 盘默认安装子目录。完整检查与 `client.py` 共用工具选择顺序。换用独立配置时加 `--config $Cfg`。单次核查也可用 `--zw3d-home $Zw --zig $Zig` 指定一组可信绝对路径，与 `--config` 分开使用。按需加 `--ffmpeg`、`--zwcad-home` 和 `--ocp-dir`，仅影响本次检查。勿自动执行候选或把报告当脚本。使用中望自己的 FFmpeg 时也要核实可信来源。

检查返回 0 表示所选范围找到基础文件，2 表示有缺项，1 表示包或输入错误。命令语法错误也返回 2，另看错误提示。默认 Windows 检查原生工具，其他系统检查离线环境。指定 `--require pdf`、`dxf`、`dwg`、`ocr`、`native`、`views` 或 `video` 时按该范围判断。缺少某模块只暂停依赖它的步骤。文件存在不能证明编译器版本、许可、动态库、OCR 语言、图形设备或编码器可用。

### 日常快速入口

已有可用环境就直接运行目标命令。换到另一个解释器时，可单独检查离线 Python 或 STEP 依赖。这两个快速入口跳过宿主、原生工具及其他模块扫描。独立依赖目录 `$Ocp` 必须可信，直接包含 `OCP` 文件夹与配套运行库，且匹配解释器版本。

~~~powershell
& $Py -I -B -X utf8 "$S/scripts/doctor.py" --require offline
& $Py -I -B -X utf8 "$S/scripts/doctor.py" --require step --ocp-dir $Ocp
& $Py -I -B -X utf8 "$S/scripts/runtime_check.py" --ocp-dir $Ocp step_study.py .\reference.stp --no-axes --out .\tree
~~~

`runtime_check.py` 仅在本进程加入指定包目录并转交参数，直接返回目标命令退出码。无需设置全局 PATH 或 PYTHONPATH。只支持当前版本明确列出且实际随包的离线脚本，见 `--help`。已安装在解释器环境的 OCP 可省略 `--ocp-dir`。`-I` 忽略用户站点和 PYTHONPATH，依赖仅装在用户站点时应显式指定可信目录或改用已核实的独立环境。

### 初次回归与实机小样

完整源码仓库可运行 `selftest.py`。轻量运行 ZIP 不含开发测试，使用[客户端调用](clients.md)的离线预览和上面的分项检查即可。下列第二条对两种版本均适用。

~~~powershell
& $Py -I -B -X utf8 "$S/scripts/runtime_check.py" --ocp-dir $Ocp selftest.py -v
& $Py -B "$S/scripts/zw3d.py" turn "$S/assets/sleeve.json" --out .\sleeve_plan
~~~

无 OCP 时可省去 `--ocp-dir $Ocp`。记录通过、失败和跳过数量，未执行的几何测试单列。获准验机并核实运行条件后，在当前进程明确指定上述两个原生工具变量，再在新目录运行小样。

~~~powershell
& $Py -B "$S/scripts/zw3d.py" turn "$S/assets/sleeve.json" --out .\sleeve_run --execute
~~~

名义长度 38、外径 42、通孔 20 mm，首段 18→18.9 后总长 38.9 mm，体积约 22104.246→22545.326 mm³。核 `trial/Variant.Z3PRT`、名义件重开恢复、STEP 和退出记录。整机异机验收另见[两级样机](reducer.md)，日常无需重复跑样机。

## 按任务补查依赖

| 任务 | 依赖及边界 |
|---|---|
| [STEP 参考装配](step_study.md) | 需要与 Python 版本和系统相符的 OCP。缺少时仅影响复杂 STEP 读取，简单阶梯轴识别、已有结构表对照与原生建模可独立使用 |
| [读图](drawing.md) | PDF 用 PyMuPDF，DXF 用 ezdxf，OCR 另需 Windows 识别语言与 .NET。DWG 用中望机械 CAD 2026、pywin32 和独立会话，执行 DWG 时须明确指定 `ZWCAD_HOME` |
| `audit` 视图 | NumPy、Pillow、Direct3D 11、微软雅黑。缺渲染证据时不得报视觉通过 |
| [视频](scene.md) | 视图依赖加 FFmpeg 的 libx264。默认同版中望目录的 `ffmpeg.exe`，可用 `ZW3D_FFMPEG` 指向可信绝对路径。不启动播放器。缺视频组件仍可用 `explode` 的 `video:false`、`drive` 或原生建模 |

## 回转件离线规划

[轴套样本](../assets/sleeve.json)只接受以下四个字段。文件名省略扩展名。材料为文字属性，质量须另核密度。尺寸单位 mm，孔径 0 为实心。沿 +Z 从 0 起最多 16 段，外径大于孔径，尺寸最多三位小数。相邻同径段合并，定位尺寸另记。相邻外径差小于 0.021 mm 时模板拒绝，先分清公差与真实台阶，勿擅自抹去结构。

~~~json
{"name":"Pin01","material":"待定","bore_mm":0,
 "segments":[{"length_mm":14,"od_mm":20},{"length_mm":28,"od_mm":16}]}
~~~

按图改值，保存为 `part.json`，运行 `python -B "$S/scripts/zw3d.py" turn .\part.json --out .\plan01`。核 `plan.json` 各段体积 π(外径²−孔径²)×长度/4，单位 mm³。变量 `sOD1`、`sLen1` 按段编号，通孔另有 `sBore`。只在试件中增加首段长度。

## 故障处理

- 查 `compile.log` 首个错误及最早失败的 SDK 调用和返回值。分清 SDK 签名、缓存和权限问题，仅对必要的受信命令按宿主流程申请权限。
- 查草图状态、重合点、原点固定、近零台阶和重复尺寸。材料乱码先查代码页，写入失败不得报成功。
- 异常中断时保留日志，按本次会话名、身份和 DLL 哈希核对，仅可恢复已确认属于本次的暂存物。不得清空插件目录或批量结束进程。若退出未确认，先报告 PID 和缺失证据，不再次启动。
