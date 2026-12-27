"""按原生面、孔、轴、边选取单件，在隔离副本中继续改型。"""
import argparse
from collections import Counter
from pathlib import Path
import re
import sys
import unicodedata

from assembly import require
import select84_match as matcher
from select84_geometry import EDGES, EPS, reacquire, same_axis


MOVE = re.compile(rf"(向外|向内|外|内|沿?[+-][XYZ])(?:移动|平移|移)({matcher.NUM})$")
RESIZE = re.compile(rf"(扩大到|扩大至|缩小到|缩小至|改为|改成|改到|改至|改|调至|增加|增大|扩大|加大|"
                    rf"减小|缩小|减少|加|减|->|→)(?:直径|D|Ø|Φ|⌀)?({matcher.NUM})$")
REF = re.compile(r"(?:上次|上轮|刚才|之前)?(?:选中|选定|修改|改过)?(?:的)?"
                 r"(它们|它|这个|这些|这组|该组|该|这|同一组|原来)(孔组|孔|内孔|外圆|轴段|端面|平面|面|边|目标)?")
LABEL = {"hole":"孔","shaft":"外圆","plane":"面","axis":"轴线","line":"直边","circle":"圆边",
         "cone":"锥面","edge":"边","cylinder":"圆柱","other":"曲面"}
MAX_TARGETS = 128


def names_at(path):
    """Cheap parsing hint only. Actual selection rechecks the part and scan."""
    from edit_plan import _read
    root = Path(path)
    if root.name.casefold()=="pack":
        root = root.parent
    receipt = root/"select84.json"
    if not receipt.is_file() or receipt.stat().st_size==0:
        return ()
    require(not receipt.is_symlink() and receipt.stat().st_size<=32_000_000, "选择记录异常")
    return tuple(_read(receipt)[0].get("names",{}))


def selection_name(text):
    name = unicodedata.normalize("NFKC",text).upper()
    require(re.fullmatch(r"[A-Z\u4e00-\u9fff][A-Z0-9_\u4e00-\u9fff]{0,23}",name)
            and not re.search(r"MM|毫米|^请|^将|^把|再$|直径$|^候选|^第[0-9]",name)
            and not _prior(name) and not MOVE.search(name) and not RESIZE.search(name)
            and name not in ("概览","几何","结构","查结构","几何概览"),
            "请选择简短中文或英文名称，勿使用方向、尺寸、指代或控制字符")
    # Keep role names usable, without shadowing explicit geometric conditions.
    if name not in ("安装孔","螺栓孔","座孔","轴孔","定位孔","工艺孔","连接孔","排气孔","油孔","销孔"):
        try:
            matcher.parse(name)
        except ValueError:
            pass
        else:
            raise ValueError("名称与几何条件重复，请换一个更具体的名称")
    return name


def _prior(part,names=()):
    if part in names:
        return dict(named=part,all=True)
    cand = re.fullmatch(r"(?:选|选择|选中)?(?:候选(?:项)?(?:第)?|第)([123])(?:项|个)?",part)
    if cand:
        return dict(candidate=int(cand[1]))
    ref = REF.fullmatch(part)
    if ref or part in ("上次选中","上轮选中","上轮选择","上次的孔","上一组孔"):
        return dict(previous=True,label=ref[2] if ref else ("孔" if part.endswith("孔") else ""),
                    single=bool(ref and ref[1] in ("它","这个","该","这") and ref[2]!="孔组"))


def parse(text,names=()):
    require(isinstance(text,str) and 0 < len(text) <= 1024, "请给出目标几何和改动量")
    text = unicodedata.normalize("NFKC",text).upper().replace("−","-")
    text = re.sub(r"[ \t]|毫米|MM","",text).strip("。? \n")
    if text in ("概览","几何","结构","查结构","几何概览"):
        return []
    requests = []
    # Commas within coordinate tuples or coordinate lists remain part of a selector.
    text = re.sub(r"(?<=[0-9.]),(?=[XYZ](?:=|为))",lambda m:
                  "," if re.search(rf"[XYZ](?:=|为){matcher.SIGNED}$",text[:m.start()]) else ";",text)
    for part in re.split(r"[;、\n]|,(?![^()]*\))(?![XYZ](?:=|为))",text):
        part = re.sub(r"^(?:请|把|将)+","",part)
        action = MOVE.search(part) or RESIZE.search(part)
        verb, value = "", None
        if action:
            verb, amount = action.groups()
            value = matcher._positive(amount)
            part = part[:action.start()].removesuffix("再")
            if action.re is RESIZE:
                part = re.sub(r"(?<=孔)的?直径$|(?<=圆)的?直径$","",part)
        query = _prior(part,names) if part or not action else dict(previous=True)
        if query is None:
            rel = re.fullmatch(r"(?:与|和|跟|在)?(.+?)(同轴|相邻|相接|邻接|上)的?(.+)",part)
            prior = _prior(rel[1],names) if rel else None
            query = matcher.parse(rel[3] if prior else part)
            if prior:
                require("ref" not in query,"本轮请只引用一个相邻或同轴基准")
                query.update(prior=prior,relation="coaxial" if rel[2]=="同轴" else "adjacent")
            require(not action or query["kind"] in ("hole","shaft","plane","cylinder"),
                    "边、轴线和锥面支持定位，请指定完整孔壁、轴段或平面来改型")
            if action:
                require((action.re is MOVE) == (query["kind"]=="plane"), "平面给出移动方向和距离，孔或外圆给出直径")
        requests.append(dict(query=query, verb=verb, value=value))
    require(1<=len(requests)<=8, "每轮最多八组几何要求")
    require(len(requests)==1 or all(r["verb"] for r in requests), "一轮可查一个目标或编辑多个明确的目标")
    return requests


def _targets(q, geo, state):
    items = geo["items"]
    if "candidate" in q or "previous" in q or "named" in q:
        require(state, "请传入含 select84.json 的上轮作业目录")
        if "named" in q:
            anchors = state.get("names",{}).get(q["named"])
            require(anchors, "名称未找到或已失效，请重新指定几何条件")
        elif "candidate" in q:
            choices, i = state["candidates"], q["candidate"]
            require(1 <= i <= len(choices), "上轮没有这个候选编号")
            anchors = [choices[i-1]]
        else:
            anchors = state["selected"]
            require(anchors, "上轮尚未选定，请给出候选编号或明确几何条件")
            label = q.get("label")
            if label and label != "目标":
                kinds = {"孔组":("hole",),"孔":("hole",),"内孔":("hole",),"轴段":("shaft",),
                         "外圆":("shaft",),"端面":("plane",),"平面":("plane",),"面":("plane",),"边":EDGES}
                anchors = [a for a in anchors if a["kind"] in kinds[label]]
                require(anchors, "上轮选定对象不含此类几何")
            require(not q.get("single") or len(anchors)==1, "上轮选中了多个目标，请指定其中一处或明确说“这些孔”")
        require(len(anchors) <= 4096, "请缩小上轮选择范围")
        if any(a["kind"]=="axis" for a in anchors):
            items = matcher.match({"kind":"axis"},items,geo["box"])
        return [reacquire(a,items) for a in anchors]
    require(not (geo.get("skipped") and (q["kind"] in EDGES or q.get("relation")=="adjacent")),
            "边或邻接数据不完整，请按位置或直径重新选择")
    prior = _targets(q["prior"],geo,state) if "prior" in q else None
    return matcher.match(q,items,geo["box"],prior=prior)


def _operation(a, req, by_id):
    k, kind, p = a["axis"], a["kind"], a["p"]
    verb, v = req["verb"], req["value"]
    require(k >= 0, "斜向几何仅支持查询")
    move = verb in ("外","内","向外","向内") or verb.endswith(("X","Y","Z"))
    require((kind=="plane") == move, "请核对所选对象与改动方式")
    bevel = False
    if move:
        sign = a["sign"]
        require(sign in (-1,1), "平面法向不明确")
        if verb.endswith(("X","Y","Z")):
            require(verb[-1]=="XYZ"[k], "移动方向须与平面垂直")
            delta = 1 if "+" in verb else -1
        else:
            delta = sign*(1 if verb.endswith("外") else -1)
        old, new, side = p[k], p[k]+v*delta, 0
        bevel = any(by_id.get(i,{}).get("kind")=="cone" for i in a["adj"])
    else:
        require(kind in ("hole","shaft") and a["complete"] and len(a["ids"]) in (1,2),
                "仅能改完整的轴向孔壁或外圆，每段最多两片")
        side = 1 if kind=="hole" else 2
        old = a["d"]
        if verb in ("加","增加","增大","扩大","加大"):
            new = old+v
        elif verb in ("减","减小","缩小","减少"):
            new = old-v
        else:
            new = v
            require(not (verb.startswith("扩大") and new<=old or verb.startswith("缩小") and new>=old),
                    "给出的目标与改径方向相反")
    require(abs(new)<=1.e6 and abs(new-old)>.0002 and (move or new>.0002), "目标变化过小或超出尺寸范围")
    return dict(kind=1 if move else 2,axis=k,side=side,point=None if move else p,
                before=old,to=new,bevel=bevel)


def _candidates(rows):
    """Show distinct sizes/axes first, with actual anchor points, never auto-pick."""
    groups = {}
    for a in sorted(rows,key=lambda x:(x["kind"],x["axis"],round(x["d"],4),x["p"])):
        groups.setdefault((a["kind"],a["axis"],round(a["d"],4),a["sign"]),[]).append(a)
    return [group[i] for i in range(3) for group in groups.values() if i<len(group)][:3]


def _check_steps(targets,items):
    changes = {tuple(a["ids"]):op["to"] for a,op in targets if op["kind"]==2}
    for a,op in targets:
        if op["kind"]!=2:
            continue
        k = a["axis"]
        for b in items:
            if (a is b or b["kind"] not in ("hole","shaft") or not b["complete"]
                    or not same_axis(a,b)):
                continue
            gap = max(a["box"][k],b["box"][k])-min(a["box"][k+3],b["box"][k+3])
            if gap>EPS or (a["kind"]!=b["kind"] and gap>=-EPS):
                continue
            old = a["d"]-b["d"]
            new = op["to"]-changes.get(tuple(b["ids"]),b["d"])
            if a["kind"]==b["kind"]=="hole" and old>EPS and abs(gap)<=EPS:
                # Keep the annular floor of a stepped bore on a direct face offset.
                op["offset"]=True
            if abs(old)>EPS:
                require(old*new>0 and abs(new)>.0002, "目标直径会跨越相接的台阶或消除壁厚，请核对尺寸")


def resolve(requests, geo, state=None):
    result = dict(status="overview",selected=[],candidates=[],total=0,operations=[])
    if not requests:
        return result
    by_id = {i:a for a in geo["items"] if a["kind"] not in EDGES for i in a["ids"]}
    targets, used = [], set()
    for req in requests:
        q = req["query"]
        rows = _targets(q,geo,state)
        if (not rows or len(rows) != q.get("count",len(rows))
                or len(rows)>1 and not (q.get("all") or q.get("previous"))):
            result.update(status="ambiguous" if rows else "missing",total=len(rows),
                          candidates=_candidates(rows))
            return result
        if not req["verb"]:
            result.update(status="selected",selected=rows,total=len(rows))
            return result
        require(len(rows)+len(targets)<=MAX_TARGETS, "每轮最多128处，请缩小目标范围")
        require(len({a["kind"] for a in rows})==1, "请分开指定孔、轴或平面的改动")
        for a in rows:
            require(not used.intersection(a["ids"]), "不同条件选中了同一目标，请合并改动")
            used.update(a["ids"])
            targets.append((a,_operation(a,req,by_id)))
    # Resolve diameters before changing terminal planes, which can extend walls.
    _check_steps(targets,geo["items"])
    targets.sort(key=lambda pair:pair[1]["kind"]==1)
    result.update(status="selected",total=len(targets),selected=[a for a,o in targets],
                  operations=[o for a,o in targets])
    return result


def describe(a):
    axis, kind = a["axis"], a["kind"]
    direction = (("+" if a["sign"]>0 else "-") if a["sign"] else "") + ("XYZ"[axis] if axis>=0 else "斜")
    size = f'Ø{a["d"]:.7g}' if a["d"] else ""
    p = ",".join(f"{round(x,5):.9g}" if abs(x)>=.000005 else "0" for x in a["p"])
    detail = ""
    if kind=="circle" and axis>=0:
        offset = [(lo+hi)/2-c for lo,hi,c in zip(a["box"],a["box"][3:],a["p"])]
        detail = "".join(("+" if x>0 else "-")+"XYZ"[i] for i,x in enumerate(offset) if abs(x)>EPS)
    return f"{direction}{LABEL[kind]}{size}@({p}){detail}"


def summary(plan,geo):
    n, status = plan["total"], plan["status"]
    if status == "overview":
        counts = Counter(a["kind"] for a in geo["items"] if a["kind"] in ("plane",*EDGES)
                         or a["kind"] in ("hole","shaft") and a["complete"])
        return "、".join(f"{LABEL[k]}{v}" for k,v in counts.items()) or "无可识别的平面、整圆柱或边"
    if status == "missing":
        return "无匹配，未改动"
    if status == "ambiguous":
        names = "；".join(f"候选{i} {describe(a)}" for i,a in enumerate(plan["candidates"],1))
        return f"实测{n}处，需明确选择。{names}。未改动"
    if plan.get("operations"):
        changes = Counter(("XYZ"[o["axis"]],("面","孔","外圆")[o["side"]],
                           round(o["before"],6),round(o["to"],6)) for o in plan["operations"])
        details = [f"{count}×{axis}{kind}{a:g}→{b:g}" for (axis,kind,a,b),count in changes.items()]
        return "、".join(details[:3])+(f" 等{n}处" if len(details)>3 else "")+" mm"
    if n == 1:
        return "选中 "+describe(plan["selected"][0])
    groups = Counter((a["kind"],round(a["d"],5)) for a in plan["selected"])
    details = [f"{c}×{LABEL[k]}"+(f"Ø{d:g}" if d else "") for (k,d),c in groups.most_common(4)]
    return f"选中{n}处 "+"、".join(details)+(" 等" if len(groups)>4 else "")


def main(argv=None):
    p = argparse.ArgumentParser(prog="quick.py --select",description=__doc__,allow_abbrev=False)
    p.add_argument("part",type=Path,help="独立 Z3PRT、单件 STEP 或上轮作业目录")
    p.add_argument("--say",help="例：所有D7孔改为7.2、候选2、这些孔再扩大0.2。省略时查概览")
    p.add_argument("--name",help="为本轮明确选定的几何命名，可在后续作业中按名称继续修改")
    p.add_argument("--out",type=Path)
    p.add_argument("--execute",action="store_true")
    p.add_argument("--step",action="store_true",help="编辑成功后另导出 STEP")
    argv = list(sys.argv[1:] if argv is None else argv)
    for i in range(len(argv)-2,-1,-1):
        if argv[i]=="--say" and re.match(r"-[XYZxyz]",argv[i+1]):
            argv[i:i+2] = ["--say="+argv[i+1]]
    args = p.parse_args(argv)
    if args.say is None:
        args.say = "上次选中" if args.name is not None else "概览"
    from select84_io import run
    return run(args)


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError,RuntimeError,OSError,KeyError,TypeError,AttributeError) as exc:
        sys.exit("未完成。"+str(exc)[:280])
