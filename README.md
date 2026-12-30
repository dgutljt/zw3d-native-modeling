# 中望 3D 原生建模助手

这个 **ZW3D Agent Skill** 让你用中文给尺寸，在本机中望 3D 里画零件、连续改型，保存 **Z3PRT 原生件** 和 **STEP**。

**[在线试改零件](https://dgutljt.github.io/zw3d-native-modeling/#18)**　·　**[下载 V10.1.1 一体包](https://github.com/dgutljt/zw3d-native-modeling/releases/download/v10.1.1/ZW3D-Starter_v10.1.1.zip)**　·　[看完整建模过程](examples/README.md)　·　**[反馈与建议](#反馈与建议)**　·　[MIT 许可](LICENSE)　·　[English](README_EN.md)

**一体包里有什么？** 包含技能、离线示例、绘图页面、环境检查和安装工具。解压后打开 `ZW3D-Starter/START.html`，用浏览器就能看模型。脚本预览需自备 64 位 Python 3.11+。生成原生件还需 Windows x64、已授权的中望 3D 2026、同版 C++ SDK 和 Zig 0.13.0，这些环境均不随包分发。[检查本机环境](references/setup100.md)

> **“倾角改为 24 度，筋数改为 4，安装槽位置不动。”**

[![同一支座改型前后同步旋转。左侧为 17°、三根加强筋，右侧为 24°、四根加强筋，底板安装槽位置不变。点击查看三版模型。](docs/bracket.gif)](https://dgutljt.github.io/zw3d-native-modeling/#1)

耳板倾角从 17° 改到 24°，三根筋变四根。**斜面上的工艺孔跟着耳板走，底板上的四个安装槽留在原位。** 工艺孔以耳孔圆心为基准，下一轮只要说“工艺孔深度改为 6”，不用再报坐标。

[对比三版支座 ↗](https://dgutljt.github.io/zw3d-native-modeling/#1)　动图由两版实测 STEP 渲染，着色标出改动部位。

## 不装中望也能先试

打开[导向底座](https://dgutljt.github.io/zw3d-native-modeling/#18)，点 **拖动修改这版**，把上方的长圆槽往右拖一点，再点 **带入预览指令**。你会看到一条类似“槽中心 X 改为 19”的中文指令。网页保留原版三维图，改后的实体在本机生成。

| 手上的活 | 可以这样改 | 试一试 |
| --- | --- | --- |
| 画好的止口盘要换规格 | “盘厚加 2，六孔改八孔，沉孔跟随” | [看孔阵怎么变](https://dgutljt.github.io/zw3d-native-modeling/#3) |
| 只有一份六孔法兰 STEP | “分布圆直径改为 90，端面孔直径改为 10” | [选「均布六孔」下载](https://dgutljt.github.io/zw3d-native-modeling/#30) · [重建](references/flange96.md) |
| 拿到一张 DXF，想先做个样件 | 按外轮廓和孔层做一件 12 mm 厚的摇臂，再移动第 4 个孔 | [从图纸到零件](https://dgutljt.github.io/zw3d-native-modeling/#6) |
| 同一零件要交四种规格 | 一次启动中望，分别生成四版法兰。每版都能单独接着改 | [本机实测 23.38 秒](https://github.com/dgutljt/zw3d-native-modeling/releases/tag/v9.9) · [复现](references/batch98.md) |

四版法兰的计时包含生成、重开和 STEP 导出，使用本机中望 3D 2026，编译缓存已预热。

示例库的 **30 个零件、102 个版本**全部完成了原生建模实测。其中 94 版可以在图上改尺寸，也能下载原版 STEP。[离线示例库](https://github.com/dgutljt/zw3d-native-modeling/releases/download/v10.1.1/ZW3D-examples_v10.1.1.html) · [从零画孔板](https://dgutljt.github.io/zw3d-native-modeling/plate.html) · [画回转剖面](https://dgutljt.github.io/zw3d-native-modeling/lathe.html)

## 反馈与建议

[🐛 Bug 反馈](https://github.com/dgutljt/zw3d-native-modeling/issues/new?template=bug.yml)　·　[💡 功能建议](https://github.com/dgutljt/zw3d-native-modeling/issues/new?template=feature.yml)　·　[📐 建模案例](https://github.com/dgutljt/zw3d-native-modeling/issues/new?template=modeling.yml)　·　[💬 使用交流](https://github.com/dgutljt/zw3d-native-modeling/issues/new?template=help.yml)　·　[⭐ 体验评价](https://github.com/dgutljt/zw3d-native-modeling/issues/new?template=experience.yml)

选一类，写一句话就能提交。[看已有反馈和回复](https://github.com/dgutljt/zw3d-native-modeling/issues)。在[在线示例库](https://dgutljt.github.io/zw3d-native-modeling/)点「反馈」可带上当前示例编号。GitHub 留言公开，请勿提交私人图纸、模型或日志。[没有 GitHub 账号？复制反馈文字](https://dgutljt.github.io/zw3d-native-modeling/feedback.html#copy) 给分享者。

## 直接用 Skill，还是接 MCP？

- **直接用 Skill**　解压就能试。需要边看边改时用 [连续改型](references/live84.md)，保留一次中望后台。
- **Skill + MCP**　适合已经会调本机工具的助手。[生成五端连接配置](references/mcp_clients.md)后，助手可以直接传中文和参数。[查看六个工具](references/mcp.md)。默认只开放检查和预览。无需安装额外 Python 包。

两个入口共用建模引擎。止口盘新建后连改三次，纯 Skill 和 MCP 的全程中位数分别为 **23.26 秒** 和 **23.45 秒**。连续改型速度接近，纯 Skill 占用的上下文更少。[看三端实测与复现方法](examples/benchmark101.md)

## 在本机试一次

[下载一体包](https://github.com/dgutljt/zw3d-native-modeling/releases/download/v10.1.1/ZW3D-Starter_v10.1.1.zip)，完整解压，打开 `ZW3D-Starter/START.html`。选择 Codex、WorkBuddy、DeepSeek Harness（DSH）、Claude Code 或 Cursor，复制试改请求，把解压位置告诉它。后两端已验证目录安装与本地命令，客户端自动发现和实际对话待验证。**第一次只预览**，你会看到定位板的第一个沉孔从 Ø12 改到 Ø14，板厚保持 15 mm。

- 首次使用可在解压后的 `ZW3D-Starter` 目录运行 `.\tools\setup_windows.ps1`，选定可信 Python 后检查本机工具。默认不改配置。[客户端设置](references/clients.md) · [运行条件](references/runtime.md)
- [一体包校验值](https://github.com/dgutljt/zw3d-native-modeling/releases/download/v10.1.1/ZW3D-Starter_v10.1.1.zip.sha256) · [精简运行包](https://github.com/dgutljt/zw3d-native-modeling/releases/download/v10.1.1/zw3d-native-modeling_v10.1.1.zip) · [升级与回滚](UPGRADE.md) · [更新记录](CHANGELOG.md)

<details>
<summary><strong>用 PowerShell 预览第一个零件，或让助手检查环境</strong></summary>

**交给本机助手做首次检查**　将解压目录告诉本机助手，附上这句话。

> 从我指定的目录读取 SKILL.md，使用你当前可信的本地 64 位 Python 3.11+，通过该包的 scripts/client.py 运行 --welcome --require native。只做本机文件检查和离线预览，告诉我当前版本、能否定位中望和 Zig，有缺项只说下一步。不安装、不启动 CAD。

如果选择直接运行以下命令，请先在 PowerShell 进入含 `SKILL.md` 的目录，然后进行以下步骤。

1. 从 [Releases](https://github.com/dgutljt/zw3d-native-modeling/releases/latest) 下载带版本号的 `zw3d-native-modeling_v*.zip` 和同名 `.sha256`。可用 PowerShell 的 `Get-FileHash` 对照校验值。把 ZIP 解压到新目录，进入包含 `SKILL.md` 和 `scripts` 的那一层。使用源码时直接进入仓库根目录。
2. 不清楚下载的版本或本机有没有 Python 时，先在 PowerShell 运行下面几行。它们显示技能包标题和常见安装位置，不启动任何候选程序。没有结果可查[宿主自带的解释器和其他路径](references/clients.md#第一次用)。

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

3. 核实来源，将第一行换成本机可信的 64 位 Python 3.11+ 绝对路径。只用标准库，无需安装中望或编译器。

~~~powershell
$Py = 'C:\Tools\Python312\python.exe'
$S = (Get-Location).Path
$entry = Join-Path $S 'scripts\client.py'
& $Py -I -B -X utf8 $entry --welcome
~~~

先看当前入口、Python 和各端安装版号，再看止口盘预览的 **中心孔 Ø34、盘厚 16、8 个 Ø8 孔**。不会启动 CAD 或写入模型。想看支持哪些说法，可将 `--welcome` 换成 `-- --index`。后续示例中客户端参数放在 `--` 前，建模参数放在后面。

**写文件前先换目录**　`$S` 与 `$entry` 已记录绝对路径。下面用一个独立的本机目录存放输出，避免作业文件混进安装目录，影响升级。也可换成与 APPDATA 同盘的自选短路径。

~~~powershell
$jobs = Join-Path $env:LOCALAPPDATA 'ZwJobs'
[System.IO.Directory]::CreateDirectory($jobs) | Out-Null
Set-Location -LiteralPath $jobs -ErrorAction Stop
~~~

</details>

<details>
<summary><strong>试做孔板、画轮廓，或从自己的 DXF 开始</strong></summary>

以下示例使用上一步设置的 `$Py`、`$S` 和 `$entry`。

## 用画布设计，选一版接着改

浏览器打开运行包里的 `assets/plate.html`。点“导向底座”，拖动上方紫色槽，观察尺寸，切到三维预览。复制完整中文到本机，告诉客户端“按这句先离线预览”。只有获得授权后才执行建模。会话中 `:try 槽总长加4` 试改，`:apply` 应用。`:back` 回到上一版，`:history` 列出各版，`:use 3` 选回第 3 轮。[从启动到交接的实测步骤](examples/guide.md)

## 先试一块带孔阵的圆角板

~~~powershell
$mix = '原生参数板168×120×14，四角R12，居中孔阵4列4行，孔距42×28，D10，中心孔D30，定位孔(70,0)D8，材料Q235，命名联动孔板'
& $Py -I -B -X utf8 $entry -- --brief --do $mix --then '中心孔直径改为32，孔2右移3，孔阵孔径加2，孔距不变' --sketch .\孔板.html
~~~

打开生成的孔板文件，点独立孔改直径和位置，点阵列孔改整组。此处孔 1 和孔 2 独立，孔 3～18 联动。[四个示例和实测耗时](examples/interactive.md)提供从初版到末版的完整命令。连续调整优先用 [逐句会话](references/live84.md)。偶尔只做一次，可在分隔符前加 [`--fast`](references/runtime.md) 加速原生启动。

## 直接在图上选改

在技能目录外的可写工作目录运行。首行定义一块板，第二行新建一份离线网页。用浏览器打开，点孔 1，把直径改为 14，复制生成的短句替换最后一行引号中的内容。

~~~powershell
$part = '原生参数板120×80×12，通孔(-28,0)D12，通孔(28,14)D10，材料Q235，命名双孔底板'
& $Py -I -B -X utf8 $entry -- --do $part --sketch .\双孔板.html
& $Py -I -B -X utf8 $entry -- --brief --do $part --then "孔1直径改为14" --final-only
~~~

网页保留原图并整理改动。最后一行离线预览新尺寸。原生执行时加上 `--step --out .\新版 --execute`，环境要求见下文。已有上轮作业时可用 `--next .\上轮 --do "孔1直径改为14"`。本机一次实测中，后台已启动后，连续三次改值各用 1.59 至 1.64 秒，包含保存、重开和 STEP 导出。[查看计时口径和完整命令](examples/native-plate.md)。

## 自己排一块 48 孔板

~~~powershell
$plate = '零件多孔板;材料Q355B;轮廓厚12(0,0)(168,0)(168,128)(0,128)闭合;孔阵列(14,14)8列6行列距20行距20D6'
& $Py -I -B -X utf8 $entry -- --do $plate --then "孔25直径改为8，孔25右移2" --then "列距改为19，行距改为19" --sketch .\孔板.svg
~~~

只需 Python。打开新建的 `孔板.svg`，找第 4 行首孔。它应位于 (16,71)，比同列其他孔向右偏 2 mm。下一步见[改变基准孔径](examples/README.md#8矩形多孔板)。另有[同一块板三轮建模的计时与复现命令](examples/performance.md)，本机中位数从 26.74 秒降至 21.33 秒。

## 用自己的图纸试一件

没有图纸也能试。可在[在线导览](https://dgutljt.github.io/zw3d-native-modeling/#6)保存示例 DXF，或用安装包自带的脚本在当前目录新建。已有 `rocker.dxf` 时跳过第一条。只生成轮廓图时，无需 CAD、编译器或第三方库。

~~~powershell
& $Py -I -B -X utf8 "$S/scripts/make_rocker.py" .\rocker.dxf
& $Py -I -B -X utf8 $entry -- --dxf .\rocker.dxf --layers
$rocker = @('--dxf','.\rocker.dxf','--thickness','12','--outline-layer','OUTLINE','--holes-layer','HOLES','--title','三角摇臂','--material','Q355B')
& $Py -I -B -X utf8 $entry -- @rocker --sketch .\摇臂.svg
~~~

打开 `摇臂.svg`，应看到三段直线、三段圆弧和四个通孔。再画一版，检查第 4 孔的位置和直径。

~~~powershell
$changes = @('--then','厚度改为16，通孔1直径改为24','--then','孔4移到(29,20)，通孔4直径改为32')
& $Py -I -B -X utf8 $entry -- @rocker @changes --sketch .\改后.svg
~~~

自己的图纸需为毫米制单外形文本 DXF。没有注明单位时先确认比例。只钻明确指定的通孔层。SVG 仅供核对，不含工程图公差。要做出原生件，请先按下文准备本机环境，在 `@rocker @changes` 后接 `--final-only --step --out .\摇臂末版 --execute`。要保留中间版本就去掉 `--final-only`。[查看完整例子](examples/README.md#6三角摇臂)

</details>

<details>
<summary><strong>配置本机中望 3D，保存原生件和 STEP</strong></summary>

以下命令使用上面 PowerShell 示例设置的 `$Py` 和 `$entry`。

## 保留旧版或逐端升级

可以一直从解压目录直接运行，先在 `--check` 中确认版号和入口。需要替换已安装版本时，可从完整源码使用[可选升级与回滚工具](UPGRADE.md)。默认只预览，一次选择一端，保留原有私有工具配置。

## 生成原生文件

| 用途 | 本机条件 |
|---|---|
| 创建或修改 Z3PRT、Z3ASM | Windows x64，已许可的中望 3D 2026、同版 C++ SDK、Zig 0.13.0 |
| 读矢量 PDF、深度分析 STEP、处理 DWG | 按需准备[相应依赖](references/runtime.md)，基础预览和常规原生建模无需全部安装 |
| 给客户端自动发现 | 将整个 `zw3d-native-modeling` 文件夹放到对应的技能目录。保留旧版备份，并在会话中确认实际读取版本 |

**首次配置**　先用 `& $Py -I -B -X utf8 $entry --check`。若文件已定位且来源可信，可跳到下方实际执行。首次缺工具时用 `--setup` 只读列出候选。核实程序来源、版本、安装目录和摘要。下列路径仅作示例。配置预览不会运行 Zig。

~~~powershell
& $Py -I -B -X utf8 $entry --setup
$Zw = 'C:\Program Files\ZWSOFT\ZW3D 2026'
$Zig = 'C:\Tools\zig-0.13.0\zig.exe'
& $Py -I -B -X utf8 $entry --setup --zw3d-home $Zw --zig $Zig
~~~

只试一次时，可用 `& $Py -I -B -X utf8 $entry --zw3d-home $Zw --zig $Zig --check`，执行时将同一对路径放在 `--` 之前。[详见示例](references/clients.md)。需要减少作业占用时可在分隔符前加 [`--lean`](references/runtime.md)，仅对本次新建并成功退出的会话生效。

需要长期使用时，确认无误后新建当前用户的工具配置。已有文件会保留。各客户端可共用该配置，也可用 [`--config`](references/clients.md) 分别指定。

~~~powershell
& $Py -I -B -X utf8 $entry --setup --zw3d-home $Zw --zig $Zig --apply
& $Py -I -B -X utf8 $entry --check
~~~

**可选，减少重复编译**　首次编译可能需要生成 Zig 运行库。频繁换作业目录时，可在技能和作业目录之外新建一个本人专用的可信缓存目录。将 `$ZwCache` 设为该目录的本机绝对路径，在 `--` 前加 `--zig-cache $ZwCache`。各端分别指定同一路径即可复用，参数仅本次生效。[查看设置和示例](references/runtime83.md#跨作业复用-zig-缓存)。

**实际执行**　确认有权启动本机程序、编译并临时加载插件。请先阅读[运行与隔离](references/runtime.md#每次原生执行)。在技能目录外、与 `APPDATA` 同盘的可写短路径运行。已有中望进程或 8000 端口被占用时应停止，程序不会操作现有窗口或键鼠。只用可信输入副本，输出目录必须尚未存在。

~~~powershell
# 先将路径换成与 APPDATA 同盘的已有可写短目录
Set-Location -LiteralPath 'C:\ZwJobs' -ErrorAction Stop
$job = @('--do','新建原生止口盘','--then','中心孔改为34','--then','盘厚加2，六孔改八孔，沉孔跟随')
& $Py -I -B -X utf8 $entry --host workbuddy -- --brief @job --step --out .\盘A --execute
& $Py -I -B -X utf8 $entry --host dsh -- --brief --next .\盘A --do "中心孔改为36"
~~~

第一条在一次后台会话中保存三版，交付件在 `盘A\r03\pack`。第二条从末版预览改动。实际续改再指定新的 `--out` 和 `--execute`。想保留设计关系，请保存完整作业目录或[导出交接副本](references/handoff83.md)。

## 看一眼建模结果

有 OCP、NumPy 和 Pillow 的环境可以直接从 STEP 生成 [PNG 或可旋转的离线 HTML](references/view86.md)，无需再启动中望。用 `--back` 看背面，或用 `--angle 0 90` 看顶面。

~~~powershell
& $Py -I -B -X utf8 $entry -- --view .\盘A --out .\止口盘.png
& $Py -I -B -X utf8 $entry -- --view .\盘A --out .\止口盘.html
~~~

对比两版时加 `--before 旧作业目录`，保持同一视角切换。HTML 内嵌几何数据，只分享给有权查看模型的人。

</details>

## 更多建模示例

| 当前需要 | 入口 |
|---|---|
| 建可在中望中改变量的矩形板 | [原生参数板](references/plate90.md) · [四版实测](examples/native-plate.md) |
| 从 DXF 建板件、按图层开通窗和浅腔 | [双耳定位板](examples/panel.md) · [DXF 图层](references/dxf88.md) |
| 画不规则盲腔、斜槽、平底沉孔 | [窗腔](references/recess90.md) · [沉孔](references/profile87.md) · [选改尺寸](references/sheet90.md) |
| 按孔位推导相切轮廓、批量排孔与改单孔 | [相切外形](references/hull89.md) · [矩形阵列](references/grid89.md) |
| 沿直线和圆弧画连杆、斜面弯臂 | [中文轮廓、通孔与长圆槽](references/profile87.md) |
| 已知多步，或只想建最后一版 | [`--then` 和 `--final-only`](references/batches86.md) |
| 做一步看一步，少传重复内容 | [`--live --brief`](references/brief85.md) · [查结构和逐句续改](references/live84.md) |
| 选中一组孔，命名后继续改 | [几何选改](references/select84.md) · [中文短句](references/do85.md) |
| 加孔、槽、凸台、沉孔、环槽或圆角 | [面上追加](references/append85.md) · [复杂组合件](references/compact.md) |
| 弯管、方圆过渡、原生配置和特征复用 | [弯管](references/path83.md) · [混合放样](references/hybrid.md) · [配置](references/config82.md) · [模块](references/modules82.md) |
| 读图、拆件、装配和故障续建 | [视图](references/drawing_views.md) · [导入](references/exchange.md) · [装配](references/assemble.md) · [保存点](references/resume84.md) · [完整目录](references/catalog.md) |

## 能力边界

- 中文短句支持明确的尺寸和关系。存在多种可能时请给基准、方向、位置或候选编号。任意曲面加工、从 STEP 恢复原厂参数树、陌生散件自动装对均不作保证。[试装结果](references/fit.md)须人工确认。
- 斜面追加面向可确认局部坐标的平面。90° 沉头用通孔的 45° 入口倒角实现。材料与质量、配合、公差、可制造性仍需按工程用途复核。
- 本地脚本可以离线工作。使用聊天客户端前请核实模型、附件和回执的共享范围。`--host` 用来标记来源。三端本机运行结果不代表每一台电脑都能自动发现技能或启动中望。

## 从源码测试与打包

[![Windows 离线检查](https://github.com/dgutljt/zw3d-native-modeling/actions/workflows/offline.yml/badge.svg)](https://github.com/dgutljt/zw3d-native-modeling/actions/workflows/offline.yml)

在完整源码根目录执行下列命令。完整源码包含自动发现的离线测试。Windows 上可用以下命令验证，不需要 CAD。可选库缺失的测试会标明跳过。CI 不调用真实中望。

~~~powershell
& $Py -I -B -X utf8 .\tools\offline_ci.py
& $Py -I -B -X utf8 .\tools\package_skill.py --audit
& $Py -I -B -X utf8 .\tools\package_skill.py --output ..\zw3d-native-modeling_v10.1.1.zip
~~~

打包只收录[清单](tools/runtime-files.txt)中的运行文件，另写 SHA-256。请勿提交工具配置、SDK、插件、私有模型或日志。本项目采用 [MIT 许可证](LICENSE)。分发副本或实质性部分时请保留版权和许可声明。中望软件、SDK 及第三方依赖遵循各自许可。详见[第三方说明](NOTICE.md)和[隐私与问题反馈](PRIVACY.md)。

本项目独立开发，与中望软件及各客户端厂商无隶属关系。
