"""检查本机预览和原生建模环境。默认只读，不启动中望或编译器。"""
import argparse
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if sys.path[:1] != [str(HERE)]:
    sys.path.insert(0, str(HERE))

import client_config as cfg
import doctor

ERRORS = (OSError, ValueError, RuntimeError)
REVIEW = "先核实中望 2026、同版 SDK 和 Zig 0.13.0 的来源，再运行 setup100.py --apply。"
LOCATED = "已定位中望和 SDK、Zig 文件。版本、许可及实际编译未测试。"


def _zig_issue(zig):
    """Portable distribution layout. A matching directory name cannot prove a version."""
    root = Path(zig).parent
    match = re.fullmatch(r"zig(?:-windows-x86_64|-x86_64-windows)?-(\d+\.\d+\.\d+)", root.name, re.I)
    if match and match[1] != "0.13.0":
        return "目录标注了不同的 Zig 版本，请核对 Windows x64 0.13.0。"
    try:
        if all(cfg._absolute(root / rel, "Zig lib").is_file()
               for rel in ("lib/zig.h", "lib/std/std.zig")):
            return ""
    except ERRORS:
        pass
    return "请完整解压 Windows x64 Zig 0.13.0，保留 zig.exe 同级的 lib 目录。"


def _inspect(config=None):
    """Local details accompany a short, path-free result usable over MCP."""
    detail = {}

    def result(message, *, offline=True, native=False):
        return dict(offline=offline, native=native, message=message), detail

    if sys.version_info < (3, 11) or sys.maxsize <= 2**32:
        return result("请使用可信的 64 位 Python 3.11 或更新版。", offline=False)
    try:
        doctor.package_check(ROOT)
        if not doctor.entry_version(ROOT).startswith("V"):
            raise ValueError("SKILL.md")
    except ERRORS:
        return result("技能包不完整，请重新完整解压同版运行包。", offline=False)
    if sys.platform != "win32":
        return result("尺寸预览可用。生成原生件需 Windows x64、已授权中望 2026、同版 SDK 和 Zig 0.13.0。")
    try:
        bound = cfg._current(ROOT, config)
    except ERRORS as exc:
        detail["error"] = str(exc)[:300]
        return result("已有配置或工具变量无效，请先用 client.py --check 核对。未切换工具。")
    if bound:
        detail["bound"] = bound
        if issue := _zig_issue(bound["zig"]):
            return result(issue)
        warning = " 已忽略冲突的环境变量。" if bound["ignored_env"] else ""
        return result(LOCATED + warning, native=True)

    found = cfg.suggestions(include_partial=True)
    detail["found"] = found
    missing = []
    if not found["home"]:
        missing.append("中望已找到，请补齐同版 C++ SDK。" if found["partial"] else
                       "未找到中望 3D 2026，请核对安装目录及 C++ SDK。")
    if not found["zig"]:
        missing.append("未找到 Zig，请准备完整的 Windows x64 0.13.0 目录。")
    elif all(_zig_issue(path) for path in found["zig"]):
        missing.append(_zig_issue(found["zig"][0]))
    if missing:
        return result("".join(missing) + " 自定义位置见 client.py --setup。")
    detail["choose"] = True
    return result("找到候选，尚未配置。" + REVIEW)


def status(config=None):
    """Read only. No paths, digests, host profile names or raw exceptions."""
    return _inspect(config)[0]


def _pick(label, paths):
    if len(paths) == 1:
        return paths[0]
    raw = input(f"选择{label}编号，直接回车取消 > ").strip()
    if not raw.isdecimal() or not 1 <= int(raw) <= len(paths):
        raise ValueError("未选择，已取消")
    return paths[int(raw)-1]


def _apply(found):
    home = _pick("中望 SDK", found["home"])
    zig = _pick("Zig", found["zig"])
    if issue := _zig_issue(zig):
        raise ValueError(issue)
    preview = cfg.setup(ROOT, home, zig)
    print("中望 SDK", home, "\nZig", zig, "\nSHA-256", preview["zig_sha256"])
    print("将新建", preview["config"])
    if input("已核实以上来源和版本，确认写入请输入 YES，其他输入取消 > ").strip() != "YES":
        raise ValueError("已取消")
    if cfg._current(ROOT, None) is not None:
        raise ValueError("已出现工具绑定，请重新检查")
    cfg.setup(ROOT, home, zig, apply=True, expected=preview["zig_sha256"])
    print("已新建本机共用配置。未启动中望或编译器。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--config", type=Path, help="只读检查现有私有 JSON 绝对路径")
    parser.add_argument("--json", action="store_true", help="只返回无本机路径的简明检查结果")
    parser.add_argument("--apply", action="store_true", help="显示候选，交互确认后新建默认私有配置")
    args = parser.parse_args(argv)
    if args.apply and (args.config or args.json):
        parser.error("--apply 仅用于交互新建默认配置，不能与 --config 或 --json 同用")
    report, details = _inspect(args.config)
    code = 0 if report["native"] else 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
        return code
    print("预览", "可用" if report["offline"] else "缺项", "| Python", sys.version.split()[0], sys.executable)
    print("原生", report["message"])
    if "error" in details:
        print(details["error"])
    if bound := details.get("bound"):
        print("当前中望", bound["home"], "\n当前 Zig", bound["zig"])
    if found := details.get("found"):
        for path, missing in found["partial"].items():
            print("SDK 不全", path, "缺少", "、".join(missing))
        for key, label in (("home", "中望 SDK"), ("zig", "Zig")):
            for i, path in enumerate(found[key], 1):
                print(label, i, path, _zig_issue(path) if key == "zig" else "")
    if not args.apply:
        return code
    if not details.get("choose"):
        print("本次未新建配置，已有配置不会被覆盖。")
        return 2
    try:
        _apply(details["found"])
    except (*ERRORS, EOFError, KeyboardInterrupt) as exc:
        print("配置未完成。", str(exc)[:300])
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
