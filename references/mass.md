# 材料、质量与重心

限定计算范围、版本、装配姿态和坐标系。质量仅指所列实体的理论质量。按几何体积乘均匀密度计算，各实例只计一次，多实体按实体累加，不扣重叠。重心按世界坐标以质量加权。复合材料应分体，只有项目明确批准等效均质假设时才用等效密度。油液、附件、实际称重、强度与惯量另核。

## 已有测量值

下例是格式样本。换成已确认的材料、单位、来源和实读体积。输入数字不得带单位后缀。每个实装实例单列，以唯一实例路径为 `id`。重复件用数量核对，不再乘一次。可用 `group` 按分总成统计。所有质心必须是同一世界坐标，不能混用零件原点、包围盒中心或局部质心。

~~~json
{
  "frame":"样机基准 / XYZ mm",
  "parts":{"Pin.Z3PRT":{"quantity":2,"volume_mm3":1000,"material":"40Cr","declared_material":"40Cr","density":7.85,"density_unit":"kg/L","density_source":"示例材料表","default_density_kg_m3":2643}},
  "instances":[{"part":"Pin.Z3PRT","id":"L","centroid_mm":[0,0,0],"group":"左"},
               {"part":"Pin.Z3PRT","id":"R","centroid_mm":[20,0,0],"group":"右"}]
}
~~~

~~~powershell
python -B "$S/scripts/mass_properties.py" .\input.json --out .\mass01 --require-centroid
python -B "$S/scripts/mass_properties.py" .\new.json --baseline .\mass01\mass.json --out .\mass02
~~~

密度可用 kg/m³、kg/L、g/cm³ 等。实读材料填 `material`，独立要求填 `declared_material`。未拆分混材填 `mixed:true` 并列未核。已批准的等效件单独填 `density_basis:"effective"` 及实际来源。可选 `default_density_kg_m3` 只作对照，不能替代材料表。比较两套结果前确认统计边界和坐标一致。仅同名件直接比较，改名、装配层级变动、同名异件必须另核。只有 `frame` 标签相同且均有重心才输出重心变化。

## 从模型采集

三种取数路线任选一条，输入路径相对清单。脚本只读。用[运行说明](runtime.md)的可信 Python，各次指定新目录。两种 STEP 路线都需 OCP。先核指纹、坐标单位和来源，按实例数、材料表和几何实读交叉核对。

~~~powershell
& $Py -I -B -X utf8 "$S/scripts/runtime_check.py" --ocp-dir $Ocp mass_input.py .\manifest.json --encoding gbk --out .\measured
& $Py -I -B -X utf8 "$S/scripts/runtime_check.py" mass_properties.py .\measured\input.json --out .\summary
~~~

仅原文件确为 GBK 才用该编码。依赖在解释器环境中时省略 `--ocp-dir`。

1. **STEP 单件或总成**。先按 [STEP 阅读](step_study.md) 确认 `id` 和路径。逐个含实体末级实例绑定材料，重复件也逐条填写，未绑定的实例列为缺项。无实体曲面不参与物性。材料由外部资料提供。多实体单件先确认材料可统一处理。

~~~json
{"mode":"step","frame":"总装 XYZ mm","step":"sample.stp","step_sha256":"原文件摘要",
 "by_id":{"0":{"occurrence":"0","material":"40Cr","density":7850,"density_unit":"kg/m3","density_source":"材料表第 1 项"}}}
~~~

2. **原生装配历史作业**。输入具有完整回读的 [V5 及以后作业](change_review.md)，以 `verified.json` 指纹绑定。按世界树取件名、实装数和实际材料属性，累加各实体体积。一般无质心，不用包围盒猜测。无 OCP 时也可运行。

~~~json
{"mode":"job","job":"baseline","verified_sha256":"验收记录摘要",
 "parts":{"Pin.Z3PRT":{"material":"40Cr","density":7.85,"density_unit":"kg/L","density_source":"图纸材料表"}}}
~~~

3. **逐件 STEP 加原生装位**。每种件单独积分一次，`matrix` 是零件局部坐标至实装世界坐标的 3×4 行主序刚性矩阵。必须先确认导出未变更零件原点。若一步导入多个含实体叶实例，只有确认同一均质组件才可显式设 `uniform_compound:true`。默认质量取 STEP 体积。需要用原生体积时将顶层 `volume_basis` 设为 `native`，另填顶层 `max_volume_relative_difference`（无量纲，按任务公差独立选定），每件补 `native`、`native_sha256`、`native_volume_mm3`、`volume_source`。每件比对 STEP 和原生体积，超差中止。原生值来自可信回读，脚本核原生文件指纹，不会启动中望重新称量。

~~~json
{"mode":"library","frame":"总装 XYZ mm","volume_basis":"step",
 "parts":{"Pin":{"step":"Pin.stp","step_sha256":"几何摘要","quantity":1,"material":"40Cr","density":7850,"density_unit":"kg/m3","density_source":"项目表"}},
 "instances":[{"id":"base/1","part":"Pin","matrix":[1,0,0,10,0,1,0,20,0,0,1,30]}]}
~~~

## 解读

`measurements.json` 为读取值，`input.json` 供计算，`mass.json` 和 `parts/groups/instances.csv` 给质量排序、缺项、密度冲突、总成和逐件结果。`complete` 表示所列范围的质量与重心均有数据，`mass_only` 表示仅质量可用，`incomplete` 只可参考已计小计，不能报告完整质量。检查 `effective_parts`、`issues` 和默认密度缺项。未提供的物件不能靠计算发现。程序错误返回 1，未完成或要求重心但缺重心返回 2。不得用材料名称或建模成功推断物性通过。
