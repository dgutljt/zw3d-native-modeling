"""Infer a planar, stepped-bore helical wheel from dimensioned PDF views.

Only the supported cross-section topology is accepted. No stored outlines or
part-specific XY locations. Use view anchors, dimension order and independent
vector radii to distinguish fit, relief, tooth circles and the hole PCD.
"""
import math
import re
from assembly import require


def one(rows,what):
    found=list(rows)
    require(len(found)==1,f"{what} 需唯一，找到 {len(found)} 项，请核对原图")
    return found[0]


def mid(r,i):
    b=r["bbox_pt"]
    return (b[i]+b[i+2])/2


def clean(s):
    return re.sub(r"\s+","",s)


def read(v):
    facts={}
    def use(k,r,val=None):
        value=r.get("value") if val is None else val
        require(value is not None,"缺少标注 "+k)
        facts[k]=dict(value=value,ids=r.get("ids") or [r.get("id")],text=r["text"],box=r.get("bbox_pt"))
        if r.get("tolerance"):facts[k]["tolerance"]=r["tolerance"]
        return value
    table=one((t for t in v["tables"] if any("法向模数" in r["name"] for r in t["rows"])),"圆柱齿轮参数表")
    rows=table["rows"]
    def tab(key):
        return one((r for r in rows if clean(r["name"]).startswith(key)),key)
    for k,n in [("mn","法向模数"),("teeth","齿数"),("alpha","法向压力角"),("beta","分度圆螺旋角"),
                ("shift","法向变位系数"),("pitch","分度圆直径"),("base","基圆直径"),("root","齿根圆直径"),
                ("lead","导程"),("span_count","公法线跨齿数")]:
        use(k,tab(n))
    beta=tab("分度圆螺旋角")
    direction=one(re.findall("[左右]旋",beta["text"]),"齿向")
    use("hand",beta,direction)
    co=tab("齿顶高系数")
    hs=re.fullmatch(r"([0-9.]+)/([0-9.]+)",clean(co["text"]))
    require(hs,"齿顶高与顶隙系数需用 / 分隔")
    use("ha",co,float(hs[1]));use("clearance",co,float(hs[2]))
    for k,name in [("span_range","公法线长度"),("sn_range","法向齿厚")]:
        r=tab(name)
        require(("主控" if k=="span_range" else "参考") in r["name"],"需确认公法线主控、法向齿厚参考")
        require(len(r.get("limits",[]))==2,"缺少 "+name+" 上下限")
        use(k,r,r["limits"])
    page=table.get("page",v["pages"][0]["page"])
    notes=[r for r in v["records"] if r["page"]==page]
    def title(token):
        return one((r for r in notes if token in clean(r["text"])),token)
    anchors={k:title(t) for k,t in [("tap","螺纹盲孔"),("pin","配铰盲孔"),("land","定位止口")]}
    ordered=sorted(anchors,key=lambda k:mid(anchors[k],0))
    floor=min(mid(r,1) for r in anchors.values())
    barrier=table["bbox_pt"][0]
    require(max(mid(r,1) for r in anchors.values())-floor<35 and
            all(mid(r,0)<barrier for r in anchors.values()),"需确认三幅详图在主视区下方同一行")
    def region(r):
        if mid(r,0)>=barrier:return "notes"
        if mid(r,1)<floor-5:return "main"
        return min(ordered,key=lambda k:abs(mid(r,0)-mid(anchors[k],0)))
    def find(where,kind):
        return [r for r in notes if r.get("kind")==kind and region(r)==where]
    def measured(where,kind,k):
        return use(k,one(find(where,kind),k))
    th=one(find("main","thread"),"螺纹孔引线")
    detail=one(find("tap","thread"),"详图螺纹规格")
    require(all(th.get(k) is not None and th[k]==detail.get(k) for k in ("value","pitch","fit","count")),
            "详图与端视图螺纹规格不一致")
    use("tap_d",th);use("thread_pitch",th,th["pitch"]);use("tap_count",th,th["count"])
    use("thread_fit",th,th["fit"])
    pin=one((r for r in find("main","diameter") if r.get("count")),"配铰引线")
    use("pin_count",pin,pin["count"])
    pin_d=measured("pin","diameter","pin_d")
    require(pin_d==pin["value"],"详图与端视图配铰直径冲突")
    measured("tap","diameter","minor")
    measured("pin","number","pin_depth")
    measured("pin","chamfer","pin_c")
    measured("land","chamfer","land_c")
    td=sorted(find("tap","number"),key=lambda r:r["value"])
    require(len(td)==2 and td[0]["value"]<td[1]["value"] and mid(td[0],1)>mid(td[1],1),
            "需核对螺纹深度与底孔圆柱深度")
    use("thread_depth",td[0]);use("drill",td[1])
    ld=find("land","number")
    require(len(ld)==2,"定位止口深度及参考长度未成对")
    use("land",one((r for r in ld if not r["text"].startswith(("(","（"))),"止口全深"))
    use("land_ref",one((r for r in ld if r["text"].startswith(("(","（"))),"止口有效长度"))
    use("width",one((r for r in find("main","number") if r.get("tolerance") and
                   abs(r["direction"][1])<.1 and r["value"]>0),"轮宽"))
    mains=find("main","diameter")
    section=[r for r in mains if abs(r["direction"][1])>.99 and not r.get("count")]
    require(len(section)==4,"D-D 需四项径向尺寸")
    fit=one((r for r in section if r.get("tolerance")),"配合孔")
    use("register",fit)
    ref=one((r for r in section if r["text"].startswith(("(","（"))),"分度圆参考尺寸")
    use("pitch_ref",ref)
    bore,top=sorted([r for r in section if r not in (fit,ref)],key=lambda r:r["value"])
    use("through",bore); use("outside",top)
    pcd=use("pcd",one((r for r in mains if r not in section and not r.get("count")),"端视图孔圈"))
    groups=sorted([g for g in v["groups"] if g["kind"]=="bolt_circle" and g["page"]==page],key=lambda g:g["radius_pt"])
    require(len(groups)==2,"未找到两圈等分孔，禁止猜测孔位")
    sm,big=groups
    scale=2*sm["pitch_radius_pt"]/pcd
    require(math.dist(sm["center_pt"],big["center_pt"])<.2 and abs(sm["pitch_radius_pt"]-big["pitch_radius_pt"])<.2,
            "两组孔不共圆")
    for kind,g,diam in [("tap",sm,"minor"),("pin",big,"pin_d")]:
        require(g["count"]==facts[kind+"_count"]["value"] and
           abs(2*g["radius_pt"]/scale-facts[diam]["value"])<.06,"孔圈与引线或详图不符 "+kind)
    circles=[r for r in v["circles"] if r["page"]==page and math.dist(r["center_pt"],sm["center_pt"])<.2]
    for k in ("outside","root","through","register"):
        near=one((c for c in circles if abs(2*c["radius_pt"]/scale-facts[k]["value"])<.06),k+" 同心圆")
        facts[k]["circle"]=near["id"]
    def note(token):
        return one((r for r in notes if token in clean(r["text"])),token)
    where=note("右侧水平中心线")
    use("phase",where,0.)
    rule=note("中面上一齿中心")
    require(any("一齿中心与首个"+hole+"同向" in clean(rule["text"])
                for hole in ("螺孔",f'M{facts["tap_d"]["value"]:g}孔')),"中面齿与首孔关系不明")
    off=note("偏转")
    rot=re.search(r"(逆时针|顺时针)偏转([0-9.]+)°",clean(off["text"]))
    require(rot and "从A面" in clean(off["text"]) and "孔底平" in clean(note("孔底平")["text"])
            and "不含钻尖" in clean(note("不含钻尖")["text"]),"需明确孔位方向、钻入面及深度定义")
    delta=use("offset",off,float(rot[2])*(1 if rot[1]=="逆时针" else -1))
    for g,a in [(sm,0.),(big,delta)]:
        period=360/g["count"]
        require(abs(math.remainder(g["phase_deg"]-a,period))<.05,"孔位相位与技术要求冲突")
    for value in (0.,abs(delta),360/sm["count"]):
        require(any(abs(r["value"]-value)<.01 for r in find("main","angle")),"缺少端视图角度互证")
    mat=one((r for r in notes if r["kind"]=="material"),"标题栏材料")
    use("material",mat,mat["text"].strip())
    return dict(drawing_sha256=v["sha256"],page=page,fields=facts,
                views={k:r["id"] for k,r in anchors.items()},hole_evidence=groups,
                rules=[rule["text"],off["text"],where["text"]],
                parameters={k:r["value"] for k,r in facts.items()})
