"""Plan and create independent single-body parts in one isolated native session."""
import math
from pathlib import Path
import time

import features as ft
from assembly import require, digest
from zw3d import write_json


def from_table(name, data):
    """Translate explicit dimensions only. Unsupported rows are never silently discarded."""
    require(isinstance(data,dict), "选中项必须含完整的零件定义")
    if "operations" in data:
        require(data.get("name", name)==name,"零件键和模型名不一致")
        return dict(data,name=name)
    ft.keys(data,"material ops","label")
    require(isinstance(data["ops"],list) and data["ops"], "工序表为空")
    ops=[]
    for i,row in enumerate(data["ops"],1):
        require(isinstance(row,list) and len(row)==4 and type(row[1]) in (int,bool)
                and row[1] in (0,1),f"{name} 第 {i} 行需要类型、加减、尺寸及坐标")
        kind,remove,dims,points=row
        cut=bool(remove)
        if kind=="rev" and dims==[]:
            op=dict(kind="revolve",points=points,cut=cut)
        elif kind=="cyl" and points==[]:
            vals=ft.vector(dims,8)
            x,y,z,r,h,*axis=vals
            require(r>0 and h>0, f"{name} 第 {i} 行需正半径和长度")
            op=dict(kind="hole" if cut else "cylinder",base=[x,y,z],d=r*2,length=h,axis=axis)
        elif kind=="box" and points==[]:
            vals=ft.vector(dims,6)
            op=dict(kind="box",min=vals[:3],size=[vals[j+3]-vals[j] for j in range(3)],cut=cut)
        else:
            raise ValueError(f"{name} 第 {i} 行 {kind} 未支持，请显式写成新建工序")
        ops.append(op)
    return dict(name=name,material=data["material"],operations=ops)


def grouped(operations):
    """Merge only consecutive, disjoint holes with the same positive Z extrusion."""
    output=[]
    batch=[]
    def flush():
        if len(batch)<2:
            output.extend(batch)
        else:
            head=batch[0]
            output.append(dict(kind="hole_group",centers=[op["base"][:2] for op in batch],
                               z=head["base"][2],d=head["d"],length=head["length"]))
        batch.clear()
    for op in operations:
        if not (isinstance(op,dict) and op.get("kind")=="hole" and
                op.get("axis",[0,0,1])==[0,0,1]):
            flush()
            output.append(op)
            continue
        ft.keys(op,"kind d length base","axis")
        if "axis" in op:ft.vector(op["axis"])
        center=ft.vector(op["base"])
        d=ft.mm(op["d"],True)
        length=ft.mm(op["length"],True)
        if batch and (len(batch)>=512 or batch[0]["d"]!=d or batch[0]["length"]!=length or
                      batch[0]["base"][2]!=center[2] or
                      any(math.dist(center[:2],other["base"][:2])<=d+.001 for other in batch)):
            flush()
        batch.append(op)
    flush()
    return output


def _planar_batches(steps, operations):
    """Combine adjacent single through cuts. Leave all other cuts in order."""
    if (3<=len(operations)<=65 and steps[0]["kind"]==5 and operations[0]["kind"]=="revolve"
            and operations[1]["kind"]=="plane_holes"):
        import flange96
        return flange96.packed(steps,operations)
    if not 5<=len(operations)<=65 or steps[0]["kind"]!=9 or len(steps[0]["points"])>129:
        return steps
    base=steps[0]
    a=base["args"]
    start=[v-n for v,n in zip(a[:3],a[3:6])]
    through=set()
    # The operation record retains counterbores as one feature. Its two
    # native cuts share source_index and must stay together.
    for op in operations[1:]:
        if op["kind"]=="plane_holes":
            if len(op["centers"])!=1:
                return steps
        elif op["kind"]!="plane_extrude" or len(op["points"])>128:
            return steps
    for idx,s in enumerate(steps[1:],1):
        b=s["args"]
        if (s["kind"] not in (9,10) or not s["cut"] or
                s["points"][0]!=base["points"][0] or b[3:6]!=a[3:6]):
            return steps
        if s["kind"]==10 and "counterbore" not in operations[s["source_index"]]:
            if math.dist(b[:3],start)>1.e-8 or abs(b[6]-a[6]-2)>1.e-8:
                return steps
            through.add(idx)
        else:
            floor=a[6]+1-b[6]
            origin=[v+n*floor for v,n in zip(a[:3],a[3:6])]
            if not (-1.00000001<=floor<a[6]) or math.dist(b[:3],origin)>1.e-8:
                return steps
    packed=[base]
    batch=[]
    def flush():
        if len(batch)<4:
            packed.extend(batch)
        else:
            head=batch[0]
            pts=[head["points"][0]]+[s["points"][1] for s in batch]
            packed.append(dict(head,points=pts,source_end=batch[-1]["source_index"]))
        batch.clear()
    for idx,step in enumerate(steps[1:],1):
        if idx not in through:
            flush()
            packed.append(step)
            continue
        if batch and (batch[0]["args"]!=step["args"] or
                      any(math.dist(s["points"][1],step["points"][1])<=2*step["args"][7]+.001
                          for s in batch)):
            flush()
        batch.append(step)
    flush()
    if len(steps)==len(packed):
        return steps
    # A lower-level job may contain an intentionally partial intersection.
    # Keep its original steps unless every cut lies separately in the stock.
    from profile87_outline import validate
    try:
        validate(dict(operations=operations))
    except ValueError:
        return steps
    return packed


def plan(specs, *, pack_planes=True):
    require(isinstance(specs,list) and 1<=len(specs)<=32,"每批请指定 1 至 32 个独立新件")
    jobs=[]
    seen=set()
    for spec in specs:
        ft.keys(spec,"name material operations","expected")
        ops=spec["operations"]
        require(isinstance(ops,list) and 1<=len(ops)<=8192,"单件请提供 1 至 8192 条原始工序")
        from patterns import expand
        compact=grouped(expand(ops))
        info=ft.plan(dict(spec,operations=compact))
        if pack_planes:
            info["steps"]=_planar_batches(info["steps"],compact)
        if len(info["steps"])>32:
            info["measure_at_end"]=True
        require(len(specs)==1 or not info["trial_mm"],"多件共建时请将试改另存为独立作业")
        require(info["name"].casefold() not in seen,"本批存在同名零件")
        seen.add(info["name"].casefold())
        info["input_count"]=len(ops)
        jobs.append(info)
    return jobs


def header(jobs,literal,recovery=None):
    out=[]
    for i,job in enumerate(jobs):
        out.extend([f"namespace model{i} {{",ft.header(job,literal),
                    "#define MEASURE_AT_END" if job.get("measure_at_end") else "",
                    "#define ZW_SKIP_STEP" if job.get("skip_step") else ""])
        if recovery:
            require(len(jobs)==1,"保存点仅适用于单件")
            out.extend(recovery.macros())
        out.append('#include "features.inc"')
        if recovery:
            out.extend(["#undef ZW_SAVE_EVERY","#undef ZW_RESUME_AT","#undef ZW_RESUME_SHAPE"])
        out.extend(["#undef ZW_SKIP_STEP","#undef MEASURE_AT_END","#undef SECTION_DRIVEN","}"])
    out.append("static int task(){")
    for i in range(len(jobs)):
        out.extend([f'LOG("make_start\\t{i}\\n");',f'CHECK(model{i}::task());',f'LOG("make_done\\t{i}\\n");'])
    return "\n".join(out+["return 0;}"])


def verify(jobs,run,rows):
    marks=[i for i,r in enumerate(rows) if r and r[0] in ("make_start","make_done")]
    require(len(marks)==2*len(jobs) and rows[-1]==["end","0"],"中望未完成本批新建")
    result={}
    files={}
    for i,job in enumerate(jobs):
        lo,hi=marks[2*i:2*i+2]
        require(rows[lo]==["make_start",str(i)] and rows[hi]==["make_done",str(i)],"零件回读顺序不匹配")
        name=job["name"]
        try:
            result[name]=ft.verify(job,run,rows[lo+1:hi])
            if job.get("fields"):
                from feature_fields import parse_fields
                result[name]["native_fields"]=parse_fields(rows[lo+1:hi])
        except ValueError as exc:
            raise ValueError(name+" "+str(exc)) from exc
        for suffix in ((".Z3PRT",) if job.get("skip_step") else (".Z3PRT",".stp")):
            file=run/"pack"/(name+suffix)
            files[file.name]=digest(file)
    return dict(parts=result,files_sha256=files)


def _brief(job,record=None):
    n=len(job["steps"])
    p=job.get("section")
    extra=(f"，截面全约束，{len(p['drivers_mm'])} 个驱动" if p else "")
    if record is not None:
        return f"{job['name']}  {record['nominal']['features']} 个原生特征{extra}"
    first=job["steps"][0]
    dims=""
    if first["kind"]==2 and first["args"][5:]==[0,0,1]:
        dims=f"，Ø{first['args'][3]*2:g}×{first['args'][4]:g}"
    elif first["kind"]==1:
        dims="，"+"×".join(f"{x:g}" for x in first["args"][3:])
    groups=[f"{len(s['points'])}×Ø{s['args'][2]*2:g}" for s in job["steps"] if s["kind"]==7]
    if groups:
        dims+="，孔组 "+"、".join(groups[:3])+("…" if len(groups)>3 else "")
    return f"{job['name']}  {job['material']}，{job['input_count']} 条输入 → {n} 步{extra}{dims}"


def build(specs,out=None,execute=False,*,fields=False,quiet=False,step="all",
          checkpoint_every=None,resume_from=None):
    t=time.monotonic()
    jobs=plan(specs,pack_planes=not (fields or checkpoint_every is not None or resume_from is not None))
    recovery=None
    if checkpoint_every is not None or resume_from is not None:
        from resume84 import Recovery
        require(len(jobs)==1 and step=="all" and not fields,"保存点只支持单件及完整导出，请单独查询字段")
        recovery=Recovery(jobs[0],checkpoint_every,resume_from)
    if not execute:
        for job in jobs:print("预览  "+_brief(job))
        if recovery:print(recovery.preview())
        return 0
    import native
    out=Path(out or time.strftime("zw_%Y%m%d_%H%M%S"))
    run=out.absolute()
    require(not run.exists() and run.resolve()==run and not run.is_symlink(),
            "请指定未用过的普通输出目录")
    if resume_from is not None:
        require(not run.is_relative_to(Path(resume_from).resolve()),"续建请另选原作业以外的新目录")
    native.resolve_tools()
    require(step in ("all","last","none"),"STEP 选项错误")
    for i,job in enumerate(jobs):
        if step=="none" or step=="last" and i+1<len(jobs):job["skip_step"]=True
    body=header(jobs,native.literal,recovery)
    if fields:
        for job in jobs:job["fields"]=True
        body='#define ZW_QUERY_FIELDS\n#include "feature_fields.inc"\n'+body
    run.mkdir(parents=True,exist_ok=False)
    (run/"pack").mkdir()
    (run/"trial").mkdir()
    write_json(run/"input.json",specs)
    write_json(run/"plan.json",jobs)
    if recovery:recovery.prepare(run)
    with native.single_host(run, eligible=not fields and recovery is None):
        sdk=native.build(run,"feature_batch",body)
        if recovery:recovery.check_input(run,before_open=True)
        try:
            rows=native.execute(run,*sdk)
            if recovery:rows=recovery.completed(run,rows)
            result=verify(jobs,run,rows)
        except (RuntimeError,ValueError,OSError) as exc:
            if recovery:
                note=recovery.failure(run)
                raise ValueError(f"{jobs[0]['name']} 未完成，请勿交付。{note} {exc}") from exc
            log=run/"read.log"
            if log.is_file():
                for line in reversed(log.read_text("mbcs",errors="replace").splitlines()):
                    if line.startswith("make_start\t"):
                        num=int(line.split("\t")[1])
                        if 0<=num<len(jobs):
                            raise ValueError(f"{jobs[num]['name']} 所在批次未完成，请勿交付 {out}。{exc}") from exc
            raise
    if recovery:result.update(recovery.receipt())
    write_json(run/"verified.json",result)
    seconds=round(time.monotonic()-t,2)
    short={}
    for job in jobs:
        name=job["name"]
        record=result["parts"][name]
        if not quiet:print(_brief(job,record))
        short[name]=dict(inputs=job["input_count"],steps=len(job["steps"]),features=record["nominal"]["features"],
                         drivers=len(record["nominal"]["drivers_mm"]),volume_mm3=record["nominal"]["volume_mm3"])
    write_json(run/"quick.json",dict(sessions=1,seconds=seconds,parts=short))
    if not quiet:
        if recovery:print(recovery.summary())
        print(f"1 次会话，{seconds:g} 秒。已保存并重开 {len(jobs)} 件，结果在 {out/'pack'}")
    return 0
