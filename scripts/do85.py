"""Map one explicit design intent to one existing native operation or recipe."""
import argparse
from pathlib import Path
import re

from assembly import require, digest


def _disk(text):
    """Create a flat flange without inventing a hub, extra holes or steel grade."""
    text = re.sub(r"\s+|毫米|mm", "", text, flags=re.I)
    if not re.search(r"法兰盘|圆盘",text) or "零件" in text:
        return None
    name = "法兰盘" if "法兰盘" in text else "圆盘"
    text = re.sub(r"^(?:请)?(?:画|做|新建|创建|生成|绘制|建模)?(?:一个|一件|个)?","",text)
    text = text.replace("的"+name,"").replace(name,"").strip("，,;。")
    vals={}
    for item in re.split("[，,;；、]",text):
        m = re.fullmatch(r"(孔圈直径|分度圆直径|PCD|外径|盘厚|厚度|厚|中心孔直径|中心孔|内径|直径|D)(?:为|=)?[DØΦφ]?(\d+(?:\.\d+)?)",item,re.I)
        if m:
            key=m[1].upper()
            field=("t" if "厚" in key else "b" if key in ("中心孔","中心孔直径","内径")
                   else "p" if key in ("PCD","孔圈直径","分度圆直径") else "d")
            value=m[2]
        elif (m:=re.fullmatch(r"均布(\d+)个?(?:直径|[DØΦφ])(\d+(?:\.\d+)?)的?(?:通孔|孔)",item,re.I)):
            field,value="n",m.groups()
        elif (m:=re.fullmatch(r"材料(?:为)?([\w.-]+)",item)):
            field,value="material",m[1]
        else:
            raise ValueError(f"未识别“{item[:32]}”。例：外径120的法兰盘，厚18，中心孔40，分度圆直径84，均布6个D8通孔")
        require(field not in vals,"同一项尺寸重复了")
        vals[field]=value
    require("d" in vals and "t" in vals,"请指定盘的外径和厚度")
    require(("n" in vals)==("p" in vals),"请同时说明孔圈直径、孔数、孔径")
    parts=["零件"+name,"材料"+vals.get("material","待定"),f"圆盘D{vals['d']}厚{vals['t']}"]
    if "b" in vals:parts.append("中心孔D"+vals["b"])
    if "n" in vals:
        n,d=vals["n"]
        parts.append(f"孔圈PCD{vals['p']}均布{n}孔D{d}")
    return ";".join(parts)


def create(text):
    if "参数" in text and "板" in text:
        import plate_words90
        cmd=plate_words90.create(text)
        if cmd:return cmd
    if re.match(r"零件[^;；\n]+[;；\n]\s*(?:材料|(?:闭合)?轮廓|平面原点|回转剖面)",text):
        return ["--compact",text]
    if re.search("入口|进口",text) and "出口" in text and "壁厚" in text:
        return ["--hybrid","--say",text]
    if re.fullmatch(r"(?:请)?(?:画|做|试做|试画|创建|新建|生成)?(?:一个|一件)?(?:默认|标准|示例|参数化|原生)*止口盘",text):
        return ["--parametric"]
    if text in ("示例弯管","双弯管示例"):
        return ["--path","--demo"]
    flat=_disk(text)
    if flat:return ["--compact",flat]
    return ["--say",text]


def _leaf(job):
    """Opening a saved model without the recipe is an explicit geometry branch."""
    if job.is_file():return job
    if (job/"select84.json").is_file() or (job/"direct.json").is_file():return job
    from handoff83 import Bundle
    b=Bundle(job)
    b.inspect()
    files=list((job/"pack").glob("*.Z3PRT"))
    require(len(files)==1 and str(Path("pack")/files[0].name).replace("\\","/") in b.files,
            "请指定一个已核对的独立零件")
    file=files[0]
    require(digest(file)==b.files["pack/"+file.name],"零件内容已变化")
    return file


def _locate(text):
    import locate83
    try:
        locate83.parse(text)
    except ValueError:
        return False
    return True


def _addition(text):
    return bool(re.search(r"倒角|圆角|长圆槽|长圆孔|矩形槽|矩形凸台|圆凸台|圆槽|环槽|环形槽|斜面|(?:沉孔|沉头)(?=\s*(?:[DdØΦφ]|直径)\d)|局部\s*[(（]|(?:顶面|底面|端面|平面|面上|面).*(?:均布|通孔|盲孔|镜像|阵列|开槽|凸台)",text))


def _profile_job(root):
    """A typed profile slot is a design parameter, not a recovered radial slot."""
    path = root/"design.json"
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 4_000_000:
        return False
    from edit_plan import _read
    doc = _read(path)[0]
    labels = doc.get("labels") if isinstance(doc,dict) else None
    import lathe93
    return isinstance(labels,dict) and (labels.get("轮廓厚度")=="profileT" or lathe93.active(doc))


def select(job,text,opts):
    """Do not request STEP when a live turn only asks for candidates."""
    import select84
    if "--step" in opts:
        names=select84.names_at(job) if hasattr(select84,"names_at") else {}
        requests=select84.parse(text,names=names) if names else select84.parse(text)
        if not any(r["verb"] for r in requests):opts.remove("--step")
    return ["--select",str(job),"--say",text,*opts]


def route(argv):
    p=argparse.ArgumentParser(prog="quick.py",allow_abbrev=False,
        description="新建用 --do，单件用 --on 零件 --do，续改用 --next 上轮 --do。默认只预览。",
        epilog='可接 --then "下一步" 连改。仅交付末版时，支持合并的参数改型可加 --final-only。示例见 --index。')
    source=p.add_mutually_exclusive_group()
    source.add_argument("--on",type=Path,help="已有单件或作业，追加示例见 --append -h")
    source.add_argument("--next",type=Path,help="上轮完整作业目录")
    p.add_argument("--do",required=True,metavar="要求")
    p.add_argument("--name",help="给选中或追加的特征命名，便于续改")
    p.add_argument("--step",action="store_true",help="在支持的任务中另导 STEP")
    p.add_argument("--out",type=Path,help="执行时指定新目录")
    p.add_argument("--execute",action="store_true",help="授权后后台执行")
    if len(argv)==1 and argv[0] in ("--do","--on"):
        p.error('请用 --do "建模要求" 或 --on 单件 --do "改动要求"。示例见 --index')
    a=p.parse_args(argv)
    text=a.do.strip().rstrip("。")
    require(0<len(text)<=12000 and "\0" not in text and not text.startswith("--"),"请给出一条完整的建模要求")
    require(not a.execute or a.out,"执行请指定 --out 新目录")
    options=(["--step"] if a.step else [])+(["--out",str(a.out)] if a.out else [])+(["--execute"] if a.execute else [])
    root=a.on or a.next
    if not root:
        require(a.name is None,"--name 用于命名已选几何")
        cmd=create(text)
        if cmd[0] in ("--say","--compact") and a.step:
            require(cmd[0]=="--compact" or re.search(r"板",text),"此新建方式请用专用入口指定导出，或去掉 --step")
            options.remove("--step")
        return cmd+options
    require(root.exists() and not root.is_symlink(),"找不到指定单件或作业目录")
    if root.is_dir() and root.name.casefold()=="pack":root=root.parent
    if a.next:require(root.is_dir(),"--next 指定上轮作业目录，独立文件请用 --on")
    if a.name is None and text in ("查看上轮","查结构","看结构","索引") and a.next:
        require(not options,"查结构无需执行、导出或指定新目录")
        return ["--index",str(root)]
    from point90 import FOCUS
    focus = re.fullmatch(rf"(?:查|查看)({FOCUS})",text)
    if a.next and not (root/"chain86.json").exists():
        import plate_words90
        if plate_words90.is_job(root):
            require(a.name is None,"改原生参数板尺寸无需 --name，另加工序请使用 --on")
            if focus:
                require(not options,"查询不执行建模或导出")
                return ["--index",str(root),"--focus",focus[1]]
            return plate_words90.edit(root,text,options)
    if a.next and a.name is None and focus and _profile_job(root):
        require(not options,"查轮廓或剖面无需执行、导出或指定新目录")
        return ["--index",str(root),"--focus",focus[1]]
    is_selected=(root/"select84.json").is_file()
    direct=(root/"direct.json").is_file()
    # Parse the complete addition before choosing a branch. A sentence about
    # changing a chamfer dimension can still refer to the original design.
    import geometry85
    try:
        addition = geometry85.parse(text)
    except ValueError:
        addition = None
    if addition is not None and not (a.on and not is_selected and _locate(text)):
        if a.name is not None:
            options += ["--name", a.name]
        return ["--append", str(root), "--say", text, *options]
    if a.next and (root/"chain86.json").exists():
        require(a.name is None, "请在新增特征时命名，单独几何选改另用 --on")
        return ["--chain86", str(root), text, *options]
    if a.next and (root/"append85.json").is_file():
        # A truncated V8.6 job must never silently fall back to direct editing.
        from append85 import _record
        require(not any("chain86_sha256" in _record(root / file)
                        for file in ("append85.json", "verified.json")), "缺少追加工序记录，请使用完整作业")
    attached=a.next and not is_selected and not direct
    if attached and a.name is None:
        # A design may use a direct driver edit. That path only exports STEP
        # when the request reaches continuity and quick_batch with --step.
        if (root/"module.json").is_file() and "--step" in options:
            options.remove("--step")
        if ((root/"input.json").is_file() and not (root/"module.json").exists()
                and re.search("槽的?深",text) and not _profile_job(root)):
            return ["--derived-seat",str(root),text,*options]
        return ["--next",str(root),"--say",text,*options]
    if a.name is not None:
        options+=["--name",a.name]
        return select(_leaf(root),text,options)
    if not is_selected and _locate(text):
        return ["--locate",str(_leaf(root)),"--say",text,*options]
    if _addition(text):
        return ["--append",str(root),"--say",text,*options]
    if direct and not is_selected and re.match(r"再(?:加|减|增加|减少|改为)",text):
        return ["--direct",str(root),"--say",text,*options]
    return select(_leaf(root),text,options)


def main(argv):
    import quick
    cmd=route(argv)
    if cmd[0]=="--chain86":
        import chain86
        return chain86.revise(Path(cmd[1]),cmd[2],cmd[3:])
    if cmd[0]=="--derived-seat":
        from recover_seat85 import main as recover
        return recover(Path(cmd[1]),cmd[2],cmd[3:])
    try:
        return quick.main(cmd)
    except ValueError as exc:
        # An invalid named addition can fall through to geometry selection.
        # Recover its precise syntax error only if that parser also rejected it.
        if cmd[0]=="--select" and str(exc).startswith("请明确几何目标") and _addition(cmd[3]):
            import geometry85
            geometry85.parse(cmd[3])
        raise
