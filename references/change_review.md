# 离线改型对照

已有两个可信的 V5 或 V6 原生作业时使用。只读作业，按文件指纹、实例路径、父级关系、配合记录和实测世界矩阵定位变更。无需 SDK、Zig 或图形依赖。若要验证移包后的实际引用，仍用 [inspect 和迁移检查](migration.md)。新方案还需对照任务书及关键剖面，现有模型清单无法证明功能完整。

## 选择一种输入

`$S` 为技能目录。输入是作业根目录，含 `verified.json` 和 `pack`。输出用所有输入之外的新目录。

- 只看哪些实例变化，使用两版 `reducer`、`assemble`、`inspect` 或 `audit` 作业。只给建模记录时没有逐对干涉证据，返回 2，仍可读取变化清单。
- 要比较两版已测的静态组合，直接用两个 `clash` 作业。若还需参数、重建和复用清单，可用下面的合并命令。
- 模型与对应的 `clash` 必须是同一套原生文件和装位。不要把手工改名后的包与改名前的记录合用。对异机归档，按原机日志编码设置 `--encoding gbk` 等。只认已存回读中的原始路径，不访问旧目录。

~~~powershell
python -B "$S/scripts/change_review.py" .\baseline .\variant --out .\change01
python -B "$S/scripts/change_review.py" .\baseline_check .\variant_check --out .\change02
python -B "$S/scripts/change_review.py" .\baseline .\variant --before-clash .\baseline_check --after-clash .\variant_check --criteria .\requirements.json --out .\change03
~~~

`--criteria` 可省略。文件按 [audit 清单](reducer.md#其他原生装配的-audit-清单)填写，以任务独立要求为准。可对改型后的实读数量、指定根坐标位姿、明确声明的约束模式与唯一实例对的 XY 距离作离线核对。该模式不使用清单里的 `pack` 路径，不渲染，不核实真实自由度、运动和制造要求。图纸另核图号、版本、同值异处、受影响接口与工况。

## 选择复验范围

先用旧作业、旧检查与新作业进行对照，可暂不传 `--after-clash`。打开 `recheck_plan`。变化涉及的组合、仍可定位的历史问题及当前问题构成优先范围，`priority_count` 是总数，`priority_missing_count` 是其中缺检数。`outside_priority_missing_count` 为范围外未检数，不予免检。`unmapped_before_count` 为无法按原身份定位的历史问题数，须另行追查。缺世界矩阵时无计划。

仅当 `selector_status=available` 时，将 `clash_pairs` 原样填入新作业的独立干涉清单 `pairs`。核对主装、包、间隙、例外和工况后再按 [clash](standards.md) 复测。清单只列优先范围内缺检或仍有问题的路径对，未检范围不得报全查。已查合格不会重复建议。未识别路径、超过 512 对或无待选对时不导出选择器。不能把空值写成默认全查，超过 128 个叶件须分批指定。材料、载荷、配合面、拆装路径和动态工况另核。

## 读 review.json

1. `before/after` 为来源摘要。V6 新作业记录计划、守护和回读指纹，干涉作业还记录 `clash.inc`、`inspect.inc`、`plugin.cpp` 的指纹。旧版有回读但无绑定时为 `bound=false`。仅用可信作业，指纹不能证明签发人或软件版本。`archived=true` 只表示日志中的目录与当前位置不同。原生或交换文件与记录不符、守护与回读冲突、已绑定记录损坏会中止。旧展示包缺日志时仅比较文件，`instances/pairs=null`，不能解读为零变化。
2. `parameter_changes` 比较两次留存的参数。`files.changed_parts` 是同名但字节改变的零件，不断言几何一定变化。`instances` 的 `moved` 含转向，`replaced` 含换件，`parent_changed` 含父级或配合改变。按新版路径取并集得 `affected`，删除路径另列。`occurrence_changes` 给前后件名、平移差和是否转向。重排或改号时不猜测同名实例的对应关系。
3. `pairs.affected` 是至少一端受影响的组合数。`candidate_count` 只计未变组合中两版已有同方法、同间隙与例外策略、同读数且均合格的对。`unverified_count` 是其余未变组合数。三者相加为新版所有组合数。`missing_after_count` 另计新版没有逐对记录的组合，含可能受影响的组合。缺原生检测模板时不提候选。候选不自动免检。
4. 先看 `review_reasons`、`pairs.current_issues`、`pairs.unverified_fixes`。旧间隙不足，新版只测交叠，仍未证实修复。无世界矩阵时查看顶层 `unverified_fixes` 和来源摘要。设计要求、载荷、材料、分析方法或交付范围变化须另核。需要选对复测时按新版实例路径指定 [clash 组合](standards.md)，超过 128 个叶件不能默认全查。

退出码 **0** 表示本次对照完成，**2** 表示存在待复核项并保留报告，**1** 表示证据损坏、混版或输入错误。命令参数语法错误另看终端提示。对照不产生原生验收通过结论，不自动重建、替换基线或跳过用户要求的复验。
