"""Serialize a one-sided stepped plate into independent profile cuts."""
import re

from assembly import require
from import_profile95 import _coords, _loop, _number, _phrase, _seq


def _hole(hole):
    require(isinstance(hole,dict) and {"center","d"}<=hole.keys()<={"center","d","counterbore"},
            "仅支持通孔或带平底沉孔的通孔")
    text = "通孔"+_coords(hole["center"],"通孔中心")+"D"+_number(hole["d"],3,"通孔直径")
    if "counterbore" in hole:
        cb = hole["counterbore"]
        require(isinstance(cb,dict) and set(cb)=={"d","depth"},"沉孔只接受直径与深度")
        text += "沉孔D"+_number(cb["d"],3,"沉孔直径")+"深"+_number(cb["depth"],3,"沉孔深度")
    return text


def _pocket(points,depth):
    return "凹腔深"+_number(depth,3,"凹腔深度")+_loop(points,"凹腔")


def _circle(hole):
    """Four true quarter arcs. The 3:4:5 samples stay exact on the input grid."""
    require(isinstance(hole,dict) and set(hole)=={"center","d","depth"},
            "圆盲孔只接受圆心、直径与深度")
    _coords(hole["center"],"圆盲孔中心")
    _number(hole["d"],3,"圆盲孔直径")
    x,y = hole["center"]
    r = hole["d"]/2
    def xy(a,b):
        return [round(x+r*a,6),round(y+r*b,6)]
    return [xy(a,b)+xy(.8*a-.6*b,.6*a+.8*b)
            for a,b in ((0,-1),(1,0),(0,1),(-1,0))]


def design(data,name):
    """Emit a single editable phrase. Use the supplied part name, never source metadata."""
    import compact_model
    require(isinstance(name,str) and re.fullmatch(r"[\w-]{1,40}",name),"请指定简短的板件名称")
    require(isinstance(data,dict) and all(_seq(data.get(k)) for k in ("holes","windows")),
            "缺少板件的孔或通窗记录")
    pockets,blind = data.get("pockets",[]),data.get("blind_holes",[])
    require(_seq(pockets) and _seq(blind) and
            len(data["holes"])+len(data["windows"])+len(pockets)+len(blind)<=64,
            "一块板的孔、窗和凹腔合计最多 64 处")
    holes = [_hole(hole) for hole in data["holes"]]
    base = dict(data,holes=[],pockets=[],blind_holes=[])
    extra = []
    for pocket in pockets:
        require(isinstance(pocket,dict) and set(pocket)=={"points","depth"},"凹腔只接受轮廓与深度")
        extra.append(_pocket(pocket["points"],pocket["depth"]))
    for hole in blind:
        extra.append(_pocket(_circle(hole),hole["depth"]))
    for recognize in (True,False):
        clauses = _phrase(base,recognize_slots=recognize).split(";")
        clauses[0] = "零件"+name
        # Keep the source's hole order before any window or through slot.
        pos = 3 if clauses[1].startswith("平面原点") else 2
        text = ";".join(clauses[:pos]+holes+clauses[pos:]+extra)
        require(len(text)<=4096,"台阶板设计超过 4096 字符，无法完整表达")
        try:
            compact_model.compile_text(text)
            return text
        except ValueError:
            if not recognize or ";长圆槽(" not in text:
                raise
