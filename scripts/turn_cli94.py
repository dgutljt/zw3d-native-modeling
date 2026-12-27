"""Explicit STEP meridian entry. Conversion is lazy and precedes the normal --do route."""
import argparse
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import re

from assembly import require
import brief85
from client_config import _absolute


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("回转草案参数不符，参见 --turn-step -h。"+message)


def _parser():
    p = _Parser(prog="quick.py",allow_abbrev=False,add_help=False,
                description="从单件 STEP 生成原轴回转剖面草案，沿用 --do 改型。")
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument("--turn-step",metavar="零件.stp")
    source.add_argument("--turn-file",metavar="剖面.txt",help="仅读取一条完整回转剖面，不需要 OCP")
    p.add_argument("--ocp-dir",metavar="可信OCP绝对父目录")
    p.add_argument("--ocp-python",metavar="可信Python绝对路径",help="仅用于读取 STEP 的本机解释器")
    p.add_argument("--turn-text",metavar="新文件.txt",help="仅离线导出首轮完整中文要求")
    p.add_argument("--then",action="append",default=[],metavar="改型要求")
    p.add_argument("--final-only",action="store_true")
    p.add_argument("--sketch",metavar="新图.svg或.html")
    p.add_argument("--step",action="store_true")
    p.add_argument("--out",metavar="新作业目录")
    p.add_argument("--execute",action="store_true")
    return p


def prepare(argv, *, live=False):
    require(argv and argv[0].partition("=")[0] in ("--turn-step","--turn-file"),"先指定 --turn-step 或 --turn-file")
    flags = [a.partition("=")[0] for a in argv if a.startswith("--")]
    require(all(f=="--then" or flags.count(f)==1 for f in flags),"回转草案仅 --then 可以重复")
    args = _parser().parse_args(argv)
    if live:
        require(not (args.execute or args.out or args.sketch or args.turn_text)
                and bool(args.then)==args.final_only,
                "逐句入口只接单件或 --then 配合 --final-only，输出和执行开关放在分隔符前")
    if args.turn_text is not None:
        require(set(flags)<={"--turn-step","--turn-text","--ocp-dir","--ocp-python"} and not live,
                "--turn-text 仅限首轮离线导出，不能和改型、草图或执行混用")
    if args.sketch is not None:
        require(not (args.final_only or args.step or args.execute or args.out is not None or live),
                "--sketch 只生成离线图，可配合 --then")
    require(not args.final_only or args.then,"--final-only 需要 --then")
    require(not args.execute or args.out,"执行请指定 --out 新目录")
    if args.then:
        from flow86 import validate_then
        validate_then(args.then)
    if args.turn_file is not None:
        require(all(x is None for x in (args.turn_text,args.ocp_dir,args.ocp_python)),
                "已提供剖面文字，无需转换 STEP 或重复输出")
    require(all(not v.startswith("-") for v in (args.turn_file,args.turn_step,args.turn_text,args.sketch,args.out) if v),
            "请用普通路径指定输入输出")
    if args.turn_file is not None:
        path=_absolute(Path(args.turn_file).absolute(),"剖面")
        require(path.suffix.lower()==".txt" and path.is_file() and 0<path.stat().st_size<=16400,
                "请输入一个 UTF-8 文本文件，只含单条完整回转剖面")
    else:
        path = _absolute(Path(args.turn_step).absolute(),"STEP")
        require(path.suffix.lower() in (".stp",".step") and path.is_file() and path.stat().st_size,
                "请指定本机有效的单件 .stp 或 .step")
    ocp = None
    if args.ocp_dir is not None:
        ocp = _absolute(args.ocp_dir,"--ocp-dir")
        require(ocp.is_dir(),"--ocp-dir 需要已有的可信 OCP 绝对父目录")
    interpreter=None
    if args.ocp_python is not None:
        interpreter=_absolute(args.ocp_python,"--ocp-python")
        require(interpreter.is_file() and re.fullmatch(r"python(?:3(?:[.][0-9]{1,2})?)?(?:[.]exe)?",
                interpreter.name,re.I),"--ocp-python 须为明确可信的本机 Python 解释器")
    text = None
    for value,suffixes in ((args.turn_text,(".txt",)),(args.sketch,(".svg",".html")),(args.out,())):
        if value is None:
            continue
        target = _absolute(Path(value).absolute(),"输出")
        require(value and not os.path.lexists(target) and
                (not suffixes or target.parent.is_dir() and target.suffix.lower() in suffixes),
                "请另选新作业目录，或在已有目录新建 .txt 文本、.svg 或 .html 草图")
        if value==args.turn_text:
            text = target
    if args.turn_file is not None:
        try:
            phrase=path.read_text(encoding="utf-8-sig").rstrip("\r\n")
        except UnicodeError as exc:
            raise ValueError("回转剖面文件请保存为 UTF-8") from exc
        notice="由剖面文字重建"
    else:
        try:
            from import_turn94 import convert
        except ImportError as exc:
            raise ValueError("请核对回转草案模块和匹配当前 Python 的 OCP 依赖") from exc
        with redirect_stdout(StringIO()):
            phrase,notice = convert(path,ocp,interpreter) if interpreter else convert(path,ocp)
    require(isinstance(phrase,str) and len(phrase)<=4096 and phrase.isprintable()
            and re.fullmatch(r"零件[\w-]{1,40}[;；](?:材料[\w.+-]{1,40}[;；])?回转剖面[^;；。]+闭合",phrase)
            and isinstance(notice,str) and notice.strip(),"未得到有效的单件回转剖面草案")
    command = ["--do",phrase]
    for edit in args.then:
        command.extend(("--then",edit))
    if args.final_only:
        command.append("--final-only")
    if args.sketch:
        command += ["--sketch",args.sketch]
    if args.step:
        command.append("--step")
    if args.out:
        command += ["--out",args.out]
    if args.execute:
        command.append("--execute")
    return command,brief85.line(notice).replace(" | ","｜"),text


def describe(message, notice):
    """Keep both the protocol prefix and the path suffix intact."""
    body,sep,path = message.strip().partition(" | ")
    if "，见 " in body and not sep:
        body,sep,path=body.partition("，见 ")
    if "，原点(" in body and " 轴向(" in body and notice.startswith("沿原轴"):
        notice=notice.partition("，另有")[2]
        if notice:
            notice="另有"+notice
    return body+("；"+notice if notice else "")+sep+path


def run(command, notice, text=None, *, brief=False):
    import quick
    if "--execute" in command:
        print(notice,flush=True)
        return quick.main(command)
    log = StringIO()
    with redirect_stdout(log):
        rc = brief85.once(command) if brief else quick.main(command)
    result = log.getvalue().strip()
    if rc in (0,None):
        result = describe(result,notice)
        if text is not None:
            with text.open("xb") as out:
                out.write((command[1]+"\n").encode("utf-8"))
            result += " | "+str(text)
    (brief85.send if brief else print)(result)
    return rc


def main(argv):
    if len(argv)==2 and argv[0] in ("--turn-step","--turn-file") and argv[1] in ("-h","--help"):
        _parser().print_help()
        return 0
    return run(*prepare(argv))
