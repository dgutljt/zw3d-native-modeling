"""Find a named saved module in one explicit folder. Apply only to a unique current match."""
import argparse
import json
from pathlib import Path
from assembly import require
import modules82 as mod


def group(f):
    require(f.is_file() and not f.is_symlink() and f.stat().st_size<=1048576,"需要本地小型特征组文件")
    g=json.loads(mod.read(f))
    require(isinstance(g,dict) and g.get("format")==1 and isinstance(g.get("ops"),list)
            and g["ops"] and all(isinstance(op,dict) and "kind" in op for op in g["ops"])
            and len(g["ids"])==len(g["ops"]),"特征组格式不完整")
    mod.ft.vector(g["origin"])
    return g


def search(folder,word):
    require(folder.is_dir() and not folder.is_symlink(),"请选择一个本地特征目录")
    keys=word.lower().split()
    hits=[]
    for f in sorted(folder.glob("*.json")):
        if not all(x in f.stem.lower() for x in keys):continue
        try:g=group(f)
        except (ValueError,KeyError,TypeError,UnicodeError,OSError):continue
        ops=list(dict.fromkeys(op["kind"] for op in g["ops"]))
        hits.append(f"{f.name[:40]} {len(g['ops'])}步 "+"/".join(ops[:3])[:42])
        if len(hits)>4:break
    require(hits,"没有匹配的命名特征组")
    return " · ".join(hits[:4])+(" …请缩小范围" if len(hits)>4 else "")


def command(root,f,words):
    import language83_module as lang
    src=mod.part(root)
    ops=group(f)["ops"]
    args=["--use",str(f),"--on",str(root)]
    pos=lang._seat_positions(src,ops)
    if pos:
        words=words.strip().rstrip("。").replace("改到","改为").replace("改至","改为")
        mod.tune({"ops":ops},words)
        return [*args,"--replace",pos,"--say",words]
    span,ring,_,_=lang._locate(src,ops)
    d=lang._diameter(words,ops[0],ring["count"])
    return [*args,"--replace",span,"--diameter",str(d),"--polar",str(ring["count"])]


def main(argv):
    p=argparse.ArgumentParser(allow_abbrev=False)
    if argv[0]=="--library":
        p.add_argument("--library",type=Path,required=True)
        p.add_argument("--find",default="")
        a=p.parse_args(argv)
        print(search(a.library,a.find))
        return 0
    p.add_argument("--next",type=Path,required=True)
    p.add_argument("--group",type=Path,required=True)
    p.add_argument("--say",required=True)
    p.add_argument("--out")
    p.add_argument("--execute",action="store_true")
    a=p.parse_args(argv)
    args=command(a.next,a.group,a.say)
    return mod.main(args+(["--out",a.out] if a.out else [])+(["--execute"] if a.execute else []))
