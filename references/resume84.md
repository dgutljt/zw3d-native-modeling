# 复杂单件失败后续建

适用于[单件工序 JSON](create.md#自定义工序)，可传单个对象或仅含该对象的数组。从首次建模起用 `--resume`，保留整个作业目录。普通 `--make` 不生成续建保存点。默认只预览。原生执行前按[运行要求](runtime.md#每次原生执行)检查授权、路径和空闲会话，逐次使用新目录。

~~~powershell
$q = "$S/scripts/quick.py"
python -B $q --resume .\原始.json --every 170
python -B $q --resume .\原始.json --every 170 --out .\首轮 --execute
~~~

`--every` 按展开和合并后的建模步计，默认 50。设为 0 时不新增保存点。保存点需要另存和重开，间隔越短，失败后重做的步骤通常越少，首次建模的磁盘与时间开销越大。

## 修正后从保存点继续

先核实上轮作业已安全结束，查看 `read.log` 中最先失败的操作。另存完整输入，只修改出错工序及受影响项。`--from` 指向含 `checkpoints.json` 和 `checkpointN.Z3PRT` 的原作业根目录，N 是已完成的步数。原样保留该目录中的 `input.json`、`plan.json`、`read.log` 和 `guard.log`。若续建失败且未新增保存点，继续指向原来的保存点目录。

核对当前任务目录内的日志即可，无需访问宿主目录。独立后台须保留启动记录和同一 PID 的 `exit confirmed`。使用 `session.py` 时，`guard.log` 首行必须是本轮 `feature_batch` 任务，首尾行与 `read.log` 首行的 PID 和任务名须一致。成功时末行须为 `callback completed and task unloaded` 加 PID 和任务名。若本轮失败，必须有 `failed task host exit confirmed` 加 PID 和任务名，才可使用失败前已重开核验的保存点。

~~~powershell
python -B $q --resume .\修正.json --from .\首轮 --every 170
python -B $q --resume .\修正.json --from .\首轮 --every 170 --out .\续建 --execute
~~~

例如共 181 步，完成第 170 步后保存，第 181 步失败。若只改末步并通过校验，程序将保存点的原生 Z3PRT 复制到新目录，重开并检查后仅执行第 171 至 181 步。日志中 `building` 从 0 编号，此时应为 170 至 180。

- 仅使用可信作业。核对旧输入、计划、原生日志和保存点文件，按件名、材料、已建步骤与对应参数选择最近兼容点。若改动较早的步骤，可能需要回到更早的保存点。无可用点时去掉 `--from`，以修正后的完整输入重新建模。
- 作业记录缺失、保存点被修改或必要的卸载、退出记录缺失时，先查明原因。不要改写记录、拼接其他作业或将单独的 Z3PRT 当作保存点。

## 核验与对照

成功作业的 `verified.json` 顶层记录 `resume84=1`、`passed=true`，以及本轮输入和计划的文件摘要 `input_sha256`、`plan_sha256`。其中 `recovery` 下的 `reused_steps` 加 `executed_steps` 应等于 `total_steps`，`checkpoints` 列出本轮新增保存点对应的已完成步数。复核重开的特征历史、材料、驱动值、体积及包围盒。仅交付通过核验的新作业 `pack/`。

如需全量对照，用同一修正输入，省略 `--from` 并指定 `--every 0` 和另一新目录。第二条命令只做离线比较。

~~~powershell
python -B $q --resume .\修正.json --every 0 --out .\全量 --execute
python -B "$S/scripts/compare_resume84.py" .\续建 .\全量
~~~

成品可用 `--index 上轮` 看驱动名，用 `--next 上轮 --say "SeatII改为145"` 替换成实际驱动和尺寸。单件工序输入只保留自身已有的驱动和别名，未携带模块关系时不能自动推断槽深联动。
