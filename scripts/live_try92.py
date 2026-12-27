"""One tentative change held in memory inside an already authorised live session."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import re
import unicodedata

from assembly import require
import brief85


HELP = "直接输入即改。:try 修改要求 离线试改，:apply 应用，:cancel 放弃，:i 查当前版，:q 退出"


def _selection(path, words):
    """Only a complete edit against an existing verified scan can be staged."""
    from pathlib import Path
    import select84
    from select84_io import source
    _,_,_,_,state,geo = source(Path(path))
    require(geo and state,"缺少实测记录，无法离线确定选择")
    requests = select84.parse(words,state.get("names",{}))
    require(requests and all(r["verb"] for r in requests),"试改请给出明确的目标和修改值")
    plan = select84.resolve(requests,geo,state)
    text = select84.summary(plan,geo)
    require(plan["status"]=="selected" and plan.get("operations"),text)
    return "按上轮实测记录 "+text


def _preview(last, words, step, unified):
    import do85
    import live84
    import quick
    import session
    # The only source and switches come from the current cursor and initial request.
    normalized = unicodedata.normalize("NFKC",words)
    require(words and not normalized.startswith((":","-")) and "--" not in normalized,
            "请用 :try 加一条中文改型要求，不带命令或选项")
    require(not normalized.startswith(("查","看结构","索引")),"查询当前版本用 :i 或直接输入查询语句")
    args = live84.continuation(last,words,step,unified=unified)
    session.request({"argv":args})
    cmd = do85.route(args) if unified else args
    entries = {"--next","--plate","--select","--append","--chain86","--derived-seat"}
    require(cmd[0] in entries and {a for a in cmd if a.startswith("--")}<=entries|{"--say","--set","--step"},
            "试改仅支持离线可确定的单轮改型，查询用 :i")
    if cmd[0]=="--plate":
        import plate90
        plan = plate90.plan(plate90.parser().parse_args([a for a in cmd[1:] if a != "--step"]))
        require(plan["action"]=="edit", "请给出一个不同的尺寸")
        return plate90.changed(plan)
    if cmd[0]=="--select":
        return _selection(cmd[1],words)
    if cmd[0]=="--append":
        require((last/"select84.json").is_file() and (last/"geometry84.json").is_file(),
                "追加特征需先实测定位，本轮无法离线试改")
    output = StringIO()
    # Reuse the CLI's ordinary offline path, never the execution controller.
    # Leave the session's STEP preference untouched for the real edit.
    preview = args if cmd[0] in ("--chain86","--derived-seat") else cmd
    with redirect_stdout(output),redirect_stderr(output):
        rc = quick.main([a for a in preview if a!="--step"])
    msg = brief85.receipt(output.getvalue())
    require(rc in (0,None) and msg.startswith("OK 预览 "),
            msg.removeprefix("ASK ").removeprefix("OK ") or "未生成可用的试改方案")
    text = msg.removeprefix("OK 预览 ").strip().removesuffix("。确认后加 --execute。")
    return re.sub(r"[，。]未启动中望。?(?=；|$)","",text)


def command(line, draft, last, step, unified, *, final=False):
    """Return (next draft, ordinary phrase to execute, local receipt)."""
    if line==":help":
        return draft,None,"INFO "+HELP
    if line==":cancel":
        return None,None,"INFO "+("已放弃试改" if draft else "没有待应用的试改")
    if line==":apply":
        if draft and draft[0]==last:
            return None,draft[1],None
        return None,None,"ASK 请先用 :try 试改当前版本"
    if not line.startswith(":try "):
        return None,None,"ASK 试改已清空，输入 :help 查看命令"
    if final:
        return None,None,"ASK 已到会话上限，请用 --next 续改"
    words = line[5:].strip()
    try:
        text = _preview(last,words,step,unified)
        require(text,"未生成可用的试改方案")
    except (ValueError,RuntimeError,OSError,LookupError,TypeError,AttributeError,ArithmeticError,ImportError,SystemExit) as exc:
        error = brief85.line(str(exc) or type(exc).__name__)
        return None,None,"ASK 未暂存，"+error[:220]
    return (last,words),None,"INFO 试改 "+text+" | :apply 应用，:cancel 放弃"
