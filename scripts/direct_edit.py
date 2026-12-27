"""Semantic local edits in a fresh copy of one standalone Z3PRT, millimetres."""
import argparse
from decimal import Decimal
import math
from pathlib import Path
import re
import shutil
import time

from assembly import require, digest
from edit_plan import _read
from zw3d import write_json

NUM = r"-?(?:\d+(?:\.\d{1,6})?|\.\d{1,6})"
XYZ = rf"@?\(({NUM}),({NUM}),({NUM})\)"
CMD = re.compile(rf"([XYZ])(?:轴|向)?(端面|平面|面|圆柱|孔径|孔|外径|轴径|直径)(?:从)?[DØΦ]?({NUM})"
                 rf"(→|->|改为|改成|移到|移至|到|加|减|增加|减少)[DØΦ]?({NUM})(?:{XYZ})?")
DRILL = re.compile(rf"(?:新增|追加|打)?([XYZ])(?:向|轴)?通孔[DØΦ]?({NUM}){XYZ}")
LABELS = {0:"圆柱",1:"孔",2:"外径"}


def _number(x):
    require(x is not None and len(x)<21 and abs(Decimal(x))<=1000000, "尺寸或坐标超限")
    return float(x)


def parse(text, last=None):
    require(isinstance(text,str) and 0<len(text)<=4096,"请给出直接编辑要求")
    text = re.sub(r"[ \t]|毫米|mm","",text.replace("，",",").replace("（","(").replace("）",")"),flags=re.I).upper()
    parts = re.split(r"[;；\n、]|,(?=[XYZ打新追])",text.strip())
    require(1<=len(parts)<=32,"一次最多32项局部操作")
    result=[]
    for s in parts:
        again=re.fullmatch(rf"再(加|减|增加|减少|改为)({NUM})",s)
        if again:
            require(len(parts)==1 and last and len(last)==1,"请明确上轮的哪一项")
            prev=last[0]
            axis="XYZ"[prev["axis"]]
            k="面" if prev["kind"]==1 else LABELS[1 if prev["kind"]==3 else prev["side"]]
            point=prev["point"]
            if point is not None:
                point=list(point)
                if prev["kind"]==1:point[prev["axis"]]=prev["to"]
            s=axis+k+format(prev["to"],".6f")+"".join(again.groups())
            if point is not None:s+="("+",".join(format(p,".6f") for p in point)+")"
        slots=re.search(rf"(四向|[+-][XYZ])(?:键)?槽深({NUM})不变$",s)
        if slots:s=s[:slots.start()]
        drill=DRILL.fullmatch(s)
        if drill:
            axis,d,*point=drill.groups()
            kind,side,old,new=3,0,0.,_number(d)
        else:
            match=CMD.fullmatch(s)
            require(match,"请写成“Z面20移至22；X孔16改为17”或“Z通孔6@(30,20,10)”")
            axis,label,x,verb,y,*point=match.groups()
            kind=1 if label in ("端面","平面","面") else 2
            side=1 if label in ("孔","孔径") else 2 if label in ("轴径","外径") else 0
            old,new=_number(x),_number(y)
            if verb in ("增加","加","减少","减"):
                require(new>0,"相对改动须为正数")
                new=round(old+new*(1 if verb in ("加","增加") else -1),6)
        axis="XYZ".index(axis)
        point=None if point[0] is None else [_number(p) for p in point]
        require(abs(new)<=1000000 and abs(new-old)>.0002 and
                (kind==1 or new>.0002 and (kind==3 or old>.0002)), "请核对尺寸，直径须为正且改动量须超过0.0002 mm")
        require(not (kind==1 and point) or abs(point[axis]-old)<1e-6,"定位点须在编辑前的平面上")
        op=dict(kind=kind,axis=axis,side=side,point=point,before=old,to=new)
        require(op not in result,"重复编辑同一目标")
        result.append(op)
        if slots:
            require(side==1 and point is not None,"保持槽深需给孔径及孔内的轴线截面点")
            direction,depth=slots.groups()
            depth=_number(depth)
            require(depth>0,"槽深必须为正")
            transverse=[i for i in range(3) if i!=axis]
            directions=([sign+"XYZ"[i] for i in transverse for sign in "+-"]
                        if direction=="四向" else [direction])
            for tag in directions:
                i="XYZ".index(tag[-1])
                require(i!=axis,"槽的径向不能与孔轴相同")
                sign=1 if tag[0]=="+" else -1
                a,b=(round(point[i]+sign*(d/2+depth),7) for d in (old,new))
                probe=point.copy()
                probe[i]=a
                result.append(dict(kind=1,axis=i,point=probe,side=0,before=a,to=b))
        require(len(result)<=32,"展开后最多32项操作")
    return result


def describe(ops):
    def item(o):
        k=o["kind"]
        label="面" if k==1 else "通孔" if k==3 else LABELS[o["side"]]
        return "XYZ"[o["axis"]]+label+(f'{o["before"]:g}→' if k!=3 else "Ø")+f'{o["to"]:g}'
    return "、".join(item(o) for o in ops[:4])+(f"等{len(ops)}项" if len(ops)>4 else "")


def header(file, ops, step, literal):
    dest=literal(file.with_suffix(".stp").name) if step else "NULL"
    lines=["static const bool preserveName=true;",f"static const char* partLeaf={literal(file.name)};",
           "static const char* stepLeaf="+dest+";","static const DirectOp directOps[]={"]
    for o in ops:
        args=[o["kind"],o["axis"],o["before"],o["to"],int(o["point"] is not None),
              *(o["point"] or [0.,0.,0.]),o["side"]]
        lines.append("{"+",".join(str(v) for v in args)+"},")
    return "\n".join(lines+["};"])


def verify(rows,ops):
    from edit import _sample
    roots=[r[1:] for r in rows if r[0]=="edit_root"]
    require(len(roots)==2 and len(roots[0])==2 and roots[0][1] and
            roots==[[k,roots[0][1]] for k in ("before","after")],"重开时内部根名改变")
    measurements=[]
    for phase in ("before","after"):
        data=[r[2:] for r in rows if r[:2]==["direct",phase]]
        require(len(data)==len(ops),"直接编辑回读不完整")
        for i,(index,v,n) in enumerate(data):
            op=ops[i]
            zero=phase=="before" and op["kind"]==3
            target=op["before" if phase=="before" else "to"]
            require(i==int(index) and abs(float(v)-target)<=1e-4 and
                    (int(n)==0 if zero else 0<int(n)<=64),"直接编辑后选面或尺寸不一致")
            measurements.append(dict(phase=phase,index=i,mm=float(v),faces=int(n)))
    before,after=(_sample(rows,p) for p in ("before","after"))
    require(len(before["bodies"])==len(after["bodies"])==1 and before["material"]==after["material"],
            "实体数或材料改变")
    require(len(after["features"])>=len(before["features"]), "原生历史缩短")
    if len(ops)==1:
        require(not math.isclose(before["volume_mm3"],after["volume_mm3"],rel_tol=1e-12,abs_tol=1e-8),
                "未观察到局部几何变化")
    return dict(before=before,after=after,measurements=measurements,root=roots[0][1])


def source(path):
    state=None
    if path.is_dir():
        if path.name.lower()=="pack":path=path.parent
        state=_read(path/"direct.json")[0]
        leaf=state["file"]
        require(Path(leaf).name==leaf and leaf and ":" not in leaf,"无效的零件名称")
        path=path/"pack"/leaf
    require(path.is_file() and not path.is_symlink() and path.suffix.lower()==".z3prt" and
            path.name.isprintable() and path.stat().st_size,"请选择独立 Z3PRT 或可继续的直接编辑目录")
    fingerprint=digest(path)
    if state:
        require(state["sha256"]==fingerprint,"上一轮零件已经变化，请重新定位")
    return path.resolve(strict=True),fingerprint,state


def main(argv=None):
    p=argparse.ArgumentParser(prog="quick.py --direct",description=__doc__,allow_abbrev=False)
    p.add_argument("part",type=Path)
    p.add_argument("--say",help="例如 Z面12移至14；X孔20改为22")
    p.add_argument("--out",type=Path)
    p.add_argument("--step",action="store_true")
    p.add_argument("--execute",action="store_true")
    args=p.parse_args(argv)
    t=time.perf_counter()
    file,fingerprint,last=source(args.part)
    generation=last["round"] if last else 0
    if not args.say:
        require(last and not any((args.out,args.execute,args.step)),"请用 --say 给出目标")
        print(f'{file.stem} 第{generation}轮直接编辑  '+describe(last["operations"])+" mm")
        return 0
    ops=parse(args.say,last and last["operations"])
    line=f"{file.stem} 第{generation+1}轮 "+describe(ops)+" mm"
    if not args.execute:
        print("预览 "+line+"，执行时定位并复核。")
        return 0
    import native
    out=args.out or Path(time.strftime("zw_%Y%m%d_%H%M%S"))
    run=out.absolute()
    require(not run.exists() and not run.is_symlink() and run.resolve()==run,"请选择新的普通目录")
    native.resolve_tools()
    require(len(file.name.encode("mbcs"))<=120 and len(str(run).encode("mbcs"))<152,"请缩短路径")
    body=header(file,ops,args.step,native.literal)
    run.mkdir(parents=True,exist_ok=False)
    (run/"trial").mkdir()
    copy=run/"trial"/file.name
    shutil.copyfile(file,copy)
    require(digest(copy)==fingerprint,"副本与原件不符")
    write_json(run/"plan.json",dict(file=file.name,source_sha256=fingerprint,operations=ops))
    start=time.perf_counter()
    build=native.build(run,"direct_edit",body)
    built=time.perf_counter()
    try:
        rows=native.execute(run,*build)
    except RuntimeError as error:
        log=run/"read.log"
        if log.is_file():
            for msg in reversed(log.read_text("mbcs",errors="replace").splitlines()):
                if msg.startswith("blocked\texpected one solid"):
                    raise ValueError("发现多个形体，结果未交付。请检查倒角余量及分割面。") from error
                if msg.startswith("blocked\t"):
                    raise ValueError("选面失败或存在歧义，请给面内点或轴心点。"+msg[:110]) from error
        raise
    end=time.perf_counter()
    record=verify(rows,ops)
    require(digest(file)==fingerprint and digest(copy)!=fingerprint,"原件已变化或改件未保存")
    files=[copy]+([copy.with_suffix(".stp")] if args.step else [])
    require(all(f.is_file() and f.stat().st_size and not f.is_symlink() for f in files),"缺少交付文件")
    hashes={f.name:digest(f) for f in files}
    record["source_sha256"]=fingerprint
    write_json(run/"verified.json",dict(passed=True,parts={file.name:record},files_sha256=hashes))
    pending=run/"pending"
    pending.mkdir()
    for f in files:f.rename(pending/f.name)
    pending.rename(run/"pack")
    state=dict(file=file.name,round=generation+1,operations=ops,sha256=hashes[file.name],parent_sha256=fingerprint)
    write_json(run/"direct.json",state)
    secs=round(time.perf_counter()-t,3)
    write_json(run/"quick.json",dict(sessions=1,seconds=secs,compile=round(built-start,3),
                                    session=round(end-built,3),operations=len(ops)))
    print(f"{line}，已重开，{secs:g} 秒 | {out/'pack'}")
    return 0
