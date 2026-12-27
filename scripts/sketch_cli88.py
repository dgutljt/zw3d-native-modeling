"""Optional offline diagram of a resolved profile. No native modeling, browser or CAD."""
import argparse
import os
from pathlib import Path
from assembly import require


def save_view(spec, path):
    import sketch88
    out=Path(path).absolute()
    require(out.suffix.lower()==".svg" and not out.drive.startswith("\\\\")
            and ":" not in out.name and not (os.path.isreserved(out) if hasattr(os.path,"isreserved") else out.is_reserved())
            and out.parent.is_dir() and out.resolve()==out and not os.path.lexists(out),
            "草图请指定已有目录下未用过的 .svg 文件")
    data=sketch88.render(spec)
    with out.open("xb") as f:
        f.write(data)
    print(f"局部轮廓图 | {path}")


def main(argv):
    p=argparse.ArgumentParser(prog="quick.py",allow_abbrev=False,
        description="从轮廓描述或保留的单件作业离线绘制局部 UV 示意图。只写新的 SVG。")
    p.add_argument("--sketch",required=True,type=Path,metavar="预览.svg")
    p.add_argument("--do",help="从头建模的轮廓描述，或对上轮作业的修改")
    p.add_argument("--next",type=Path,dest="job",help="完整的单件轮廓作业")
    p.add_argument("--then",action="append",default=[],help="后续的明确尺寸修改")
    args=p.parse_args(argv)
    import design
    import model_job
    if args.job is not None:
        from flow86 import latest
        path=args.job.parent if args.job.name.casefold()=="pack" else args.job
        doc,_,_,prev=design.load_previous(latest(path))
        changes=([args.do] if args.do is not None else [])+args.then
    else:
        import compact_model
        require(args.do,"请给出 --do 轮廓描述或 --next 作业")
        _,doc=compact_model._compile(args.do)
        changes=args.then
        prev={}
    require(doc and doc["labels"].get("轮廓厚度")=="profileT",
            "仅支持本工具建立的单闭环轮廓。单件 STEP 请用 --view")
    require(len(args.then)<=15,"最多 15 项 --then")
    spec=design.resolve(doc)
    model_job.plan([spec])
    for i,words in enumerate(changes,1):
        try:
            require(words.strip(),"请输入明确尺寸")
            new,_,spec,edits,_=design.revise(doc,words,prev)
            model_job.plan([spec])
            prev={k:[doc["parameters"][k],v] for k,v in edits.items()}
            doc=new
        except ValueError as exc:
            raise ValueError(f"第 {i} 次修改，{exc}") from exc
    save_view(spec,args.sketch)
    return 0
