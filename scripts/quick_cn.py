"""Route supported Chinese requests to the same offline preview and native operators."""
import argparse
from pathlib import Path
import re

from assembly import require
from edit_plan import _read
import model_job

NUM = r"(?:\d+(?:\.\d+)?|\.\d+)"
Z = rf"[+-]?{NUM}"
NAME = r"[\w-]{1,40}"


def _catalog(data):
    if isinstance(data,dict) and "operations" in data:
        data=[data]
    if isinstance(data,list):
        table={}
        for part in data:
            require(isinstance(part,dict) and isinstance(part.get("name"),str) and part["name"] not in table,
                    "新件清单缺名称或名称重复")
            table[part["name"]]=part
        return table
    require(isinstance(data,dict),"请提供按零件名分组的参数表或单件工序")
    return data


def _select(table,key):
    names=[s for s in table if s.casefold()==key.casefold()]
    if not names:
        names=[s for s,row in table.items() if isinstance(row,dict) and row.get("label")==key]
    require(len(names)==1, f"{key} 未唯一匹配，请使用参数表中的准确零件名")
    name=names[0]
    return model_job.from_table(name,table[name])


def _thread(phrase):
    # Z limits are face boundaries, not a guessed thread depth.
    m=re.fullmatch(rf"(?:在)?[Zz]=?({Z})(?:到|至|~)(?:[Zz]=?)?({Z})(?:处)?(?:加|标记|做|加上)"
                   rf"[Mm]({NUM})[xX×*]({NUM})(?:的)?外螺纹(?:标记)?[,]?(?:从|由)(高|低)(?:端|侧)(?:起|开始)",phrase)
    require(m,"外螺纹标记须给圆柱面范围和起端，例如 在Z20到36标记M18×2外螺纹，从高端起")
    lo,hi,d,p=map(float,m.groups()[:4])
    return dict(kind="thread_mark",d=d,pitch=p,z_min=lo,z_max=hi,start="high" if m[5]=="高" else "low")


def _request(text, data):
    require(isinstance(text,str) and 0<len(text)<=4096 and not re.search(r"--|[/\\$\x60@|&<>\x00]",text),
            "输入建模要求即可。文件和执行选项在句子外传入")
    text=re.sub(r"^(?:麻烦|请)?(?:帮我|给我|替我)?\s*", "",text.strip())
    sections=[s for s in re.split(r"[。；;\n]+",text.strip()) if s.strip()]
    require(sections,"缺少新建要求")
    head,*rest=sections
    head=re.sub(r"\s+","",head).replace("，",",")
    m=re.fullmatch(r"(?:按|根据|用|照|从)(?:照)?(?:这份|这张|原)?(?:参数表|工序表|尺寸表|清单)(?:从头)?(?:重建|新建|建立|生成|做出|做)"
                   r"([^,]+)(?:,(?:回转)?(?:截面|剖面)全约束(,同径联动|,相同半径联动)?)?",head)
    require(m,"请说明要建哪些零件，例如 按参数表重建 A 和 B，截面全约束")
    table=_catalog(data)
    specs=[]
    for name in re.split(r"、|以及|和|与",m[1]) if m[1] not in table else [m[1]]:
        require(name and re.fullmatch(NAME,name), "请用顿号分隔完整零件名")
        spec=_select(table,name)
        if "," in head:
            ops=spec["operations"]
            require(ops and ops[0].get("kind")=="revolve","截面全约束仅适用首道回转")
            drive="shared_radii" if m[2] else "independent"
            require(ops[0].get("drive",drive)==drive,"截面联动设置与表中记录冲突")
            spec["operations"]=[dict(ops[0],drive=drive),*ops[1:]]
        else:
            spec["operations"]=list(spec["operations"])
        specs.append(spec)
    for phrase in rest:
        phrase=re.sub(r"\s+","",phrase).replace("，",",")
        candidates=[p for p in specs if phrase.startswith(p["name"]) and
                    phrase[len(p["name"]):].startswith(("在","Z","z","把","PCD"))]
        if len(candidates)==1:
            spec=candidates[0]
            phrase=phrase[len(spec["name"]):]
        else:
            require(len(specs)==1,"多件追加工序须在句首给准确零件名")
            spec=specs[0]
        count=re.fullmatch(rf"(?:把|将)?PCD({NUM})(?:上|上的)?(\d+)个(?:直径|[ØφΦ])({NUM})(?:的)?(?:通孔|孔)(?:改成|改为|改到)(\d+)个,?(?:沉孔跟随|同心层跟随)",phrase,re.I)
        if count:
            from structure import resize
            require(not spec.get("expected"),"孔数变化，请先更新工序表中的预期几何量")
            spec["operations"]=resize(model_job.grouped(spec["operations"]),float(count[1]),int(count[2]),
                                      float(count[3]),int(count[4]))
        else:
            spec["operations"].append(_thread(phrase))
    return specs


def main(argv, dispatch, read_aliases):
    p=argparse.ArgumentParser(prog="quick.py",allow_abbrev=False)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--say",help="用中文查参、改件或新建")
    mode.add_argument("--make",type=Path,help="按一份新件工序表生成，支持数组")
    p.add_argument("--source",type=Path,help="要查或改的零件目录或文件")
    p.add_argument("--data",type=Path,help="新建时从这份表里选择有名零件")
    p.add_argument("--alias",type=Path)
    p.add_argument("--reuse",type=Path,nargs="+")
    p.add_argument("--all",action="store_true")
    p.add_argument("--step",action="store_true",help="旧件改型额外导出 STEP")
    p.add_argument("--out",type=Path)
    p.add_argument("--execute",action="store_true",help="启动隔离后台，默认只预览")
    a=p.parse_args(argv)
    if a.make or a.data:
        require(not (a.make and a.data) and not any((a.source,a.reuse,a.alias,a.step,a.all)),
                "新建读取一份工序表，自带 STEP 输出。旧件选项请单独使用")
        data=_read(a.make or a.data)[0]
        if a.data:
            specs=_request(a.say,data)
        else:
            specs=[data] if isinstance(data,dict) else data
        return model_job.build(specs,a.out,a.execute)
    import plate_cn, plain_cn
    plate=plate_cn.parse(a.say)
    if plate is not None:
        require(not any((a.source,a.alias,a.reuse,a.step,a.all)),"新建板件无需旧件路径或选项")
        return model_job.build([plate],a.out,a.execute)
    intent=plain_cn.parse(a.say,aliases=read_aliases(a.alias))
    args=intent["argv"]
    if intent["mode"]=="turn":
        require(not any((a.source,a.alias,a.reuse,a.step,a.all)),"新建回转件无需旧件路径或选项")
    else:
        require(a.source,"请用 --source 指定原件或所在目录")
        args=[str(a.source),*args]
        if a.alias:args.extend(["--alias",str(a.alias)])
        if a.reuse:args.extend(["--reuse",*map(str,a.reuse)])
        if a.all:
            require(intent["mode"]=="show","--all 只用于显示参数")
            args.append("--all")
        if a.step:args.append("--step")
    if a.out:args.extend(["--out",str(a.out)])
    if a.execute:args.append("--execute")
    return dispatch(args)
