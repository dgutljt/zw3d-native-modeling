"""Static local U/V preview of one resolved profile. No files or external assets."""
import math

from assembly import require
from profile87_outline import Edge


INK, FAINT, RULE = "#16364b", "#536f80", "#d4e1e7"
THROUGH, BLIND = "#006d71", "#a35714"


def _number(x):
    require(type(x) in (int, float) and abs(x) <= 1.e9, "轮廓预览需要有限的毫米数值")
    return x


def _edges(points):
    require(3 <= len(points) <= 128 and all(len(p) in (2, 4) for p in points), "轮廓顶点无效")
    def xy(p):
        return complex(_number(p[0]), _number(p[1]))
    return [Edge(xy(a), xy(b), xy(a[2:]) if len(a) == 4 else None)
            for a, b in zip(points, points[1:]+points[:1])]


def _bounds(edges):
    # Include cardinal extrema on each actual sweep, not the full parent circle.
    pts = [e.a for e in edges]
    for e in edges:
        if e.center is not None:
            pts.extend(e.center+e.r*z for i, z in enumerate((1, 1j, -1, -1j))
                       if e.offset(i*math.pi/2) <= e.span)
    us, vs = [p.real for p in pts], [p.imag for p in pts]
    return min(us), min(vs), max(us), max(vs)


def _n(x):
    return f"{x:.7g}" if abs(x) > 1.e-9 else "0"


def _interior_label(edges,box,scale):
    from profile87_outline import _inside, _hit
    x,y,u,v = box
    a,b = 20/scale,12/scale
    if u-x<=2*a or v-y<=2*b:
        return None
    for fx,fy in ((.5,.5),(.25,.5),(.75,.5),(.5,.25),(.5,.75),(.25,.25),(.75,.75)):
        p = complex(x+fx*(u-x),y+fy*(v-y))
        if _inside(p,edges):
            q = [p+complex(dx,dy) for dx,dy in ((-a,-b),(a,-b),(a,b),(-a,b))]
            if not any(_hit(Edge(s,t),e) for s,t in zip(q,q[1:]+q[:1]) for e in edges):
                return p


def render(spec, *, interactive=False):
    """Accept design.resolve(doc) for profile87 or dxf88, never interpolate source text."""
    ops = spec.get("operations", ())
    require(1 <= len(ops) <= 65 and ops[0].get("kind") == "plane_extrude"
            and not ops[0].get("cut"), "请指定单个已解析的拉伸轮廓")
    base = ops[0]
    t = _number(base["length"])
    outer = _edges(base["points"])
    u0, v0, u1, v1 = _bounds(outer)
    w, h = u1-u0, v1-v0
    require(min(w, h, t) > 0, "轮廓宽、高和厚度须为正数")
    s = min(580/w, 442/h)
    left, top = 405-w*s/2, 366-h*s/2
    right, bottom = left+w*s, top+h*s
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="720" '
           'viewBox="0 0 1120 720" font-family="Microsoft YaHei, Noto Sans CJK SC, sans-serif">',
           '<title>局部轮廓预览</title><rect width="1120" height="720" fill="white"/>']

    def text(x, y, value, size=16, color=INK, anchor="start", bold=False):
        svg.append(f'<text x="{x:g}" y="{y:g}" text-anchor="{anchor}" font-size="{size}" '
                   f'font-weight="{600 if bold else 400}" fill="{color}">{value}</text>')

    def path(d, color=RULE, fill="none", width=1):
        svg.append(f'<path d="{d}" stroke="{color}" stroke-width="{width}" '
                   f'stroke-linejoin="round" fill="{fill}"/>')

    def screen(p):
        return left+(p.real-u0)*s, bottom-(p.imag-v0)*s

    def draw(edges, color, fill):
        def pos(p):
            return " ".join(f"{x:.13g}" for x in screen(p))
        d = "M"+pos(edges[0].a)
        for e in edges:
            if e.center is None:
                d += " L"+pos(e.b)
            else:
                r = f"{e.r*s:.13g}"
                d += f" A{r} {r} 0 {int(e.span > math.pi)} {int(e.sign < 0)} "+pos(e.b)
        path(d+" Z", color, fill, 2)

    path("M40 84H1080 M40 656H1080 M754 110V630")
    text(40, 55, "局部轮廓", 26, INK, bold=True)
    text(178, 54, "U / V", 19, THROUGH, bold=True)
    text(1080, 53, f"外形 {_n(w)} × {_n(h)}　厚度 {_n(t)} mm", 19, INK, "end")
    # Overall dimensions outside the drawing. Keep numerals upright.
    a, b = top-30, left-32
    path(f"M{left} {top-6}V{a-6} M{right} {top-6}V{a-6} M{left} {a}H{right} "
         f"M{left-6} {top}H{b-6} M{left-6} {bottom}H{b-6} M{b} {top}V{bottom}", FAINT)
    for x, y in ((left, a), (right, a), (b, top), (b, bottom)):
        path(f"M{x-4} {y+4}l8 -8", FAINT, width=1.6)
    text(405, a-8, _n(w), 15, FAINT, "middle")
    text(b-10, 372, _n(h), min(14, 102//len(_n(h))), FAINT, "end")
    path("M56 574V616H98 M51 582L56 574L61 582 M90 611L98 616L90 621", INK, width=1.6)
    text(56, 564, "V", 14, INK, "middle")
    text(106, 621, "U", 14)
    draw(outer, INK, "#e0eef4")

    rows, marks, entries = [], [], []
    holes = groups = slots = windows = pockets = bores = 0
    for idx,op in enumerate(ops[1:],1):
        require(op.get("normal") == base["normal"] and op.get("x_axis") == base["x_axis"],
                "轮廓切削须使用同一局部方向")
        if interactive:
            svg.append(f'<g data-part="{idx}">')
        if op["kind"] == "plane_holes":
            groups += 1
            d, centers = _number(op["d"]), op["centers"]
            holes += len(centers)
            require(d > 0 and centers, "通孔数量或直径无效")
            label = f"孔{groups}"
            cb = op.get("counterbore")
            if cb:
                bore_d,depth = _number(cb["d"]),_number(cb["depth"])
                require(bore_d>d and 0<depth<t, "平底沉孔尺寸无效")
                bores += len(centers)
            for u, v in centers:
                x, y = screen(complex(_number(u), _number(v)))
                if cb:
                    svg.append(f'<circle cx="{x:.13g}" cy="{y:.13g}" r="{s*bore_d/2:.13g}" '
                               f'fill="#ffe5c5" stroke="{BLIND}" stroke-width="2"/>')
                svg.append(f'<circle cx="{x:.13g}" cy="{y:.13g}" r="{s*d/2:.13g}" '
                           f'fill="white" stroke="{THROUGH}" stroke-width="2"/>')
                marks.append((label, x, y, s*d, s*d, THROUGH))
            size = ("Ø"+_n(d)) if len(centers)==1 else f"{len(centers)} × Ø{_n(d)}"
            if cb:
                size += " / Ø"+_n(bore_d)
            rows.append((label, size, "沉深 "+_n(depth) if cb else "贯通",
                         centers[0] if len(centers)==1 else None, BLIND if cb else THROUGH))
        else:
            require(op["kind"] == "plane_extrude" and op.get("cut"), "只支持轮廓内的切削")
            edges = _edges(op["points"])
            x0, y0, x1, y1 = _bounds(edges)
            center = ((x0+x1)/2, (y0+y1)/2)
            # Floors are located relative to the stock, including on inclined planes.
            floor = sum((_number(q)-_number(p))*_number(n) for p, q, n in
                        zip(base["origin"], op["origin"], base["normal"]))
            require(floor < t, "盲槽或凹腔深度无效")
            blind = floor > 1.e-7
            color = BLIND if blind else THROUGH
            draw(edges, color, "#ffe5c5" if blind else "white")
            extent = "深 "+_n(t-floor) if blind else "贯通"
            kind = op.get("profile_cut")
            if kind in ("window","pocket"):
                require(blind==(kind=="pocket"), "内轮廓切深类型不符")
                if blind:
                    pockets += 1
                    label = f"腔{pockets}"
                else:
                    windows += 1
                    label = f"窗{windows}"
                size = f"{len(edges)} 边 · {sum(e.center is not None for e in edges)} 弧"
                # Use the first vertex as the identifying dimension. A bbox centre
                # may be outside a concave cut, so test a few text locations.
                anchor = _interior_label(edges,(x0,y0,x1,y1),s)
                if anchor is not None:
                    marks.append((label,*screen(anchor),44,28,color))
                center = op["points"][0][:2]
            else:
                require(not kind and len(edges)==4, "请明确标记开窗或凹腔")
                slots += 1
                label = f"槽{slots}"
                a,b,c,_=edges
                width=abs(b.b-b.a)
                axis=a.b-a.a
                length=abs(axis)+width
                angle=math.degrees(math.atan2(axis.imag,axis.real))
                size = f"{_n(length)} × {_n(width)}"+(f"  {_n(angle)}°" if abs(axis.real*axis.imag)>1e-7 else "")
                marks.append((label, *screen(complex(*center)), (x1-x0)*s if abs(axis.imag)<1.e-7 else width*s,
                              (y1-y0)*s if abs(axis.real)<1.e-7 else width*s, color))
            rows.append((label,size,extent,center,color))
        require(holes+slots+windows+pockets<=64, "最多64处孔、槽、窗和腔")
        if interactive:
            svg.append("</g>")
            entries.append(rows[-1][:4])

    # Text only inside a sufficiently large cut. Never paint over small geometry.
    shown = set()
    for label, x, y, dw, dh, color in marks:
        if dw >= (34 if len(label)==2 else 42) and dh >= 26:
            text(x, y+5, label, 14, color, "middle", True)
            shown.add(label)
        elif label.startswith("孔") and min(dw,dh)>=19 and len(label)<=3:
            text(x, y+3.5, label[1:], 10, color, "middle", True)
            shown.add(label)
    stats = f"{holes} 孔　{slots} 槽"
    if windows or pockets:
        stats += f"　{windows} 窗　{pockets} 腔"
    if interactive:
        svg.append("</svg>")
        return "".join(svg), entries, stats
    text(786, 130, "切口明细", 19, INK, bold=True)
    text(1080, 130, stats, 14, FAINT, "end")
    if not rows:
        text(786, 184, "无孔槽", 16, FAINT)
    for i, (label, size, depth, center, color) in enumerate(rows[:7]):
        y = 176+64*i
        path(f"M786 {y-25}H1080")
        text(786, y, label, 16, color, bold=True)
        text(841, y, size, min(16, 228//len(size)), INK)
        text(1080, y, depth, min(15, 150//len(depth)), color, "end")
        coords = f"U {_n(center[0])}　V {_n(center[1])}" if center else "同组通孔共用编号"
        if label.startswith(("窗","腔")):
            coords = "起点 "+coords
        text(841, y+23, coords, min(14,352//len(coords)), FAINT)
    if len(rows)>7:
        text(786, 625, f"另有 {len(rows)-7} 组切口，图中保留全部轮廓", 14, FAINT)
    note = "小尺寸处省略编号" if len(shown)<len(rows) else "局部坐标与尺寸单位均为 mm"
    if bores:
        note += f"　含 {bores} 个平底沉孔"
    text(40, 694, note, 14, FAINT)
    text(1080, 694, "仅供轮廓核对，不能用于加工或量测", 14, FAINT, "end")
    svg.append("</svg>")
    return "".join(svg).encode("utf-8")
