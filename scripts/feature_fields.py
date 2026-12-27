"""Read targeted numeric fields on a local ZW3D copy, optionally trial one literal distance."""
import argparse
import math
from pathlib import Path
import shutil
import sys

from assembly import require, digest
from zw3d import write_json

KINDS={"拉伸":1, "圆角":2, "倒角":3}


def parse_fields(rows,stage="nominal"):
    """Only history order within this version is exposed, never transient entity ids."""
    result={}
    for row in rows:
        if not row or row[0] not in ("field_head","field_value") or row[1:2]!=[stage]:
            continue
        require(len(row)==(7 if row[0]=="field_head" else 8),"特征读数不完整")
        order=int(row[2])
        if row[0]=="field_head":
            _,_,_,template,name,mode,code=row
            require(order>0 and order not in result and template and
                    mode in ("unavailable","evaluated","cached") and
                    (mode=="unavailable")==bool(int(code)), "特征序号或读取状态不符")
            result[order]=dict(order=order,template=template,name=name,mode=mode,
                               sdk_code=int(code),fields=[])
        else:
            _,_,_,key,label,unit,num,candidate=row
            require(order in result and result[order]["mode"]!="unavailable" and
                    unit in ("mm","deg","number") and math.isfinite(float(num)) and
                    candidate in ("0","1"),"数值字段缺少有效来源")
            result[order]["fields"].append(dict(id=int(key),label=label,unit=unit,value=float(num),
                                                literal_distance=candidate=="1"))
    return list(result.values())


def brief(records):
    hints=[]
    for rec in records[:5]:
        fields=rec["fields"]
        distances=[f for f in fields if f["unit"]=="mm"]
        shown=(distances or fields)[:4]
        items=[f"{f['label'] or '#'}[{f['id']}]={f['value']:.10g}"+
               {"mm":"mm","deg":"°","number":""}[f["unit"]] for f in shown]
        msg="、".join(items) or ("无法读取" if rec["mode"]=="unavailable" else "无标量")
        if len(distances or fields)>len(shown):msg+="…"
        if rec["mode"]=="cached":msg+="（上次求值）"
        hints.append(f"{rec['order']} {rec['name'] or rec['template']}  {msg}")
    if len(records)>len(hints):hints.append(f"共 {len(records)} 项，余见详情")
    return "\n".join(hints) or "未找到所选特征"


def _kind(record):
    t=record["template"]
    if t.startswith(("FtAllExt","FtExtrude")):return 1
    if t.startswith("FtFillet"):return 2
    if t.startswith("FtChamfer"):return 3
    return 0


def select(records,kind=0,order=0,name=None):
    return [r for r in records if (not kind or _kind(r)==kind) and
            (not order or r["order"]==order) and (not name or r["name"]==name)]


def load_fields(job,part,h):
    from edit_plan import _read
    path=job/"fields.json"
    if not path.exists():path=job/"verified.json"
    record=_read(path)[0]
    require(record.get("files_sha256",{}).get(part.name)==h,"回读记录与所选零件不符，请重新查询")
    item=record["parts"].get(part.stem,record["parts"].get(part.name,{}))
    require(isinstance(item.get("native_fields"),list),"所选作业未记录特征字段")
    return item["native_fields"]


def target(records,field,new):
    from turned import dimension
    require(len(records)==1,"请用 --order 指定唯一的原生特征序号")
    r=records[0]
    require(r["mode"]=="evaluated" and _kind(r) in (1,2,3) and
            r["name"].isprintable() and r["name"] and not set("<>:")&set(r["name"]),
            "试改只支持本次求值的拉伸、圆角及倒角，且特征名须可定位")
    candidates=[f for f in r["fields"] if f["id"]==field]
    require(len(candidates)==1 and candidates[0]["literal_distance"] is True and
            candidates[0]["unit"]=="mm","所选字段不是独立的正长度候选")
    before=candidates[0]["value"]
    new=dimension(new)
    require(math.isfinite(before) and before>0 and abs(before-new)>1e-7,"新旧尺寸相同或原值无效")
    return dict(order=r["order"],template=r["template"],name=r["name"],
                id=field,before_mm=before,after_mm=new)


def header(leaf,literal,kind=0,order=0,change=None):
    c=change or {}
    return "\n".join((
        f"static const char* partLeaf={literal(leaf)};",
        f"static const char* wantedName={literal(c.get('name',''))};",
        f"static const char* wantedTemplate={literal(c.get('template',''))};",
        f"static const int wantedKind={int(kind)},wantedOrder={int(c.get('order',order))};",
        f"static const bool changeField={'true' if change else 'false'};",
        f"static const int wantedField={int(c.get('id',0))};",
        f"static const double oldValue={float(c.get('before_mm',0)):.16g},"
        f"newValue={float(c.get('after_mm',0)):.16g};"))


def verify_trial(rows,change):
    def sample(stage,key):
        records=parse_fields(rows,stage)
        require(len(records)==1,"缺少目标特征的唯一回读")
        r=records[0]
        require(all(r[k]==change[k] for k in ("template","name","order")) and
                r["mode"]=="evaluated","特征已变化或无法重新求值")
        fs=[f for f in r["fields"] if f["id"]==change["id"]]
        require(len(fs)==1 and fs[0]["unit"]=="mm" and
                abs(fs[0]["value"]-change[key])<=1e-7,"实际读回长度与指令不符")
        bodies=[r for r in rows if r[:2]==["field_body",stage]]
        require(len(bodies)==1 and len(bodies[0])==4,"缺少单实体读数")
        volume=float(bodies[0][3])
        require(math.isfinite(volume) and volume>0,"体积无效")
        return records,int(bodies[0][2]),volume
    _,n0,v0=sample("nominal","before_mm")
    rec,n1,v1=sample("after","after_mm")
    require(n0==n1 and n1>=change["order"] and not math.isclose(v0,v1,rel_tol=1e-11,abs_tol=1e-7),
            "历史数量改变或未观察到体积变化，未交付试件")
    return dict(native_fields=rec,change=change,volumes_mm3=[v0,v1])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    p.add_argument("part",type=Path,help="独立原生零件 .Z3PRT")
    p.add_argument("--kind",choices=KINDS)
    p.add_argument("--order",type=int,help="当前版本的特征顺序，从 1 开始")
    p.add_argument("--name",help="完整特征名")
    p.add_argument("--reuse",type=Path,help="有对应字段记录的作业目录")
    p.add_argument("--field",type=int,help="原生输入字段编号")
    p.add_argument("--set-mm",type=float,help="按已有回读试改单项长度")
    p.add_argument("--out",type=Path,help="全新目录")
    g=p.add_mutually_exclusive_group()
    g.add_argument("--execute",action="store_true")
    g.add_argument("--compile",action="store_true")
    a=p.parse_args(argv)
    require(a.part.suffix.lower()==".z3prt" and a.part.is_file() and not a.part.is_symlink()
            and a.part.name.isprintable() and a.part.stat().st_size>0,"请提供普通独立 .Z3PRT 文件")
    file=a.part.resolve(strict=True)
    h=digest(file)
    kind=KINDS.get(a.kind,0)
    order=a.order or 0
    require(a.order is None or 1<=order<=2147483647,"无效特征序号")
    require((a.field is None)==(a.set_mm is None),"--field 和 --set-mm 需一起提供")
    require(a.field is None or a.reuse and 0<a.field<=2147483647 and order,
            "试改需 --reuse 对应作业、--order 与有效字段编号")
    change=None
    if a.reuse:
        records=select(load_fields(a.reuse,file,h),kind,order,a.name)
        if a.set_mm is None:
            require(not a.execute and not a.compile and not a.out,"复用查询不执行原生操作")
            print(brief(records))
            return 0
        change=target(records,a.field,a.set_mm)
    if not (a.execute or a.compile):
        if change:
            print(f"预览  {file.stem}  {change['name']}[{a.field}] "
                  f"{change['before_mm']:g}→{change['after_mm']:g} mm")
        else:
            print(f"预览  {file.stem}  查询{a.name or a.kind or '特征'}字段，需 --out 新目录 --execute")
        return 0
    require(a.out,"执行须提供全新的 --out 目录")
    run=a.out.absolute()
    require(run.resolve()==run and not run.exists() and not run.is_symlink(),"请另选新目录")
    import native
    native.resolve_tools()
    require(len(file.name.encode("mbcs"))<=120,"请缩短文件名")
    code=header(file.name,native.literal,kind,order,change)
    run.mkdir(parents=True,exist_ok=False)
    (run/"trial").mkdir()
    trial=run/"trial"/file.name
    shutil.copyfile(file,trial)
    require(digest(trial)==h,"试件复制不完整")
    args=native.build(run,"feature_fields",code)
    if a.compile:
        print("特征查询插件编译完成，未启动中望")
        return 0
    rows=native.execute(run,*args)
    require(digest(file)==h and rows[-1]==["end","0"],"原件已变化或原生任务未成功")
    result=dict(native_fields=parse_fields(rows))
    new_hash=h
    if change:
        result=verify_trial(rows,change)
        result["source_sha256"]=h
        new_hash=digest(trial)
        require(new_hash!=h,"试件未保存")
        (run/"pack").mkdir()
        copy=run/"pack"/file.name
        shutil.copyfile(trial,copy)
        require(digest(copy)==new_hash,"试件交付副本不匹配")
    write_json(run/"fields.json",dict(parts={file.stem:result},files_sha256={file.name:new_hash}))
    print(brief(select(result["native_fields"],kind,order,a.name)))
    if change:print("试件已重开，结果在",run/"pack")
    return 0


if __name__=="__main__":
    try:sys.exit(main())
    except (ValueError,RuntimeError,OSError,KeyError,TypeError,OverflowError) as exc:
        print("特征查询或试改未完成。"+str(exc)[:220],file=sys.stderr)
        sys.exit(1)
