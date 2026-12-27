"""Portable measured additions. Rebuild a changed parent and rebind each successor.

Only a validated design, a native flange job or an explicitly named plain file
can start an editable chain. The chain is data, never a list of CLI invocations.
"""
import contextlib
from copy import deepcopy
import io
import math
import os
from pathlib import Path
import re
import shutil
from types import SimpleNamespace
import unicodedata

from assembly import digest, require
from edit_plan import _read
from handoff83 import Bundle, _portable, _regular
from select84 import selection_name
from zw3d import write_json


FILE = "chain86.json"
BASE = "seed86"
KEY = "chain86_sha256"
LIMIT = 20


def _record(root, key):
    path = root / key
    _regular(path)
    require(path.stat().st_size <= 32_000_000, "追加记录过大")
    return _read(path)[0]


def _part_file(leaf):
    require(isinstance(leaf, str) and leaf.isprintable() and not re.search(r"[:/\\]", leaf)
            and len(leaf) <= 180 and Path(leaf).suffix.lower() in (".z3prt", ".step", ".stp")
            and not Path(leaf).is_reserved(), "追加基版须为独立文件名")
    return leaf


class Seed:
    """Re-derive an exact allowlist, even when the source is a received package."""
    def __init__(self, src):
        self.src = src.absolute()
        self.rewrites = {}
        if self.src.is_file():
            _regular(self.src)
            self.leaf = _part_file(src.name)
            self.stamp = digest(src)
            self.kind = "file"
            self.files = {self.leaf: self.stamp}
        else:
            b = Bundle(self.src)
            # Never recursively load a nested chain, even on a malformed input.
            require(not b.has(FILE) and not b.has("append85.json") and
                    b.rec.get("mode") != "append85" and
                    (b.has("design_state.json") or b.rec.get("drive83") == 1),
                    "需要有设计记录的原始作业")
            b.inspect()
            require(b.kind in ("design", "parametric"), "不支持该设计类别")
            self.leaf = _part_file(b.name + ".Z3PRT")
            self.stamp, self.kind, self.files = b.key, b.kind, b.files
            self.rewrites = b.rewritten
        self.info = dict(kind=self.kind, file=self.leaf, sha256=self.stamp, files=self.files)

    def save(self, work):
        folder = work / BASE
        folder.mkdir()
        for key, stamp in self.files.items():
            target = folder / key
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as dest:
                if key in self.rewrites:
                    dest.write(self.rewrites[key])
                else:
                    path = self.src if self.kind == "file" else self.src / key
                    _regular(path)
                    with path.open("rb") as source:
                        shutil.copyfileobj(source, dest)
            require(digest(target) == stamp, "追加基版在复制时发生变化")


def _frame(frame):
    return (isinstance(frame, dict) and set(frame) == {"origin", "normal", "u", "v"}
            and all(isinstance(row, list) and len(row) == 3 and
                    all(type(x) in (int, float) and math.isfinite(x) for x in row)
                    for row in frame.values()))


def _start_angle(item, op):
    # When moving away from a reference PCD or changing count, preserve the
    # physical start angle. Re-inferring an offset from a different ring is unsafe.
    frame = item["frame"]
    d = [p-o for p, o in zip(op["p"], frame["origin"])]
    u, v = item["request"]["local"] or (0., 0.)
    x = sum(a*b for a, b in zip(d, frame["u"])) - u
    y = sum(a*b for a, b in zip(d, frame["v"])) - v
    return math.degrees(math.atan2(y, x))


def request_for(item):
    from geometry85 import parse
    req = parse(item["say"])
    fields = item["overrides"]
    require(isinstance(fields, dict) and set(fields) <= {"width", "count", "pcd", "local", "angle", "depth", "length", "delta", "chamfer"},
            "追加参数字段异常")
    for k, v in fields.items():
        if k == "chamfer":
            require(req["kind"] in (1, 6, 7) and not req.get("inclined") and not req.get("csk90")
                    and type(v) in (float, int) and .0002 < v <= 1.e6, "只支持轴向孔口或已选直边倒角")
        elif k == "count":
            require(req["kind"] in (1, 2, 3, 4, 5, 10) and type(v) is int and 2 <= v <= 64
                    and (req["pcd"] or req["delta"]),
                    "只有孔圈或直线阵列可以修改数量，范围为 2 至 64")
        elif k in ("local", "delta"):
            require((k == "local" or req["delta"]) and req["kind"] in (1, 2, 3, 4, 5, 10)
                    and isinstance(v, list) and len(v) == 2 and
                    all(type(x) in (float, int) and abs(x) <= 1e6 for x in v)
                    and (k != "delta" or math.hypot(*v) > .0002), "局部坐标或阵列步距异常")
        elif k == "angle":
            require(req["kind"] in (1, 2, 3, 4, 5, 10) and req["pcd"] and type(v) in (float, int) and abs(v) <= 360.,
                    "请检查孔圈起角")
            req["relative"] = False
        else:
            require((req["kind"] in (1, 2, 3, 4, 5, 8, 10) or req["kind"] == 9 and k == "width")
                    and req[k] and type(v) in (int, float)
                    and .0002 < v <= 1.e6, "请检查尺寸和特征类型")
        req[k] = v
    require((req["kind"] != 8 or req["width"] > req["length"] + .0002)
            and (req["kind"] != 5 or req["length"] > req["width"] + .0002)
            and (not req["chamfer"] or req["through"] or req["kind"] != 1
                 or req["depth"] > req["chamfer"] + .0002), "槽长宽或孔深与倒角不相容")
    if req["kind"] == 10:
        require(req["through"] == 1 and not req["chamfer"] and req["width"] > .001 and
                req["length"] > req["width"] + .002 and req["depth"] > .001,
                "沉孔直径必须大于通孔直径，深度必须为正")
    return req


def _assert_item(item, stamp):
    require(isinstance(item, dict) and set(item) == {"say", "name", "request", "overrides", "frame",
            "count", "source", "result", "phase"} and _frame(item["frame"]) and
            item["source"] == stamp and re.fullmatch("[0-9a-f]{64}", item["result"]) and
            item["result"] != stamp and type(item["count"]) is int and 1 <= item["count"] <= 64
            and (item["name"] is None or selection_name(item["name"]) == item["name"])
            and type(item["phase"]) in (int, float) and abs(item["phase"]) <= 360.
            and request_for(item) == item["request"], "追加工序、来源或定位记录不一致")


def read(root, bundle=None):
    root = Path(root).absolute()
    if bundle is None and (root / "handoff.json").exists():
        # Verify the whole manifest once and use the exact data just checked.
        job = Bundle(root)
        job.inspect()
        require(job.append_chain, "缺少可重放的追加关系")
        return job.append_chain
    verified = bundle.rec if bundle else _record(root, "verified.json")
    require(verified.get("mode") == "append85" and verified["passed"] is True,
            "追加结果未通过核验")
    app = _record(root, "append85.json")
    _regular(root / FILE)
    require((root / FILE).stat().st_size < 1_000_000, "追加关系文件过大")
    record, key = _read(root / FILE)
    require(key == verified.get(KEY) == app.get(KEY) and _portable(record)
            and set(record) - {"prefix_sha256"} == {"format", "seed", "items", "revision"}
            and record["format"] == 1
            and type(record["revision"]) is int and record["revision"] > 0
            and isinstance(record["items"], list) and 1 <= len(record["items"]) <= LIMIT,
            "缺少追加基版或工序版本不匹配")
    meta = record["seed"]
    path = root / BASE
    if meta["kind"] == "file":
        path /= _part_file(meta["file"])
        _regular(path)
    seed = Seed(path)
    require(seed.info == meta, "原始基版、设计或追加记录已变化")
    names = set()
    stamp = seed.stamp
    for item in record["items"]:
        _assert_item(item, stamp)
        if item["name"]:
            require(item["name"] not in names, "追加特征名称重复")
            names.add(item["name"])
        stamp = item["result"]
    leaf = _part_file(app["file"])
    part = root / "pack" / leaf
    _regular(part)
    last = record["items"][-1]
    require(app["frame"] == last["frame"] and app["say"] == last["say"] and
            app["parent_sha256"] == last["source"] and len(app["operations"]) == last["count"] and
            stamp == app["sha256"] == verified["files_sha256"][leaf] == digest(part),
            "追加链末轮与当前交付件不一致")
    if bundle:
        bundle.files[FILE] = key
        for name, sha in seed.files.items():
            rel = BASE + "/" + name
            require(digest(root / rel) == sha, "追加基版交接内容变化")
            bundle.files[rel] = sha
    return seed, record


def brief(record):
    items = record["items"]
    names = [i["name"] for i in items if i["name"]]
    base = {"design": "关联设计", "parametric": "原生盘", "file": "单件"}[record["seed"]["kind"]]
    return f"{base} R{record['revision']}，可重放 {len(items)} 项追加" + (
        "，可改 " + "、".join(names[:4]) if names else "")


def summary(root):
    job = Bundle(root)
    job.inspect()
    require(job.append_chain, "缺少可重放的追加关系")
    return job.name + " " + brief(job.append_chain[1])


def prepare(path, stamp, request, name):
    root = Path(path).absolute()
    if root.is_dir() and root.name.casefold() == "pack":
        root = root.parent
    if (root / FILE).exists():
        seed, record = read(root)
        require(record["items"][-1]["result"] == stamp, "上轮原件已变化")
        require(len(record["items"]) < LIMIT, "单件最多保留 20 项追加，请为新的几何分支另选独立文件")
        require(not name or all(i["name"] != name for i in record["items"]), "名称已用于另一追加特征")
        return seed, record
    if root.is_dir():
        if not (root / "design_state.json").exists():
            if (root / "append85.json").is_file() and _record(root, "append85.json").get(KEY):
                raise ValueError("缺少追加工序记录，请使用完整作业")
            if not (root / "verified.json").is_file() or _record(root, "verified.json").get("drive83") != 1:
                return None
    elif not name:
        return None
    require(not request.get("prior") and not {"candidate", "previous"}.intersection(request.get("query", {})),
            "首个追加工序需指定可重新定位的平面")
    seed = Seed(root)
    require(seed.stamp == stamp, "追加基版已变化")
    return seed, dict(format=1, revision=0, seed=seed.info, items=[])


def check_plan(item, plan):
    if not item:
        return
    import reanchor86
    frame = plan["frame"]
    # New final-only steps have a design direction but no previous measured frame.
    normal = item["_direction"] if "_direction" in item else item["frame"]["normal"]
    reanchor86.confirm(item,frame)
    require(_frame(frame) and sum(a*b for a, b in zip(normal, frame["normal"])) > .0,
            "支持面方向已反转或无法确认，请重新选择基准")
    req = item["request"]
    expected = req.get("count") or (2 if req.get("mirror") else item["count"])
    if not (req.get("prior") and req["kind"] == 6):
        require(len(plan["operations"]) == expected, "设计变更使选中数量变化，请核对该工序")


PREFIX = "_prefix"


def _prefix_files(root, leaf, stamp):
    """Check a fixed set before reading any metadata from a local checkpoint."""
    require(root.is_dir() and not root.is_symlink() and root.resolve() == root,
            "前缀目录不可用")
    key = "pack/" + _part_file(leaf)
    files = {}
    for rel in (key, "verified.json", "select84.json", "append85.json", "geometry84.json"):
        path = root / rel
        _regular(path)
        files[rel] = digest(path)
    require(files[key] == stamp, "前缀零件与已核对的上轮不一致")
    return files


def _cache_prefix(work, parent, leaf, stamp):
    """One optional local checkpoint. Never transport it in a handoff."""
    from design import fingerprint
    source = Path(parent).absolute()
    if source.name.casefold() == "pack":
        source = source.parent
    files = _prefix_files(source, leaf, stamp)
    dest = work / PREFIX
    try:
        dest.mkdir()
        (dest / "pack").mkdir()
        for rel in files:
            src = source / rel
            _regular(src)
            with src.open("rb") as f, (dest / rel).open("xb") as out:
                shutil.copyfileobj(f, out)
    except OSError:
        # The trusted seed remains the recovery path. Never use a partial cache.
        return None
    require(_prefix_files(dest, leaf, stamp) == files, "复制时前缀已变化")
    return fingerprint(files)


def _checkpoint(root, record, leaf):
    """Digest mismatch, missing checkpoint or handoff -> replay from the seed."""
    import append85
    from design import fingerprint
    folder = root / PREFIX
    key = record.get("prefix_sha256")
    if not key or len(record["items"]) < 2:
        return None
    prev = record["items"][-2]
    try:
        if os.path.lexists(folder / "handoff.json"):
            return None
        files = _prefix_files(folder, leaf, prev["result"])
        if fingerprint(files) != key:
            return None
        file, stamp, _, _, state, _ = append85.source(folder)
        if (stamp == prev["result"] and file == folder / "pack" / leaf and
                state["parent_sha256"] == prev["source"] and state["say"] == prev["say"]):
            return folder
    except (OSError, KeyError, ValueError, TypeError, AttributeError, IndexError, RuntimeError):
        pass
    return None


def capture(work, chain, args, request, plan, stamp, result, part, edit=None, final=True):
    if not chain:
        return None
    seed, record = chain
    require((record["items"][-1]["result"] if record["items"] else seed.stamp) == stamp,
            "追加基版与上轮摘要不符")
    item = dict(say=args.say, name=getattr(args, "name", None), request=request,
                overrides=edit["overrides"] if edit else {}, frame=plan["frame"],
                count=len(plan["operations"]), source=stamp, result=result, phase=0.)
    if request.get("pcd"):
        item["phase"] = _start_angle(item, plan["operations"][0])
    require(_portable(item), "追加文本不能含文件路径或控制字符")
    _assert_item(item, stamp)
    record["items"].append(item)
    if not final:
        return None
    record["revision"] += 1
    record.pop("prefix_sha256", None)
    if len(record["items"]) > 1:
        key = _cache_prefix(work, args.part, part.name, stamp)
        if key:
            record["prefix_sha256"] = key
    seed.save(work)
    write_json(work / FILE, record)
    return digest(work / FILE)


def _member(items, text, *, named_only=False):
    require(not re.search(r"[\d.]\s+[\d.]", text), "尺寸数字中不可夹空格")
    text = re.sub(r"\s+|毫米|MM", "", unicodedata.normalize("NFKC", text).upper())
    text = re.sub(r"^(?:请|把|将|让)+", "", text)
    by_name = sorted(((i["name"], i) for i in items if i["name"]), key=lambda x:-len(x[0]))
    for label, item in by_name:
        if text.startswith(label):
            return item, text[len(label):].lstrip("的")
    require(not named_only, "仅建末版时，后续每句须明确指定一个已命名的追加特征")
    m = re.fullmatch(r"第(\d+)(?:个|项|组)(?:追加)?(?:特征|孔组|孔(?!径|数(?!量)|圈)|槽|凸台)?的?(.+)", text)
    if m:
        require(1 <= int(m[1]) <= len(items), "没有这项追加工序")
        return items[int(m[1])-1], m[2]
    m = re.fullmatch(r"(?:这些孔|这组孔|刚才的孔|上轮新增孔|上次的孔|新增孔|最后一组孔)(?:的)?(.+)", text)
    if m:
        if items[-1]["request"]["kind"] in (1, 10):
            return items[-1], m[1]
        if (len(items) >= 2 and items[-1]["request"]["kind"] == 6
                and items[-1]["request"].get("prior") and items[-2]["request"]["kind"] == 1):
            return items[-2], m[1]
    return None, text


def change_item(item, text):
    """Restrict edited values to existing independent dimensions."""
    req = item["request"]
    fields = item["overrides"]
    n = r"(?:(?:\d+)(?:\.\d*)?|\.\d+)"
    move = re.fullmatch(rf"(?:沿)?([+-]?)([UV])(?:向|轴)?(?:移动|平移|移)([+-]?{n})", text)
    step = re.fullmatch(rf"(?:步距|间距)(?:改为|改成|设为|=)\(([+-]?{n}),([+-]?{n})\)", text)
    if move:
        vals = list(req["local"] or (0., 0.))
        vals["UV".index(move[2])] += (-1 if move[1] == "-" else 1) * float(move[3])
        fields["local"] = vals
    elif step:
        fields["delta"] = list(map(float, step.groups()))
    else:
        seen = set()
        for term in re.split(r"[,、;]", text):
            m = re.fullmatch(rf"(孔径|直径|外径|内径|半径|(?:沉孔|通孔)(?:直?径|深度?)|(?:孔口|直边|入口)?倒角(?:尺寸)?|宽度?|总?长度?|深度?|高度?|分度圆(?:直径)?|孔圈直径|PCD|孔数|数量|起角)?"
                             rf"(?:从({n}))?(?:再)?(改为|改成|改到|设为|=|增大|加大|扩大|放大|缩小|增加|加|减|减少|不变)"
                             rf"(D|Ø|Φ|C|R)?({n})?(个|度|°)?", term)
            require(m, "请指定追加项及要修改的尺寸，如“安装孔孔径改为6”或“孔圈分度圆改为82”")
            label, old, how, prefix, new, unit = m.groups()
            if label and "倒角" in label:
                require(not (label.startswith("直边") and req["kind"] != 7)
                        and not (label.startswith(("孔口","入口")) and req["kind"] == 7),
                        "倒角目标类型不符")
                key = "chamfer"
            elif req["kind"] == 10 and label in ("通孔径", "通孔直径", "沉孔径", "沉孔直径", "沉孔深", "沉孔深度"):
                key = "width" if label.startswith("通") else "length" if label.endswith("径") else "depth"
            elif req["kind"] == 10 and label in ("孔径", "直径", "宽", "宽度", "长", "长度", "总长", "总长度", "深", "深度", None) and unit != "个":
                raise ValueError("请区分通孔径、沉孔径和沉孔深度")
            elif req["kind"] == 1 and req["through"] and label in ("通孔径", "通孔直径"):
                key = "width"
            elif label and label.startswith(("通孔", "沉孔")):
                raise ValueError("只有平底沉孔可分开调整通孔和沉孔尺寸")
            elif req["kind"] == 8:
                require(label in ("外径", "内径", "深度", "深"), "环槽只支持改外径、内径或深度")
                key = {"外径":"width","内径":"length"}.get(label, "depth")
            elif req["kind"] == 9:
                require(label == "半径", "直边圆角只支持修改半径")
                key = "width"
            elif label in ("外径", "内径", "半径"):
                raise ValueError("请区分环槽、圆角半径与孔径")
            elif label in ("数量", "孔数") or not label and unit=="个":
                key = "count"
            elif label in ("分度圆", "分度圆直径", "孔圈直径", "PCD"):
                key = "pcd"
            elif label == "起角":
                key = "angle"
            elif label and "长" in label:
                key = "length"
            elif label and label[0] in "高深":
                key = "depth"
                require((label[0] == "高") == (req["kind"] in (2, 3)), "请区分凸台高度和切除深度")
            else:
                key = "width"
                require((label in ("宽", "宽度")) == (req["kind"] in (3, 4, 5)), "请区分直径和槽宽")
            require((prefix is None or prefix=="C" and key=="chamfer"
                     or prefix=="R" and req["kind"] == 9 and key=="width"
                     or prefix in ("D","Ø","Φ") and req["kind"] in (1,2,8,10) and key in ("width","pcd","length")),
                    "请检查直径、半径及倒角标记")
            require(key not in seen and (req.get(key) or (key=="angle" and req["pcd"])
                                          or key=="chamfer" and req["kind"] == 1 and not req.get("inclined"))
                    and (unit is None or unit=="个" and key=="count" or unit in ("度","°") and key=="angle"),
                    "尺寸重复、单位不符或原工序没有这一尺寸")
            current = req[key] if key != "angle" else item["phase"]
            require(old is None or abs(float(old)-current) < 1e-6, "所给原值与当前追加尺寸不同")
            seen.add(key)
            if how == "不变":
                require(not new, "保持不变的项目请勿另给数值")
                continue
            require(new, "缺少新尺寸")
            val = float(new)
            if how in ("增大","加大","扩大","放大","增加","加"):
                val = current + val
            elif how in ("缩小","减","减少"):
                val = current - val
            if key == "count":
                require(val.is_integer() and 2 <= val <= 64, "数量应为 2 至 64 的整数")
                val = int(val)
            fields[key] = val
        if req["relative"] and any(k in fields and req[k] != fields[k] for k in ("pcd", "count")) and "angle" not in fields:
            fields["angle"] = item["phase"]
    revised = request_for(item)
    before = dict(req, angle=item["phase"]) if req["relative"] else req
    changed = {k for k in fields if before[k] != revised[k]}
    if not changed:
        return ""
    item["request"] = revised
    def display(v):
        return "(" + ",".join(f"{x:g}" for x in v) + ")" if isinstance(v, list) else f"{v:g}"
    titles = dict(chamfer="倒角C", width="直径" if req["kind"] in (1, 2) else "宽", count="数量", pcd="PCD", angle="起角", length="长",
                  local="位置", depth="高度" if req["kind"] in (2,3) else "深度", delta="步距")
    if req["kind"] == 8:
        titles.update(width="外径",length="内径")
    if req["kind"] == 9:
        titles["width"] = "半径"
    if req["kind"] == 10:
        titles.update(width="通孔径",length="沉孔径",depth="沉孔深")
    return (item["name"] or "追加项") + " " + "、".join(
        titles[k]+display(before[k] if before[k] is not None else [0,0])+"→"+display(revised[k])
        for k in sorted(changed))


def _base_edit(seed, text, items):
    import reanchor86
    if seed.kind == "parametric":
        import drive83
        from language83_drive import rewrite
        argv = rewrite(seed.src, text)[1:]
        plan = drive83.plan(drive83.parser().parse_args(argv))
        if plan["action"] == "unchanged":
            return "", None
        def change(dest):
            drive83.main([*argv, "--execute", "--out", str(dest)])
        updated = reanchor86.disk(items,plan["previous"],plan["values"],request_for)
        return text + (f"，更新 {updated} 处圆心基准" if updated else ""), change
    require(seed.kind == "design", "外来件按名称或序号改追加项。改原孔可用 --on 另开分支，不保留追加链")
    import design
    import model_job
    doc, state, gen, prev = design.load_previous(seed.src)
    new, before, spec, edits, linked = design.revise(doc, text, prev, history=True)
    if not edits:
        return "", None
    model_job.plan([spec])
    label = ""
    if "端面孔" in doc.get("features",{}):
        from flange_circle96 import short
        label = short(new,spec,edits,before)
    if not label:
        label = "、".join(f"{design.cn.label(new,k)}{a:g}→{b:g}{design.cn.unit(new,k)}" for k,(a,b) in edits.items())

    def change(dest):
        model_job.build([spec], dest, True, quiet=True, step="none")
        h = digest(dest / "pack" / (spec["name"] + ".Z3PRT"))
        require(h != seed.stamp, "原生基版未更新")
        write_json(dest / "design.json", new)
        write_json(dest / "design_state.json", dict(format=1, generation=gen+1,
                   method="关联重建", changes=edits, linked=linked, parent_sha256=seed.stamp,
                   sha256=h, design_sha256=design.fingerprint(new)))
    updated = reanchor86.design(items,before,spec,request_for,doc)
    return label + (f"，更新 {updated} 处圆边基准" if updated else ""), change


@contextlib.contextmanager
def _controller(out, count):
    import native
    if native._session is not None or count == 1:
        yield
        return
    from session_bridge import Session
    controller = Session()
    try:
        controller.begin(out)
        with native.foreground(controller):
            yield
        controller.finish()
    finally:
        controller.close()


def _change(items, item, words):
    note = change_item(item, words)
    nxt = items.index(item) + 1
    if (item["request"]["kind"] == 1 and item["request"]["chamfer"]
            and nxt < len(items) and items[nxt]["request"]["kind"] == 6
            and items[nxt]["request"].get("prior")):
        raise ValueError("后续已有单独的孔口倒角工序，请修改那一项")
    return note


def _combine(items, following):
    """Only independent dimensions can be changed before the new supports are measured."""
    notes = {}
    for phrase in following:
        target, words = _member(items, phrase.strip().rstrip("。"), named_only=True)
        name = target["name"]
        require(name not in notes, "同一特征的改值请写在一句内")
        before = target["request"]
        note = _change(items, target, words)
        changed = {k for k in before if before[k] != target["request"][k]}
        require(note and changed <= {"width", "length", "depth", "chamfer"},
                f"{name} 只支持合并独立尺寸变更，位置、数量和角度请逐轮改")
        notes[name] = note
    return "，".join(notes.values())


def revise(root, text, options, *, following=()):
    job = Bundle(root)
    job.inspect()
    root = job.root
    require(job.append_chain, "缺少可重放的追加关系")
    seed, record = job.append_chain
    items = deepcopy(record["items"])
    item, words = _member(items, text)
    if following:
        require(item is None and seed.kind in ("design", "parametric"),
                "仅建末版时，第一句请修改原设计，后续按名称改追加特征")
    if item:
        note, change = _change(items, item, words), None
    else:
        if re.match(r"^(?:这个|这批|所有)?孔(?:径|直径)?(?:再)?(?:改|加|减|放大|扩大|缩小|设为)", words):
            targets = [x["name"] or f"第{i}项" for i, x in enumerate(items, 1)
                       if x["request"]["kind"] in (1, 10)]
            if len(targets) > 1:
                raise ValueError("请指定孔组，可选" + "、".join(targets[:5]) +
                                 "。把名称放在尺寸要求前")
        note, change = _base_edit(seed, text, items)
    if following:
        require(change, "原设计未变，请直接按名称改追加特征")
        note = "仅建末版，" + note + "，" + _combine(items, following)
    if not note:
        print("尺寸与当前设计相同，未启动中望。")
        return 0
    leaf = _record(root, "append85.json")["file"]
    prefix = _checkpoint(root, record, leaf) if not change and item is items[-1] else None
    skipped = len(items) - 1 if prefix else 0
    line = note + (f"，复用前{skipped}项，重放末项" if skipped
                   else f"，重新定位并重放 {len(items)} 项追加")
    if "--execute" not in options:
        print("预览 " + line + "，执行时核对实测几何")
        return 0
    requested = Path(options[options.index("--out")+1])
    dest = requested.absolute()
    require(not os.path.lexists(dest) and dest.resolve() == dest and dest.name.casefold() != "pack"
            and not dest.is_relative_to(root), "请选择原作业外的普通新目录")
    _build_chain(dest,items,options,change,seed=seed,revision=record["revision"],
                 prefix=prefix,skipped=skipped)
    print(f"{job.name} {line}，已重开 | {requested/'pack'}")
    return 0


def _build_chain(dest, items, options, change, *, seed=None, revision=0, prefix=None, skipped=0):
    """Shared execution path for checked replays and new final-only designs."""
    import append85
    hist = dest / "_replay"
    count = len(items) - skipped + int(bool(change))
    import native
    native.resolve_tools()
    with _controller(dest, count), contextlib.redirect_stdout(io.StringIO()):
        dest.mkdir(parents=True)
        hist.mkdir()
        if change:
            change(hist / "b")
            seed = Seed(hist / "b")
        path = prefix or seed.src
        ctx = seed, dict(format=1, revision=revision, seed=seed.info, items=items[:skipped])
        for num, step in enumerate(items[skipped:], skipped+1):
            final = num == len(items)
            out = dest if final else hist / str(num)
            args = SimpleNamespace(part=path, say=step["say"], name=step["name"],
                                   out=out, step=final and "--step" in options, execute=True)
            try:
                append85.run(args, step["request"], replay=(ctx, step, final))
            except (ValueError, RuntimeError) as exc:
                raise ValueError(f"追加第{num}项 {step['name'] or ''} 未完成。{exc}") from exc
            path = out
    final_job = Bundle(dest)
    final_job.inspect()
