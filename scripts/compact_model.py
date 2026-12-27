"""Small Chinese feature clauses, compiled to the shared design and native batch formats."""
from __future__ import annotations
import argparse
from decimal import Decimal
import math
from pathlib import Path
import re
import time

from assembly import require
import design
import model_job
from zw3d import write_json


NUM = r"[0-9]{1,6}(?:\.[0-9]{1,3})?"
DIAM = r"(?:[DdØφΦ]|直径)"
MM = r"(?:毫米|[Mm]{2})?"
LEN = rf"({NUM}){MM}"
LOC = rf"[Xx]([+-]?{NUM}){MM}[Yy]([+-]?{NUM}){MM}"


def _sleeves(stem, material, text):
    match = re.fullmatch(
        rf"轴套内径({NUM}(?:[、,，]{NUM})*){MM}壁厚{LEN}(?:长度|长)(?:为)?(?:(?:内径的?)?({NUM})倍|{LEN})", text)
    require(match, "例 轴套内径20、25、30壁厚5长度为内径的1.5倍，或给定固定长度")
    ds, thick, scale, fixed = match.groups()
    ds = [Decimal(x) for x in re.split("[、,，]", ds)]
    require(1 <= len(ds) <= 32 and len(set(ds)) == len(ds), "每批 1 至 32 种不同的内径")
    result = []
    for d in ds:
        h = d * Decimal(scale) if scale else Decimal(fixed)
        r, outer = d/2, d/2 + Decimal(thick)
        require(0 < r < outer and h > 0, "内径、壁厚和长度须为正数")
        require(all(v == round(v, 3) for v in (r, outer, h)), "原生截面驱动精度须在 0.001 mm 以内")
        r, outer, h = map(float, (r, outer, h))
        suffix = format(d.normalize(), "f").replace(".", "p")
        result.append(dict(name=stem+"_D"+suffix, material=material,
            operations=[dict(kind="revolve", drive="independent",
                             points=[[0,r],[0,outer],[h,outer],[h,r]])],
            expected=dict(volume_mm3=math.pi*(outer**2-r**2)*h,
                          bounds_mm=[-outer,-outer,0,outer,outer,h])))
    return result


class _Part:
    """Each feature explicitly declares its parameters and attachments."""
    def __init__(self, name, material):
        self.ops = []
        self.params, self.labels, self.formulas, self.checks = {}, {}, {}, {}
        self.doc = dict(parameters=self.params, labels=self.labels, formulas=self.formulas,
                        checks=self.checks, features={}, direct={},
                        model=dict(name=name, material=material, operations=self.ops))
        self.clearance = None
        self.repeats = {}

    def bind(self, key, label, value):
        require(key not in self.params, "重复定义 "+label)
        require(key in ("x","winX","tilt_deg") or float(value)>0,label+"应为正数")
        self.params[key] = float(value)
        self.labels[label] = key

    def add(self, kind, **data):
        self.ops.append(dict(kind=kind, **data))
        return [len(self.ops)-1]

    def base(self, text):
        if p := re.fullmatch(rf"底板{LEN}[×xX*]{LEN}[×xX*]{LEN}(?:(?:四角|圆角)?[Rr]{LEN})?", text):
            self.bind("L","底板长度",p[1])
            self.bind("W","底板宽度",p[2])
            self.bind("t","底板厚度",p[3])
            self.add("box", min=["=-L/2","=-W/2",0], size=["=L","=W","=t"])
            self.formulas["room"] = "min(L,W)"
            if p[4]:
                self.bind("r","底板圆角",p[4])
                self.checks["底板圆角"] = "0 < r*2 < room"
                self.add("edge_fillet", size="=r", select=dict(kind="parallel", axis=[0,0,1],
                                                              length="=t", count=4))
        elif p := re.fullmatch(rf"圆盘{DIAM}{LEN}厚{LEN}", text):
            self.bind("disk","圆盘直径",p[1])
            self.bind("t","盘厚",p[2])
            self.formulas["room"] = "disk"
            self.add("cylinder", base=[0,0,0], d="=disk", length="=t")
        else:
            raise ValueError("首个实体可用 底板160×100×16四角R8 或 圆盘D110厚12")
        self.formulas["top"] = "t"

    def corners(self, p):
        require("L" in self.params and "mountL" not in self.params, "四角孔需要无四角安装槽的矩形底板")
        self.bind("foot","安装孔直径",p[1])
        self.bind("margin","边距",p[2])
        self.checks["四角孔边界"] = "foot/2 < margin < (room-foot)/2"
        if "r" in self.params:
            self.checks["四角孔避开圆角"] = "hypot(max(0,r-margin),max(0,r-margin))+foot/2 < r+max(0,margin-r)"
        self.formulas.update(fx="L/2-margin", fy="W/2-margin")
        idx = self.add("hole_group", centers=[["=fx","=fy"],["=-fx","=fy"],
                                             ["=-fx","=-fy"],["=fx","=-fy"]],
                       z=-1, length="=t+2", d="=foot")
        self.doc["features"]["安装孔位置"] = [idx+["centers"]]

    def ring(self, p):
        self.bind("pcd","孔圈直径",p[1])
        self.bind("drill","分布孔直径",p[3])
        self.params["n"] = int(p[2])
        self.labels["孔数"] = "n"
        args = dict(pcd="=pcd",count="=n",d="=drill",z=-1,length="=t+2")
        clearance = "drill"
        if p[4]:
            self.bind("cb","沉孔直径",p[4])
            self.bind("depth","沉孔深度",p[5])
            self.checks["沉孔深度"] = "0 < depth < t"
            args["counterbore"] = dict(z="=t-depth",length="=depth+1",d="=cb")
            clearance = "cb"
        self.checks["孔圈边界"] = "pcd+"+clearance+" < room"
        self.clearance = "pcd-"+clearance
        idx = self.add("bolt_circle", **args)
        self.doc["rings"] = [dict(name="孔圈",count="n",layers=idx,center=[0,0],pcd="=pcd",angle=0)]
        places = [idx+["pcd"],idx+["count"]]
        self.doc["features"]["孔圈位置"] = places
        if p[4]:
            self.doc["features"]["沉孔"] = places+[idx+["counterbore"]]

    def ear(self,p):
        require("L" in self.params, "斜耳需要矩形底板")
        for key,label,v in zip(("x","earW","earT","tilt_deg","H"),
                               ("耳根横坐标","耳宽","耳厚","倾角","轴高"),p.groups()):
            self.bind(key,label,v)
        # Plate centre at z=t, ear centre at z=t+H. Bury its upper root
        # by t/3 so the whole lower edge stays inside the foundation.
        self.formulas.update(c="cosd(tilt_deg)",s="sind(tilt_deg)",q="tand(tilt_deg)",
                             buried="(t/3+earT*s/2)/c",rise="H/c+buried",
                             ex="x-H*q",ez="t+H",reach="earT/2")
        self.checks.update({"倾角":"0 <= tilt_deg < 90", "耳宽":"0 < earW < W",
                            "耳根厚度":"earT*s+t/3 < t",
                            "耳根位置":"abs(x)+earT*c/2+buried*s < L/2",
                            "耳座高度":"H > earW*c/2+earT*s/2"})
        self.add("plane_extrude",origin=["=x-earT*c/2+buried*s","=-earW/2","=t-earT*s/2-buried*c"],
                 normal=["=c",0,"=s"],x_axis=[0,1,0],length="=earT",
                 points=[[0,0],["=earW",0],["=earW","=rise","=earW/2","=rise+earW/2"],[0,"=rise"]])

    def ear_boss(self,p):
        require("H" in self.params and "eye" not in self.params,"耳凸台放在斜耳后、耳孔前")
        self.bind("earD","耳凸台直径",p[1])
        self.bind("earA","耳凸台高度",p[2])
        self.formulas["reach"] = "earT/2+earA"
        self.checks["耳凸台"] = "earD < earW"
        self.add("cylinder",base=["=ex",0,"=ez"],d="=earD",length="=reach",axis=["=c",0,"=s"])

    def eye(self,p):
        require("H" in self.params, "先定义斜耳")
        self.bind("eye","耳孔直径",p[1])
        self.add("plane_holes", origin=["=ex-(earT/2+1)*c",0,"=ez-(earT/2+1)*s"],
                 normal=["=c",0,"=s"], x_axis=[0,1,0],centers=[[0,0]],d="=eye",
                 length="=earT/2+reach+2")
        if p[2]:
            self.bind("ch","孔口倒角",p[2])
            self.checks["倒角深度"] = "0 < ch < reach+earT/2"
            self.add("edge_chamfer",size="=ch",select=dict(kind="rim",axis=["=c",0,"=s"],
                     center=["=ex+reach*c",0,"=ez+reach*s"],d="=eye"))
        self.checks["耳孔孔口余量"] = ("eye+2*ch" if p[2] else "eye")+" < "+("earD" if "earD" in self.params else "earW")

    def braces(self,p):
        require("H" in self.params,"双筋需要已有斜耳")
        for k,label,v in zip(("webT","span","run","high"),("筋厚","筋间距","筋长","筋高"),p.groups()):
            self.bind(k,label,v)
        self.checks.update({"筋间距":"webT < span < earW-webT","筋脚":"earT/(2*c) < run < L/2-x",
                            "筋高":"high < H"})
        idx = self.add("mirror", axis="y", operations=[self.brace_profile()])
        self.doc["features"]["双筋"] = [idx+["operations"]]

    def brace_profile(self):
        # Side view of each triangular web. Its back edge lies within the ear.
        return dict(kind="plane_extrude", origin=[0,"=(span+webT)/2",0],
                  x_axis=[1,0,0], normal=[0,-1,0], length="=webT",
                  points=[["=x+t/6*q","=t-t/6"],["=x+run","=t-t/6"],
                          ["=x+run","=t+high/10"],["=x-high*q+earT/c","=t+high"],
                          ["=x-high*q","=t+high"]])

    def inside(self, name, x, y, radius):
        """Require the requested circular cut to stay within the base after edits."""
        if "disk" in self.params:
            self.checks[name] = f"hypot({x},{y})+{radius} < disk/2"
            return
        dx,dy = f"L/2-abs({x})",f"W/2-abs({y})"
        self.checks[name] = f"{radius} < min({dx},{dy})"
        if "r" in self.params:
            self.checks[name+"圆角"] = (f"hypot(max(0,r-({dx})),max(0,r-({dy})))+{radius} "
                                         f"< max(r,min({dx},{dy}))")

    def slot(self, p):
        x,y,length,width,axis = p.groups()
        i = self.repeats["slot"] = self.repeats.get("slot",0)+1
        a,b,k,r = (stem+str(i) for stem in ("slotL","slotW","slotHalf","slotR"))
        self.bind(a,f"腰孔{i}长度",length)
        self.bind(b,f"腰孔{i}宽度",width)
        self.checks[f"腰孔{i}长度"] = f"{a} > {b}"
        self.formulas.update({k:f"({a}-{b})/2",r:b+"/2"})
        # One closed extrusion per slot, with tangent semicircular ends.
        def point(u,v):
            if axis.upper()=="Y":
                u,v = "-("+v+")",u
            return [f"{float(x)}+({u})",f"{float(y)}+({v})"]
        def xy(u,v):
            return ["="+s for s in point(u,v)]
        for sign in ("-","+"):
            self.inside(f"腰孔{i}端{sign}",*point(sign+k,"0"),r)
        self.add("extrude",cut=True,z=-1,length="=t+2",
                 points=[xy("-"+k,"-"+r), xy(k,"-"+r)+xy(k+"+"+r,"0"),
                         xy(k,r), xy("-"+k,r)+xy("-"+k+"-"+r,"0")])

    def feature(self, text):
        if p := re.fullmatch(rf"四角孔{DIAM}{LEN}边距{LEN}",text):
            self.corners(p)
        elif p := re.fullmatch(rf"四角(?:长圆孔|腰形?孔|安装槽)长{LEN}宽{LEN}沿([XY])边距X{LEN}Y{LEN}(?:垫台外扩{LEN}高{LEN})?",text,re.I):
            from bracket85 import mount_slots
            mount_slots(self,p)
        elif p := re.fullmatch(rf"([0-9]{{1,2}})根(?:加强)?筋厚{LEN}跨距{LEN}长{LEN}高{LEN}",text):
            from bracket85 import webs
            webs(self,p)
        elif p := re.fullmatch(rf"孔圈(?:PCD|分度圆){LEN}均布([0-9]{{1,3}})孔{DIAM}{LEN}(?:沉孔{DIAM}{LEN}深{LEN})?",text,re.I):
            self.ring(p)
        elif p := re.fullmatch(rf"中心凸台{DIAM}{LEN}高{LEN}",text):
            require("hole" not in self.params,"请将中心凸台放在中心孔前")
            self.bind("boss","凸台直径",p[1])
            self.bind("lift","凸台高度",p[2])
            self.formulas["top"] = "t+lift"
            self.checks["中心凸台边界"] = "boss < room"
            self.add("cylinder",base=[0,0,"=t/2"],length="=t/2+lift",d="=boss")
        elif p := re.fullmatch(rf"中心孔{DIAM}{LEN}",text):
            self.bind("hole","中心孔直径",p[1])
            self.checks["中心孔余量"] = "hole < "+("boss" if "boss" in self.params else "room")
            self.add("bore",base=[0,0,-1],length="=top+2",d="=hole",variable="centerD")
            self.doc["direct"]["hole"] = "centerD"
        elif p := re.fullmatch(rf"斜耳[Xx]([+-]?{NUM}){MM}宽{LEN}厚{LEN}倾角({NUM})[度°]?轴高{LEN}",text):
            self.ear(p)
        elif p := re.fullmatch(rf"耳凸台{DIAM}{LEN}高{LEN}",text):
            self.ear_boss(p)
        elif p := re.fullmatch(rf"耳孔{DIAM}{LEN}(?:倒角[Cc]{LEN})?",text):
            self.eye(p)
        elif p := re.fullmatch(rf"双筋厚{LEN}间距{LEN}长{LEN}高{LEN}",text):
            self.braces(p)
        elif p := re.fullmatch(rf"筋板横孔[Xx]([+-]?{NUM}){MM}高{LEN}{DIAM}{LEN}",text):
            require("webT" in self.params,"请先建立双筋")
            self.bind("winX","横孔横坐标",p[1])
            self.bind("winZ","横孔高度",p[2])
            self.bind("winD","横孔直径",p[3])
            self.checks["横孔高度"] = "winD/2 < winZ < high-winD/2"
            self.add("plane_holes",origin=[0,"=W/2",0],normal=[0,-1,0],x_axis=[1,0,0],
                     centers=[["=winX","=t+winZ"]],length="=W",d="=winD")
        elif p := re.fullmatch(rf"筋从{LOC}到{LOC}宽{LEN}高{LEN}(?:拔模({NUM})[度°]?)?",text):
            x,y,X,Y,w,h,angle = p.groups()
            require(float(h)>0,"筋高应为正数")
            self.add("rib",start=[float(x),float(y)],end=[float(X),float(Y)],
                     width=float(w),height=float(h),draft_deg=float(angle or 0),z="=t")
        elif p := re.fullmatch(rf"腰(?:形)?孔{LOC}长{LEN}宽{LEN}沿([XxYy])",text):
            self.slot(p)
        elif p := re.fullmatch(rf"(通孔|凸台){LOC}{DIAM}{LEN}(?:高{LEN})?",text):
            kind,x,y,d,h = p.groups()
            require((kind=="凸台")==bool(h),"凸台应给出高度，通孔只给直径")
            i = self.repeats[kind] = self.repeats.get(kind,0)+1
            key = ("post" if h else "cut")+str(i)
            self.bind(key,f"{kind}{i}直径",d)
            self.inside(f"{kind}{i}边界",float(x),float(y),key+"/2")
            if h:
                self.bind(key+"H",f"凸台{i}高度",h)
                self.add("cylinder",base=[float(x),float(y),"=t/2"],d="="+key,length="=t/2+"+key+"H")
            else:
                self.add("hole",base=[float(x),float(y),-1],d="="+key,length="=t+2")
        else:
            raise ValueError("不支持的组合子句 "+text[:48]+"，请参照 compact.md")

    def finish(self):
        if self.labels.get("轮廓厚度")=="profileT":
            import profile_edit88
            profile_edit88.finish(self)
        if "webCount" in self.params:
            from bracket85 import finalize
            finalize(self)
        if self.clearance:
            for k in ("hole","boss"):
                if k in self.params:
                    self.checks[k+" 孔圈净距"] = k+" < "+self.clearance
        return self.doc


def _compile(text):
    require(isinstance(text,str) and 0 < len(text) <= 4096,"组合输入限 4096 字符")
    require(not re.search(r"[\d.][ \t]+[\d.]",text),"尺寸数字中不可夹空格")
    clauses = [re.sub(r"[ \t]+","",c) for c in re.split(r"[;；。\r\n]+",text) if c.strip()]
    require(2 <= len(clauses) <= 128,"给出零件名与工序，每项用分号或换行隔开")
    name = re.fullmatch(r"零件([\w-]{1,40})",clauses.pop(0))
    require(name,"首句指定名称，例如 零件定位板")
    material = "待定"
    if clauses[0].startswith("材料"):
        material = clauses.pop(0)[2:]
        require(re.fullmatch(r"[\w.+-]{1,40}",material),"请给出简短材料名")
    require(clauses,"缺少实体")
    if clauses[0].startswith("轴套"):
        require(len(clauses)==1,"系列轴套单独成批，不能附加其他工序")
        return _sleeves(name[1],material,clauses[0]),None
    part = _Part(name[1],material)
    if clauses[0].startswith("回转剖面"):
        from lathe93 import build
        build(part,clauses)
    elif clauses[0].startswith(("轮廓","闭合轮廓","平面原点")):
        from profile87 import build
        build(part,clauses)
    else:
        part.base(clauses[0])
        for clause in clauses[1:]:
            part.feature(clause)
    doc = part.finish()
    return [design.resolve(doc)],doc


def compile_text(text):
    """Return a validated list suitable for model_job.build."""
    specs,_ = _compile(text)
    model_job.plan(specs)
    return specs


def disk_summary(doc):
    """Echo parsed dimensions so a short preview distinguishes different parts."""
    if not doc or doc["labels"].get("圆盘直径") != "disk":
        return ""
    p = doc["parameters"]
    dims = [f"外径Ø{p['disk']:.12g}", f"盘厚{p['t']:.12g}"]
    if "hole" in p:
        dims.append(f"中心孔Ø{p['hole']:.12g}")
    if "boss" in p:
        dims.append(f"凸台Ø{p['boss']:.12g}×{p['lift']:.12g}")
    if "pcd" in p:
        dims.append(f"PCD{p['pcd']:.12g} {p['n']:g}×Ø{p['drill']:.12g}")
    if "cb" in p:
        dims.append(f"沉孔Ø{p['cb']:.12g}深{p['depth']:.12g}")
    return "，".join(dims)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="quick.py --compact",allow_abbrev=False)
    parser.add_argument("text",nargs="?",help="中文建模短句，分号或换行分隔")
    parser.add_argument("--file",type=Path,help="UTF-8 工序短句")
    parser.add_argument("--fields",action="store_true")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--execute",action="store_true")
    args = parser.parse_args(argv)
    require((args.text is None)!=(args.file is None),"请提供一段文字或一个 --file")
    text = args.file.read_text(encoding="utf-8-sig") if args.file else args.text
    specs,doc = _compile(text)
    jobs = model_job.plan(specs)
    title = jobs[0]["name"] if doc else jobs[0]["name"]+" 至 "+jobs[-1]["name"]
    line = f"{title}  {len(jobs)} 件，共 {sum(len(j['steps']) for j in jobs)} 步"
    if not args.execute:
        dimensions = disk_summary(doc)
        if doc and "回转剖面" in doc["features"]:
            import lathe93
            op=specs[0]["operations"][0]
            dimensions = lathe93.dimensions(op["points"])+lathe93.frame_note(op)
            if len(specs[0]["operations"])>1:
                from flange96 import note
                dimensions+="，"+note(specs[0])
        if dimensions:
            line += "；" + dimensions
        if doc and doc["labels"].get("轮廓厚度")=="profileT":
            base,*cuts=specs[0]["operations"]
            n=sum(len(p)==4 for p in base["points"])
            holes=sum(len(op.get("centers",())) for op in cuts)
            slots=sum(op["kind"]=="plane_extrude" and "profile_cut" not in op for op in cuts)
            line+=f"；厚{base['length']:g}，{len(base['points'])}边含{n}弧，{holes}孔{slots}槽"
            if any("profile_cut" in op for op in cuts):
                from recess90 import counts
                line+=counts(cuts)
            counterbores=sum(len(op["centers"]) for op in cuts if "counterbore" in op)
            if counterbores:line+=f"，含{counterbores}沉孔"
            rims=[f"孔{k[5:]}R{v:g}" for k,v in doc["parameters"].items() if k.startswith("hullR")]
            if rims:line+="；包络随孔心移动 "+"、".join(rims)
            if "grid1First" in doc["parameters"]:
                from grid89 import summary
                line+="；"+summary(doc["parameters"])
        print("预览  "+line)
        return 0
    display = args.out or Path(time.strftime("zw_%Y%m%d_%H%M%S"))
    out = display.absolute()
    model_job.build(specs,out,True,fields=args.fields,quiet=True)
    if doc:
        from assembly import digest
        file = out/"pack"/(jobs[0]["name"]+".Z3PRT")
        write_json(out/"design.json",doc)
        write_json(out/"design_state.json",dict(format=1,generation=0,method="新建",changes={},
                   linked=[],parent_sha256=None,sha256=digest(file),design_sha256=design.fingerprint(doc)))
    else:
        write_json(out/"零件别名.json",dict(drivers={
            job["name"]:{"内半径":"bR03","外半径":"bR01","长度":"bZ02"} for job in jobs}))
    (out/"compact.txt").write_text(text,encoding="utf-8")
    print(line+f"。1 次会话，已重开，见 {display/'pack'}")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
