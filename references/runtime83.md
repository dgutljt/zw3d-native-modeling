# V8.3 后台耗时与隔离

沿用[原生运行条件](runtime.md)。Codex、DSH 和 WorkBuddy 均从当前技能目录调用，不用启动常驻服务。进程快照或端口归属查询失败时停止，不接管用户窗口。

## 跨作业复用 Zig 缓存

Zig 首次编译可能要生成运行库。默认把 `.zw-zig-cache` 放在原生任务的父目录，同一任务的后台宿主沿用该位置。

- 单步作业 `A`、`B` 如果直接在同一目录下编译，可以共用父目录的缓存。
- `--then` 或 `--live` 一般在 `A/r01` 等子目录编译，缓存会落在 `A/.zw-zig-cache`。另起作业 `B` 可能重新生成运行库。只建末版时也可能经过 `history` 或 `_replay`，一次作业可能涉及多个缓存目录。

**可选做法**　让同一台电脑上的 Codex、WorkBuddy、DSH 每次调用时都显式指定同一个专用缓存。首次在本机私有位置新建空目录，确保只有本人可写。已有自己管理的可信专用缓存可直接指定。请与技能目录和作业目录分开存放，使用无链接、无重定向的本机绝对路径。不要使用他人发来的项目目录、共享可写路径或来源不明的编译产物。

~~~powershell
# 仅首次新建。若已有同名目录会停止，请先核实来源或另选路径
$ZwCache = (New-Item -ItemType Directory -Path (Join-Path $HOME '.zw-zig-013') -ErrorAction Stop).FullName
~~~

换终端后，把 `$ZwCache` 设为先前确认的绝对路径。将 `--zig-cache` 放在建模分隔符 `--` 之前。按[首次使用要求](runtime.md#首次使用或换机)设置 `$Py` 和 `$entry`，先核对工具与目录。

~~~powershell
& $Py -I -B -X utf8 $entry --host codex --zig-cache $ZwCache --check
~~~

检查只确认文件和目录可定位，不能证明目录归属、内容可信或有写入权限。按[原生执行要求](runtime.md#每次原生执行)获得授权后，在可信工作目录运行。将宿主名换为当前客户端，每次指定新的输出目录。

~~~powershell
& $Py -I -B -X utf8 $entry --host workbuddy --zig-cache $ZwCache --lean -- --brief --do "新建原生止口盘" --then "中心孔改为34" --step --out .\试盘 --execute
~~~

`--zig-cache` 只传给本次任务中的 Zig 编译进程。可与 `--lean`、已有工具配置或临时工具路径同用。遇到当前进程已指定不同的 `ZIG_GLOBAL_CACHE_DIR` 时会停止。先核对现有值，若其来源可信且希望沿用，省略参数即可。

保留专用目录供后续作业使用。程序不会创建所指定的目录、修改系统设置、迁移旧缓存或把缓存放入交接包。`--lean` 仅精简本次会话的预编译头副本。每次任务仍按模型、工作目录和身份令牌独立编译插件。

## 只看本次耗时

以下命令只读指定 SDK 子作业的本地日志，不展开模型参数和回读明细。两行的 `total` 单位均为毫秒，不包括规划、结果核验和导出后的处理。

~~~powershell
Select-String -LiteralPath "$Job/compile.log","$Job/guard.log" -Pattern 'elapsed_ms ' |
    ForEach-Object { $_.Line }
~~~

- `compile.log` 的 `prepare` 包含准备源码和工具定位，`zig` 是本次编译与链接。首次编译可能额外创建公共运行库。
- `guard.log` 的 `queue` 是等待互斥锁，`startup` 到确认进程与归还插件，`listener` 到端口归属确认，`settle` 在单次执行或会话未获通知时保留 6 秒。SDK 的 `ZW_APPLICATION_STARTED` 只声明启动通知，没有保证远程命令可用。
- `dispatch_ack` 包括复查身份、发送和观察到回调的时间。若远程调用阻塞，也包含其间的建模时间。`until_exit` 到退出与端口清理确认。两者不能直接当作纯建模用时。

耗时记录不能证明模型通过。若提前失败，阶段记录可能缺失。仍需核对原生回调、退出、回读末行及业务验收。用 `ZW3D_QUEUE_SECONDS` 排队时，`queue_seconds` 保留在插件归还记录后，便于沿用历史验收规则。

## 首轮就绪确认

独立后台会话 session.py 和 --live 默认启用 `ZW3D_HOST_READY=probe`。排查中望版本差异时，可在本次入口进程设置环境变量 `ZW3D_HOST_READY=wait` 恢复固定等待。普通单次原生执行不变。

- 首轮须核实独占的后台进程、身份、私有桌面、归还插件和监听端口。收到中望启动通知后，使用同一个已认证的会话通道执行一次只读就绪探测。实际进入回调且当前没有活动文档，复查进程及端口后才能开始建模。
- 未能注册或未收到启动通知时保留完整等待。回调返回异常、身份不符、进程结束或端口已改变时，不提交建模任务。
- 查看首轮的 `_host/guard.log`。`startup_notice observed` 表示收到通知，`ready_probe acknowledged` 表示探测机制生效，`startup_notice full_wait` 表示沿用原等待。用 `settle` 比较等待用时，完整任务耗时仍包含首次编译、原生执行和退出。探测不消耗建模轮次。
