"""Resize a unique recorded group of Z holes. Preserve the rest of a module job."""
import argparse
from copy import deepcopy
import math
from pathlib import Path
import re
import time
import unicodedata

from assembly import require
import modules82 as mod
import seat83


def handles(argv):
    if argv[0]=="--index":
        return "--focus" in argv and argv[argv.index("--focus")+1:][:1] in (["安装孔"],["孔组"])
    return any(re.search(r"\d+\s*个(?:安装孔|孔组|孔径|孔)",x) for x in argv[2:])


def groups(src):
    return [o for o in src["operations"] if o["kind"]=="hole_group"]


def describe(src):
    items=groups(src)
    require(items,"此记录没有平面孔组")
    basic=[(len(o["centers"]),o["d"]) for o in items]
    terms=[]
    for n,d in dict.fromkeys(basic):
        k=basic.count((n,d))
        terms.append(f"{n}孔Ø{d:g}"+(f"×{k}组" if k>1 else ""))
    return "孔组 "+"、".join(terms[:12])+(" …" if len(terms)>12 else "")


def plan(src,words):
    text=re.sub(r"\s+","",unicodedata.normalize("NFKC",words)).rstrip("。")
    num=r"(?:[0-9]+(?:\.[0-9]+)?)"
    m=re.fullmatch(r"([1-9]\d*)个(?:安装孔|孔组|孔)(?:孔径|直径)?(?:从|由)?[φΦØD]?("+num+
                   r")(?:mm|毫米)?改(?:为|到|成|至)?[φΦØD]?("+num+r")(?:mm|毫米)?(?:,?(?:孔位|位置)(?:不变|保持不变|不动))?",text)
    require(m,"请指定孔数、原孔径和新孔径，如 28个安装孔由13.5改到14，孔位不变")
    count,old,new=int(m[1]),float(m[2]),float(m[3])
    require(1<=count<=128 and 0<new<=1e4 and abs(new-old)>.0002,"孔数或目标直径不适用")
    dest=deepcopy(src)
    match=[o for o in groups(dest) if len(o["centers"])==count and o["d"]==old]
    require(len(match)==1,"匹配的孔组不唯一或不存在，先用 --index 目录 --focus 孔组 核对")
    group=match[0]
    axes=[[x,y,group["z"]+group["length"]/2] for x,y in group["centers"]]
    require(all(math.dist(p,q)>new+.001 for i,p in enumerate(axes) for q in axes[i+1:]),"同组孔位太近")
    for o in groups(dest):
        if o is group:continue
        if any(math.dist(c,p)<1e-5 for c in o["centers"] for p in group["centers"]):
            require((o["d"]-old)*(o["d"]-new)>0,"改径将越过同轴台阶或沉孔")
    group["d"]=new
    return dest,dict(old=old,new=new,axes=axes)


def _split(words):
    """Parse all clauses, including qualifiers, before preparing a combined change."""
    text=unicodedata.normalize("NFKC",words).strip().rstrip("。")
    if not re.search(r"槽(?:的)?深",text):return None
    require(not re.search(r"[0-9.]\s+[0-9.]",text),"尺寸数字中不可夹空格")
    hole=[];seat=[];position=[]
    for clause in re.split(r"[,;、。]",re.sub(r"\s+","",text)):
        if re.fullmatch(r"(?:孔位|位置)(?:不变|保持不变|不动)",clause):
            position.append(clause)
        elif re.match(r"(?:同时|并|再)?\d+个(?:安装孔|孔组|孔)",clause):
            hole.append(re.sub("^(?:同时|并|再)","",clause))
        else:seat.append(clause)
    require(len(hole)==1 and len(position)<=1 and all(seat),
            "请明确一个座孔、保持槽深要求和一个安装孔组")
    return ",".join(seat),",".join(hole+position)


def _clearance(src,old,bound,group):
    # A disjoint XY envelope is sufficient regardless of axial depths. Include
    # the largest coaxial counterbore in the envelope of each affected hole.
    center=old["ops"][0]["base"][:2]
    radius=max(math.dist(xy,center) for data in (old,bound)
               for slot in data["ops"][1:] for xy in slot["points"])
    r=max(group["old"],group["new"])/2
    for x,y,_ in group["axes"]:
        outer=r
        for other in groups(src):
            for pt in other["centers"]:
                dist=math.dist([x,y],pt)
                if dist<1e-5:
                    outer=max(outer,other["d"]/2)
                else:
                    require(dist>r+other["d"]/2+.001,"安装孔与其他孔组的范围相交，不能合并")
        require(math.dist([x,y],center)>radius+outer+.001,"座孔或槽与安装孔的范围相交，不能合并")


def combined(root,src,seat_text,hole_text):
    import language83_module as lang
    old=seat83.read(root/"module.json")
    checked,ops=lang._load(root)
    require(checked==src and ops==old["ops"],"修改前工序已变化")
    span,ring,inner,_=lang._locate(src,ops)
    require(ring["count"]==4,"合并局改需要四向原生槽阵列")
    d=lang._diameter(seat_text,ops[0],4)
    delta=d-ops[0]["d"]
    require(abs(delta)<ring["pcd"] and inner+delta/2>0,"孔径变化超出原槽范围")
    bound=deepcopy(old)
    mod.resize_slots(old,bound,d,4)
    placed=mod.apply(src,bound,bound["origin"],span,4)
    update=seat83.can_update(root,old,bound,src,placed,mod.indices(span,len(src["operations"])))
    require(update,"无法匹配唯一的驱动孔与完整槽阵列，不能合并")
    spec,group=plan(placed,hole_text)
    _clearance(src,old,bound,group)
    return spec,update,group,bound,span


def main(argv):
    p=argparse.ArgumentParser(allow_abbrev=False)
    if argv[0]=="--index":
        p.add_argument("--index",type=Path,required=True)
        p.add_argument("--focus",choices=("孔组","安装孔"))
        a=p.parse_args(argv)
        root=a.index
    else:
        p.add_argument("--next",type=Path,required=True)
        p.add_argument("--say",required=True)
        p.add_argument("--out",type=Path)
        p.add_argument("--execute",action="store_true")
        a=p.parse_args(argv)
        root=a.next
    if root.name.lower()=="pack":root=root.parent
    src=mod.part(root)
    if argv[0]=="--index":
        print(describe(src))
        return 0
    pair=_split(a.say)
    if pair:
        updated,u,h,bound,span=combined(root,src,*pair)
        job=mod.model_job.plan([updated])[0]
        prior=dict(job["drivers_mm"]);prior[u["key"]]=u["old"]
        sha=mod.digest(root/"pack"/(src["name"]+".Z3PRT"))
        require(seat83._verified_before(seat83.read(root/"verified.json"),src["name"],sha,prior),
                "合并局改需要完整的上轮实测记录")
        msg=(f'{src["name"]} {u["key"]} Ø{u["old"]:g}→{u["new"]:g}，槽深{u["depth"]:g}，'
             f'{len(h["axes"])}孔 Ø{h["old"]:g}→{h["new"]:g}，合并局改')
        if not a.execute:
            print("预览 "+msg)
            return 0
        dest=a.out or Path(time.strftime("group_%Y%m%d_%H%M%S"))
        seat83.execute(root,dest,u,updated,job,True,group=h)
        mod.write_json(dest/"module.json",bound)
        mod.write_json(dest/"placement.json",dict(at=bound["origin"],replace=span,polar=4,driver=None))
        print(msg+f"，已重开 | {dest}/pack")
        return 0
    updated,u=plan(src,a.say)
    require(not any(o["kind"]=="hole_group" for o in seat83.read(root/"module.json")["ops"]),
            "孔组本身属于当前特征组，请先修改模块定义")
    job=mod.model_job.plan([updated])[0]
    msg=f"{src['name']} {len(u['axes'])}孔 Ø{u['old']:g}→{u['new']:g}，孔位保持"
    if not a.execute:
        print("预览 "+msg)
        return 0
    dest=a.out or Path(time.strftime("holes_%Y%m%d_%H%M%S"))
    seat83.execute(root,dest,u,updated,job,True)
    print(msg+f"，原生局改，已重开 | {dest}/pack")
    return 0
