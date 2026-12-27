"""Win32 launch helpers. No CAD connection and no imported SDK at module load."""
import ctypes as c
from ctypes import wintypes as w
import os
import time


class _Entry(c.Structure):
    # PROCESSENTRY32W. ULONG_PTR is pointer-sized on x64.
    _fields_ = [
        ("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD),
        ("heap", c.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
        ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD),
        ("exe", w.WCHAR * 260)
    ]


def process_ids():
    """Take a fresh system-wide snapshot. Never interpret a denied scan as 'free'."""
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
    handle = kernel.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if not handle or handle == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        entry = _Entry()
        entry.size = c.sizeof(entry)
        if not kernel.Process32FirstW(w.HANDLE(handle), c.byref(entry)):
            raise c.WinError(c.get_last_error())
        found = set()
        while True:
            if entry.exe.casefold() == "zw3d.exe":
                found.add(entry.pid)
            if not kernel.Process32NextW(w.HANDLE(handle), c.byref(entry)):
                err = c.get_last_error()
                if err != 18:  # ERROR_NO_MORE_FILES
                    raise c.WinError(err)
                return found
    finally:
        kernel.CloseHandle(w.HANDLE(handle))


def child_environment(run, token):
    """Double-NUL UTF-16 block for CreateProcessW, private to the new process."""
    env = dict(os.environ, ZW_NATIVE_JOB=token, ZW_NATIVE_DIR=str(run),
               TEMP=str(run / "temp"), TMP=str(run / "temp"))
    return c.create_unicode_buffer("\0".join(f"{k}={env[k]}" for k in sorted(env)) + "\0")


def session_status(log, name, pid, token):
    """Read only the first two records. A partial or unrelated record cannot authorize dispatch."""
    if not log.is_file():
        return False, False
    with log.open("rb") as f:
        first = f.readline(256)
        second = f.readline(256)
    expected = f"session\t{name}\t{pid}\t{token}".encode("ascii")
    begin = f"begin\t{name}".encode("ascii")
    if first not in (expected + b"\n", expected + b"\r\n"):
        return False, False
    if not second:
        return True, False
    if second not in (begin + b"\n", begin + b"\r\n"):
        return False, False
    return True, True


class Phases:
    """Collect consecutive wall-clock intervals without logging task contents."""
    def __init__(self):
        self.last = self.start = time.perf_counter()
        self.values = {}

    def mark(self, phase):
        now = time.perf_counter()
        self.values[phase] = round(1000 * (now - self.last))
        self.last = now

    def summary(self):
        items = [f"{k}={v}" for k, v in self.values.items()]
        items.append(f"total={round(1000 * (self.last - self.start))}")
        return "elapsed_ms " + " ".join(items)
