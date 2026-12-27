# 原生参数板

适用于长方形板和 0～2 个独立圆通孔。交付件的板长、板宽、板厚和每个孔的 X、Y、直径都在中望变量表中。初次建模使用全约束草图，板厚驱动拉伸终点，孔采用贯穿切除。三个及以上通孔、沉孔、槽和开窗请用[轮廓建模](profile87.md)。

## 先用中文试改

按[三端入口](clients.md)设置 `$Py` 和 `$entry`。底面中心为原点，X 沿板长，Y 沿板宽，厚度沿 +Z。尺寸用毫米，最多三位小数。孔按输入顺序编号。孔与板边、两孔边缘之间均应至少留 0.02 mm。

~~~powershell
$board = '原生参数板120×80×12，通孔(-28,0)D12，通孔(28,14)D10，材料Q235，命名双孔底板'
$resize = '板长改为136，板宽改为92，板厚改为16，孔位不变'
& $Py -I -B -X utf8 $entry -- --do $board --then $resize
& $Py -I -B -X utf8 $entry -- --do $board --then $resize --sketch .\双孔底板.html
~~~

两条均离线运行。第二条生成[末版选改页](sheet90.md)。板变为 136 × 92 × 16，两孔中心仍为 (−28, 0) 和 (28, 14)。写了“孔位不变”又要求移孔时会停止。省略通孔即可建实心板。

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
| 孔 1 中心 X、Y、直径 | `holeX`、`holeY`、`holeD` |
| 孔 2 中心 X、Y、直径 | `hole2X`、`hole2Y`、`hole2D` |

板长宽改动后，孔心仍以底面中心为基准。孔草图内部通过左下角辅助点把有符号坐标换为正的标注距离。改孔位可以穿过坐标轴。续改在新副本中一次设置变量并再生，保留原件。改孔数、名称或材料需重新首建。

成功作业会重开并读取变量、包围盒、净体积和孔壁轴心、半径、Z 范围。若需要独立试验，可加 `--trial plateT=18,holeX=15`，两次试改均从名义件出发，日常无需使用。

## 换机交接

~~~powershell
& $Py -I -B -X utf8 $entry -- --handoff plate2 --out plate_copy
& $Py -I -B -X utf8 $entry -- --plate --next plate_copy --set plateT=18 --out plate3 --execute
~~~

第一条离线导出 `verified.json`、`pack/定位板.Z3PRT` 和 `handoff.json`，请整目录交给使用同版工具的另一台机器。STEP、日志和试改件无需随带。若手工改过交接包中的原生件，原记录失效，自动续改会中止。需要在中望里直接改变量时，请另存一份。
