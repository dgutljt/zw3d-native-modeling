"""按原生几何筛选。返回原记录，保留并列候选，不依赖文件名或面编号顺序。"""
import math
import re
import unicodedata
from collections import defaultdict


NUM = r"(?:[0-9]{1,7}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})"
SIGNED = rf"[+-]?{NUM}"
DIAM = r"(?:D|Φ|Ø|⌀|直径)"
XYZ = "XYZ"
TOL = .001  # mm, for measured bounds and pitch circles
EDGES = ("line", "circle", "edge")
WALLS = ("shaft", "hole", "cylinder")
SIDES = {"左": "-X", "右": "+X", "前": "-Y", "后": "+Y", "上": "+Z", "下": "-Z"}
NOUNS = {
    "hole": "内圆柱面 内圆柱 安装孔 螺栓孔 座孔 轴孔 内孔 孔壁 孔径 内径 孔",
    "shaft": "外圆柱面 外圆柱 外圆面 外圆 外径 轴径 轴段 轴身",
    "plane": "平面 面",
    "axis": "轴 轴线",
    "cylinder": "圆柱 圆柱面",
    "circle": "圆边 圆弧边 圆弧 圆形边 圆周边",
    "line": "直线边 直边 线段",
    "edge": "边 棱边 边线",
    "cone": "锥面 圆锥面",
}
KINDS = {word: k for k, words in NOUNS.items() for word in words.split()}


def _set(q, key, value):
    if key in q and q[key] != value:
        raise ValueError("同一目标给出了矛盾的定位条件")
    q[key] = value
    return ""


def _positive(s):
    x = float(s)
    if not .0002 < x <= 1.e6:
        raise ValueError("请核对直径或距离，单位为毫米")
    return x


def parse(text):
    if not isinstance(text, str) or not 0 < len(text) <= 512:
        raise ValueError("请给出几何目标")
    s = re.sub(r"\s+|毫米|MM", "", unicodedata.normalize("NFKC", text).upper()).strip("。?？")
    s = re.sub(r"^(?:请|帮我|查询|查找|查看|列出|定位|选择|选中|找出|找|查|把|将)+", "", s)
    s = s.replace("−", "-").replace("–", "-")
    return _parse(s, 0)


def _parse(s, depth):
    if depth > 2:
        raise ValueError("请简化相邻或同轴条件")
    # Reference and target each retain their own diameter, axis and position.
    rel = re.fullmatch(r"(?:与|和|跟|在|位于)?(.+?)(相邻|邻接|相接|同轴(?!台阶|阶梯)|(?<=[面孔边圆轴段])上)的?(.+)", s)
    if rel:
        q = _parse(rel[3], depth + 1)
        if "ref" in q:
            raise ValueError("请一次指定一个参照对象")
        q.update(ref=_parse(rel[1], depth + 1), relation="coaxial" if rel[2] == "同轴" else "adjacent")
        return q
    q = {}
    s = re.sub(r"(?:以)?(?:圆心|中心)?@?\((" + SIGNED + "," + SIGNED + "(?:," + SIGNED +
               r")?)\)(?:为圆心|为中心)?", lambda m: _set(q, "point", list(map(float, m[1].split(",")))), s)
    coords = {}
    s = re.sub(rf"([XYZ])(?:=|为)({SIGNED})", lambda m: _set(coords, m[1], float(m[2])), s)
    if coords:
        q["coords"] = coords
        s = s.replace(",", "")
    s = re.sub(rf"(?:在|位于)?(?:PCD|分度圆|孔心圆|节圆|孔圈)(?:直径|D|Φ|Ø|⌀)?(?:为|=)?({NUM})上?",
               lambda m: _set(q, "pcd", _positive(m[1])), s)
    s = re.sub(rf"(?:分度圆半径|孔圈半径|距轴心|距圆心|R)(?:为|=)?({NUM})",
               lambda m: _set(q, "pcd", 2 * _positive(m[1])), s)
    s = re.sub(r"(?<![0-9.DΦØ⌀径为=])([1-9][0-9]{0,4})(?:个|处|颗|只|(?=孔))",
               lambda m: _set(q, "count", int(m[1])), s)
    for key, pat in (("all", "全部|所有|全选|都|均(?!布)"), ("group", "孔组"),
                     ("ring", "孔圈|一圈|环形"), ("uniform", "均布|等分")):
        if re.search(pat, s):
            q[key] = True
            s = re.sub(pat, "孔" if key == "group" else "", s)
    s = re.sub(rf"(?:从|由)?{DIAM}(?:为|=)?({NUM})", lambda m: _set(q, "d", _positive(m[1])), s)
    s = re.sub(rf"(?<=孔|径|圆|段)(?:从|由|为|=)?({NUM})$", lambda m: _set(q, "d", _positive(m[1])), s)
    s = s.replace("的", "")
    # X最小 compares location. X向最小 compares diameters along the X axis.
    s = re.sub(r"(?<![+-])([XYZ])(?:坐标|值)?最([大小])",
               lambda m: _set(q, "extreme", ("+" if m[2] == "大" else "-") + m[1]), s)
    s = re.sub(r"最([左右上下前后])(?=端面)", lambda m: SIDES[m[1]], s)
    s = re.sub(r"最([左右上下前后])(?:侧|边|方|端(?!面))?",
               lambda m: _set(q, "extreme", SIDES[m[1]]), s)
    s = re.sub(r"最([+-][XYZ])(?:侧|端(?!面))?", lambda m: _set(q, "extreme", m[1]), s)
    s = re.sub(r"[左右上下前后](?:侧|方)|[左右上下前后](?=端面|面)", lambda m: SIDES[m[0][0]], s)
    s = s.replace("顶面", "+Z端面").replace("底面", "-Z端面")
    s = re.sub(r"([XYZ])(?:轴)?(正|负)(?:方向|向|侧|端(?!面))?",
               lambda m: ("+" if m[2] == "正" else "-") + m[1], s)
    s = re.sub(r"(?:法向|沿)?([+-]?)([XYZ])(?:轴向|方向|向|轴(?!线|$)|侧)?",
               lambda m: _axis(q, m[1], m[2]), s)
    for key, pat in (("flange", "法兰|大径(?=外?端面)"), ("terminal", "(?:轴套)?外?端面"),
                     ("central", "中心|中央"), ("step", "同轴台阶|同轴阶梯|台阶|阶梯"),
                     ("through", "通(?=孔)")):
        if re.search(pat, s):
            q[key] = True
            s = re.sub(pat, "面" if key == "terminal" else "", s)
    s = re.sub(r"最([大小])", lambda m: _set(q, "size", m[1]), s)
    if re.search(r"([大小])径段?", s):
        q["step"] = True
        s = re.sub(r"([大小])径段?", lambda m: _set(q, "size", m[1]), s)
    if not s and q.get("step"):
        s = "轴段"
    if not s and (q.get("pcd") or q.get("ring")):
        s = "孔"
    if s.endswith("孔径") and s[:-2] in KINDS:
        s = s[:-2]
    if s not in KINDS:
        raise ValueError("请明确几何目标，如“28个D13.5安装孔”“+Z端面”或“与D20孔同轴的外圆”")
    k = q["kind"] = KINDS[s]
    q["all"] = bool(q.get("all") or "count" in q or (q.get("group") and "d" in q))
    if (k != "hole" and any(a in q for a in ("pcd", "ring", "uniform", "through", "group"))
            or k != "plane" and any(a in q for a in ("flange", "terminal", "sign"))
            or "flange" in q and "terminal" not in q
            or k not in (*WALLS, "circle", "axis") and ("d" in q or "size" in q)
            or k not in WALLS and ("step" in q or "central" in q)):
        raise ValueError("目标类型与几何条件不匹配")
    return q


def _axis(q, sign, letter):
    if sign:
        _set(q, "sign", 1 if sign == "+" else -1)
    return _set(q, "axis", XYZ.index(letter))


def _near(a, b):
    return abs(a - b) <= TOL


def _uv(item):
    return tuple(x for i, x in enumerate(item["p"]) if i != item["axis"])


def _coaxial(a, b):
    return a["axis"] == b["axis"] != -1 and math.dist(_uv(a), _uv(b)) <= .0001


def _at(item, point):
    k = item["axis"]
    if len(point) == 2:
        return k >= 0 and math.dist(_uv(item), point) <= TOL
    if item["kind"] in WALLS and k >= 0:
        return (item["box"][k] - TOL <= point[k] <= item["box"][k+3] + TOL and
                all(_near(item["p"][i], x) for i, x in enumerate(point) if i != k))
    return math.dist(item["p"], point) <= TOL


def _end(item, box):
    k, sign = item["axis"], item["sign"]
    return k >= 0 and sign in (1, -1) and _near(item["p"][k], box[k + (3 if sign > 0 else 0)])


def _steps(item, walls):
    k, b = item["axis"], item["box"]
    return [w for w in walls if w["kind"] == item["kind"] and _coaxial(item, w)
            and not _near(item["d"], w["d"]) and
            (b[k+3] <= w["box"][k] + TOL or w["box"][k+3] <= b[k] + TOL)]


def _flange(plane, walls):
    k, sign = plane["axis"], plane["sign"]
    span = min(plane["box"][i+3] - plane["box"][i] for i in range(3) if i != k)
    for w in walls:
        if w["kind"] != "shaft" or not w["complete"] or not _coaxial(w, plane):
            continue
        steps = _steps(w, walls)
        if steps and all(v["complete"] and v["d"] + TOL < min(w["d"], span) and
                         sign * (w["p"][k] - v["p"][k]) > 0 for v in steps):
            return True
    return False


def _size(rows, size):
    if not rows:
        return []
    best = (max if size == "大" else min)(x["d"] for x in rows)
    return [x for x in rows if _near(x["d"], best)]


def _centers(pts, radius):
    """Centers supported by multiple chords of the stated pitch diameter."""
    seen, yielded = set(), set()
    for i, (x, y) in enumerate(pts):
        for u, v in pts[:i]:
            dx, dy = u - x, v - y
            length = math.hypot(dx, dy)
            if length < TOL or length > 2*radius + TOL:
                continue
            h = math.sqrt(max(0., radius**2 - (length/2)**2))/length
            for t in (-h, h):
                a, b = (u+x)/2 - t*dy, (v+y)/2 + t*dx
                key = round(a, 3), round(b, 3)
                if key in seen and key not in yielded:
                    yield a, b
                    yielded.add(key)
                seen.add(key)


def _rings(rows, walls, box, q):
    """Group at physical axes, independent of pitch-circle translation or phase."""
    groups = defaultdict(list)
    for x in rows:
        if x["axis"] >= 0:
            groups[x["axis"], round(x["d"], 4)].append(x)
    found = set()
    for (k, _), group in groups.items():
        pts = list(dict.fromkeys(_uv(x) for x in group))
        if len(pts) < 3:
            continue
        point = q.get("point")
        if point:
            centers = {tuple(point) if len(point) == 2 else tuple(p for i, p in enumerate(point) if i != k)}
        else:
            centers = {tuple((box[i] + box[i+3])/2 for i in range(3) if i != k),
                       tuple(sum(v)/len(pts) for v in zip(*pts))}
            centers.update(_uv(w) for w in walls if w["axis"] == k and w["d"] > group[0]["d"] + TOL)
            # A translated pattern may have neither a bore nor an outside hub.
            if "pcd" in q and len(pts) <= 128:
                centers.update(_centers(pts, q["pcd"]/2))
        for center in centers:
            by_radius = defaultdict(list)
            for p in pts:
                r = math.dist(p, center)
                if r > TOL and ("pcd" not in q or _near(2*r, q["pcd"])):
                    by_radius[0 if "pcd" in q else round(r, 3)].append(p)
            for ring in by_radius.values():
                if len(ring) < 3:
                    continue
                if q.get("uniform"):
                    angles = sorted(math.atan2(y-center[1], x-center[0]) for x, y in ring)
                    if any(abs(b-a-math.tau/len(angles)) > 1.e-4
                           for a, b in zip(angles, angles[1:] + [angles[0]+math.tau])):
                        continue
                ring = set(ring)
                found.update(id(x) for x in group if _uv(x) in ring)
    return [x for x in rows if id(x) in found]


def _central(rows, walls, supports, box):
    """An odd tooth count can shift the box midpoint away from the true axis."""
    center = [(box[i] + box[i+3])/2 for i in range(3)]
    def centered(x):
        return all(_near(x["p"][i], center[i]) for i in range(3) if i != x["axis"])

    axes = {}
    for k in {x["axis"] for x in rows if x["axis"] >= 0}:
        full = [w for w in walls if w["axis"] == k]
        if any(centered(w) for w in full):
            continue
        uv = [i for i in range(3) if i != k]
        spans = [box[i+3] - box[i] for i in uv]
        tol = .001 * min(spans)
        close = [w for w in full if math.dist(_uv(w), [center[i] for i in uv]) <= tol]
        if len({round(w["d"], 4) for w in close}) < 2 or not all(_coaxial(close[0], w) for w in close):
            continue
        # A displaced hole pattern alone is not a datum. Require independent
        # outside support spanning the part and a uniform ring about this axis.
        a = close[0]
        if not any(s["kind"] == "shaft" and _coaxial(s, a) and
                   all(abs(s["d"] - span) <= tol for span in spans) for s in supports):
            continue
        holes = [w for w in full if w["kind"] == "hole" and not _coaxial(w, a)]
        if _rings(holes, supports, box, {"point": _uv(a), "uniform": True}):
            axes[k] = a
    return [x for x in rows if x["axis"] >= 0 and
            (centered(x) or x["axis"] in axes and _coaxial(x, axes[x["axis"]]))]


def _axes(walls, box):
    """One reference per physical line, even on a multi-step turned part."""
    axes = []
    for w in walls:
        k = w["axis"]
        if k<0 or not w["complete"]:
            continue
        a = next((a for a in axes if _coaxial(a,w)),None)
        if a is not None:
            a["ids"].extend(w["ids"])
            continue
        p = list(w["p"])
        p[k] = (box[k]+box[k+3])/2
        bounds = p+p
        bounds[k],bounds[k+3] = box[k],box[k+3]
        axes.append(dict(kind="axis",axis=k,sign=0,d=0.,p=p,box=bounds,ids=list(w["ids"]),
                         n=[int(j==k) for j in range(3)],area=0.,adj=[],complete=False))
    return axes


def match(query, items, box, *, prior=None):
    """Keep exact ties and original identities. Caller checks count and multiplicity."""
    q, k = query, query["kind"]
    kinds = EDGES if k == "edge" else WALLS if k in ("axis", "cylinder") else (k,)
    supports = [x for x in items if x["kind"] in WALLS and x["axis"] >= 0]
    walls = [x for x in supports if x["complete"]]
    rows = [x for x in items if x["kind"] in kinds and
            (k not in ("shaft", "hole", "axis") or x["complete"]) and
            all(x[a] == q[a] for a in ("axis", "sign") if a in q)
            and ("d" not in q or _near(x["d"], q["d"]))]
    if q.get("terminal") or q.get("flange"):
        rows = [x for x in rows if _end(x, box)]
    if q.get("flange"):
        rows = [x for x in rows if _flange(x, walls)]
    if q.get("central"):
        rows = _central(rows, walls, supports, box)
    if q.get("through"):
        rows = [x for x in rows if x["axis"] >= 0 and x["complete"] and
                all(_near(x["box"][j], box[j]) for j in (x["axis"], x["axis"]+3))]
    ring = any(a in q for a in ("ring", "pcd", "uniform"))
    if ring:
        rows = _rings(rows, supports, box, q)
    elif "point" in q:
        rows = [x for x in rows if _at(x, q["point"])]
    if "coords" in q:
        rows = [x for x in rows if all(_near(x["p"][XYZ.index(a)], v) for a, v in q["coords"].items())]
    if "ref" in q or prior is not None:
        ref = q.get("ref",{})
        refs = match(ref, items, box) if prior is None else prior
        if "count" in ref and len(refs) != ref["count"]:
            return []
        if q["relation"] == "coaxial":
            rows = [x for x in rows if any(x is not r and _coaxial(x, r) for r in refs)]
        else:
            ids = {i for r in refs for i in r["ids"]}
            edge_faces = {i for r in refs if r["kind"] in EDGES for i in r["adj"]}
            rows = [x for x in rows if ids.intersection(x["adj"]) or edge_faces.intersection(x["ids"])]
    if q.get("step"):
        stepped = []
        for x in rows:
            others = _steps(x, walls)
            if others and ("size" not in q or x in _size([x, *others], q["size"])):
                stepped.append(x)
        rows = stepped
    elif "size" in q:
        rows = _size(rows, q["size"])
    if rows and "extreme" in q:
        sign, letter = q["extreme"]
        i = XYZ.index(letter)
        value = (max if sign == "+" else min)(x["p"][i] for x in rows)
        rows = [x for x in rows if _near(x["p"][i], value)]
    if q.get("group") and "count" in q and "d" not in q:
        groups = defaultdict(list)
        for x in rows:
            groups[x["axis"], round(x["d"], 4)].append(x)
        hits = [g for g in groups.values() if len(g) == q["count"]]
        return [x for g in hits for x in g]
    return _axes(rows,box) if k=="axis" else rows
