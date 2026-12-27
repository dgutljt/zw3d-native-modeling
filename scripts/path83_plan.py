"""路径壳体设计记录。所有长度均为 mm，角度为度。"""
from copy import deepcopy
import math
import re

from path83_route import frames

DIMS = ("wall", "rim", "depth", "bolt", "ribLen", "ribHeight", "ribThick")
KEYS = set(DIMS) | {"origin", "tangent", "u", "route", "sections", "roll"}
TERMS = dict(zip(("壁厚", "法兰宽", "法兰厚", "孔径", "筋长", "筋高", "筋厚"), DIMS))


def require(test, message):
    if not test:
        raise ValueError(message)


def valid(v, lo=.1, hi=10000):
    return type(v) in (float, int) and lo <= v <= hi


def change(original, text):
    """A revision is cumulative. Do not mutate an earlier saved design."""
    d = deepcopy(original)
    seen = set()
    num = r"-?\d+(?:\.\d+)?"
    label = "|".join(TERMS) + r"|入口扭角|出口扭角|第[1-9]\d*(?:弯半径|弯角|弯朝向|直段长)"
    require(not re.search(r"[\d.]\s+[\d.]", text), "尺寸数字中不可夹空格")
    words = re.sub(r"(?<=\d)(?:毫米|mm)(?![\d.])", "", re.sub(r"\s+", "", text), flags=re.I)
    for field in re.split("[,，;；、]", words):
        item = re.fullmatch(rf"({label})(?:(?:从)?({num})(?:改为|改成)|改为|改成|=|(增加|减少|加|减))?({num})", field)
        require(item, f"未识别改型项 {field[:32]}。例：壁厚改为4，第1弯半径增加10")
        key, old, op, raw = item.groups()
        require(key not in seen, "同版重复指定 " + key)
        seen.add(key)
        value = float(raw)
        if key in TERMS:
            obj, k = d, TERMS[key]
        elif key in ("入口扭角", "出口扭角"):
            obj, k = d.setdefault("roll", {}), ("start" if key == "入口扭角" else "end")
        else:
            m = re.fullmatch(r"第([1-9]\d*)(弯半径|弯角|弯朝向|直段长)", key)
            require(m, "未识别改型项 " + key)
            kind = "line" if m[2] == "直段长" else "arc"
            segments = [s for s in d["route"] if kind in s]
            require(int(m[1]) <= len(segments), "路线中无 " + key)
            seg = segments[int(m[1])-1]
            if kind == "line":
                obj, k = seg, "line"
            else:
                obj, k = seg["arc"], ("弯半径", "弯角", "弯朝向").index(m[2])
        if old is not None:
            require((type(obj) is list or k in obj) and math.isclose(obj[k], float(old), rel_tol=0, abs_tol=1e-9),
                    key+" 的原值不符，请核对当前尺寸")
        if op:
            require(value > 0 and (type(obj) is list or k in obj), "增减需原值和正数")
            value = obj[k] + (-value if "减" in op else value)
        obj[k] = value
    return d


def route_text(text):
    out = []
    for item in text.replace("；", ";").split(";"):
        part = item.strip().upper().replace("，", ",")
        require(part.startswith(("L", "A")), "路线用 L长度 或 A半径,转角,朝向角，分号分隔")
        values = [float(k) for k in part[1:].split(",")]
        if part.startswith("L"):
            require(len(values) == 1, "直段需要一个长度")
            out.append({"line": values[0]})
        else:
            out.append({"arc": values})
    return out


def _shape(value):
    require(type(value) is list and len(value) in (1, 2, 3) and all(valid(x) for x in value),
            "截面指定 [直径]、[宽,高] 或 [宽,高,圆角半径]")
    if len(value) == 3:
        require(2*value[2]+.1 <= min(value[:2]), "圆角相交或直边过短")
    return value


def _ports(d, route):
    wall, rim, depth, bolt, length, height, thick = [d[k] for k in DIMS]
    require(valid(wall) and all(v == 0 and type(v) in (int, float) or valid(v) for v in
                                [rim, depth, bolt, length, height, thick]), "壁厚、法兰、孔或筋尺寸无效")
    if not depth:
        require(not any([rim, bolt, length, height, thick]), "无端法兰时，法兰、孔和筋尺寸均须为 0")
        return 0.
    require(rim > wall and (not bolt or bolt+2*wall < rim), "法兰带宽不足，检查壁厚和孔边距")
    require(not any([length, height, thick]) or
            (length and thick and 0 < height < rim-wall), "三项筋尺寸须同时给出且筋高小于法兰宽减壁厚")
    pad = depth/2 + length
    for i, key in [(0, "start"), (-1, "end")]:
        require(route[i].get("line", 0) > (2 if len(route) == 1 else 1)*pad+.1,
                "带法兰的首末直段需留出法兰半厚、筋长及过渡距离")
        a = d["sections"][key]
        if length:
            if len(a) == 1:
                outer = a[0]/2+wall
                require(math.hypot(outer-wall/2, thick/2) < outer, "圆端筋脚未压入外壁")
                require(thick+bolt < (a[0]+rim)/math.sqrt(2), "筋与法兰孔重叠")
            else:
                r = a[2] if len(a) == 3 else 0
                require(thick < a[1]-2*r, "筋厚超出截面直边")
                if bolt and r:
                    require(thick+bolt < a[1]-2*r+math.sqrt(2)*(r+rim/2), "筋与法兰孔重叠")
    return pad


def _station(rows, side, pad):
    # Lock port size and roll up to a station on the straight section.
    j = 0 if side == 0 else -1
    edge = rows[j]
    sign = 1 if j == 0 else -1
    offset = sign*pad
    p = [x+offset*n for x, n in zip(edge["p"], edge["n"])]
    station = {k: edge[k] for k in ("u", "v", "n")}
    station.update(p=p, s=edge["s"]+offset, ref="@in" if side == 0 else "@out")
    rows.insert(1 if j == 0 else len(rows)-1, station)


def _interpolate(rows, idx, values, shape):
    # end is a stable alias for the last route station.
    points = sorted((idx[name], v) for name, v in values.items())
    require(len({k for k, _ in points}) == len(points), "末站重复绑定，请使用 end")
    result = [None]*len(rows)
    for (i, a), (j, b) in zip(points, points[1:]):
        result[i], result[j] = a, b
        if shape:
            # A mixed circle/rectangle pair has four matched seams. Intermediate
            # stations keep the rectangular type until the adjacent circle.
            if len(a) != len(b):
                a, b = a[:2] if len(a) == 2 else a*2, b[:2] if len(b) == 2 else b*2
        for k in range(i+1, j):
            f = (rows[k]["s"]-rows[i]["s"])/(rows[j]["s"]-rows[i]["s"])
            result[k] = ([x+(y-x)*f for x, y in zip(a, b)] if shape else a+(b-a)*f)
    return result


def profiles(d):
    require(type(d) is dict and KEYS-{"roll"} <= set(d) <= KEYS, "请按 path83.json 给出完整参数，无多余字段")
    route = d["route"]
    rows = frames(d["origin"], d["tangent"], d["u"], route)
    refs = {r["ref"] for r in rows}
    require("end" not in refs or rows[-1]["ref"] == "end", "end 只可命名末站")
    refs.add("end")
    sections = d["sections"]
    roll = d.get("roll", {})
    require(type(sections) is dict and {"start", "end"} <= set(sections) <= refs,
            "sections 必须绑定 start 和 end，各中间截面引用已命名路线站")
    require(type(roll) is dict and set(roll) <= refs and all(valid(v, -360, 360) for v in roll.values()),
            "roll 需绑定有效站名，角度为 -360 至 360")
    sizes = {k: _shape(v) for k, v in sections.items()}
    require(len({len(a) == 3 for a in sizes.values()}) == 1, "圆角矩形须全程采用相同的八段轮廓")
    angles = {"start": 0, "end": 0, **roll}
    pad = _ports(d, route)
    if pad:
        for side, (name, key) in enumerate([("@in", "start"), ("@out", "end")]):
            _station(rows, side, pad)
            sizes[name], angles[name] = sizes[key], angles[key]
    require(len(rows) <= 64, "含法兰过渡站最多 64 站")
    idx = {r["ref"]: i for i, r in enumerate(rows)}
    idx["end"] = len(rows)-1
    series = _interpolate(rows, idx, sizes, True)
    twists = _interpolate(rows, idx, angles, False)
    envelope = []
    for i, (row, a, angle) in enumerate(zip(rows, series, twists)):
        w, h = a[0], a[0] if len(a) == 1 else a[1]
        r = a[2] if len(a) == 3 else 0
        t = math.radians(angle)
        x, y = math.cos(t), math.sin(t)
        u, v = row["u"], row["v"]
        row.update(u=[x*l+y*m for l, m in zip(u, v)], v=[x*m-y*l for l, m in zip(u, v)],
                   w=w, h=h, r=r, circle=len(a) == 1, roll=angle)
        if i:
            require(abs(angle-twists[i-1]) <= 45, "相邻截面扭角差大于 45°，请增加采样或过渡站")
        envelope.append((w/2 if len(a) == 1 else math.hypot(w/2-r, h/2-r)+r)+d["wall"])
    first = 0
    for seg, last in zip(route, (i for i, row in enumerate(rows) if "mid" in row)):
        if "arc" in seg:
            require(seg["arc"][0] > max(envelope[first:last+1]), "弯曲半径须大于该段外截面的包络半径")
        first = last
    # Reject loops where distant centreline stations intersect the bore.
    for i, a in enumerate(rows):
        for b in rows[i+2:]:
            limit = (min(a["w"], a["h"])+min(b["w"], b["h"]))/2
            require(b["s"]-a["s"] < 2*limit or math.dist(a["p"], b["p"]) > limit,
                    "相隔较远的路线站过近，检查路径折返和自交")
    return rows
