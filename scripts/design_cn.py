"""Resolve short multi-clause edits against one explicit design. No fuzzy writes."""
import re
from decimal import Decimal
from assembly import require
from plain_cn import _mm, _NUM, _UNIT, _CN
from quick_lookup import resolve_key
import lathe93


def clauses(text):
    require(isinstance(text,str) and 0<len(text)<=512 and
            not re.search(r"[\n\r]|--|不要|取消|如果|能否|是否|大约|左右|或者|试试|可能",text),
            "请明确要修改的尺寸和目标")
    line=re.sub(r"\s+","",text.translate(_CN)).rstrip("。！!")
    parts=re.split(r"[,;。]|(?:并且|同时|然后)",line)
    require(1<=len(parts)<=16 and all(parts),"请给出 1 至 16 项明确要求")
    return parts


def unit(doc,key):
    if key=="webCount" and doc["labels"].get("筋数")==key:return "根"
    if any(r["count"]==key for r in doc.get("rings",[])):return "个"
    return "°" if key.endswith("_deg") else "mm"


def label(doc,key):
    return next((n for n,k in doc["labels"].items() if k==key),key)


def _value(token,u):
    if u=="coordinate":
        require(re.fullmatch(rf"[+-]?{_NUM}(?:毫米|mm)?",token), "局部坐标请使用毫米")
        return Decimal(token.removesuffix("mm").removesuffix("毫米"))
    if u=="根":
        require(re.fullmatch(r"\d{1,2}根?",token),"筋数须为整数")
        return Decimal(token.rstrip("根"))
    if u=="个":
        require(re.fullmatch(r"\d{1,3}(?:个|孔)?",token),"孔数必须是整数")
        return Decimal(token.rstrip("个孔"))
    if u=="°":
        require(re.fullmatch(rf"[+-]?{_NUM}[°度]?",token),"角度须以度给出")
        return Decimal(token.rstrip("°度"))
    return Decimal(_mm(token))


def _key(doc,name,previous):
    if not name:
        require(len(previous)==1,"请指明本次要继续修改的参数")
        return next(iter(previous))
    names=doc["labels"]
    if name not in names:
        if name+"直径" in names:name+="直径"
        elif name+"厚度" in names:name+="厚度"
        elif (names.get("圆盘直径")=="disk" and names.get("盘厚")=="t"
              and name not in doc["parameters"]):
            # Preserve explicitly bound names and restrict shorthand to compact disks.
            aliases = {"外径":"圆盘直径","厚":"盘厚","厚度":"盘厚","中心孔径":"中心孔直径",
                       "分度圆":"孔圈直径","分度圆直径":"孔圈直径"}
            if aliases.get(name) in names:
                name = aliases[name]
    return resolve_key(doc["parameters"],name,names)


def parse(doc,text,previous=()):
    params=doc["parameters"]
    changes,guards={},{}
    word=rf"[+-]?{_NUM}(?:{_UNIT}|[°度个孔根])?"
    profile = doc["labels"].get("轮廓厚度")=="profileT"
    lathe = lathe93.active(doc)
    movable = profile or (lathe and "bore1" in params)
    if movable:
        import profile_edit88
    if profile:
        text=profile_edit88.prepare(text)
    parts=clauses(text)
    for part in parts:
        s=re.sub(r"^(?:请)?(?:帮我)?(?:继续)?(?:再把|把|将)?","",part)
        for name in sorted([doc["model"]["name"],*doc.get("aliases",[])],key=len,reverse=True):
            if lathe and s.startswith(("剖面顶点","剖面经点")):
                break
            if s.startswith(name) and s not in doc["labels"]:
                s=s[len(name):].removeprefix("的")
                break
        if profile and s.startswith(("窗","腔","开窗","凹腔")):
            from shift91 import record
            if record(doc,s,changes):
                continue
        if movable and profile_edit88.move(doc,s,changes):
            continue
        if "webCount" in params or "mountL" in params or doc["labels"].get("倾角") == "tilt_deg":
            from bracket85 import edit
            s=edit(s,doc["labels"])
        keep=re.fullmatch(rf"保持(.+?)(?:为|在|=)?({word})(?:不变)?",s)
        if keep:
            key=_key(doc,keep[1],())
            require(Decimal(str(params[key]))==_value(keep[2],"coordinate" if lathe else unit(doc,key)),
                    label(doc,key)+" 的当前值与保持要求不符")
            guards[keep[1]]=False
            continue
        # Edge targets must already be present in the design. Do not infer their extent.
        edge=re.fullmatch(rf"(.+?)(?:倒角|倒圆角|倒)([RrCc])({_NUM}(?:mm|毫米)?)",s)
        if edge:
            target=edge[1]+("圆角" if edge[2].lower()=="r" else "倒角")
            if target not in doc["labels"] and edge[1].endswith(("四个外角","四个竖边")):
                short=edge[1][:-4]+target[-2:]
                key=doc["labels"].get(short)
                matched=[op for op in doc["model"]["operations"] if
                         op.get("kind")=="edge_fillet" and op.get("size")=="="+str(key)
                         and op.get("select",{}).get("count")==4]
                if len(matched)==1 and edge[2].lower()=="r":target=short
            require(target in doc["labels"],"未定义此边组 "+target)
            s=target+"改到"+edge[3]
        guard=re.fullmatch(r"(?:保持)?(.+?)(跟着调整|跟随|随动|不变|别动|保持不变|不动|保持原样)",s)
        if guard:
            name=guard[1]
            if profile and (item:=re.fullmatch(r"(开窗|凹腔|窗|腔)([1-9][0-9]?)(?:整体)?",name)):
                name=item[1][-1]+item[2]
            require(name not in guards,"关联要求重复 "+name)
            guards[name]=guard[2] in ("跟着调整","跟随","随动")
            continue
        s=re.sub(r"(?<![一二三四五六七八九十])([一二三四五六七八九十])(?=孔|个孔)",lambda m:str("零一二三四五六七八九十".index(m[1])),s)
        count=re.fullmatch(r"(.*?)(\d+)个?(?:通孔|孔)(?:改为|改成|改到|改)(\d+)个?孔?",s)
        if count:
            ringname=count[1] or ""
            matches=[r["count"] for r in doc.get("rings",[]) if params[r["count"]]==int(count[2])
                     and ringname in ("",r["name"],r["name"]+"的")]
            require(len(matches)==1,"原孔数不符或孔组不唯一，请明确孔组名")
            key=matches[0]
            new=Decimal(count[3])
        else:
            match=re.fullmatch(rf"(.*?)(?:从({word}))?(?:再)?(改为|修改为|改到|改成|改至|设为|调到|调整为|调至|扩大到|增至|加厚到|减薄到|改|=|增大|加大|加厚|增加|加|减少|减小|减薄|缩小|减)([ØφΦRrCc]?)({word})",s)
            require(match,"未识别的要求，请用设计参数名与数值说明 "+s[:48])
            name,old,verb,mark,target=match.groups()
            require(name or len(parts)==1,"多项修改请逐项写明参数")
            if lathe and not name and len(previous)==1 and next(iter(previous)).endswith("R"):
                raise ValueError("请注明点号及半径或外径，避免误用上轮的径向尺寸")
            key=_key(doc,name,previous)
            require(not profile or not key.startswith("loopShift"),
                    "窗腔整体平移请给明确的相对方向与距离，例如 窗1右移5")
            u=unit(doc,key)
            if mark:
                ok=("圆角","半径") if mark.lower()=="r" else ("倒角",) if mark.lower()=="c" else ("直径","孔径")
                require(u=="mm" and label(doc,key).endswith(ok),"尺寸符号与目标类型不符")
            if lathe or profile and profile_edit88.coordinate(key):
                u="coordinate"
            if old is not None:
                require(_value(old,u)==Decimal(str(params[key])),label(doc,key)+" 的原值不符")
            new=_value(target,u)
            if verb in ("增大","加大","加厚","增加","加","减少","减小","减薄","缩小","减"):
                require(new>0,"增减量须为正")
                new=Decimal(str(params[key]))+(-new if verb.startswith(("减","缩")) else new)
            if verb in ("加厚","减薄","加厚到","减薄到"):
                require("厚" in label(doc,key),"加厚或减薄仅用于厚度参数")
        u=unit(doc,key)
        require(key not in changes,"同一参数重复指定 "+label(doc,key))
        coordinate=lathe or profile and profile_edit88.coordinate(key)
        require(new==round(new,6 if coordinate else 3) and (-100000<=new<=100000 if coordinate else
                -360<=new<=360 if u=="°" else
                2<=new<=32 if u=="根" else 3<=new<=160 if u=="个" else 0<new<=100000),"目标值或单位不合适 "+label(doc,key))
        changes[key]=int(new) if u in ("根","个") else float(new)
    require(changes,"请指定一项修改")
    return changes,guards
