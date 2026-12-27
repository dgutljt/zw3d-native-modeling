# 二十六个可复现的建模示例

[19–26　从回转剖面建轴、套和轮](turn.md)

![三个示例的原生导出件](../docs/examples.png)

按[首页](../README.md)设置 `$Py` 和 `$entry`。在 PowerShell 中运行。所有尺寸使用 mm，角度用度。预览不启动中望，后续决定于实测几何的步骤只在执行时定位。

## 1　斜耳支座

初版有 17° 斜耳、三根筋、四角带垫台的长圆槽和 Ø40 耳孔。接着在底面排孔，以斜面圆边定原点打盲孔，最后调倾角和筋数。

~~~powershell
$seat = '零件斜耳支座;材料Q355B;底板220×166×18四角R14;四角长圆孔长32宽12沿X边距X32Y20垫台外扩5高5;斜耳X-28宽96厚16倾角17轴高110;耳凸台D64高12;3根筋厚8跨距76长112高58;耳孔D40倒角C1.2'
$row = '底面 局部(-26,-62) D6通孔 直线阵列3个 步距(26,0)'
$hole = '斜面朝-X 以D40圆边为中心 U沿+Y 局部(34,0) D6盲孔深5'
$edit = '倾角改为24度，筋数改为4，安装槽位置不动'
$bracket = @('--do',$seat,'--then',$row,'--name','定位孔','--then',$hole,'--name','工艺孔','--then',$edit,'--then','工艺孔深度改为6')
& $Py -I -B -X utf8 $entry -- --brief @bracket
~~~

只要最终成品时可在 `@bracket` 后加 `--final-only`，一次建基版，再依次定位两组命名孔。若需确认每一步，请保留默认逐轮模式。

**一条命令做完**时，预览应明确第 2 步为定位孔、第 3 步为工艺孔。最后一步会把工艺孔加深到 6。实际输出命令见文末。要逐步确认每一次更改，也可以按下列方式分轮执行。以下命令会实际运行中望。请先按[执行条件](../references/runtime.md#每次原生执行)确认已获授权、工具可用、环境空闲，并切换到技能目录外的空白短工作目录。每条成功后再执行下一条。第三轮的 U 方向沿 +Y，局部 (34,0) 位于耳孔圆心外 34 mm。

~~~powershell
& $Py -I -B -X utf8 $entry -- --brief --do $seat --out .\S1 --execute --step
& $Py -I -B -X utf8 $entry -- --brief --on .\S1 --do $row --name 定位孔 --out .\S2 --execute --step
& $Py -I -B -X utf8 $entry -- --brief --next .\S2 --do $hole --name 工艺孔 --out .\S3 --execute --step
& $Py -I -B -X utf8 $entry -- --brief --next .\S3 --do $edit --out .\S4 --execute --step
& $Py -I -B -X utf8 $entry -- --brief --next .\S4 --do "工艺孔深度改为6" --out .\S5 --execute --step
~~~

第五轮交付目录是 `S5\pack`，里面有 Z3PRT 和 STEP。也可以从 S3 直接合并最后两轮，只给最终版建件。下面先做预览。

~~~powershell
& $Py -I -B -X utf8 $entry -- --brief --next .\S3 --do $edit --then "工艺孔深度改为6" --final-only
~~~

## 2　偏置方圆过渡件

入口为 150 × 104 的矩形，出口 Ø94。中心在 X、Y 方向各偏移 28 和 36，轴向距离 170。侧面放样并缝合，两端添加实体法兰。更多截面见[混合建模](../references/hybrid.md)。

~~~powershell
$duct = @('--do','入口150×104，出口直径94，X偏移28，Y偏移36，长170，壁厚4，两端法兰宽18厚9，四孔直径8')
& $Py -I -B -X utf8 $entry -- --brief @duct
~~~

## 3　止口盘

先把盘厚从 14 改到 16，安装孔从六个改到八个，沉孔同步。再以中心孔为基准在端面切一个内径 38、外径 46、深 2 的环槽。这里需要实测端面，保留每轮。

~~~powershell
$disc = @('--do','新建原生止口盘','--then','盘厚加2，六孔改八孔，沉孔跟随','--then','顶面 以D32孔为中心 环槽外径46内径38深2')
& $Py -I -B -X utf8 $entry -- --brief @disc
~~~

## 4　双孔连杆

在平面内用直线和圆弧画带槽的连杆，厚度从 12 改为 16，左孔从 Ø14 改为 Ø16，槽长从 42 改为 48。[完整命令](../references/profile87.md#连杆)

## 5　斜面弯臂

用平面法向、原点和 U 方向定位，沿外轮廓画两段凸弧和一段凹弧。加两个通孔和沿 V 轴的盲槽。连续改四个尺寸，最后一次建模。[完整命令](../references/profile87.md#倾斜的非对称弯臂)

## 6　三角摇臂

安装包和源码都有示例生成器。按[首页](../README.md)设置 `$S`、`$Py` 和 `$entry`。在技能目录以外的新工作目录运行下列离线操作。生成器写出与交互导览中“保存示例 DXF”相同的文件，二选一即可。

~~~powershell
& $Py -I -B -X utf8 "$S/scripts/make_rocker.py" .\rocker.dxf
& $Py -I -B -X utf8 $entry -- --dxf .\rocker.dxf --layers
$rocker = @('--dxf','.\rocker.dxf','--thickness','12','--outline-layer','OUTLINE','--holes-layer','HOLES','--material','Q355B','--title','三角摇臂')
$changes = @('--then','厚度改为16，通孔1直径改为24','--then','孔4移到(29,20)，通孔4直径改为32')
& $Py -I -B -X utf8 $entry -- @rocker --sketch .\摇臂初版.svg
& $Py -I -B -X utf8 $entry -- @rocker @changes --sketch .\摇臂末版.svg
~~~

![DXF 摇臂的实际离线轮廓，标明四个孔的中心位置与直径](../docs/rocker.svg)

原图的三个销孔中心构成边长 63、84、105 的直角三角形。各边外移 16，顶点间用 R16 切弧相接。另有 Ø36 减重孔。净面积为 6678 − 274π mm²，初版厚 12，体积约 69,806.44 mm³。末版厚 16，Ø22 孔扩到 Ø24，减重孔移到 (29,20) 并缩成 Ø32，体积约 95,337.20 mm³。

核对[执行条件](../references/runtime.md#每次原生执行)后，下面任选一条。A 保留中间文件，B 直接做末件，C 允许逐句查看后再改。

~~~powershell
& $Py -I -B -X utf8 $entry -- --brief @rocker @changes --step --out .\A --execute
& $Py -I -B -X utf8 $entry -- --brief @rocker @changes --final-only --step --out .\B --execute
& $Py -I -B -X utf8 $entry -- --live --brief --out .\C --execute -- @rocker --step
~~~

选择 C 时，等到每次回执后再输入下一句。查孔无需传回完整图纸。

~~~text
查孔4
厚度改为16，通孔1直径改为24
孔4右移1，孔4下移1，通孔4直径改为32
查孔4
:q
~~~

也可以用 `--next .\B --do "孔4移到(28,21)，孔1直径改为22，厚度改为14"` 继续预览。保留整个作业或交接目录后，续改不依赖原始 DXF。更多适用范围见 [DXF 用法](../references/dxf88.md)。

## 7　三支点斜板

用 3 组孔心、孔径和外圆半径确定轮廓，程序计算相切边。局部 U 沿 +X。改孔 1 的位置与孔 3 的外半径后，再转动盲槽。可在[在线示例](https://dgutljt.github.io/zw3d-native-modeling/#7)保持同一视角切换四版。

~~~powershell
$plate = '零件斜板;材料Q355B;平面原点(12,-28,7)法向(0,-3,4)U沿+X;轮廓厚9外包络孔3R16、孔2R21、孔1R12;通孔(-35,14)D8;通孔(53,-18)D12;通孔(23,61)D14;长圆槽(12,15)长24宽8角度25度深4'
$tilt = @('--do',$plate,'--then','孔1移到(-43,10)，轮廓跟随','--then','孔3外半径改为18，孔位不变','--then','槽1角度改为35度，轮廓不变')
& $Py -I -B -X utf8 $entry -- @tilt --sketch .\斜板.svg
~~~

初版体积约 68,953.10 mm³，末版约 76,365.08 mm³。盲槽只转角度，不改变体积。选择边界的规则见[相切外形](../references/hull89.md)。直接使用 DXF 时，外缘保留原图定义。

## 8　矩形多孔板

8 列、6 行、首孔 (14,14)。先改第 25 孔，再改变行距、列距和基准孔径。对照[四版](https://dgutljt.github.io/zw3d-native-modeling/#8)可看到第 4 行首孔保留了 2 mm 偏移和 2 mm 直径差。

~~~powershell
$grid = '零件多孔板;材料Q355B;轮廓厚12(0,0)(168,0)(168,128)(0,128)闭合;孔阵列(14,14)8列6行列距20行距20D6'
$holes = @('--do',$grid,'--then','孔25直径改为8，孔25右移2','--then','列距改为19，行距改为19','--then','阵列1基准孔径改为7')
& $Py -I -B -X utf8 $entry -- --brief @holes
& $Py -I -B -X utf8 $entry -- @holes --sketch .\末版.svg
~~~

末版孔 25 为 Ø9 (16,71)，其余 47 孔为 Ø7。若只建末版，可在满足[执行要求](../references/runtime.md#每次原生执行)后运行下例。续改用作业目录，设计参数与原生件共同保留。其他用法见[矩形孔阵列](../references/grid89.md)。

~~~powershell
& $Py -I -B -X utf8 $entry -- --brief @holes --final-only --step --out .\孔板8 --execute
& $Py -I -B -X utf8 $entry -- --next .\孔板8 --do "查孔25"
~~~

## 9　双耳定位板

[从四层 DXF 建板](panel.md)，分别开通窗和两个深度不同的凹腔。可在[示例图上点尺寸](https://dgutljt.github.io/zw3d-native-modeling/panel.html)，然后检查生成的修改要求。也可[对比三次实际导出](https://dgutljt.github.io/zw3d-native-modeling/#9)。

## 10　双阶定位板

~~~powershell
$cb = '零件双阶定位板;材料45钢;轮廓厚12(0,0)(120,0)(120,80)(0,80)闭合;通孔(20,15)D6沉孔D12深4;长圆槽(60,42)长30宽10角度15度深5;通孔组(90,15)(100,60)D8沉孔D15深4;通孔(18,60)D6'
& $Py -I -B -X utf8 $entry -- --brief --do $cb --then "孔1移到(24,20)，板厚改为15" --then "孔1沉孔直径改为14，孔1沉孔深度改为6" --then "孔组2沉孔直径改为17，孔组2沉孔深度改为5，槽1左移5" --final-only
~~~

[末版](https://dgutljt.github.io/zw3d-native-modeling/#10)的第一个沉孔跟随通孔移到 (24,20)，直径 14，深 6。右侧一组两个通孔保持 Ø8，沉孔一起改为 Ø17 深 5。

## 11　原生双孔板

[用九个变量改板件](native-plate.md)，建在中望原生草图中。包括一次多改、跨越坐标零点、按原值作相对修改和[四次实际导出](https://dgutljt.github.io/zw3d-native-modeling/#11)。

## 12　多层开窗板

~~~powershell
$cuts = '零件多层板;材料Q355B;轮廓厚12(0,0)(176,0)(176,112)(0,112)闭合;开窗(20,20)(55,20)弧经(70,35)至(55,50)(20,50)闭合;通孔(18,90)D10;凹腔深4(96,18)(148,18)(148,48)(118,48)(118,58)(96,58)闭合;长圆槽(80,88)长34宽8沿U深3;通孔(154,90)D12'
& $Py -I -B -X utf8 $entry -- --do $cuts --sketch .\开窗板.html
& $Py -I -B -X utf8 $entry -- --brief --do $cuts --then "腔1深度改为5，槽1深度不变" --then "板厚改为16，腔1深度不变" --then "槽1长度改为42，腔1不变" --final-only
~~~

[查看背面](https://dgutljt.github.io/zw3d-native-modeling/#12)可以看见贯通的弧端通窗和两个孔。折角腔深 5，槽深 3，均从新顶面起算。绘图命令需要在可写目录运行，并使用未占用的文件名。

## 13～16　圆角孔阵板、多层轮廓板、倾斜弧端片和中心孔定位板

[逐步复现这四个零件](interactive.md)。每个零件都可以从一句话开始，打开平面图移动顶点或尺寸，再生成自己的预览参数。

## 17～18　竖槽滑块和导向底座

[试用孔板画布并从选中版续改](guide.md)。可先在浏览器中改尺寸，再让中望创建可调尺寸的原生板。

## 在本机输出示例

满足上述执行条件后，可单独运行所需的一行。每条启动一次后台会话。第一个示例完成后，可从 `--next .\B1 --do "工艺孔深度改为7"` 继续。前三个示例完成后，可直接将 `.\D1` 传给 `--next` 或 `--handoff`。

~~~powershell
& $Py -I -B -X utf8 $entry --host workbuddy -- --brief @bracket --step --out .\B1 --execute
& $Py -I -B -X utf8 $entry --host codex -- --brief @duct --step --out .\T1 --execute
& $Py -I -B -X utf8 $entry --host dsh -- --brief @disc --step --out .\D1 --execute
~~~

若几何无法唯一定位，请补充面方向、参考圆直径和局部轴向。不要用旧模型的面编号替代定位条件。只需要继续一项时，用最后成功的作业目录和一条改动即可。

## 只输入一个编号

[示例编号](../references/examples97.md)覆盖 102 个版本。试试 `--example 10.2`，或用 `--examples` 查目录。

## 用示例 STEP 再建一次

[第 4 至 30 件](../references/from_step95.md)的全部版本可以下载 STEP。选第 15 件首版，可同时试验倾斜平面、弧端和两孔续改。

## 改一圈端面孔

[六孔法兰与倾斜轮毂](../references/flange96.md)演示了查孔阵、改分布圆、再单独挪孔的完整过程。

## 多件独立交付

[用同一会话建立沉孔板、双耳定位板与六孔法兰](../references/batch98.md)，直接用 --next 选定其中一件再改。
