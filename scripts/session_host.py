"""Own a single hidden ZW3D process on the foreground controller thread."""
import ctypes as c
from ctypes.wintypes import HANDLE, DWORD
import os
from pathlib import Path
import re
import time

import native as n


class Host:
    """One lifetime, from mutex acquisition through confirmed SDK exit."""

    def __init__(self):
        self.pid = self.lock = self.desk = None
        self.pi = n.Process()
        self.owned = self.ready = self.closed = False

    def record(self, *args):
        with (self.run / "guard.log").open("a", encoding="utf-8") as f:
            print(time.strftime("%Y-%m-%d %H:%M:%S"), *args, file=f)

    def live(self):
        if not self.pi.hp:
            return False
        status = self.k.WaitForSingleObject(HANDLE(self.pi.hp), 0)
        n.check(status in (0, 258), "Cannot determine SDK process status")
        return status == 258

    def _identity(self):
        if not self.live() or not self.pid or self.pid != self.pi.pid or not self.log.is_file():
            return False
        exe = c.create_unicode_buffer(2048)
        size = DWORD(len(exe))
        return (self.k.QueryFullProcessImageNameW(HANDLE(self.pi.hp), 0, exe, c.byref(size))
                and Path(exe.value) == self.z / "zw3d.exe"
                and self.log.resolve() == self.log
                and n.session_status(self.log, self.name, self.pid, self.token) == (True, False))

    def _returned(self):
        return (self.target.parent.is_dir() and self.target.parent.resolve() == self.target.parent
                and not os.path.lexists(self.target) and self.dll.resolve() == self.dll
                and self.dll.is_file() and n.digest(self.dll) == self.expected)

    def verify(self):
        n.check(self.ready and self.owned and self.desk and self._identity()
                and self._returned() and n.process_ids() == {self.pid}
                and n.listeners() == {self.pid},
                "Cannot confirm exclusive session/port or plugin return; no command sent")

    def _wait_startup(self, notice):
        """Allow an authenticated readiness probe only after the SDK notification."""
        process = HANDLE(self.pi.hp)
        if notice is None:
            n.check(self.k.WaitForSingleObject(process, 6000) == 258,
                    "SDK session ended before dispatch")
            return False
        start = time.monotonic_ns()
        while True:
            elapsed = time.monotonic_ns()-start
            if elapsed >= 6_000_000_000:
                break
            status = notice()
            if status == 2:
                self.record("startup_notice", "observed", elapsed//1_000_000)
                return True
            n.check(status in (0, 1, 3), "Invalid SDK startup notice")
            remaining = 6000-elapsed//1_000_000
            n.check(self.k.WaitForSingleObject(process, min(50, remaining)) == 258,
                    "SDK session ended before probe")
        self.record("startup_notice", "full_wait", notice())
        return False

    def start(self, run, z, name, token, dll, expected, channel, *, notice=None, probe=None):
        n.check(not self.closed and not hasattr(self, "run"), "Cannot restart a host")
        n.check(re.fullmatch(r"ZT[0-9a-f]{12}", name) and re.fullmatch(r"[0-9a-f]{40}", token)
                and re.fullmatch(r"[0-9a-f]{64}", channel), "Invalid host identity")
        self.run, self.z, self.name, self.token = run, z, name, token
        self.dll, self.expected, self.log = dll, expected, run / "read.log"
        self.target = (Path(os.environ["APPDATA"]) / "ZWSOFT/ZW3D/ZW3D 2026/custom/apilibs"
                       / dll.name)
        n.check(self.target.parent.is_dir() and not os.path.lexists(self.target),
                "No free ZW3D 2026 user plugin slot")
        n.check(self.target.parent.resolve() == self.target.parent and run.drive == self.target.drive
                and run.resolve() == run and dll == run / (name + ".dll"),
                "Use a non-redirected work directory on the same drive as APPDATA")
        n.check(self._returned() and not os.path.lexists(self.log), "Unexpected run files")
        phases = n.Phases()
        k = self.k = c.WinDLL("kernel32", use_last_error=True)
        u = self.u = c.WinDLL("user32", use_last_error=True)
        u.CreateDesktopW.restype = k.CreateMutexW.restype = HANDLE
        timeout = n.queue_ms()
        self.lock = k.CreateMutexW(None, False, r"Local\ZW3D_2026_NativeModeling")
        n.check(self.lock, "Cannot create session lock")
        phases.mark("setup")
        self.owned = k.WaitForSingleObject(HANDLE(self.lock), timeout) in (0, 128)
        n.check(self.owned, "Another SDK job owns the lock")
        phases.mark("queue")
        n.check(not n.process_ids() and not n.listeners(),
                "ZW3D or port 8000 is already in use; left untouched")
        self.desk = u.CreateDesktopW(name, None, None, 0, 0x1ff, None)
        if not self.desk:
            raise c.WinError(c.get_last_error())
        si = n.Startup()
        si.cb, si.desktop, si.flags, si.show = c.sizeof(si), name, 1, 0
        env = n.host_environment(run, token, channel)
        phases.mark("preflight")
        n.check(self._returned() and not os.path.lexists(self.log), "Host files changed before launch")
        dll.rename(self.target)  # no replacement on Windows
        try:
            if not k.CreateProcessW(str(z / "zw3d.exe"), None, None, None, False, 0x400, env,
                                    str(run), c.byref(si), c.byref(self.pi)):
                raise c.WinError(c.get_last_error())
            self.pid = self.pi.pid
            self.record("started", self.pid, name, run, z)
            for _ in range(600):
                if not self.live() or self._identity():
                    break
                time.sleep(.4)
        finally:
            n.check(self.target.resolve() == self.target and self.target.is_file()
                    and n.digest(self.target) == expected, "Plugin changed; cannot restore automatically")
            self.target.rename(dll)
            restored = self._returned()
            self.record("temporary plugin returned", restored)
            n.check(restored, "Could not confirm plugin return; no command sent")
            if timeout:
                self.record("queue_seconds", phases.values["queue"] / 1000)
        n.check(self._identity(), "No matching SDK session record at startup. Check guard.log.")
        phases.mark("startup")
        for _ in range(90):
            n.check(self._identity(), "SDK session lost before port confirmation")
            owners = n.listeners()
            if owners == {self.pid}:
                break
            n.check(not owners, "Another process owns port 8000; no command sent")
            time.sleep(.5)
        else:
            raise RuntimeError("No exclusive listener on port 8000; no command sent")
        phases.mark("listener")
        use_probe = self._wait_startup(notice if probe is not None else None)
        self.ready = True
        try:
            self.verify()
        except BaseException:
            self.ready = False
            raise
        if use_probe:
            # Ready here permits only the fixed host transport. A failure
            # propagates before any modeling DLL is staged by the controller.
            probe()
            self.verify()
            self.record("ready_probe", "acknowledged")
        phases.mark("settle")
        self.record(phases.summary())

    def dispatch(self, acknowledged):
        """Send only the fixed host command. Acknowledgement forbids any retry."""
        if acknowledged():
            return
        self.verify()
        with os.add_dll_directory(str(self.z)):
            lib = c.CDLL(str(self.z / "ZW3D_Remote.dll"))
            command = f'[vxSend,"~{self.name}"]'.encode("ascii")
            for attempt in (1, 2):
                if acknowledged():
                    return
                self.verify()
                self.record("verified pid, exe, private desktop, token, work directory and TCP owner",
                            self.pid)
                if acknowledged():
                    return
                length, msg = c.c_int(), c.c_char_p()
                cwd = os.getcwd()
                try:
                    rc = lib.ZW3dMacro(b"local", command, c.byref(length), c.byref(msg))
                finally:
                    os.chdir(cwd)
                self.record("dispatch", attempt, rc)
                for _ in range(30):
                    if acknowledged():
                        return
                    if not self.live():
                        break
                    time.sleep(.4)
        n.check(acknowledged(), "No SDK callback after two attempts; see guard.log")

    def wait_exit(self):
        n.check(self.pi.hp and self.k.WaitForSingleObject(HANDLE(self.pi.hp), 300000) == 0,
                f"Exit not confirmed for PID {self.pid}; see guard.log")
        self.ready = False
        n.check(self.pid not in n.listeners() and self._returned(), "Session cleanup incomplete")
        self.record("exit confirmed", self.pid)

    def release(self):
        """Always release our handles, including after partial startup. Never force exit."""
        if self.closed:
            return
        self.closed, self.ready = True, False
        failures = []

        def release_one(api, method, handle):
            try:
                if not getattr(api, method)(HANDLE(handle)):
                    failures.append(f"{method} ({c.get_last_error()})")
            except OSError as exc:
                failures.append(f"{method} ({exc})")

        try:
            if self.live():
                self.record("warning: session still running; not forcing termination", self.pid)
        finally:
            for handle in (self.pi.ht, self.pi.hp):
                if handle:
                    release_one(self.k, "CloseHandle", handle)
            self.pi.ht = self.pi.hp = None
            if self.desk:
                release_one(self.u, "CloseDesktop", self.desk)
            if self.owned:
                release_one(self.k, "ReleaseMutex", self.lock)
            if self.lock:
                release_one(self.k, "CloseHandle", self.lock)
            self.lock = self.desk = None
            self.owned = False
            if failures:
                message = f"Handle cleanup incomplete for PID {self.pid}: {', '.join(failures)}"
                if self.pid:
                    self.record("warning", message)
                raise RuntimeError(message)
