# 试用、安装、升级和卸载

**只想试用**时，解压运行 ZIP，按[入门说明](README.md)直接指定新版本的 `scripts/client.py`。保留旧目录。首次试用时用 `--check --require offline` 确认版号和路径。

**已有安装**时，建议先在一个客户端试用。需要让客户端长期自动发现新版，再选择以下操作。不能接触本地文件系统的聊天界面无法运行这些命令。

## 选择一个客户端

在可信的完整源码目录中执行。运行 ZIP 不含升级工具。`$Py` 为已核实的 64 位 Python 3.11+ 路径。使用同一发布版本的源码和运行包。下面从完整源码本身读取已核对的运行文件，`--source` 也接受已解压运行包内含 `SKILL.md` 的目录。

~~~powershell
$Py = 'C:\Tools\Python312\python.exe'
$manage = (Resolve-Path '.\tools\manage_skill.py').Path
& $Py -I -B -X utf8 $manage --host dsh --source .
~~~

默认只读预览。`--host` 取值与固定安装位置如下。

| 客户端 | 目录 |
|---|---|
| `codex` | `$HOME\.codex\skills\zw3d-native-modeling` |
| `workbuddy` | `$HOME\.workbuddy\skills\zw3d-native-modeling` |
| `dsh` | `$HOME\.dsh\skills\zw3d-native-modeling` |
| `claude`（Claude Code） | `$HOME\.claude\skills\zw3d-native-modeling` |
| `cursor` | `$HOME\.cursor\skills\zw3d-native-modeling` |

以上均为默认用户目录。自定义目录、项目级安装或其他客户端共享目录不由此工具管理。先在[客户端检查同名技能](references/clients.md#避免误用旧包)，避免重复安装。

确认版本、目标目录和工具来源后，停止该端正在进行的技能任务。从安装目录以外执行，确保有足够空间保留旧版。

~~~powershell
& $Py -I -B -X utf8 $manage --host dsh --source . --apply dsh
~~~

只有重复指定相同的客户端才执行。每次只处理一个目录。保留备份编号，重新加载该端技能，核对实际使用的版号。工具按运行文件清单和指纹匹配，支持空目标，以及已登记且未改动的 V5、V8.6、V8.6.1、V8.7、V8.8、V8.9、V9.0、V9.1、V9.2、V9.3、V9.4、V9.5、V9.6、V9.7、V9.8、V9.9、V10.0、V10.1 和 V10.1.1。未知版本、额外文件、目录链接、配置异常或占用可能导致拒绝。先核实原有修改和自定义内容，勿强行覆盖。

已识别的 `local-tools.json` 随原安装保留并复制到新版。它只属于本机，不应放进发布包。原有共享配置继续独立生效。若要新增或更换本机工具，另见[配置助手](references/clients.md)。

## 卸载某一端

下例只处理 Cursor。第一行预览，确认后再用第二行把已识别的安装移到备份目录。共享工具配置、项目中的副本和其他端的安装保留。停用后若仍能看到该技能，请核对客户端加载的实际路径。

~~~powershell
& $Py -I -B -X utf8 $manage --host cursor --uninstall
& $Py -I -B -X utf8 $manage --host cursor --uninstall --apply cursor
~~~

## 退回原版本

安装、升级和卸载均会给出回滚编号。首次安装的回滚会移走该端安装。卸载的回滚要求该端目录仍未被重新占用。将下面的 `dsh` 换成原操作的客户端名。

将示例编号换成上一步实际显示的 16 位备份编号。先预览，确认客户端和版本后再运行第二条。

~~~powershell
$backup = '0123456789abcdef'
& $Py -I -B -X utf8 $manage --host dsh --rollback $backup
& $Py -I -B -X utf8 $manage --host dsh --rollback $backup --apply dsh
~~~

备份在 `$HOME\.zw3d-native-modeling\backups` 下分端保存。当前版本或原备份变动时回滚会停止。回滚不会删除退出使用的版本。过程中若断电或出现操作锁，请先核对安装目录、备份和回滚记录，避免重复移动。不要把备份传到公共仓库。

## For maintainers

Use the complete, trusted source checkout. First preview with `python -I -B tools/manage_skill.py --host dsh --source .`. Review the exact destination before repeating the client name with `--apply dsh`. Keep the backup ID for `--rollback`. Close active jobs before applying a change. An interrupted filesystem operation may require manual recovery. Never distribute local device settings.
