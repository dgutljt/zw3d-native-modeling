"""Scale-true meridian diagram or a numeric seed for the offline editor."""
import json
import math
from pathlib import Path

from assembly import require
import lathe93
from sketch88 import _bounds, _edges, _n, INK, FAINT, RULE, THROUGH, BLIND

_TEMPLATE = Path(__file__).resolve().parent.parent/"assets"/"lathe.html"
_HOLES = b'<script type="application/json" id="holes96">[]</script>'
_FRAME = b'<script type="application/json" id="frame94">[]</script>'
_INITIAL = b'<script type="application/json" id="initial">null</script>'


def render(spec, *, html=False):
    lathe93.validate(spec)
    rows = spec["operations"][0]["points"]
    layout=None
    if len(spec["operations"])>1:
        from diagram96 import data96
        layout=data96(spec)
    if html:
        # validate() rejects non-finite data, text, booleans and unbound dimensions.
        require(all(abs(v)<=100000 and round(v,6)==v for p in rows for v in p),
                "交互画布只接受绝对值不超过 100000 且最多 6 位小数的坐标，请改用 SVG 核对")
        page = _TEMPLATE.read_bytes()
        require(page.count(_INITIAL)==1,"回转剖面页面缺少唯一的初始数据标记")
        data = json.dumps(rows,separators=(",",":"),allow_nan=False).encode("ascii")
        op=spec["operations"][0]
        if "origin" in op or "axis" in op:
            require(page.count(_FRAME)==1,"请使用匹配版本的回转画布")
            frame=[op.get("origin"),op.get("axis")]
            require(all(isinstance(v,list) and len(v)==3 and
                        all(type(x) in (int,float) and math.isfinite(x) for x in v) for v in frame),
                    "请核对回转基准和单位轴向")
            require(max(map(abs,frame[0]))<=100000 and abs(math.hypot(*frame[1])-1)<=1.e-8,
                    "回转基准须在坐标范围内，并提供单位轴向")
            length=math.hypot(*frame[1])
            frame=[frame[0],[round(x/length,12) for x in frame[1]]]
            raw=json.dumps(frame,separators=(",",":"),allow_nan=False).encode("ascii")
            page=page.replace(_FRAME,_FRAME.replace(b"[]",raw))
        if layout:
            require(page.count(_HOLES)==1,"请使用支持端面孔的回转画布")
            require(all(abs(x)<100000 and round(x,6)==x for h in layout[2] for x in h),
                    "端面孔画布最多 6 位小数，请改用 SVG 核对")
            raw=json.dumps(layout,separators=(",",":"),allow_nan=False).encode("ascii")
            page=page.replace(_HOLES,_HOLES.replace(b"[]",raw))
        return page.replace(_INITIAL,_INITIAL.replace(b"null",data))
    edges = _edges(rows)
    z0,r0,z1,r1 = _bounds(edges)
    r0 = max(0.,r0)
    length = z1-z0
    require(length>0 and r1>0,"剖面需要非零轴长和半径")
    scale = min(504/length,196/r1)
    cx,axis = 404,365
    left,right = cx-length*scale/2,cx+length*scale/2
    top,bore = axis-r1*scale,axis-r0*scale
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1160 750" width="1160" height="750" '
           'role="img" font-family="Microsoft YaHei,Noto Sans CJK SC,sans-serif">',
           '<title>回转剖面 · Z 与半径 R</title><desc>上半部是输入轮廓，下半部是绕 Z 轴的镜像。</desc>',
           '<rect width="1160" height="750" fill="white"/>']

    def text(x,y,value,size=15,color=INK,anchor="start",bold=False,halo=False):
        if halo:
            w = sum(1 if ord(c)>127 else .62 for c in value)*size
            a = x-(w/2 if anchor=="middle" else w if anchor=="end" else 0)
            svg.append(f'<rect x="{a-2:g}" y="{y-size:g}" width="{w+4:g}" height="{size+4}" rx="3" fill="white"/>')
        svg.append(f'<text x="{x:g}" y="{y:g}" text-anchor="{anchor}" font-size="{size}" '
                   f'font-weight="{600 if bold else 400}" fill="{color}">{value}</text>')

    def line(d,color=RULE,width=1,dash="none"):
        svg.append(f'<path d="{d}" stroke="{color}" stroke-width="{width}" stroke-dasharray="{dash}" '
                   'stroke-linecap="round" fill="none"/>')

    def xy(p):
        return left+(p.real-z0)*scale,axis-p.imag*scale

    def pos(p):
        return " ".join(f"{x:.13g}" for x in xy(p))

    line("M40 82H1120 M40 658H1120 M774 108V632")
    text(40,55,"回转剖面",27,bold=True)
    text(180,55,"局部 Z / R" if "axis" in spec["operations"][0] else "Z / R",19,THROUGH,bold=True)
    text(1120,54,f"轴向长 {_n(length)}　 最大外径 Ø{_n(2*r1)} mm",19,anchor="end")
    d = "M"+pos(edges[0].a)
    for e in edges:
        if e.center is None:
            d += " L"+pos(e.b)
        else:
            r = f"{e.r*scale:.13g}"
            d += f" A{r} {r} 0 {int(e.span>math.pi)} {int(e.sign<0)} "+pos(e.b)
    svg.append(f'<path d="{d} Z" transform="translate(0 {2*axis}) scale(1 -1)" '
               'fill="#f5f9fb" stroke="#93aebb" stroke-width="1.5" stroke-dasharray="6 5"/>')
    svg.append(f'<path d="{d} Z" fill="#e0eff2" stroke="{INK}" stroke-width="2.2" stroke-linejoin="round"/>')
    line(f"M51 {axis}H728",FAINT,1.3,"20 5 3 5")
    line(f"M719 {axis-4}L728 {axis}L719 {axis+4}",INK,1.6)
    text(737,axis+5,"+Z",15,bold=True)
    line("M62 576V620H106 M58 584L62 576L66 584 M98 616L106 620L98 624",INK,1.6)
    text(62,565,"+R",14,anchor="middle")
    text(113,625,"+Z",14)
    text(cx,621,f"Z  {_n(z0)} ～ {_n(z1)} mm",15,FAINT,"middle")

    # Overall dimensions use swept arc extrema, including those between sampled points.
    ydim = top-43
    line(f"M{left} {top-5}V{ydim-7} M{right} {top-5}V{ydim-7} M{left} {ydim}H{right}",FAINT)
    text(cx,ydim-10,"L "+_n(length),15,FAINT,"middle")
    ticks = [(left,ydim),(right,ydim)]
    for radius,y,side,x in ((r1,top,-1,left),(r0,bore,1,right)):
        if radius<=1.e-9:
            continue
        b = x+32*side
        line(f"M{x+6*side} {y}H{b+6*side} M{b} {y}V{axis}",FAINT)
        ticks.extend([(b,y),(b,axis)])
        caption = "R"+_n(radius)
        text(b+side*9,min(axis-10,(y+axis)/2+5),caption,min(15,110//len(caption)),
             FAINT,"end" if side<0 else "start",halo=True)
    for x,y in ticks:
        line(f"M{x-4} {y+4}l8 -8",FAINT,1.5)
    if axis-bore>74:
        text(cx,axis-40,"内腔",14,FAINT,"middle")
        line(f"M{cx} {axis-32}v22 m-4 -7l4 7 4 -7",FAINT,1.3)

    # The through-point always has the number of its arc's starting vertex.
    marks = []
    for i,p in enumerate(rows,1):
        for j in range(0,len(p),2):
            z,r = p[j:j+2]
            marks.append((i,j,z,r,*xy(complex(z,r))))
    def near_edge(u,v):
        # Preserve the outline even when the best spot for a label lies on a taper.
        p = complex(z0+(u-left)/scale,(axis-v)/scale)
        for e in edges:
            if e.center is None:
                q = e.a+e.unit*((p-e.a)/e.unit).real
            elif p!=e.center:
                q = e.center+(p-e.center)*e.r/abs(p-e.center)
            else:
                continue
            if abs(p-q)*scale<16 and e.has(q):
                return True
        return False

    placed = []
    for i,j,z,r,x,y in marks:
        color = BLIND if j else THROUGH
        kind = "弧经点" if j else "顶点"
        svg.append(f'<g><title>{kind}{i}　Z {z:.12g}　R {r:.12g}</title>')
        if j:
            svg.append(f'<path d="M{x:g} {y-6:g}l6 6 -6 6 -6 -6Z" fill="{color}" stroke="white"/>')
        else:
            svg.append(f'<circle cx="{x:g}" cy="{y:g}" r="4.7" fill="{color}" stroke="white"/>')
        sx,sy = (1 if x>=cx else -1),(1 if y>(top+bore)/2 else -1)
        for dx,dy in ((19,18),(0,22),(24,0),(-18,18),(18,-18),(0,-22),(-24,0),(-18,-18)):
            u,v = x+dx*sx,y+dy*sy
            if not left-20<=u<=right+20 or v<ydim+14 or abs(v-axis)<13:
                continue
            if (any(abs(u-a)<42 and abs(v-b)<20 for a,b in placed)
                    or any(abs(u-a)<23 and abs(v-b)<15 for *_,a,b in marks)
                    or near_edge(u,v)):
                continue
            text(u,v+5,("经" if j else "顶")+str(i),13,color,"middle",True,True)
            placed.append((u,v))
            break
        svg.append("</g>")

    text(805,125,"剖面坐标",19,bold=True)
    text(1120,124,f"{len(rows)} 顶点　{len(marks)-len(rows)} 弧",14,FAINT,"end")
    for x,label,align in ((805,"点号","start"),(987,"Z","end"),(1120,"半径 R","end")):
        text(x,160,label,14,FAINT,align)
    for k,(i,j,z,r,_,_) in enumerate(marks[:13]):
        y = 195+31*k
        line(f"M805 {y-22}H1120")
        text(805,y,("经" if j else "顶")+str(i),15,BLIND if j else THROUGH,bold=True)
        text(987,y,f"{z:.12g}",14,anchor="end")
        text(1120,y,f"{r:.12g}",14,anchor="end")
    if len(marks)>13 or len(placed)<len(marks):
        text(805,619,"密集处可悬停查点，表中最多列 13 项",14,FAINT)
    else:
        note = "最低半径 R"+_n(r0) if r0>1.e-9 else "剖面抵达回转轴"
        text(805,619,note+"　向轴线为内侧",14,FAINT)
    text(40,706,"● 顶点",15,THROUGH,bold=True)
    text(136,706,"◆ 弧经点沿用起点编号",15,BLIND,bold=True)
    text(352,706,"虚线为镜像，坐标与尺寸单位均为 mm",15,FAINT)
    text(1120,706,"上图为基体，孔位见下图" if layout else "仅供剖面核对",15,FAINT,"end")
    if layout:
        from diagram96 import append96
        append96(svg,rows,layout,r1,text,line)
    svg.append("</svg>")
    return "".join(svg).encode("utf8")
