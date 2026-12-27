"""Record-backed corner slots, obround lands and variable web arrays."""
import re
from assembly import require


def mount_slots(part, match):
    length, width, axis, mx, my, pad, lift = match.groups()
    along_x = axis.upper() == "X"
    require("L" in part.params and "foot" not in part.params, "四角安装槽需要无四角孔的矩形底板")
    for key, label, value in (("mountL","安装槽长度",length), ("mountW","安装槽宽度",width),
                              ("marginX","X边距",mx), ("marginY","Y边距",my)):
        part.bind(key,label,value)
    part.labels.update({"槽长":"mountL","槽宽":"mountW","安装槽长":"mountL","安装槽宽":"mountW"})
    if pad:
        part.bind("landW","垫台外扩",pad)
        part.bind("landH","垫台高度",lift)
    part.formulas.update(slotX="L/2-marginX",slotY="W/2-marginY",
                         mountR="mountW/2",mountA="(mountL-mountW)/2",
                         landR="mountR+landW" if pad else "mountR",
                         slotDX="landR+mountA" if along_x else "landR",
                         slotDY="landR" if along_x else "landR+mountA")
    # Check the two extreme cap centres of one quadrant against the actual
    # rounded base. Reflection gives the same clearance in the other three.
    part.checks.update({"长圆孔总长":"0 < mountW < mountL",
                        "安装槽X间隙":"slotDX < slotX", "安装槽Y间隙":"slotDY < slotY"})
    for sign in ("+", "-"):
        x = "slotX"+sign+"mountA" if along_x else "slotX"
        y = "slotY" if along_x else "slotY"+sign+"mountA"
        part.inside("安装槽端部"+sign,x,y,"landR")
    features = part.doc["features"]
    positions = features["安装槽位置"] = []
    cuts = features["安装槽"] = []
    if pad:
        pads = features["垫台"] = []
    for sx,sy in (("",""),("-",""),("-","-"),("","-")):
        def add(radius, z, depth, cut):
            a = "mountA"
            points = [["=-"+a,"=-"+radius], ["="+a,"=-"+radius,"="+a+"+"+radius,0],
                      ["="+a,"="+radius], ["=-"+a,"="+radius,"=-"+a+"-"+radius,0]]
            return part.add("plane_extrude", origin=["="+sx+"slotX","="+sy+"slotY",z],
                            x_axis=[1,0,0] if along_x else [0,1,0], normal=[0,0,1],
                            points=points, length=depth, cut=cut)
        if pad:
            pads.append(add("landR","=t/2","=t/2+landH",False))
        index = add("mountR",-1,"=t+landH+2" if pad else "=t+2",True)
        cuts.append(index)
        positions.append(index+["origin"])


def webs(part, match):
    """Keep the two outer webs fixed, fill the span symmetrically."""
    n,thickness,span,run,height = match.groups()
    require("H" in part.params and "webT" not in part.params, "先建斜耳，再指定一组加强筋")
    part.params["webCount"] = int(n)
    part.labels.update({"筋数":"webCount","筋数量":"webCount","加强筋数量":"webCount"})
    for k,label,v in zip(("webT","span","run","high"),("筋厚","筋跨距","筋长","筋高"),
                         (thickness,span,run,height)):
        part.bind(k,label,v)
    part.labels.update({"筋宽":"webT", "筋厚度":"webT", "筋高度":"high"})
    part.formulas["webPitch"] = "span/max(1,webCount-1)"
    part.checks.update({"筋数":"2 <= webCount <= 32","筋间距":"0 < webT < webPitch",
                        "筋跨距":"span+webT < earW", "筋脚":"earT/(2*c) < run < L/2-x",
                        "筋高":"0 < high < H"})
    web = part.brace_profile()
    index = part.add("linear_pattern",count="=webCount",delta=[0,"=-webPitch",0],operations=[web])
    part.doc["features"]["加强筋"] = [index]


def finalize(part):
    if "webCount" not in part.params:
        return
    # The middle ribs must stop short of the eye region, unlike two flanking ribs.
    if "earD" in part.params:
        part.checks["加强筋避让耳凸台"] = "high < H + earT*s/2-earD*c/2"
    elif "eye" in part.params:
        mouth = "eye+2*ch" if "ch" in part.params else "eye"
        part.checks["加强筋避让耳孔"] = f"high < H + earT*s/2-({mouth})*c/2"


def number(text):
    if text.isascii():
        return text
    return str("零一二三四五六七八九十".index(text))


def edit(text, labels):
    if labels.get("倾角") == "tilt_deg":
        name = re.match(r"^(?:斜耳|耳板)的?(?:倾斜?角度?|角度)",text)
        if name and labels.get(name[0],"tilt_deg") == "tilt_deg":
            text = "倾角" + text[name.end():]
        text = re.sub(r"^倾角(?:调为|调整到|设成)", "倾角改为", text)
    if labels.get("垫台高度") == "landH":
        text = re.sub(r"^垫台加高(?=\d)", "垫台高度增加", text)
    if labels.get("安装槽长度") == "mountL":
        text = re.sub(r"^(?:四角)?(?:长圆孔|腰形?孔|安装槽)(?:的)?(长|宽|位置)", r"安装槽\1", text)
    if labels.get("筋数") == "webCount":
        n = r"([0-9]{1,2}|[一二三四五六七八九十])"
        change = re.fullmatch(n + r"根?(?:加强)?筋(?:改为|改到|改成|改)" +
                              n + r"(?:根(?:加强)?筋?|筋)", text)
        if change:
            text = "筋数从" + number(change[1]) + "改为" + number(change[2])
        text = re.sub(r"^(筋数|筋数量|加强筋数量)(改为|改到|改成|改)([一二三四五六七八九十])根?$",
                      lambda p: p[1] + p[2] + number(p[3]), text)
    return text


def describe(doc, spec, focus):
    """Values come from the linked design. Never infer from a filename or shape."""
    features, labels = doc.get("features", {}), doc["labels"]
    p = doc["parameters"]
    notes = []
    if labels.get("安装槽长度") == "mountL" and "安装槽位置" in features:
        if not focus or focus in ("安装槽","四角长圆孔","槽","腰孔","垫台","长圆孔"):
            paths = features["安装槽位置"]
            op = spec["operations"][paths[0][0]]
            axis = "X" if op["x_axis"] == [1,0,0] else "Y"
            summary = f'{len(paths)}×安装槽 {p["mountL"]:g}×{p["mountW"]:g} 沿{axis}'
            if focus:
                x,y,_ = op["origin"]
                summary += f'，槽心 (±{x:g},±{y:g})'
            if "垫台" in features:
                summary += f'，垫台外扩{p["landW"]:g} 高{p["landH"]:g}'
            notes.append(summary)
    if labels.get("筋数") == "webCount" and "加强筋" in features:
        if not focus or focus in ("筋","加强筋","筋数","筋组"):
            summary = f'{p["webCount"]}筋 厚{p["webT"]:g} 跨距{p["span"]:g}'
            if focus:
                summary += f'，长{p["run"]:g} 高{p["high"]:g}，间距{p["span"]/(p["webCount"]-1):.4g}'
            notes.append(summary)
    return notes
