# 原生变量止口盘

`quick.py --parametric` 从空白零件建两张全约束草图。第一张绕中心轴旋转成盘，第二张绕草图中的轴线旋转切出一个阶梯孔，再对切除特征做圆周阵列。尺寸表达式留在 Z3PRT 中，孔数与首角在本入口显式重建。

## 新建与续改

令 `$q` 指向 `scripts/quick.py`。下面先离线预览。按[运行要求](runtime.md#每次原生执行)核实本机和授权后，在新的短目录执行。各轮保留整个作业目录，每轮只交付该轮的 `pack`。

~~~powershell
python -B $q --parametric
python -B $q --parametric --out 盘1 --execute
python -B $q --parametric --next 盘1 --set "中心孔=34,盘厚=16,PCD=92,沉孔深=7" --step --out 盘2 --execute
python -B $q --parametric --next 盘2 --set "孔数=8,首角=22.5" --rebuild --out 盘3 --execute
python -B $q --next 盘3 --say "中心孔改到36，盘厚加1" --out 盘4 --execute
python -B $q --parametric --profile adapter --set "止口直径=29.6" --out 转接盘 --execute
~~~

- 默认单面盘以背面为 Z=0，凸台朝 +Z。材料属性为 45钢。直径、厚度、高度、深度和倒角均用 mm，最多三位小数。只给改动项，同一参数只填一次。
- `--next` 只接受本入口的成功目录。脚本检查原件摘要、上轮驱动和首孔位置，在新副本中用中望变量改值，保存后重开。源件已被另改时停止。改孔数或首角须加 `--rebuild`，会新建整件，不保留手工追加的历史和装配引用。
- 集成入口 `quick.py --next 上轮 --say` 可用中文修改毫米变量。孔数或首角变化仍用 `--parametric --next 上轮 --set` 加 `--rebuild`。
- `--step` 另导出本轮名义件的 STEP。省去 `--execute` 只预览，`--compile` 仅编译。

## 独立变量

| 原生名 | 含义 | 单面盘 compact | 双面盘 adapter |
|---|---|---:|---:|
| centerD | 中心孔直径 | 32 | 22 |
| outerD | 盘外径 | 120 | 100 |
| plateT | 盘厚 | 14 | 10 |
| hubD | 顶部凸台直径 | 52 | 56 |
| hubH | 顶部凸台高度 | 10 | 5 |
| pcd | 孔圈直径 | 88 | 80 |
| holeD | 安装通孔直径 | 8 | 7 |
| cboreD | 同轴沉孔直径 | 14 | 11.2 |
| cboreDepth | 沉孔深度 | 6 | 5.5 |
| pilotD | 背面止口直径 | 无 | 29.8 |
| pilotH | 背面止口高度 | 无 | 2.4 |
| rimC | 盘外缘双面倒角 | 无 | 0.6 |
| hubC | 凸台外缘倒角 | 无 | 1 |
| boreC | 中心孔上口倒角 | 无 | 0.5 |

中文“止口直径”和“止口高度”在单面盘指顶部凸台，在[双面盘](../assets/design_adapter.json)指背面止口。两种盘均默认 `holeCount=6`，`angleDeg` 从 +X 逆时针量，分别为 0° 和 30°。孔数为 3 至 160 的整数，首角范围 ±360°。预览会拒绝沉孔互相干涉、穿底或切入凸台等尺寸组合。

孔轴径向位置由 `pcd/2` 驱动，通孔和沉孔壁分别用 `(pcd+holeD)/2`、`(pcd+cboreD)/2`。孔底距背面 `plateT-cboreDepth`，凸台顶面距背面 `plateT+hubH`。原生变量可直接用于[配置表](config82.md)，配置行需自行检查几何余量。配置件后续沿用 `--family`。

~~~powershell
python -B $q --family --source .\盘1\pack\止口盘.Z3PRT --cols centerD,pcd,plateT,cboreDepth --rows "A32:32,88,14,6;B34:34,92,16,7" --active B34 --out 盘系列 --execute
~~~

## 检查联动

日常只核对交付件，不生成额外试件。需要验证可改性时，加 --trial all 把每个毫米变量分别改一次，每次都从同一份名义件复制到 `trial`，保存、关闭后重新打开，最后重开名义件。普通续改默认只核对改前和改后。可用 `--trial "centerD=34,pcd=90"` 指定两次独立试改，`--trial all` 试全部，`--trial none` 跳过试件。目标尺寸须分别适用于本轮名义件。

`verified.json` 中 `parts` 下的 `nominal` 记录交付件，试改记录按驱动名区分，`restored` 是试改结束后的名义件。核查草图约束及历史重生状态、单闭合实体、材料、变量、体积、包围盒和每个圆柱面的轴心、半径与 Z 范围。单改 PCD 不改变体积，应看 `cylinders.hole1.xy_mm` 及其余孔位。单改盘厚时检查 `cylinders.cbore1.z_mm` 的上下限同步移动。
