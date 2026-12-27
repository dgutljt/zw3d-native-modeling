"""Portable design inputs, editable parameters, and one native call per accepted revision."""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import time

from assembly import digest,require
from edit_plan import _read
from zw3d import write_json
import continuity
import design_cn as cn
import linkage
import lathe93
import model_job
import quick
import structure


def fingerprint(obj):
    data=json.dumps(obj,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(",",":"))
    return hashlib.sha256(data.encode("utf8")).hexdigest()


def _select(spec,paths):
    require(isinstance(paths,list) and paths,"关联结构需指定工序路径")
    result=[]
    for route in paths:
        obj=spec["operations"]
        require(isinstance(route,list) and route,"工序路径不能为空")
        for part in route:
            if isinstance(obj,list):
                require(type(part) is int and 0<=part<len(obj),"工序下标无效")
            else:
                require(isinstance(obj,dict) and part in obj,"工序字段不存在 "+str(part))
            obj=obj[part]
        result.append(obj)
    return result


def resolve(doc):
    require(isinstance(doc,dict) and {"parameters","model","labels"}<=doc.keys()
            <= {"parameters","model","formulas","checks","labels","features","aliases","rings","direct"},
            "设计表需要 parameters、labels、model 等已知字段")
    labels=doc["labels"]
    require(isinstance(labels,dict) and all(n.strip() and v in doc["parameters"] for n,v in labels.items()),
            "中文参数名必须指向独立参数")
    require(isinstance(doc.get("aliases",[]),list) and
            all(isinstance(a,str) and a.strip() for a in doc.get("aliases",[])),"零件简称应为非空名称列表")
    direct=doc.get("direct",{})
    require(isinstance(direct,dict) and direct.keys()<=doc["parameters"].keys() and
            all(isinstance(v,str) and v for v in direct.values()),"直接改型须给明确的驱动名")
    if labels.get("轮廓厚度")=="profileT" and any(isinstance(k,str) and k.endswith("Dia") for k in doc["parameters"]):
        from pocket_circle97 import resized
        doc=resized(doc)
    payload={k:doc[k] for k in ("parameters","formulas","checks") if k in doc}
    payload["models"]={"part":{"mode":"features","input":dict(model=doc["model"],rings=doc.get("rings",[]))}}
    item=linkage.plan(payload)["updated"]["inputs"]["part"]
    spec=item["model"]
    used=set()
    for ring in item["rings"]:
        require(set(ring)=={"name","count","angle","center","pcd","layers"} and ring["count"] in doc["parameters"],
                "孔组需要名称、数量参数、首角、圆心、分度圆及关联层")
        n=doc["parameters"][ring["count"]]
        d=ring["pcd"]
        layers=ring["layers"]
        require(type(n) is int and 3<=n<=160 and d>0 and layers and len(set(layers))==len(layers)
                and not used.intersection(layers),"孔数应为 3 至 160 的整数，每个孔层只能绑定一组")
        used.update(layers)
        x,y=ring["center"]
        angles=[math.radians(ring["angle"]+360*j/n) for j in range(n)]
        xy=[[round(x+d/2*math.cos(a),10),round(y+d/2*math.sin(a),10)] for a in angles]
        for op in _select(spec,[[i] for i in layers]):
            if op["kind"]=="bolt_circle":
                # Native circular patterns include their counterbore seed. Only
                # change their count when the declared pattern geometry agrees.
                require(x==y==0 and op["pcd"]==d and op.get("angle_deg",0)==ring["angle"]
                        and op["count"]==n,"原生孔阵列的中心、孔距、首角或数量与参数不一致")
                continue
            require(op["kind"]=="hole_group" and op["d"]<d*math.sin(math.pi/n)-1e-6,
                    "须选正向孔组，孔或沉孔间距应足够")
            op["centers"]=xy
    for routes in doc.get("features",{}).values():_select(spec,routes)
    if labels.get("轮廓厚度")=="profileT":
        from profile87_outline import validate
        validate(spec)
    if lathe93.active(doc):
        lathe93.validate(spec,doc)
    return spec


def revise(doc,words,previous=(),*,history=False):
    """With history=True include source values, even for newly bound points."""
    before=resolve(doc)
    if isinstance(words,str) and "腔" in words and "直径" in words and doc["labels"].get("轮廓厚度")=="profileT":
        from pocket_circle97 import prepare
        doc=prepare(doc,words)
    if isinstance(words,str) and "点" in words and doc["labels"].get("轮廓厚度")=="profileT":
        from point90 import bind
        words=words.replace("外轮廓顶点","轮廓顶点").replace("外轮廓经点","轮廓经点")
        doc=bind(doc,words)
    outer,paired = set(),{}
    turning = words and lathe93.active(doc)
    if turning:
        words,outer,paired=lathe93.prepare(words,before)
    if turning and len(before["operations"])>1:
        from flange_circle96 import parse
        changes,guards=parse(doc,before,words,previous)
    else:
        changes,guards=cn.parse(doc,words,previous) if words else ({},{})
    linked={}
    if "grid1First" in doc["parameters"] and doc["labels"].get("轮廓厚度")=="profileT":
        from grid89 import follow
        linked=follow(doc,changes,words)
    if doc["labels"].get("轮廓厚度")=="profileT" and any(k.startswith("loopShift") for k in changes):
        from shift91 import apply
        doc,moved=apply(doc,changes)
        linked.update(moved)
    changes={k:v for k,v in changes.items() if v!=doc["parameters"][k]}
    new=dict(doc,parameters={**doc["parameters"],**changes,**linked})
    if doc["labels"].get("轮廓厚度")=="profileT" and any(k.endswith("Dia") for k in changes):
        from pocket_circle97 import resized
        new=resized(new,words)
    after=resolve(new)
    if paired:
        from meridian93 import confirm
        confirm(before,after,paired)
    if outer:
        lathe93.check_outer(before,outer)
        lathe93.check_outer(after,outer)
    if doc["labels"].get("轮廓厚度")=="profileT" and any(k.startswith("vtx") for k in changes):
        from point90 import check_closure
        check_closure(after,changes)
    features=doc.get("features",{})
    touched=[k for k,paths in features.items() if _select(before,paths)!=_select(after,paths)]
    for name,follow in guards.items():
        if name in features:
            moved=name in touched
        else:
            k=cn._key(doc,name,())
            moved=k in changes or k in linked
        require(moved==follow,"联动或保持要求未满足 "+name)
    require(not changes or before!=after,"参数变化没有影响建模输入，请检查绑定")
    if history:
        changes={k:[doc["parameters"][k],v] for k,v in changes.items()}
    return new,before,after,changes,touched


def summarize(doc,spec,round_no,focus=None):
    name=spec["name"]
    if lathe93.active(doc):
        text=lathe93.summary(spec,round_no,focus)
        if text is not None:
            return text
    if doc["labels"].get("轮廓厚度")=="profileT":
        if focus and focus.startswith(("外轮廓顶点","外轮廓经点")):
            focus=focus[1:]
        if focus and ("顶点" in focus or "经点" in focus):
            from point90 import summary
            return summary(doc,spec,focus)
        from profile_edit88 import summary
        text=summary(spec,round_no,focus,doc["parameters"])
        if text is not None:
            return text
    if focus in ("孔","孔组","孔阵列"):
        from patterns import expand
        notes=structure.holes(model_job.grouped(expand(spec["operations"])))
        for op in spec["operations"]:
            if op["kind"]=="bolt_circle":
                dim=f"Ø{op['d']:g}"
                if "counterbore" in op:
                    dim+=f"/Ø{op['counterbore']['d']:g}"
                notes.append(f"{op['count']}×{dim} PCD{op['pcd']:g} 起角{op.get('angle_deg',0):g}°")
        return name+" 当前设计孔组  "+("；".join(notes[:8]) or "无正向孔组记录")
    if focus in ("结构","剖面","轮廓"):
        from patterns import expand
        hints=structure.describe(expand(spec["operations"]))
        return name+" 当前设计  "+"、".join((hints+list(doc.get("features",{})))[:10])
    values=[]
    for k,v in doc["parameters"].items():
        names=[s for s,val in doc["labels"].items() if val==k]
        if not focus or any(focus.casefold() in s.casefold() for s in [k,*names]):
            values.append(f"{cn.label(doc,k)} {v:g}{cn.unit(doc,k)}")
    require(values,"未找到该设计参数，请查询当前摘要")
    return f"{name} 第{round_no}轮设计  "+"、".join(values[:8])+(" …" if len(values)>8 else "")


def load_previous(root,attach=None):
    root=Path(root).resolve(strict=True)
    if root.name.casefold()=="pack":root=root.parent
    state=continuity.load(root)
    if attach is not None:
        require(not (root/"design.json").exists() and not (root/"continuity.json").exists()
                and not (root/"design_state.json").exists(),"已有修改记录，请沿用当前设计或显式迁移")
        doc=_read(attach)[0]
        require("nominal" in _read(root/"verified.json")[0]["parts"].get(state["path"].stem,{}),
                "只可绑定带原始输入的新建作业，改后记录不可自动覆盖")
        prev={}
        gen=0
    else:
        doc=_read(root/"design.json")[0]
        meta=_read(root/"design_state.json")[0]
        require(meta["format"]==1 and meta["design_sha256"]==fingerprint(doc)
                and state["sha256"]==meta["sha256"],"设计表或原生件已变化，不能直接续改")
        prev=meta["changes"]
        gen=meta["generation"]
    spec=resolve(doc)
    original=_read(root/"input.json")[0]
    require(original==[spec] and spec["name"]==state["path"].stem,"当前设计未还原上轮工序，请核对原值")
    job=model_job.plan([spec])[0]
    require(all(k in state["values"] and abs(state["values"][k]-v)<1e-7 for k,v in job["drivers_mm"].items()),
            "设计输入与当前原生驱动不符")
    return doc,state,gen,prev


def direct_target(doc,before,after,changes):
    """Allow an explicitly bound, independent bore or constrained profile only."""
    pins=doc.get("direct",{})
    if not changes or not changes.keys()<=pins.keys():return {}
    wanted={pins[k] for k in changes}
    a,b=(model_job.plan([s])[0] for s in (before,after))
    x,y=a["drivers_mm"],b["drivers_mm"]
    if (len(wanted)!=len(changes) or x.keys()!=y.keys() or
        {k for k in x if x[k]!=y[k]}!=wanted or any(round(y[k],3)!=y[k] or y[k]<=0 for k in wanted)):
        return {}
    if len(before["operations"])!=len(after["operations"]):return {}
    for i,(op,new) in enumerate(zip(before["operations"],after["operations"])):
        if op==new:continue
        if op["kind"]=="bore" and op["variable"] in wanted and dict(op,d=new["d"])==new:continue
        if i or not a.get("section") or not b.get("section"):return {}
        if dict(op,points=new["points"])!=new or len(op["points"])!=len(new["points"]):return {}
        # A length along Z or shared radius must not change direction or constraints.
        if any(len(p)!=len(q) or (p[0]<0)!=(q[0]<0) or p[2:]!=q[2:] for p,q in zip(op["points"],new["points"])):return {}
        if [p[2:] for p in a["section"]["edges"]]!=[p[2:] for p in b["section"]["edges"]]:return {}
    return {k:y[k] for k in sorted(wanted)}


def run(args):
    t=time.monotonic()
    if args.job:
        doc,state,gen,prev=load_previous(args.job,args.design)
    else:
        doc,state,gen,prev=_read(args.design)[0],None,0,{}
    if args.focus or (args.job and args.say is None):
        require(not any((args.say,args.step,args.execute,args.out,args.fields)),"查询时只需给设计来源和筛选条件")
        print(summarize(doc,resolve(doc),gen,args.focus))
        return 0
    require(args.say is None or args.say.strip(),"请输入修改要求")
    new,before,spec,edits,touched=revise(doc,args.say,prev,history=True)
    if args.job and not edits:
        print("尺寸与当前设计相同，未启动中望。")
        return 0
    job=model_job.plan([spec])[0]
    native=direct_target(doc,before,spec,edits) if state and not args.fields else {}
    method="原生改值" if native else ("关联重建" if edits else "新建")
    generation=gen+int(bool(edits))
    words=""
    if len(edits)>1 and lathe93.active(doc):
        from meridian93 import short_changes
        words=short_changes(edits)
        if not words and len(spec["operations"])>1:
            from flange_circle96 import short
            words=short(new,spec,edits,before)
    if not words:
        words="、".join(f"{cn.label(new,k)} {a:.12g}→{b:.12g}{cn.unit(new,k)}" for k,(a,b) in edits.items())
    note=("，联动"+"、".join(touched[:4])) if touched else ""
    line=f"{spec['name']} 第{generation}轮{method}  "+(words or f"{len(job['steps'])} 步")+note
    if not args.execute:
        print("预览  "+line)
        return 0
    out=args.out or Path(time.strftime("zw_%Y%m%d_%H%M%S"))
    dest=out.absolute()
    if native:
        item=dict(source=str(state["path"]),source_sha256=state["sha256"],set_mm=native,
                  before_mm={k:state["values"][k] for k in native})
        result=quick.run_native([item],args,dest)
        part=result["parts"][state["path"].name]
        values=continuity._values(part["after"])
        require(all(k in values and abs(values[k]-native.get(k,v))<=1e-7 for k,v in state["values"].items()),
                "独立原生驱动未按设计保留")
        write_json(dest/"input.json",[spec])
        write_json(dest/"quick.json",dict(sessions=1,seconds=round(time.monotonic()-t,2),
                   parts={state["path"].name:dict(changes_mm={k:[item["before_mm"][k],v] for k,v in native.items()})}))
    else:
        model_job.build([spec],dest,True,fields=args.fields,quiet=True)
        result=_read(dest/"verified.json")[0]
    if state:require(digest(state["path"])==state["sha256"],"原件在本轮执行期间发生变化")
    file=spec["name"]+".Z3PRT"
    h=digest(dest/"pack"/file)
    require(h==result["files_sha256"][file] and (not state or h!=state["sha256"]),"新件与原生回读不符")
    meta=dict(format=1,generation=generation,method=method,changes=edits,linked=touched,
              parent_sha256=state["sha256"] if state else None,sha256=h,design_sha256=fingerprint(new))
    write_json(dest/"design.json",new)
    write_json(dest/"design_state.json",meta)
    print(line)
    print(f"1 次会话，{time.monotonic()-t:.2f} 秒，已重开。{out/'pack'}")
    return 0


def main(argv):
    p=argparse.ArgumentParser(prog="quick.py",allow_abbrev=False)
    p.add_argument("--design",type=Path,required=True,help="由设计参数和工序表新建，或先改后建")
    p.add_argument("--focus")
    p.add_argument("--say")
    p.add_argument("--out",type=Path)
    p.add_argument("--fields",action="store_true",help="同一会话读取拉伸、圆角及倒角字段")
    p.add_argument("--execute",action="store_true")
    p.set_defaults(job=None,step=False)
    return run(p.parse_args(argv))
