"""Execute a short list with measured checkpoints, or build one requested final design."""
import argparse
from contextlib import redirect_stdout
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


def _disk_change(profile, current, text, root=None):
    import drive83 as drive
    from language83_drive import assignments, _LABELS
    prefix = "hub" if profile == "compact" else "pilot"
    labels = dict(_LABELS, 止口直径=prefix+"D", 止口高度=prefix+"H")
    params = drive.drivers(current)
    doc = dict(model={"name": drive.filename(profile)}, parameters=params,
               labels={s:k for s,k in labels.items() if k in params})
    patch = assignments(root, doc, current, text)
    fields = drive.parse([patch[patch.index("--set")+1]],profile)
    return drive.validate({**current, **fields},profile)


def _disk(first, following, root, options, final):
    """Compose relative changes in memory. Only explicit --final-only can skip models."""
    import drive83 as drive
    if root:
        profile, original, _, _ = drive.previous(root)
        current = original.copy()
        changes = [first,*following]
    else:
        profile = "compact"
        original = {}
        current = drive.DEFAULTS[profile].copy()
        changes = following
    for step,text in enumerate(changes, 1 if root else 2):
        try:
            current = _disk_change(profile,current,text,root)
        except ValueError as exc:
            raise ValueError(f"第 {step} 步，{exc}") from exc
    diff = {k:v for k,v in current.items() if original.get(k)!=v}
    require(diff,"合并后与基版相同，未启动中望")
    if not final:
        return
    task = ["--next",str(root)] if root else []
    if root and diff.keys() & drive.STRUCTURE:
        task.append("--rebuild")
    task += ["--set", ",".join(f"{k}={v:g}" for k,v in diff.items())]
    return drive.main(task+options)


class _StepName(argparse.Action):
    """Retain the location of each name, including --then= and --name= forms."""
    def __call__(self, parser, namespace, values, option_string=None):
        names = getattr(namespace, self.dest) or []
        names.append((1 + len(namespace.then or ()), option_string, values))
        setattr(namespace, self.dest, names)


def _first_target(args):
    """A single --name was historically a first-step option, even at the end."""
    import select84
    root = args.on or args.next
    if not root:
        return False
    if _addition(args.do):
        return True
    path = Path(root)
    if path.name.casefold()=="pack":
        path = path.parent
    if args.next and (path/"chain86.json").is_file():
        return False
    try:
        queries = select84.parse(args.do, names=select84.names_at(path))
    except ValueError:
        return False
    return len(queries)==1 and bool(queries[0]["verb"])


def _bindings(args):
    if not args.names:
        return {}
    from select84 import selection_name
    from select84_names import HOLE_ROLES
    from geometry85 import parse
    require(not args.final_only or not (args.on or args.next), "已有作业新增命名请去掉 --final-only")
    bound = {}
    for index, flag, value in args.names:
        if flag == "--then-name":
            require(index>1, "--then-name 放在要命名的 --then 之后")
        elif len(args.names)==1 and index>1 and _first_target(args):
            index = 1
        require(index not in bound, f"第 {index} 步不能重复命名")
        name = selection_name(value)
        require(name not in bound.values(), f"本批中 {name} 已用于其他步骤")
        text = args.do if index==1 else args.then[index-2]
        if index==1:
            require(_first_target(args), "首步只可给已有单件上的新增特征或选改目标命名")
        if _addition(text):
            kind = parse(text.strip().rstrip("。"))["kind"]
            require(name not in HOLE_ROLES or kind in (1,6,10), f"第 {index} 步，孔的名称需要选中孔壁")
        else:
            require(index==1, f"第 {index} 步只可给新增特征命名，请将 --name 放在该 --then 后")
        bound[index] = name
    return bound


def _summary(names):
    return "，命名 " + "、".join(f"第{i}步={v}" for i,v in names.items()) if names else ""


def validate_then(phrases):
    require(1<=len(phrases)<=15 and all(v.strip() and "--" not in v and v.isprintable()
            and len(v)<=512 for v in phrases), "每批 1 至 15 条简短后续操作")


def _parse(argv):
    p = argparse.ArgumentParser(prog="quick.py --do … --then …", allow_abbrev=False)
    source=p.add_mutually_exclusive_group()
    source.add_argument("--on")
    source.add_argument("--next",type=Path)
    p.add_argument("--do",required=True)
    p.add_argument("--then",action="append",required=True)
    p.add_argument("--name","--then-name",dest="names",action=_StepName,metavar="名称",
                   help="将 --name 放在对应新增步骤之后。仅命名后续一步可用 --then-name")
    p.add_argument("--out",type=Path)
    p.add_argument("--final-only",action="store_true",help="合并可计算的参数改型，只交付最后一版")
    p.add_argument("--step",action="store_true")
    p.add_argument("--execute",action="store_true")
    args=p.parse_args(argv)
    validate_then(args.then)
    require(not args.execute or args.out,"执行请指定 --out 新目录")
    if args.names or args.final_only:
        flags = [v.partition("=")[0] for v in argv]
        require(flags.count("--do")==1 and flags.index("--do")<flags.index("--then"),
                "批次请先给一个 --do，再按顺序使用 --then")
    args.names = _bindings(args)
    return args


def _final(args, first, options):
    """Never silently rebuild a geometric branch or lose appended features."""
    require(not args.names and not args.on,"--final-only 仅用于参数盘或可关联设计的连续尺寸修改")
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


def _compact_prefix(args, initial, prefix):
    """Only validate known single-part revisions before the first measured edit."""
    import compact_model
    import design
    import language83_design
    import model_job
    specs,doc = compact_model._compile(initial)
    if not doc:
        return False
    model_job.plan(specs)
    previous, touched = {}, {}
    done = 1
    for step, raw in enumerate(prefix,2):
        text = raw.strip().rstrip("。")
        # These go to --index or measured seat recovery, not to design.revise.
        if (text in ("查看上轮","查结构","看结构","索引")
                or (re.search("槽的?深",text) and doc["labels"].get("轮廓厚度")!="profileT")):
            break
        try:
            words = language83_design.expand(doc,text)
            new,_,spec,changes,_ = design.revise(doc,words,previous,history=True)
            require(changes,"尺寸未变，逐轮保存需要实际改动")
            model_job.plan([spec])
        except ValueError as exc:
            raise ValueError(f"第 {step} 步，{exc}") from exc
        previous = changes
        touched.update(changes)
        doc, done = new, step
    if args.execute or done==1:
        return False
    detail = compact_model.disk_summary(doc)
    if "端面孔" in doc.get("features",{}):
        from flange_circle96 import short
        detail = short(doc,spec,touched)
    if not detail:
        detail = "、".join(f"{design.cn.label(doc,k)}{doc['parameters'][k]:.12g}{design.cn.unit(doc,k)}"
                          for k in list(touched)[:4])
        if len(touched)>4:
            detail += f"等{len(touched)}项"
    remaining = len(args.then)+1-done
    header = (f"前 {done} 步参数已预检，余下 {remaining} 步待实测定位{_summary(args.names)}"
              if remaining else f"预览 {done} 步，分别保存，末版")
    print(f"{header} | {specs[0]['name']} {detail}")
    return True


def _preview_prefix(args):
    """Check certain dimensions even before a later step needs measured geometry.

    A preview never starts a native controller. Keep measured selections in
    their original order. Never predict a measurement on a yet-unbuilt face.
    """
    if args.on or args.next:
        return False
    import do85
    first = do85.create(args.do.strip().rstrip("。"))
    if first[0] not in ("--parametric", "--hybrid", "--compact"):
        return False
    prefix = []
    for step, text in enumerate(args.then,2):
        if _addition(text) or step in args.names:
            break
        prefix.append(text)
    if not prefix:
        return False
    if first[0]=="--compact":
        return _compact_prefix(args,first[1],prefix)
    full = len(prefix)==len(args.then)
    buf = StringIO()
    with redirect_stdout(buf):
        if first[0]=="--parametric":
            _disk(args.do,prefix,None,[],not args.execute)
        else:
            import hybrid
            cmd=first[1:]
            for text in prefix:
                cmd.extend(["--then",text])
            hybrid.main(cmd)
    if args.execute:
        return False
    if full:
        print(f"预览 {len(prefix)+1} 步，分别保存，末版如下")
    else:
        print(f"前 {len(prefix)+1} 步参数已预检，余下 {len(args.then)-len(prefix)} 步待实测定位{_summary(args.names)}。")
    print(buf.getvalue().strip())
    return True


def sequence(argv):
    import quick
    import do85
    args = _parse(argv)
    start = ["--on",args.on] if args.on else ["--next",str(args.next)] if args.next else []
    start += ["--do",args.do]
    if 1 in args.names:
        start += ["--name",args.names[1]]
    options = (["--out",str(args.out)] if args.out else []) + (["--execute"] if args.execute else [])
    if args.step:
        options += ["--step"]
    import plate_words90
    previous=args.next
    if previous and previous.name.casefold()=="pack":previous=previous.parent
    fresh=not args.next and not args.on
    plate=plate_words90.create(args.do) if fresh else None
    if plate or previous and plate_words90.is_job(previous):
        return plate_words90.sequence(args,plate,options)
    if args.final_only:
        first=do85.create(args.do.strip().rstrip("。")) if fresh else []
        if any(_addition(p) for p in ([args.do] if args.next else []) + args.then):
            require(first and first[0] in ("--compact","--parametric"),
                    "此类追加需逐轮定位，请去掉 --final-only")
            from compose87 import create
            return create(args,first,options)
        return _final(args,first,options)
    if _preview_prefix(args):
        return 0
    if not args.execute:
        code=quick.main(start)
        if code:
            return code
        print(f"另有 {len(args.then)} 步待上一轮结果定位，仅预览第一步。每轮独立保存{_summary(args.names)}。")
        return 0
    return run_rounds(start,args.then,args.out,step=args.step,names=args.names)


def run_rounds(start, then, out, *, step, names=None):
    """Execute a validated first request and one verified --next per edit."""
    import session
    from replies86 import Replies
    import brief85
    names = names or {}
    require(not os.path.lexists(out) and out.absolute()==out.resolve(),"--out 需为新的普通目录")
    controller = session.Session()
    replies = Replies()
    last = None
    dest = None
    out.mkdir(parents=True)
    try:
        notes=[]
        for i,phrase in enumerate([None,*then],1):
            dest=out/f"r{i:02d}"
            req=list(start) if last is None else ["--next",str(last),"--do",phrase]
            if i>1 and i in names:
                req += ["--name",names[i]]
            if step and i==len(then)+1:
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
            if i in names:
                marker=dest/"select84.json"
                require(marker.is_file() and not marker.is_symlink() and
                        json.loads(marker.read_text("utf-8-sig")).get("named")==names[i],
                        f"第 {i} 步未确认绑定 {names[i]}，停止续改")
            last=dest
            detail = replies.result(req,log.getvalue(),i).removeprefix(f"R{i} OK ")
            notes.append(detail)
    finally:
        controller.close()
    save_latest(out, last)
    print(f"{len(notes)} 步完成{_summary(names)}，末轮 {notes[-1]} | {last}/pack")
    return 0
