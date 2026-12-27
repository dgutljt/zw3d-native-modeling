# 标准件、自动配装与干涉复核

按需读本页。以下命令在工作区运行，`$S` 指向技能根目录。复制示例 JSON 到工作区再替换路径。相对路径以该 JSON 的目录为准。每次 `--out` 使用新目录。省略 `--execute` 只作离线计划。执行前沿用主技能的独立桌面与进程检查，单机串行运行中望。

## 1. 查库和建件

```powershell
python -B "$S/scripts/standard.py" --summary
python -B "$S/scripts/standard.py" --family ISO4762 --size M6 --length-mm 12
python -B "$S/scripts/standard.py" --bore-mm 25 --od-mm 47
python -B "$S/scripts/zw3d.py" standard "$S/assets/standard.json" --out .\bolt --execute
python -B "$S/scripts/zw3d.py" standard "$S/assets/standard_pin.json" --out .\pin --execute
```

同一记录由 `family`、字符串 `size` 和适用时的数字 `length_mm` 唯一确定。另填文件名主体 `name`、可选材料标签 `material`。目录共 667 项，计数按**尺寸组合**，材料和数量不重复计入。查表无结果时返回空列表。建件要求恰好一个结果。尺寸单位 mm，轴线 +Z，起始面 Z=0。完整查询表见 [标准件](../assets/standard_catalog.json) 和 [深沟球轴承](../assets/bearing_catalog.json)。

| family | 项数 | 示例规格 | 原生几何和安装基准 |
|---|---:|---|---|
| ISO4762 | 377 | M6，length_mm 为 12 | 内六角圆柱头，Z=12 为头下支承面，头部到 Z=18。光杆按公称外径。 |
| DIN912 | 46 | M18，length_mm 为 60 | M18、M27 的补充尺寸，来自 DIN 表。 |
| ISO4032 | 19 | M6 | 六角螺母按公称孔径、对边和最大高度建模，省略倒角。 |
| ISO7089 | 17 | M6 | 平垫按内径 6.4、外径 12、厚 1.6 回转。 |
| ISO8734 | 103 | 5，length_mm 为 12 | 定位销按圆柱安装包络回转，端部修形省略。 |
| DGBB | 60 | 6005 | 深沟球轴承保留双圈和示意球列，详见[轴承说明](bearing.md)。 |
| ACBB | 12 | 7205 | 单列角接触球轴承的内径、外径、宽度包络，以单环表示。 |
| AS568 | 33 | 210 | 201～233 号自由态 O 形圈，圆截面直径 3.53，绕 Z 轴回转。 |

参考 [螺钉](../assets/standard.json)、[销](../assets/standard_pin.json)、[螺母](../assets/standard_nut.json) 和 [O 形圈](../assets/standard_seal.json)。原生文件和 STEP 在 `pack`，`verified.json` 内含记录、几何简化、回读数据和文件哈希。紧固件的螺纹牙型、螺纹有效长度和公差需按选定产品另查。角接触轴承的安装方向、预紧和承载力不能从包络模型推断。自由态 O 形圈的几何重叠不能直接用来判定压缩率。

尺寸依据如下。目录用于建模和装配选择，无库存含义。

- 螺钉直径和长度按 [WASI DIN 912 目录第 1～3 页](https://www.wasishop.de/pdf_datenblatt/din912_en.pdf) 标有供货符号的组合取值。用 [ISO 4762 尺寸表](https://www.fasteners.eu/standards/iso/4762/) 复核有交集规格的光头直径、高度、内六角对边和槽深。数据行依次为头径、对边、深度、可用长度列表，头高取公称直径。
- [ISO 4032 六角螺母](https://www.fasteners.eu/standards/iso/4032/) 取优先系列，对边及高度上限。[ISO 7089 平垫](https://www.fasteners.eu/standards/iso/7089/) 取匹配螺钉的内径下限、外径上限及公称厚度。
- 销取 [Panama Engineering ISO 8734 尺寸图](https://panamaengg.com/wp-content/uploads/2024/01/DOWEL-PIN-Hardened-Hard-ISO-8734-Equivalent-DIN-6325-EN-28734-IS-6689.pdf) 常用长度范围内的子集。另核对 [Unbrako Ø5×12](https://unbrakousa.com/details/item?itemID=115021)。
- 角接触轴承按 [SKF 滚动轴承目录表 3.1](https://cdn.skfmediahub.skf.com/api/public/0901d196802809de/pdf_preview_medium/0901d196802809de_pdf_preview_medium.pdf#page=408) 72、73 系列的 d、D、B。深沟球轴承来源见[相应页面](bearing.md)。
- O 形圈内径和截径取 [Austin Seal AS568 尺寸表第 17 页](https://www.austinseal.com/pdf/BS_O-RingReferenceGuide.pdf#page=17) 的毫米值。

## 2. 自动选配并装配

输入是已执行完成的零件任务目录，须保留 `verified.json`、`pack` 和原计划。程序校验哈希，依匹配结果创建 `parts` 和可单独复用的 `fit.json`，然后调用原生装配并复核每个实例的文件、固定状态和位姿。匹配依据为已有任务的接口及回读尺寸。承载选型完成后再指定候选轴承。多解时缩小候选池或明确相应轴颈、外径，禁止任选。

- [箱座示例](../assets/automatch.json) 的 `base` 为 housing 任务。根据前后座孔圆柱面实测直径、中心、轴向长度匹配候选 `bearings`，由 `shaft_d_mm` 指定各轴颈直径。例中候选顺序与轴序不同。
- [分体箱示例](../assets/automatch_split.json) 的 `base` 为 splitcase 任务。重算并比对箱体方案，核实原生座孔变量和孔阵列记录。轴承外端与座孔外端齐平。螺钉和定位销长度取两片法兰总厚度，沿 +Z，螺钉头贴合法兰上表面。装配前检查头部重叠和重复孔位。仅装轴承时省略 `bolts`、`pins`。仅装法兰件时省略 `bearings`、`shaft_d_mm`。
- 直接按阶梯轴配装时，`base` 为 turn 任务。如下选择第 1 段近端和第 3 段远端，匹配实测轴径与可用长度，轴段序号从 1 起。若需固定外径，在某一项增加 `od_mm`。

```json
{
  "root": "Journal.Z3ASM", "base": "../shaft",
  "bearings": ["../bearing20"],
  "journals": [{"segment":1}, {"segment":3,"side":"end","od_mm":42}]
}
```

```powershell
python -B "$S/scripts/zw3d.py" automatch .\fit\automatch_split.json --out .\fit01 --execute
```

`matched` 是自动放入的实例总数。输出为按坐标固定的装配，转动副另用 assemble 的 journal 模式。配装后执行干涉复核。整机生成程序可以直接调用 `automatch.hardware(case_plan, bolt_file, pin_file)` 和 `automatch.seats(case_plan, pool, bores)` 获取组件清单。此时必须由调用方提供已校验的名称与尺寸，`pool` 形如 `{"B6004.Z3PRT":[20,42,12]}`。

## 3. 原生干涉和间隙

```powershell
python -B "$S/scripts/zw3d.py" clash .\clash.json --out .\scan01 --execute
```

[最小示例](../assets/clash.json) 只需 `pack` 和 `root`。先在独立副本读取装配及零件，核实引用、文件哈希和叶件位姿。再用 `ZwComponentShapeInterferenceCheck` 检查选中组件的交叠及体积，含隐藏实体和开放几何。未给 `pairs` 时对不超过 128 个叶件的所有无序对进行检查。给出 `pairs` 则只核所列组合，例如下例。文件名区分大小写，会展开所有同名实例；精确实例路径以同一装配的 `position` 记录或前次 `checks` 为准。重装后要重新核对路径。

```json
{
  "pack": "fit01/pack", "root": "Matched.Z3ASM",
  "pairs": [["Pin5.Z3PRT","H5_Body.Z3PRT"]],
  "measure_gap": true
}
```

`measure_gap` 默认为 false。指定正数 `clearance_mm` 会自动测量。无交叠时用 `cvxEntGetDistanceByPath` 计算最小距离。该阈值作用于每个选中组合；贴合面允许零间隙时将其与需要留隙的组合分开检测。交叠量单位 mm³，距离单位 mm。不能把静态最小距离当成全周期齿侧间隙。

仅对已知设计过盈添加例如 `"allow":[{"pair":["-2/55/12","-2/55/39"],"max_mm3":5.0,"reason":"本图指定的座圈过盈体积上限"}]`。示例上限和路径须替换成当前设计依据。每条只允许指向一个已实测实例对。看 `verified.json` 的 **passed** 和 `issues`，另有 `clash.csv`。SDK 调用成功只能说明检测完成。状态 `clear`、`allowed` 通过，`interference`、`too_close`、`unknown` 需处理。缺对、重复、丢失引用或位姿变化会终止验证。

## 4. 有界试装整改

[refit 示例](../assets/refit.json) 以两个同型号阶梯套为例。先生成 [sleeve](../assets/sleeve.json) 对应的 turn 任务。把 refit 配置放在 `jobs`，相邻目录 `sleeve/pack` 存放轴套。

```powershell
python -B "$S/scripts/zw3d.py" refit .\jobs\refit.json --out .\refit01 --execute
```

`layout` 使用 assemble 格式，仅允许单层 2～128 个固定实例。明确可移动实例的 1 起始序号 `component`、装配坐标系单位方向 `axis`、正步长 `step_mm` 及 `max_steps`（1～8）。先做原位试装和全部组合的静态检测。每步从原位累计平移同一件，独立重装、重开和全对复核。遇到首个合格位置或未知状态即停，最多运行 1 + max_steps 轮，每轮两次独立 SDK 作业。不会自动改变零件、轴径、啮合中心距或装配约束。仅用于已经允许调节的安装位置。通过后再由设计方确认功能与安装要求。

检查 `verified.json` 中的 `trials` 和 `selected`。示例轴套长 38 mm，第二件从 Z=37 调到 Z=39，预期由 1 mm 轴向交叠变成 1 mm 间隙。成功时输出 `accepted.json` 和 `pack`。无合格结果时 `pack` 为空，仅保留各轮记录。

离线回归使用 `python -B "$S/scripts/test_standards.py" -v`，覆盖目录去重和全部计划、几何公式、错配与多解、允许过盈、缺失读数和移动边界。

## 5. 中望 3D 2026 实测范围

- 已分别生成并重开 M6×12 螺钉和 Ø5×12 圆柱销，读回体积 745.578999 与 235.619449 mm³。目录全部规格已逐项生成离线计划。
- 用打乱顺序的三种轴承与既有箱座实测座孔配装，共 7 个实例。重开后的局部、全局变换最大差均为 0。
- 新两级样机含 25 个实例。两次独立的静态装配检查均核实全部 300 个无序对，无交叠，也未启用例外。该检查未测各对间隙。另在单独的旧齿轮副样件上验证距离接口，读数 0.027444 mm。
- 双轴套整改样例实测初始交叠 392.699082 mm³。第二个轴套沿 +Z 调整 2 mm 后，复测最小间隙 1.000 mm，满足该例的 0.5 mm 要求。

## 5. 自动求轴肩同轴与端面约束

用 turn 生成两类单实体零件。一件是基准阶梯轴，另一组是同轴直通孔轴套。把下面的清单放在工作区。base 和 sleeves 均指向原生回读已通过的任务目录。

~~~json
{
  "root":"Journal.Z3ASM", "base":"shaft", "sleeves":["sleeve"],
  "shoulder":{"segment":1, "side":"end"}
}
~~~

~~~powershell
python -B "$S/scripts/zw3d.py" automatch .\journal_fit.json --out .\fitted --execute
~~~

从 1 计数，side 为 start 或 end，对应该段 Z 较小或较大的一端，邻段必须具有更大外径。按轴颈公称直径及可用长度唯一匹配，自动选出柱面与肩面。外圆和内孔的轴向参数方向相反。写入同轴和端面重合两个配合，保留转动自由度。重开时核对约束数、状态和位姿。此规则只用于上述简单回转件组合。多实体轴承和法兰阵列仍按安装尺寸计算位置后固定。
