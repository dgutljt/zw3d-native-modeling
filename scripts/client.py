"""Short local entry for Codex, WorkBuddy and DeepSeek Harness. No client RPC."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import sys

# Also support isolated Python (-I), packaged interpreters and a different cwd.
HERE = Path(__file__).resolve().parent
if sys.path[:1] != [str(HERE)]:
    sys.path.insert(0, str(HERE))

from doctor import entry_version
import runtime_check
import client_config
from client_config import HOSTS, NAME


ERRORS = (OSError, RuntimeError, ValueError, TypeError, AttributeError, ImportError)


def installation_roots(home, cwd):
    """Inspect only known entry files. Do not execute a discovered installation."""
    roots = {name: home / ("." + name) / "skills" / NAME for name in HOSTS}
    project = next((p for p in (cwd, *cwd.parents) if (p / ".git").exists()), cwd)
    # A nested working folder can have its own skills even under a larger Git repo.
    for base in dict.fromkeys((cwd, project)):
        for subdir in (*HOSTS, "agents"):
            candidate = base / ("." + subdir) / "skills" / NAME
            if candidate not in roots.values() and (candidate / "SKILL.md").is_file():
                key = "project-" + subdir
                roots[key if key not in roots else "repo-" + subdir] = candidate
    shared = home / ".agents" / "skills" / NAME
    if (shared / "SKILL.md").is_file():
        roots["user-agents"] = shared
    return roots


def inspect(host, require, config=None, *, pair=None):
    """Small task-specific check, without CAD, compiling or importing optional modules."""
    root = HERE.parent
    version = entry_version(root)
    roots = installation_roots(Path.home(), Path.cwd())
    installed = {name: entry_version(path) for name, path in roots.items()}
    if host == "auto":
        host = next((name for name in HOSTS if root == roots[name]), "portable")
    mismatch = [name for name, v in installed.items() if v not in ("not found", version)]
    missing, fixes, selected = [], [], {}
    if mismatch:
        fixes.append(f"指定本次入口 {HERE/'client.py'}，在宿主中停用同名旧包并重新加载")
    if not version.startswith("V"):
        missing.append("SKILL.md 版本")
        fixes.append("从可信发布包完整解压，核对入口上一级的 SKILL.md")
    if sys.version_info < (3, 11) or sys.maxsize <= 2**32:
        missing.append("64 位 Python 3.11+")
        fixes.append("改用已确认的 64 位 Python 3.11+ 解释器绝对路径")
    if not (HERE / "quick.py").is_file():
        missing.append("scripts/quick.py")
    # Optional commands must not block a basic job or select a different installation.
    optional = ("live84.py", "session.py", "select84.py", "resume84.py")
    absent = [name for name in optional if not (HERE / name).is_file()]
    if absent or "scripts/quick.py" in missing:
        fixes.append("完整解压同版本技能包，不要从其他版本借用脚本")
    for module in {"fit": ("numpy", "OCP"), "pdf": ("pymupdf",)}.get(require, ()):
        if not runtime_check.located(module):
            missing.append(module)
            fixes.append(f"改用包含 {module} 的可信 Python 环境")
    if require in ("native", "direct"):
        if sys.platform != "win32":
            missing.append("Windows x64")
            fixes.append("原生建模需 Windows x64。离线预览可用 --check --require offline")
        elif not missing:
            try:
                import native
                with client_config.tools(root, config, pair=pair) as selected:
                    home, _ = native.resolve_tools()
                if selected.get("ignored_env"):
                    fixes.append("配置优先，已忽略不同值的 " + "、".join(selected["ignored_env"])
                                 + "，请核对实际工具路径")
                if require == "direct" and not (home / "api/inc/zwapi_cmd_direct_edit.h").is_file():
                    missing.append("2026 直接编辑 SDK")
                    fixes.append("检查同版 SDK 中的 api/inc/zwapi_cmd_direct_edit.h")
            except ERRORS as exc:
                missing.append(str(exc)[:200])
                fixes.append("请核对 SDK、Zig 路径和原有工具绑定。临时指定不会覆盖配置" if pair is not None else
                             f"先用 {client_config.SETUP} 预览，确认来源后加 --apply，再用 --check")
    elif config is not None or pair is not None:
        try:
            selected = client_config.select(root, config, pair=pair)
        except ERRORS as exc:
            missing.append(str(exc)[:200])
            fixes.append("请核对工具路径，或省略它们以单独检查离线依赖" if pair is not None else
                         "请核对显式 --config 或省略它以单独检查离线依赖")
    if selected and (hint := client_config.zig_hint(selected["zig"])):
        fixes.append(hint)
    return dict(host=host, version=version, root=str(root), python=sys.executable,
                require=require, located=not missing, missing=missing,
                entry=str(HERE / "client.py"), tools=selected, fixes=fixes,
                conflicts={n: str(roots[n]) for n in mismatch},
                installed=installed, mismatch=mismatch, missing_entries=absent)


def _trial_check(home, zig):
    """Print-only PowerShell arguments. Smart quote characters can also delimit strings."""
    if any(not p.isprintable() or any(c in p for c in "‘’‚‛“”„‟") for p in (home,zig)):
        return None
    def literal(path):
        return "'" + path.replace("'","''") + "'"
    return (f"& $Py -I -B -X utf8 $entry --zw3d-home {literal(home)} "
            f"--zig {literal(zig)} --check")


def first_native(host):
    """File discovery only. A candidate is never a trust decision."""
    report = inspect(host,"native")
    selected = report["tools"]
    if report["located"]:
        print("本机已定位中望与 Zig。尚未检查许可或运行程序。")
        print("中望",selected["home"])
        print("Zig",selected["zig"])
        for note in report["fixes"]:
            if "Zig" in note or "已忽略" in note:
                print(note)
        return 0
    if sys.platform != "win32":
        print("原生建模需要 64 位 Windows。")
        return 2
    found = client_config.suggestions(include_partial=True)
    if not found["home"]:
        for path,files in found["partial"].items():
            print("已找到中望",path,"，仍缺","、".join(files))
    if found["home"] and found["zig"]:
        try:
            unbound = client_config._current(HERE.parent,None) is None
        except ERRORS:
            unbound = False
        if not unbound:
            print("原有工具绑定或环境变量需核对。请先用 --check 检查，未切换候选。")
            return 2
        if len(found["home"])==len(found["zig"])==1:
            home,zig = found["home"][0],found["zig"][0]
            hint = client_config.zig_hint(zig)
            if hint:
                print(hint)
                return 2
            command = _trial_check(home,zig)
            if command:
                print("找到一组候选。确认来源后沿用 $Py 和 $entry 临时检查，不写入配置。")
                print(command)
                return 2
    for key,label in (("home","中望候选"), ("zig","Zig 候选")):
        for path in found[key]:
            print(label,path)
    if not found["home"]:
        print("请先补齐同版 SDK，再检查。" if found["partial"] else
              "常见目录未找到中望 2026，请确认安装及匹配的 SDK。")
    if not found["zig"]:
        print("常见目录未找到 Zig，请核对可信 Zig 0.13.0 的 zig.exe 路径。")
    if found["home"] and found["zig"]:
        print("请核实候选后自行给出 --zw3d-home 和 --zig 的完整路径，再用 --check 检查。")
    return 2


def welcome(host, native=False):
    """First run uses the local package and a fixed offline example only."""
    report = inspect(host, "offline")
    print(f'{report["version"]} | {report["entry"]}')
    bits = 64 if sys.maxsize > 2**32 else 32
    print(f'Python {sys.version.split()[0]} {bits} 位 | {report["python"]}')
    versions = report["installed"]
    print("用户默认目录", " · ".join(
        name + " " + ("未发现" if versions[name] == "not found" else versions[name]) for name in HOSTS))
    for name, path in report["conflicts"].items():
        print("同名异版", name, versions[name], path)
    if not report["located"]:
        print("缺项 " + "、".join(report["missing"]))
        for fix in report["fixes"]:
            print("建议", fix)
        return 2
    print("本次只用上方入口。客户端实际加载的路径和版本请在会话中核对。", flush=True)
    import quick
    status = quick.main(["--brief", "--do", "新建原生止口盘", "--then", "中心孔改为34",
                         "--then", "盘厚加2，六孔改八孔，沉孔跟随"])
    if not status:
        if native:
            print("离线预览完成。接着检查本机原生建模所需文件。")
            return first_native(host)
        print("离线预览完成。更多例子用 -- --index。生成原生件前先用 --check，缺工具再看 --setup。")
    return status


def setup(args):
    root = HERE.parent
    report = dict(host=args.host, version=entry_version(root), root=str(root),
                  entry=str(HERE/"client.py"), applied=False, missing=[], located=False)
    try:
        report["config"] = str(client_config.location(root, args.config))
        report.update(client_config.setup(root, args.zw3d_home, args.zig, args.config, args.apply))
        report["located"] = True
        if hint := client_config.zig_hint(report["zig"]):
            report["fixes"] = [hint]
    except ERRORS as exc:
        report["missing"].append(str(exc)[:300])
        report["fixes"] = [client_config.SETUP]
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    elif report["missing"]:
        print("配置未完成。" + "、".join(report["missing"]))
        print(client_config.SETUP)
    else:
        print(("已新建" if report["applied"] else "仅预览，未写入") + " 三端共用配置 " + report["config"])
        print("中望 SDK", report["home"])
        print("Zig", report["zig"], "SHA-256", report["zig_sha256"])
        for fix in report.get("fixes", ()):
            print("提示", fix)
        if report["applied"]:
            print("请用 --check 核对。自定义 --config 在后续调用中仍须指定")
        elif report["existed"]:
            print("目标已存在，不会覆盖。请另选 --config")
        else:
            print("只核对文件，未执行工具。确认来源和路径后，原命令加 --apply 写入")
    return 0 if report["located"] else 2


def dispatch(cli, args, command, *, pair=None):
    # A few older subcommands allow argparse abbreviations. Require an explicit action.
    actions = ("--execute", "--compile")
    for token in command:
        opt = token.partition("=")[0]
        if opt in ("--zw3d-home", "--zig", "--config", "--zig-cache", "--fast"):
            cli.error("工具参数请放在分隔符 -- 前")
        if (len(opt) > 2 and opt.startswith("--") and token not in actions
                and any(action.startswith(opt) for action in actions)):
            cli.error("请完整写出 --execute 或 --compile")
    needs_tools = pair is not None or args.config is not None or any(a in command for a in actions)
    with (client_config.tools(HERE.parent, args.config, pair=pair) if needs_tools else nullcontext()):
        if command[0] == "--live":
            import live84
            return live84.main(command[1:], host=args.host)
        import quick
        return quick.main(command)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cli = argparse.ArgumentParser(allow_abbrev=False,
        description="用 --check 核环境。在 -- 后传建模命令。示例见 client.py -- --index。")
    cli.add_argument("--host", choices=("auto", *HOSTS), default="auto",
                     help="仅标记调用来源，不切换安装、启动客户端或证明自动加载")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--welcome", action="store_true", help="查看版本、Python 和三端安装，试一次离线改型。加 --require native 可核对本机中望与 Zig")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--setup", action="store_true", help="预览三端共用配置，只验证文件")
    cli.add_argument("--lean", action="store_true", help="成功退出后仅尝试精简本次会话新建的 SDK 预编译缓存")
    cli.add_argument("--fast", action="store_true", help="普通建模或参数盘、板使用单次就绪探测，包含 --lean")
    cli.add_argument("--zig-cache", help="仅本次编译使用的既有可信本机专用目录，须为绝对路径")
    cli.add_argument("--config", help="受信私有 JSON 绝对路径，默认 ~/.zw3d-native-modeling/local-tools.json")
    cli.add_argument("--zw3d-home", help="含同版 SDK 的中望 2026 安装目录绝对路径")
    cli.add_argument("--zig", help="可信 zig.exe 绝对路径。与 --zw3d-home 一起指定，仅本次有效。保存用 --setup --apply")
    cli.add_argument("--apply", action="store_true", help="仅和 --setup 同用，独占新建配置")
    cli.add_argument("--require", choices=("offline", "native", "direct", "pdf", "fit"))
    cli.add_argument("--json", action="store_true")
    split = argv.index("--") if "--" in argv else len(argv)
    if argv and argv[0] in ("--index","--batch","--example","--examples","--do","--on","--next","--append","--hybrid","--brief"):
        cli.error("建模命令前需加分隔符 --。示例见 client.py -- --index")
    args = cli.parse_args(argv[:split])
    options = [v.partition("=")[0] for v in argv[:split]]
    if args.welcome:
        if (split != len(argv) or args.require not in (None, "offline", "native")
                or any(v.startswith("--") and v not in ("--welcome", "--host", "--require") for v in options)):
            cli.error("--welcome 可配 --host 或 --require native。配置与建模请分开")
        return welcome(args.host, native=args.require=="native")
    for flag in ("--zw3d-home", "--zig", "--config", "--zig-cache"):
        if options.count(flag) > 1:
            cli.error(flag + " 只可指定一次")
    if args.zig_cache is not None and (args.setup or not args.check
            and not any(op in argv[split+1:] for op in ("--execute","--compile"))):
        cli.error("--zig-cache 仅用于 --check 或含 --execute / --compile 的原生任务")
    if (args.lean or args.fast) and (args.setup or split == len(argv)):
        cli.error(("--fast" if args.fast else "--lean") + " 需要分隔符 -- 后的正式建模命令")
    if args.setup:
        if args.require or split < len(argv):
            cli.error("配置、检查和建模请分开")
        if not args.apply and not (args.zw3d_home or args.zig):
            hints=client_config.suggestions()
            if args.json:
                print(json.dumps(dict(version=entry_version(HERE.parent),candidates=hints,applied=False),ensure_ascii=False))
            else:
                print("只读候选，未运行工具或写入配置。确认来源后指定路径。")
                for k in hints:print(k, " | ".join(hints[k][:4]) or "未发现")
                if not hints["zig"]:
                    print("若尚未准备 Zig，请完整解压可信的 Windows x64 0.13.0 包，保留 zig.exe 和同级 lib 目录")
                print(client_config.SETUP)
            return 0
        return setup(args)
    if args.apply:
        cli.error("--apply 只用于 --setup")
    pair = None
    if args.zig is not None or args.zw3d_home is not None:
        if not args.zig or not args.zw3d_home or args.config is not None:
            cli.error("临时指定请同时给 --zw3d-home 和 --zig，不可与 --config 混用")
        pair = (args.zw3d_home, args.zig)
    if split < len(argv):
        if args.check or args.require or args.json or split + 1 == len(argv):
            cli.error("检查和建模请分开。-- 后需要一项建模命令")
        # Forward argv intact. Do not shell out, reparse Chinese text or add --execute.
        command = argv[split+1:]
        with (client_config.use_cache(HERE.parent,args.zig_cache,command)
              if args.zig_cache is not None else nullcontext()):
            if args.lean or args.fast:
                import lean89
                return lean89.run(command, lambda: dispatch(cli, args, command, pair=pair), fast=args.fast)
            return dispatch(cli, args, command, pair=pair)
    report = inspect(args.host, args.require or "native", args.config, pair=pair)
    if args.zig_cache is not None:
        try:
            report["zig_cache"] = str(client_config.cache_path(args.zig_cache,HERE.parent))
        except ERRORS as exc:
            report["missing"].append(str(exc)[:250])
            report["located"] = False
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        status = "文件已定位" if report["located"] else "缺项 " + "、".join(report["missing"])
        print(f'{report["host"]} {report["version"]} {report["require"]} {status}｜{report["entry"]}')
        if report["located"] and report["host"] in HOSTS and (
                report["installed"][report["host"]] != report["version"]):
            print("当前入口可用，未确认客户端加载本版。可直接使用上方入口")
        if report["tools"]:
            t = report["tools"]
            if t["source"] == "arguments":
                print("工具来源 本次指定，未写入配置。Zig SHA-256", t["zig_sha256"])
            else:
                print("工具来源", t["source"], t["config"] or "ZW3D_HOME + ZW3D_ZIG")
            print("中望 SDK", t["home"], "Zig", t["zig"])
        if "zig_cache" in report:
            print("本次 Zig 缓存",report["zig_cache"],"（未写入配置）")
        if report["mismatch"]:
            for n in report["mismatch"]:
                print("同名异版", n, report["installed"][n], report["conflicts"][n])
        if report["missing_entries"]:
            print("可选入口文件缺失 " + "、".join(report["missing_entries"]))
        for fix in report["fixes"]:
            print("建议", fix)
    return 0 if report["located"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, AttributeError, ImportError) as exc:
        sys.exit("未完成，请核对输入和本地环境。" + str(exc)[:300])
