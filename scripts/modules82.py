"""Reusable local feature sets. Source numbers are 1-based recipe references."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import re
import time
from assembly import require, digest
import features as ft
import model_job
import patterns
from zw3d import write_json


def read(path):
    return path.read_text(encoding="utf-8-sig")


def part(path):
    src=json.loads(read(path/"input.json" if path.is_dir() else path))
    if isinstance(src,list):
        require(len(src)==1,"请指定一个单件输入")
        src=src[0]
    model_job.plan([src])
    if path.is_dir():
        rec=json.loads(read(path/"verified.json"))
        f=src["name"]+".Z3PRT"
        require(digest(path/"pack"/f)==rec["files_sha256"][f],"原生件已变动，无法使用旧工序")
        if (path/"plan.json").is_file():
            actual=json.loads(read(path/"plan.json"))
            if isinstance(actual,list):
                require(model_job.plan([src])[0]["steps"]==actual[0]["steps"],"工序已变动")
    return src


def indices(text,limit):
    ids=[]
    for span in text.split(","):
        hit=re.fullmatch(r"(\d+)(?:-(\d+))?",span)
        require(hit,"用 1,3-5 表示工序号")
        a,b=int(hit[1]),int(hit[2] or hit[1])
        require(1<=a<=b<=limit,"工序号越界")
        ids.extend(range(a,b+1))
    require(ids==sorted(set(ids)),"按原始顺序选择互不重复的工序")
    return ids


def pack(src,take,center):
    ids=indices(take,len(src["operations"]))
    return dict(format=1,origin=center,source=src["name"],ids=ids,
                ops=[deepcopy(src["operations"][i-1]) for i in ids])


def bind(data,fields):
    out=deepcopy(data)
    if not fields:return out
    used=set()
    for item in fields.split(","):
        hit=re.fullmatch(r"(\d+)\.([A-Za-z_]+)(?:\.([1-9]\d*(?:\.[1-9]\d*)?))?=(-?\d+(?:\.\d+)?)",item.strip())
        require(hit,"尺寸写成 1.d=32 或 2.size.1=45")
        i=int(hit[1]);prop=hit[2]
        require(1<=i<=len(out["ops"]),"请输入模块内部序号")
        obj=out["ops"][i-1]
        require(prop in obj and (i,prop,hit[3]) not in used,"找不到尺寸或重复赋值")
        used.add((i,prop,hit[3]))
        if hit[3]:
            for sub in hit[3].split("."):
                obj=obj[prop];prop=int(sub)-1
                require(isinstance(obj,list) and 0<=prop<len(obj),"分量越界")
        require(type(obj[prop]) in (int,float),"只能设置数值")
        value=ft.mm(float(hit[4]))
        if prop=="count":
            require(value.is_integer(),"数量必须为整数")
            value=int(value)
        obj[prop]=value
    return out


def radial(ops,n):
    """Replace exactly congruent radial slot extrusions with one native feature array."""
    require(2<=n<=160 and len(ops)>n and ops[0]["kind"]=="bore","先选座孔和紧随的各向槽")
    x,y,_=ops[0]["base"]
    seed=ops[1]
    require(seed["kind"]=="extrude" and seed.get("cut") and len(seed["points"])==4 and
            all(len(p)==2 for p in seed["points"]),"首槽需为直边四边形切除")
    for i,slot in enumerate(ops[2:n+1],1):
        a=2*math.pi*i/n
        require(dict(slot,points=seed["points"])==seed and len(slot["points"])==4,
                "槽的切除参数不一致")
        for (u,v),p in zip(seed["points"],slot["points"]):
            target=[x+(u-x)*math.cos(a)-(v-y)*math.sin(a),y+(v-y)*math.cos(a)+(u-x)*math.sin(a)]
            require(len(p)==2 and math.dist(target,p)<1e-6,"各槽不为等角同形，不可合并")
    return dict(kind="polar_feature",center=[x,y],count=n,
                pcd=2*math.dist([x,y],[sum(p[i] for p in seed["points"])/4 for i in range(2)]))


def shifted(op,offset):
    if not any(offset):return deepcopy(op)
    if op["kind"] in ("bore","revolve_at"):
        key="base" if op["kind"]=="bore" else "origin"
        return dict(op,**{key:[v+d for v,d in zip(ft.vector(op[key]),offset)]})
    if op["kind"]=="bolt_circle":
        result=deepcopy(op)
        result["center"]=[x+d for x,d in zip(op.get("center",[0,0]),offset)]
        result["z"]+=offset[2]
        if "counterbore" in result:result["counterbore"]["z"]+=offset[2]
        return result
    if op["kind"]=="polar_feature":
        return dict(op,center=[i+d for i,d in zip(op["center"],offset)])
    return patterns._transform(op,offset)


def located(data,to,driver=None):
    ops=deepcopy(data["ops"])
    delta=[a-b for a,b in zip(to,data["origin"])]
    if driver:
        require(sum(o["kind"]=="bore" for o in ops)==1,"重命名只支持单个驱动孔")
        for op in ops:
            if op["kind"]=="bore":op["variable"]=driver
    ids=data["ids"]
    require(len(ops)==len(ids) and ops,"无效的特征组")
    return dict(data,origin=list(to),ops=[shifted(op,delta) for op in ops])


def apply(base,data,to,replace,polar=0,driver=None):
    ops=located(data,to,driver)["ops"]
    target=deepcopy(base["operations"])
    slots=indices(replace,len(target)) if replace else []
    compressed=bool(slots and polar>2 and len(slots)==len(ops)-polar+2)
    require(not replace or len(slots)==len(ops) or compressed,"替换时应一一对应原工序")
    if polar:
        count=3 if compressed else polar+1
        require(not slots or slots[:count]==list(range(slots[0],slots[0]+count)),"槽必须连续")
        require(not compressed or target[slots[2]-1]["kind"]=="polar_feature","紧凑替换需要已有原生阵列")
        ring=radial(ops,polar)
        ops=[ops[0],ops[1],ring]+[None]*(0 if compressed else polar-2)+ops[polar+1:]
    placed=ops
    if slots:
        for i,op in zip(slots,placed):target[i-1]=op
    else:target+=placed
    return dict(name=base["name"],material=base["material"],operations=[o for o in target if o is not None])



def catalog(src,query):
    """Group consecutive operations; only describe relevant source numbers."""
    aliases={"座":"revolve_at","环台":"revolve_at","筋":"rib","加强筋":"rib",
             "孔":"bore","孔组":"hole_group","槽":"extrude","阵列":"polar_feature"}
    groups=[]
    for i,op in enumerate(src["operations"],1):
        kind=op["kind"]
        label=kind
        if kind=="bore":label+=f' {op["variable"]} Ø{op["d"]:g}'
        fields={"孔组":{"hole_group","plane_holes","bolt_circle"},
                "孔":{"hole","bore","hole_group","plane_holes","bolt_circle"},
                "阵列":{"polar_feature","bolt_circle","linear_pattern"}}
        if (query not in ("全部","*") and aliases.get(query,query) not in (kind,op.get("variable"))
                and kind not in fields.get(query,())):continue
        if groups and groups[-1][1]==i-1 and groups[-1][2]==label:
            groups[-1][1]=i
        else:groups.append([i,i,label])
    require(groups,"找不到指定特征组")
    rows=[(str(a) if a==b else f"{a}-{b}")+" "+label for a,b,label in groups[:12]]
    return src["name"]+" | "+"，".join(rows)+(" …" if len(groups)>12 else "")


def tune(data,say):
    new=deepcopy(data)
    used=set()
    for clause in re.split("[,，;；]",say):
        hit=re.fullmatch(r"(外半径|筋宽|根圆角|顶圆角|筋高)(改成|改为|加|增加|减|减少|设为)?(\d+(?:\.\d+)?)(?:mm|毫米)?",clause.strip())
        require(hit,"支持外半径加减、筋宽、筋高或根顶圆角")
        field,verb,num=hit.groups()
        require(field not in used,"同一尺寸不可重复修改")
        used.add(field)
        delta=verb in ("加","增加","减","减少")
        value=ft.mm(float(num))*(-1 if verb in ("减","减少") else 1)
        count=0
        for op in new["ops"]:
            if field=="外半径" and op["kind"]=="revolve_at":
                require(delta and not op.get("cut") and min(y for x,y,*_ in op["points"])==0
                        and all(len(p)==2 for p in op["points"]),"外半径增减用于含中心轴的直边实心回转台")
                for point in op["points"]:
                    if point[1]>0:
                        point[1]=ft.mm(point[1]+value,True)
                        count+=1
            elif field!="外半径" and op["kind"]=="rib":
                key={"筋宽":"width","根圆角":"root","顶圆角":"tip","筋高":"height"}[field]
                old=op.get(key,0)
                size=ft.mm(abs(old)+value if delta else value)
                require(size>=0,"尺寸不能为负")
                op[key]=size*(-1 if old<0 else 1)
                count+=1
        require(count,"特征组中找不到对应的尺寸 "+field)
    return new

def resize_slots(data,bound,d,polar):
    """Shift a radial seat and its slots by the same change in radius."""
    radial(bound["ops"],polar)
    bore=bound["ops"][0]
    require(bore["d"]==data["ops"][0]["d"],"孔径不可重复指定")
    cx,cy,_=bore["base"]
    step=(d-bore["d"])/2
    for slot in bound["ops"][1:polar+1]:
        xy=slot["points"]
        u=sum(p[0] for p in xy)/4-cx
        v=sum(p[1] for p in xy)/4-cy
        r=math.hypot(u,v)
        require(r>abs(step) and r>0,"孔径变化超出槽范围")
        slot["points"]=[[x+u*step/r,y+v*step/r] for x,y in xy]
    bore["d"]=d


def main(argv):
    p=argparse.ArgumentParser(prog="quick.py --module",allow_abbrev=False)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--source",type=Path)
    g.add_argument("--use",type=Path)
    p.add_argument("--take")
    p.add_argument("--say")
    p.add_argument("--focus")
    p.add_argument("--origin",type=float,nargs=3)
    p.add_argument("--on",type=Path)
    p.add_argument("--at",type=float,nargs=3)
    p.add_argument("--replace")
    p.add_argument("--set",dest="fields")
    p.add_argument("--driver")
    p.add_argument("--diameter",type=float,help="径向槽随孔径移动，保持槽深")
    p.add_argument("--polar",type=int,default=0)
    p.add_argument("--out",type=Path)
    p.add_argument("--execute",action="store_true")
    p.add_argument("--rebuild",action="store_true",help="明确要求按记录重建完整特征")
    p.add_argument("--save",type=Path)
    args=p.parse_args(argv)
    if args.focus:
        require(args.source and all(val in (None,0,False) for key,val in vars(args).items()
                if key not in ("source","focus")),"仅用 --source 与 --focus 读取工序")
        print(catalog(part(args.source),args.focus))
        return 0
    if args.source:
        require(args.take,"按编号选工序")
        data=pack(part(args.source),args.take,ft.vector(args.origin or [0,0,0]))
    else:
        require(not args.origin and not args.take,"已存模块沿用原有锚点和选区")
        data=json.loads(read(args.use))
        ft.keys(data,"format origin source ids ops")
        require(data["format"]==1,"未知特征组版本")
        ft.vector(data["origin"])
    require(not (args.say and args.fields),"--say 与 --set 二选一")
    bound=tune(data,args.say) if args.say else bind(data,args.fields)
    if args.diameter is not None:
        d=ft.mm(args.diameter,True)
        require(args.polar and args.on,"保持槽深需要 --polar 及 --on")
        resize_slots(data,bound,d,args.polar)
    if not args.on:
        require(not any((args.execute,args.at,args.replace,args.driver,args.polar,args.out)),
                "指定 --on 目标件，或仅用 --save 保存模块")
    else:
        target=part(args.on)
        to=ft.vector(args.at if args.at is not None else data["origin"])
        spec=apply(target,bound,to,args.replace,args.polar,args.driver)
        job=model_job.plan([spec])[0]
    if args.save:
        with args.save.open("x",encoding="utf-8") as f:
            json.dump(bound,f,ensure_ascii=False,allow_nan=False,indent=2)
    msg=f'{data["source"]} {len(data["ops"])} 条工序'
    if not args.on:
        print(msg+("，已保存" if args.save else "，预览")+"，未启动中望")
        return 0
    msg+=f' → {spec["name"]} {len(job["steps"])} 步'
    if args.polar:msg+=f'，{args.polar} 向原生阵列'
    update=None
    if args.diameter is not None and args.polar==4 and args.replace and not args.rebuild:
        import seat83
        update=seat83.can_update(args.on,located(data,to,args.driver),located(bound,to,args.driver),
                     target,spec,indices(args.replace,len(target["operations"])))
        if update:
            msg=f'{target["name"]} {update["key"]} Ø{update["old"]:g}→{update["new"]:g}，四向槽深{update["depth"]:g}，原生局改'
    if not args.execute:
        print("预览 "+msg)
        return 0
    dest=args.out or Path(time.strftime("zw_%Y%m%d_%H%M%S"))
    if update:
        seat83.execute(args.on,dest,update,spec,job,True)
    else:
        model_job.build([spec],dest,True,quiet=True)
    write_json(dest/"module.json",located(bound,to,args.driver))
    write_json(dest/"placement.json",dict(at=to,replace=args.replace,polar=args.polar,driver=args.driver))
    print(msg+f'，已重开 | {dest}/pack')
    return 0
