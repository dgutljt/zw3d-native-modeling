# 一次建多版，复用已有工序

用 [运行与隔离](runtime.md) 所述本机环境。以下 $q 指向 scripts/quick.py，示例中的新作业需指定不同目录。没有 --execute 时只预览，显式 --save 会写一份新模块文件。各端在 client.py 的 -- 之后使用相同参数。

## 连改

~~~powershell
python -B $q --compact "零件止口盘;材料45钢;圆盘D120厚14;中心凸台D52高10;中心孔D32;孔圈PCD88均布6孔D8沉孔D14深6" --then "中心孔改为34" --then "盘厚加2，六孔改八孔，沉孔跟随" --out 盘1 --execute
python -B $q --next 盘1 --focus 孔组
python -B $q --next 盘1 --then "中心孔改为36" --then "盘厚加2" --out 盘2 --execute
~~~

已知多轮目标时用 --then（1 到 15 次）。从一个组合单件或带设计表的成功作业起步，逐版累计参数，统一验证后在一次后台会话内独立重建各版。支持在矩形底板顶面追加 `Z通孔8@(-69,0,18)`，按给定 XY 贯穿底板。单轮改值沿用 --next 与 --say。混合建模用 [专门入口](hybrid.md)。

- pack 为末版，history/pack 保留各版，series.json 为变更摘要。--step 可取 last（默认）、none、all。
- 没有改动时从 --next 返回，不启动中望。跨端续改交接整个成功目录。批量重建不保留手工追加的原生历史。禁止用旧记录替代已另改的原件。
- 一次会话仅承接当前给出的输入，结束后退出。单独发来的新要求仍开新会话。

## 取出与复用

仅支持已知单件 input.json 建模工序或对应作业目录。不能从裸 Z3PRT、STEP 反推任意特征树。按原工序号选择，编号从 1 开始。--focus 可用 全部、座、筋、孔、孔组、槽、阵列、驱动名或工序类型。摘要最多列 12 组，槽列出拉伸候选。

~~~powershell
python -B $q --module --source 母件 --focus 孔
python -B $q --module --source 母件 --take 20,30-31 --origin 172 0 0 --save 座筋.json
python -B $q --module --use 座筋.json --on 母件 --replace 20,30-31 --say "外半径加0.4，筋宽改为8，根圆角改为3.5" --out 改座 --execute
~~~

示例编号仅在对应工序为直边实心回转台、两根筋时适用。锚点缺省为世界原点；未给 --at 时保持原位。--on 可换为另一零件。--replace 替换目标编号，不给则追加。--at x y z 将锚点平移到目标位置。可平移圆柱、孔、回转台、箱块、筋、平面拉伸与孔组。只复用明确选出的工序，不推断周边依赖。由工序重新生成原生特征，副本之间独立，不写入原生 UDF 库。

--say 还支持筋高、顶圆角。外半径只能增减，作用于所选实心回转台的全部正半径点。精确设置用 --set "1.d=32,2.size.1=20"。编号与分量均从 1 起算，这里指模块内部第 1、2 条。不要把分量编号与母件工序号混用。

## 径向等分槽

模块先选一个带变量的 Z 向 bore 和紧随其后的各槽。各槽是逆时针等分、同形、同序四边形切除。--polar N 会核对轮廓后只建一个槽，用中望原生特征阵列得到其余槽。--diameter 调孔径，所有槽沿径向同步平移，保留原有槽深。--driver 指定新孔变量，避免跨件同名。

~~~powershell
python -B $q --module --source 母件 --take 68-72 --origin 172 0 0 --on 母件 --replace 68-72 --polar 4 --out 孔座 --execute
python -B $q --module --use 孔座/module.json --on 孔座 --replace 68-70 --diameter 142 --polar 4 --out 二版 --execute
python -B $q --module --use 孔座/module.json --on 新底板.json --at 20 -8 0 --diameter 124 --driver PortD --polar 4 --out 检修座 --execute
~~~

示例首轮把五条工序压成孔、槽、阵列三条，续改按新编号指定替换范围。目标实体须覆盖给定切削高度。数值按毫米。每个作业保存模块、放置方式、原生件与回读。仅原生阵列与其种子关联。保持槽深依赖本入口的显式尺寸联改，单独手调孔变量不会自动平移槽。

## 继续编辑已放置模块

--save 保存用于复用的源定义。执行结果的 module.json 记录实际落点、变量名和压缩前的完整轮廓。用该文件配合 --on 上轮 与 --replace 续改时，无需重说定位点与变量名。--focus 孔组 或 阵列 可以找出 bolt_circle。整圈含沉孔可一起迁移，例如 `--module --source 止口盘作业 --take 4 --on 偏心板.json --at 18 6 0 --set 1.count=8`。需自行确认两板厚度及孔深相适应。
