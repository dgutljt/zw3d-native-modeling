# 从 DXF 按层建厚板、开窗和挖腔

如果只有一个外形，直接给文件和厚度。以下命令沿用[各端入口](clients.md)的 `$Py` 和 `$entry`。预览只读本地文件，无需中望、插件或额外的 DXF 库。

~~~powershell
& $Py -I -B -X utf8 $entry -- --dxf 外形.dxf --thickness 12
~~~

不清楚图层时先查单位和图元数量，无需给厚度。

~~~powershell
& $Py -I -B -X utf8 $entry -- --dxf 弯臂.dxf --layers
~~~

例如 `DXF 毫米，2层；「通孔」CIRCLE×2；「轮廓」LWPOLYLINE×1`。最多列出 10 个有图元的层，超长层名用省略号截短。统计只看图元类型及基本条件，未检查拼接、闭合和孔位。“其他”包括不支持的对象、标注、块参照和异常图元。圆的用途请按图纸确认。

假设外形在“轮廓”层，要钻穿的两个孔在“通孔”层。先检查预览中的边数、弧数、孔径和位置，再按[运行要求](runtime.md#每次原生执行)建模。`--material` 给材料名，省略时记为待定。

~~~powershell
$part = @('--dxf','弯臂.dxf','--thickness','12','--outline-layer','轮廓','--holes-layer','通孔','--title','弯臂','--material','Q355B')
& $Py -I -B -X utf8 $entry -- @part
& $Py -I -B -X utf8 $entry -- @part --step --out 弯臂初版 --execute
& $Py -I -B -X utf8 $entry -- --brief --next 弯臂初版 --do "厚度改为16，通孔1直径改为14"
~~~

`--step` 额外导出 STEP。保留整份作业目录即可[续改](profile87.md#继续修改)，无需再次传图。孔按 DXF 中的图元顺序从 1 编号，同径孔各自独立，只有一个孔可简称“孔径”。普通预览列出前四个孔。查某一个孔可用 `--next 弯臂初版 --do "查孔2"`。

## 四层定位板示例

在可写目录里生成一份新的毫米 DXF。第一条命令不覆盖已有文件。源码中的 `examples/panel.md` 给出了图形尺寸和体积复算过程。

~~~powershell
& $Py -I -B -X utf8 "$S/scripts/make_panel.py" panel.dxf
& $Py -I -B -X utf8 $entry -- --dxf panel.dxf --layers
$plate = @('--dxf','panel.dxf','--thickness','14','--outline-layer','OUTLINE','--holes-layer','HOLES','--window-layer','WINDOWS','--pocket-layer','POCKETS','--pocket-depth','4','--title','定位板')
& $Py -I -B -X utf8 $entry -- @plate --sketch .\定位板.html
& $Py -I -B -X utf8 $entry -- @plate --then "厚度改为18，腔2深度改为7" --then "通孔1直径加2，孔1右移3" --sketch .\定位板改后.html
~~~

| 选项 | 本例图层 | 用途 |
|---|---|---|
| `--outline-layer` | OUTLINE | 一个闭合外形，板厚 14 mm |
| `--holes-layer` | HOLES | 六个圆通孔 |
| `--window-layer` | WINDOWS | 两个贯通窗，随厚度贯通 |
| `--pocket-layer` 和 `--pocket-depth` | POCKETS | 两个凹腔，初始均从顶面向下切 4 mm |

在[选改页](sheet90.md)核对末版。板厚 18，左腔仍深 4，右侧 T 形腔深 7，孔1变为 Ø16、中心 (−81, 0)。

也可从同一份 DXF 初版直接改[顶点和圆弧经点](points91.md)。点号跟随拼接后的闭环顺序。先在原版网页选“轮廓点”，核对外轮廓、窗1和腔2各自的编号。

~~~powershell
& $Py -I -B -X utf8 $entry -- @plate --then '轮廓经点2右移1，窗1顶点2右移1，腔2顶点4上移1' --sketch .\定位板改形.html
~~~

此例窗1顶点2的 U 变为 −15，腔2顶点4的 V 变为 −19。改动只应用于本轮设计，源 DXF 保持原样。整圆外形或带自动分段的轮廓可能只供查询。

若要从图纸初版开始[逐句改型](live84.md)，先核对[运行条件](runtime.md#每次原生执行)。收到首轮成功回执后，再输入 `厚度改为18，腔2深度改为7`。DXF 会话首轮不接 `--then`，结束时输入 `:q`。

~~~powershell
& $Py -I -B -X utf8 $entry -- --live --brief --out .\定位板会话 --execute -- @plate
~~~

## 连续改尺寸、移动孔心与核对末版

假设图中孔1原本位于 (84,0)，直径 12。把板厚改为 16、孔1直径改为 14，再向左移动 2 mm。U、V 对应图中的 X、Y，最后的孔心为 (82,0)。也可直接给 `--then "孔1移到(82,0)"`。

~~~powershell
$edits = @('--then','厚度改为16，通孔1直径改为14','--then','孔1左移2')
& $Py -I -B -X utf8 $entry -- @part @edits --sketch 弯臂末版.svg
& $Py -I -B -X utf8 $entry -- @part @edits --final-only --out 弯臂定稿 --step --execute
~~~

- `--sketch` 只离线画末版轮廓。需指定现有目录下的新 `.svg` 或 `.html` 文件，不能与 `--out`、`--execute`、`--step` 一起使用，也不能在逐句会话里使用。
- 默认执行时保留初版和每次修改，分别存入 `r01`、`r02` 等目录。直接对批次目录用 `--next` 会接续末轮。加 `--final-only` 只建末版，仍逐项检查中间尺寸和孔位。
- 一批最多 15 条 `--then`，可改板厚、独立孔径、孔心、各腔深度和可编辑轮廓的点坐标。未指定移动的孔心保持不变。追加实测特征请在完成后另起 `--next`。若修改了源图、增减边或改变边的类型，请从新图另建作业。

## 选图与单位

- 只用本地文本 DXF，最大 8 MiB、30 万组码。文件名有空格或特殊字符时用 `--title` 指定简短零件名。图层名须与原图完全一致。
- 中文图层默认按 UTF-8 读取，旧版文件声明 `ANSI_936` 时按 GBK 读取。确认是 GBK 或 GB2312 但文件声明缺失、有误时，在查层和建模两次命令中都加 `--encoding gbk`。
- XY 模型空间，Z 为零，法向 +Z。保留原坐标，沿 +Z 拉伸。厚度以毫米填写。`$INSUNITS` 缺失或为 0 时，确认 1 单位确实等于 1 毫米再加 `--mm`。其他单位请先换算后导出。
- 单个外形可用无宽度的闭合 `LWPOLYLINE`、单个 `CIRCLE`，或接成一圈的 `LINE` 和 `ARC`。最多 128 边，保留真圆弧和多段线的正负凸度。线、弧可乱序，端点须重合，拼接容差为 0.0000001 mm。缺口、分叉、自交或多个外形均停止。
- 开窗或挖腔必须同时指定 `--outline-layer`，每种用途单独选一层。只按指定用途加工，预览会报出未选图元数量。`--pocket-layer` 和 `--pocket-depth` 成对使用，深度须大于零且小于板厚。
- `--holes-layer` 只接受 `CIRCLE`。窗层与腔层只接受独立闭合的 `LWPOLYLINE` 或由 `LINE`、`ARC` 拼成的闭环，每层可有多圈，合计每层最多 128 边。窗、腔分别按各圈首个图元出现的顺序从 1 编号。
- 孔、窗、腔合计最多 64 处。所有切口须完全位于外形内，彼此分离，不触边、不嵌套。
- 请单独导出需要的二维几何。图纸空间、插入块和外部参照请先去除。所选层上的文字、标注、样条、椭圆和多层嵌套轮廓无法直接建模。已有孔槽的中文尺寸时也可用[手写轮廓](profile87.md)。
