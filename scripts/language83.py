"""Translate one local, record-backed request to a V8.2 quick.py argument list.

Call route once at the start of quick.main. This module never runs the resulting
command. Its stand-alone CLI only reads the short index.
"""
import argparse
import json
from pathlib import Path
import sys


def _root(path):
    base = Path(path)
    return base.parent if base.name.casefold() == "pack" else base


def _handler(root):
    # Import only the selected reader. Plain quick calls do not load model code.
    found = [name for name in ("module", "family", "design")
             if (root / (name + ".json")).is_file()]
    if not found:
        # A drive83 job has no separate design manifest. Only its explicit
        # version marker identifies it, never a part name or a matching size.
        meta = root / "verified.json"
        if not meta.is_file() or meta.stat().st_size > 16_000_000:
            return None
        try:
            flags = json.loads(meta.read_text("utf-8-sig"))
        except (UnicodeError, json.JSONDecodeError):
            return None
        if not isinstance(flags, dict) or "drive83" not in flags:
            return None
        found = ["drive83"]
    if len(found) != 1 or any((root / f).is_file() for f in ("direct.json", "drawing_state.json")):
        raise ValueError("同一目录有多种作业记录，请指定单独的上轮目录")
    if found[0] == "module":
        import language83_module as reader
    elif found[0] == "family":
        import language83_config as reader
    elif found[0] == "drive83":
        import language83_drive as reader
    else:
        import language83_design as reader
    return reader


def _request(tail):
    """Separate exactly one utterance. Never turn text into command options."""
    explicit = [i for i, arg in enumerate(tail)
                if arg == "--say" or arg.startswith("--say=")]
    if len(explicit) > 1:
        raise ValueError("一轮只给一段 --say，多项要求请用逗号分隔")
    if explicit:
        i = explicit[0]
        if tail[i] == "--say":
            if i + 1 >= len(tail) or tail[i+1].startswith("-"):
                raise ValueError("--say 后需要明确的修改要求")
            text, end = tail[i+1], i+2
        else:
            text, end = tail[i][6:], i+1
        extra = tail[:i] + tail[end:]
    else:
        text, extra = tail[0], tail[1:]
    if not text.strip() or len(text) > 512 or any(s in text for s in ("\r", "\n", "\0", "--")):
        raise ValueError("请给出一行明确的修改要求，最多 512 字")
    return text, extra, bool(explicit)


def _check_extra(command, extra):
    # argparse accepts repeated options and (for --family) abbreviations.
    # In particular, never let a second --row[s] or --on redirect an edit.
    values = {"--out"}
    flags = {"--execute"}
    if command == "--family":
        values.update(("--active", "--place"))
        flags.add("--compile")
    elif command == "--parametric":
        values.add("--trial")
        flags.update(("--step", "--compile"))
    elif command == "--next":
        flags.update(("--fields", "--step"))
    seen = set()
    rest = iter(extra)
    for token in rest:
        key, eq, inline = token.partition("=")
        if key in seen:
            raise ValueError("重复选项 " + key)
        seen.add(key)
        if key in values:
            value = inline if eq else next(rest, "")
            if not value.strip() or value.startswith("--"):
                raise ValueError("请给出 " + key + " 的值")
        elif key not in flags or eq:
            raise ValueError("本轮中文改型不支持附加参数 " + token[:48])
    if {"--compile", "--execute"} <= seen:
        raise ValueError("--compile 与 --execute 只能选一个")


def route(argv: list[str]) -> list[str] | None:
    """Return legacy arguments, or None for other commands and unchanged syntax.

    An invalid edit for a recognized record must fail closed. In particular,
    falling back to a single driver edit could leave a radial slot behind.
    """
    args = list(argv)
    family = args[:2] == ["--family", "--next"]
    if family:
        args = args[1:]
    if len(args) < 3 or args[0] != "--next" or not args[1] or args[1].startswith("-"):
        return None
    tail = args[2:]
    if "--then" in tail or (tail[0].startswith("-") and not any(
            opt == "--say" or opt.startswith("--say=") for opt in tail)):
        return None
    root = _root(args[1])
    if family and not (root / "family.json").is_file():
        return None
    reader = _handler(root)
    if reader is None:
        return None
    words, extra, explicit = _request(tail)
    rewritten = reader.rewrite(root, words)
    if rewritten is None:
        if explicit:
            return None
        rewritten = ["--next", str(root), "--say", words]
    _check_extra(rewritten[0], extra)
    result = [*rewritten, *extra]
    return None if result == list(argv) else result


def index(job: str | Path, focus: str = "") -> str:
    """A bounded summary for one job. No traversal of other jobs or CAD launch."""
    root = _root(job)
    reader = _handler(root)
    if reader is None:
        raise ValueError("请指定上轮模块、配置、关联设计或原生参数盘作业目录")
    if len(focus) > 80 or (focus and not focus.isprintable()):
        raise ValueError("请给出简短的结构名、配置名或变量名")
    return reader.describe(root, focus.strip())


def main(argv=None):
    parser = argparse.ArgumentParser(description="离线查询上一轮结构与尺寸", allow_abbrev=False)
    parser.add_argument("--index", type=Path, required=True, metavar="作业目录")
    parser.add_argument("--focus", default="", metavar="结构或配置")
    args = parser.parse_args(argv)
    print(index(args.index, args.focus))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, AttributeError) as exc:
        sys.exit("无法读取结构索引。" + str(exc)[:240])
