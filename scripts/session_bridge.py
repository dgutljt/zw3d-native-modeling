"""One controller, one host handle and one single-use task slot. No file/socket RPC."""
from pathlib import Path
import hmac
import mmap
import os
import re
import secrets
import struct
import time

import native as n
from session_host import Host

MODES = frozenset(("append85", "drive83", "seat83", "select84", "locate83", "path83", "turn",
                   "feature_batch", "feature_fields", "features", "edit", "quick_batch",
                   "direct_edit", "config82", "hybrid"))
# Matches assets/session_host.cpp. First DWORD is published last.
_REQUEST = struct.Struct("<III16s41s160s32s")
_IDLE, _READY, _RUNNING, _DONE, _FAILED, _CLOSING = range(6)


class _TaskFailed(RuntimeError):
    """The callback returned failure and the host confirmed FreeLibrary."""


class Session:
    def __init__(self):
        self.host = Host()
        self.channel = secrets.token_hex(32)
        self.slot = self.pending = self.out = None
        self.seq = self.jobs = self.round = 0
        self.failed = self.closed = False
        self.close_error = None

    def begin(self, out):
        n.check(not self.closed and not self.failed and not self.pending, "Session unavailable")
        if self.host.pid:
            self.host.verify()
        self.out = out
        self.round += 1
        self.jobs = 0

    def check_build(self, run, mode):
        n.check(not self.failed and not self.closed and self.pending is None and mode in MODES,
                "Not an independent session action")
        n.check(self.out and run.is_relative_to(self.out) and run.is_dir() and run.resolve() == run
                and run.drive == Path(os.environ["APPDATA"]).drive,
                "Session needs explicit --execute --out and a new local directory on the APPDATA drive")
        n.check(not os.path.lexists(run/"read.log") and not os.path.lexists(run/"guard.log"),
                "Unexpected prior task records")

    def register(self, run, mode, job):
        self.check_build(run, mode)
        self.pending = run, mode, job

    def finish(self):
        n.check(not self.pending and not self.failed, "Pending or failed native task")
        if self.host.pid:
            self.host.verify()

    def _start(self, run, z):
        root = run / "_host"
        root.mkdir()
        job = n.build_host(root)
        n.check(job[0] == z, "SDK changed during build")
        self.slot = mmap.mmap(-1, 304, tagname="Local\\ZWSession_" + self.channel[:32])
        n.check(not any(self.slot[:]), "Unexpected session mapping")
        if os.getenv("ZW3D_HOST_READY","probe") == "probe":
            self.host.start(root, *job, self.channel, notice=lambda:self.slot[301],
                            probe=lambda:self._send(3))
        else:
            self.host.start(root, *job, self.channel)

    def _send(self, action, name="", token="", run="", expected=""):
        self.host.verify()
        n.check(self.slot[0] in (_IDLE, _DONE, _FAILED), "Previous callback not settled")
        self.seq += 1
        data = _REQUEST.pack(self.seq, self.host.pid, action, name.encode("ascii"),
                             token.encode("ascii"), str(run).encode("mbcs"), bytes.fromhex(expected))
        mac = hmac.digest(self.channel.encode("ascii"), data, "sha256")
        self.slot[:301] = bytes(8) + data + mac
        self.slot[0] = _READY
        self.host.dispatch(lambda: self.slot[0] in (_RUNNING, _DONE, _FAILED, _CLOSING))
        end = time.monotonic() + 300
        while self.slot[0] == _RUNNING:
            n.check(self.host.live() and time.monotonic() < end, "SDK callback lost or timed out")
            time.sleep(.1)
        state, code = struct.unpack("<II", self.slot[:8])
        n.check(self.slot[8:301] == data + mac, "Session request changed during callback")
        error = f"SDK callback incomplete (state={state}, code={code}); see guard.log and read.log"
        if action == 1 and state == _FAILED and code == 17:
            raise _TaskFailed(error)
        n.check(code == 0 and state == (_CLOSING if action == 2 else _DONE), error)

    def _dispatch_task(self, run, name, token, dll, expected, record):
        staged = self.host.run / dll.name
        dll.rename(staged)
        try:
            n.check(staged.resolve() == staged and n.digest(staged) == expected,
                    "Staged task changed")
            self._send(1, name, token, run, expected)
        except BaseException as exc:
            record("callback failed", str(exc)[:300])
            raise
        finally:
            n.check(staged.resolve() == staged and n.digest(staged) == expected,
                    "Task changed; cannot restore automatically")
            staged.rename(dll)
            returned = (not os.path.lexists(staged) and dll.resolve() == dll
                        and dll.stat().st_nlink == 1 and n.digest(dll) == expected)
            record("temporary task returned", returned)
            n.check(returned, "Task return not confirmed")

    def _confirm_failed_batch(self, log, name, token, record):
        # Only reached for code 17 after the staged task was returned intact.
        pid = self.host.pid
        self.host.verify()
        n.check(log.resolve() == log and log.stat().st_nlink == 1
                and n.session_status(log, name, pid, token) == (True, True),
                "Failed task identity not confirmed")
        with log.open(encoding="mbcs") as stream:
            lines = stream.readlines()
        n.check(lines[:2] == [f"session\t{name}\t{pid}\t{token}\n", f"begin\t{name}\n"]
                and lines[-1] == "end\t1\n"
                and not any(line.split("\t", 1)[0] in ("session", "begin", "end")
                            for line in lines[2:-1]), "Incomplete failed task log")
        self.close()
        record("failed task host exit confirmed", pid, name)

    def execute(self, run, z, name, token, dll, expected):
        item, self.pending = self.pending, None
        self.failed = True  # cleared only after the task, unload and readback all match
        n.check(item and item[0] == run and item[2] == (z, name, token, dll, expected),
                "Not the pending local build")
        mode = item[1]
        log = run / "read.log"
        n.check(not self.closed and run.resolve() == run and dll == run / (name + ".dll")
                and re.fullmatch(r"ZT[0-9a-f]{12}", name) and re.fullmatch(r"[0-9a-f]{40}", token)
                and dll.resolve() == dll and dll.stat().st_nlink == 1 and n.digest(dll) == expected
                and not os.path.lexists(log), "Unexpected task files")
        phases = n.Phases()
        if not self.host.pid:
            self._start(run, z)
        host = self.host
        n.check(z == host.z, "Different SDK in session")
        host.verify()
        phases.mark("host")
        staged = host.run / dll.name
        n.check(not os.path.lexists(staged) and not os.path.lexists(log), "Task slot occupied")
        with (run / "guard.log").open("x", encoding="utf-8") as guard:
            def record(*args):
                print(time.strftime("%Y-%m-%d %H:%M:%S"), *args, file=guard, flush=True)
            record("session", host.pid, host.name, "round", self.round, "task", name, mode)
            host.record("task", self.round, name, mode, run, expected)
            try:
                self._dispatch_task(run, name, token, dll, expected, record)
            except _TaskFailed as original:
                if mode == "feature_batch":
                    try:
                        self._confirm_failed_batch(log, name, token, record)
                    except Exception as exc:
                        original.add_note(f"Failed batch not sealed: {exc}")
                raise
            phases.mark("callback")
            host.verify()
            n.check(log.resolve() == log and n.session_status(log, name, host.pid, token) == (True, True),
                    "No matching task callback")
            with log.open(encoding="mbcs") as stream:
                lines = stream.readlines()
                n.check(lines and lines[-1] == "end\t0\n", "Incomplete task log")
                rows = [line.rstrip("\n").split("\t") for line in lines]
            n.check(rows[:2] == [["session", name, str(host.pid), token], ["begin", name]]
                    and rows[-1] == ["end", "0"]
                    and all(row[0] not in ("session", "begin", "end", "error") for row in rows[2:-1]),
                    f"SDK action incomplete; inspect {log}")
            phases.mark("readback")
            record(phases.summary())
            record("callback completed and task unloaded", host.pid, name)
            host.record("task completed and unloaded", host.pid, name)
        self.jobs += 1
        self.failed = False
        return rows

    def close(self):
        if self.closed:
            n.check(self.close_error is None, self.close_error)
            return
        self.closed = True
        try:
            self._shutdown()
        except BaseException as exc:
            self.close_error = str(exc) or type(exc).__name__
            raise

    def _shutdown(self):
        try:
            if self.host.pid:
                if self.host.live():
                    n.check(self.host.ready, "Startup incomplete; no exit command sent")
                    self._send(2)
                else:
                    raise RuntimeError("SDK process exited before shutdown handshake")
                self.host.wait_exit()
        finally:
            try:
                self.host.release()
            finally:
                if self.slot is not None:
                    self.slot.close()
                self.channel = ""
