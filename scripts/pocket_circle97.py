"""Edit only four equal quarter arcs defining one flat-bottom circular pocket."""
from copy import deepcopy
import math
import re
import unicodedata

from assembly import require
from point90 import _operation
from profile87_outline import Edge


_KEY = re.compile(r"pocket([1-9][0-9]?)Dia")
_TARGET = re.compile(r"腔([1-9][0-9]?)直径")
_ERROR = "仅支持同心、同向的四段等分圆弧凹腔"


def circle(rows):
    if not isinstance(rows,list) or len(rows)!=4 or not all(
            isinstance(p,list) and len(p)==4 and all(type(x) in (int,float) and abs(x)<=100000
                                                     for x in p) for p in rows):
        return None
    vertices = [complex(*p[:2]) for p in rows]
    center = complex(*(round(math.fsum(p[j] for p in rows)/4,6) for j in (0,1)))
    offsets = [v-center for v in vertices]
    d = round(math.fsum(abs(z) for z in offsets)/2,3)
    if not 0<d<100000:
        return None
    # Each of the eight points may move sqrt(2)/2 * 10^-6 mm on rounding.
    tol = min(7.1e-7,d*1e-5)
    spin = 1j if (offsets[0].conjugate()*offsets[1]).imag>0 else -1j
    for i,p in enumerate(rows):
        a,b = offsets[i],offsets[(i+1)%4]
        via = complex(*p[2:])-center
        if (abs(b-spin*a)>tol or abs(abs(a)-d/2)>tol or abs(abs(via)-d/2)>tol
                or (via*a.conjugate()).real<=0 or (via*b.conjugate()).real<=0):
            return None
        # A rounded sample very near a vertex can still define a different arc.
        try:
            edge = Edge(a,b,via)
        except ValueError:
            return None
        if abs(edge.center)>4*tol or abs(edge.span-math.pi/2)*(d/2)>6*tol:
            return None
    return center,d


def _bind(doc,n,d):
    key = f"pocket{n}Dia"
    names = (f"腔{n}直径",f"凹腔{n}直径")
    require(key not in doc["parameters"] and key not in doc.get("formulas",{})
            and all(label not in doc["labels"] for label in names),"凹腔直径绑定冲突")
    doc["parameters"][key] = d
    doc["labels"].update(dict.fromkeys(names,key))


def attach(doc,n,points):
    matched = circle(points)
    if matched:
        _bind(doc,n,matched[1])


def prepare(doc,words):
    """Bind a pre-upgrade literal pocket in memory only when explicitly requested."""
    require(len(words)<=512,"请用不超过 512 字的改型要求")
    text = re.sub(r"\s+","",unicodedata.normalize("NFKC",words))
    new = doc
    ops = doc["model"]["operations"]
    for n in dict.fromkeys(_TARGET.findall(text)):
        op = ops[_operation(ops,"腔"+n)]
        matched = circle(op["points"])
        require(matched,"腔"+n+" "+_ERROR)
        if f"pocket{n}Dia" not in doc["parameters"]:
            if new is doc:
                new = deepcopy(doc)
            _bind(new,n,matched[1])
    return new


def resized(doc,words=None):
    """Keep literal points compatible with whole-loop shifts and portable texts."""
    new = doc
    ops = doc["model"]["operations"]
    for key,d in doc["parameters"].items():
        match = isinstance(key,str) and _KEY.fullmatch(key)
        if not match:
            continue
        name = "腔"+match[1]
        require(doc["labels"].get(name+"直径")==key and type(d) in (int,float) and
                0<d<100000 and d==round(d,3),name+"直径应为正数，最多三位小数")
        i = _operation(ops,name)
        rows = ops[i]["points"]
        matched = circle(rows)
        require(matched and ops[i].get("cut") is True and ops[i]["kind"]=="plane_extrude",name+" "+_ERROR)
        center,old = matched
        if old==d:
            continue
        if words and "腔" in words:
            text = re.sub(r"\s+","",unicodedata.normalize("NFKC",words))
            require(name+"直径" in text or key in text,"请明确修改 "+name+"直径 或 "+name+"深度")
        def scale(p):
            z = complex(*p)-center
            result = center+z*(d/2/abs(z))
            return [round(result.real,6),round(result.imag,6)]
        points = [scale(row[:2])+scale(row[2:]) for row in rows]
        require(circle(points)==(center,d),name+"在六位精度内无法保持圆心和圆弧")
        if new is doc:
            new = deepcopy(doc)
        new["model"]["operations"][i]["points"] = points
    return new
