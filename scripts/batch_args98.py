"""Strict framing for one-shot batches. Expand sources before any CAD session."""
import os
from pathlib import Path

from assembly import require
from client_config import _absolute


def _plain_text(value):
    text = value.strip()
    return (not text.casefold().endswith((".dll",".exe",".py",".cmd",".bat",".ps1"))
            and not text.startswith(("\\","/","./","../",".\\","..\\")) and text[1:3] not in (":\\",":/"))


def _single(args):
    require(len(args)>=2 and len(args)%2==0 and args[0]!="--then" and
            all(not x.startswith("-") for x in args[1::2]),
            "请给出一条完整单件要求，用 --also 分件")
    gallery = args[0]=="--example"
    if gallery:
        import example97
        require(set(args[2::2])<={"--then"},"示例后只可加 --then 改型句")
        args = example97.expand(args)
        require("--name" not in args,"该版含命名特征，请从首版开始或单独运行")

    # The gallery's own edits precede any user edits and count towards the same limit.
    cut = args.index("--then") if "--then" in args else len(args)
    head,tail = args[:cut],args[cut:]
    if tail:
        from flow86 import validate_then
        require(set(tail[::2])=={"--then"},"改型后只可继续 --then 或用 --also 分件")
        validate_then(tail[1::2])
        require(all(_plain_text(v) for v in tail[1::2]),"--then 只接收改型句，不能指定程序或路径")
        tail.append("--final-only")

    source = head[0]
    if source=="--from-step":
        flags = head[2::2]
        require(set(flags)<={"--ocp-dir","--ocp-python"} and len(set(flags))==len(flags),
                "单件 STEP 只可另加一次 --ocp-dir 和 --ocp-python")
    elif gallery and source=="--dxf":
        from live84 import dxf_options
        require(dxf_options(head) and "--step" not in head,"仅支持内置单件 DXF 示例")
    else:
        require(len(head)==2 and source in ("--do","--design-file"),
                "仅支持 --do、--example、--from-step 和 --design-file，改型请用 --then")
        if source=="--do":
            text = head[1].strip()
            require(0<len(text)<=12000 and "--" not in text and _plain_text(text),
                    "--do 只接收一条建模句，不能含开关或程序")
    return head,tail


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

    # Check all delimiters, flags and gallery editions before converting a STEP.
    groups = [[]]
    for token in args:
        if token=="--also":
            groups.append([])
        else:
            groups[-1].append(token)
    pending,items = [],[]
    try:
        for i,group in enumerate(groups,1):
            pending.append(_single(group))
        for i,(command,tail) in enumerate(pending,1):
            notice = None
            if command[0] in ("--from-step","--design-file"):
                import turn_cli94
                converted,notice,save = turn_cli94.prepare(command)
                require(len(converted)==2 and converted[0]=="--do" and save is None,
                        "文件未转换成独立单件")
                command,_ = _single(converted)
            items.append((command+tail,notice))
    except (ValueError,OSError,RuntimeError) as exc:
        raise ValueError(f"第{i}件 {exc}") from exc
    return out,execute,"--step" in seen,items
