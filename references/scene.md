# 从箱座试装到视频

V8.2 的爆炸视频仅在 Codex 会话中生成。其他客户端可将输入中 video 设为 false，生成原生静态爆炸装配。仅在 Codex 使用独立动画扩展进行分组剪辑和无启动重渲染。

在新的工作目录操作，`$S` 为本技能根目录，`$Z = Join-Path $S 'scripts/zw3d.py'`。先读 [运行与隔离](runtime.md)。下列实机命令逐条串行执行，每步成功后核对该目录的 `verified.json`。需要修改尺寸时在工作区另存 JSON。路径 `pack` 相对输入 JSON 解析。

## 从核过的尺寸匹配轴承

`seats.py` 读取各次已验证的成品目录。按箱座轴线顺序每轴传一个轴承，前后各复用一次。用回读孔中心和两端外缘定位，查外径和座孔有效长度。轴径、端盖、游动、挡肩、配合公差及载荷能力按设计另外核对。只做尺寸布置时用固定实例。轴承为多实体，不能套用要求单体选面的 journal 模板。

以下演示从 [三轴箱座](housing.md) 和 [深沟球轴承](bearing.md) 生成 7 实例试装。复用已有结果时从 `seats.py` 开始即可。没有给出轴承型号时先筛选，勿自动推定载荷合格。

```powershell
$Z = Join-Path $S 'scripts/zw3d.py'
python -B $Z housing "$S/assets/housing.json" --out case01 --execute
foreach ($code in '6206','6207','6210') {
    if (Test-Path -LiteralPath "$code.json") { throw "Use a fresh workspace" }
    @{model=$code;material='GCr15'} | ConvertTo-Json | Set-Content -Encoding utf8 -LiteralPath "$code.json"
    python -B $Z bearing "$code.json" --out "b$code" --execute
    if ($LASTEXITCODE -ne 0) { throw "Check b$code" }
}
python -B "$S/scripts/seats.py" case01 b6206 b6207 b6210 --out matched
python -B $Z assemble matched/fit.json --out fit --execute
if (Test-Path -LiteralPath .\explode.json) { throw "Use a fresh workspace" }
Copy-Item -LiteralPath "$S/assets/explode.json" -Destination .\explode.json
python -B $Z explode .\explode.json --out spread --execute
```

`matched/fit.json` 的格式见 [示例清单](../assets/housing_fit.json)。样例座孔为 62、72、90 mm。选型时请按实际需求确认材料。上一步的 6206、6207、6210 只代表这组尺寸。每次使用空的新工作目录，不覆盖用户文件。

## 两种爆炸方式

- [自动](../assets/explode.json) 适合轴向装配。以 `axis` 指定 X、Y 或 Z。按各叶件在该方向上的包围区间排序，以跨度最大的实例为固定参照，外层先移。按 `gap_mm` 逐层错开，两侧分别复位。多件同名时以完整组件路径区分。自动布局展示组成和装配层次，不判定真实工具空间或全程碰撞。
- [指定工序](../assets/explode_spline.json) 适合沿已知直线退让。每一步给出 `label`、`members` 和 `offset_mm`。偏移量为相对上一步的世界坐标增量。成员用精确零件文件名会选中该文件的所有实例。仅移动其中一件时，先运行 `inspect`，从 `read.log` 中的 `world` 第二列取完整实例路径。步骤可重复选择同一件，单步中避免重复选择。不与自动轴向参数混用。需要旋退、特殊约束或切换锁止时按实际机构扩展。
- 供检查的输入目录为一层原生文件，装配树可多层。每次只读扫描主装、子装与零件，按局部引用复算世界矩阵，缺件、抑制、数量不符或装配路径不一致时停止。支持 2～1024 个叶件和最多 100 个自定义步骤，实际还受 SDK 与机器内存限制。
- 输出 `pack` 中的固定爆炸装配是按实际叶件另建的平铺快照，另有 STEP。原装层级、配合及子装文件保存在基版中。中望在临时自由装配中设置并回读各阶段和反向复装的矩阵。最终重新打开固定快照并比对端点。查看 `sequence.json`、`stages.csv` 和 `verified.json`，重点是实例 ID、回读数量、`max_matrix_delta` 和 `return_delta`。仅编译时第二阶段用占位实例校验模板，实际排布由第一阶段实机回读决定。
- 如只要原生爆炸装配，设 `"video":false`。视频版另生成 `Explode.mp4` 和 `Explode.png`。

## 外啮合齿轮运动片

```powershell
python -B $Z pair "$S/assets/pair.json" --out pair --execute
if (Test-Path -LiteralPath .\movie.json) { throw "Use a fresh workspace" }
Copy-Item -LiteralPath "$S/assets/movie.json" -Destination .\movie.json
python -B $Z movie .\movie.json --out moving --execute
```

[运动样例](../assets/movie.json) 与 [齿轮副](pair.md) 相配。已有其他齿轮副时复制那次生成的 `drive.json`，保留部件名、齿数、中心距和初始矩阵。将 `pack` 改为相对新配置位置的正确路径。也可直接给 `movie` 传原驱动单。两个部件要是自由组件。详见 [运动学回读](drive.md)。

`movie` 复用实际装配回读，导出 `Motion.mp4`、`Motion.png` 和 `drive.csv`。控制每步小于半个齿距，避免视频中齿轮看似静止或反转。若输入步数不足，保留所有原取样点，成倍加密并重新从中望读取。结果中的 `requested_steps` 是原步数，`frames` 为实读帧数。上限 10000 步，超过时拆分片段。时间按指定转速计算。画面中的转角标记是辅助叠加，不能作为实体特征。规定运动的位姿与干涉抽查不能替代接触动力学求解。

## 出片和检查

视频由本机中望 3D 导出各件的 STL 三角网格，回读原生组件变换，Direct3D 11 进行无窗口三维渲染，FFmpeg 编为 H.264。爆炸片在关键姿态间做平移缓入缓出，运动片逐帧使用实读矩阵。两种视频都静音，首尾停留供辨认。程序解码全片并校验帧数。

`video` 可设置 `width`（1280 或 1920）、`fps`（12～60）、`title`、`eye`（从物体指向相机，Y 向上）。爆炸片还可设 `step_s`（每步 0.25～6 s）。双端自动 Z 向拆分可取 `switch_side:true`，起始视角从 +Z 看，零件停稳后镜头转向另一端。若 `review_steps` 非空，说明部分步骤的画面变化较小，应检查遮挡、视角和位移；这只是提示，不能替代观看成片。独立回读证据在 `read.log` 和 CSV，发布示例时只带成品和验证结果，排除插件、会话令牌、日志及缓存。
