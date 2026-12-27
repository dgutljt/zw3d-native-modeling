---
name: zw3d-native-modeling
description: 用中望 3D（ZW3D）原生建模、追加孔槽凸台、连续改型、曲面实体混合、配置、特征复用、STEP 拆件与装配。Z3PRT、Z3ASM、DWG/DXF/PDF。
---

# 中望 3D 原生建模 V8.8

对照任务书与参考，核对歧义。$S 为本目录，$Py 为可信 64 位 Python 3.11+。[三端配置](references/clients.md)

~~~powershell
$c = "$S/scripts/client.py"
& $Py -I -B -X utf8 $c -- --brief --do "做一个外径120的法兰盘，厚18，中心孔40"
& $Py -I -B -X utf8 $c -- --brief --on .\齿轮.stp --do "6个D7孔改为7.2"
& $Py -I -B -X utf8 $c -- --brief --next .\上轮 --do "这些孔再扩大0.2"
~~~

[用法](references/do85.md) [追加](references/append85.md) [命名](references/select84.md) [轮廓](references/profile87.md) [DXF](references/dxf88.md) [支座](references/compact.md)。--index 查参，[--then](references/batches86.md)，[--live](references/brief85.md)，[--handoff](references/handoff83.md)。[看图](references/view86.md)。

[原生盘](references/drive83.md) [弯管](references/path83.md) [混合](references/hybrid.md) [配置](references/config82.md) [导入](references/exchange.md) 保留原位 [试装](references/fit.md) 全散仅候选 [读图](references/drawing_views.md) [其他](references/catalog.md)

默认预览。依[运行要求](references/runtime.md#每次原生执行)核环境，获授权加 --out 新目录 --execute。改副本，后台串行，已有中望或端口占用即停，不接管窗口键鼠。复核受影响项，交付 pack 并说明限制。
