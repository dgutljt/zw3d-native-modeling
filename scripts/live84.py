"""Short interactive front end to one foreground, private session controller."""
import argparse
from io import StringIO
import os
from pathlib import Path
import queue
import re
import sys
import threading

from assembly import digest, require

START = ("--do", "--on", "--append", "--plate", "--parametric", "--path", "--select", "--locate", "--next", "--dxf")
MAX_ROUNDS = 20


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
    if argv[0]=="--next":
        require(len(argv)>1 and argv[1] and not argv[1].startswith("-") and
                flags.count("--next")==1 and "--handoff" not in flags and
                flags.count("--step")==argv.count("--step")<=1,
                "打开基版请用 --next 作业目录，可另加一次 --step")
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


def _proof(job):
    path=job/"verified.json"
    require(path.resolve(strict=True)==path.absolute() and path.is_file(),"作业记录位置有误")
    return digest(path)


def _restore(saved, index):
    """Only reselect a completed round from this process, never a user path."""
    import json
    from itertools import islice
    require(index in saved,"请用 :history 查看本会话已保存的轮次")
    job,_,stamp=saved[index]
    proof,pack=job/"verified.json",job/"pack"
    require(_proof(job)==stamp and proof.stat().st_size<=8_000_000
            and not os.path.lexists(job/"sequence86.json")
            and pack.resolve(strict=True)==pack.absolute() and pack.is_dir(),"作业记录已变更")
    data=json.loads(proof.read_text("utf-8-sig"))
    require(isinstance(data,dict) and data.get("passed",True) is True,"作业未通过核验")
    hashes=data.get("files_sha256")
    require(isinstance(hashes,dict) and 1<=len(hashes)<=256,"缺少交付摘要")
    files=list(islice(pack.iterdir(),len(hashes)+1))
    require({f.name for f in files}==hashes.keys()
            and any(f.suffix.lower()==".z3prt" for f in files)
            and all(f.resolve(strict=True)==f.absolute() and f.is_file()
                    and digest(f)==hashes[f.name] for f in files),"交付文件已变更")
    return job


def _history(saved, current):
    if not saved:
        return "INFO 本会话尚无已保存版本"
    labels=[f"R{n}"+(f"←{parent}" if parent else "") for n,(_,parent,_) in saved.items()]
    where=f"当前 R{current}" if current else "尚未选定交付版"
    return "INFO "+"、".join(labels)+" | "+where


def main(argv, host=None):
    from client_config import HOSTS
    cli=argparse.ArgumentParser(allow_abbrev=False,prog="quick.py --live",
        description="--out 新目录 --execute -- 首条指令。用 --next 作业目录打开基版，:try 试改，:apply 应用，:help 帮助，:q 结束。")
    cli.add_argument("--host",choices=HOSTS)
    cli.add_argument("--idle",type=int,default=120)
    cli.add_argument("--brief",action="store_true",help="每轮一行 UTF-8 纯文本回执")
    cli.add_argument("--out",type=Path)
    cli.add_argument("--execute",action="store_true")
    i=argv.index("--") if "--" in argv else len(argv)
    opts=cli.parse_args(argv[:i])
    require(1<=opts.idle<=600,"空闲时间须为 1 至 600 秒")
    if opts.brief:
        import brief85
    raw=argv[i+1:]
    if raw and raw[0]=="--example":
        import example97
        try:
            raw=example97.expand(raw,live=True)
        except (ValueError,OSError,RuntimeError) as exc:
            if not opts.brief:raise
            brief85.send("R1 ERR "+str(exc)[:220])
            brief85.send("CLOSED failure")
            return 1
    notice=None
    if any(a.partition("=")[0] in ("--from-step","--design-file","--save-design","--turn-step","--turn-text","--turn-file","--ocp-python") for a in raw):
        import turn_cli94
        try:
            raw,notice,_=turn_cli94.prepare(raw,live=True)
        except (ValueError,OSError,RuntimeError) as exc:
            if not opts.brief:raise
            brief85.send("R1 ERR "+str(exc)[:220])
            brief85.send("CLOSED failure")
            return 1
    args=first(raw)
    base=None
    if args[0]=="--next" and args[2:] in ([],["--step"]):
        from live_base93 import Base
        try:
            base=Base(args[1],opts.out)
        except (ValueError,OSError,RuntimeError) as exc:
            if not opts.brief:raise
            brief85.send("R1 ERR "+str(exc)[:220])
            brief85.send("CLOSED failure")
            return 1
    if not opts.execute:
        if notice:
            return turn_cli94.run(args,notice,brief=opts.brief)
        if base:
            if opts.brief:
                brief85.send("INFO 基版 "+base.summary)
            else:
                print("基版 "+base.summary)
            return 0
        if opts.brief:
            return brief85.once(dispatch(args))
        import quick
        return quick.main(dispatch(args))
    require(opts.out and not os.path.lexists(opts.out)
            and opts.out.absolute()==opts.out.resolve(),"--out 指定不存在的普通短目录")
    require(host in (None,"auto",opts.host) or not opts.host,"宿主参数不一致")
    choice=opts.host or (host if host and host!="auto" else "codex")
    step="--step" in args
    unified=base is not None or args[0] in ("--on","--do","--append","--dxf","--plate") or any(a.partition("=")[0]=="--do" for a in args)
    combined=merged(args)
    if (combined or notice or args[0]=="--dxf") and not _preflight(args,opts.brief):
        return 1
    import session
    if not base:
        opts.out.mkdir(parents=True)
    inbox=queue.Queue(1)
    controller=None if base else session.Session()
    failed=False
    reason="limit"
    last=base.job if base else None
    completed=None
    draft=None
    saved={}
    current=None
    restored=False
    from replies86 import Replies
    replies=Replies()
    try:
        for number in range(1,MAX_ROUNDS+1):
            dest=opts.out/f"r{number:02d}"
            response=StringIO()
            if number==1 and base:
                message="基版 "+base.summary+"，:try 预览，:apply 应用"
                if opts.brief:
                    brief85.send("R1 INFO "+message)
                else:
                    print(message,flush=True)
                threading.Thread(target=session.read_lines,args=(sys.stdin.fileno(),inbox),daemon=True).start()
                continue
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
                        if base:
                            message=base.query(query)
                        else:
                            session.invoke(controller,choice,{"argv":query},response)
                            message=response.getvalue().strip()
                        if opts.brief:
                            brief85.send(f"R{number} INFO "+brief85.line(message))
                        else:
                            print(message,flush=True)
                    except ValueError as err:
                        if controller and (controller.failed or controller.pending):
                            raise
                        if opts.brief:
                            brief85.send(f"R{number} ASK "+str(err))
                        else:
                            print(str(err),flush=True)
                    continue
                if base and not phrase.startswith((":","：")):
                    draft=None
                    msg="基版请先用 :try 修改要求，再 :apply 应用"
                    if opts.brief:
                        brief85.send(f"R{number} ASK "+msg)
                    else:
                        print(msg,flush=True)
                    continue
                if phrase.startswith((":","：")):
                    use=re.fullmatch(r":use ([0-9]{1,2})",phrase)
                    if phrase==":history":
                        note=_history(saved,current if completed else None)
                    elif phrase==":back" or use:
                        draft=None
                        target=saved[current][1] if completed else current
                        if use:
                            target=int(use[1])
                        try:
                            last=completed=replies.last=_restore(saved,target)
                            current=target
                            restored=True
                            note=f"INFO 当前 R{current}，接着改将另存一版"
                        except (ValueError,OSError,RuntimeError):
                            if completed and target==current:
                                completed=None
                            note=("ASK 不能切换，请核对 :history 轮次及该版交付文件"
                                  if target is not None else "ASK 没有更早的已保存版本")
                    else:
                        from live_try92 import command
                        line=phrase
                        if base and line.startswith(":try "):
                            base.check()
                        draft,phrase,note=command(line,draft,last,step,unified,final=number==MAX_ROUNDS)
                        if line==":help" and base:
                            from live_base93 import HELP
                            note="INFO "+HELP
                        elif line==":help":
                            note+="，:history 查版本，:back 退一版，:use 3 选第3轮"
                    if note:
                        if opts.brief:
                            brief85.send(f"R{number} "+note)
                        else:
                            print(note.partition(" ")[2],flush=True)
                        continue
                # An unresolved edit must not make the previous model look current.
                draft=None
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
            if base:
                require(line==":apply" and last==base.job,"请先试改当前基版")
                session.request(request)
                base.check()
                if controller is None:
                    require(not os.path.lexists(opts.out) and opts.out.absolute()==opts.out.resolve(),
                            "输出位置已变化，请另选新目录")
                    opts.out.mkdir(parents=True)
                    controller=session.Session()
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
                message=replies.result(request["argv"],response.getvalue(),number,ask=ask)
            else:
                message=f"{dest.name} {response.getvalue().strip()}"
            if number==1 and notice:
                message=turn_cli94.describe(message,notice)
            if opts.brief:
                brief85.send(message)
            else:
                print(message,flush=True)
            if not dest.is_dir():
                if last is not None and not controller.jobs and not controller.failed:
                    continue
                reason="unchanged"
                break
            last=dest
            base=None
            if not ask and (dest/"verified.json").is_file() and (dest/"pack").is_dir():
                completed=dest
                saved[number]=(dest,current,_proof(dest))
                current=number
                restored=False
            if number==1:
                threading.Thread(target=session.read_lines,args=(sys.stdin.fileno(),inbox),daemon=True).start()
    except (Exception,SystemExit) as exc:
        if not opts.brief:raise
        failed=True
        reason="failure"
        brief85.send(brief85.receipt(response.getvalue(),number,error=str(exc) or type(exc).__name__))
    finally:
        try:
            if controller is not None:
                controller.close()
        except (Exception,KeyboardInterrupt) as exc:
            if opts.brief:
                brief85.send("CLOSE_ERR "+(str(exc) or type(exc).__name__))
            raise
    if not failed and completed is not None:
        from flow86 import save_latest
        try:
            if restored:
                require(_restore(saved,current)==completed==replies.last,"选版与交付记录不符")
            save_latest(opts.out,completed,live=True)
        except (ValueError,OSError,RuntimeError) as exc:
            if not opts.brief:raise
            failed=True
            reason="failure"
            brief85.send("ERR "+str(exc))
    if opts.brief:
        if failed or completed is None:
            replies.last = None
        brief85.send(replies.closed(reason))
    else:
        suffix=" | "+str(completed/"pack") if restored and completed else ""
        print("会话已结束"+suffix,flush=True)
    return int(failed)
