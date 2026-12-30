"""Read only deliberately selected tools. No PATH lookup or program execution."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import os
from pathlib import Path
import stat

_ACTIVE = ContextVar("configured_tools", default=None)
_CACHE = ContextVar("zig_cache", default=None)
NAME = "zw3d-native-modeling"
HOSTS = ("codex", "workbuddy", "dsh", "claude", "cursor")
SDK = ("zw3d.exe", "ZW3D.lib", "ZW3D_Remote.dll", "api/inc/VxApi.h")
KEYS = ("ZW3D_HOME", "ZW3D_ZIG")
SETUP = "--setup --zw3d-home <中望2026目录> --zig <可信zig.exe> [--config <私有JSON>]"


def _absolute(value, label):
    if not isinstance(value, (str, Path)):
        raise ValueError(f"{label} 需要本机绝对路径")
    p = Path(value)
    if (not p.is_absolute() or ".." in p.parts or p.drive.startswith("\\\\")
            or str(value).startswith(("\\\\", "//"))
            or any(not x.isprintable() or x.endswith((" ", ".")) or ":" in x
                   for x in p.parts[1:])):
        raise ValueError(f"{label} 需要本机绝对路径，不能含 ..、网络路径或特殊文件名")
    # Test each existing component before traversing it, including junctions on 3.11.
    for item in (*reversed(p.parents), p):
        if os.name == "nt" and (os.path.isreserved(item) if hasattr(os.path, "isreserved")
                                else item.is_reserved()):
            raise ValueError(f"{label} 不得使用 Windows 设备名")
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"{label} 请使用无链接、无重定向的本机路径")
    return p


def cache_path(value, *outside):
    """Validate only a path explicitly trusted by the caller. Never create or scan it."""
    path = Path(value)
    if os.name == "nt":
        from ctypes import windll
        if (not path.is_absolute() or len(path.drive)!=2 or path.drive[1]!=":"
                or windll.kernel32.GetDriveTypeW(path.anchor) not in (2,3,6)):
            raise ValueError("--zig-cache 需要本机磁盘上的绝对路径")
    path = _absolute(value, "--zig-cache")
    if (path.parent == path or not path.is_dir() or path.resolve(strict=True)!=path):
        raise ValueError("--zig-cache 需提前建立独立、可信且可写的本机普通目录")
    for item in outside:
        target = Path(os.path.abspath(item))
        if path.is_relative_to(target) or target.is_relative_to(path):
            raise ValueError("--zig-cache 请放在技能和作业目录之外，两者不能互相包含")
    current = os.environ.get("ZIG_GLOBAL_CACHE_DIR")
    if current and Path(current) != path:
        raise ValueError("--zig-cache 与当前进程的 ZIG_GLOBAL_CACHE_DIR 冲突。请核对可信路径后保持一致")
    return path


@contextmanager
def use_cache(root, value, argv):
    # Reject overlapping source and destination jobs before dispatch creates output.
    separate = [root]
    for index, flag in enumerate(argv):
        key, eq, arg = flag.partition("=")
        if key in ("--out","--next","--on","--select","--append","--locate","--resume"):
            if not eq and index+1<len(argv):
                arg = argv[index+1]
            if arg:
                separate.append(arg)
    path = cache_path(value,*separate)
    if _CACHE.get() is not None:
        raise ValueError("本次调用已指定 --zig-cache，不能在子任务中替换")
    marker = _CACHE.set((path,path.lstat()))
    try:
        yield
    finally:
        _CACHE.reset(marker)


def compiler_cache(run):
    """Check identity again for each generated task before giving Zig its environment."""
    chosen = _CACHE.get()
    if chosen is None:
        return None
    path, original = chosen
    if not os.path.samestat(original,cache_path(path,run).lstat()):
        raise ValueError("--zig-cache 指定目录已变化，请重新核实")
    return str(path)


def zwcad_install(value=None):
    """Check the explicitly trusted DWG converter location, without starting it.

    File headers only rule out bad inputs. The user verifies publisher and origin.
    """
    if value is None:
        value = os.getenv("ZWCAD_HOME")
    if not value:
        raise ValueError("DWG 需要将 ZWCAD_HOME 设为已核实的中望机械 CAD 2026 安装根目录")
    folder = _absolute(value, "ZWCAD_HOME")
    for rel in ("ZWCAD.exe", "Zwcadm/ZwcadmStart.exe"):
        app = _absolute(folder / rel, "ZWCAD_HOME")
        if not app.is_file():
            raise ValueError(f"ZWCAD_HOME 缺少 {rel}，请核对安装目录")
        # A linked directory or file was already rejected by _absolute.
        with app.open("rb") as stream:
            header = stream.read(64)
            offset = int.from_bytes(header[60:64], "little")
            if header[:2] != b"MZ" or not 64 <= offset <= app.stat().st_size - 24:
                raise ValueError(f"{rel} 不是有效的 Windows 应用文件")
            stream.seek(offset)
            pe = stream.read(24)
            flags = int.from_bytes(pe[22:24], "little")
            if len(pe) != 24 or pe[:4] != b"PE\0\0" or not flags & 2 or flags & 0x2000:
                raise ValueError(f"{rel} 不是 Windows 可执行应用")
    return folder


def location(root, config=None):
    p = _absolute(config if config is not None else Path.home()/("."+NAME)/"local-tools.json",
                  "--config")
    if p.suffix.casefold() != ".json" or p.resolve().is_relative_to(root.resolve()):
        raise ValueError("--config 请选择技能目录外的私有 .json 文件")
    return p


def validated(home, zig, expected=None):
    home = _absolute(home, "--zw3d-home")
    zig = _absolute(zig, "--zig")
    missing = [name for name in SDK if not _absolute(home/name, name).is_file()]
    issues = []
    if missing:
        issues.append("中望 2026 SDK 缺少 " + "、".join(missing) + "，请核对 --zw3d-home")
    if zig.name.casefold() != "zig.exe" or not zig.is_file() or not zig.stat().st_size:
        issues.append("--zig 需要可信、非空的 zig.exe 文件，建议 Zig 0.13.0")
    if issues:
        raise ValueError("。".join(issues))
    with zig.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if expected is not None and expected != digest:
        raise ValueError("Zig SHA-256 与配置不符。请重新核实编译器来源，再另建配置")
    return dict(home=str(home), zig=str(zig), zig_sha256=digest)


def setup(root, home, zig, config=None, apply=False, *, expected=None):
    path = location(root, config)
    data = validated(home, zig, expected)
    exists = os.path.lexists(path)
    if apply:
        if exists:
            raise ValueError("配置已存在，未覆盖。请用 --check 检查，或用 --config 另选新文件")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        location(root, config)
        # Exclusive create, even if another client has finished since the preview.
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
                       "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return dict(config=str(path), applied=apply, existed=exists, **data)


def _fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("工具配置含重复字段")
    return obj


def _read(path):
    if not path.is_file() or path.stat().st_size > 16384:
        raise ValueError(f"配置不存在、非常规文件或超过 16 KiB：{path}")
    try:
        data = json.loads(path.read_text("utf-8-sig"), object_pairs_hook=_fields)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"无法读取 UTF-8 JSON 配置：{path}") from exc
    if (not isinstance(data, dict) or set(data) != {"home", "zig", "zig_sha256"}
            or not all(isinstance(v, str) and v for v in data.values())):
        raise ValueError("配置需要且仅允许 home、zig、zig_sha256 三个非空字符串")
    return validated(data["home"], data["zig"], data["zig_sha256"])


def _current(root, config):
    active = _ACTIVE.get()
    if config is None and active is not None:
        return active.copy()
    path = location(root, config)
    if config is not None or os.path.lexists(path):
        source = "explicit" if config is not None else "user"
        data = _read(path)
    elif any(k in os.environ for k in KEYS):
        if not all(os.environ.get(k) for k in KEYS):
            raise ValueError("请同时明确指定 ZW3D_HOME 和 ZW3D_ZIG，或用 --setup 配置")
        source, path = "environment", None
        data = validated(*(os.environ[k] for k in KEYS))
    elif (root in (Path.home()/("."+host)/"skills"/NAME for host in HOSTS)
          and os.path.lexists(root/"local-tools.json")):
        source, path = "legacy", _absolute(root/"local-tools.json", "旧版配置")
        data = _read(path)
    else:
        return None
    ignored = [k for k, value in zip(KEYS, (data["home"], data["zig"]))
               if k in os.environ and os.environ[k] != value]
    return dict(source=source, config=str(path) if path else None, ignored_env=ignored, **data)


def select(root, config=None, *, pair=None):
    """A one-shot pair fills an unconfigured machine, never overrides an existing pin."""
    if config is not None and pair is not None:
        raise ValueError("--config 与本次 --zw3d-home、--zig 路径不能混用")
    selected = _current(root, config)
    if pair is None:
        if selected is None:
            raise ValueError("未配置可信中望 SDK 和 Zig。请用 client.py --setup 核对工具，不自动使用 PATH 或项目配置")
        return selected
    home, zig = pair
    if selected is None:
        return dict(source="arguments", config=None, ignored_env=[], **validated(home, zig))
    # _current validated the binding (including its digest). Never silently
    # replace it or fall back if it is missing, corrupt or stale.
    if (selected.get("ignored_env") or _absolute(home, "--zw3d-home") != Path(selected["home"])
            or _absolute(zig, "--zig") != Path(selected["zig"])):
        raise ValueError("临时工具路径与已有配置或环境变量冲突。请核对 --check，另选工具请单独使用 --config")
    return selected


def zig_hint(zig):
    """Advisory only. Other Zig layouts may intentionally use a separate lib tree."""
    root = Path(zig).parent
    if root.name.casefold() in ("zig-windows-x86_64-0.13.0", "zig-x86_64-windows-0.13.0", "zig-0.13.0"):
        try:
            if not _absolute(root / "lib", "Zig lib").is_dir():
                return "未见 Zig 0.13.0 的 lib 目录。使用便携版请完整解压，保留与 zig.exe 同级的 lib"
        except (OSError, ValueError):
            pass
    return ""


@contextmanager
def selected_pair(selected):
    """Preserve an already validated choice across nested client and doctor calls."""
    marker = _ACTIVE.set(selected.copy())
    try:
        yield selected
    finally:
        _ACTIVE.reset(marker)


@contextmanager
def tools(root, config=None, *, pair=None):
    """Scope both overrides together. Caller can now use native.resolve_tools()."""
    selected = select(root, config, pair=pair)
    saved = {k: os.environ.get(k) for k in KEYS}
    with selected_pair(selected):
        try:
            os.environ.update(ZW3D_HOME=selected["home"], ZW3D_ZIG=selected["zig"])
            yield selected
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def _fixed_roots():
    """Bound automatic discovery to fixed local volumes, with no recursive search."""
    if os.name != "nt":
        return ()
    from ctypes import windll
    kernel = windll.kernel32
    mask = kernel.GetLogicalDrives()
    roots = []
    for index in range(2, 26):
        if not mask & (1 << index):
            continue
        root = Path(chr(65 + index) + ":/")
        if kernel.GetDriveTypeW(str(root)) == 3:  # DRIVE_FIXED
            roots.append(root)
            if len(roots) == 8:
                break
    return roots


def suggestions(*, include_partial=False):
    """Display hints only. Never run a program or automatically accept any suggestion."""
    sdk, zig, partial = [], [], {}

    def add(value, compiler=False):
        if not value:
            return
        try:
            p = _absolute(value, "候选")
            if compiler:
                if p not in zig and p.name.casefold() == "zig.exe" and p.is_file() and p.stat().st_size:
                    zig.append(p)
            elif p not in sdk and str(p) not in partial and _absolute(p / SDK[0], "候选").is_file():
                absent = [name for name in SDK[1:] if not _absolute(p / name, "候选").is_file()]
                if not absent:
                    sdk.append(p)
                elif include_partial:
                    partial[str(p)] = absent
        except (OSError, ValueError):
            pass

    home = Path.home()
    for path in [home/("."+NAME)/"local-tools.json",
                 *(home/("."+host)/"skills"/NAME/"local-tools.json" for host in HOSTS)]:
        try:
            path = _absolute(path, "已有配置")
            if not path.is_file() or path.stat().st_size > 16384:
                continue
            conf = json.loads(path.read_text("utf-8-sig"), object_pairs_hook=_fields)
            if isinstance(conf, dict):
                add(conf.get("home"))
                add(conf.get("zig"), compiler=True)
        except (OSError, UnicodeError, ValueError, RecursionError):
            pass
    add(os.getenv(KEYS[0]))
    add(os.getenv(KEYS[1]), compiler=True)
    programs = home/"AppData/Local/Programs"
    bases = [home/"tools", home/"scoop/apps/zig/0.13.0", programs/"Zig", programs,
             home/"AppData/Local"/NAME/"tools"]
    for disk in _fixed_roots():
        add(disk/"Program Files/ZWSOFT/ZW3D 2026")
        bases.extend((disk/"tools", disk/"Zig", disk/"Program Files/Zig"))
    for base in bases:
        for rel in ("zig.exe", "zig-0.13.0/zig.exe", "zig-windows-x86_64-0.13.0/zig.exe",
                    "zig-x86_64-windows-0.13.0/zig.exe"):
            add(base/rel, compiler=True)
    results = dict(home=list(map(str, sdk)), zig=list(map(str, zig)))
    if include_partial:
        results["partial"] = partial
    return results
