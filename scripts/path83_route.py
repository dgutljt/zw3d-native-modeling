"""相切的直线与空间圆弧。每站用平行移动标架，不在反弯点翻转。"""
import math
import re


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _number(x, lo, hi, label):
    _check(type(x) in (int, float) and lo <= x <= hi,
           f"{label} 须为 {lo} 到 {hi} 的有限数")
    return float(x)


def _vector(a, label):
    _check(isinstance(a, (list, tuple)) and len(a) == 3, f"{label} 需要三个分量")
    return [_number(x, -10000, 10000, label) for x in a]


def _unit(a):
    length = math.hypot(*a)
    _check(length > 1e-9, "方向向量不能为零")
    return [x / length for x in a]


def _cross(a, b):
    x, y, z = a
    i, j, k = b
    return [y*k-z*j, z*i-x*k, x*j-y*i]


def _mix(a, x, b, y):
    return [x*i + y*j for i, j in zip(a, b)]


def _arc_point(p, n, d, radius, angle):
    # 2 sin²(t/2) keeps the small radial displacement of a shallow bend.
    offset = _mix(n, radius*math.sin(angle), d, 2*radius*math.sin(angle/2)**2)
    return _mix(p, 1, offset, 1)


def frames(origin, tangent, u, route):
    """以当前截面 u→v 为弯向角正向。段末的 mid 供原生三点圆弧使用。"""
    p = _vector(origin, "origin")
    n = _unit(_vector(tangent, "tangent"))
    u = _unit(_vector(u, "u"))
    _check(abs(math.fsum(x*y for x, y in zip(u, n))) <= 1e-7,
           "u 须垂直于起始切向 tangent")
    _check(type(route) is list and 1 <= len(route) <= 63, "route 需要 1 至 63 段")
    rows, names = [], set()

    def add(point, axis, width, length, name):
        _check(name not in names, f"截面引用重复 {name}")
        _check(len(rows) < 64, "路线含起点及细分站最多 64 站")
        names.add(name)
        normal = _unit(axis)
        height = _unit(_cross(normal, width))
        rows.append(dict(p=point, u=_cross(height, normal), v=height, n=normal,
                         s=length, ref=name))

    add(p, n, u, 0., "start")
    for i, seg in enumerate(route, 1):
        label = f"路线第 {i} 段"
        _check(type(seg) is dict and (("line" in seg) != ("arc" in seg)),
               label + " 需要 line 或 arc 二选一")
        ref = seg.get("ref", f"S{i}")
        _check(type(ref) is str and re.fullmatch(r"[\w.-]{1,64}", ref),
               label + " ref 仅支持 1 至 64 个文字、数字、下划线、横线或点")
        a = rows[-1]
        p, u, v, n, s = (a[k] for k in ("p", "u", "v", "n", "s"))
        if "line" in seg:
            _check(set(seg) <= {"line", "ref"}, label + " 直线含未知字段")
            length = _number(seg["line"], .01, 10000, label + " 直线长度")
            add(_mix(p, 1, n, length), n, u, s + length, ref)
            rows[-1]["mid"] = None
            continue

        _check(set(seg) <= {"arc", "steps", "ref"}, label + " 圆弧含未知字段")
        arc = seg["arc"]
        _check(type(arc) is list and len(arc) == 3, label + " arc 需要 [半径,转角,朝向角]")
        radius = _number(arc[0], .01, 10000, label + " 半径")
        turn = _number(arc[1], 0, 360, label + " 转角")
        _check(0 < turn < 360, label + " 转角须大于 0 且小于 360 度")
        azimuth = math.radians(_number(arc[2], -360, 360, label + " 朝向角"))
        steps = seg.get("steps", math.ceil(turn / 22.5))
        _check(type(steps) is int and 1 <= steps <= 63 and turn <= 45*steps,
               label + " steps 需要 1 至 63 的整数，每步最多转 45 度")
        sweep = math.radians(turn)
        _check(radius*sweep/steps >= .01 and 2*radius*math.sin(sweep/2) >= .01,
               label + " 弧长过短或弧端点过近")

        # d points to the arc centre. The binormal b stays fixed, and n and
        # d rotate together. Transport u by the same rotation, with no roll.
        c, h = math.cos(azimuth), math.sin(azimuth)
        d = _mix(u, c, v, h)
        b = _cross(n, d)
        for j in range(1, steps + 1):
            t = sweep*(j/steps)
            ct, st = math.cos(t), math.sin(t)
            axis = _mix(n, ct, d, st)
            width = _mix(_mix(d, ct, n, -st), c, b, -h)
            name = ref if j == steps else f"{ref}.{j}"
            add(_arc_point(p, n, d, radius, t), axis, width, s + radius*t, name)
        rows[-1]["mid"] = _arc_point(p, n, d, radius, sweep/2)
    return rows
