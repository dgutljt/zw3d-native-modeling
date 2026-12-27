"""Foreground JSON-lines driver for short, independent, serial client.py calls."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
if sys.path[:1] != [str(HERE)]:
    sys.path.insert(0, str(HERE))

import client
import native
from session_bridge import Session


ENTRIES = frozenset(("--do", "--on", "--append", "--plate", "--parametric", "--path", "--select", "--resume", "--locate", "--next",
                     "--turn", "--hybrid", "--family", "--module", "--design", "--compact",
                     "--say", "--make", "--direct", "--index", "--dxf"))
LIMIT = 65536


def read_lines(fd, inbox):
    """Blocking pipe reads stay off the desktop/mutex owner thread."""
    data = b""
    try:
        while True:
            chunk = os.read(fd, 4096)
            if not chunk:
                if data:
                    inbox.put(ValueError("Incomplete JSON line"))
                inbox.put(None)
                return
            data += chunk
            while b"\n" in data:
                line, data = data.split(b"\n", 1)
                if len(line) > LIMIT:
                    raise ValueError("Request too long")
                inbox.put(line.decode("utf-8"))
            if len(data) > LIMIT:
                raise ValueError("Request too long")
    except Exception as exc:
        inbox.put(exc)


def request(message, *, live_start=False, batch_final=False):
    native.check(isinstance(message, dict) and set(message) == {"argv"},
                 "Expected argv or a close request")
    argv = message["argv"]
    native.check(isinstance(argv, list) and 1 <= len(argv) <= 512 and
                 all(isinstance(v, str) and v and "\0" not in v for v in argv), "Invalid argv")
    native.check(argv[0] in ENTRIES or not argv[0].startswith("-"), "Unsupported session entry")
    if batch_final:
        # Set only by the local batch controller. No user JSON option enables it.
        import batch98
        native.check(not live_start,"Unexpected overlapping controllers")
        batch98.merged99(argv)
    elif argv[0]=="--dxf":
        import live84
        native.check(live84.dxf_options(argv, session=True), "Expected a single DXF part")
    blocked = {"--compile", "--sketch", "--", "--dll", "--plugin"}
    if live_start:
        # Only live84 can request this path. The output and execution suffix is
        # still supplied by that controller, never by a phrase or a JSON client.
        import live84
        native.check(len(argv)>3 and argv[-3]=="--out" and argv[-1]=="--execute"
                     and live84.merged(argv[:-3]), "Expected a live final-only opening")
        live84.first(argv[:-3])
    elif not batch_final:
        blocked.add("--then")
    native.check(not any(v.split("=", 1)[0] in blocked
                         or v.casefold().endswith((".dll", ".exe", ".py", ".cmd", ".bat", ".ps1"))
                         for v in argv), "Use one independent client command")
    out = None
    if "--execute" in argv:
        native.check(argv.count("--execute") == 1 and argv.count("--out") == 1
                     and argv.index("--out") + 1 < len(argv)
                     and not any(v.startswith("--out=") for v in argv),
                     "Use --execute with one explicit --out directory")
        out = Path(argv[argv.index("--out") + 1]).absolute()
        native.check(out.resolve() == out and not os.path.lexists(out),
                     "Use a new output directory without links or ..")
    return argv, out


def invoke(controller, host, message, capture, *, allow_choice=False, config=None, live_start=False, batch_final=False):
    if live_start:
        native.check(controller.round==0 and not controller.host.pid,
                     "A combined opening is only valid on the first live turn")
    argv, out = request(message,live_start=live_start,batch_final=batch_final)
    controller.begin(out)
    with native.foreground(controller), redirect_stdout(capture), redirect_stderr(capture):
        rc = client.main(["--host", host, *(["--config", str(config)] if config else []), "--", *argv])
    # Only a clean unmodified trial with a validated record can continue after
    # a declined selection. A failing plugin or cleanup must end the session.
    ask = False
    if (allow_choice and rc == 2 and out is not None and controller.jobs and
            not controller.failed and (out / "select84.json").is_file() and
            not (out / "pack").exists()):
        from select84_io import source
        record = source(out)[-2]
        ask = record["status"] in ("ambiguous", "missing") and record["slot"] == "trial"
    native.check(ask or rc in (None, 0), "Client failed")
    controller.finish()
    return ask


def emit(event, **fields):
    print(json.dumps(dict(event=event, **fields), ensure_ascii=True, separators=(",", ":")), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--host", choices=client.HOSTS, default="codex")
    parser.add_argument("--config", type=Path, help="三端私有配置绝对路径")
    parser.add_argument("--idle", type=int, default=180)
    parser.add_argument("--brief", action="store_true", help="UTF-8 逐行短回执，输入仍为 JSON 行")
    opts = parser.parse_args(argv)
    if opts.brief:
        import brief85
        from replies86 import Replies
        replies = Replies()
    if not 1 <= opts.idle <= 600:
        parser.error("--idle must be 1..600 seconds")
    inbox = queue.Queue(maxsize=1)
    controller = Session()
    threading.Thread(target=read_lines, args=(sys.stdin.fileno(), inbox), daemon=True).start()
    reason, failure = "limit", False
    try:
        if opts.brief:
            brief85.send("READY")
        else:
            emit("ready", ok=True, host=opts.host, idle=opts.idle, pid=None)
        for index in range(1, 21):
            try:
                line = inbox.get(timeout=opts.idle)
            except queue.Empty:
                reason = "idle"
                break
            if line is None:
                reason = "eof"
                break
            start = time.monotonic()
            capture = StringIO()
            ask = False
            error = ""
            message = None
            try:
                if isinstance(line, Exception):
                    raise line
                message = json.loads(line)
                if message == {"op": "close"}:
                    reason = "close"
                    break
                ask = invoke(controller, opts.host, message, capture, allow_choice=opts.brief, config=opts.config)
            except (Exception, SystemExit) as exc:
                error = (str(exc) or type(exc).__name__)[:500]
                reason, failure = "failure", True
            if opts.brief:
                args = message.get('argv', []) if isinstance(message,dict) and not error else []
                brief85.send(replies.result(args, capture.getvalue(), index, error=error, ask=ask))
            else:
                emit("result", ok=not failure, round=index, pid=controller.host.pid,
                     jobs=controller.jobs if controller.round == index else 0,
                     ms=round(1000*(time.monotonic()-start)), text=capture.getvalue().strip()[:3000],
                     error=error)
            if failure:
                break
    except (KeyboardInterrupt, BrokenPipeError):
        reason, failure = "interrupted", True
    finally:
        close_error = ""
        try:
            controller.close()
        except (Exception, KeyboardInterrupt) as exc:
            close_error = (str(exc) or type(exc).__name__)[:500]
            failure = True
        if opts.brief:
            brief85.send("CLOSE_ERR " + close_error if close_error else replies.closed(reason))
        else:
            emit("closed", ok=not close_error, pid=controller.host.pid, reason=reason, error=close_error)
    return int(failure)


if __name__ == "__main__":
    sys.exit(main())
