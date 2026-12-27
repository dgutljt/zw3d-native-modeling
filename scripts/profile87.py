"""Short closed profiles on one local plane. Emit existing portable design fields."""
import re
import unicodedata

from assembly import require
from profile87_outline import Edge
import spatial


NUM = r"[+-]?(?:\d{1,5}(?:\.\d{1,6})?|\.\d{1,6})"
SIZE = r"(\d{1,5}(?:\.\d{1,3})?)(?:毫米|[Mm]{2})?"
POINT = rf"\({NUM},{NUM}\)"
_DIAM = r"(?:[DdØφΦ⌀]|直径)"
_CB = rf"(?:平底)?沉孔{_DIAM}{SIZE}深度?{SIZE}"
# Tilted workplanes need extra digits to keep their axes perpendicular.
_FRAME = r"[+-]?(?:\d{1,5}(?:\.\d{1,12})?|\.\d{1,12})"
TRIPLE = rf"\({_FRAME},{_FRAME},{_FRAME}\)"
DIR = rf"(?:{TRIPLE}|[+-]?[XYZxyz])"
EDGE = re.compile(rf"(?:(?:直线)?(?:至|到)?({POINT})|(?:圆弧|弧)(?:经|过)({POINT})"
                  rf"(?:(?:至|到)({POINT})|闭合)|(闭合))")


def _coords(text):
    return list(map(float, text[1:-1].split(",")))


def _direction(text):
    if text.startswith("("):
        return _coords(text)
    return [(-1 if text.startswith("-") else 1)*int(text[-1].upper()==a) for a in "XYZ"]


def _frame(clauses):
    if not clauses[0].startswith("平面"):
        return dict(origin=[0,0,0], normal=[0,0,1], x_axis=[1,0,0])
    hit = re.fullmatch(rf"平面原点({TRIPLE})[,、]?法向(?:量)?({DIR})[,、]?[Uu]沿({DIR})",clauses.pop(0))
    require(hit and clauses,"例：平面原点(0,0,0)法向(0,1,1)U沿+X；轮廓厚8…")
    origin,u,n = spatial.frame(dict(origin=_coords(hit[1]),normal=_direction(hit[2]),x_axis=_direction(hit[3])))
    return dict(origin=origin,normal=n,x_axis=u)


def _outline(text, *, split=True):
    start = re.match(POINT,text)
    require(start, "请给起点和顺序顶点，如“轮廓厚8 (0,0)(40,0)(40,20)(0,20)闭合”")
    points = [_coords(start[0])]
    pos = start.end()
    while pos<len(text):
        if text[pos] in ",、":
            pos += 1
        m = EDGE.match(text,pos)
        require(m, f"第{len(points)}边不明。直线给终点，圆弧给弧上过点和终点，如“弧经(50,10)至(40,20)”")
        if m[2]:
            points[-1].extend(_coords(m[2]))
        pos = m.end()
        if not (m[1] or m[3]):
            require(pos==len(text), "闭合后请用分号另写孔槽")
            break
        points.append(_coords(m[1] or m[3]))
    if len(points)>1 and points[-1]==points[0][:2]:
        points.pop()
    require(len({tuple(p[:2]) for p in points})==len(points), "轮廓顶点重复，只能在末端回到首点一次")
    require(split or len(points)>=3, "回转剖面请给至少三个明确顶点，圆弧经点另计")
    # A circular segment or lens has just two real edges. Split an arc
    # exactly on its own circle for the existing three-vertex native format.
    if len(points)==2 and any(len(p)==4 for p in points):
        i = 0 if len(points[0])==4 else 1
        a,b = points[i],points[1-i]
        edge = Edge(complex(*a[:2]),complex(*b[:2]),complex(*a[2:]))
        def xy(p):
            return [p.real,p.imag]
        points[i:i+1] = [a[:2]+xy(edge.at(.25)),xy(edge.at(.5))+xy(edge.at(.75))]
    require(3<=len(points)<=128, "请给单个闭合轮廓，至少三点或两条含弧边，最多128边")
    return points


def _slot(part, frame, m, number):
    center, length, width, direction, depth = m.groups()
    x,y = _coords(center)
    direction = direction.removeprefix("沿").upper()
    if direction in ("X","Y"):
        require(frame["normal"]==[0,0,1] and frame["x_axis"]==[1,0,0],
                "自定平面请用局部方向沿U或沿V")
    prefix = "槽"+str(number)
    key = "slot"+str(number)
    a,b,d = key+"L",key+"W",key+"D"
    part.bind(a,prefix+"长度",length)
    part.bind(b,prefix+"宽度",width)
    part.labels.update({prefix+"长":a,prefix+"宽":b})
    part.checks[prefix+"总长须大于宽度"] = b+" < "+a
    h,r = f"({a}-{b})/2",b+"/2"
    import profile_edit88
    angle = (90 if direction in ("V","Y") else 0 if direction in ("U","X")
             else float(direction[2:-1]))
    at = profile_edit88.slot_transform(part,key,prefix,x,y,angle)
    path = [at("-"+h,"-"+r), at(h,"-"+r)+at(a+"/2","0"),
            at(h,r),at("-"+h,r)+at("-"+a+"/2","0")]
    travel = "=profileT+2"
    if depth:
        part.bind(d,prefix+"深度",depth)
        part.checks[prefix+"深度须小于厚度"] = d+" < profileT"
        # Positive depth starts at the top of the extrusion. The tool extends
        # 1 mm past the top surface, never past the specified floor.
        start = [f"={p!r}+({n!r})*(profileT-{d})" for p,n in zip(frame["origin"],frame["normal"])]
        frame = dict(frame,origin=start)
        travel = "="+d+"+1"
    part.add("plane_extrude",**frame,length=travel,points=path,cut=True)


def add_inner(part, frame, points, number=None, depth=None):
    """Shared entry for hand-written and imported profile cuts."""
    from recess90 import add_inner as add
    return add(part,frame,points,number,depth)


def build(part, clauses):
    words = [unicodedata.normalize("NFKC",s).replace("−","-") for s in clauses]
    frame = _frame(words)
    m = re.fullmatch(rf"(?:闭合)?轮廓(?:拉伸)?厚度?{SIZE}[:,]?(.*)",words.pop(0))
    require(m,"例：轮廓厚8 (0,0)(40,0)(40,20)(0,20)闭合")
    part.bind("profileT","轮廓厚度",m[1])
    part.labels.update(厚度="profileT",板厚="profileT",厚="profileT")
    envelope = m[2].startswith(("包络","外包络"))
    part.add("plane_extrude", **frame, length="=profileT", points=[] if envelope else _outline(m[2]))
    part.doc["features"]["轮廓"] = [[0,"points"]]
    start = [p-n for p,n in zip(frame["origin"],frame["normal"])]
    through = dict(frame, origin=start)
    holes = slots = total = grids = 0
    for text in words:
        if text.startswith(("孔阵列","矩形孔阵列","通孔阵列","矩形通孔阵列")):
            import grid89
            grids += 1
            count = grid89.add(part,through,text,grids,holes+1,64-total)
            holes += count
            total += count
            continue
        seat = re.fullmatch(rf"(?:通)?孔(组)?([1-9][0-9]?){_CB}",text)
        if seat:
            from counterbore90 import bind
            bind(part,int(seat[2]),seat[3],seat[4],group=bool(seat[1]))
            continue
        hole = re.fullmatch(rf"通孔(?:组)?((?:{POINT})+){_DIAM}{SIZE}(?:{_CB})?",text)
        slot = re.fullmatch(rf"(?:长圆槽|腰形槽|长圆孔)({POINT})长{SIZE}宽{SIZE}"
                            rf"(沿[UuVvXxYy]|角度{NUM}[°度])(?:贯通|深{SIZE})?",text)
        if hole:
            centers = [_coords(p) for p in re.findall(POINT,hole[1])]
            holes += 1
            total += len(centers)
            key = "bore"+str(holes)
            part.bind(key,f"通孔{holes}直径",hole[2])
            part.labels[f"孔{holes}直径"] = key
            part.add("plane_holes",**through,length="=profileT+2",d="="+key,centers=centers)
            if hole[3] is not None:
                from counterbore90 import bind
                bind(part,holes,hole[3],hole[4])
        elif slot:
            slots += 1
            total += 1
            _slot(part, frame if slot[5] else through, slot, slots)
        elif text.startswith(("开窗","凹腔")):
            inner = re.fullmatch(rf"(?:开窗|凹腔深度?{SIZE})[:,]?(\(.*)",text)
            require(inner,"例：开窗(10,10)(30,10)(20,30)闭合，或凹腔深4后接闭合轮廓")
            add_inner(part,frame,_outline(inner[2]),depth=float(inner[1]) if inner[1] else None)
            total += 1
        else:
            raise ValueError("轮廓后请逐项给局部孔槽，如“通孔(12,8)D6”或“长圆槽(30,12)长16宽5沿U深2”")
        require(total<=64,"一个轮廓最多64处孔、槽、窗和腔")
    if grids==1:
        grid89.aliases(part)
    if holes == 1:
        part.labels.update(孔径="bore1",通孔直径="bore1")
    if slots == 1:
        part.labels.update(槽长="slot1L",槽宽="slot1W")
        if "slot1D" in part.params:
            part.labels["槽深"]="slot1D"
    if envelope:
        from hull89 import bind
        bind(part,m[2])
