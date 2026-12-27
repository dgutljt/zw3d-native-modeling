# V8.3 后台耗时与隔离

沿用[原生运行条件](runtime.md)。Codex、DSH 和 WorkBuddy 均从当前技能目录调用，不用启动常驻服务。进程快照或端口归属查询失败时停止，不接管用户窗口。

同一可信任务多轮运行时，优先把每轮新目录放在同一父目录下，Zig 默认复用该处的 `.zw-zig-cache`。若各轮必须跨父目录，可在本次终端用 `$env:ZIG_GLOBAL_CACHE_DIR` 指向同一私有、可信、可写的绝对目录。换终端或完成后恢复原值。缓存不随包分发，不要复用来自外部项目的编译产物。模型参数、工作目录、身份令牌和入口名写入本次插件，每次都重新编译。适合合批的操作优先沿用现有批处理入口。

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
