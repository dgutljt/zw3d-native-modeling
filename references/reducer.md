# 两级样机、连续改型与视觉复核

V6 沿用 `V5_Twin.Z3ASM`，便于对照旧样机。此模板只验证平行轴两级直齿几何联动，全部固定，轴孔取公称尺寸。传扭、密封、承载、制造和运动副另核。先按任务书和参考实物独立列出功能、接口与必需件，再对照模型。模板自动生成的清单只适用于这台样机。

若题意允许，计算可止于差速器前。若需演示转弯，则从末轮、差壳、行星轴、行星轮和侧轮追到左右半轴。对称开式差速器按统一正方向核算，两端转速均值须等于壳速，转弯还应有实际速差。仅有空壳、固定齿轮组或零干涉记录都不能证明这一点。

## 基准与改型

先读[运行条件](runtime.md)，`$S` 指向技能目录。每步用新目录。实机步骤仅在已获授权并核实上一步结果后串行执行。日常复查已有作业可直接看下一节。

~~~powershell
python -B "$S/scripts/zw3d.py" reducer "$S/assets/reducer.json" --out .\dry
~~~

核对 `dry/plan.json` 中的参数、传动比和布局。按 [train.json](../assets/train.json)，模数 2、2.5 mm，齿数 20/50、24/60。中心距为两节圆半径之和各加样例增量 0.08 mm。齿宽沿 Z 分别在 8～28、38～62 mm。三轴沿 +Z，X 坐标 0、70.08、175.16 mm，偶数齿从动轮错半齿相位。

~~~powershell
python -B "$S/scripts/zw3d.py" reducer "$S/assets/reducer.json" --out .\baseline --execute
python -B "$S/scripts/zw3d.py" clash .\baseline\clash.json --out .\baseline_check --execute
python -B "$S/scripts/zw3d.py" audit .\baseline\audit.json --out .\baseline_views --execute
~~~

在 `baseline` 同级新建 `variant.json`。`previous` 指向本机可信、已验证的同版完整作业，需保留 `reuse.json` 所指子作业。展示包或孤立 `pack` 不能代替。若旧目录已移走，按目标参数去掉 `previous` 全建。批量预制可改用 `reuse` 逐项指定来源，两者互斥。核每项输入、回读和哈希。

~~~json
{"previous":"baseline","changes":{"z4":62},"root":"V5_Twin.Z3ASM"}
~~~

~~~powershell
python -B "$S/scripts/zw3d.py" reducer .\variant.json --out .\variant_plan
~~~

**连续改型先防回退。** `changes` 覆盖模板默认值，`previous` 只选择复用来源。核 `plan.json` 中 `previous_diff` 的上次实值与本次目标。`implicit_resets` 非空时只出计划，编译和执行会被阻止。例如上次用 62 齿，这次仅调 `delta`，要保留 62 齿就显式写 `"changes":{"z4":62,"delta":0.1}`，有意回到 60 齿也须写出 `"z4":60`。重新规划后再执行。`affected` 相对模板，`to_rebuild` 表示待建任务，均不能代替实际装位对照。通用[联动与试改](linkage.md)另见说明。

~~~powershell
python -B "$S/scripts/zw3d.py" reducer .\variant.json --out .\variant --execute
python -B "$S/scripts/zw3d.py" clash .\variant\clash.json --out .\variant_check --execute
python -B "$S/scripts/zw3d.py" audit .\variant\audit.json --out .\variant_views --execute
~~~

## 离线对照与验收

~~~powershell
python -B "$S/scripts/change_review.py" .\baseline .\variant --out .\change01
python -B "$S/scripts/change_review.py" .\baseline_check .\variant_check --out .\change02
~~~

两条[离线对照](change_review.md)按需选用，分别核建模差异和干涉检查范围。可用 `--criteria` 指向独立验收清单以核数量、位姿，视图另看。下表为计算预期，异机验收可将示例 62 换为 64，从 60 齿基准开始。

| 末轮齿数 | 总比 | 二级中心距 mm | 输出轴 X mm | 齿顶直径 mm |
|---|---|---|---|---|
| 60 | 6.25 | 105.08 | 175.16 | 155 |
| 62 | 6.45833 | 107.58 | 177.66 | 160 |
| 64 | 6.66667 | 110.08 | 180.16 | 165 |

- 核 `verified.json` 的 `built` 和 `reused`。从完整基准只改末轮齿数时预期重建 `g4` 和 `case` 两项，即末轮、主壳、盖三件。还要核输出轴、轴承、座孔、螺钉和销的位置及齿相。
- 每版 14 种、25 个实例，含三轴、四轮、六轴承、两件箱体、八螺钉、两销。综合验机核 300 对静态交叠及 12 视图。两项各查 `passed`。`clash` 默认不测间隙，疑点见[多姿态检查](mechanism.md)。`clash`、`audit` 或 `refit` 返回 2 时查报告，未知项不得按通过处理。
- `pack` 中主装和全部 Z3PRT 一起移动，STEP 仅供交换。异机验收另将整包复制至新目录，依[迁移检查](migration.md)以 `inspect`、`--root V5_Twin.Z3ASM` 和 `--execute` 核对实际引用。

## 其他原生装配的 audit 清单

~~~json
{
  "pack":"pack","root":"Pair.Z3ASM","strict":true,
  "required":{"Pinion.Z3PRT":1,"Wheel.Z3PRT":1},
  "focus":["Pinion.Z3PRT","Wheel.Z3PRT"],
  "connections":[["Pinion.Z3PRT","Wheel.Z3PRT",80]]
}
~~~

- `required` 填独立要求的件名和正整数数量。`strict` 同查多件。`case` 标壳体，`focus` 标局部组。`connections` 查两个唯一实例原点的 XY 距离，适用于平行 Z 轴，示例 80 mm 按图替换。齿宽重合与相位另核。
- `expected` 填全套根坐标位姿，逐项给 `file` 和 `matrix` 或 `xyz_mm`、`rpy_deg`。只核几何时省略 `mode`。要求固定、自由、锁定、同轴及端面配合时，逐项写 `fixed`、`free`、`lock`、`journal`。同名同位实例用实际 `path` 区分，例如 `-2/55/158`。嵌套件可给 `parent_modes`，按从根向下的顺序列父级实例模式，不含叶件。
- 核对 `constraint_checks` 和未验证项。只有状态或配合数不足以确认配合类型，锁定和同轴配合需原始装配作业回执。单独的静态检查可能缺少这些记录，可用装配作业加对应干涉记录做[离线对照](change_review.md)。约束模式未证明真实自由度、指定配合面或转动范围。须验证能动时另做运动回读。
- 看 `overview.png` 及 `views` 的局部、叠图与剖面，查遮挡、紧固件、漏件和穿透。`cut_y_mm` 指定 Y 截面，源自 STL 网格与实读矩阵。分解图只供识别，装拆顺序另核。
