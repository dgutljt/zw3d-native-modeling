"""Execute a short list with measured checkpoints, or build one requested final design."""
import argparse
from io import StringIO
import json
import os
from pathlib import Path
import re

from assembly import digest, require


def latest(value):
    """Only resolve a bounded relative step name under the selected batch."""
    root = Path(value)
    link = root / "sequence86.json"
    if not link.is_file():
        if (root / "r01").is_dir() and not (root / "verified.json").is_file():
            raise ValueError("此目录没有成功结束的末轮清单，请直接指定已成功的 rNN 子目录")
        return value
    require(link.resolve() == link.absolute() and link.stat().st_size <= 4096,
            "批次清单位置或大小不符")
    info = json.loads(link.read_text("utf-8-sig"))
    require(isinstance(info,dict) and info.get("format")==1 and info.get("mode","batch") in ("batch","live")
            and isinstance(info.get("end"),str) and re.fullmatch(r"r(0[1-9]|1[0-9]|20)",info["end"])
            and (info.get("mode")=="live" or int(info["end"][1:])<=16),
            "批次末轮标识无效")
    part = root / info["end"]
    record = part / "verified.json"
    require(record.is_file() and record.resolve()==record.absolute()
            and digest(record)==info.get("sha256"),"批次末轮记录变化，需重新核对")
    return str(part)


def save_latest(root, last, *, live=False):
    """Publish one successful final round only after the session has closed."""
    proof = last / "verified.json"
    pack = last / "pack"
    require(last.parent == root and proof.is_file() and proof.resolve() == proof.absolute()
            and pack.is_dir() and pack.resolve() == pack.absolute(), "末轮交付目录或记录有误")
    info = dict(format=1, end=last.name, sha256=digest(proof))
    if live:
        info["mode"] = "live"
    with (root / "sequence86.json").open("x", encoding="utf8") as f:
        json.dump(info, f)


def _addition(text):
    # Only a complete geometric request needs a measured turn. A parameter
    # edit such as “六孔改八孔，沉孔跟随” is still a normal drive assignment.
    from geometry85 import parse
    try:
        parse(text.strip().rstrip("。"))
    except ValueError:
        return False
    return True


def _disk(first, following, root, options, final):
    """Compose relative changes in memory. Only explicit --final-only can skip models."""
    import drive83 as drive
    from language83_drive import assignments, _LABELS
    if root:
        profile, original, _, _ = drive.previous(root)
        current = original.copy()
        changes = [first,*following]
    else:
        profile = "compact"
        original = {}
        current = drive.DEFAULTS[profile].copy()
        changes = following
    for text in changes:
        prefix = "hub" if profile == "compact" else "pilot"
        labels = dict(_LABELS, 止口直径=prefix+"D", 止口高度=prefix+"H")
        params = drive.drivers(current)
        doc = dict(model={"name": drive.filename(profile)}, parameters=params,
                   labels={s:k for s,k in labels.items() if k in params})
        patch = assignments(root, doc, current, text)
        fields = drive.parse([patch[patch.index("--set")+1]],profile)
        current = drive.validate({**current, **fields},profile)
    diff = {k:v for k,v in current.items() if original.get(k)!=v}
    require(diff,"合并后与基版相同，未启动中望")
    if not final:
        return
    task = ["--next",str(root)] if root else []
    if root and diff.keys() & drive.STRUCTURE:
        task.append("--rebuild")
    task += ["--set", ",".join(f"{k}={v:g}" for k,v in diff.items())]
    return drive.main(task+options)


def _parse(argv):
    p = argparse.ArgumentParser(prog="quick.py --do … --then …", allow_abbrev=False)
    source=p.add_mutually_exclusive_group()
    source.add_argument("--on")
    source.add_argument("--next",type=Path)
    p.add_argument("--do",required=True)
    p.add_argument("--then",action="append",required=True)
    p.add_argument("--name")
    p.add_argument("--out",type=Path)
    p.add_argument("--final-only",action="store_true",help="合并可计算的参数改型，只交付最后一版")
    p.add_argument("--step",action="store_true")
    p.add_argument("--execute",action="store_true")
    args=p.parse_args(argv)
    require(1<=len(args.then)<=15 and all(v.strip() and "--" not in v and v.isprintable()
            and len(v)<=512 for v in args.then), "每批 1 至 15 条简短后续操作")
    require(not args.execute or args.out,"执行请指定 --out 新目录")
    require(not args.name or args.on or args.next,"命名需指定已有单件或上轮")
    return args


def _final(args, first, options):
    """Never silently rebuild a geometric branch or lose appended features."""
    require(not args.name and not args.on,"--final-only 仅用于参数盘或可关联设计的连续尺寸修改")
    previous = args.next
    if previous:
        if previous.name.casefold()=="pack":
            previous = previous.parent
        if (previous/"chain86.json").is_file():
            import chain86
            return chain86.revise(previous,args.do.strip().rstrip("。"),options,following=args.then)
        require(not (previous/"select84.json").exists() and not (previous/"append85.json").exists(),
                "已有几何分支，去掉 --final-only 按实测逐轮续改")
        require((previous/"verified.json").is_file(), "请指定有核验记录的成功作业目录")
        meta = json.loads((previous/"verified.json").read_text("utf-8-sig"))
        is_disk = bool(meta.get("drive83"))
    else:
        is_disk = first[0]=="--parametric"
    if is_disk:
        return _disk(args.do,args.then,previous,options,True)
    require((previous and (previous/"design.json").is_file()) or
            (not previous and first[0]=="--compact"), "此类任务按顺序实做，请去掉 --final-only")
    import series82
    cmd = ["--next",str(previous)] if previous else first
    for phrase in ([args.do] if previous else []) + args.then:
        cmd += ["--then",phrase]
    export = "last" if "--step" in options else "none"
    return series82.main(cmd + ["--final-only", "--step", export] + [a for a in options if a!="--step"])


def sequence(argv):
    import quick
    import do85
    args = _parse(argv)
    start = ["--on",args.on] if args.on else ["--next",str(args.next)] if args.next else []
    start += ["--do",args.do]
    if args.name:
        start += ["--name",args.name]
    options = (["--out",str(args.out)] if args.out else []) + (["--execute"] if args.execute else [])
    if args.step:
        options += ["--step"]
    if args.final_only:
        require(not any(_addition(p) for p in ([args.do] if args.next else []) + args.then),
                "追加特征需按实测几何定位，请去掉 --final-only 逐轮保存")
        first=do85.create(args.do.strip().rstrip("。")) if not args.next and not args.on else []
        return _final(args,first,options)
    if not args.execute:
        if (not args.on and not args.next and do85.create(args.do.strip().rstrip("。"))[0]=="--parametric"
                and not any(_addition(p) for p in args.then)):
            print(f"预览 {len(args.then)+1} 步，分别保存，末版如下")
            return _disk(args.do,args.then,None,options,True)
        code=quick.main(start)
        if code:
            return code
        print(f"另有 {len(args.then)} 步待上一轮结果定位，仅预览第一步。每轮独立保存。")
        return 0
    import session
    from replies86 import Replies
    import brief85
    out = args.out
    require(not os.path.lexists(out) and out.absolute()==out.resolve(),"--out 需为新的普通目录")
    controller = session.Session()
    replies = Replies()
    last = None
    dest = None
    out.mkdir(parents=True)
    try:
        notes=[]
        for i,phrase in enumerate([args.do]+args.then,1):
            dest=out/f"r{i:02d}"
            req=start if last is None else ["--next",str(last),"--do",phrase]
            if args.step and i==len(args.then)+1:
                req += ["--step"]
            req += ["--out",str(dest),"--execute"]
            log=StringIO()
            try:
                ask=session.invoke(controller, "auto", {"argv":req},log,allow_choice=True)
            except (ValueError,RuntimeError,SystemExit) as e:
                note=brief85.receipt(log.getvalue(),error=str(e))
                previous = f"。上次成功在 {last}" if last else ""
                raise ValueError(f"第 {i} 步停止，{note[:280]}{previous}") from e
            if ask:
                print(f"第 {i} 步需明确选择，见 {dest}。{brief85.line(log.getvalue())}")
                return 2
            require((dest/"verified.json").is_file() and (dest/"pack").is_dir(),
                    f"第 {i} 步没有生成模型，已停止。{brief85.line(log.getvalue())[:120]}")
            last=dest
            detail = replies.result(req,log.getvalue(),i).removeprefix(f"R{i} OK ")
            notes.append(detail)
    finally:
        controller.close()
    save_latest(out, last)
    print(f"{len(notes)} 步完成，末轮 {notes[-1]} | {last}/pack")
    return 0
