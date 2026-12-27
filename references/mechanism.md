# 多姿态间隙检查

适用于传动转角、沿轴拆卸、先旋转后退出等刚体路径。以分立 Z3PRT 副本和给定世界位姿为输入，逐点建立单层固定试装，调用中望装配回读和干涉检查。已有装配先用 `inspect` 取得实例的世界变换，按对应关系分配独立 `id`。同一零件的多个实例可以分别运动。

## 运行一对齿轮

[两轮样例](../assets/mechanism.json) 对应 [平行轴样例](../assets/pair.json) 的齿数、中心距与初相。`$S` 为技能目录。先准备 `pair/pack`，再复制配置到工作区。其他齿轮副应同步更新轴心坐标、转角、初相与轴向偏置。

```powershell
python -B "$S/scripts/zw3d.py" pair "$S/assets/pair.json" --out .\pair --execute
Copy-Item -LiteralPath "$S/assets/mechanism.json" -Destination .\mechanism.json
python -B "$S/scripts/mechanism.py" .\mechanism.json --out .\posePlan
python -B "$S/scripts/mechanism.py" .\mechanism.json --out .\poseScan --execute
```

默认仅生成计划，离线时不要求零件已备齐。检查 `plan.json` 中的 `frames`、`requested_pairs` 与 `sdk_sessions` 后使用新的输出目录。显式执行每帧依次启动两次隔离中望，先建装配，再从副本核验。三帧共六次。不得并发占用同一 CAD 会话。

## 运动定义

- `parts_dir` 指向可读源零件目录，路径相对输入文件。输出放在其外部。`components` 为 2 至 128 个有独立 `id` 的直接零件实例。给出 `file` 与可选 `xyz_mm`、`rpy_deg` 或 12 个数的行优先 3 × 4 右手刚体 `matrix`，约定与 [装配](assemble.md) 一致。
- `motions` 中每一项按 `ids` 选择一组实例。`axis` 是世界坐标中的方向，`pivot_mm` 为轴线上任意一点，`angle_deg` 按右手定则。先绕该直线旋转，再叠加世界位移 `move_mm`。多个动作按输入顺序组合。两外齿轮可按 `角度2 = -角度1 × z1 / z2` 指定转动。
- `steps` 为含起止点的均匀采样总数，范围 2 至 24。每个动作在归一化区间 `span` 内线性推进，缺省为 `[0,1]`。起止时刻都要落在采样点上。例如五帧时可先转 60°，再沿 +Z 退出 35 mm，使用下面两项动作。
- `pairs` 以两个实例 `id` 选一对。缺省检查所有组合，所有帧合计最多 4096 对次。`clearance_mm` 为最小要求，缺省 0。已知过盈可给出 `allow`，每项须含 `pair`、正数 `max_mm3` 和 `reason`。不要用允许量掩盖无法解释的穿透。

```json
[
  {"ids":["cap"],"axis":[0,0,1],"pivot_mm":[0,0,0],"angle_deg":60,"span":[0,0.5]},
  {"ids":["cap"],"move_mm":[0,0,35],"span":[0.5,1]}
]
```

## 判断结果

查看顶层 `verified.json` 的 `passed` 和 `pairs`。`min_measured_mm`、`min_index` 为可测位置中的最小间隙及帧号，`measured_count` 标明覆盖数量，`gap_change_mm` 为末帧减首帧。`peak_volume_mm3` 记录最大交叠量，`review_indices` 定位异常帧。遇到穿透、距离不足或未知值，检查对应目录的 `scan/clash.csv`、`scan/read.log` 和 `asm/pack`。检查完成但有未接受异常时退出码为 2。

通过只适用于选定实例对和离散位姿。需要进一步判断时，在间隙小、变化大或开始接触的区间缩小步长复核。计算采用指定的刚体位移，没有求解载荷、碰撞响应或连续扫掠包络。
