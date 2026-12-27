"""Optional offline diagram of a resolved profile. No native modeling, browser or CAD."""
import argparse
import os
from pathlib import Path
from assembly import require
import lathe93


def save_view(spec, path, *, doc=None):
    import sketch88
    out=Path(path).absolute()
    require(out.suffix.lower() in (".svg",".html") and not out.drive.startswith("\\\\")
            and ":" not in out.name and not (os.path.isreserved(out) if hasattr(os.path,"isreserved") else out.is_reserved())
            and out.parent.is_dir() and out.resolve()==out and not os.path.lexists(out),
            "草图请指定已有目录下未用过的 .svg 或 .html 文件")
    lathe = doc and lathe93.active(doc)
    if lathe:
        from lathe_drawing93 import render
        data=render(spec,html=out.suffix.lower()==".html")
    elif out.suffix.lower()==".html":
        import sheet90
        require(doc is not None, "交互版需要关联设计记录")
        data=sheet90.render(spec,doc)
    else:
        data=sketch88.render(spec)
    with out.open("xb") as f:
        f.write(data)
    print(("回转剖面图" if lathe else "局部轮廓图")+f" | {path}")


def main(argv):
    p=argparse.ArgumentParser(prog="quick.py",allow_abbrev=False,
        description="从轮廓描述或保留的单件作业离线绘制局部 UV 或回转剖面 Z/R 示意图。只写新的 SVG 或交互 HTML。")
    p.add_argument("--sketch",required=True,type=Path,metavar="预览.svg")
    p.add_argument("--do",help="从头建模的轮廓描述，或对上轮作业的修改")
    p.add_argument("--next",type=Path,dest="job",help="完整的单件轮廓作业")
    p.add_argument("--then",action="append",default=[],help="后续的明确尺寸修改")
    args=p.parse_args(argv)
    require(len(args.then)<=15,"最多 15 项 --then")
    import plate_words90
    if args.job is not None:
        from flow86 import latest
        path=args.job.parent if args.job.name.casefold()=="pack" else args.job
        path=Path(latest(path))
    else:
        path=None
    plate=plate_words90.sketch_request(args,path)
    if plate:
        spec,doc=plate
        save_view(spec,args.sketch,doc=doc)
        return 0
    import design
    import model_job
    if args.job is not None:
        doc,_,_,prev=design.load_previous(path)
        changes=([args.do] if args.do is not None else [])+args.then
    else:
        import compact_model
        require(args.do,"请给出 --do 轮廓描述或 --next 作业")
        _,doc=compact_model._compile(args.do)
        changes=args.then
        prev={}
    require(doc and (doc["labels"].get("轮廓厚度")=="profileT" or lathe93.active(doc)),
            "仅支持本工具建立的单闭环轮廓。单件 STEP 请用 --view")
    spec=design.resolve(doc)
    model_job.plan([spec])
    for i,words in enumerate(changes,1):
        try:
            require(words.strip(),"请输入明确尺寸")
            new,_,spec,prev,_=design.revise(doc,words,prev,history=True)
            model_job.plan([spec])
            doc=new
        except ValueError as exc:
            raise ValueError(f"第 {i} 次修改，{exc}") from exc
    save_view(spec,args.sketch,doc=doc)
    return 0
