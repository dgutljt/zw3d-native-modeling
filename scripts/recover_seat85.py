"""Recover an explicit bore + rectangular cut + fourfold pattern from a finished recipe."""
import argparse
from copy import deepcopy
from pathlib import Path
import re
from assembly import require
from zw3d import write_json


def expand(bore,seed):
    require(seed["kind"]=="extrude" and seed.get("cut") and len(seed.get("points",()))==4
            and all(len(x)==2 for x in seed["points"]),"需要实测驱动孔及径向矩形槽")
    cx,cy,_=bore["base"]
    ops=[bore,seed]
    for _ in range(3):
        ops.append(dict(seed,points=[[cx-(y-cy),cy+(x-cx)] for x,y in ops[-1]["points"]]))
    return ops


def derive(src,text):
    import language83_module as lang
    import modules82 as mod
    ops=src["operations"]
    candidates=[]
    for index in range(len(ops)-2):
        bore,seed,ring=ops[index:index+3]
        if bore["kind"]!="bore" or ring["kind"]!="polar_feature" or ring["count"]!=4:continue
        try:
            d=lang._diameter(text,bore,4)
        except ValueError:
            continue
        group=expand(bore,seed)
        span,_,inner,depth=lang._locate(src,group)
        candidates.append((index,span,d,group,depth))
    require(len(candidates)==1,"未定位唯一的四向槽驱动孔。请核对驱动名、直径和原生阵列")
    i,span,d,group,depth=candidates[0]
    bore,seed=group[:2]
    x,y,_=bore["base"]
    delta=(d-bore["d"])/2
    dx=sum(pt[0]-x for pt in seed["points"])/4
    dy=sum(pt[1]-y for pt in seed["points"])/4
    r=(dx**2+dy**2)**.5
    require(r>abs(delta),"超出原槽位置")
    seed=dict(seed,points=[[a+delta*dx/r,b+delta*dy/r] for a,b in seed["points"]])
    new=expand(dict(bore,d=d),seed)
    require(abs(lang._dimensions(new[0],new[1])[1]-depth)<1.e-6,"槽深联动不成立")
    data=dict(format=1,origin=[x,y,0],source=src["name"]+"-展开",ids=[1,2,3,4,5],ops=new)
    changed=mod.apply(src,deepcopy(data),data["origin"],span,4,None)
    return dict(ops=group),data,span,changed


def main(root,text,opts):
    import seat83,modules82,model_job
    from handoff83 import Bundle
    p=argparse.ArgumentParser(allow_abbrev=False)
    p.add_argument("--execute",action="store_true")
    p.add_argument("--out",type=Path)
    p.add_argument("--step",action="store_true")
    args=p.parse_args(opts)
    require(re.search(r"槽的?深",text),"请明确槽深关系")
    require(not (root/"module.json").exists() and not (root/"seat83.json").exists(),
            "已有模块请用原模块关系修改")
    Bundle(root).inspect()
    rec=seat83.read(root/"verified.json")
    require(rec.get("resume84")==1 and rec.get("passed"),"需要完整的续建成功记录")
    src=modules82.part(root)
    old,new,span,changed=derive(src,text)
    update=seat83.can_update(root,old,new,src,changed,modules82.indices(span,len(src["operations"])))
    require(update,"原生驱动、槽阵列或余量不支持本次局改")
    msg=f'{src["name"]} {update["key"]} Ø{update["old"]:g}→{update["new"]:g}，四向槽深{update["depth"]:g}，按工序恢复联动'
    job=model_job.plan([changed])[0]
    if not args.execute:
        print("预览 "+msg)
        return 0
    require(args.out,"请指定新目录")
    seat83.execute(root,args.out,update,changed,job,True)
    write_json(args.out/"module.json",new)
    write_json(args.out/"placement.json",dict(at=new["origin"],replace=span,polar=4,driver=None))
    print(msg+f" | {args.out}/pack")
    return 0
