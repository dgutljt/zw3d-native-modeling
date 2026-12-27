"""Explicit edits of the two ends of a meridian edge. Keep all other coordinates."""
from decimal import Decimal
import math
import re

from assembly import require
from plain_cn import _NUM


_ID = r"[1-9][0-9]{0,2}"
_SIDE = re.compile(rf"(?:回转)?剖面(?:边({_ID})|第({_ID})条?边)的?"
                   rf"(外径|内径|直径|轴向位置|Z|半径|R)"
                   rf"(?:从([+-]?{_NUM}))?(改为|改成|改到|设为|=|增加|加|减少|减)"
                   rf"([ØΦφD]?)([+-]?{_NUM})(?:mm|毫米)?")


def orientation(rows):
    """Signed double area of the Z/R loop, including the circular segments."""
    from profile87_outline import loop
    terms=[]
    for edge in loop(rows):
        terms.append((edge.a.conjugate()*edge.b).imag)
        if edge.center is not None:
            terms.append(edge.sign*edge.r**2*(edge.span-math.sin(edge.span)))
    return math.copysign(1, math.fsum(terms))


def kind(rows,i,sign):
    require(1<=i<=len(rows),f"剖面只有 {len(rows)} 条边")
    a,b=rows[i-1],rows[i%len(rows)]
    if len(a)==4:
        return "圆弧"
    if a[0]==b[0]:
        return "端面"
    if a[1]!=b[1]:
        return "锥面"
    if a[1]==0:
        return "轴线"
    return "外径" if sign*(b[0]-a[0])<0 else "内径"


def expand(text,rows,expected):
    m=_SIDE.fullmatch(text)
    if not m:
        return None
    first,second,field,old,op,symbol,raw=m.groups()
    i=int(first or second)
    label=kind(rows,i,orientation(rows))
    axial=field in ("Z","轴向位置")
    diameter=field in ("外径","内径","直径")
    require(not symbol or diameter, "直径符号仅适用于圆柱直径")
    require((label=="端面" if axial else label in ("外径","内径")),
            f"剖面边{i}为{label}，仅直端面可改 Z，圆柱段可改直径或半径。其他形状请按点改")
    require(field not in ("外径","内径") or field==label, f"剖面边{i}为{label}，请核对目标")
    multiplier=2 if diameter else 1
    start=Decimal(str(rows[i-1][int(not axial)]))*multiplier
    if old is not None:
        require(Decimal(old)==start,f"剖面边{i}的原值与给定值不符")
    value=Decimal(raw)
    if op in ("增加","加","减少","减"):
        require(value>0, "请给出正的变化量")
        value=start+(-value if "减" in op else value)
    require(axial or value>0, "圆柱直径须大于零")
    position=format(value/multiplier,"f")
    expected[i]=label
    coordinate="Z" if axial else "半径"
    return [f"剖面顶点{j}{coordinate}改为{position}" for j in (i,i%len(rows)+1)]


def confirm(before,after,expected):
    a=before["operations"][0]["points"]
    b=after["operations"][0]["points"]
    sign=orientation(b)
    for i,old in expected.items():
        axis=int(old=="端面")
        previous=a[i%len(a)][axis]-a[i-1][axis]
        current=b[i%len(b)][axis]-b[i-1][axis]
        require(kind(b,i,sign)==old and previous*current>0,
                f"改动会改变剖面边{i}的类型或方向。请按顶点明确调整")


def short_changes(edits):
    grouped={}
    for key,(old,new) in edits.items():
        m=re.fullmatch(r"turn([VA])([0-9]+)([ZR])",key)
        if not m:
            return None
        grouped.setdefault((m[1],m[3],old,new),[]).append(m[2])
    if len(grouped)==len(edits):
        return None
    items=[]
    for (kind,axis,old,new),indices in grouped.items():
        label="顶点" if kind=="V" else "经点"
        items.append(f"{label}{'/'.join(indices)} {axis}{old:.12g}→{new:.12g}")
    return "、".join(items)+" mm"


def describe(rows,focus):
    m=re.fullmatch(rf"(?:回转)?剖面边({_ID})?",focus)
    if not m:
        return None
    sign=orientation(rows)
    indices=[int(m[1])] if m[1] else range(1,min(6,len(rows))+1)
    details=[]
    for i in indices:
        label=kind(rows,i,sign)
        a,b=rows[i-1],rows[i%len(rows)]
        if label in ("外径","内径"):
            text=f"{label}Ø{2*a[1]:.12g} Z{a[0]:.12g}～{b[0]:.12g}"
        elif label=="端面":
            text=f"端面Z{a[0]:.12g} R{a[1]:.12g}～{b[1]:.12g}"
        elif label=="圆弧":
            text=f"圆弧经({a[2]:.12g},{a[3]:.12g})"
        else:
            text=f"{label} Z{a[0]:.12g}～{b[0]:.12g}"
        details.append(f"边{i} "+text)
    return "，".join(details)+(f" …共 {len(rows)} 条，按号查" if not m[1] and len(rows)>6 else "")
