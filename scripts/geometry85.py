"""Parse one feature family, then place it in one measured planar frame.

U,V use YZ / ZX / XY in both views of an axis. The outward sign determines
the tool travel separately. All distances are in mm and angles in degrees.
"""
import math
import re
import unicodedata

from assembly import require
import select84
from select84_geometry import EPS, near
from select84_match import NUM, SIGNED, DIAM, XYZ


NAMES = ("", "钻孔", "圆凸台", "矩形凸台", "矩形切除", "长圆槽", "孔口倒角", "直边倒角", "端面环槽", "直边圆角", "平底沉孔")
PAIR = rf"\(({SIGNED}),({SIGNED})\)"
FACE = (rf"[XYZ](?:坐标)?(?:=|为)({SIGNED})(?:处|的)?(?:法兰端|法兰|肩|台阶|平|端)?面?|"
        r"(?:[+-][XYZ]|[左右上下前后顶底])(?:侧|平|端)?面|法兰端面|"
        r"(?:上轮|上次)(?:选择|选中|选定)?的?(?:平面|面)|这个面|该面|这面|候选[123]")


def _positive(value):
    number = float(value)
    require(.0002 < number <= 1.e6, "尺寸须为正值，单位为毫米")
    return number


def parse(say, *, _inclined=False):
    """Strict grammar. Unknown text, duplicate dimensions and mixed actions fail."""
    require(isinstance(say, str) and 0 < len(say) <= 512, "请给出一个面的追加工序")
    s = unicodedata.normalize("NFKC", say).upper().replace("−", "-")
    s = re.sub(r"(?<=[\d.])\s+(?=[\d.])", ",", s)
    s = re.sub(r"\s|毫米|MM", "", s).strip("。")
    s = re.sub(r"^(?:请|在|给|对|于|将|把|沿|从)+", "", s)
    if s.startswith("斜面"):
        from inclined86 import parse_inclined
        return parse_inclined(s, parse)
    m = re.match(FACE, s)
    require(m, "开头请指定平面，如 X=15面、顶面、法兰端面、上轮选中的面")
    face = m[0]
    s = s[m.end():].lstrip("上,的:")
    if m[1] is not None:
        face = face[0] + "=" + m[1] + "面"
    elif face.startswith(("上次", "上轮")):
        face = "这个面"
    query = select84.parse(face)[0]["query"]

    def take(pattern):
        nonlocal s
        m = re.search(pattern, s)
        if m:
            s = s[:m.start()] + "," + s[m.end():]
        return m

    def size(label):
        token = take(rf"(?:{label})(?:为|=)?({NUM})(?![0-9.])")
        return _positive(token[1]) if token else 0.

    datum = take(rf"(?:绕|以|围绕){DIAM}({NUM})(孔|外圆)(?:的)?(?:轴线|中心|轴)?(?:为中心|为原点|为基准)?")
    datum = dict(kind="hole" if datum[2] == "孔" else "shaft", d=_positive(datum[1])) if datum else None
    if take("环形槽|环槽"):
        if take(r"(?:以|绕|围绕)中心孔(?:的)?(?:轴线|中心|轴)?(?:为中心|为原点|为基准)?"):
            require(not datum, "环槽只能指定一个中心基准")
            datum = dict(kind="center")
        outside = size(rf"外径(?:{DIAM})?")
        inside = size(rf"内径(?:{DIAM})?")
        depth = size("深度?")
        require(datum and outside > inside+2*EPS and inside > 2*EPS and depth > EPS,
                "请指定唯一孔或外圆为环槽中心，并给出外径、内径及深度")
        require(not re.sub(r"加工|追加|增加|开设|同轴|端面|一个|上|开|加|做|的|[,、:]", "", s),
                "环槽仅支持给定轴线上的一次端面切除")
        return dict(query=query, kind=8, local=None, datum=datum, count=1, width=outside,
                    length=inside, depth=depth, through=0, chamfer=0., pcd=0., angle=0.,
                    relative=False, delta=None, mirror=None, prior=False, all=False)
    step = take(rf"(?:步距|间距|增量)(?:为|=)?{PAIR}")
    delta = list(map(float, step.groups())) if step else None
    if not step:
        step = take(rf"(?:沿)?([+-]?)([UV])(?:向|轴)?(?:步距|间距)(?:为|=)?({NUM})")
        if step:
            delta = [0., 0.]
            delta["UV".index(step[2])] = _positive(step[3]) * (-1 if step[1] == "-" else 1)
    if not step:
        step = take(rf"沿([+-]?)([XYZ])轴?([正负]?)(?:方向|向)?[,、]?(?:步距|间距)(?:为|=)?({NUM})")
        if step:
            normal = query.get("axis")
            direction = XYZ.index(step[2])
            require(not _inclined and normal in (0,1,2) and normal != direction,
                    "该面未明确轴向或方向不在面内，请用局部步距(U,V)")
            require(bool(step[1]) != bool(step[3]), "请只给一个正负方向，如沿+X间距20")
            delta = [0., 0.]
            delta[(direction-normal-1)%3] = _positive(step[4]) * (-1 if step[1]=="-" or step[3]=="负" else 1)
    center = take(rf"(?:局部坐标|局部|坐标|中心|圆心|@)?{PAIR}")
    local = list(map(float, center.groups())) if center else None
    mirror = take(rf"(?:关于|沿)?([UV])(?:=({SIGNED})|轴)镜像")
    if mirror:
        # U=0 is the V axis, whereas 关于U轴 means reflect across the U axis.
        mirror = ([mirror[1], float(mirror[2])] if mirror[2] is not None
                  else ["V" if mirror[1] == "U" else "U", 0.])
    head = take(rf"(?:带|入口)?(?:锥形沉孔|(?:锥形)?沉头孔?)(?:外径)?{DIAM}({NUM})[,、]?(?:夹角|顶角|角度?)(?:为|=)?({NUM})(?:°|度)")
    pcd = size(rf"(?:PCD|分度圆|节圆|孔心圆)(?:{DIAM})?")
    phase = take(rf"(起始角度?|起角|初相角?|相位|从|错开|偏转|旋转|角度|转角|方向角)(?:为|=)?({SIGNED})(?:°|度)?(?:开始|起)?")
    angle = float(phase[2]) if phase else 0.
    relative = bool(phase and phase[1] == "错开")
    if relative:
        s = re.sub(r"(?:相对|与|和|比)(?:原有|原|已有|现有|旧)孔(?:组|圈)?", "", s)
    counter = take(rf"(?:带|入口)?(?:平底|圆柱形?)?沉孔(?:外径)?{DIAM}({NUM})[,、]?(?:深度?|[×X*])(?:为|=)?({NUM})")
    radius = size("倒?圆角(?:半径)?R?")
    chamfer = size("倒角(?:大小)?C?|C")
    through = bool(take(r"通(?=孔)|贯通|通透|穿透"))
    require(not (through and "盲孔" in s), "盲孔不能指定贯通")
    prior = bool(take(r"(?:上次|上轮)(?:选中|新增|钻)?的?|这些|这个|该组|这组"))
    all_items = bool(take("所有|全部"))
    count = take(rf"(?<![\d.DΦØ⌀径为=])(\d{{1,3}})(?:个|处|条|只|颗|等分|[×X*](?={DIAM})|(?=孔|直边))")
    n = int(count[1]) if count else None
    require(n is None or 1 <= n <= 64, "每轮数量须为 1 至 64")
    diameter = size(DIAM + "|孔径")
    w = size("宽度?|W")
    length = size("总长|长度?|L")
    height = size("高度?|厚度?|H")
    depth = size("深度?")
    rect = take(rf"({NUM})[×X*]({NUM})(?:[×X*]({NUM}))?")
    if rect:
        require(not w and not length, "请勿重复给长宽")
        length, w = map(_positive, rect.groups()[:2])
        if rect[3]:
            require(not height and not depth, "请勿重复给高度或深度")
            if "凸台" in s:
                height = _positive(rect[3])
            else:
                depth = _positive(rect[3])
    straight = bool(take("直线边|直边"))
    slot = bool(take("长圆槽|腰形槽|腰型槽|长槽|跑道槽"))
    boss = bool(take("凸台|凸起|拉伸圆柱"))
    pocket = bool(take("矩形槽|方槽|凹槽|口袋|切除|挖槽"))
    rim = bool(take("孔口|孔边|孔沿|孔缘"))
    hole = bool(take("孔组|钻孔|打孔|开孔|安装孔|螺栓孔|盲孔|孔"))
    if not boss and "拉伸" in s and height:
        boss = True
    require(not radius or (straight and not chamfer), "圆角须指定凸直边和半径，不可同时倒角")
    if straight:
        kind = 7
    elif boss:
        kind = 2 if diameter else 3
    elif slot or pocket:
        kind = 5 if slot else 4
    elif rim and not through and not depth:
        kind = 6
    else:
        require(hole or rim or (diameter and pcd), "请明确孔、凸台、槽或倒角")
        kind = 1
    require(sum((straight, boss, slot or pocket, hole or rim)) <= 1, "每轮只支持一类工序")
    require(not ((kind in (1, 2, 6, 7) and (length or w)) or
                 (kind in (3, 4, 5, 7) and diameter)), "轮廓和尺寸不符")
    require(not ((kind in (2, 3, 6, 7) and (depth or through)) or
                 (kind not in (2, 3) and height)), "请核对高度、深度及通孔要求")
    require(not chamfer or kind in (1, 6, 7), "仅孔口或直边可指定倒角")
    if kind in (6, 7):
        require((chamfer or radius) and not (delta or mirror or phase) and not (straight and (prior or pcd)),
                "请给出明确的倒角或圆角尺寸和选边条件")
        require(straight or diameter or prior or local is not None, "请给孔径、孔心或引用上轮孔")
    else:
        require(not prior and not all_items, "请明确新增的数量和位置")
        if kind in (1, 2):
            require(diameter, "请给出直径")
        else:
            require(length and w and (kind != 5 or length > w + EPS), "需长、宽，长圆槽总长须大于宽")
        if kind in (2, 3):
            require(height, "请指定凸台高度")
        else:
            require(bool(depth) != through, "切除或钻孔请选择深度或贯通")
        require(not chamfer or through or chamfer < depth - EPS, "孔口倒角须小于孔深")
        require(sum(map(bool, (pcd, delta, mirror))) <= 1, "每轮只支持一种阵列或镜像")
        if pcd or delta:
            require(n and n >= 2, "阵列请指定含种子在内的数量")
        elif mirror:
            require(n in (None, 2), "镜像含种子共两处")
        else:
            require(n in (None, 1), "多处请指定分度圆、步距或镜像面")
        require(not relative or pcd and kind == 1, "错开角须参照实测同分度圆孔组")
        require(not phase or pcd or kind in (3, 4, 5), "单圆无需角度")
        if delta:
            require(math.hypot(*delta) > EPS, "步距不能为零")
    if kind in (2, 3):
        s = s.replace("圆柱", "圆")
        require("圆" not in s or kind == 2, "圆凸台请给直径")
        require("矩形" not in s or kind == 3, "矩形凸台请给长和宽")
        s = s.replace("圆形", "").replace("圆", "")
    if not pcd:
        require(not re.search("均布|圆周|等距分布", s), "请指定分度圆直径 PCD")
    if not delta:
        require("直线阵列" not in s, "直线阵列需给步距(u,v)")
    s = re.sub(r"直线阵列|圆周阵列|圆周|均匀分布|等角分布|均布|阵列|矩形|拉伸|"
               r"添加|追加|新增|增加|新建|加工|开设|制作|切削|开|打|加|做|钻|"
               r"的|再|在|上|按|绕|以|沿|中心|局部|为|一个|并|[,、:]", "", s)
    require(not s, "未识别的尺寸或操作：" + s[:32])
    extra = {}
    if head:
        require(not counter and kind == 1 and through and not chamfer and not rim and float(head[2]) == 90.,
                "锥形沉头仅支持通孔上明确的 90° 夹角，不能与其他入口操作叠加")
        extra["csk90"] = _positive(head[1])
        require(extra["csk90"] > diameter+2*EPS, "沉头大径应大于通孔直径")
    if counter:
        require(kind == 1 and through and not chamfer and not rim, "沉孔请指定通孔直径，勿同时指定倒角")
        kind = 10
        length, depth = map(_positive, counter.groups())
        require(diameter > EPS and length > diameter+2*EPS and depth > EPS,
                "沉孔直径须大于通孔直径，并指定正的沉孔深度")
    return dict(query=query, kind=9 if radius else kind, local=local, datum=datum, count=n, width=radius or diameter or w,
                length=length, depth=depth or height, through=int(through), chamfer=chamfer,
                pcd=pcd, angle=angle, relative=relative, delta=delta, mirror=mirror, prior=prior,
                all=all_items, **extra)


def _unit(i, sign=1):
    return [sign * int(j == i) for j in range(3)]


def _places(req, holes, uv):
    """Evaluate patterns only after recovering the actual supporting plane."""
    u, v = req["local"] or (0., 0.)
    n, angle = req["count"] or 1, req["angle"]
    if req["pcd"]:
        radius = req["pcd"] / 2
        step = 360. / n
        if req["relative"]:
            angles = []
            for wall in holes:
                x, y = uv(wall["p"])
                x, y = x-u, y-v
                if near(math.hypot(x, y), radius):
                    angles.append(math.degrees(math.atan2(y, x)) % 360.)
            angles.sort()
            require(len(angles) == n and
                    all(abs(math.radians(b-a-step)*radius) <= EPS
                        for a, b in zip(angles, angles[1:] + [angles[0]+360.])),
                    "未找到唯一的同数量、同分度圆实测均布孔组，不能推断错开角")
            angle = math.remainder(angle + angles[0], step)
            if abs(math.radians(angle)*radius) < 1.e-8:
                angle = 0.
        for i in range(n):
            theta = math.radians(angle + step*i)
            yield u + radius*math.cos(theta), v + radius*math.sin(theta), 0.
    elif req["delta"]:
        dx, dy = req["delta"]
        for i in range(n):
            yield u+i*dx, v+i*dy, angle
    else:
        yield u, v, angle
        if req["mirror"]:
            axis, at = req["mirror"]
            yield (2*at-u, v, -angle) if axis == "U" else (u, 2*at-v, -angle)


def _contour(op, uv):
    # A rectangle, or a segment dilated by a disk (circles and round slots).
    u, v = uv(op["p"])
    rad = math.radians(op["angle"])
    ca, sa = math.cos(rad), math.sin(rad)
    L, W = op["length"] / 2, op["width"] / 2
    if op["kind"] in (3, 4):
        a, b, r = L, W, 0.
    elif op["kind"] == 5:
        a, b, r = L-W, 0., W
    elif op["kind"] == 10:
        a, b, r = 0., 0., L
    else:
        a, b, r = 0., 0., W + op["chamfer"]
    corners = [(u+x*ca-y*sa, v+x*sa+y*ca) for x in (-a, a) for y in (-b, b)]

    def gap(point):
        x, y = point[0]-u, point[1]-v
        return math.hypot(max(0., abs(ca*x+sa*y)-a), max(0., abs(ca*y-sa*x)-b)) - r

    return corners, r, gap, math.hypot(a, b) + r


def _clearances(ops, face, walls, uv, i, j):
    lo, hi = uv(face["box"][:3]), uv(face["box"][3:])
    previous = []
    for op in ops:
        corners, r, gap, bound = _contour(op, uv)
        center = uv(op["p"])
        require(all(low + r + EPS < z < high - r - EPS
                    for p in corners for low, z, high in zip(lo, p, hi)),
                "轮廓超出支承平面包围盒或与边界相切")
        for wall in walls:
            c, R = uv(wall["p"]), wall["d"] / 2
            if op["kind"] == 6 and math.dist(center, c) < EPS and near(op["width"], wall["d"]):
                continue
            # Distinguish the outer rim of an annulus from internal cutouts.
            # A shoulder's outer rim may belong to a *hole* extending outward.
            outer = all(near(face["box"][t], wall["p"][t]-R) and
                        near(face["box"][t+3], wall["p"][t]+R) for t in (i, j))
            if outer:
                require(max(math.dist(p, c) for p in corners) + r < R-EPS, "轮廓超出外缘")
            else:
                require(gap(c) > R+EPS, "轮廓碰到原有孔或台阶，需改孔位、起角或尺寸")
        # Circumscribed disks safely bound mixed orientations in a mirror pair.
        require(all(math.dist(center, p) > bound+d+EPS for p, d in previous),
                "阵列间距过小或轮廓包络相交")
        previous.append((center, bound))


def _round_support(face, geo, walls):
    """Use verified circular trims in the plan only. Keep the SDK identity intact.

    A planar bounding box can include the untrimmed support. The face area
    distinguishes a complete disk with cutouts from interrupted arcs.
    """
    k = face["axis"]
    if geo.get("skipped") or face.get("area", 0) <= 0:
        return face, walls
    ids = set(face["ids"])
    edges = [e for e in geo["items"] if e["kind"] in ("line", "circle", "edge")
             and ids.intersection(e["adj"])]
    if not edges or len(edges) > 256:
        return face, walls
    rings = []
    for e in edges:
        if (e["kind"] != "circle" or e["axis"] != k or e["d"] <= 2*EPS
                or not near(e["p"][k], face["p"][k])
                or not all(near(e["box"][t], face["p"][k]) for t in (k, k+3))):
            return face, walls
        for ring in rings:
            if near(e["d"], ring[0]["d"], .0001) and math.dist(e["p"], ring[0]["p"]) <= .0001:
                ring.append(e)
                break
        else:
            rings.append([e])
    for ring in rings:
        p, r = ring[0]["p"], ring[0]["d"]*.5
        for j in range(3):
            if j != k and not (near(min(e["box"][j] for e in ring), p[j]-r)
                               and near(max(e["box"][j+3] for e in ring), p[j]+r)):
                return face, walls
    trims = sorted((ring[0] for ring in rings), key=lambda e: -e["d"])
    outer, holes = trims[0], trims[1:]
    c, radius = outer["p"][:], outer["d"]*.5
    for ix, hole in enumerate(holes):
        if math.dist(hole["p"], c) + hole["d"]*.5 >= radius-EPS:
            return face, walls
        if any(math.dist(hole["p"], other["p"]) <= (hole["d"]+other["d"])*.5+EPS
               for other in holes[:ix]):
            return face, walls
    area = math.pi * (radius**2 - math.fsum((h["d"]*.5)**2 for h in holes))
    if not math.isclose(area, face["area"], rel_tol=1.e-5, abs_tol=1.e-6):
        return face, walls
    c[k] = face["p"][k]
    box = [v-radius for v in c] + [v+radius for v in c]
    box[k] = box[k+3] = c[k]
    # Retain wall checks and include exposed rims of cones and partial walls.
    extra = [e for e in trims if not any(near(e["d"], w["d"]) and
             all(near(e["p"][j], w["p"][j]) for j in range(3) if j != k) for w in walls)]
    return dict(face, p=c, box=box), walls+extra


def _ring_clearance(op, geo, face, support, uv, i, j):
    """Require the full annulus. Material inside the inner radius is untouched."""
    require(not geo.get("skipped"), "边界不完整，无法确认环槽余量")
    outside, inside = op["width"]*.5, op["length"]*.5
    require(outside > inside+EPS and inside > EPS and op["depth"] > EPS,
            "环槽需满足外径大于内径，内径及深度均为正值")
    center = op["p"]
    require(all(support["box"][t]+outside+EPS < center[t] < support["box"][t+3]-outside-EPS
                for t in (i,j)), "环槽外径超出端面或与外缘相切")
    ids = set(face["ids"])
    for e in geo["items"]:
        if e["kind"] not in ("line","circle","edge") or not ids.intersection(e["adj"]):
            continue
        if e["kind"] == "circle" and e["axis"] == face["axis"]:
            offset, r = math.hypot(*uv(e["p"])), e["d"]*.5
            lo, hi = abs(offset-r), offset+r
        else:
            lo0, hi0 = uv(e["box"][:3]), uv(e["box"][3:])
            lo = math.hypot(*(max(a,-b,0.) for a,b in zip(lo0,hi0)))
            hi = math.hypot(*(max(abs(a),abs(b)) for a,b in zip(lo0,hi0)))
        require(hi < inside-EPS or lo > outside+EPS,
                "环槽与已有孔、台阶或外缘相交，请复核内外径")


def _on_face(req, geo, state, face):
    k, sign = face["axis"], face["sign"]
    require(k in (0, 1, 2) and sign in (-1, 1), "只支持法向平行 X、Y 或 Z 的实测平面")
    i, j = (k+1) % 3, (k+2) % 3
    at = face["p"][k]
    kind = req["kind"]
    items = geo["items"]
    ids = set(face["ids"])
    aligned = [w for w in items if w["kind"] in ("shaft", "hole")
               and w["axis"] == k and w["complete"]]
    walls = [w for w in aligned if ids.intersection(w["adj"])]
    holes = [w for w in walls if w["kind"] == "hole" and near(w["box"][k + (3 if sign > 0 else 0)], at)]
    support, limits = _round_support(face, geo, walls)
    origin = list(support["p"])
    datum = req["datum"]
    if datum and datum["kind"] == "center":
        # A box midpoint is insufficient. Only accept a measured circular
        # trim with a single concentric bore ending on this very face.
        candidates = [h for h in holes if all(near(h["p"][t], origin[t], .0001) for t in (i,j))
                      and h["d"] < support["box"][i+3]-support["box"][i]-2*EPS
                      and any(e["kind"] == "circle" and near(e["d"],h["d"],.0001)
                              and ids.intersection(e["adj"]) and set(h["ids"]).intersection(e["adj"])
                              and math.dist(e["p"],origin)<EPS for e in items)]
        require(support is not face and len(candidates) == 1,
                "未确认圆形端面的唯一中心孔，请指明孔径，如“以D32孔为中心”")
        origin[i], origin[j] = candidates[0]["p"][i], candidates[0]["p"][j]
    elif datum:
        axes = [a for a in aligned if a["kind"] == datum["kind"] and near(a["d"], datum["d"])]
        require(axes and all(all(near(a["p"][t], axes[0]["p"][t]) for t in (i, j)) for a in axes),
                "指定的实测基准轴线不存在或不唯一")
        origin[i], origin[j] = axes[0]["p"][i], axes[0]["p"][j]
    frame = dict(origin=origin, u=_unit(i), v=_unit(j), normal=_unit(k, sign))

    def uv(p):
        return p[i]-origin[i], p[j]-origin[j]

    def world(u, v):
        p = list(origin)
        p[i] += u
        p[j] += v
        return p

    depth = req["depth"]
    if "csk90" in req:
        setback = (req["csk90"] - req["width"])*.5
        limit = sign * (at - geo["box"][k + (3 if sign < 0 else 0)])
        require(kind == 1 and req["through"] and not req["chamfer"] and EPS < setback < limit-EPS,
                "90° 沉头需足够壁厚和正的直径差")
        req = dict(req, chamfer=setback)
    if kind == 10:
        limit = sign * (at - geo["box"][k + (3 if sign < 0 else 0)])
        require(req["through"] and not req["chamfer"] and req["width"] > EPS
                and req["length"] > req["width"]+2*EPS and EPS < depth < limit-EPS,
                "沉孔深度应小于壁厚，直径应大于通孔")
    if kind in (1, 4, 5, 8):
        limit = sign * (at - geo["box"][k + (3 if sign < 0 else 0)])
        require(limit > EPS and (req["through"] or depth < limit - EPS),
                "给定深度将越过实体背面，如需穿透请指定贯通")
        if req["through"]:
            depth = limit + 1.
    operations = []

    def add(point, angle, width=req["width"], length=req["length"]):
        require(all(math.isfinite(x) and abs(x) <= 1.e6 for x in [*point, depth, width, length, angle]),
                "坐标或尺寸超限")
        operations.append(dict(kind=kind, axis=k, sign=sign, p=point, length=length,
                               width=width, depth=depth, angle=angle, chamfer=req["chamfer"],
                               through=req["through"]))
        if "csk90" in req:
            operations[-1]["csk90"] = req["csk90"]

    if kind == 6:
        require(not geo.get("skipped"), "扫描边不完整，无法确定孔口")
        if req["prior"]:
            previous = select84._targets(dict(previous=True, label="孔"), geo, state)
            require(all(a in holes for a in previous), "上次选中的孔并非全部开在指定面")
            holes = previous
        for hole in holes:
            if req["width"] and not near(hole["d"], req["width"]):
                continue
            uv_hole = uv(hole["p"])
            offset = math.dist(uv_hole, req["local"] or [0., 0.])
            if req["pcd"] and not near(offset*2, req["pcd"]):
                continue
            if not req["pcd"] and req["local"] is not None and offset > EPS:
                continue
            require(hole["box"][k+3] - hole["box"][k] > req["chamfer"] + EPS,
                    "孔口倒角将切穿原孔壁")
            add(world(*uv_hole), 0., hole["d"])
    elif kind in (7,9):
        require(not geo.get("skipped"), "扫描边不完整，不能自动选边")
        by_id = {n: f for f in items if f["kind"] == "plane" for n in f["ids"]}
        pick = world(*req["local"]) if req["local"] is not None else None
        for edge in items:
            if edge["kind"] != "line" or not ids.intersection(edge["adj"]):
                continue
            box, ax = edge["box"], edge["axis"]
            if pick and not all(box[t]-EPS <= x <= box[t+3]+EPS for t, x in enumerate(pick)):
                continue
            sides = [by_id[n] for n in edge["adj"] if n not in ids and n in by_id]
            require(ax in (i, j) and len(sides) == 1 and sides[0]["axis"] in (i, j)
                    and sides[0]["axis"] != ax, "仅支持相邻两平面互相垂直的轴向直边")
            side = sides[0]
            require(near(side["box"][k + (3 if sign > 0 else 0)], at), "只允许凸直边去料")
            require((req["chamfer"] or req["width"]) < side["box"][k+3] - side["box"][k] - EPS,
                    "退距或半径超出侧面")
            if kind == 9:
                t = side["axis"]
                require(2*req["width"]+EPS < min(box[ax+3]-box[ax],face["box"][t+3]-face["box"][t]),
                        "圆角半径过大，请留出两端及另一侧余量")
            if pick:
                require(box[ax]+EPS < pick[ax] < box[ax+3]-EPS, "请在直边内部取点，避开顶点")
            add(edge["p"], 0. if ax == i else 90., req["width"], box[ax+3]-box[ax])
        require(len(operations) <= 1 or (not pick and (req["count"] or req["all"])),
                "请指定一处直边的局部坐标，或明确全部直边和数量")
    else:
        for x, y, theta in _places(req, holes, uv):
            add(world(x, y), theta)
    require(1 <= len(operations) <= 64, "未找到相应孔口或直边，或选中超过 64 处")
    require(not req["count"] or req["count"] == len(operations), "实测目标数量与短句不符")
    if kind == 8:
        _ring_clearance(operations[0], geo, face, support, uv, i, j)
    elif kind not in (7,9):
        _clearances(operations, support, limits, uv, i, j)
    summary = f"{XYZ[k]}={at:.8g} 面，{NAMES[kind]} {len(operations)} 处"
    if kind == 10:
        summary += f" Ø{req['width']:g}通 / Ø{req['length']:g}深{depth:g}"
    elif "csk90" in req:
        summary += f" Ø{req['width']:g}通 / Ø{req['csk90']:g}沉头90°"
    return dict(operations=operations, face=face, selected=[face], frame=frame, summary=summary)


def resolve(req, geo, state=None):
    """Never rely on the first face in a raw scan, or on saved SDK IDs."""
    if req.get("inclined"):
        from inclined86 import resolve_inclined
        return resolve_inclined(req, geo, _places)
    matches = select84._targets(req["query"], geo, state)
    require(matches and all(f["kind"] == "plane" for f in matches), "未找到所指的实测平面")
    require(len(matches) <= 64, "同面候选过多，请先选面")
    plans, errors = [], []
    for face in matches:
        try:
            plans.append(_on_face(req, geo, state, face))
        except ValueError as exc:
            errors.append(str(exc))
    if not plans:
        raise ValueError(errors[0])
    require(len(plans) == 1, "有多个可用平面，请先用 --select 唯一选定，再引用这个面")
    return plans[0]
