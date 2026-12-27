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


def _detail(log, error):
    text = brief85.receipt(log.getvalue(), error=str(error) or type(error).__name__)
    return text.removeprefix("ERR ")[:280]


def _preview(argv, i):
    import quick
    import session
    log = StringIO()
    try:
        session.request({"argv":argv})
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
        session.invoke(controller,"auto",request,capture)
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
              '可用 --do、--from-step、--design-file。--step、--out 新目录 --execute 放在 --batch 后、第一件前。')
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
