# 原生参数板

长方形板可以无孔，也可以设置 1～2 个独立通孔和一组最多 16 孔的居中矩形孔阵，还可加一条[长圆通槽](slot92.md)。想在图上从空白板开始，打开[孔板画布](canvas92.md)。板长、板宽、板厚、四角共用半径和孔的驱动尺寸都写入中望变量表。板厚驱动拉伸终点，孔始终贯穿。需要单改阵列成员、加沉孔、斜槽、多槽、窗或腔时用[轮廓建模](profile87.md)。

## 先用中文试改

按[三端入口](clients.md)设置 `$Py` 和 `$entry`。底面中心为原点，X 沿板长，Y 沿板宽，厚度沿 +Z。尺寸用毫米，最多三位小数。孔按输入顺序编号。孔与板边、两孔边缘之间均应至少留 0.02 mm。

~~~powershell
$board = '原生参数板120×80×12，通孔(-28,0)D12，通孔(28,14)D10，材料Q235，命名双孔底板'
$resize = '板长改为136，板宽改为92，板厚改为16，孔位不变'
& $Py -I -B -X utf8 $entry -- --do $board --then $resize
& $Py -I -B -X utf8 $entry -- --do $board --then $resize --sketch .\双孔底板.html
~~~

两条均离线运行。第二条生成[末版选改页](sheet90.md)。板变为 136 × 92 × 16，两孔中心仍为 (−28, 0) 和 (28, 14)。写了“孔位不变”又要求移孔时会停止。省略通孔即可建实心板。

## 四角联动

初建时可以明确写四角同一半径。四条直线与四段相切圆弧形成一张原生草图，四角共用 `cornerR`。直角板和圆角板之间切换需重新建板。运行下面命令即可预览，最后一行生成[可选改的图](sheet90.md)。

~~~powershell
$round = '原生参数板168×120×14，四角R12，居中孔阵4列4行，孔距42×28，D10，材料Q235，命名圆角孔板'
& $Py -I -B -X utf8 $entry -- --plate --size 168 120 14 --corner 12 --grid 4 4 42 28 10 --material Q235 --title 圆角孔板
& $Py -I -B -X utf8 $entry -- --do $round --then '四角R改为16，板厚加2，孔距不变' --sketch .\圆角板.html
~~~

孔阵随板中心对称。必须保留至少 0.02 mm 直边和边缘净距，角上的孔也要满足到圆弧的净距。这里的数值限制是几何输入约束，实际工艺和强度要求请另行确定。

## 居中孔阵

孔距按 X、Y 顺序给相邻孔的中心距。下面是 3 列 2 行，初始 X 为 −38、0、38，Y 为 −21、21。孔号从左下角开始，每行从左到右，再向上换行。孔6在右上角。

~~~powershell
$grid = '原生参数板120×80×12，居中孔阵3列2行，孔距38×42，D10，命名孔阵板'
$change = '孔距改为40×46，孔径改为12'
& $Py -I -B -X utf8 $entry -- --do $grid --then $change --sketch .\孔阵末版.html
& $Py -I -B -X utf8 $entry -- --plate --size 120 80 12 --grid 3 2 38 42 10
~~~

第一条命令画出改后的孔阵，孔6为 Ø12 (40,23)。第二条展示初版的直接写法，`--grid` 后依次是列数、行数、X 孔距、Y 孔距和直径。每向至少 2 孔，阵列最多 16 孔。可另加两次 `--hole` 定义独立孔。

核对[运行条件](runtime.md#每次原生执行)后，下面第一条只建末版。可选的 `--fast` 放在分隔符前，沿用保存和重开检查，详见[单次启动加速](runtime.md)。后两条只查孔、预览续改。

~~~powershell
& $Py -I -B -X utf8 $entry --fast -- --do $grid --then $change --final-only --step --out .\孔阵定稿 --execute
& $Py -I -B -X utf8 $entry -- --index .\孔阵定稿 --focus 孔6
& $Py -I -B -X utf8 $entry -- --next .\孔阵定稿 --do '列距改为42，行距改为44，孔径不变'
~~~

全部圆孔共用一张全约束孔草图。整板有两次拉伸，一次建立板体，一次贯穿切除整组孔。改板长宽时孔阵以板中心对称，改孔距时两侧一起移动。行列数在首建时确定。各孔可以按号查询，改孔距或孔径会作用于整组。若孔6需单独偏移或扩孔，首建请改用[独立孔阵列](grid89.md)。

## 中心孔和定位孔

~~~powershell
$mix = '原生参数板168×120×14，四角R12，居中孔阵4列4行，孔距42×28，D10，中心孔D30，定位孔(70,0)D8，材料Q235，命名联动孔板'
& $Py -I -B -X utf8 $entry -- --do $mix --then "中心孔直径改为32，孔2右移3，孔阵孔径加2，孔距不变" --sketch .\联动.html
& $Py -I -B -X utf8 $entry -- --plate --size 168 120 14 --corner 12 --grid 4 4 42 28 10 --hole 0 0 30 --hole 70 0 8 --material Q235 --title 联动孔板
~~~

上面两条命令分别展示改版和初版。独立孔先编号，阵列孔接在后面。此处孔1是中心孔，孔2为定位孔，孔3～18随整阵联动。要改单个独立孔请用孔号。改阵列用“孔阵孔径”，改间距用“孔距”。中心孔是位置为 (0,0) 的独立孔。

## 保留两版或逐句接着改

确认[原生运行条件](runtime.md#每次原生执行)后，已知两步可一起提交。初版与改版分别存到 `r01`、`r02`。只想生成改版时在首条命令中加 `--final-only`。后两条分别查询末版和预览下一步。

~~~powershell
& $Py -I -B -X utf8 $entry -- --do $board --then $resize --step --out .\双孔两版 --execute
& $Py -I -B -X utf8 $entry -- --index .\双孔两版 --focus 孔1
& $Py -I -B -X utf8 $entry -- --next .\双孔两版 --do "孔1移到(0,0)，孔2直径加2"
~~~

想看结果再决定下一步，可改用[逐句会话](live84.md)。以下把两步合成会话首轮，只建 136 × 92 × 16 这一版。收到成功回执后输入 `孔1右移3，孔2直径加2`，等本轮完成后输入 `:q` 退出。

~~~powershell
& $Py -I -B -X utf8 $entry -- --live --brief --out .\双孔会话 --execute -- --do $board --then $resize --final-only --step
~~~

## 直接指定变量

也可用 `--plate`。每个 `--hole` 依次给出中心 X、中心 Y 和直径。名称默认 Plate90，`--title` 可指定 1～40 个中英文、数字、下划线或短横线。材料默认“待定”。若本机系统编码无法表示中文，实际执行请使用可表示的目录名并显式给出如 `--title PlateA --material Q235` 的名称与材料。请按实际需要选材。加 `--step` 额外导出名义件 STEP。

~~~powershell
& $Py -I -B -X utf8 $entry -- --plate --size 120 80 12 --hole -28 0 12 --hole 28 14 10 --title 定位板 --material Q235 --out plate1 --execute
& $Py -I -B -X utf8 $entry -- --plate --next plate1 --set 'plateL=136,plateW=92,plateT=16,holeX=0,hole2Y=-19' --step --out plate2 --execute
~~~

| 位置 | 可修改变量 |
| --- | --- |
| 板长、宽、厚 | `plateL`、`plateW`、`plateT` |
| 四角圆角半径 | `cornerR`，仅适用于圆角板 |
| 孔 1 中心 X、Y、直径 | `holeX`、`holeY`、`holeD` |
| 孔 2 中心 X、Y、直径 | `hole2X`、`hole2Y`、`hole2D` |
| 居中孔阵的列距、行距、统一直径 | `pitchX`、`pitchY`、纯孔阵用 `holeD`，另有独立孔时用 `gridD` |

独立通孔以底面中心为基准，孔心可跨过坐标轴。续改在新副本中一次设置变量并再生，保留原件。改变孔数、阵列行列数、槽方向、名称或材料需重新首建。

成功作业会重开并读取变量、包围盒、净体积和孔壁轴心、半径、Z 范围。若需要独立试验，可加 `--trial plateT=18,holeX=15`，两次试改均从名义件出发，日常无需使用。

## 换机交接

~~~powershell
& $Py -I -B -X utf8 $entry -- --handoff plate2 --out plate_copy
& $Py -I -B -X utf8 $entry -- --plate --next plate_copy --set plateT=18 --out plate3 --execute
~~~

第一条离线导出 `verified.json`、`pack/定位板.Z3PRT` 和 `handoff.json`，请整目录交给使用同版工具的另一台机器。STEP、日志和试改件无需随带。若手工改过交接包中的原生件，原记录失效，自动续改会中止。需要在中望里直接改变量时，请另存一份。
