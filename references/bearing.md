# 深沟球轴承标准接口库

用于装配布置、轴颈和座孔匹配、转动件示意及 STEP 交换。供方额定载荷、精度、游隙、预紧、转速与润滑要求另按具体产品样本核对。这里按**基本型号**建一个多实体 Z3PRT，含两圈、两道圆弧滚道及一列独立球体。保持架、密封件和倒角未建。

## 先查再建

在工作区运行，`$S` 为技能目录。查库只读本地 [尺寸表](../assets/bearing_catalog.json)，不依赖网络，也不启动中望。可组合 `--model`、`--bore`、`--od`、`--width`、`--series`。无匹配时输出空列表，退出码 1。

```powershell
python -B "$S/scripts/bearing.py" --bore 40
python -B "$S/scripts/bearing.py" --bore 40 --od 80 --width 18
python -B "$S/scripts/bearing.py" --model 6218
python -B "$S/scripts/zw3d.py" bearing "$S/assets/bearing.json" --out .\planB
```

例如孔径 40 mm 同时匹配 6008、6208、6308，外径和宽度依次为 68 × 15、80 × 18、90 × 23 mm。按图纸与已完成的轴承选型选用。只给一个孔径时先列匹配结果。

复制 [示例](../assets/bearing.json) 到工作区。只需填字符串 `model`，另可给 `name` 和 `material`。默认名称由字母 B 和型号组成，默认材料属性为“待定”。材料为整件的文字标签。若给定型号含 C3、2RS、Z、N 等后缀，核实需求及完整型号，再按需要单独使用基础几何并保留原选型记录。程序遇到带后缀型号会提示不支持。不能把 7208 或 NU208 当作 6208。

```json
{"model":"6206","name":"B6206_近端支承","material":"GCr15"}
```

```powershell
python -B "$S/scripts/zw3d.py" bearing .\bearing.json --out .\B6206 --execute
```

## 目录依据和设计范围

- 覆盖 6000～6019、6200～6219、6300～6319 共 60 个单列深沟球轴承基本型号。仅将内径 d、外径 D、轴向宽度 B 用作公称安装接口，单位 mm。尺寸取自 [SKF 托管的 NILOS-Rings 样本](https://cdn.skfmediahub.skf.com/api/public/0901d19680237e2b/pdf_preview_medium/0901d19680237e2b_pdf_preview_medium.pdf) 中三个系列的轴承尺寸表，使用列 d、D、B。相邻防尘环尺寸列不属于轴承外形。
- 单件坐标轴为 +Z，起始端面在 0，另一端在 B。坐标原点放在轴线与起始端面交点。按目标轴向中点定位时，沿轴退 B/2 放置。多实体保持同一装配实例，适合按矩阵定位。若要分开转动两圈或绘制保持架，需另建各零件。
- 球数、球径、球组节径、挡肩和沟曲率由演示几何生成。以 6208 为例，示意球列为 13 × Ø12，d × D × B 为 40 × 80 × 18。可对照 [NSK 6208DDU 的边界尺寸与内部数据](https://www.oss.nsk.com/cn/products/bearings/ball-bearings/deep-groove-ball-bearings/single-row-deep-groove-ball-bearings/6208ddu-apn.html)，其名义外形相同，内部配置不同。不要从示意球列推算寿命、极限转速、真实游隙或质量。

## 改值与复核

- 两圈由独立全约束草图回转生成，共用宽度 `sWidth`。另用回转切除加工两道沟，独立建立各球。球列的轴向中心取 B/2。型号改变时从目录重新生成，避免只改宽度、挡肩或沟径而使球列位置失配。
- 在 `trial` 副本将 `sBore` 增大 0.2 mm，检查内圈体积减少量 π B [(d+0.2)²−d²]/4。这个改值只测试变量和再生。交付取 `pack` 中的公称件。
- 按实体的实际包围盒匹配两圈和所有球，逐一检查位置和体积。核对特征状态、驱动尺寸、草图全约束、STEP 实体数及重开后的名义状态。STEP 还应具有匹配的四个圆柱面、两道环形滚道、两对端面和对应位置的球面。检查结果在 `verified.json`。离线用 `python -B "$S/scripts/test_bearing.py" -v` 检查目录、全系列几何及偏移检测。

## 中望 3D 2026 实测样例

体积减量是扩大内孔 0.2 mm 后，原生模型回读的内圈体积差。每列球体为示意，实体总数还包含内、外圈。

| 基本型号 | d × D × B，mm | 实体总数 | 内圈体积减量，mm³ |
|---|---|---:|---:|
| 6206 | 30 × 62 × 16 | 14 | 151.299 |
| 6207 | 35 × 72 × 17 | 14 | 187.459 |
| 6208 | 40 × 80 × 18 | 15 | 226.760 |
| 6210 | 50 × 90 × 20 | 17 | 314.788 |
