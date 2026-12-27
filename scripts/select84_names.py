"""Job-local geometric names. Persist measured anchors, never SDK entity IDs."""
import math

from assembly import require
from select84 import MAX_TARGETS, selection_name
from select84_geometry import EDGES, reacquire
import select84_match as matcher


MAX_NAMES = 24
HOLE_ROLES = ("安装孔","螺栓孔","座孔","轴孔","定位孔","工艺孔","连接孔","排气孔","油孔","销孔")
FIELDS = ("kind","axis","sign","d","p","box")


def anchors(rows):
    return [{k:a[k] for k in FIELDS} for a in rows]


def validate(state,geo):
    names = state.get("names",{})
    require(isinstance(names,dict) and names==geo.get("names",{}) and len(names)<=MAX_NAMES
            and state.get("named")==geo.get("named"), "选择名称与测量记录不符")
    for key,group in names.items():
        require(selection_name(key)==key and isinstance(group,list)
                and len(group)<=MAX_TARGETS,"选择名称或数量异常")
        for a in group:
            require(isinstance(a,dict) and set(a)==set(FIELDS)
                    and a["kind"] in ("plane","hole","shaft","axis","cone","cylinder","other",*EDGES)
                    and a["axis"] in (-1,0,1,2) and a["sign"] in (-1,0,1)
                    and isinstance(a["p"],list) and len(a["p"])==3
                    and isinstance(a["box"],list) and len(a["box"])==6
                    and all(type(x) in (float,int) and math.isfinite(x) for x in [a["d"],*a["p"],*a["box"]]),
                    "几何名称的定位记录无效")
    if "named" in state:
        require(bool(state["selected"]) and names.get(state["named"])==anchors(state["selected"]),
                "命名对象与本轮选择不符")


def check_name(name,requests,state):
    require(len(requests)==1,"命名时请指定单个明确目标或一组几何")
    names=(state or {}).get("names",{})
    require(not names.get(name),"该名称已有选定目标，请直接按名称改型或另取名称")
    require(name in names or len(names)<MAX_NAMES,"每个作业最多保存24个名称")


def _find(group,geo):
    items=geo["items"]
    if group and group[0]["kind"]=="axis":
        items=matcher.match({"kind":"axis"},items,geo["box"])
    rows=[reacquire(a,items) for a in group]
    require(len(set(map(id,rows)))==len(rows),"多个定位指向同一几何")
    return rows


def carry(state,old,new,before,after,name):
    """Track overlaps across arbitrary edits. Expired roles must not become generic queries."""
    names=dict((state or {}).get("names",{}))
    lost=[]
    if new is not old and names:
        replacements={id(a):b for a,b in zip(before,after)}
        for key,group in names.items():
            if not group:
                continue
            try:
                renewed=[]
                for a in _find(group,old):
                    b=replacements.get(id(a))
                    renewed.append(b if b is not None else _find([a],new)[0])
                require(len(set(map(id,renewed)))==len(group),"几何合并")
                names[key]=anchors(renewed)
            except ValueError:
                names[key]=[]
                lost.append(key)
    bound=bool(name and after)
    if bound:
        require(len(after)<=MAX_TARGETS,"一次最多命名128处")
        if name in HOLE_ROLES:
            require(all(a["kind"]=="hole" for a in after),"孔的名称需要选中孔壁")
        names[name]=anchors(after)
    data={"names":names} if names else {}
    if bound:
        data["named"]=name
    note=("，已命名 "+name if bound else "")
    if lost:
        note+="，需重选 "+"、".join(lost[:3])
    return data,note


def brief(names):
    keys=[k for k,group in names.items() if group]
    title="、".join(keys[:4])+("等"+str(len(keys))+"组" if len(keys)>4 else "")
    return "，可用 "+title if title else ""
