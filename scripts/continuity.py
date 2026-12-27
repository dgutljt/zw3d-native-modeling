"""Continue one hash-bound job from a portable directory. No search for a 'latest' model."""
import argparse
from decimal import Decimal
import math
from pathlib import Path
import re
import time

from assembly import digest, require
from edit_plan import _read
from plain_cn import _mm, _SIZE
from quick_lookup import resolve_key, resolve_part, list_drivers
from zw3d import write_json
import quick


def _receipt(root, path):
    data = _read(root/"verified.json")[0]
    h = digest(path)
    require(data.get("passed", True) is True and data["files_sha256"].get(path.name) == h,
            "所选零件与当前作业回读不匹配，请重新查参")
    parts = data["parts"]
    record = parts.get(path.name, parts.get(path.stem))
    require(isinstance(record, dict) and record.get("passed", True) is True, "缺少当前零件的成功回读")
    if "nominal" in record:
        nominal = record["nominal"]
        require(nominal["features"] and nominal["volume_mm3"] > 0, "缺少原生建模回读")
        values = nominal["drivers_mm"]
        lo = nominal["bounds_mm"]
        span = [b-a for a,b in zip(lo[:3],lo[3:])]
        count, material = nominal["features"], nominal["material"]
    else:
        shot = record["after"]
        require(shot["features"] and shot["bodies"] and shot["volume_mm3"] > 0, "缺少原生改后回读")
        values = _values(shot)
        span, count, material = shot["span_mm"], len(shot["features"]), shot["material"]
    require(all(type(v) in (int,float) and math.isfinite(v) for v in values.values()), "尺寸回读无效")
    return h, record, values, span, count, material


def _values(shot):
    return {r["name"]:r["value_mm"] for r in list_drivers(shot["variables"],None)}


def _hole_notes(root, stem):
    # Context only. Geometry intent is not a live driver, even when the file name agrees.
    from model_job import grouped
    for leaf in ("复建工序.json","input.json"):
        if not (root/leaf).is_file():
            continue
        spec = _read(root/leaf)[0]
        specs = spec if isinstance(spec,list) else [spec]
        matches = [d for d in specs if isinstance(d,dict) and d.get("name")==stem and "operations" in d]
        if len(matches)!=1:
            continue
        import structure, patterns
        ops=grouped(patterns.expand(matches[0]["operations"]))
        return structure.holes(ops),structure.describe(ops)
    return [],[]


def load(root, part=None, alias=None):
    root = Path(root).resolve(strict=True)
    if root.name.casefold()=="pack" and (root.parent/"verified.json").is_file():
        root = root.parent
    prior = _read(root/"continuity.json")[0] if (root/"continuity.json").is_file() else None
    if prior:
        parts, labels = prior["parts"], prior["labels"]
    else:
        parts, labels = {}, {}
    if alias is None and not prior and (root/"零件别名.json").is_file():
        alias = root/"零件别名.json"
    if alias is not None:
        parts, by_stem = quick._aliases(Path(alias))
    path = resolve_part(root/"pack",part,parts)
    if alias is not None:
        labels = by_stem.get(path.stem.casefold(),{})
    parts = {key:target for key,target in parts.items()
             if target.casefold() in (path.stem.casefold(),path.name.casefold())}
    h, record, values, span, count, material = _receipt(root,path)
    if prior:
        require(prior["file"]==path.name and prior["sha256"]==h and
                prior["parent_sha256"]==record.get("source_sha256"), "版本关系和原生回读不符")
        for k,(a,b) in prior["changes_mm"].items():
            require(record["before"]["variables"][k]["value"]==a and values[k]==b,
                    "上一轮尺寸变化与原生回读不符")
    for label in labels:
        resolve_key(values,label,labels)
    holes,geometry=((prior["recipe_holes"],prior.get("recipe_shape",[])) if prior
                    else _hole_notes(root,path.stem))
    return dict(path=path,sha256=h,values=values,span=span,count=count,material=material,
                parts=parts,labels=labels,holes=holes,geometry=geometry,
                generation=prior["generation"] if prior else 0,previous=prior["changes_mm"] if prior else {})


def describe(state, focus=None):
    name = state["path"].stem
    if focus in ("结构","轮廓","剖面") and state.get("generation",0):
        return describe(state)+"\n尺寸来自当前回读。初始轮廓另用 --focus 原工序。"
    if focus=="原工序":focus="结构"
    labels, values = state["labels"], state["values"]
    if focus in ("结构","轮廓","剖面"):
        notes=state.get("geometry",[])
        return name+" 原工序结构  "+("；".join(notes[:8]) or "缺少原工序记录")
    if focus in ("孔","孔组","孔阵列"):
        notes=state["holes"]
        return name+" 原工序孔组  "+("；".join(notes[:8]) or "缺少孔组记录")+(" …" if len(notes)>8 else "")
    order = dict.fromkeys([*state["previous"],*(resolve_key(values,k,labels) for k in labels),*values])
    names = {v.casefold():k for k,v in labels.items()}
    rows=[]
    for k in order:
        label=names.get(k.casefold(),"")
        if focus and focus.casefold() not in (label+" "+k).casefold():
            continue
        text=f"{label}({k})" if label else k
        rows.append(f"{text}={values[k]:.12g}")
    require(not focus or rows,"未找到对应的结构或驱动，请核对别名")
    brief="、".join(rows[:8 if focus else 5])
    if len(rows)>(8 if focus else 5):brief+=" …"
    if focus:return f"{name}（mm）{brief}"
    size="×".join(f"{v:.8g}" for v in state["span"])
    return (f"{name} 第{state['generation']}轮 {state['material']} {size} mm，"
            f"{state['count']}个特征，{len(values)}个驱动\n"+brief)


def change(state, text):
    """One explicit absolute or relative edit, optionally guarded by an old value."""
    require(0<len(text)<=256 and not re.search(r"[\n\r]|--|不要|取消|如果|能否|大约|左右|是否",text),
            "请给出明确的一项修改")
    line=re.sub(r"\s+","",text).strip("。！!")
    line=re.sub(r"^(?:请)?(?:帮我)?(?:继续)?(?:把|将)?","",line)
    m=re.fullmatch(rf"([\w-]*?)(?:从({_SIZE}))?(?:再)?(修改为|调到|改到|改为|改成|调整为|设为|调至|改至|=|增加|加大|增大|加|减小|减少|缩小|减)({_SIZE})",line,re.I)
    require(m,"请写成“半径从69改到69.03”或“半径增加0.1毫米”")
    label,old,verb,target=m.groups()
    if not label:
        require(len(state["previous"])==1,"请指明本次要改的尺寸")
        label=next(iter(state["previous"]))
    else:
        allowed=[state["path"].stem,*state["parts"]]
        for part in sorted(allowed,key=len,reverse=True):
            if label.startswith(part+"的"):
                label=label[len(part)+1:]
                break
    key=resolve_key(state["values"],label,state["labels"])
    before=state["values"][key]
    # The SDK checks the same value again immediately before writing.
    require(old is None or abs(float(_mm(old))-before)<1e-7,
            f"{key} 当前为 {before:.12g} mm，与所给原值不符")
    value=Decimal(_mm(target))
    if verb in ("增加","增大","加大","加","减少","减小","缩小","减"):
        sign=-1 if verb.startswith(("减","缩")) else 1
        value=Decimal(str(before))+sign*value
    require(0<value<=100000 and value==round(value,3),"目标须为正数，单位毫米，最多三位小数")
    return key,before,float(value)


def finish(state,run,result,key,target=None):
    targets=key if isinstance(key,dict) else {key:target}
    # Bind the portable pointer to both model revisions and confirm retained values.
    name=state["path"].name
    part=result["parts"][name]
    h=digest(run/"pack"/name)
    require(part["source_sha256"]==state["sha256"]==digest(state["path"]) and
            result["files_sha256"][name]==h and h!=state["sha256"],"原件或改件版本不符")
    before,after=(_values(part[phase]) for phase in ("before","after"))
    for k,old in state["values"].items():
        require(k in before and k in after and abs(before[k]-old)<1e-7 and
                abs(after[k]-targets.get(k,old))<1e-7,"驱动未保留或改值不符 "+k)
    data=dict(file=name,sha256=h,parent_sha256=state["sha256"],generation=state["generation"]+1,
              changes_mm={k:[before[k],after[k]] for k in targets},retained_count=len(state["values"])-len(targets),
              parts=state["parts"],labels=state["labels"],recipe_holes=state["holes"],recipe_shape=state.get("geometry",[]))
    write_json(run/"continuity.json",data)
    return data


def main(argv):
    p=argparse.ArgumentParser(prog="quick.py --next",allow_abbrev=False)
    p.add_argument("job",type=Path,help="上次成功的原生新建或改型作业目录")
    p.add_argument("--part",help="首次有多件时选定零件名或别名")
    p.add_argument("--alias",type=Path,help="可选的零件及尺寸别名表")
    p.add_argument("--focus",help="只看某个结构、孔组或变量")
    p.add_argument("--say",help="一项或多项中文改型，用逗号分隔")
    p.add_argument("--design",type=Path,help="为上一轮未改动的输入绑定初始设计表")
    p.add_argument("--fields",action="store_true",help="关联重建时顺带读取原生字段")
    p.add_argument("--step",action="store_true")
    p.add_argument("--out",type=Path)
    p.add_argument("--execute",action="store_true")
    args=p.parse_args(argv)
    base=args.job.parent if args.job.name.casefold()=="pack" else args.job
    if args.design or (base/"design.json").exists() or (base/"design_state.json").exists():
        import design
        require(not args.part and not args.alias,"关联设计沿用表内的单件与别名")
        return design.run(args)
    require(not args.fields,"--fields 适用于关联设计，既有件查询用 feature_fields.py")
    t=time.monotonic()
    state=load(args.job,args.part,args.alias)
    if args.say is None:
        require(not any((args.step,args.execute,args.out)),"摘要只需指定目录和筛选条件")
        print(describe(state,args.focus))
        return 0
    require(not args.focus,"--focus 用于查询，改值时请去掉")
    from design_cn import clauses
    parts=clauses(args.say)
    entries=[change(state,part) for part in parts]
    require(len(entries)==1 or all(not re.match(r"^(?:再|继续)?(?:增加|加|增大|减小|减少|减|缩小)",s)
                                    for s in parts),"多项修改请逐项写明参数")
    require(len({k for k,_,_ in entries})==len(entries),"同一驱动不能多次赋值")
    targets={k:b for k,a,b in entries if abs(a-b)>=1e-7}
    path=state["path"]
    line=path.stem+"  "+"、".join(f"{k} {a:.12g}→{b:.12g}" for k,a,b in entries)+" mm"
    if not targets:
        print(line+"，无需改动，未启动中望。")
        return 0
    if not args.execute:
        print("预览  "+line+"。确认后加 --execute。")
        return 0
    out=args.out or Path(time.strftime("zw_%Y%m%d_%H%M%S"))
    run=out.absolute()
    item=dict(source=str(path),source_sha256=state["sha256"],set_mm=targets,
              before_mm={k:state["values"][k] for k in targets})
    result=quick.run_native([item],args,run)
    data=finish(state,run,result,targets)
    elapsed=round(time.monotonic()-t,2)
    linked=[k for k in result["parts"][path.name]["changed"] if k not in targets]
    write_json(run/"quick.json",dict(sessions=1,seconds=elapsed,parts={path.name:dict(
        changes_mm=data["changes_mm"],linked=linked)}))
    print(f"第{data['generation']}轮 {line}，另保留 {data['retained_count']} 个驱动。")
    print(f"1 次会话，{elapsed:g} 秒。已重开，结果在 {out/'pack'}")
    return 0
