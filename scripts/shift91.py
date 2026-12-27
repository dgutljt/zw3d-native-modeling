"""Explicit local translations of complete window and pocket contours."""
from copy import deepcopy
from decimal import Decimal
import re

from assembly import require
from point90 import _operation


_START = r"(开窗|凹腔|窗|腔)([1-9][0-9]?)(?:的)?(?:整体)?"
_MOVE = re.compile(_START + r"(?:沿|向)?([+-]?[UuVv]|左|右|上|下)(?:平移|移动|移)"
                   r"([+-]?(?:[0-9]{1,6}(?:\.[0-9]{1,6})?|\.[0-9]{1,6}))(?:mm|毫米)?")
_KEY = re.compile(r"loopShift([WP])([1-9][0-9]?)([UV])")


def record(doc, text, changes):
    """Record one cumulative axis value for history. The request itself is relative."""
    m = _MOVE.fullmatch(text)
    if not m:
        require(not re.match(_START+r"(?:中心|位置|平移|移到|移至|移动到|移动至|放到)",text),
                "整窗和整腔请给相对位移，如 窗1右移5 或 腔1整体沿-U移动1.5")
        return False
    direction = m[3].upper()
    distance = Decimal(m[4])
    require(0<abs(distance)<=100000 and (direction in ("U","V") or distance>0),
            "沿 U/V 的位移不能为零，已指定正负方向时请给正数")
    if direction in ("左","下","-U","-V"):
        distance = -distance
    axis = "U" if direction in ("左","右") or direction.endswith("U") else "V"
    role = "W" if m[1].endswith("窗") else "P"
    key = "loopShift"+role+m[2]+axis
    require(key not in changes,"同一窗腔的 "+axis+" 向位移请只给一次")
    total = Decimal(str(doc["parameters"].get(key,0)))+distance
    require(abs(total)<=100000,"窗腔累计位移超出范围")
    changes[key] = float(total)
    return True


def apply(doc, changes):
    """Move literals directly. Existing point drivers remain absolute UV coordinates."""
    new = deepcopy(doc)
    params,labels,ops = new["parameters"],new["labels"],new["model"]["operations"]
    moves = {}
    for key,value in changes.items():
        m = _KEY.fullmatch(key)
        if not m:
            continue
        name = ("窗" if m[1]=="W" else "腔")+m[2]
        axis = m[3]
        label = name+"累计位移"+axis
        if key in params:
            require(labels.get(label)==key, "位移参数已有其他绑定 "+label)
        else:
            require(key not in new.get("formulas",{}) and label not in labels, "位移参数冲突 "+label)
            params[key] = 0
            labels[label] = key
        moves.setdefault(name,{})[axis] = Decimal(str(value))-Decimal(str(params[key]))
    require(len(params)+len(new.get("formulas",{}))<=1024,"设计参数已满，请精简轮廓")
    linked = {}
    for name,delta in moves.items():
        i = _operation(ops,name)
        op = ops[i]
        require(op.get("cut") and op["kind"]=="plane_extrude", "请指定已有通窗或凹腔")
        for n,row in enumerate(op["points"],1):
            for j,v in enumerate(row):
                axis = "UV"[j%2]
                bound = isinstance(v,str)
                if bound:
                    k = ("vtx" if j<2 else "via")+f"{i}_{n}{axis}"
                    label = name+("顶点" if j<2 else "经点")+str(n)+axis
                    require(v=="="+k and k in params and labels.get(label)==k,
                            name+"含其他公式，无法整体平移")
                    require(k not in changes,name+"整体平移和单点修改请分两轮")
                    v = params[k]
                if axis not in delta:
                    continue
                x = float(Decimal(str(v))+delta[axis])
                require(abs(x)<=100000,name+"平移后坐标超出范围")
                if bound:
                    linked[k] = x
                else:
                    row[j] = x
    return new,linked
