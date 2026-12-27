# STEP 参考装配与结构对照

先从任务书明确要查的接口、工况和允许的简化。用完整树找候选，优先读决定方案的一张剖面。观察、人工分组和待验证的功能分别说明。简易单轴反求用 [step_probe](linkage.md)。这里读取 STEP 几何，不重建特征树，不证明中望引用、材料、配合或动力学。

## 环境

只读可信、自包含的 Part 21 `.stp` 或 `.step`。不支持外链总成。复杂模型整份导入内存，首次先查树。后台运行，无需中望、Zig 或浏览器。脚本不安装依赖。

`$S` 指向 V7 入口目录。沿用[运行说明](runtime.md)中可信的 Python。仅 STEP 导入和截线需要 OCP。本机使用 Windows x64 Python 3.12 与 `cadquery-ocp-novtk 7.9.3.1.1`。若已有同版本的可信私有依赖目录，可在独立进程中将包含 OCP 文件夹及同级运行库的目录加到该进程的 `PYTHONPATH`。勿照搬他机路径。用相同解释器运行 `python -B "$S/scripts/selftest.py"`，确认 STEP 几何测试没有跳过。缺 OCP 仍能看既有报告和对照结构表。

## 先查树，再选局部

~~~powershell
python -B "$S/scripts/step_study.py" .\reference.stp --no-axes --out .\tree
python -B "$S/scripts/step_study.py" .\reference.stp --match "SHAFT" --near-mm 1 --section Y=0 --out .\shaft
python -B "$S/scripts/step_study.py" .\reference.stp --ids 4 5 6 7 --section X=35 --section Y=0 --out .\detail
~~~

输入文件、编号与截面位置均为示例。每次用独立新目录。已知来源是旧版中文编码时可用 `--encoding gbk` 或 `gb18030`，仅在内存转为 UTF-8，核对中文名。按文件给出长度单位，导入目标为毫米。

- `review.html` 在本机离线查看，勾选分组、悬停高亮、搜索路径，展开定义查看轴线。取消“仅显示选中实例”可查整树。无需外部脚本。直接读取 `study.json` 的 `summary`、`selection`、选定的 `instances` 和 `sections` 即可，避免重复加载大文件。
- `tree.csv` 含所有末级实例，按 `occurrence` 的索引路径区分同名复用。ID 从 0 起，`definition` 和 ID 都只对本次导入有效。换文件或读取器后先重新核对。世界位姿为 3×4 行主序，平移在第 4、8、12 个数。包围盒按 XYZ 最小值、最大值排列。无实体的曲面等保留并标为 0 实体。体积为空表示无可用正体积。多实体体积按各自实体累加，未扣重叠，不能直接报质量。
- `axes.csv` 列出解析圆柱面与锥面的候选轴线，按支持面积排序。过点取轴线上离世界原点最近点，方向无正负约定。半径仅来自圆柱面。完整锥角信息见 JSON 的 `semi_angles_deg` 半角。轴线可能来自孔、轮缘、倒角或局部结构。无解析面时无候选。默认仅提取选中实例，可用 `--all-axes` 查全树或 `--no-axes` 跳过。
- `--match` 按名称路径子串匹配，`--ids` 按编号，`--groups` 按经确认的分组，三者选一，省略则全选。可叠加 `--near-mm`，按与最初选择的世界包围盒的最短距离扩展一层。只筛选邻件，不代表接触或间隙测量。
- 每个 `--section` 产生一份 `section_NN.json` 和非空时的 SVG。取世界平面 X、Y 或 Z 等于给定毫米值，也可用 `--section "1,1,0,10"`，前三项为法向量，最后一项是沿单位法向的有符号距离。按 `origin_mm + u·横坐标 + v·纵坐标` 恢复空间位置。以原始几何求交，折线采样目标偏差由 `--deflection` 指定，默认 0.02 mm。默认跳过无实体实例，`--include-surfaces` 可纳入。切面相切、穿过边界或未切到时换相邻剖面复核，不依据空截面判断缺件。

## 人工分组和两模型对照

可按 `study.json` 的源文件指纹和实读编号写分组文件。名称由查阅者确认，同一实例不能分给多组。

~~~json
{"sha256":"原始 STEP 的 SHA-256","groups":{"输入轴":[0],"输出侧":[4,5]}}
~~~

~~~powershell
python -B "$S/scripts/step_study.py" .\reference.stp --groups .\groups.json --section Y=0 --out .\left
python -B "$S/scripts/step_study.py" .\design.stp --out .\right
python -B "$S/scripts/step_compare.py" .\left\study.json .\right\study.json --map .\roles.json --out .\delta
~~~

`roles.json` 的两份指纹来自原始 STEP 文件。只对应已确认的结构。原生设计可先使用同版本、相同范围的 STEP 导出副本。

~~~json
{"before_sha256":"参考 STEP 摘要","after_sha256":"设计 STEP 摘要",
 "roles":{"行星轮":{"before":[4,7],"after":[4,6,8,10]},"壳体":{"before":[8,30],"after":[]}}}
~~~

`comparison.json` 分组列出末级数、含实体实例数、实体数、可用体积之和、各自的包围盒及候选主轴。差值按后者减前者。两边世界坐标已独立确认一致才加 `--same-frame` 比较包围盒差。空列表只表示未建立对应，不能断定对方缺件。查看 `unmapped_ids`，未映射实例仍在对照范围之外。只有方案功能、承载和工况相同时才讨论结构取舍，不以件数差决定增减。

两命令返回 0 表示读取或对照完成，2 表示有空截面或有角色未能对应，1 表示输入、依赖或计算失败。参数用法错误另看终端。结果不签发任何工程验收结论。
