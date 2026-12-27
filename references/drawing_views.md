# PDF 矢量读图

提取 PDF 需要 PyMuPDF。已有可信的视图索引时，可在另一端直接使用 `--from` 配合 `--find` 查询，无需再安装 PDF 依赖。

适用于有文字层的工程图。使用已装 PyMuPDF 的 Python，离线运行。每次给一个新输出目录。

```text
python -B -X utf8 scripts/drawing_views.py --pdf part.pdf --out work/full
python -B -X utf8 scripts/drawing_views.py --pdf part.pdf --out work/detail --page 1 --box 80 100 520 460
python -B -X utf8 scripts/test_drawing_views.py
```

先看控制台短摘要。它最多显示 20 个不同标注和 8 组圆阵列的数量、图面相位。用本地 `views.json` 按 ID、视区或表项取证，避免将整页塞进上下文。在脚本目录可直接调用 `drawing_views.read_views(path, page=None, box=None)`，无需重复打开同一文件。返回值与 JSON 一致。

* `sha256` 对应输入 PDF。页码从 1 起，`pages` 给出未旋转页框、旋转角和选择框。框按左、上、右、下排列，原点在未旋转页左上，右下为正，单位 pt。按标注主体或圆心筛选，保留关联上下偏差及命中的整行表格。仅列出成员均可见的同心圆和孔组。
* `records` 中的 `id/page/text/bbox_pt/direction` 供复查。方向是文字基线向量。`kind` 区分直径、半径、螺纹、倒角、角度、粗糙度、标准、单独数字、框内值及技术说明等。图号、材料、比例候选分别为 `drawing_no/material/ratio`。框内值只识别分格框，未判定形位符号。
* 只在明确时读 `value/count/pitch/fit/unit`。括号参考尺寸带 `reference`。上下偏差在 `tolerance.upper/lower`，分行原文在 `deviations`。范围读 `limits`。纯数字乘式留在 `factors`，不擅定孔数、尺寸或乘积。
* `tables[].rows` 保留格线表的 `bbox_pt/ids/name`。二、三列表读 `symbol/text` 和可解析字段，同格双项读 `parts`，更多列按原顺序读 `cells`。核对表头、单位、主控与参考项。
* `circles` 只收闭合、近圆的三次曲线路径。`groups` 通过 `ids` 回指证据。`concentric` 是同心圆候选。`bolt_circle` 是围绕该中心的同径等间隔圆组，`phase_deg` 以图面向右为零、逆时针为正，按 `step_deg` 取余。`diameter_row` 按排列方向索引至少三个对齐的直径或螺纹标注，不能单独确定轴线和轴肩位置。

所有结果均为候选。图面 pt 不直接换算为零件尺寸。逐视图核对引线、基准、局部比例、深度及技术说明。短摘要会去重，判断重复孔或轴段须查原记录。扫描、轮廓字、断开的圆弧、文字重叠或不规则表格可能漏读。无文字时查 `warnings`，改用原图核对或已有 `drawing.py` 的本地 OCR 复核。不得把未标值或推测自动写入模型。

## 只取需要的条目

已有 `views.json` 时可反复查本地索引，不必重读 PDF 或把整张表发进对话。可给技术要求中的短语、表项名或标注 ID。每次最多返回六条，附总命中数。查询“孔组”汇总同页共圆、等数量两组孔，从小孔到大孔的相位差以一个孔距为周期。实际首孔、正反面与偏转方向仍看图注。

~~~powershell
python -B -X utf8 scripts/drawing_views.py --from work/full --find 孔组
python -B -X utf8 scripts/drawing_views.py --from work/full --find 公法线
~~~

符合[同圈双孔组斜齿轮](drawing_wheel.md)条件时可直接使用 `quick.py --drawing`，无需预先导入。
