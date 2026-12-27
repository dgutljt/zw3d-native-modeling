# 短时复用中望 3D

适合本机接连几轮建模，等本轮回读通过后再决定下一条指令。先按[三端调用](clients.md)确认解释器和技能目录，按[运行要求](runtime.md#每次原生执行)核实授权、可信副本、短路径和空闲环境。已有中望或 8000 端口被占用时停止。宿主须能保持同一个前台子进程的标准输入、输出。无法保持输入时，已知多步可用 [--then](batches86.md)。短会话启动时先核实后台身份、端口和启动通知，收到通知后用只读回调确认可用。通知缺失时沿用固定等待，探测失败时停止。宿主退出前不启动另一作业。

## 启动

在可写的短工作目录中运行。下例的 `Py` 和 `S` 分别为可信 64 位 Python 3.11+ 和本包根目录的绝对路径。`--host` 按来源填 `codex`（默认）、`workbuddy` 或 `dsh`，仅作标记。控制器留在前台，中望在私有桌面后台运行。

~~~python
import json, subprocess
from pathlib import Path

p = subprocess.Popen(
    [Py, "-I", "-B", "-X", "utf8", str(Path(S)/"scripts/session.py"),
     "--host", "codex", "--idle", "180"],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")

def receive():
    line = p.stdout.readline()
    if not line:
        raise RuntimeError("回执中断，核对本次日志和进程")
    return json.loads(line)

def request(message):
    p.stdin.write(json.dumps(message, ensure_ascii=True) + "\n")
    p.stdin.flush()
    return receive()

ready = receive()
~~~

收到 `event=ready` 且 `ok=true` 后才能提交。此时还未启动中望。每次会话最多 20 轮，`--idle` 为等待下一条输入的秒数，默认 180，取 1 至 600。标准输入和输出各用一行 UTF-8 JSON 表示一条消息。

## 每次只发一条

`argv` 直接填 [client.py](clients.md) 中分隔符 `--` 后的参数，每个参数一个字符串。省略 `--execute` 可预览。执行时显式指定新的 `--out` 目录。禁止传 DLL、脚本、`--then` 或 `--compile`。

1. 先发 `request({"argv":["--parametric","--out","r1","--execute"]})` 新建[止口盘](drive83.md)。
2. 看完首轮成功回执，需要改中心孔时再发 `request({"argv":["--next","r1","--say","中心孔改为34","--out","r2","--execute"]})`。
3. 核对第二轮结果后，如决定重建为八孔，再发 `request({"argv":["--parametric","--next","r2","--set","孔数=8,首角=22.5","--rebuild","--out","r3","--execute"]})`。

每次等 `event=result` 且 `ok=true`，读 `text` 核实结果。对照 `round`、`jobs` 和 `pid`。只有 `jobs>0` 的轮次实际调用了中望，这些轮次的 PID 应相同。预览、沿用未变尺寸和命中已有记录可能返回 `jobs=0`。续改显式传最近成功目录，另建独立零件可省去 `--next`。每轮只从成功目录的 `pack` 取件。

## 支持范围

可从 `--parametric`、`--path`、`--select`、`--resume`、`--locate`、`--next`、`--turn`、`--hybrid`、`--family`、`--module`、`--design`、`--compact`、`--say`、`--make`、`--direct`、`--index` 或可信零件副本路径进入。实际执行限本包的独立原生任务。核对日志时，允许的模式为 `select84`、`feature_batch`、`seat83`、`locate83`、`drive83`、`path83`、`turn`、`quick_batch`、`direct_edit`、`hybrid`、`config82`、`feature_fields`、`features`、`edit`。其他任务先退出再按独立流程办理。

## 退出与失败

正常结束发 `closed = request({"op":"close"})`。也可调用 `p.stdin.close()`，再用 `receive()` 读取退出回执。单轮失败、空闲超时或满 20 轮时自动关闭。此时停止提交，用 `receive()` 读到 `event=closed` 为止。核对退出回执的 `ok` 和 `p.wait()` 返回值。正常结束返回 0，任务或关闭失败返回 1。换端先完成退出，再从成功目录续改，其他进程不能接入此会话。

失败轮不作续改基版。查各轮 `guard.log`、`read.log` 和 `verified.json`。只有首次原生作业下的 `_host/guard.log` 记录整次会话的启动和 `exit confirmed`。退出未确认时保留 PID 和日志，停止重试，不强杀进程、不清空插件目录。日志、凭证和 DLL 留在本机。

若 `feature_batch` 执行失败，控制器会先核对本轮回调与任务 DLL 归还，再关闭宿主。只有确认退出并释放资源后，本轮 `guard.log` 末行才会包含 `failed task host exit confirmed`、PID 和任务名。这条记录只证明失败任务已收尾。使用 `--resume` 时另开控制器，按恢复入口核验检查点，不能把失败件当成已验收件。
