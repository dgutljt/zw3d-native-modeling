"""Resolve local runtime options. Dispatch only explicitly selected, packaged offline tools."""
import argparse
import importlib.machinery as machinery
import os
from pathlib import Path
import re
import runpy
import sys

SCRIPTS = Path(__file__).resolve().parent
OFFLINE = ("step_study.py", "step_compare.py", "mass_input.py", "mass_properties.py",
           "feature_probe.py", "interface_pick.py", "local_rebuild.py", "edit_plan.py", "selftest.py")


def explicit(path, directory=False):
    p = Path(path)
    if not p.is_absolute() or ".." in p.parts:
        raise ValueError("Supply a trusted absolute path without ..")
    p = p.resolve(strict=True)
    if not (p.is_dir() if directory else p.is_file()):
        raise ValueError("Not a directory" if directory else "Not a file")
    return p


def ocp_directory(path):
    """The argument is the package's parent. Do not import or process .pth files."""
    p = explicit(path, directory=True)
    pkg = p/"OCP"
    if not (pkg/"__init__.py").is_file():
        raise ValueError("Expected an OCP package directly under --ocp-dir")
    extensions = list(pkg.glob("OCP*.pyd")) + list(pkg.glob("OCP*.so"))
    if extensions and not any((pkg/("OCP"+s)).is_file() for s in machinery.EXTENSION_SUFFIXES):
        raise ValueError("OCP extension ABI does not match the selected Python")
    return p


def located(name):
    """Look up top-level modules without executing package initializers."""
    try:
        spec = machinery.PathFinder.find_spec(name)
        return spec is not None and spec.origin is not None
    except (OSError, ImportError, AttributeError, ValueError):
        return False


def _files(paths):
    candidates = []
    for p in paths:
        try:
            if (p.is_absolute() and "windowsapps" not in (v.casefold() for v in p.parts)
                    and p.is_file() and p.stat().st_size and not p.is_symlink()):
                name = str(p.resolve(strict=True))
                if name not in candidates:
                    candidates.append(name)
        except OSError:
            continue
    return candidates


def candidates():
    """Inventory only. Candidate paths are never added to PATH or executed."""
    result = {"python": [sys.executable], "zig": [], "zw3d_home": []}
    if sys.platform != "win32":
        return result
    # These are hints only, even if just one installation was found.
    homes = [Path(d + ":/Program Files/ZWSOFT/ZW3D 2026") for d in "CDEFGHIJ"]
    result["zw3d_home"] = [str(Path(p).parent) for p in _files(h/"zw3d.exe" for h in homes)]
    paths = [Path.home()/"anaconda3/python.exe", Path.home()/"miniconda3/python.exe"]
    zig = []
    local = os.getenv("LOCALAPPDATA")
    roots = []
    # Some desktop runtimes redirect LOCALAPPDATA into a private process profile.
    for app in [Path.home()/"AppData/Local"]+([Path(local)] if local else []):
        if app.is_absolute():
            roots.append(app/"Programs/Python")
            zig.extend((app/"zw3d-native-modeling/tools").glob("zig-*/zig.exe"))
    program = os.getenv("ProgramFiles")
    if program and Path(program).is_absolute():
        roots.append(Path(program))
        zig.append(Path(program)/"Zig/zig.exe")
    for root in roots:
        paths.extend(p/"python.exe" for p in root.glob("Python3*")
                     if re.fullmatch(r"Python3\d{2,}", p.name, re.I))
    zig.extend(Path(p)/"ziglang/zig.exe" for p in sys.path
               if Path(p).name.lower() == "site-packages" and Path(p).is_absolute()
               and Path(p).is_relative_to(Path(sys.prefix)))
    for key, items in [("python", paths), ("zig", zig)]:
        result[key].extend(s for s in _files(items) if s not in result[key])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ocp-dir", type=Path, help="Trusted parent of OCP, only for this invocation")
    choices=", ".join(n for n in OFFLINE if (SCRIPTS/n).is_file())
    parser.add_argument("script", choices=OFFLINE, metavar="{"+choices+"}")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    a = parser.parse_args(argv)
    target = SCRIPTS / a.script
    try:
        if not target.is_file() or target.resolve() != target:
            raise ValueError("Offline script missing or linked in this release: "+a.script)
        extra = ocp_directory(a.ocp_dir) if a.ocp_dir is not None else None
    except (OSError, ValueError) as exc:
        print("Runtime unavailable:", exc, file=sys.stderr)
        return 2
    # Do not search for, launch or reconfigure a different interpreter.
    previous, paths = sys.argv, sys.path[:]
    try:
        sys.path[:0] = [str(SCRIPTS)] + ([str(extra)] if extra else [])
        sys.argv = [str(target), *a.args]
        runpy.run_path(str(target), run_name="__main__")
    finally:
        sys.argv = previous
        sys.path[:] = paths
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
