"""由矢量 PDF 推导斜齿轮或续改上轮尺寸。默认离线，不打开旧模型。"""
import argparse
import json
from pathlib import Path
import re
import time
from assembly import require,digest
from wheel_math import solve,header

LABELS={"齿宽":"width","止口深度":"land","孔圈直径":"pcd","首螺孔角":"phase_deg",
        "轮宽":"width","止口全深":"land","孔组分布圆直径":"pcd","分布圆直径":"pcd",
        "螺孔起始角":"phase_deg","首螺孔相位":"phase_deg","首孔角":"phase_deg",
        "螺纹深度":"thread_depth","底孔深度":"drill","销孔深度":"pin_depth"}


def save(path,obj):
    with path.open('x',encoding='utf-8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)


def prior(folder):
    state=folder/'drawing_state.json'
    receipt=json.loads((folder/'verified.json').read_text('utf8'))
    require(receipt.get('passed') is True and digest(state)==receipt['state_sha256'],"请指定未改变的成功记录")
    x=json.loads(state.read_text('utf8'))
    require(x['schema']=='drawing-wheel/1' and re.fullmatch(r'[\u4e00-\u9fffA-Za-z0-9_-]{1,32}',x['name']),"不支持此读图记录")
    part=folder/'pack'/(x['name']+'.Z3PRT')
    require(digest(part)==receipt['native_sha256'],"上轮零件已改变，不能用旧尺寸续改")
    require(solve(x['parameters'],**x['choices'])==x['derived'],"上轮关系已改变，请从图纸重建")
    return x,receipt['state_sha256']


def edit(p,name,words,previous=()):
    from design_cn import parse
    def key(k):return 'phase' if k=='phase_deg' else k
    doc=dict(model=dict(name=name,operations=[]),labels=LABELS,parameters={s:p[key(s)] for s in LABELS.values()})
    changes,guards=parse(doc,words,previous)
    result=dict(p)
    for k,v in changes.items():result[key(k)]=v
    changed={k for k in changes if result[key(k)]!=p[key(k)]}
    require(changed,"目标与当前尺寸相同")
    tied={"孔组":{"pcd","phase_deg"},"销孔":{"pcd","phase_deg","pin_depth"},
          "中面齿中心":{"phase_deg"},"止口":{"land"},"有效止口长度":{"land"},
          "让孔长度":{"land","width"},"端面齿相位":{"width","phase_deg"}}
    for label,follow in guards.items():
        require(label in LABELS or label in tied,"未识别的保持或随动要求 "+label)
        if label=="让孔长度":
            different=result["width"]-result["land"]!=p["width"]-p["land"]
        else:different=bool(changed & tied.get(label,{LABELS.get(label)}))
        require(different==follow,"保持或随动要求与结果冲突 "+label)
    return result,list(changes)


def brief(p,r,focus,changes=()):
    text={"齿宽":f"齿宽{p['width']:g}，中面{r['mid_deg']:g}°，A面{r['face_deg']:.5f}°，背面{r['back_deg']:.5f}°",
          "止口":f"止口深{p['land']:g}，直段{r['seat_length']:g}，让孔长{r['relief_length']:g}",
          "孔组":f"两组各{p['tap_count']:g}孔共圆Ø{p['pcd']:g}，首螺孔{p['phase']:g}°，首销孔{r['pin_deg']:g}°",
          "齿形":f"{p['teeth']:g}齿{p['hand']}，公法线{r['span']:.5f}，法向齿厚{r['sn']:.5f}",
          "孔深":f"螺纹{p['thread_depth']:g}，底孔{p['drill']:g}另加钻尖，销孔{p['pin_depth']:g}平底"}
    if focus:
        require(focus in text,"可查 齿宽、止口、孔组、齿形、孔深")
        return text[focus]
    if changes:
        groups={"齿宽":{"width","phase_deg"},"止口":{"width","land"},"孔组":{"pcd","phase_deg"},
                "孔深":{"thread_depth","drill","pin_depth"}}
        return "。".join(text[k] for k,keys in groups.items() if keys.intersection(changes))
    return "。".join(text.values())


def main(argv):
    start=time.perf_counter()
    ap=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    src=ap.add_mutually_exclusive_group(required=True)
    src.add_argument('--drawing',type=Path)
    src.add_argument('--next',type=Path)
    ap.add_argument('--name')
    ap.add_argument('--page',type=int)
    ap.add_argument('--root-radius',type=float)
    ap.add_argument('--tip-angle',type=float)
    ap.add_argument('--say')
    ap.add_argument('--focus')
    ap.add_argument('--step',action='store_true',help='本入口执行时自带 STEP')
    ap.add_argument('--out',type=Path)
    ap.add_argument('--execute',action='store_true')
    a=ap.parse_args(argv)
    require(not a.focus or not (a.execute or a.say),"--focus 只用于查值，改型时自动列出相关尺寸")
    data=evidence=None
    if a.drawing:
        require(a.say is None,"先按原图建模，再用 --next 修改尺寸")
        try:
            from drawing_views import read_views
        except ImportError as exc:raise ValueError("矢量 PDF 需要本机 PyMuPDF") from exc
        from wheel_evidence import read
        data=read_views(a.drawing,a.page)
        evidence=read(data)
        p=evidence['parameters']
        require(abs(p["land"]-p["land_c"]-p["land_ref"])<.001,"止口参考长度不符")
        require(a.root_radius and a.tip_angle,"图上未约束的设计选择需给出 --root-radius 齿根过渡半径 和 --tip-angle 钻尖夹角")
        choices=dict(root_radius=a.root_radius,point_angle=a.tip_angle)
        name,rev=a.name or "斜齿轮",0
        origin=evidence['drawing_sha256']
        parent=None
        changes=[]
    else:
        require(all(i is None for i in (a.name,a.page,a.root_radius,a.tip_angle)),"续改沿用上轮图号和设计选择")
        x,parent=prior(a.next)
        p,choices,name,rev,origin=x["parameters"],x["choices"],x["name"],x["revision"],x["source_sha256"]
        if a.say:
            p,changes=edit(p,name,a.say,x['changes'])
            rev+=1
        else:
            require(not a.execute,'请用 --say 指定续改内容')
            print(f"R{rev} "+brief(p,x['derived'],a.focus))
            return 0
    r=solve(p,**choices)
    short=brief(p,r,a.focus,changes)
    if not a.execute:
        extra="" if rev else f"。过渡R{choices['root_radius']:g}，钻尖{choices['point_angle']:g}°"
        print(f"预览 R{rev} {short}{extra}")
        return 0
    require(a.out,"执行需提供新目录 --out")
    import native
    head=header(name,p,r,choices["root_radius"])
    state=dict(schema="drawing-wheel/1",name=name,revision=rev,source_sha256=origin,parent_state_sha256=parent,
               parameters=p,choices=choices,derived=r,changes=changes,request=a.say)
    job=a.out.resolve()
    job.mkdir(parents=True,exist_ok=False)
    pack=job/'pack'
    pack.mkdir()
    if data:
        save(job/'views.json',data)
        save(job/'drawing_evidence.json',evidence)
    save(job/'drawing_state.json',state)
    t1=time.perf_counter()
    build=native.build(job,'drawing_wheel',head)
    t2=time.perf_counter()
    rows=native.execute(job,*build)
    t3=time.perf_counter()
    reopened=[l for l in rows if l[0]=='reopened']
    require(len(reopened)==1,"未获得唯一回读")
    _,count,metal,volume,lo,hi=reopened[0]
    history=[l[2] for l in rows if l[0]=='history' and l[3]=='0']
    require(len(history)==int(count)>0 and metal==p['material'] and float(volume)>0,"回读历史、材料或体积异常")
    require(abs(float(lo)+p["width"])<.01 and abs(float(hi))<.01,"齿宽回读不符")
    part,step=[pack/(name+ext) for ext in ('.Z3PRT','.stp')]
    require(part.stat().st_size and step.stat().st_size,"文件为空")
    receipt=dict(passed=True,revision=rev,history=history,material=metal,volume_mm3=float(volume),
                 z_mm=[float(lo),float(hi)],threads=[l[0] for l in rows if l[0].startswith("tap: ")],
                 state_sha256=digest(job/'drawing_state.json'),native_sha256=digest(part),step_sha256=digest(step),
                 seconds=dict(prepare=round(t1-start,4),compile=round(t2-t1,4),session=round(t3-t2,4)))
    save(job/'verified.json',receipt)
    print(f"R{rev} 已重开，单实体，{count}项历史正常。{short}。文件在 {a.out/'pack'}")
    return 0
