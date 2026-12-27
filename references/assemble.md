# 在新目录中生成原生装配

`assemble` 接受自包含的单零件 `.Z3PRT`，用文件清单生成一层或多层 `.Z3ASM`。重复引用同一个文件即可放入多份实例。已有装配的核查用 `inspect`，保留原有装配关系的改名用 `rename`。

## 两层轴套示例

在可写的工作目录运行，`$S` 指向技能目录。每个 `--out` 都用尚未创建的新目录。

```powershell
python -B "$S/scripts/zw3d.py" turn "$S/assets/sleeve.json" --out .\sleeve01 --execute
Copy-Item -LiteralPath "$S/assets/assemble.json" -Destination .\sleeve01\assemble.json
python -B "$S/scripts/zw3d.py" assemble .\sleeve01\assemble.json --out .\asm01 --execute
```

第一步生成轴套，第二步让清单与轴套所在的 `pack` 文件夹同级。第三步先建 `Pair.Z3ASM`，再将它插入 `Main.Z3ASM` 两次。根装配共有四件轴套。仅检查清单和复制零件时省略 `--execute`，实际建模请另选新目录。

## 清单

- `parts_dir` 是零件目录。相对路径从清单所在文件夹解析，省略时取清单所在文件夹。
- `root` 是根装配文件名。`assemblies` 逐一列出装配 `file` 和非空的 `components` 数组。定义顺序不限，所有子装配都要从根可达，禁止循环引用。
- 组件 `file` 只填文件名和扩展名。`.Z3PRT` 来自零件目录，`.Z3ASM` 必须在本清单内定义。避免大小写冲突和外部依赖。一个零件只需提供一份文件。
- 每个组件的位置都相对直接父装配。`xyz_mm` 给出局部原点在父坐标系中的坐标，单位 mm。`rpy_deg` 按右手规则给出绕 X、Y、Z 的角度，主动旋转矩阵为 `Rz · Ry · Rx`。省略时取零向量。
- 已知刚体变换时，可单独提供 `matrix`，按行展开为 `[r00,r01,r02,x,r10,r11,r12,y,r20,r21,r22,z]`。旋转部分须正交且行列式为 +1。不可与 `xyz_mm` 或 `rpy_deg` 混用。

## 装配关系

使用 `lock` 或 `journal` 时，本级第一个组件必须为固定基准。纯姿态装配可用 `free`，也可把第一件设为自由组件。

| 值 | 原生关系 | 用途 |
|---|---|---|
| `free` | 无约束 | [齿轮运动回读](drive.md)用两只自由组件，位置与角度由脚本设置 |
| `fixed`（默认） | 固定到父装配 | 已知安装位姿 |
| `lock` | 与本级第一件刚性锁定 | 保持相对位置，解除基准固定后可整体移动 |
| `journal` | 与本级第一件同轴并限定端面 | 保留绕轴转动，双方均须为本级直接零件 |

`journal` 要求另给 `mate`。下例只说明选面参数，换用实际零件尺寸，并将组件预置到满足约束的位置。

```json
{
  "file": "套筒.Z3PRT",
  "mode": "journal",
  "xyz_mm": [0, 0, 20],
  "mate": {
    "base": [20, 20, 50, 20],
    "moving": [20, 0, 30, 0],
    "gap_mm": 0,
    "axis_same": true,
    "plane_same": false
  }
}
```

`base` 和 `moving` 分别在基准件和当前组件的自身坐标系中指定 `[圆柱直径, 柱面最低 Z, 柱面最高 Z, 端面 Z]`，单位 mm。仅适用于单实体、圆柱轴线重合于局部 Z 轴、端面垂直于该轴的简单几何。必须能唯一确定两面。`axis_same` 和 `plane_same` 对应中望约束方向是否相同，依模型中两组面的方向填写。`gap_mm` 为 0 时端面重合，大于 0 时设置距离。预置位置应已满足设计尺寸，求解后位置漂移会触发复核失败。

将示例清单换成 [journal.json](../assets/journal.json) 可复现同轴配合。两只轴套选 Ø20 通孔，第一只 Z=38 的端面与第二只 Z=0 的端面贴合。重开后核对第二件有两个配合，保留绕轴的自由度。

## 结果与复核

`pack` 保留复制的原生零件、全套装配和各装配的 STEP。先看 `verified.json` 中的主装配名、零件数量和最大矩阵偏差。工具在保存后清理当前作业缓存，重开各层装配，核对组件引用路径、约束状态、局部矩阵和根坐标系下的实例矩阵。零件原件和副本还会核对文件摘要。复制成果时整包保留同级文件，移动后再执行 `inspect`。这些检查用于验证装配关系和位置，干涉、强度和运动范围需要分别检查。

```powershell
python -B "$S/scripts/zw3d.py" inspect .\asm01\pack --root Main.Z3ASM --out .\inspect01 --execute
```
