# 五个可复现的建模示例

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

## 在本机输出示例

满足上述执行条件后，可单独运行所需的一行。每条启动一次后台会话。第一个示例完成后，可从 `--next .\B1 --do "工艺孔深度改为7"` 继续。第前三个示例完成后，可直接将 `.\D1` 传给 `--next` 或 `--handoff`。

~~~powershell
& $Py -I -B -X utf8 $entry --host workbuddy -- --brief @bracket --step --out .\B1 --execute
& $Py -I -B -X utf8 $entry --host codex -- --brief @duct --step --out .\T1 --execute
& $Py -I -B -X utf8 $entry --host dsh -- --brief @disc --step --out .\D1 --execute
~~~

若几何无法唯一定位，请补充面方向、参考圆直径和局部轴向。不要用旧模型的面编号替代定位条件。只需要继续一项时，用最后成功的作业目录和一条改动即可。
