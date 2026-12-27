# 从 STEP 看零件和改型前后

需要一个可信、自包含的单实体 STEP 文件，或含它的单件作业目录。建模时加 `--step`，看图就无需再启动中望。按[三端入口](clients.md)设置 `$Py`、`$entry`。下面各命令都需要新的输出文件名。

~~~powershell
& $Py -I -B -X utf8 $entry -- --view .\支座作业 --out .\支座.png
& $Py -I -B -X utf8 $entry -- --view .\零件.stp --back --out .\背面.png
& $Py -I -B -X utf8 $entry -- --view .\零件.stp --angle 0 90 --out .\俯视.html
& $Py -I -B -X utf8 $entry -- --view .\改后 --before .\改前 --out .\对照.html
~~~

- **只看一眼**　PNG 为 960 × 768 正投影视图。`--back` 看背面。`--angle` 先写从 +X 朝 +Y 的方位角，再写相对 XY 平面的仰角，单位为度。
- **想转动或对照**　用浏览器离线打开 HTML，拖动旋转、滚轮缩放、双击复位。给出 `--before` 时，用按钮或空格键在同一视角切换前后版本。请确保两件使用相同的坐标系与单位。没有可用 WebGL 时显示各自适配画面的静态图，两图比例可能不同。
- **想交给别人看**　HTML 内嵌一版或两版的显示网格和静态图。查看者无需安装绘图依赖。文件会暴露模型形状和尺寸，只发给获授权的人。需要保留设计关系请另用[交接包](handoff83.md)。

## 生成预览的环境

需要当前解释器能导入 OCP、NumPy 和 Pillow。脚本不会自动安装它们，常规建模无需加载这些绘图依赖。`--ocp-dir` 可明确指定可信 OCP 包父目录的绝对路径。包应与正在运行的 Python 版本和位数一致。

例如 WorkBuddy 自带 Python 3.13，机器上已有的是 3.12 的 OCP，可**只在看图时**把 `$ViewPy` 指向已验证、依赖完整的 3.12 解释器。无需改动宿主环境。下例中的路径要换成本机实际值。

~~~powershell
$ViewPy = 'C:\Tools\Python312\python.exe'
& $ViewPy -I -B -X utf8 $entry --host workbuddy -- --view .\支座作业 --out .\支座.html
~~~

## 边界

单件支持 STEP Part 21，上限 8 MiB。作业模式核对交付摘要。多份候选时请明确指定单个文件，装配先[拆件](exchange.md)。若网格超过 18 万个三角形或 24 万个节点，会保留弦差目标、放宽一次角度精度，并在成功时提示。仍超限则停止。尺寸为 STEP 沿世界坐标轴的包围盒估计值。渲染仅供观察，不能用作尺寸检验、干涉检查或制造验收结论。
