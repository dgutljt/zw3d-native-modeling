"""End-face hole layout in the same local U/V basis as the native cut."""
import math
from assembly import require
from flange_math96 import stations
from sketch88 import INK, FAINT, RULE, THROUGH


def data96(spec):
    base,*cuts=spec["operations"]
    if not cuts:
        return []
    holes=[dict(center=op["centers"][0],d=op["d"]) for op in cuts]
    start,end,i,j=stations(base["points"],holes)
    return [i+1,j+1,[[*h["center"],h["d"]] for h in holes]]


def append96(svg, rows, layout, radius, text, line):
    first,last,holes=layout
    def extent(i):
        a,b=rows[i-1],rows[i%len(rows)]
        require(a[0]==b[0],"请确认端面")
        return min(a[1],b[1]),max(a[1],b[1])
    a,b=extent(first)
    c,d=extent(last)
    inner,outer=max(a,c),min(b,d)
    n=len(holes)
    height=840+max(502,math.ceil(n/2)*23+104)
    svg[0]=svg[0].replace("1160 750",f"1160 {height}").replace('height="750"',f'height="{height}"')
    svg[2]=svg[2].replace('height="750"',f'height="{height}"')
    line("M40 744H1120")
    z0,z1=(rows[k-1][0] for k in (first,last))
    text(40,795,"端面孔位",25,bold=True)
    text(174,794,f"Z{z0:.12g} ～ {z1:.12g}　·　{n} 孔",17,THROUGH,bold=True)
    text(1120,794,"局部 U / V　·　mm",16,FAINT,"end")
    x0,y0=258,1050
    scale=187/radius
    def circle(x,y,r,tone,fill,dash="",title=""):
        label=f"<title>{title}</title>" if title else ""
        svg.append(f'<circle cx="{x:.8g}" cy="{y:.8g}" r="{r:.8g}" fill="{fill}" '
                   f'stroke="{tone}" stroke-width="1.5" stroke-dasharray="{dash or "none"}">{label}</circle>')
    circle(x0,y0,radius*scale,RULE,"none","4 3")
    circle(x0,y0,outer*scale,INK,"#e0f1f0")
    if inner:
        circle(x0,y0,inner*scale,INK,"white")
    line("M52 1050H466 M258 844V1256",FAINT,1,"6 4")
    text(479,1055,"U",15,FAINT)
    text(258,838,"V",15,FAINT,"middle")
    columns=2 if n>16 else 1
    step=math.ceil(n/columns)
    def write(col,y,items,tone,bold):
        x=517+310*col
        for i,(off,entry) in enumerate(zip((0,110,205,296),items)):
            text(x+off,y,entry,14,tone,"end" if i else "start",bold=bold)
    for k in range(columns):
        write(k,853,("孔","U","V","Ø"),FAINT,True)
    for k,(x,y,dia) in enumerate(holes):
        col,row=divmod(k,step)
        xx,yy=x0+scale*x,y0-scale*y
        rr=scale*dia/2
        label=f"孔{k+1} ({x:.12g},{y:.12g}) Ø{dia:.12g}"
        circle(xx,yy,rr,THROUGH,"white",title=label)
        if n<=16 and rr>9:
            text(xx,yy+4,str(k+1),12,THROUGH,"middle",bold=True)
        write(col,881+row*23,[str(k+1),*(f"{v:.10g}" for v in (x,y,dia))],INK,False)
    text(40,1302,"着色环为两端面的重合范围。孔号可悬停查看。",15,FAINT)
    line(f"M40 {height-26}H1120")
