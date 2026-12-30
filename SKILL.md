---
name: zw3d-native-modeling
license: MIT
description: 中望3D（ZW3D）原生建模、孔槽、连续改型、曲面实体混合、配置、特征复用、STEP 拆件与装配。Z3PRT、Z3ASM、DWG/DXF/PDF。
---

# 中望 3D 原生建模 V10.1.1

核对任务书与参考，澄清歧义。$S 为本目录，$Py 为可信 64 位 Python 3.11+。[客户端](references/clients.md) · [首次检查](references/setup100.md)

~~~powershell
$c = @('-I','-B','-X','utf8',"$S/scripts/client.py",'--','--brief')
& $Py @c --do "原生参数板80×60×8，四角R8，通孔(0,0)D10"
& $Py @c --on .\齿轮.stp --do "6个D7孔改为7.2"
& $Py @c --next .\上轮 --do "这些孔再扩大0.2"
~~~

[示例 --example 10.2](references/examples97.md) [用法](references/do85.md) [追加](references/append85.md) [命名](references/select84.md) [孔槽板](references/plate90.md) [离线画板](assets/plate.html) [回转](references/lathe93.md) [法兰](references/flange96.md) [--from-step 重建](references/from_step95.md) [轮廓](references/profile87.md) [DXF](references/dxf88.md) [孔阵](references/grid89.md) [窗腔](references/recess90.md)。--index 查参，[独立多件 --batch](references/batch98.md) [--then](references/batches86.md)，[--live 试改与选版](references/live84.md)，[--handoff](references/handoff83.md)。[拖点](references/sheet90.md) --sketch 图.html [看图](references/view86.md)。

[弯管](references/path83.md) [混合](references/hybrid.md) [配置](references/config82.md) [导入](references/exchange.md) 保留原位 [试装](references/fit.md) 散件只提试装方案 [其他](references/catalog.md)

[可选本机 MCP](references/mcp.md) 与脚本共用引擎。一次作业只走一个入口。

默认预览。按[运行要求](references/runtime.md#每次原生执行)核环境，获授权加 --out 新目录 --execute。改副本，后台串行，已有中望或端口占用即停，不接管窗口键鼠。复核受影响项，交付 pack，说明限制。
