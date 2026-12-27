# 联动改型、已有件识别和 STEP 重建候选

将 `$S` 设为技能目录。所有输出另选新目录，使用已确认的工作副本。只有 `zw3d.py` 加 `--execute` 才运行中望。联动表和 STEP 提取可以单独离线运行。

## 一张参数表驱动多件

从 [联动表](../assets/linkage.json) 开始。输入轴直径由 20 改为 22 mm，齿宽由 18 改为 20 mm，轴长随公式由 42 变成 44 mm。小齿轮孔径跟随输入轴，两轮齿宽同步变化，大齿轮孔径保持 30 mm。删去齿宽改值再算时，受影响的只有轴和小齿轮。

```powershell
python -B "$S/scripts/linkage.py" "$S/assets/linkage.json" --out .\dimensions
python -B "$S/scripts/zw3d.py" turn .\dimensions\updated\shaft.json --out .\shaftPlan
python -B "$S/scripts/zw3d.py" gear .\dimensions\updated\pinion.json --out .\gearPlan
```

- `parameters` 存放独立数值，`changes` 只覆盖独立量。变量名以英文字母开头，可接英文字母、数字和下划线。字段名标出单位。同名量只定义一次。`formulas` 自动按依赖排序，循环、未知名称、越界和无效数值会报错。
- `formulas` 用普通算式，模型 `input` 中用以 `=` 开头的字符串绑定数值。例如 `"bore_mm":"=shaft_mm"`，`"xyz_mm":["=center_mm",0,0]`。支持 `+ - * / % **`、`pi`、`sqrt abs min max hypot round ceil floor sind cosd tand`。三角函数用度，幂指数绝对值不超过 16。整数齿数用原始整数或显式取整。尺寸精度由目标命令检查。
- 可用 `checks` 同时约束新旧两组，例如 `"轴肩余量":"d1_mm + 4 <= d2_mm"`。数值相等判断优先写成 `abs(a-b) < 0.000001`。每项 `models` 提供目标 `mode` 和 `input`，支持任意深度至 47 层的 JSON 数组和对象。路径字段按生成后的 JSON 所在位置填写。
- 对照 `report.json` 的 `changed_values`、`affected` 和 `diff`。其中 `diff` 逐项列出变动的模型字段及新旧值，`bindings` 和 `dependencies` 可以追溯来源。Python 调用 `linkage.plan(spec)` 返回同一结构，`linkage.write(spec,out)` 还会落盘。联动发生在生成输入时，原生文件之间无需建立外部引用。
- 检查 `base` 和 `updated` 目录下的命令输入，按 `modes` 指示的目标命令逐件校验，再在新目录执行改型，重新装配并核对安装尺寸和间隙。模型的变更范围由实际输入差异决定。已有装配引用的子件同名重建时仍要复核装配。

## 在副本识别并改动驱动变量

先用只含 `source` 的 JSON 发现变量，例如 `{"source":"sleeve/pack/Demo_阶梯轴套.Z3PRT"}`。路径相对该 JSON。查看 `verified.json` 的 `before.variables`。只有 `editable_mm` 为真的独立毫米值才可修改。发现模式在临时副本再生并读取，不另存成品。

[改型例子](../assets/edit.json) 以 [阶梯轴套](../assets/sleeve.json) 为基准。下面的命令在新的工作目录执行。

```powershell
python -B "$S/scripts/zw3d.py" turn "$S/assets/sleeve.json" --out .\sleeve --execute
Copy-Item -LiteralPath "$S/assets/edit.json" -Destination .\edit.json
python -B "$S/scripts/zw3d.py" edit .\edit.json --out .\edited --execute
```

输入 `name` 默认为新件名。装配复验需要保留原文件名与根名时，按[同名副本](local_edit.md)显式选择并绑定原件摘要。`set_mm` 填要改的独立变量，正数、最多三位小数。按需要给出 `expect_span_mm` 的 X、Y、Z 总尺寸和 `expect_volume_mm3`。示例把 `sLen1` 从 18 调到 21 mm，`sBore` 从 20 调到 22 mm。重开后总长应为 41 mm，外径 42 mm，体积约 20869.60 mm³。

`edit` 仅接收独立 Z3PRT，模型须有可再生特征和正体积。程序复制源件、拒绝外部链接、再生、另存到 `pack`、重开改件和基准副本，再核对文件哈希、驱动值、表达式、材料、特征、实体数量、包围盒和体积。结果见 `before`、`after`、`changed` 及尺寸和体积差。几何未出现可测量的总尺寸或体积变化时不予通过。外形不变的局部移位需另做特征测量。改变齿形、齿数或主动增加特征时，按相应建模命令重新生成。

## 从 STEP 恢复阶梯轴或轴套的候选尺寸

```powershell
python -B "$S/scripts/step_probe.py" .\edited\pack\Demo_改型轴套.stp --out .\recovered --material 45钢
python -B "$S/scripts/zw3d.py" turn .\recovered\turn.json --out .\rebuilt --execute
```

提取器读取不超过 16 MiB 的毫米制单实体 STEP。由圆柱面、整圆边界、端面位置和朝向识别 +Z 同轴直径段和等径通孔。适合中望导出的简单阶梯轴或轴套。倒角、圆角、盲孔、键槽、部分圆弧、多实体和装配等超出该识别范围。对于复杂几何先用原生模型及图纸确认特征。

先看 `report.json` 中的 `origin_mm`、`cylinders`、`turn` 和 `expected_volume_mm3`。材料由用户资料提供，默认“待定”。重建件以轴线下端为新原点，装配时还原原点偏置。核实图纸和实测几何后再生成原生件，比较 `turn` 重开读数和独立来源的体积及尺寸。STEP 提供几何线索，重建得到新的特征历史。
