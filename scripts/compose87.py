"""Plan a fresh design and its independent additions before opening a single host."""
from pathlib import Path
import os

from assembly import digest, require
import chain86
import design
import drive83
import geometry85
import model_job
import reanchor86
from zw3d import write_json


def _direction(req):
    q = req["query"]
    require(req["kind"] in (1, 2, 3, 4, 5, 8, 10) and not req.get("prior")
            and not req["relative"] and not req["all"] and q.get("kind") == "plane"
            and not {"candidate", "previous", "named", "prior"}.intersection(q),
            "引用、选边或相对错角需先实测")
    inclined = req.get("inclined")
    if inclined:
        normal = inclined["toward"] or inclined["normal"]
        require(normal and inclined["rim"] and not inclined.get("point"),
                "斜面需给出朝向、设计圆边和局部方向")
        return normal
    require(q.get("terminal") and q.get("axis") in (0, 1, 2) and q.get("sign") in (-1, 1),
            "请给出可重新定位的端面")
    return [q["sign"] if i == q["axis"] else 0 for i in range(3)]


def _anchor(item, spec, disk):
    """Check against the design at introduction and after each base change.

    Confirm the predicted axis again on the actual final shape in check_plan.
    Never infer a measured face ID, ring offset or an old support frame.
    """
    req = item["request"]
    tilted = req.get("inclined")
    ref = req["datum"]
    if tilted:
        require(not disk, "参数盘不能离线识别此斜面")
        hits = [(i, hole[1]) for i, op in enumerate(spec["operations"])
                if (hole := reanchor86._hole(op)) and abs(hole[0]-tilted["rim"]) < .0001]
        require(len(hits) == 1, "斜面圆边不能唯一对应原设计孔，或其直径已变")
        index, axis = hits[0]
        require(item.setdefault("_hole_index", index) == index, "圆边所依附的设计孔已变")
        item["_target_axis"] = axis
    elif ref or disk:
        require(ref and ref["kind"] in ("hole", "center") and req["query"]["axis"] == 2,
                "盘件以中心孔为基准，在顶面或底面追加")
        if disk:
            diameter = disk["centerD"]
        else:
            bores = [op for op in spec["operations"] if op["kind"] == "bore"
                     and op.get("variable") == "centerD" and op.get("base",[])[:2] == [0,0]]
            require(len(bores)==1, "原设计缺少唯一的中心孔")
            diameter = bores[0]["d"]
        require(ref["kind"]=="center" or abs(ref["d"]-diameter)<.0001,
                "中心孔直径与基准不符，请逐轮核对")
        item["_target_axis"] = ([0.,0.,0.],[0.,0.,1.])


def _role(name, doc, disk):
    """An attachment named 筋数 must never turn a rib edit into a diameter edit."""
    if not name:
        return
    if disk:
        from language83_drive import _LABELS
        aliases = {*disk, *drive83.LABELS, *_LABELS, "止口直径", "止口高度"}
        conflict = name in {x.upper() for x in aliases}
    else:
        try:
            design.cn._key(doc,name,())
        except ValueError:
            conflict = name in doc.get("features",{})
        else:
            conflict = True
    require(not conflict, f"名称“{name}”与原设计参数或特征重名，请换一个名称")


def _addition(text, req, name):
    direction = _direction(req)
    require(name or req["datum"], "请为新增特征指定 --name，或引用设计中心孔")
    item = dict(say=text, name=name, request=req, overrides={}, phase=req["angle"],
                count=req.get("count") or (2 if req.get("mirror") else 1),
                _direction=direction)
    require(chain86.request_for(item)==req, "无法重建追加要求")
    return item


def _design_builder(doc, spec):
    def build(dest):
        model_job.build([spec],dest,True,quiet=True,step="none")
        part = dest/"pack"/(spec["name"]+".Z3PRT")
        write_json(dest/"design.json",doc)
        write_json(dest/"design_state.json",dict(format=1,generation=0,method="新建",changes={},
                   linked=[],parent_sha256=None,sha256=digest(part),design_sha256=design.fingerprint(doc)))
    return build


def _disk_builder(values):
    fields = ",".join(f"{k}={v:g}" for k,v in values.items())
    cmd = ["--set", fields]
    require(drive83.plan(drive83.parser().parse_args(cmd))["values"] == values,
            "参数盘合并后的尺寸无法精确传递")
    def build(dest):
        drive83.main([*cmd,"--out",str(dest),"--execute"])
    return build


def plan(args, first):
    """Consume every phrase in order. No output directories or native calls."""
    import compact_model
    from flow86 import _disk_change
    doc = spec = disk = None
    if first[0] == "--compact":
        specs,doc = compact_model._compile(first[1])
        require(doc and len(specs)==1,"仅支持一件有设计记录的参数化零件")
        spec = specs[0]
        model_job.plan([spec])
        label = spec["name"]
    else:
        require(first == ["--parametric"],"只可从组合设计或原生止口盘开始")
        disk = drive83.DEFAULTS["compact"].copy()
        label = Path(drive83.filename("compact")).stem
    items,notes = [],[]
    for number, raw in enumerate(args.then,2):
        text = raw.strip().rstrip("。")
        name = args.names.get(number)
        try:
            require(text,"请给出完整要求")
            try:
                req = geometry85.parse(text)
            except ValueError:
                req = None
            if req:
                _role(name,doc,disk)
                item = _addition(text,req,name)
                _anchor(item,spec,disk)
                items.append(item)
                continue
            require(not name,"名称只用于明确的追加步骤")
            target = chain86._member(items,text)[0] if items else None
            if target:
                # _combine also rejects pronouns, ordinals and layout changes.
                notes.append(chain86._combine(items,[text]))
                continue
            if disk:
                new = _disk_change("compact",disk,text)
                require(new!=disk,"参数盘尺寸没有改变")
                disk = new
                notes.append(text)
            else:
                new,_,spec,changes,_ = design.revise(doc,text)
                require(changes,"原设计尺寸没有改变")
                model_job.plan([spec])
                notes.append("、".join(f"{design.cn.label(doc,k)}{doc['parameters'][k]:g}→{v:g}"
                                      for k,v in changes.items()))
                doc = new
            for item in items:
                _anchor(item,spec,disk)
        except ValueError as exc:
            raise ValueError(f"第 {number} 步，{exc}。需逐轮定位时去掉 --final-only") from exc
    require(items,"未解析到追加特征")
    builder = _disk_builder(disk) if disk else _design_builder(doc,spec)
    return label,items,notes,builder


def create(args, first, options):
    from flow86 import _summary
    require(args.final_only and not (args.on or args.next),"仅用于明确请求末版的新建设计")
    label,items,notes,builder = plan(args,first)
    summary = f"{label} 仅建末版，{1+len(args.then)} 步合并为 1 个基版和 {len(items)} 项追加"
    summary += _summary(args.names)
    if notes:
        summary += "，" + "，".join(notes)
    if not args.execute:
        print("预览 "+summary+"。执行时实测定位，不生成中间版本")
        return 0
    dest = args.out.absolute()
    require(not os.path.lexists(dest) and dest.resolve()==dest and dest.name.casefold()!="pack",
            "请选择未使用的普通目录，不可命名为 pack")
    chain86._build_chain(dest,items,options,builder)
    print(summary + f"，已重开 | {args.out/'pack'}")
    return 0
