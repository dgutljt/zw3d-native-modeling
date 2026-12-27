"""Short interactive front end to one foreground, private session controller."""
import argparse
from io import StringIO
import os
from pathlib import Path
import queue
import re
import sys
import threading

from assembly import require

START = ("--do", "--on", "--append", "--plate", "--parametric", "--path", "--select", "--locate", "--next", "--dxf")


def merged(argv):
    return any(a.partition("=")[0] == "--then" for a in argv)


def dxf_options(argv, *, session=False):
    """Sessions only admit a single-part DXF extrusion, never a drawing export."""
    allowed = {"--thickness", "--outline-layer", "--holes-layer", "--window-layer",
               "--pocket-layer", "--pocket-depth", "--mm", "--title", "--step", "--encoding", "--material"}
    if session:
        allowed.update(("--out", "--execute"))
    flags = [v.partition("=")[0] for v in argv[1:] if v.startswith("-")]
    return set(flags) <= allowed and len(flags) == len(set(flags))


def first(argv):
    require(argv and argv[0] in START, "首条可用 --do、--on、--append、--plate、--parametric、--path、--select、--locate、--next 或 --dxf")
    blocked = ("--out", "--execute", "--sketch", "--compile", "--save", "--live", "--brief", "--help", "-h", "--")
    require(all(a.partition("=")[0] not in blocked and "\n" not in a and "\r" not in a
                for a in argv), "输出与执行开关放在分隔符 -- 前，每次只提交一轮")
    if argv[0]=="--dxf":
        require(dxf_options(argv),"逐句 --dxf 仅建单件。图层查询和草图导出请单独运行")
    flags = [a.partition("=")[0] for a in argv if a.startswith("--")]
    if "--then" in flags or "--final-only" in flags:
        # Keep quick.main on the validated flow86 final-only path, including for
        # --then=... spellings. Never enter a second serial session here.
        allowed = {"--do","--next","--then","--name","--then-name","--step","--final-only"}
        require(set(flags) <= allowed and "--then" in flags
                and flags.count("--final-only")==1 and "--final-only" in argv
                and flags.count("--do")==1 and flags.count("--next")==int(argv[0]=="--next")
                and (argv[0]=="--do" or (argv[0]=="--next" and "--do" in argv[2:])),
                "逐句首轮仅可用 --do 或 --next 目录 --do 配合 --then 和 --final-only。逐轮批次请单独运行")
    return list(argv)


def _preflight(args, brief):
    """Validate an opening before a host or output folder exists."""
    from contextlib import redirect_stdout, redirect_stderr
    import quick
    log=StringIO()
    try:
        with redirect_stdout(log),redirect_stderr(log):
            rc=quick.main(args)
        require(rc in (None,0),"首轮合并预检没有通过")
        return True
    except (ValueError,RuntimeError,SystemExit,OSError,KeyError,TypeError,AttributeError) as exc:
        if not brief:
            raise
        import brief85
        brief85.send(brief85.receipt(log.getvalue(),1,error=str(exc) or type(exc).__name__))
        brief85.send("CLOSED failure")
        return False


def dispatch(args):
    """Keep the export preference for later edits across selection-only rounds."""
    if "--step" not in args or len(args)<2 or any(a.partition("=")[0]=="--do" for a in args):
        return args
    if args[0]=="--next":
        p=Path(args[1])
        if p.name.casefold()=="pack":p=p.parent
        if not (p/"select84.json").is_file():
            return args
    elif args[0]!="--select":
        return args
    from select84 import names_at, parse
    text=next((a[6:] for a in args if a.startswith("--say=")),None)
    if "--say" in args and args.index("--say")+1<len(args):
        text=args[args.index("--say")+1]
    if text and any(item["verb"] for item in parse(text,names=names_at(args[1]))):
        return args
    return [a for a in args if a!="--step"]


def continuation(last, phrase, step=False, *, unified=False):
    require(phrase and len(phrase)<=512 and "--" not in phrase and phrase.isprintable(),
            "只输入一条中文修改要求，或输入 :q 退出")
    if unified:
        require(any((last/n).is_file() for n in ("verified.json","direct.json","select84.json","append85.json")),
                "上轮无可继续记录，请指定实际作业")
        return ["--next",str(last),"--do",phrase]+(["--step"] if step else [])
    if (last/"select84.json").is_file():
        command="--select"
    elif (last/"direct.json").is_file():
        command="--locate"
    elif (last/"verified.json").is_file():
        command="--next"
    else:
        raise ValueError("上轮无可继续记录，请指定实际作业")
    return [command,str(last),"--say",phrase]+(["--step"] if step else [])


def main(argv, host=None):
    cli=argparse.ArgumentParser(allow_abbrev=False,prog="quick.py --live",
        description="--out 新目录 --execute -- 首条指令。每次等回执，再发一行中文，:q 结束。")
    cli.add_argument("--host",choices=("codex","dsh","workbuddy"))
    cli.add_argument("--idle",type=int,default=120)
    cli.add_argument("--brief",action="store_true",help="每轮一行 UTF-8 纯文本回执")
    cli.add_argument("--out",type=Path)
    cli.add_argument("--execute",action="store_true")
    i=argv.index("--") if "--" in argv else len(argv)
    opts=cli.parse_args(argv[:i])
    require(1<=opts.idle<=600,"空闲时间须为 1 至 600 秒")
    args=first(argv[i+1:])
    if opts.brief:
        import brief85
    if not opts.execute:
        if opts.brief:
            return brief85.once(dispatch(args))
        import quick
        return quick.main(dispatch(args))
    require(opts.out and not os.path.lexists(opts.out)
            and opts.out.absolute()==opts.out.resolve(),"--out 指定不存在的普通短目录")
    require(host in (None,"auto",opts.host) or not opts.host,"宿主参数不一致")
    choice=opts.host or (host if host and host!="auto" else "codex")
    step="--step" in args
    unified=args[0] in ("--on","--do","--append","--dxf","--plate") or any(a.partition("=")[0]=="--do" for a in args)
    combined=merged(args)
    if (combined or args[0]=="--dxf") and not _preflight(args,opts.brief):
        return 1
    import session
    opts.out.mkdir(parents=True)
    inbox=queue.Queue(1)
    controller=session.Session()
    failed=False
    reason="limit"
    last=None
    completed=None
    from replies86 import Replies
    replies=Replies()
    try:
        for number in range(1,21):
            dest=opts.out/f"r{number:02d}"
            response=StringIO()
            if number>1:
                try:
                    phrase=inbox.get(timeout=opts.idle)
                except queue.Empty:
                    reason="idle"
                    break
                if isinstance(phrase,Exception):
                    raise phrase
                if phrase is None or phrase.strip() in (":q","结束","退出"):
                    reason="eof" if phrase is None else "close"
                    break
                phrase=phrase.strip()
                from point90 import FOCUS
                focus = re.fullmatch(rf"(?:查|查看|:i\s+)({FOCUS})",phrase)
                if focus or phrase in ("查看上轮","查结构","看结构","索引",":i",":index"):
                    # Keep the editing cursor and STEP preference on the most recent part.
                    try:
                        query = ["--index",str(last)]
                        if focus:
                            query += ["--focus",focus[1]]
                        session.invoke(controller,choice,{"argv":query},response)
                        message=response.getvalue().strip()
                        if opts.brief:
                            brief85.send(f"R{number} INFO "+brief85.line(message))
                        else:
                            print(message,flush=True)
                    except ValueError as err:
                        if controller.failed or controller.pending:
                            raise
                        if opts.brief:
                            brief85.send(f"R{number} ASK "+str(err))
                        else:
                            print(str(err),flush=True)
                    continue
                # An unresolved edit must not make the previous model look current.
                completed=None
                if not (phrase and len(phrase)<=512 and "--" not in phrase and phrase.isprintable()):
                    msg="请重新输入一条简短修改要求，或 :q 退出"
                    if opts.brief:
                        brief85.send(f"R{number} ASK "+msg)
                    else:
                        print(msg,flush=True)
                    continue
                args=continuation(last,phrase,step,unified=unified)
            request={"argv":[*dispatch(args),"--out",str(dest),"--execute"]}
            try:
                opening = {"live_start":True} if number==1 and combined else {}
                ask=session.invoke(controller,choice,request,response,allow_choice=True,**opening)
            except (ValueError,SystemExit) as e:
                # An input error before any native work can be corrected in place.
                # A failed/unfinished task or any written output always ends the controller.
                if (last is None or controller.jobs or controller.pending or controller.failed
                        or os.path.lexists(dest)):
                    raise
                if opts.brief:
                    note=brief85.receipt(response.getvalue(),error=str(e)).removeprefix("ERR ")
                    brief85.send(f"R{number} ASK "+note[:220])
                else:
                    print(f"未改动，请重述。{e}",flush=True)
                continue
            if opts.brief:
                brief85.send(replies.result(request["argv"],response.getvalue(),number,ask=ask))
            else:
                print(f"{dest.name} {response.getvalue().strip()}",flush=True)
            if not dest.is_dir():
                if last is not None and not controller.jobs and not controller.failed:
                    continue
                reason="unchanged"
                break
            last=dest
            if not ask and (dest/"verified.json").is_file() and (dest/"pack").is_dir():
                completed=dest
            if number==1:
                threading.Thread(target=session.read_lines,args=(sys.stdin.fileno(),inbox),daemon=True).start()
    except (Exception,SystemExit) as exc:
        if not opts.brief:raise
        failed=True
        reason="failure"
        brief85.send(brief85.receipt(response.getvalue(),number,error=str(exc) or type(exc).__name__))
    finally:
        try:
            controller.close()
        except (Exception,KeyboardInterrupt) as exc:
            if opts.brief:
                brief85.send("CLOSE_ERR "+(str(exc) or type(exc).__name__))
            raise
    if not failed and completed is not None:
        from flow86 import save_latest
        save_latest(opts.out,completed,live=True)
    if opts.brief:
        if failed or completed is None:
            replies.last = None
        brief85.send(replies.closed(reason))
    else:
        print("会话已结束",flush=True)
    return int(failed)
