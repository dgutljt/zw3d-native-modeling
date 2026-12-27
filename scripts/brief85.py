"""Opt-in UTF-8 one-line receipts. Keep actionable text and paths on the wire."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import re
import sys


def line(text):
    # Avoid introducing a second protocol line from a filename or exception.
    # Repeated spaces in a path are significant.
    parts = ["".join(c if c.isprintable() else " " for c in part).strip()
             for part in str(text).splitlines() if part.strip()]
    return "；".join(parts)


def send(text):
    value = line(text)
    if hasattr(sys.stdout, "buffer") and not sys.stdout.isatty():
        sys.stdout.buffer.write((value + "\n").encode("utf-8", "backslashreplace"))
        sys.stdout.buffer.flush()
    else:
        print(value, flush=True)


def compact_preview(content):
    """Compress only the recognized numeric layout; never drop unknown fields."""
    parts = content.split("；")
    if len(parts) == 4 and re.fullmatch(r"前 \d+ 步参数已预检，余下 \d+ 步待实测定位[^；]*。",parts[0]):
        return parts[0].rstrip("。") + "；" + compact_preview("；".join(parts[1:]))
    if len(parts) == 4 and content.startswith("预览 "):
        if re.fullmatch(r"预览 \d+ 步，分别保存，末版如下", parts[0]):
            return parts[0] + "；" + compact_preview("；".join(parts[1:]))
        if re.fullmatch(r"另有 \d+ 步待上一轮结果定位，仅预览第一步。每轮独立保存。", parts[3]):
            return compact_preview("；".join(parts[:3])) + "；" + parts[3]
    if not content.startswith("预览 ") or len(parts) != 3:
        return content
    first, data, tail = parts
    fields = data.split("，")
    keys = ("centerD", "outerD", "plateT", "hubD", "hubH", "pcd", "holeD",
            "cboreD", "cboreDepth", "holeCount", "angleDeg")
    if len(fields) != len(keys) or not all(f.startswith(k+"=") for f,k in zip(fields,keys)):
        return content
    values = [f.split("=",1)[1] for f in fields]
    if not all(re.fullmatch(r"[+-]?[0-9]+(?:[.][0-9]+)?", v) for v in values):
        return content
    c,d,t,u,h,p,b,z,m,n,a = values
    first = first.removesuffix("。")
    shape = f"Ø{d}×{t} 中心Ø{c} 凸台Ø{u}×{h} PCD{p} {n}×Ø{b} 沉Ø{z}深{m} 首角{a}°"
    if re.fullmatch(r"理论体积 [0-9.]+ mm³，独立试改 0 项",tail):
        return first+"；"+shape
    return "；".join((first,shape,tail))


def receipt(text, number=None, *, error="", ask=False):
    """Omit successful timing metadata. Preserve geometry, ambiguity and failure detail."""
    text = line(text)
    error = line(error)
    prefix = "" if number is None else f"R{number} "
    if error:
        detail = error if not text or text in error else text if error in text else f"{error}；{text}"
        # Keep the actual argparse error even when it follows a long usage banner.
        if "usage: " in detail and ": error: " in detail:
            detail = detail.rsplit(": error: ", 1)[-1]
        return prefix + "ERR " + detail
    if ask or "需明确选择" in text or "无匹配，未改动" in text:
        return prefix + "ASK " + text
    # Recognize timing only at a known boundary, never rewrite a user path.
    content, sep, path = text.partition(" | ")
    content = re.sub(r"(?<=已重开)，\d+(?:\.\d+)? 秒$", "", content)
    content = compact_preview(content)
    return (prefix + "OK " + content + sep + path).rstrip()


def once(argv):
    """Wrap exactly one non-interactive quick.main invocation, preserving return code."""
    import quick
    output = StringIO()
    error = ""
    rc = 0
    try:
        if not argv or argv[0] in ("--live", "--brief"):
            raise ValueError("单次短回执需一条命令。逐句模式请用 --live --brief")
        with redirect_stdout(output), redirect_stderr(output):
            rc = quick.main(argv) or 0
    except SystemExit as exc:
        rc = exc.code if isinstance(exc.code, int) else int(exc.code is not None)
        if rc:
            error = str(exc) if isinstance(exc.code, str) else "参数错误"
    except (ValueError, RuntimeError, OSError, KeyError, IndexError, TypeError, AttributeError, ImportError) as exc:
        rc = 1
        error = str(exc) or type(exc).__name__
    text = output.getvalue()
    ask = not error and rc == 2 and ("需明确选择" in text or "无匹配，未改动" in text)
    if rc and not ask and not error:
        error = "命令未完成"
    send(receipt(text, error=error, ask=ask))
    return rc
