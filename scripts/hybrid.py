"""ZW3D 放样接头。--say 指定通口、长度与壁厚，--then 连续改型，--next 续用已交付方案。"""
import argparse
import json
import math
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from zw3d import write_json


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


NUM = r"-?\d+(?:\.\d+)?"
RULES = (
    (rf"(入口|出口)(?:直径|D|Ø|Φ)?({NUM})(?:[X×*]({NUM}))?", "port"),
    (rf"(?:出口)?(?:Y|向上)?偏移({NUM})", "dy"),
    (rf"(?:出口)?X偏移({NUM})", "dx"),
    (rf"(?:总长|长度|长)({NUM})", "length"),
    (rf"壁厚({NUM})", "wall"),
    (rf"(?:两端)?法兰宽({NUM})(?:厚({NUM}))?", "rim"),
    (rf"法兰厚({NUM})", "depth"),
    (rf"(?:两端)?(?:四孔|4孔|安装孔)(?:直径|D|Ø|Φ)?({NUM})", "bolt"),
)


def _assignment(word):
    # Keep an explicit old dimension separate from its target. In particular,
    # “出口直径90改为94” contains two values, never one diameter of 9094.
    size = rf"{NUM}(?:[X×*]{NUM})?"
    change = re.fullmatch(rf"(.+?)(?:从)?({size})(?:改为|改成|设为)({size})", word)
    if change:
        label, old, target = change.groups()
        return label+target, [float(x) for x in re.split("[X×*]", old)]
    return re.sub(r"(?<=[^\d.])(?:改为|改成|设为|=)(?=(?:直径|[DØΦ])?-?\d)", "", word), None


def change(base, text, *, initial=False):
    data = dict(base)
    fields = {}
    def put(k, v):
        require(k not in fields, f"同一版重复赋值 {k}")
        fields[k] = v
    require(not re.search(r"[\d.]\s+[\d.]", text), "尺寸数字中不可夹空格")
    s = re.sub(r"(?<=\d)(?:毫米|MM)(?![\d.])", "", re.sub(r"\s+", "", text.upper()))
    after_rim = False
    for word in re.split("[、，,;；。]", s):
        if not word:
            continue
        word = re.sub("^进口", "入口", word)
        word = re.sub(r"^(?:出口(?:中心)?)?(?:沿)?([XY])(?:轴)?(?:方向|向)?偏移", r"\1偏移", word)
        if after_rim and word.startswith("厚"):
            word = "法兰"+word
        after_rim = False
        holes = re.fullmatch(rf"(?:两端(?:法兰)?各|每端(?:法兰)?各?)(?:开|钻)?(?:四|4)个(?:直径|D|Ø|Φ)({NUM})的?(?:安装|通)?孔", word)
        if holes:
            word = "四孔直径"+holes[1]
        require(not re.match(r"(入口|出口)(直径|D|Ø|Φ).*[X×*]",word), "直径与矩形尺寸不可混用")
        word, old = _assignment(word)
        require(old is None or not initial, "新建没有可核对的原值，请直接指定目标值，如“壁厚4”")
        delta = re.fullmatch(rf"(X偏移|Y偏移|偏移|壁厚|总长|长度|法兰宽|法兰厚)(增加|减少|加|减)({NUM})", word)
        if delta:
            require(old is None, "请分清原值改为目标值或相对增减")
            k = {"X偏移":"dx","Y偏移":"dy","偏移":"dy","壁厚":"wall","总长":"length",
                 "长度":"length","法兰宽":"rim","法兰厚":"depth"}[delta[1]]
            require(k in data and float(delta[3])>0, "增减尺寸需给出原值与正增量")
            put(k, data[k]+float(delta[3])*(-1 if "减" in delta[2] else 1))
            continue
        require(not re.match(r"(入口|出口)(直径|D|Ø|Φ).*[X×*]",word), "直径与矩形尺寸不可混用")
        for rule, key in RULES:
            m = re.fullmatch(rule, word)
            if not m:
                continue
            if old is not None:
                require(key != "rim" or not m[2], "请分开指定法兰宽和法兰厚的原值与目标")
                k = ("inlet" if m[1] == "入口" else "outlet") if key == "port" else key
                actual = data.get(k)
                values = actual if isinstance(actual, list) else [actual]
                require(actual is not None and len(old)==len(values) and all(
                    math.isclose(x,y,rel_tol=0,abs_tol=1e-9) for x,y in zip(old,values)),
                    "原值未给出或不符，请核对上轮尺寸。新建直接指定目标值，如“壁厚4”")
            if key == "port":
                name = "inlet" if m[1] == "入口" else "outlet"
                put(name, [float(m[2])] + ([float(m[3])] if m[3] else []))
            else:
                put(key, float(m[1]))
                after_rim = key == "rim" and not m[2]
                if key == "rim" and m[2]:
                    put("depth", float(m[2]))
                if key == "bolt" and ("四孔" in word or "4孔" in word):
                    require(float(m[1]) > 0, "安装孔直径必须为正")
            break
        else:
            if "孔" in word:
                raise ValueError("过渡件仅支持每端四孔。请明确各端孔数和孔径，如“两端各4个直径8的孔”")
            raise ValueError(f"不能识别“{word[:32]}”。尺寸格式见 --hybrid -h")
    require(fields, "没有指定本轮参数")
    data.update(fields)
    return data


def sections(d, normal_wall):
    require(set(d)=={"inlet","outlet","length","wall","dx","dy","depth","rim","bolt","via"},
            "需给出入口、出口、长度、壁厚")
    def size(x):
        return type(x) in (float, int) and .01 <= x <= 10000
    def coord(x):
        return type(x) in (float, int) and abs(x) <= 10000
    def profile(x,y,z,values):
        require(all(coord(k) for k in [x,y,z]) and type(values) is list and
                len(values) in (1,2) and all(size(k) for k in values), "截面尺寸或位置无效")
        return [x,y,z,values[0],values[-1],int(len(values)==1)]
    t, w, rim, length, bolt = (d[k] for k in ("depth","wall","rim","length","bolt"))
    require(size(length) and size(w) and all(coord(x) and x >= 0 for x in (t,rim,bolt)),
            "长度、壁厚、法兰或孔径无效")
    require((not t and not rim and not bolt) or (t > 0 and rim>w and 2*t<length and bolt<rim),
            "法兰须同时给宽度与厚度，宽度大于壁厚和孔径")
    require(not t or not normal_wall or t >= 2*w, "加厚时法兰厚度至少为两倍壁厚，以容纳倾斜端面")
    via=d["via"]
    require(type(via) is list and len(via)<=10, "最多十个中间截面")
    seq=[profile(0,0,t*.5,d["inlet"])]
    for item in via:
        require(type(item) is list and len(item) in (4,5), "中间截面用 z,x,y,直径 或 z,x,y,宽,高")
        seq.append(profile(item[1],item[2],item[0],item[3:]))
    seq.append(profile(d["dx"],d["dy"],length-t*.5,d["outlet"]))
    require(all(a[2]<b[2] for a,b in zip(seq,seq[1:])), "截面必须在两端面之间且按 Z 递增")
    return seq


def header(jobs):
    import native
    lines, items = [], []
    for j, job in enumerate(jobs):
        seq=job["profiles"]
        pts=",".join("{"+",".join(format(x,".15g") for x in row)+"}" for row in seq)
        lines.append(f"const Profile p{j}[]={{"+pts+"};")
        d=job["design"]
        vals=[d[k] for k in ("wall","rim","depth","bolt")]+[job["method"],int(job["step"])]
        items.append("{"+native.literal(job["name"])+f",p{j},{len(seq)},"+",".join(map(str,vals))+"}")
    return "\n".join(lines)+"\nconst Variant jobs[]={"+",".join(items)+"};\n"


def readback(jobs,run,rows):
    import native
    results={}
    for row in rows:
        if row[0]=="variant":
            v=results[row[1]]=dict(features=[])
        elif row[0]=="measure":
            v[row[1]]=dict(volume=float(row[2]),bounds=list(map(float,row[3:])))
        elif row[0]=="opening":
            v.setdefault("openings",[]).append(dict(side=int(row[1]),wall_z=float(row[3]),
                                                     centre_hit_z=None if int(row[4]) else float(row[5])))
        elif row[0]=="feature":
            require(row[3]=="0", "重开后特征异常")
            v["features"].append(row[2])
    require(list(results)==[j["name"] for j in jobs], "回读版本数量异常")
    files={}
    for j in jobs:
        v=results[j["name"]]
        if j["method"]!=2:
            require(len(v.get("openings",[]))==2,"缺少两端通口方向记录")
        a,b=v["built"]["volume"],v["reopened"]["volume"]
        require(a>0 and math.isclose(a,b,rel_tol=1e-6) and v["features"], "重开后实体变化")
        if j["design"]["depth"]:
            bounds=v["reopened"]["bounds"]
            for x,y,_,w,h,_ in (j["profiles"][0],j["profiles"][-1]):
                pad=j["design"]["rim"]
                require(bounds[0]<=x-w/2-pad+.02 and bounds[1]>=x+w/2+pad-.02 and
                        bounds[2]<=y-h/2-pad+.02 and bounds[3]>=y+h/2+pad-.02,
                        "法兰包围尺寸不足，检查截面方向")
        for suffix in ([".Z3PRT",".stp"] if j["step"] else [".Z3PRT"]):
            f=run/"pack"/(j["name"]+suffix)
            require(f.is_file() and f.stat().st_size>0, "成品缺失")
            files[f.name]=native.digest(f)
    return dict(variants=results,files_sha256=files,plan_sha256=native.digest(run/"plan.json"))


def main(argv=None):
    p=argparse.ArgumentParser(prog="quick.py --hybrid" if argv is not None else None,
        description=__doc__,allow_abbrev=False,
        epilog='示例：--say "入口160×100，出口直径90，长180，壁厚3" --then "壁厚4"。查末版尺寸用 --next 上轮。')
    p.add_argument("--say")
    p.add_argument("--then",action="append",default=[])
    p.add_argument("--next",type=Path)
    p.add_argument("--via",help="中间截面 z,x,y,直径 或 z,x,y,宽,高。多组用分号分隔")
    methods=p.add_mutually_exclusive_group()
    methods.add_argument("--sew",action="store_const",const=1,dest="method",help="两层开放曲面与端部环面缝合，默认")
    methods.add_argument("--thicken",action="store_const",const=2,dest="method",help="开放曲面法向加厚，优先用于圆转圆")
    methods.add_argument("--trim",action="store_const",const=0,dest="method",help="开放曲面修剪实体")
    p.add_argument("--step",action="store_true",help="仅末版附带 STEP")
    p.add_argument("--out",type=Path)
    group=p.add_mutually_exclusive_group()
    group.add_argument("--compile",action="store_true")
    group.add_argument("--execute",action="store_true")
    a=p.parse_args(argv)
    start=time.monotonic()
    d=dict(dx=0,dy=0,rim=0,depth=0,bolt=0,via=[])
    rev=0
    if a.next:
        import native
        verify=json.loads((a.next/"verified.json").read_text("utf-8"))
        src=a.next/"plan.json"
        require(native.digest(src)==verify["plan_sha256"],"上轮方案已变更")
        last=json.loads(src.read_text("utf-8"))["jobs"][-1]
        rev=last["revision"]
        require(type(rev) is int and rev>0 and last["name"]==f"过渡接头_R{rev:02d}","上轮版号或名称不匹配")
        name=last["name"]+".Z3PRT"
        require(last["name"] in verify["variants"] and
                name in verify["files_sha256"],"上轮未保存交付记录")
        model=a.next/"pack"/name
        require(model.is_file() and native.digest(model)==verify["files_sha256"][name],
                "上轮原生零件缺失或已另行修改，不能沿用原设计记录。请指定未改动作业或直接编辑当前零件。")
        d=last["design"]
        if a.method is None:
            a.method=last["method"]
    if a.method is None:
        a.method=1
    require(type(a.method) is int and a.method in (0,1,2),"未知构型")
    method={0:"曲面修剪实体",1:"曲面放样缝合",2:"曲面放样加厚"}[a.method]
    if a.say is None:
        require(a.next is not None and not (a.execute or a.compile or a.via is not None or a.then or a.step),
                "新建或改型请用 --say 指定尺寸")
        def port(key):
            sizes=d[key]
            return ("Ø" if len(sizes)==1 else "")+"×".join(f"{v:g}" for v in sizes)
        print(f"R{rev} 设计记录 {port('inlet')}→{port('outlet')}，偏移({d['dx']:g},{d['dy']:g})，"
              f"长{d['length']:g}，壁厚{d['wall']:g} mm，{len(d['via'])+2} 截面")
        return 0
    if a.via is not None:
        d["via"]=[[float(v) for v in s.split(",")] for s in a.via.split(";") if s]
    jobs=[]
    require(len(a.then)<16, "请将多于 16 版的作业分批")
    for sentence in [a.say]+a.then:
        d=change(d,sentence,initial=not rev)
        rev+=1
        jobs.append(dict(name=f"过渡接头_R{rev:02d}",revision=rev,design=d,
                         profiles=sections(d,a.method==2),method=a.method,step=False))
    jobs[-1]["step"]=a.step
    def section_size(s):
        return ("Ø" if len(s)==1 else "")+"×".join(f"{x:g}" for x in s)
    size=f"{section_size(d['inlet'])}→{section_size(d['outlet'])}"
    title=f"{method} {len(jobs)} 版，{len(jobs[-1]['profiles'])} 截面，{size}，末版壁厚 {d['wall']:g}"
    if not (a.execute or a.compile):
        holes = f"，每端4×Ø{d['bolt']:g}" if d["bolt"] else ""
        print("预览 "+title+" mm"+holes+"，未启动中望")
        return 0
    import native
    run=(a.out or Path(time.strftime("hybrid_%Y%m%d_%H%M%S"))).absolute()
    require(not run.exists() and run==run.resolve(),"请用新的普通作业目录")
    run.mkdir(parents=True)
    (run/"pack").mkdir()
    write_json(run/"plan.json",dict(jobs=jobs))
    job=native.build(run,"hybrid",header(jobs))
    if a.compile:
        print("已编译 "+title+" mm，未启动中望")
        return 0
    rows=native.execute(run,*job)
    result=readback(jobs,run,rows)
    result.update(seconds=round(time.monotonic()-start,3),sessions=1)
    write_json(run/"verified.json",result)
    print(f"{title} mm，已重开，1 次启动，{result['seconds']:.1f} 秒 | {(a.out or run)/'pack'}")
    return 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError,RuntimeError,OSError,KeyError,TypeError) as exc:
        sys.exit("未完成。"+str(exc)[:300])
