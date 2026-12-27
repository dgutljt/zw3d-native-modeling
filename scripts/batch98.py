"""Build several independent parts in one short native session. No interactive stream."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
import time

from assembly import require
import batch_args98
import brief85


_ERRORS = (OSError, ValueError, RuntimeError, SystemExit, KeyError, TypeError, IndexError)


def merged99(argv):
    """Only an independent design with explicit edits and one final build."""
    import example97
    import flow86
    args = list(argv)
    if args[-1:] == ["--execute"]:
        require(len(args)>=3 and args[-3]=="--out" and not args[-2].startswith("-"),
                "多件批次输出必须由控制器指定")
        args = args[:-3]
    if args[-1:] == ["--step"]:
        args.pop()
    require(args[-1:]==["--final-only"] and "--then" in args,
            "一件只能在当前批次生成末版")
    i = args.index("--then")
    base,edits = args[:i],args[i:-1]
    if base[:1]==["--dxf"]:
        require(base in (example97.expand(["--example","6"]),example97.expand(["--example","9"])),
                "批次只允许内置 DXF 示例")
    else:
        require(len(base)==2 and base[0]=="--do" and not base[1].startswith("-"),
                "批次只允许独立的新件")
    require(len(edits)%2==0 and all(k=="--then" for k in edits[::2]) and
            all(not v.startswith("-") for v in edits[1::2]),"批次改型只支持 --then 加一条改动")
    flow86.validate_then(edits[1::2])


def _detail(log, error):
    text = brief85.receipt(log.getvalue(), error=str(error) or type(error).__name__)
    return text.removeprefix("ERR ")[:280]


def _preview(argv, i):
    import quick
    import session
    log = StringIO()
    try:
        session.request({"argv":argv},batch_final="--then" in argv)
        if argv[0]=="--do" and "轴套" in argv[1]:
            import do85
            import compact_model
            source = do85.create(argv[1].strip().rstrip("。"))
            if source[0]=="--compact":
                require(len(compact_model._compile(source[1])[0])==1,
                        "此项会生成多件，请拆成单件并用 --also 分隔")
        with redirect_stdout(log), redirect_stderr(log):
            result = quick.main(argv)
        require(result in (None,0),"未通过预览")
        return brief85.receipt(log.getvalue()).removeprefix("OK ")
    except _ERRORS as error:
        raise ValueError(f"第{i}件未通过预览，未启动中望。{_detail(log,error)}") from error


def _one(controller, argv, destination, step):
    import session
    capture = StringIO()
    start = time.monotonic()
    try:
        request = {"argv":[*argv,"--out",str(destination),"--execute"]}
        flags = {"batch_final":True} if "--then" in argv else {}
        session.invoke(controller,"auto",request,capture,**flags)
        pack = destination/"pack"
        require(controller.jobs>0 and (destination/"verified.json").is_file() and pack.is_dir(),
                "没有原生回读或交付目录")
        parts = [p for p in pack.iterdir() if p.suffix.lower()==".z3prt" and p.is_file()]
        require(len(parts)==1,"未得到唯一的原生零件")
        if step:
            require(any(p.is_file() and p.suffix.lower() in (".stp",".step") for p in pack.iterdir()),
                    "缺少请求的 STEP")
        return dict(folder=destination.name,part=parts[0].name,seconds=round(time.monotonic()-start,4))
    except _ERRORS as error:
        raise ValueError(_detail(capture,error)) from error


def main(argv):
    if list(argv) in (["-h"],["--help"]):
        print('独立 2 至 12 件。--batch --example 10 --also --example 30。'
              '每件可加 --then 只建末版。可用 --do、--from-step、--design-file。--step、--out 新目录 --execute 放在 --batch 后、第一件前。')
        return 0
    out,execute,step,items = batch_args98.prepare(argv)
    options = ["--step"] if step else []
    jobs = [(args+options,notice) for args,notice in items]
    previews = [_preview(args,i) for i,(args,_) in enumerate(jobs,1)]
    if not execute:
        print(f"预览 {len(jobs)} 件，执行时共用一次后台启动")
        for i,(info,(_,notice)) in enumerate(zip(previews,jobs),1):
            print(f"p{i:02} {info}"+("，"+notice if notice else ""))
        return 0
    import session
    require(out is not None and not os.path.lexists(out) and out.absolute()==out.resolve(),
            "--out 需为新的普通目录")
    shown = argv[argv.index("--out")+1]
    controller = session.Session()
    rows = []
    out.mkdir(parents=True)
    try:
        for i,(args,notice) in enumerate(jobs,1):
            d = out/f"p{i:02}"
            try:
                row = _one(controller,args,d,step)
            except ValueError as exc:
                raise ValueError(f"第{i}件停止，已完成{len(rows)}件。{exc} | {shown}") from exc
            if notice:
                row["notice"] = notice
            rows.append(row)
    finally:
        controller.close()
    with (out/"batch98.json").open("x",encoding="utf8") as stream:
        json.dump(dict(step=step,parts=rows),stream,ensure_ascii=False,indent=2)
        stream.write("\n")
    names = "、".join(row["part"].rsplit(".",1)[0] for row in rows)
    print(f"{len(rows)} 件，1 次会话，已重开。{names} | {shown} 下 p01 至 p{len(rows):02} 的 pack")
    for row in rows:
        if row.get("notice"):
            print(row["folder"]+" "+row["notice"])
    return 0
