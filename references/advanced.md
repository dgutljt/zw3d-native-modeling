# V5B 箱体、齿轮和花键

单位 mm，轴向 +Z，齿形相位以局部 +X 为基准。先按 [运行与隔离](runtime.md) 确认 SDK 与执行条件。下文的 `$S` 是包含 SKILL.md 的目录，输入 JSON 要先复制到工作区并按图修改。以下示例只产生离线计划。执行时使用另一个新输出目录，命令末尾加 `--execute`，同一台机器的 ZW3D 任务串行运行。只在副本试改，保留原文件。

```powershell
python -B "$S/scripts/zw3d.py" splitcase "$S/assets/splitcase.json" --out .\housing_plan
python -B "$S/scripts/zw3d.py" webgear "$S/assets/webgear.json" --out .\wheel_plan
python -B "$S/scripts/zw3d.py" webgear "$S/assets/pinion.json" --out .\pinion_plan
python -B "$S/scripts/zw3d.py" involute "$S/assets/involute.json" --out .\spline_plan
```

## 多轴主壳和可拆盖

[splitcase.json](../assets/splitcase.json) 使用 2～10 根平行轴。每根轴填中心 `x_mm,y_mm`、座孔直径 `bore_mm`、该轴全部旋转件的最大外包直径 `tip_mm`。包含挡油盘和定位件时取较大者。输入各轴的相对位置前，先单独复核齿轮中心距、齿宽错位和轴肩位置。

| 输入 | 几何含义 |
|---|---|
| `depth_mm` = D | 传动腔由 z=0 到 D |
| `seat_mm` = S | 盖座孔占 −S 到 0，壳座孔占 D 到 D+S |
| `wall_mm` = w | 基础壁厚和每片法兰厚度。S 至少比 w 大 2 |
| `gap_mm` | 包络半径以齿顶、轴承凸台两者较大值为准，再加径向净空 |
| `bolt_mm,bolt_count,dowel_mm` | 默认公称 6 的 8 处连接和 2 处 Φ5 定位孔 |

内外壁采用包络圆之间的公切线和圆弧。壳体依次生成外壳、法兰、内腔，两侧都生成轴承凸台、按周围空间选向的加强筋、可变座孔及连接孔。凸台或加强筋无法分开时调整轴线或壁厚。法兰螺孔按周长布点，主壳通孔直径为公称值的 1.10 倍，盖按公称直径表示内螺纹空间。图纸应另给螺纹标记、拧入深度、轴承轴向定位和密封结构。

将 `_Body.Z3PRT` 和 `_Lid.Z3PRT` 均放在总装原点，定位点来自 `plan.json` 的 `bolt_xy_mm`、`dowel_xy_mm`。样例 M6×12 杆从 z=−6 到 +6，头部贴后侧法兰。卸下紧固件、定位件后，盖沿 −Z 移出。装配前复核台阶和轴端是否能穿过相应孔。

每件都测各步体积、重开历史、Seat1 加大 0.20 的试改和原件复开。STEP 独立比对每个座孔、连接孔和定位孔的两端圆心、半径。孔径试改仅验证变量的局部响应。改变整机轴距、齿顶或换型后应重建包络及连接孔。

## 腹板轮与一体齿轮轴

两种输入都用 `webgear`。继承 [渐开线外齿轮](gear.md) 的法向参数、变位、齿顶缩短及左右旋定义。齿宽中面齿中心在 +X，齿段 z=0 到 `width_mm`。

- [腹板轮](../assets/webgear.json) 的 `web` 设轮毂直径、轮缘内径、腹板厚度、孔数、孔分布圆和孔径。缺省按齿根与孔径估算初值，仍应按图核对。两面分别旋转切槽，中间留下腹板，沿 +X 打第一孔再环阵。允许内孔键槽。校验槽体积、减重孔去除体积、全部孔中心和两侧台阶，加大内孔 0.20 试改。
- [一体齿轮轴](../assets/pinion.json) 含 `shaft.left` 和 `shaft.right`，左右各 1～6 段，均按 z 递增排列。左列从轴端到齿段，右列从齿段到轴端。单段用 `od_mm,length_mm`，`bore_mm=0` 生成实心轴，可指定贯通孔。左右轴径需小于齿根，合并相邻同径段。所有轴肩与齿坯共用一张子午面草图和一次回转，再生成齿槽和阵列。试改最右段长度，用 STEP 检查轴肩与齿形。该分支不接受腹板或内键槽。

本机 ZW3D 2026 的 `api/inc/zwapi_asm_comp.h` 在 `cvxCompFromAsmFtr` 文档中列出 `CdSpurGear`、`CdBevelGear`，用于识别已有装配特征。另有 `cvxCompAddGearCons` 建齿轮约束。公开头文件中尚未找到直接按参数调用这两个齿轮设计面板的建模入口。这里通过公开 SDK 的草图、回转、拉伸或扫掠、圆周阵列建立原生特征。外齿轮的实际齿廓由 STEP 端面曲线采样验证。

## 渐开线花键副

[involute.json](../assets/involute.json) 生成外花键轴、内花键套和同轴装配。沿用矩形花键时仍选 [spline](spline.md)。输入模数 m、齿数 n、压力角 α、径向间隙 c=`radial_mm`、分度圆单侧圆弧间隙 j=`flank_mm`。套起点为 `hub_z_mm`，轴起点为 0。两件有正的轴向重叠，外齿与内槽在 +X 对齐。

- 分圆半径 r=mn/2，基圆半径 rb=r cos α。外齿底、顶半径依次为 r−m/2−c、r+m/2。内槽小、大半径为 r−m/2、r+m/2+c。
- 任意工作半径 R 的外齿半角为 π/(2n)+inv(α)−inv(acos(rb/R))。inv(t)=tan(t)−t，弧度制。内槽半角再加 j/r。齿根圆需在基圆外。若齿顶过尖、齿槽相交或轮毂余量不足，脚本会停止。
- 每个切槽的两侧由渐开线采样插值，圆弧连接顶底，贯穿拉伸后阵列。原生验证含回转、切槽、阵列、长度试改。STEP 逐齿测两端曲线，反算大径、小径和分度圆齿厚或槽宽，随后实测装配初相干涉。

本输入是一组明确的几何设计值。需要指定标准、配合等级、刀具过渡圆角或量棒检验值时，应按所用标准另行匹配。通过孔径、长度试改不代表可直接编辑模数与齿数，变更齿形后按输入重新生成。

## 两或四行星轮开式差速齿轮组

`differential.py` 是离线布置工具。输入 [bevel_pair.json](../assets/bevel_pair.json)，小轮作行星轮，大轮作半轴轮。要求两者齿数均为偶数，多个行星轮的毛坯圆锥互不相交。工具按公共锥顶、左右半轴方向和各行星轮的啮合相位生成后续命令输入。

```powershell
python -B "$S/scripts/differential.py" "$S/assets/bevel_pair.json" --planets 4 --out .\d4
```

获准建模后依次执行以下命令。每步先检查上一步 `verified.json` 和原生文件。若任一步失败，停止并检查对应日志。

```powershell
python -B "$S/scripts/zw3d.py" pair .\d4\pair.json --out .\d4\pair --execute
python -B "$S/scripts/zw3d.py" assemble .\d4\assembly.json --out .\d4\set --execute
python -B "$S/scripts/zw3d.py" clash .\d4\clash.json --out .\d4\check --execute
```

样例 16/30 齿，四行星轮方位 0°、90°、180°、270°，对应自转初相 0°、11.25°、0°、11.25°。两根半轴的有符号转速按统一 +Z 取向，满足 n左+n右=2n壳。布置仅涵盖 4 件或 6 件固定初相的锥齿轮。壳体、十字轴、止推垫片和半轴接口需另给。动态结论需要单独运动回读。
