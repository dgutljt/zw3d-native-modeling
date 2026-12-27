# 中望 3D 原生建模 · ZW3D Native Modeling

[![Windows 离线检查](https://github.com/dgutljt/zw3d-native-modeling/actions/workflows/offline.yml/badge.svg)](https://github.com/dgutljt/zw3d-native-modeling/actions/workflows/offline.yml)
[在线旋转模型](https://dgutljt.github.io/zw3d-native-modeling/) · [下载运行包](https://github.com/dgutljt/zw3d-native-modeling/releases/latest) · [English](README_EN.md) · [实做示例](examples/README.md) · [更新记录](CHANGELOG.md) · [三端配置](references/clients.md)

**用中文给出尺寸，在本机中望 3D 建件，再接着改。** 可以从一句话、一份 STEP、一个原生单件或上轮作业开始。适用于 Codex、WorkBuddy 和 DeepSeek Harness（DSH），也可以直接从终端运行。

![中望原生建模导出的三个示例。斜耳支座、偏置方圆过渡件和带端面环槽的止口盘](docs/examples.png)

**[试转双耳定位板](https://dgutljt.github.io/zw3d-native-modeling/#9) · [点选尺寸](https://dgutljt.github.io/zw3d-native-modeling/panel.html) · [下载离线三维示例](https://github.com/dgutljt/zw3d-native-modeling/releases/download/v9.0/ZW3D-examples_v9.0.html)**　保存到本地后用浏览器打开。对比12 个零件的 40 个状态，旋转、缩放，复制对应的建模指令。无需联网或安装 CAD。几何来自实际导出的 STEP。也可按[示例](examples/README.md)从头复现。

> **V9.0**　[原生双孔板](https://dgutljt.github.io/zw3d-native-modeling/#11)的长宽厚、孔心和直径可在中望里改变量。复杂板件可以按 DXF 图层切出通窗和盲腔，或在中文轮廓中直接写平底沉孔。已有几项修改时，可在[图上选尺寸](references/sheet90.md)，一次给出全部改动。

## 先试一条指令

1. 从 [Releases](https://github.com/dgutljt/zw3d-native-modeling/releases/latest) 下载 `zw3d-native-modeling_v9.0.zip` 和同名 `.sha256`。可用 PowerShell 的 `Get-FileHash` 对照校验值。把 ZIP 解压到新目录，进入包含 `SKILL.md` 和 `scripts` 的那一层。使用源码时直接进入仓库根目录。
2. 准备可信的 64 位 Python 3.11+。把下面的解释器路径改成本机实际值。基础预览只用标准库，无需安装中望或编译器。
3. 在 PowerShell 运行以下命令。`--host` 可换成 `workbuddy` 或 `dsh`，不传时自动识别。客户端参数放在 `--` 前，建模参数放在后面。

~~~powershell
$Py = 'C:\Tools\Python312\python.exe'
$S = (Get-Location).Path
$entry = Join-Path $S 'scripts\client.py'
& $Py -I -B -X utf8 $entry --host codex --check --require offline
& $Py -I -B -X utf8 $entry -- --brief --do "新建原生止口盘" --then "中心孔改为34" --then "盘厚加2，六孔改八孔，沉孔跟随"
~~~

预览应显示末版 **中心孔 Ø34、盘厚 16、8 个 Ø8 孔**。不会启动 CAD 或写入模型。想看支持哪些说法，可用 `-- --index`。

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

没有图纸也能试。可在[在线导览](https://dgutljt.github.io/zw3d-native-modeling/#6)保存示例 DXF，或用安装包自带的脚本在当前目录新建。已有 `rocker.dxf` 时跳过第一条。建议先切换到独立的可写工作目录。只生成轮廓图时，无需 CAD、编译器或第三方库。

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

## 保留旧版或逐端升级

可以一直从解压目录直接运行，先在 `--check` 中确认版号和入口。需要替换已安装版本时，可从完整源码使用[可选升级与回滚工具](UPGRADE.md)。默认只预览，一次选择一端，保留原有私有工具配置。

## 生成原生文件

| 用途 | 本机条件 |
|---|---|
| 创建或修改 Z3PRT、Z3ASM | Windows x64，已许可的中望 3D 2026、同版 C++ SDK、Zig 0.13.0 |
| 读矢量 PDF、深度分析 STEP、处理 DWG | 按需准备[相应依赖](references/runtime.md)，基础预览和常规原生建模无需全部安装 |
| 给客户端自动发现 | 将整个 `zw3d-native-modeling` 文件夹放到对应的技能目录。保留旧版备份，并在会话中确认实际读取版本 |

**首次配置**　`--setup` 只读列出候选。先核实程序来源、版本、安装目录和摘要。下列路径仅作示例。配置预览不会运行 Zig。

~~~powershell
& $Py -I -B -X utf8 $entry --setup
$Zw = 'C:\Program Files\ZWSOFT\ZW3D 2026'
$Zig = 'C:\Tools\zig-0.13.0\zig.exe'
& $Py -I -B -X utf8 $entry --setup --zw3d-home $Zw --zig $Zig
~~~

只试一次时，可用 `& $Py -I -B -X utf8 $entry --zw3d-home $Zw --zig $Zig --check`，执行时将同一对路径放在 `--` 之前。[详见示例](references/clients.md)。需要减少作业占用时可在分隔符前加 [`--lean`](references/runtime.md)，仅对本次新建并成功退出的会话生效。

需要长期使用时，确认无误后新建当前用户的工具配置。已有文件会保留。三个客户端可共用该配置，也可用 [`--config`](references/clients.md) 分别指定。

~~~powershell
& $Py -I -B -X utf8 $entry --setup --zw3d-home $Zw --zig $Zig --apply
& $Py -I -B -X utf8 $entry --check
~~~

**可选，减少重复编译**　首次编译可能需要生成 Zig 运行库。频繁换作业目录时，可在技能和作业目录之外新建一个本人专用的可信缓存目录。将 `$ZwCache` 设为该目录的本机绝对路径，在 `--` 前加 `--zig-cache $ZwCache`。三端分别指定同一路径即可复用，参数仅本次生效。[查看设置和示例](references/runtime83.md#跨作业复用-zig-缓存)。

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

## 选一个适合的入口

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

完整源码包含自动发现的离线测试。Windows 上可用以下命令验证，不需要 CAD。可选库缺失的测试会标明跳过。CI 不调用真实中望。

~~~powershell
& $Py -I -B -X utf8 .\tools\offline_ci.py
& $Py -I -B -X utf8 .\tools\package_skill.py --audit
& $Py -I -B -X utf8 .\tools\package_skill.py --output ..\zw3d-native-modeling_v9.0.zip
~~~

打包只收录[清单](tools/runtime-files.txt)中的运行文件，另写 SHA-256。请勿提交工具配置、SDK、插件、私有模型或日志。详见[隐私与问题反馈](PRIVACY.md)和[发布范围](NOTICE.md)。

本项目独立开发，与中望软件及各客户端厂商无隶属关系。
