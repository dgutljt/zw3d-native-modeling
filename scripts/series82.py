"""Build linked design revisions in one isolated call. No always-on server."""
import argparse
from copy import deepcopy
from pathlib import Path
import json
import re
import shutil
import time
import compact_model
import design
import lathe93
import model_job
from assembly import require, digest
from zw3d import write_json


def append_hole(doc, words):
    """A point on the top face of a plate, not a free world-space cut."""
    n = r"(-?\d+(?:\.\d+)?)"
    hit = re.fullmatch(r"Z通孔"+n+r"@\("+n+","+n+","+n+r"\)", words.replace(" ", ""))
    if not hit:
        return None
    d,x,y,z = map(float, hit.groups())
    ps = doc["parameters"]
    require("t" in ps and "L" in ps and "W" in ps and z==ps["t"] and d>0
            and doc["model"]["operations"][0].get("min")==["=-L/2","=-W/2",0],
            "追加通孔需指定底板顶面点")
    new=deepcopy(doc)
    k=1
    while f"addD{k}" in ps:k+=1
    key=f"addD{k}"
    new["parameters"][key]=d
    new["labels"][f"追加孔{k}直径"]=key
    new["checks"][f"追加孔{k}边界"]=f"{key} < min(L-{abs(x)*2:.10f},W-{abs(y)*2:.10f})"
    new["model"]["operations"].append(dict(kind="hole",base=[x,y,-1],d="="+key,length="=t+2"))
    return new


def revisions(args):
    require(1<=len(args.then)<=15,"每批给 1 至 15 条续改")
    out=[]
    source=None
    if args.compact:
        specs,doc=compact_model._compile(args.compact)
        require(doc is not None,"系列批建不能作为单件续改起点")
        prev={}; gen=0
        out.append((gen,doc,specs[0],{},[]))
    else:
        doc,source,gen,prev=design.load_previous(args.next)
    for words in args.then:
        require(words.strip(),"空白续改")
        new=append_hole(doc,words)
        if new:
            spec=design.resolve(new)
            edits={}; linked=["追加底板通孔"]
        else:
            new,_,spec,edits,linked=design.revise(doc,words,prev,history=True)
            if not edits:continue
        gen+=1
        out.append((gen,new,spec,edits,linked))
        prev=edits
        doc=new
    return out,source


def main(argv):
    p=argparse.ArgumentParser(prog="quick.py",allow_abbrev=False)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--compact")
    g.add_argument("--next",type=Path)
    p.add_argument("--then",action="append",required=True)
    p.add_argument("--step",choices=("last","all","none"),default="last")
    p.add_argument("--out",type=Path)
    p.add_argument("--execute",action="store_true")
    p.add_argument("--final-only",action="store_true",help="只生成最后一版，仍逐句计算设计关系")
    args=p.parse_args(argv)
    start=time.monotonic()
    items,source=revisions(args)
    if not items:
        print("与上轮相同，未启动中望。")
        return 0
    first_round, end_round = items[0][0],items[-1][0]
    revisions_for_preview = items
    if args.final_only and len(items)>1:
        # Evaluate every change in order above. Persist only the requested part.
        items = items[-1:]
    specs=[dict(s,name=s["name"]+f"_R{n:02}") if i+1<len(items) else s
           for i,(n,doc,s,edits,linked) in enumerate(items)]
    jobs = model_job.plan(specs)
    line=f'{specs[-1]["name"]} R{items[0][0]}→R{items[-1][0]}，{len(items)} 版，STEP {args.step}'
    if args.final_only:
        line=f'{specs[-1]["name"]} R{first_round}→R{end_round}，仅建末版，共 {len(jobs[-1]["steps"])} 步'
    if not args.execute:
        dims = compact_model.disk_summary(items[-1][1]) if args.compact else ""
        doc = items[-1][1]
        if args.final_only and (doc.get("labels",{}).get("轮廓厚度")=="profileT" or lathe93.active(doc)):
            touched = list(dict.fromkeys(k for row in revisions_for_preview for k in row[3]))
            if "端面孔" in doc.get("features",{}):
                from flange_circle96 import short
                dims = short(doc,items[-1][2],touched)
            if not dims:
                dims = "、".join(f"{design.cn.label(doc,k)}{doc['parameters'][k]:.12g}{design.cn.unit(doc,k)}"
                                for k in touched[:4])
                if len(touched)>4:
                    dims += f"等{len(touched)}项"
        print("预览 "+line+("；"+dims if dims else ""))
        return 0
    dest=(args.out or Path(time.strftime("zw_%Y%m%d_%H%M%S"))).absolute()
    require(not dest.exists() and dest.resolve()==dest,"请指定未使用的作业目录")
    dest.mkdir(parents=True)
    batch=dest/"history"
    model_job.build(specs,batch,True,step=args.step,quiet=True)
    result=json.loads((batch/"verified.json").read_text("utf-8-sig"))
    if source:require(digest(source["path"])==source["sha256"],"源件在执行期间变化")
    name=specs[-1]["name"]
    prt=name+".Z3PRT"
    (dest/"pack").mkdir()
    hashes={}
    for ext in (".Z3PRT",".stp"):
        f=name+ext
        if f in result["files_sha256"]:
            shutil.copyfile(batch/"pack"/f,dest/"pack"/f)
            hashes[f]=digest(dest/"pack"/f)
            require(result["files_sha256"][f]==hashes[f],"最终件与原生回读不符")
    gen,doc,spec,edits,linked=items[-1]
    write_json(dest/"input.json",[spec])
    write_json(dest/"verified.json",dict(parts={name:result["parts"][name]},files_sha256=hashes))
    write_json(dest/"design.json",doc)
    parent=(result["files_sha256"][specs[-2]["name"]+".Z3PRT"] if len(specs)>1 else
            source["sha256"] if source else None)
    write_json(dest/"design_state.json",dict(format=1,generation=gen,method="合批重建",
         changes=edits,linked=linked,parent_sha256=parent,sha256=hashes[prt],design_sha256=design.fingerprint(doc)))
    write_json(dest/"series.json",dict(sessions=1,seconds=round(time.monotonic()-start,3),
        revisions=[dict(round=n,part=specs[i]["name"],changes=e,linked=l) for i,(n,_,_,e,l) in enumerate(items)]))
    print(line+f'。1 次会话，已重开，见 {args.out or dest.name}/pack')
    return 0
