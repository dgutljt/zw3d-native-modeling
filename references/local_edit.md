# 既有零件的测量与局部改型

先确认零件版本、目标尺寸、工况和应保持不变的接口。留原件、另建输出目录。改装配中所有同名件与只改某一处实例是两种需求。仅改一处时先另存独立零件，单独调整装配引用并复核。下列工具不替换任何原件，不改装配，不启动中望。

## 原生 Z3PRT 有可写驱动时

1. 优先用 [edit 发现模式](linkage.md)在原生副本查询变量。也可先用独立变量表估计影响。后者格式如下，不能用它确认变量可写。
2. 两份文件分别给出证据和目标。模型路径相对请求文件。实例列表来自当前装配树，每个路径唯一，按文件名匹配。未提供的装配引用不会自动发现。使用实际指纹，以下数值是格式示例。
3. 计划输出返回 0 时，先核 `plan.json` 和 `edit.json`，再用既有 `zw3d.py edit` 仅出离线计划。获准后才按[原生执行要求](runtime.md)在新目录执行。缺可写性证据时只生成 `discovery.json`。经原生发现后将其 `verified.json` 作为新证据重新规划。原件已变时校验会中止。

~~~json
{"source_sha256":"Z3PRT 摘要","rows":[{"name":"PilotLen","value":4.6,"expression":"4.6"},{"name":"z2","value":130.8,"expression":"126.2+PilotLen"}]}
~~~

~~~json
{"source":"Pin.Z3PRT","name":"PinTrial","set_mm":{"PilotLen":4.62},"instances":[{"id":"-2/55/7","part":"Pin.Z3PRT"}]}
~~~

~~~powershell
python -B "$S/scripts/edit_plan.py" .\evidence.json .\request.json --out .\trace
python -B "$S/scripts/zw3d.py" edit .\trace\edit.json --out .\dry
~~~

`ready` 为发现可写驱动，`needs_discovery` 为须查询单位和可写性，`blocked` 为变量未知或非独立可写，`unchanged` 为无须改值。后面三种状态返回 2。表达式只在可解析且原值吻合时推算，复杂表达式及特征内部依赖需另核。已列影响不保证覆盖全部关联。规划和预测均不能替代原生再生、重开及装配验收。

### 用同名副本复验既有装配

若要在独立整机副本中试换同一件型的全部实例，在请求中显式加 `"preserve_name":true`，并把 `name` 填为源件原名（不含扩展名，大小写一致）。此模式要求实际源件摘要。程序将基准另复制到新 `pack`，只在这个新文件内保存，并对照改前、改后、基准重开的内部根名。中望重开后可能把毫米常量写为 `4.62.mm`，仍须核对 SDK 类型、单位和读数。默认另用新件名。

只把复验通过的同名 Z3PRT 与其余基准文件复制到空的整机测试目录，排除备份、STEP 与日志。重新打开顶层装配，复核每条实际路径、根名、实例、位姿、约束、改件及干涉。单件报告中的 `assembly_checked=false` 不能替代这一步。

## 单件 STEP 的几何特征

需要与解释器匹配的 OCP。参照[运行说明](runtime.md)使用 `runtime_check.py`，依赖已安装时可省略 `--ocp-dir`。已知旧中文源编码才加 `--encoding gbk`。复杂装配先看[装配树与剖面](step_study.md)并选定零件，测量时可用 `--ids` 选末级实例。

~~~powershell
& $Py -I -B -X utf8 "$S/scripts/runtime_check.py" --ocp-dir $Ocp feature_probe.py .\Pin.stp --out .\probe
~~~

查 `features.json` 中每个实例的 `features`。按实测轴线、方向、直径、轴向范围、支持面及面积覆盖率识别内外圆柱段。轴向坐标为沿给定单位方向的世界坐标投影。端槽、环槽、相邻台阶、同轴内孔组与圆周阵列为候选。沉孔与底孔不能直接相加计孔数。测到的几何不能证明制造方法、配合公差、螺纹或原生驱动变量。

## 单实体局部试件

仅适合已确认的单件单实体。一个步骤一份请求。保留零件其余几何，不用完整回转体代替带槽零件。校验 `source_sha256`、圆柱段 ID、原尺寸和轴向范围。ID 指本次同版探测的圆柱段编号，不能使用装配 ID 或原生特征号替代。遇到中断圆柱默认拒绝，在确认局部槽口、穿孔、切入边界和保留要求后才显式允许。以下是互斥示例。

- `extend_pilot` 沿实测正轴向加长小直径导向段，相邻外圆必须更大且为完整圆柱，过渡支持直肩或平面加 45° 倒角。两个 ID 按小径、大径顺序。用两段截面积之差乘加长量核对去除体积。
- `enlarge_bore` 对一个或多个同轴等径内孔段扩孔。可给 `end_allowance_mm` 两个非负数，分别表示工具沿每一段起端和末端的轴向越程，默认都是 0。仅在确认邻接倒角和退刀空间后填写。无依据不得越过盲孔底。可给 `expected_removed_mm3` 与 `volume_tolerance_mm3` 对照独立体积预期，后者默认 0.001 mm³。

~~~json
{"source_sha256":"实测 STEP 摘要","operation":"extend_pilot","ids":[2,3],"diameter_mm":22,"length_mm":4.6,"new_length_mm":4.62,"allow_interrupted":true}
~~~

~~~json
{"source_sha256":"实测 STEP 摘要","operation":"enlarge_bore","ids":[1],"diameter_mm":6,"new_diameter_mm":6.02,"expected_removed_mm3":1.321668}
~~~

~~~powershell
& $Py -I -B -X utf8 "$S/scripts/runtime_check.py" --ocp-dir $Ocp local_rebuild.py .\Pin.stp .\request.json --out .\plan
& $Py -I -B -X utf8 "$S/scripts/runtime_check.py" --ocp-dir $Ocp local_rebuild.py .\Pin.stp .\request.json --out .\trial --build
~~~

默认仅计划。加 `--build` 才在内存中构造试件、导出并重读。默认交换试件 `trial.stp`。需要保留 Open CASCADE 几何内核格式时显式选 `--format brep`，得到布尔切削的 `trial.brep`，不代表 STEP 已通过。失败不自动换格式。

### 断续座孔的精确扩孔

`--method auto` 是默认方式。STEP 扩孔目标全部为已授权的断续圆柱段时，优先按原曲面求交构造，其余采用布尔切削。计划中检查 `method`。原曲面求交也可显式选 `--method analytic`。不支持的拓扑会中止。确需独立比较布尔试件时另开目录，显式选 `--method boolean`，单独核验倒角和交线。

- 适用范围为单实体、毫米和弧度单位明确、单行数据记录、沿 +Z 轴且共用一个柱面的内孔扇区。须选全该柱面的所有目标段。支持平面侧壁、端平面、同轴锥形导入段及已识别的二次有理双曲交线。依赖关系不清、需要改变拓扑或超出越程时拒绝。计划阶段不保证构造成功。
- 在独立副本中重算平面和锥面交点，保持固定直线方向、圆弧原有接缝偏角，并裁剪有理曲线。输出继承输入编码、原始文件头和产品标识。原文件头不反映试改日期，使用 `trial_sha256` 和本轮请求识别试件。重读旧中文源派生的试件时同样指定 `--encoding gbk`。
- `control_delta_mm3` 是原直径对照偏差。`shell_residual_mm3` 是去除量与分层积分的差。`after` 是解析 STEP 重读值，`exchange_delta_mm3` 是独立再导出并重读后的体积漂移。另用真实原生件校对时，以同一几何内核读取双方 STEP，比较体积、面和双向布尔剩余。不要将上述三个差值混用。

STEP 输出沿用源文件中能唯一确认的毫米不确定度，否则采用写入器默认值。对锥面上超出修剪边界的非周期二维样条，在独立几何副本上按边界分段，保留三维曲线。查看 `step_transfer` 的原始声明、处理条数和处理后体积。交换不确定度与加工公差含义不同。微小改动另用原生重开实测核对。

检查 `rebuild.json` 的目标直径和跨度、实体数、整体包围盒、其他解析圆柱段、端槽尺寸、体积变化和重读偏差。重读体积须同时满足相对 1e-8 或绝对 1e-5 mm³ 的数值检查，以及去除量的 1% 上限。复杂曲面交换超差应保留失败结论。所有比较均为局部几何检查，未证明全部曲面等价、原生可编辑、强度或装配可用。

交付原生改件时仍走原生流程。按实际工况重新核对受影响的邻件、配合、公差、间隙和载荷，结合[影响范围](change_review.md)与[质量核算](mass.md)复查。
