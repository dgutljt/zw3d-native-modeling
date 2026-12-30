# 按任务查入口

带 `.py` 的脚本在技能目录 `scripts/` 下独立运行，其余为 `zw3d.py` 子命令。

| 任务 | 入口 | 说明与样例 |
|---|---|---|
| 长方板带独立通孔、居中孔阵、圆角和长圆通槽，用中望变量改尺寸 | quick.py --do / --plate | [原生参数板](plate90.md) |
| 从空白板画孔槽，旋转三维草案，复制中文要求 | 浏览器打开 assets/plate.html | [画布](canvas92.md) · [长圆槽](slot92.md) |
| 按坐标和圆弧画异形板，加沉孔、槽、通窗和凹腔 | quick.py --do | [手写轮廓](profile87.md) |
| 查改外形、窗或腔的顶点和圆弧经点 | quick.py --index / --next | [点号与坐标](points91.md) |
| 从毫米 DXF 选外形、通孔、通窗和凹腔图层 | quick.py --dxf | [查层与定位板](dxf88.md) |
| 网页拖轮廓点、对照虚线并复制改型请求 | quick.py --sketch | [SVG 与交互 HTML](sheet90.md) |
| 按孔位生成相切轮廓、排孔与单孔改型 | quick.py --do | [相切外形](hull89.md) · [独立孔阵列](grid89.md) |
| 单件 STEP 或已完成作业转 PNG 或 HTML，同视角对比改型 | quick.py --view | [看图与棱线](view86.md) |
| 新建与续改 | quick.py --do / --on / --next | [统一入口](do85.md) · [短回执](brief85.md) |
| 单件追加孔槽、凸台、环槽、圆角 | quick.py --append | [定位和阵列](append85.md) |
| Codex、WorkBuddy、DSH 本地检查与调用 | `client.py --check`、`client.py --` | [各端用法](clients.md) |
| 单次建模启动加速，成功后尝试精简预编译缓存 | `client.py --fast --` | [运行选项](runtime.md) |
| 已知多步或仅建末版 | quick.py --do … --then … | [多步改型](batches86.md) |
| 逐句连续改型与复用后台 | quick.py --live、session.py | [短会话](live84.md) · [请求接口](session.md) |
| 单件按实测几何查改 | quick.py --select | [孔、轴、面和边](select84.md) |
| 长工序保存与修正后续建 | quick.py --resume | [保存点与续建](resume84.md) |
| 盘件变量与阵列、背面止口 | quick.py --parametric | [原生盘](drive83.md) |
| 路径、圆角矩形、多弯与扭转 | quick.py --path | [路径壳体](path83.md) |
| STEP 或原生件按轴心和端面改孔 | quick.py --locate | [定位](locate83.md) |
| 中文单轮续改和结构索引 | quick.py --next / --index | [语义改型](language83.md) |
| 安装孔、座槽、双筋与命名特征组 | quick.py --next / --library | [局改与复用](local83.md) |
| 跨端续改与启动计时 | quick.py --handoff | [交接](handoff83.md) · [耗时](runtime83.md) |
| 变截面放样、曲面缝合、修剪或加厚 | `quick.py --hybrid` | [过渡件](hybrid.md) |
| 同文件多规格及装配引用 | `quick.py --family` | [配置表](config82.md) |
| 复用座筋、四向槽、跨件平移、一次构建多版 | `quick.py --module` · `--then` | [模块与合批](modules82.md) |
| 组合几何、孔阵列联动、斜筋与系列轴套 | `quick.py --compact` | [中文短句](compact.md) |
| 移面、改孔径与外径、径向槽底联动、追加通孔 | `quick.py --direct` | [原生直接编辑](direct.md) |
| STEP 自动导入、按产品或实体拆件、生成中望原生装配 | `quick.py --import` | [导入与拆件](exchange.md) · [装配](assemble.md) |
| STEP 局部错位、阵列补位或全部散件试装 | `quick.py --fit` | [试装与复核](fit.md) |
| 矢量图纸读数、斜齿轮从图新建及续改 | `drawing_views.py --pdf`、`quick.py --drawing`、`--next` | [读图](drawing_views.md) · [尺寸关系](drawing_wheel.md) |
| 中文建模、回转剖面、自由轮廓、孔组、批量新建 | `quick.py --say`、`quick.py --make` | [新建用法](create.md) · [定位圈与耳板](../assets/build_pair.json) |
| 关联修改孔数、厚度、倾角和边处理 | `quick.py --design`、`--next` | [设计表](design.md) · [语义选边](semantic_edges.md) |
| 查未命名尺寸、独立试改拉伸长度 | `feature_fields.py` | [已有特征字段](feature_fields.md) |
| 继续上次修改、按结构查尺寸和孔组 | `quick.py --next` | [连续改型](continuity.md) |
| 斜面、实体边、带拔模的筋、镜像和阵列、STEP 孔系 | `quick.py --make`、`interface_pick.py` | [空间建模与接口](spatial.md) |
| 快速查参、批改、轴套、固定装配 | `quick.py` | [快捷用法](quick.md) |
| 旧件变量与影响、圆柱面和孔阵列、局部试改 | `edit_plan.py`、`feature_probe.py`、`local_rebuild.py` | [局部改型](local_edit.md)，区分原生驱动及单实体交换试件 |
| 质量、材料密度、重心、改型质量差 | `mass_input.py`、`mass_properties.py` | [物性核算](mass.md)，缺密度不补猜，缺质心只报质量 |
| 读 STEP 参考装配、量轴线、剖切、对照结构 | `step_study.py`、`step_compare.py` | [参考模型](step_study.md)，复杂模型先读树再选局部 |
| 比较两版装配、定位待复验项 | `change_review.py` | [离线改型对照](change_review.md)，不启动中望 |
| DWG、DXF、PDF、OCR | `drawing.py` | [读图与参数绑定](drawing.md)，未确认值不可驱动建模 |
| 参数联动、旧件试改、简单 STEP 阶梯轴 | `linkage.py`、`edit`、`step_probe.py` | [参数与改型](linkage.md)，先查可写变量 |
| 实心轴、等径通孔轴套 | `turn` | [回转件](runtime.md) · [轴套](../assets/sleeve.json) |
| 凸台、槽、阵列、圆角与倒角 | `features` | [工序组合](features.md) · [法兰](../assets/features.json) |
| 直齿、斜齿外圆柱齿轮 | `gear` | [齿形与旋向](gear.md) · [标准](../assets/gear.json) · [变位带键槽](../assets/shifted.json) |
| 直齿锥齿轮 | `bevel` | [锥齿轮](bevel.md) · [行星轮](../assets/bevel.json) |
| 齿轮副建模、装配和初相干涉 | `pair` | [齿轮副](pair.md) · [平行轴](../assets/pair.json) · [相交轴](../assets/bevel_pair.json) |
| 分体箱、腹板轮与一体齿轮轴、渐开线花键、差速齿轮组 | `splitcase`、`webgear`、`involute`、`differential.py` | [箱体与传动](advanced.md)，差速齿轮组仅给布局，壳体和输出接口另核 |
| 矩形花键轴与套 | `spline` | [花键](spline.md) · [花键副](../assets/spline.json) |
| 多轴开口箱座、座孔、筋板与法兰 | `housing` | [箱体](housing.md) · [开口箱座](../assets/housing.json) |
| 深沟球轴承与箱座 | `bearing`、`seats.py` | [轴承库](bearing.md) · [6208](../assets/bearing.json) · [配座](scene.md) |
| 查标准件、建件、按接口配装 | `standard.py`、`standard`、`automatch` | [标准件与配装](standards.md) |
| 清单驱动装配、复用件与配合 | `assemble` | [自动装配](assemble.md) · [两层装配](../assets/assemble.json) |
| 交叠、间隙、限向试移、多姿态抽查 | `clash`、`refit`、`mechanism.py` | [干涉与整改](standards.md) · [分步检查](mechanism.md) |
| 两级样机、改齿数、清单和视图核查 | `reducer`、`audit` | [样机与验收](reducer.md) |
| 文件、根名和引用中文化 | `rename` | [中文改名](rename.md) · [映射](../assets/rename.json) |
| 重开已有装配、比较迁移副本 | `inspect`、`assembly.py` | [迁移检查](migration.md)，装配给 `--root` |
| 原生爆炸装配、拆分和复装 | `explode` | [爆炸与复装](scene.md) · [自动展示](../assets/explode.json) · [按工序](../assets/explode_spline.json) |
| 两件自由圆柱齿轮运动回读 | `drive` | [运动学](drive.md) · [驱动](../assets/drive.json) |
| 平行轴双轮 MP4 和曲线 | `movie` | [装配与动画](scene.md) · [运动片](../assets/movie.json) |

已有两版可信作业先离线区分换件与移位。核对零点、轴线、材料、孔肩、自由度。有运动要求时核实配合模式，静态位置相同不能证明机构能动。保留任务明确要求的重开、全检和独立验收。

齿形、齿数、旋向或键槽规格变化时重建。特殊曲面或组合工序见[原生特征扩展](modeling.md)。不得用叠件冒充一体件或擅自删减结构。

## 完整命令的运行和交付

`$S` 指向实际加载的 `SKILL.md` 所在目录。首次、换机或排错读[运行与隔离](runtime.md)。把输入复制到工作区按任务改值，先核离线 `plan.json`。只需计划或代码时到此为止。

~~~powershell
python -B "$S/scripts/zw3d.py" pair .\pair.json --out .\plan01
~~~

原生执行前核对[每次运行条件](runtime.md#每次原生执行)，取得权限后改用新目录并加 `--execute`，后台串行。已有中望 3D 会话或 8000 端口被占用即停止实机步骤。

逐项检查日志、`verified.json`、实际文件与对应判据，有 `passed` 时须核其值和问题清单。只交付核过的名义 `pack` 和所需成果，试件与缓存另存。简报版本、入口、关键尺寸、可改变量和改值结果。装配另列主装、种类、实例、子装、配合与姿态差。标明复用、失败和未测项。

运动报告区分规定运动回读、Motion 求解和带载动力学，列输入、帧数、实读角度与速比、复位误差和干涉抽查范围。视频核遮挡与 `review_steps`。自动爆炸仅供展示，拆装路径按实际工序另核。

- [回转剖面](lathe93.md)　轴套、台阶轴、弧槽轮，按边或按点改型。[画布](../assets/lathe.html)

- [STEP 转回转剖面](turn94.md)　--turn-step 原位提取单件，--turn-file 直接接一行文字。

- [从单件 STEP 新建](from_step95.md)　--from-step 自动选择等截面板或完整回转件，--design-file 接收图上保存的设计。

- [法兰与轮毂](flange96.md)　同层端面孔、孔号、整圈分布圆与倾斜回转轴。

- [本地示例](examples97.md)　--examples 查目录，--example 10.2 取指定版本。
- [沉孔与平底盲腔](recess97.md)　单侧异深孔腔和圆腔改径。

- [独立多件](batch98.md)　--batch 配合 --also，共用一次后台启动，单独交付。
