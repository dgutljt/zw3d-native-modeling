# 空间建模与局部接口

先选最简表达。斜孔可直接给 `hole.axis`。同一斜面有轮廓和孔组时复用局部坐标。规则尺寸先用公式或点表生成，避免手抄每个实例。下面只预览，执行遵守[每次运行条件](runtime.md#每次原生执行)。

~~~powershell
$q = "$S/scripts/quick.py"
python -B $q --make "$S/assets/bracket.json"
~~~

[完整双筋支架](../assets/bracket.json) 以四条竖边上的点选圆角，阵列地脚孔，斜面拉伸弧顶板，镜像两片三角筋，再侧向和沿斜面打孔、倒角。字段约定沿用[新建工序](create.md#自定义工序)。

| 工序 | 参数及使用条件 |
|---|---|
| `plane_extrude`、`plane_holes` | 给世界坐标 `origin`、法线 `normal`、与其垂直的 `x_axis`。局部 Y = 法线 × 局部 X。轮廓给局部 `points`，钻孔给 `centers` 和 `d`。沿法线给正 `length`。轮廓去料另加 `cut:true`。 |
| `revolve_at` | 绕过 `origin` 的平行 Z 轴回转，`points` 为相对该原点的 [轴向距离,半径]，可用圆弧和 `cut:true`。 |
| `rib` | XY 中心线 `start` 至 `end`，基高 `z`、带符号增高 `height`、顶宽 `width`。可给拔模角 `draft_deg`、根圆 `root`、顶圆 `tip`。默认圆端，直端设 `round_ends:false`。直段与两个圆端分别生成，需与基体相接。 |
| `edge_fillet`、`edge_chamfer` | `at` 给一至 128 个位于当前实体边内部的三维点，避免端点。每点须唯一命中。统一 `size` 表示半径或等距倒角长度。凹边圆角增料需标 `cut:false`。 |
| `mirror`、`linear_pattern` | 在 `operations` 里写一组种子。镜像面为 `axis` 取 x 或 y，位置 `at` 默认 0。直线阵列用三维步距 `delta` 和含原件的 `count`。适用盒、槽、圆柱、普通孔、局部轮廓与孔组、直筋。由脚本展开，后改种子须重建。不可嵌套或镜像边处理。 |

`--make` 在展开、合并同深同径的相邻独立正 Z 孔后每件至多 512 条工序。大于 32 步仍逐步检查单实体，只在末步和重开时测体积。斜面与阵列工序不自动创建命名驱动。

[按当前几何选边](semantic_edges.md)支持平行直边组和端面孔口。改完尺寸再换孔数优先用[连续关联设计](design.md)。

## 改孔数

~~~powershell
python -B $q --say "按参数表重建 盘。把PCD80上的6个直径7的通孔改成8个，沉孔跟随" --data .\参数表.json
~~~

适用于原表中等角分布的正 Z 孔组。按分度圆、原数量和孔径选唯一一组。保持圆心和相位，所有相同中心集的孔层一起改，保留深度。匹配不唯一、孔距不足或仍带旧版预期值时停止。工序变化需另建一版。若已改过其他尺寸，先将最新值同步回参数表，避免退回旧尺寸。只调驱动时用[连续改型](continuity.md)。

## 从 STEP 取局部尺寸

先按[参考装配](step_study.md)选实例号。在[可信的 OCP 环境](runtime.md)读该实例，输出用新路径。

~~~powershell
python -I -B "$S/scripts/runtime_check.py" --ocp-dir $ocp interface_pick.py .\参考.stp --id 30 --out .\接口.json
~~~

先读一行候选，再按需要从 `interfaces` 读取坐标系、`centers_xy_mm`、`diameters_mm`、轴向范围及同轴内外径。原点是轴线上离世界原点最近的点，轴向范围只是几何包络。先确认端面、方向与配合意图，再定新件止口、间隙和厚度。仅处理实体解析圆柱面，不推断通孔、螺纹、配合或原生特征历史。无候选时返回 2。
