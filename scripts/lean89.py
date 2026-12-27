"""Opt-in, one invocation only. No command to trim an existing directory."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import secrets
import stat
import sys

import client_config
from native import _lean


def _plain(path):
    if path.lstat().st_file_attributes & 0x400 or path.resolve(strict=True) != path:
        raise OSError("redirected cache")
    return path


def _identity(info):
    if (not stat.S_ISREG(info.st_mode) or not info.st_ino or info.st_nlink != 1
            or info.st_file_attributes & 0x400 or not 0 < info.st_size <= 128 << 20):
        raise OSError("unexpected cache object")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


@contextmanager
def _verified(path, identity, digest):
    # Revalidate both exact files under exclusive handles. Disposition on that
    # same handle never follows a replacement supplied after the integrity test.
    import ctypes as c
    from ctypes import wintypes as w
    import msvcrt
    if _identity(_plain(path).lstat()) != identity:
        raise OSError("cache identity changed")
    k = c.WinDLL("kernel32", use_last_error=True)
    open_file = k.CreateFileW
    open_file.argtypes = w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE
    open_file.restype = w.HANDLE
    # GENERIC_READ | DELETE, no sharing, OPEN_EXISTING, OPEN_REPARSE_POINT.
    h = open_file(str(path), 0x80010000, 0, None, 3, 0x00200000, None)
    if h == c.c_void_p(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        k.CloseHandle(w.HANDLE(h))
        raise
    with os.fdopen(fd, "rb") as stream:
        if (_identity(os.fstat(fd)) != identity or path.resolve(strict=True) != path
                or hashlib.file_digest(stream,"sha256").hexdigest() != digest):
            raise OSError("cache contents changed")
        def dispose():
            flag = c.c_ubyte(1)
            # FileDispositionInfo, only after both files passed the checks.
            if not k.SetFileInformationByHandle(w.HANDLE(h), 4, c.byref(flag), c.sizeof(flag)):
                raise c.WinError(c.get_last_error())
        yield dispose


class Trial:
    def __init__(self, root, *, fast=False):
        self.root = root
        self.fast = fast
        self.entries = []
        self.created = {}

    def allocate(self, run):
        # Exclusively for the compiler process building sdk.pch. The ordinary
        # local and global compilation caches are never inspected.
        try:
            if os.name == "nt" and run.is_relative_to(self.root):
                temp = _plain(run / "temp")
                if not os.path.lexists(temp/"sdk.pch"):
                    private = temp/("p"+secrets.token_hex(5))
                    private.mkdir()
                    self.created[private] = _plain(private).lstat()
                    return private
        except (OSError, ValueError, RuntimeError):
            pass
        return None

    def record(self, owner, private, digest):
        try:
            # Zig may create an empty dependency directory beside its output.
            # Permit just one sdk.obj and at most one empty sibling.
            if not os.path.samestat(self.created.pop(private), _plain(private).lstat()):
                return
            folder = None
            with os.scandir(_plain(private/"o")) as items:
                for i,entry in enumerate(items):
                    if i>1 or not re.fullmatch("[a-f0-9]{32}",entry.name):
                        return
                    path = _plain(private/"o"/entry.name)
                    with os.scandir(path) as contents:
                        first = next(contents,None)
                        if first is None:
                            continue
                        if (first.name!="sdk.obj" or folder is not None or
                                next(contents,None) is not None):
                            return
                        folder = path
            if folder is None:
                return
            pch = private.parent/"sdk.pch"
            obj = folder/"sdk.obj"
            a, b = (_identity(_plain(f).lstat()) for f in (pch,obj))
            if a[2] == b[2] and a[:2] != b[:2]:
                self.entries.append((owner, pch, a, obj, b, digest))
        except (OSError, ValueError, RuntimeError):
            pass

    def finish(self):
        for owner,pch,a,obj,b,digest in self.entries:
            if (not owner.closed or owner.close_error or owner.failed or owner.pending
                    or not owner._sdk_pch or owner._sdk_pch[1:] != (pch,digest)):
                continue
            with _verified(pch,a,digest) as remove_pch, _verified(obj,b,digest) as remove_obj:
                remove_obj()
                remove_pch()


def run(argv, invoke, *, fast=False):
    option = "--fast" if fast else "--lean"
    if (argv.count("--execute") != 1 or "--compile" in argv or argv.count("--out") != 1
            or argv[-1] == "--out" or any(a.startswith("--out=") for a in argv)):
        raise ValueError(option + " 仅用于 --execute 和显式 --out 新目录")
    root = client_config._absolute(Path(argv[argv.index("--out")+1]).absolute(), "--out")
    if os.path.lexists(root) or root.resolve() != root or _lean.get() is not None:
        raise ValueError(option + " 仅用于本次新建的普通目录")
    trial = Trial(root, fast=fast)
    token = _lean.set(trial)
    try:
        rc = invoke()
    finally:
        _lean.reset(token)
    if rc in (None,0) and trial.entries:
        try:
            if any((root/name).is_file() for name in ("verified.json","sequence86.json","batch98.json")):
                trial.finish()
        except Exception:
            # Only optional post-success housekeeping is inside this handler.
            # Failed tool execution and missing host shutdown never reach it.
            try:
                print("本轮预编译缓存未完全精简，作业结果不变",file=sys.stderr)
            except (OSError,ValueError):
                pass
    return rc
