# 原生零件配置与多规格试装

用 `quick.py --family` 管理一个零件内的多个尺寸规格。只接受无外部引用、单实体的原生零件副本和独立的毫米变量。先核对变量实际驱动的几何，尤其是经过直接编辑的零件。半径变量按半径填写。换特征数量、抑制、公式或修改已有装配请另选相应功能。

下面按本机 PowerShell 演示。把 `$q` 指向当前目录下的 `scripts/quick.py`。省略 `--execute` 只预览数据，无法确认驱动是否存在。各端也可通过[本地入口](clients.md)在 `--` 后传入从 `--family` 开始的同一组参数。

~~~powershell
python -B $q --family --source .\止口盘.Z3PRT --rows "D32:centerD=32;D34:centerD=34;D36:centerD=36" --active D34 --place "D32@0;D36@160" --out 盘1 --execute
python -B $q --family --next 盘1 --rows "D38=D36:centerD=38" --active D38 --out 盘2 --execute
~~~

多列可缩写。下面的驱动名仅对应示例轴套的外半径、长度和内半径，其他零件以实际变量名为准。

~~~powershell
python -B $q --family --source .\轴套_D20.Z3PRT --cols bR01,bZ02,bR03 --rows "S20:15,30,10;S25:17.5,37.5,12.5;S30:20,45,15" --active S25 --out 套1 --execute
python -B $q --family --next 套1 --rows "S25:bZ02=38;S35:22.5,52.5,17.5" --place "S25@0;S35@100" --out 套2 --execute
python -B $q --family --next 套2 --focus S25
python -B $q --family --next 套2 --drop S20 --active S35 --out 套3 --execute
~~~

- 续改时已有行只写变化的列。新行给全值，或写 `新名=已有名:列=值` 复制后改值。复制得到独立行。配置名与变量名用简短的文字、数字、下划线或连字符。
- `--active` 指定保存时选中的配置。省略时沿用上一轮或首行。只切换时可省去 `--rows`。
- `--focus` 只从上轮结果读取一个规格，列出前八项驱动和包围尺寸，不启动中望。回执中的数量只统计本系列的命名规格，中望还会保留系统默认配置。
- `--place` 生成一份新固定试装，各实例引用同一零件的指定配置。位置用 `配置名@X,Y,Z`，未给的尾部坐标补零。续改自动沿用，传 `--place -` 取消。位置和间距由调用者指定。
- `--drop` 可给逗号分隔的多个配置名。它用本系列留存的初始种子重建剩余配置，内部标识可能改变。移除当前或引用中的配置时要同时改选当前配置和试装方案。
- 原件保持不变。每轮使用新目录。交付整个 `pack`，继续编辑需保留完整作业目录的 `source`、`family.json` 和 `pack`。手工修改后不要套用旧清单。
- 成功后 `verified.json` 记录重开后逐项激活的驱动数值、实体体积与包围尺寸、配置实例及位置。体积与包围尺寸只能辅助识别变化，孔深、槽底等仍需按改动目标判断。
