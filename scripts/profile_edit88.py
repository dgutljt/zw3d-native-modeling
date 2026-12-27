"""Parameter bindings for planar feature positions and long-axis angles."""
import re
import unicodedata
from decimal import Decimal

from assembly import require
import point90

_NUM = r"(?:[0-9]{1,6}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})"
_TARGET = rf"(?:(?:通孔|孔|长圆槽|槽)[1-9][0-9]?|{point90.TARGET})"


def coordinate(key):
    return re.fullmatch(r"(?:bore|slot)[0-9]+[UV]|"+point90.KEY,key)


def position(part,key,name,x,y):
    """These are workplane coordinates, including zero and negative values."""
    for axis,value in zip("UV",(x,y)):
        var = key+axis
        require(var not in part.params and abs(value) <= 1e8, "局部坐标重复或超界")
        part.params[var] = float(value)
        part.labels[name+"中心"+axis] = var


def finish(part):
    # Put position variables after sizes to keep ordinary parameter queries short.
    for op in part.ops[1:]:
        if op["kind"] != "plane_holes":
            continue
        var = op["d"][1:]
        if len(op["centers"]) != 1:
            for suffix in ("直径","共径"):
                part.labels["孔组"+var[4:]+suffix]=var
            continue
        require(re.fullmatch(r"bore[0-9]+",var), "孔不具备独立定位基准")
        x,y = op["centers"][0]
        position(part,var,"通孔"+var[4:],x,y)
        for axis in "UV":
            part.labels["孔"+var[4:]+"中心"+axis]=var+axis
        op["centers"] = [["="+var+"U","="+var+"V"]]
    part.params.update({k:part.params.pop(k) for k in list(part.params)
                        if re.fullmatch(r"slot\d+(?:U|V|_deg)",k)})
    # Explicit guards can require every hole to remain at its old location.
    routes = [[i,"centers"] for i,op in enumerate(part.ops) if op["kind"]=="plane_holes"]
    if routes:
        part.doc["features"]["孔位"] = routes


def slot_transform(part,key,name,x,y,angle):
    """Rotate in the sketch alone. Normal and depth stay in the part frame."""
    position(part,key,name,x,y)
    var = key+"_deg"
    require(-360 <= angle <= 360,"槽角度应在 ±360° 内")
    part.params[var] = float(angle)
    part.labels[name+"角度"] = var
    c,s = key+"Cos",key+"Sin"
    part.formulas.update({c:f"round(cosd({var}),12)",s:f"round(sind({var}),12)"})
    def at(u,v):
        return [f"={key}U+({u})*{c}-({v})*{s}",f"={key}V+({u})*{s}+({v})*{c}"]
    return at


def prepare(text):
    """Protect a numeric pair from the comma-based clause splitter."""
    require(isinstance(text,str) and 0<len(text)<=512 and not re.search(r"\d[ \t]+\d",text),
            "请给出明确的局部坐标，数字中间不能有空格")
    text=unicodedata.normalize("NFKC",text).replace("−","-")
    return re.sub(rf"\(\s*([-+]?{_NUM})\s*,\s*([-+]?{_NUM})\s*\)",r"(\1:\2)",text)


def move(doc,s,changes):
    """A fully specified command edits either one pair or one signed component."""
    pair = re.fullmatch(rf"({_TARGET})(?:的)?(?:中心|位置|孔心|槽心)?(?:移动到|移到|移至|改到|改为|设为|放到)"
                        rf"\(([-+]?{_NUM}):([-+]?{_NUM})\)(?:mm|毫米)?",s)
    delta = re.fullmatch(rf"({_TARGET})(?:的)?(?:中心|位置)?(?:沿|向)?([+-]?[UuVv]|左|右|上|下)"
                         rf"(平移|移动|移|加|增加|减|减少)([-+]?{_NUM})(?:mm|毫米)?",s)
    turn = re.fullmatch(rf"((?:长圆)?槽[1-9][0-9]?)(?:方向|角度|长轴)?(?:转到|转至|转为|改为|设为)"
                        rf"([-+]?{_NUM})(?:°|度)",s)
    match=pair or delta or turn
    if not match:
        return False
    name = re.sub("^孔","通孔",match[1]).replace("长圆槽","槽")
    def record(suffix,value):
        label=name+suffix
        key=doc["labels"].get(label)
        require(key is not None, "找不到独立参数 "+label+"。请用本版新建的独立孔或长圆槽，孔组不能单移")
        require(key not in changes,"同一参数重复指定 "+label)
        limit=360 if suffix=="角度" else 100000
        # DXF arc samples may carry extra digits. Keep these on a relative move.
        precise = delta and re.fullmatch(point90.KEY,key)
        require(abs(value)<=limit and (precise or value==round(value,6)), label+" 超界或精度超过六位小数")
        changes[key]=float(value)
    if pair:
        record("中心U",Decimal(pair[2]))
        record("中心V",Decimal(pair[3]))
    elif turn:
        record("角度",Decimal(turn[2]))
    else:
        direction = delta[2].upper()
        step = Decimal(delta[4])
        if delta[3] in ("加","增加","减","减少"):
            require(step>0,"增减量请给正数")
        signed = direction[0] in "+-" or direction in "左右上下"
        if signed:
            require(step>0 and "减" not in s, "已有明确方向，位移请给正数")
        if direction in ("左","下","-U","-V") or "减" in delta[3]:
            step = -step
        suffix="中心"+("U" if direction in ("左","右") or direction.endswith("U") else "V")
        key=doc["labels"].get(name+suffix)
        require(key is not None,"此孔槽没有独立坐标 "+name+"，请指定本版新建的独立孔或槽")
        record(suffix,Decimal(str(doc["parameters"][key]))+step)
    return True


def summary(spec, generation, focus=None, params=None):
    """Read from resolved geometry so earlier profile designs can also be inspected."""
    import math
    focus = focus or ""
    focus = re.sub(r"^(?:开窗|窗口)","窗",focus).replace("凹腔","腔")
    lookup = re.fullmatch(r"(?:通)?(孔|槽|窗|腔)(?:组)?([1-9][0-9]?)?",focus)
    if focus not in ("","结构","全部","*","孔位","槽位","孔槽","孔组") and not lookup:
        return None
    which = lookup[1] if lookup else {"孔位":"孔","槽位":"槽","孔组":"孔"}.get(focus)
    item = int(lookup[2]) if lookup and lookup[2] else None
    base,*cuts=spec["operations"]
    def fmt(v):
        return f"{round(v,6):.9g}" if abs(v)>5e-7 else "0"
    def xy(u,v):
        return f"({fmt(u)},{fmt(v)})"
    groups = slots = 0
    inner = {"window":0,"pocket":0}
    rows=[]
    for op in cuts:
        tag = op.get("profile_cut")
        if tag in inner:
            from recess90 import describe
            inner[tag] += 1
            if (not which or which==("窗" if tag=="window" else "腔")) and (not item or inner[tag]==item):
                rows.append(describe(op,inner[tag],fmt))
            continue
        if op["kind"]=="plane_holes":
            groups+=1
            if which and which!="孔" or item and item!=groups:
                continue
            points=op["centers"]
            if len(points)==1:
                rows.append(f"孔{groups} Ø{fmt(op['d'])}{xy(*points[0])}")
                if params and f"hullR{groups}" in params:
                    rows[-1] += " 外R"+fmt(params[f"hullR{groups}"])
            else:
                detail=" ".join(xy(*p) for p in points[:5]) if item else ""
                if item and len(points)>5:detail+=" …"
                rows.append(f"孔组{groups}({len(points)}孔共径Ø{fmt(op['d'])})"+detail)
            if "counterbore" in op:
                cb = op["counterbore"]
                rows[-1] += f" 沉孔Ø{fmt(cb['d'])}深{fmt(cb['depth'])}"
        else:
            slots+=1
            if which and which!="槽" or item and item!=slots:
                continue
            a,b,c,d=(complex(*p[:2]) for p in op["points"])
            center=(a+c)/2
            width=abs(b-c)
            angle=(params or {}).get(f"slot{slots}_deg",math.degrees(math.atan2((b-a).imag,(b-a).real)))
            floor=sum((q-p)*n for p,q,n in zip(base["origin"],op["origin"],base["normal"]))
            extent="深"+fmt(base["length"]-floor) if floor>0 else "通"
            rows.append(f"槽{slots} {fmt(abs(a-b)+width)}×{fmt(width)} {fmt(angle)}°"
                        f"{xy(center.real,center.imag)}{extent}")
    if which:
        require(rows,"未找到 "+focus+"，孔组按组编号")
    total=len(rows)
    size=f"厚{fmt(base['length'])} " if not which else ""
    extra=f" …共{total}组，--focus 按号查" if total>5 else ""
    grid = not which and params and "grid1First" in params
    if not which and (grid or total>5 and (any(inner.values()) or any("counterbore" in op for op in cuts))):
        from grid89 import summary as grids
        from recess90 import counts
        count = sum(len(op.get("centers",())) for op in cuts)
        cb_count = sum(len(op["centers"]) for op in cuts if "counterbore" in op)
        cb_note = f"（含{cb_count}沉孔）" if cb_count else ""
        lead = f"{spec['name']} R{generation} {size}局部UV mm {count}孔{slots}槽{counts(cuts)}{cb_note}"
        if grid:
            return lead+"；"+grids(params)+"；按编号查实际尺寸"
        depths = [fmt(op["length"]-1) for op in cuts if op.get("profile_cut")=="pocket"]
        if depths:
            lead += "，腔深"+" / ".join(depths[:4])+("…" if len(depths)>4 else "")
        return lead+"；按编号查，如查"+("腔1" if depths else "窗1" if inner["window"] else "孔1")
    return f"{spec['name']} R{generation} {size}局部UV mm " + "、".join(rows[:5]) + extra
