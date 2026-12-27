"""Strict framing for one-shot batches. Expand sources before any CAD session."""
import os
from pathlib import Path

from assembly import require
from client_config import _absolute


def _single(args):
    require(len(args)>=2 and len(args)%2==0 and
            all(not x.startswith("-") for x in args[1::2]),
            "请给出一条完整单件要求，用 --also 分件")
    source = args[0]
    if source=="--from-step":
        flags = args[2::2]
        require(set(flags)<={"--ocp-dir","--ocp-python"} and len(set(flags))==len(flags),
                "单件 STEP 只可另加一次 --ocp-dir 和 --ocp-python")
        return args
    require(len(args)==2,"每件只接收一条要求，--step、--out 和 --execute 放在第一件前")
    if source=="--design-file":
        return args
    if source=="--example":
        import example97
        args = example97.expand(args)
        require("--then" not in args,"示例含多轮改型，请改用首版或单独运行")
        if args[0]=="--dxf":
            from live84 import dxf_options
            require(dxf_options(args) and "--step" not in args,"仅支持内置单件 DXF 示例")
            return args
    require(len(args)==2 and args[0]=="--do","仅支持 --do、--example、--from-step 和 --design-file")
    text = args[1].strip()
    require(0<len(text)<=12000 and "--" not in text and
            not text.casefold().endswith((".dll",".exe",".py",".cmd",".bat",".ps1")),
            "--do 只接收一条建模句，不能含开关或程序")
    return args


def prepare(argv):
    """Return (absolute output or None, execute, step, [(static command, notice)])."""
    require(all(isinstance(v,str) and v.strip() and v.isprintable() for v in argv),
            "批次参数不可为空或含控制字符")
    args = list(argv)
    out,seen = None,set()
    while args and args[0] in ("--step","--out","--execute"):
        flag = args.pop(0)
        require(flag not in seen,flag+" 不可重复")
        seen.add(flag)
        if flag=="--out":
            require(args and not args[0].startswith("-"),"--out 后请指定新目录")
            out = _absolute(Path(args.pop(0)).absolute(),"--out")
            require(not os.path.lexists(out),"--out 需要不存在的新目录")
    execute = "--execute" in seen
    require(execute==(out is not None),"--out 新目录 和 --execute 请一起放在第一件前")
    require(1<=args.count("--also")<=11,"批次需要 2 至 12 件，用 --also 分隔")
    require(not any(a.partition("=")[0]=="--then" for a in args),
            "批次不接收 --then，请将连续改型单独运行")

    # Check all delimiters, flags and gallery editions before converting a STEP.
    groups = [[]]
    for token in args:
        if token=="--also":
            groups.append([])
        else:
            groups[-1].append(token)
    items = []
    try:
        for i,group in enumerate(groups,1):
            items.append((_single(group),None))
        for i,(command,_) in enumerate(items,1):
            if command[0] in ("--from-step","--design-file"):
                import turn_cli94
                converted,notice,save = turn_cli94.prepare(command)
                require(len(converted)==2 and converted[0]=="--do" and save is None,
                        "文件未转换成独立单件")
                items[i-1] = (_single(converted),notice)
    except (ValueError,OSError,RuntimeError) as exc:
        raise ValueError(f"第{i}件 {exc}") from exc
    return out,execute,"--step" in seen,items
