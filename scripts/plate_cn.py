"""Small, fully consumed dimension clauses for a flange or a drilled rectangular plate."""
import math
import re
from assembly import require

NUM=r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
LEAD=(r"^(?:麻烦|请)?(?:帮我|给我|替我)?(?:做|画|建|生成|制作|创建|新建)(?:一个|一块|一片|个|块|片)?"
      r"(?:(?:名为|叫)([\w-]{1,40}?)的)?(法兰盘|法兰|圆盘|底板|方板|矩形板|安装板)")
DIA=r"(?:直径|[ΦφØø⌀])?"
XY=rf"\(({NUM}),({NUM})\)"
RING=(rf"(?:在)?(?:[Pp][Cc][Dd]=?|(?:直径)?(?:为)?[ΦφØø⌀]?)({NUM})(?:的)?(?:分度圆|节圆|孔距圆)?(?:上)?"
      rf"(?:均布|等分|等距布置)(\d+)(?:个|处)?{DIA}({NUM})(?:的)?通孔(?:,?(?:起始角|首孔角|起角)(?:为)?([+-]?{NUM})(?:度|°))?")
COUNTER=rf"(?:从)?(上|下)(?:面|端面|表面)(?:开|做|加)?沉孔{DIA}({NUM})(?:,)?深(?:度)?({NUM})"


def parse(text):
    """Return None when the caller should try the shaft/query/edit parser instead."""
    raw=re.sub(r"\s+","",text.strip()).replace("（","(").replace("）",")")
    start=re.match(LEAD,raw)
    if not start:return None
    require(len(text)<=2048 and "--" not in text, "请只给零件尺寸和工序")
    raw=re.sub(r"(?<=\d)(?:毫米|mm)", "", raw[start.end():],flags=re.I)
    raw=raw.replace("，",",").replace("；",";").replace("。",";").strip(";,：:")
    round_part=start[2] in {"法兰","法兰盘","圆盘"}
    fields={"name":start[1]} if start[1] else {}
    groups=[]
    def put(k,v):
        require(k not in fields, "名称、材料或尺寸重复，请只给一组确定值")
        fields[k]=v
    # Keep coordinates and hole qualifiers attached to their respective operation.
    clauses=re.split(r";|,(?![\d.]+\)|(?:起始角|首孔角|起角|深度?|[(]))",raw)
    for s in clauses:
        if not s:continue
        m=re.fullmatch(r"(?:命名为|叫|名称为|名称)([\w-]{1,40})",s)
        if m:
            put("name",m[1])
            continue
        m=re.fullmatch(r"(?:材料|材质)(?:为)?([\w#-]{1,40})",s)
        if m:
            require(not re.search(r"孔|外径|厚|深|均布|倒角|圆角|键槽|忽略|生成|不要|改成",m[1]),"请将材料与工序用逗号隔开")
            # Preserve internal spaces in the supplied alloy/heat-treatment label.
            label=re.search(r"(?:材料|材质)\s*(?:为)?\s*([^,，;；。\n]+)",text)
            value=label[1].strip() if label else m[1]
            require(re.sub(r"\s+","",value)==m[1],"材料牌号有歧义")
            put("material",value)
            continue
        m=re.fullmatch(RING,s)
        if m:
            require(round_part,"底板请明确每个孔的中心坐标")
            require(re.search(r"PCD|直径|分度圆|节圆|孔距圆|[ΦφØø⌀]",s.split("均布")[0],re.I),
                    "请指定分度圆直径")
            pcd,count,d,angle=float(m[1]),int(m[2]),float(m[3]),float(m[4] or 0)
            require(2<=count<=160 and pcd>0,"圆周均布须给分度圆直径和 2 至 160 个孔")
            centers=[[pcd/2*fn(math.radians(angle+360*i/count)) for fn in (math.cos,math.sin)] for i in range(count)]
            groups.append(dict(centers=centers,d=d))
            continue
        m=re.fullmatch(rf"(?:在)?({XY}(?:[、,]?{XY})*)(?:处)?(?:各)?(?:打|开|钻|做){DIA}({NUM})(?:的)?通孔",s)
        if m:
            require(not round_part,"圆盘请给分度圆、数量及孔径")
            centers=[list(map(float,pair)) for pair in re.findall(XY,m[1])]
            groups.append(dict(centers=centers,d=float(m.groups()[-1])))
            continue
        m=re.fullmatch(COUNTER,s)
        if m:
            require(groups and "counter" not in groups[-1],"请先说明对应的通孔组，再给沉孔的面、直径和深度")
            groups[-1]["counter"]=(m[1],float(m[2]),float(m[3]))
            continue
        if not round_part and (m:=re.fullmatch(rf"({NUM})[xX×]({NUM})[xX×]({NUM})",s)):
            for key,val in zip(("L","W","H"),m.groups()):put(key,float(val))
            continue
        if round_part and (m:=re.fullmatch(rf"{DIA}({NUM})[xX×]({NUM})",s)):
            put("D",float(m[1]))
            put("H",float(m[2]))
            continue
        patterns=[("H","厚度|厚|板厚")]
        patterns+=([("D","外径|直径"),("B","中心通孔|中心孔|内径")] if round_part else
                   [("L","长度|长"),("W","宽度|宽"),("R","四角圆角|四角R|四角半径")])
        while s:
            for key,pat in patterns:
                m=re.match(rf"(?:{pat})(?:为|=)?{DIA}({NUM})",s)
                if m:
                    put(key,float(m[1]))
                    s=s[m.end():]
                    break
            else:raise ValueError("请核对这段尺寸或工序 “"+s[:52]+"”，孔位和加工面请写清")
    h=fields.get("H")
    require(h and h>0,"请指定正厚度，单位 mm")
    if round_part:
        d,b=fields.get("D"),fields.get("B",0)
        require(d and d>b>=0,"请核对外径与中心孔直径")
        ops=[dict(kind="cylinder",base=[0,0,0],d=d,length=h)]
        if "B" in fields:
            require(b>0,"中心孔直径应大于零")
            ops.append(dict(kind="bore",variable="CenterD",base=[0,0,-1],d=b,length=h+2))
    else:
        l,w,r=fields.get("L"),fields.get("W"),fields.get("R",0)
        require(l and w,"请给底板长、宽")
        ops=[dict(kind="box",min=[0,0,0],size=[l,w,h],radius=r)]
    limits=[]
    for group in groups:
        centers,diam=group["centers"],group["d"]
        sizes=[(diam,-1,h+2)]
        if "counter" in group:
            side,outer,deep=group["counter"]
            require(outer>diam and 0<deep<h,"沉孔直径应大于通孔，深度应小于板厚")
            sizes.append((outer,h-deep if side=="上" else -1,deep+1))
        rad=sizes[-1][0]/2
        for x,y in centers:
            if round_part:
                distance=math.hypot(x,y)
                fits=distance+rad<d/2 and distance-rad>b/2
            else:
                fits=(rad<x<l-rad and rad<y<w-rad and
                      (not r or math.hypot(max(r-x,x-l+r,0),max(r-y,y-w+r,0))+rad<r
                       or (r<=x<=l-r or r<=y<=w-r)))
            require(fits,"孔碰到零件边界或中心孔，请核对孔位")
            require(all(math.hypot(x-u,y-v)>rad+other for u,v,other in limits),"孔位有重叠或相切")
            limits.append((x,y,rad))
        ops.extend(dict(kind="hole_group",d=size,centers=centers,z=z,length=depth) for size,z,depth in sizes)
    return dict(name=fields.get("name",start[2]),material=fields.get("material","待定"),operations=ops)
