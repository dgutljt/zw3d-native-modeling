# 批量中文化与装配引用

适用于同一文件夹、每个文件单根、外部零件和子装配均完整的 Z3PRT / Z3ASM。使用独立工作区，不移动或改名原件。图纸、STEP、外部库和其他文件不在本命令的改名范围内。

## 示例

先用 [装配示例](assemble.md) 生成 `asm01/pack`。在其旁边放置 [rename.json](../assets/rename.json)。`source` 和 CSV 路径均相对于 JSON 所在目录解析。若含装配，`root` 要写原来的主装文件名和扩展名。

```powershell
Copy-Item -LiteralPath "$S/assets/rename.json" -Destination .\asm01\rename.json
python -B "$S/scripts/zw3d.py" rename .\asm01\rename.json --out .\zh-plan
python -B "$S/scripts/zw3d.py" rename .\asm01\rename.json --out .\zh-run --execute
```

`mapping` 可填旧名到新名的映射对象，也可填 UTF-8 CSV 文件路径。CSV 首行为 `old,new`，每行对应一个文件，例如 `Pair.Z3ASM,Pair_双套组件.Z3ASM`。一个文件有多次装配实例时只写一行。未列出者保留旧名。建议保留件号与规格标识。新名不得重名、与另一旧名冲突、含路径或变更文件类型。主名应在本机代码页 63 字节以内。默认 `require_chinese` 为 true，要求全部目标含汉字。仅部分中文化时可设 false。

## 验收

- 离线阶段检查清单，生成带原件哈希的计划、完整 `mapping.csv` 和独立原生副本。确认内容再执行。运行条件见[运行与隔离](runtime.md)。
- 执行分三个独立中望会话。先在 `before` 读取基准。在 `stage` 内按子装到总装处理，每个直接父装配使用独立副本，让中望 SDK 更新文件、根和相关引用。最后复制至 `after`，逐件重新打开。若改名件同时出现在同一父级的直接和间接层次，模板会拒绝，需按实际引用专门处理。
- 复核文件集合、引用路径、根和实例显示、配合、变量、特征及世界矩阵，并验证源件哈希。检查三个目录的 `guard.log` 和 `read.log`。只交付已生成 `verified.json` 的最终 `pack` 和映射表。若回读出现自定义实例显示名与新主名不一致，按项目规则显式处理后再验。
- 需比较已移交的压缩包时，在独立目录解压，运行[迁移检查](migration.md)。禁止用文件管理器或脚本直接改装配零件文件名。
