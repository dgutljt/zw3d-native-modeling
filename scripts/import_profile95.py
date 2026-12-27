"""Turn one extracted, constant-section solid into an editable local-plane profile."""
import math

from assembly import require


_FIELDS = {"origin","u","v","normal","thickness","outer","holes","windows"}


def _seq(values):
    return isinstance(values,(tuple,list))


def _number(value, digits, label):
    require(type(value) in (int,float) and -100000 < value < 100000,
            label+"须为有限数，绝对值小于 100000")
    if digits==3:
        require(value>0,label+"须为正数")
    if digits<12:
        require(value==round(value,digits),f"{label}最多支持 {digits} 位小数")
    text = f"{value:.{digits}f}".rstrip("0").rstrip(".")
    require(abs(float(text))<100000,label+"超出可表达范围")
    return "0" if text=="-0" else text


def _coords(values, label, *, plane=False):
    require(_seq(values) and len(values)==(3 if plane else 2),label+"的坐标数不符")
    return "("+",".join(_number(v,12 if plane else 6,label) for v in values)+")"


def _plane(record):
    origin = _coords(record["origin"],"底面原点",plane=True)
    u,v,n = (record[k] for k in ("u","v","normal"))
    axes = []
    for vector in (u,v,n):
        xyz = _coords(vector,"平面方向",plane=True)
        require(abs(math.hypot(*vector)-1)<1e-10,"平面方向需要单位向量")
        for i,axis in enumerate("XYZ"):
            if abs(vector[i])==1 and sum(map(abs,vector))==1:
                xyz = ("+" if vector[i]>0 else "-")+axis
                break
        axes.append(xyz)
    cross = [n[1]*u[2]-n[2]*u[1], n[2]*u[0]-n[0]*u[2], n[0]*u[1]-n[1]*u[0]]
    require(abs(math.fsum(a*b for a,b in zip(u,n)))<1e-10 and math.dist(cross,v)<1e-10,
            "平面方向须正交，V 必须为法向叉乘 U")
    if origin=="(0,0,0)" and axes==["+X","+Y","+Z"]:
        return ""
    return f"平面原点{origin}法向{axes[2]}U沿{axes[0]}"


def _loop(points, label):
    require(_seq(points) and 2<=len(points)<=128,label+"仅支持 2 至 128 条边，两条边须含圆弧")
    parts = []
    for i,p in enumerate(points):
        require(_seq(p) and len(p) in (2,4),f"{label}第 {i+1} 边不属于直线或三点圆弧")
        parts.append(_coords(p[:2],label+"顶点"))
        if len(p)==4:
            parts.append("弧经"+_coords(p[2:],label+"经点"))
            if i+1<len(points):
                parts.append("至")
    require(tuple(points[0][:2])!=tuple(points[-1][:2]),label+"末点不得重复首点")
    return "".join(parts)+"闭合"


def _slot(center,length,width,angle):
    direction = ("沿U" if angle==0 else "沿V" if angle==90 else
                 "角度"+_number(angle,6,"槽角度")+"°")
    return ("长圆槽"+_coords(center,"槽中心")+"长"+_number(length,3,"槽长")+
            "宽"+_number(width,3,"槽宽")+direction+"贯通")


def _phrase(record, *, recognize_slots=False, bound_slots=None):
    """Known slot bindings are supplied only by the checked design-record exporter."""
    require(isinstance(record,dict) and _FIELDS<=record.keys(),"缺少轮廓板的平面、厚度、轮廓、孔或窗记录")
    holes,windows = record["holes"],record["windows"]
    require(_seq(holes) and _seq(windows) and len(holes)+len(windows)<=64,"通孔和通窗合计最多 64 处")
    require(not any(record.get(k) for k in ("pockets","blind_holes","counterbores","slots")),
            "只支持等截面轮廓、圆通孔和贯通窗口")
    clauses = ["零件轮廓板"]
    plane = _plane(record)
    if plane:
        clauses.append(plane)
    clauses.append("轮廓厚"+_number(record["thickness"],3,"板厚")+_loop(record["outer"],"外轮廓"))
    for i,hole in enumerate(holes,1):
        require(isinstance(hole,dict) and set(hole)=={"center","d"},f"孔{i}须为仅含圆心和直径的通孔")
        clauses.append("通孔"+_coords(hole["center"],f"孔{i}中心")+"D"+_number(hole["d"],3,f"孔{i}直径"))
    for i,window in enumerate(windows,1):
        if bound_slots and i in bound_slots:
            clauses.append(_slot(*bound_slots[i]))
            continue
        outline = _loop(window,f"窗{i}")
        if recognize_slots and len(window)==4:
            from slot95 import recognize
            slot = recognize(window)
            if slot:
                clauses.append(_slot(*slot))
                continue
        clauses.append("开窗"+outline)
    phrase = ";".join(clauses)
    require(len(phrase)<=4096,"轮廓板要求超过 4096 字符，无法完整表达")
    return phrase


def design(record, *, recognize_slots=True):
    """Emit independent cuts. Keep the original windows if a slot fails validation."""
    import compact_model
    phrase = _phrase(record,recognize_slots=recognize_slots)
    try:
        compact_model.compile_text(phrase)
    except ValueError:
        if "长圆槽" not in phrase:
            raise
        return design(record,recognize_slots=False)
    return phrase
