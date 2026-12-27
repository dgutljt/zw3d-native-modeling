"""Short, explicit dimension language for the native plate. No inferred holes."""
import json
import math
import re
import unicodedata
from decimal import Decimal

from assembly import require

_SIZE = r"(?:\d{1,6}(?:\.\d{1,3})?|\.\d{1,3})"
_SIGNED = r"[+-]?"+_SIZE
_CORNER = r"(?:[四4](?:个)?角(?:均为|均|统一)?(?:倒?圆角|倒圆)?|圆角)(?:半径)?"
_SLOT = r"(?:长圆通槽|长圆槽|长圆孔|腰形通槽|腰形槽)"
_START = re.compile(r"^(?:请)?(?:建|创建|新建|生成|画|做)?(?:一块|一个|一件)?(?:原生)?参数(?:化)?(?:矩形)?板")
_AXES = {"右":("X",1),"左":("X",-1),"上":("Y",1),"下":("Y",-1)}


def is_job(root):
    path = root/"verified.json"
    if not path.is_file() or path.stat().st_size>2000000 or (root/"design.json").exists():
        return False
    try:
        info = json.loads(path.read_text("utf-8-sig"))
    except (UnicodeError, ValueError):
        return False
    return isinstance(info,dict) and info.get("plate90")==1


def clean(text):
    text = unicodedata.normalize("NFKC",text.strip().rstrip("。")).replace("−","-")
    require(len(text)<=512 and not re.search(r"\d[ \t]+\d",text), "请用明确的板和孔尺寸，数字中不能有空格")
    return re.sub(r"[ \t]+","",text)


def clauses(text):
    # A pair is a single item, including after full-width punctuation normalisation.
    text = re.sub(rf"\(({_SIGNED}),({_SIGNED})\)",r"(\1:\2)",text)
    return re.split(r"[,;\n]+",text.strip(",;\n"))


def create(text):
    if not _START.match(text.replace(" ","")[:26]):
        return None
    words = _START.sub("",clean(text),1).lstrip(":,;")
    first,*more = clauses(words)
    dims = re.fullmatch(rf"({_SIZE})[×*xX]({_SIZE})[×*xX]({_SIZE})(?:mm|毫米)?",first)
    if not dims:
        dims = re.fullmatch(rf"长({_SIZE})宽({_SIZE})厚({_SIZE})(?:mm|毫米)?",first)
    require(dims, "原生参数板需给长×宽×厚，如 原生参数板120×80×12，通孔(-28,0)D12")
    cmd = ["--plate","--size",*dims.groups()]
    # Explicitly centered, column count first. Allow the labels and pitches
    # to be separated by commas without merging independent operations.
    rest = iter(more)
    for token in rest:
        if token.startswith(("居中孔阵", "居中矩形孔阵")):
            group = re.sub(r"(?<=孔阵)([0-9]+)[×*xX]([0-9]+)", r"\1列\2行", token)
            for _ in range(4):
                grid = re.fullmatch(
                    rf"居中(?:矩形)?孔阵([0-9]+)列([0-9]+)行,?"
                    rf"(?:孔距|[Xx](?:孔)?距)({_SIZE})(?:[×*xX]|,?[Yy](?:孔)?距)({_SIZE}),?"
                    rf"(?:[DdØφΦ⌀]|孔径|直径)({_SIZE})(?:mm|毫米)?", group)
                if grid:
                    break
                group += "," + next(rest, "")
            require(grid, "居中孔阵请按列、行、X 距、Y 距、孔径给出，如 居中孔阵3列2行，孔距38×42，D10")
            cmd += ["--grid", *grid.groups()]
            continue
        corner = re.fullmatch(rf"({_CORNER})([Rr]?)({_SIZE})(?:[mM]{{2}}|毫米)?", token)
        if corner:
            require(corner[2] or "圆" in corner[1] or "半径" in corner[1],
                    "请明确四角圆角半径，如 四角R12")
            require("--corner" not in cmd, "四角共用一个半径，只指定一次")
            cmd += ["--corner", corner[3]]
            continue
        slot = re.fullmatch(rf"(水平|横向|竖直|竖向|纵向)?{_SLOT}(?:中心)?\(({_SIGNED}):({_SIGNED})\)"
                            rf"(?:总)?长({_SIZE})宽({_SIZE})(?:沿([XxYy]))?", token)
        if slot:
            orient,x,y,length,width,axis = slot.groups()
            direction = "X" if orient in ("水平","横向") else "Y" if orient else ""
            require((axis or direction) and not (axis and direction and axis.upper()!=direction),
                    "长圆通槽需明确沿 X 或 Y，不能同时给出相反方向")
            require("--slot" not in cmd, "参数板最多一条长圆通槽")
            cmd += ["--slot",x,y,length,width,(axis or direction).upper()]
            continue
        if re.match(rf"(?:水平|横向|竖直|竖向|纵向)?{_SLOT}",token):
            raise ValueError("请给通槽中心、总长、宽及方向，如 长圆通槽(0,45)总长52宽10沿X")
        center = re.fullmatch(rf"中心(?:大|通)?孔(?:[DdØφΦ⌀]|直径)({_SIZE})(?:mm|毫米)?",token)
        hole = re.fullmatch(rf"(?:定位|独立)?(?:通)?孔\(({_SIGNED}):({_SIGNED})\)(?:[DdØφΦ⌀]|直径)({_SIZE})(?:mm|毫米)?",token)
        named = re.fullmatch(r"(材料|材质|命名)([\w.-]{1,40})",token)
        if center:
            cmd += ["--hole","0","0",center[1]]
        elif hole:
            cmd += ["--hole",*hole.groups()]
        elif named:
            flag = "--title" if named[1]=="命名" else "--material"
            require(flag not in cmd and not named[2].startswith("-"),"材料和名称只指定一次，不能以 - 开头")
            cmd += [flag,named[2]]
        else:
            raise ValueError("请分项列出通孔坐标及直径、名称或材料。可同时指定两处独立通孔和一组居中孔阵")
    return cmd


def revised(v, phrase):
    from plate90 import validate, number, grid_keys
    aliases={}
    for key,names in (("plateL","长 长度 板长"),("plateW","宽 宽度 板宽"),("plateT","厚 厚度 板厚")):
        aliases.update({s:key for s in names.split()})
    if "slotAxis" in v:
        aliases.update({"槽长":"slotL","槽总长":"slotL","槽长度":"slotL","槽总长度":"slotL",
                        "槽宽":"slotW","槽宽度":"slotW","槽中心X":"slotX","槽中心Y":"slotY",
                        "槽X":"slotX","槽Y":"slotY"})
    if "cornerR" in v:
        aliases["四角R"] = "cornerR"
    grid = "gridCols" in v
    mixed = grid and "holeX" in v
    if grid:
        diameter = grid_keys(v)[-1]
        aliases.update({"X孔距":"pitchX", "X距":"pitchX", "列距":"pitchX", "横向孔距":"pitchX",
                        "Y孔距":"pitchY", "Y距":"pitchY", "行距":"pitchY", "纵向孔距":"pitchY",
                        "孔阵孔径":diameter,"孔阵直径":diameter,"阵列孔径":diameter})
        if not mixed:
            aliases.update({"孔径":diameter, "孔直径":diameter, "通孔直径":diameter})
    def hole(no):
        require(not grid or mixed and no, "请指定独立孔编号，孔阵仅可整组改孔距或孔径")
        require(no in ("1","2") or not no and "hole2X" not in v and "holeX" in v,
                "请指定孔1或孔2")
        k = "hole2" if no=="2" else "hole"
        require(k+"X" in v,"上轮未建该孔。改变孔数请另建参数板")
        return k
    for n in ("1","2",""):
        if not n and (grid or "hole2X" in v or "holeX" not in v):
            continue
        key="hole2" if n=="2" else "hole"
        if key+"X" not in v:
            continue
        if n and v[key+"X"] == v[key+"Y"] == 0:
            aliases.update({s:key+"D" for s in ("中心孔径","中心孔直径","中心孔孔径","中心大孔直径","中心通孔直径")})
        for prefix in ("孔"+n,"通孔"+n):
            for suffix,axis in (("直径","D"),("孔径","D"),("径","D"),("中心X","X"),("中心Y","Y"),
                                ("X","X"),("Y","Y"),("横坐标","X"),("纵坐标","Y")):
                aliases[prefix+suffix]=key+axis
    changes={}
    guards=set()
    def set_one(key,val):
        require(key not in changes,"同一尺寸请只改一次")
        changes[key]=float(val)
    for word in clauses(clean(phrase)):
        word=re.sub(r"(?<=\d)(?:毫米|[mM]{2})(?=$|改|设)", "", word)
        slot = re.match(rf"(?:{_SLOT}|(?:通)?槽)(?:1(?!\d))?",word)
        if slot:
            require("slotAxis" in v,"上轮无长圆通槽，增加通槽请新建参数板")
            word = "槽"+word[slot.end():]
        corner = re.match(rf"{_CORNER}[Rr]?(?=从|改|设|增|减|加|保持|不)", word)
        if corner:
            require("cornerR" in v, "上轮为直角板，增加四角圆角请新建参数板")
            word = "四角R" + re.sub(r"^从[Rr]", "从", word[corner.end():])
        if grid:
            word = re.sub("^[xy](?=(?:孔)?距)",lambda m:m[0].upper(),word)
        keep=re.fullmatch(r"(.+?)(?:保持)?(?:不变|不动)",word)
        if keep:
            scope=keep[1]
            target=re.fullmatch(r"(?:通)?孔([12])(?:位置|孔位|中心)",scope)
            if slot and scope in ("槽","槽位","槽中心","槽位置","槽尺寸"):
                if scope == "槽":
                    guards.update(("slotX","slotY","slotL","slotW"))
                else:
                    guards.update(("slotL","slotW") if scope=="槽尺寸" else ("slotX","slotY"))
            elif scope in ("孔位","孔径") and (grid or "holeX" in v):
                keys = ("pitchX","pitchY","holeX","holeY","hole2X","hole2Y") if scope=="孔位" else ("holeD","hole2D","gridD")
                guards.update(k for k in keys if k in v)
            elif scope=="孔距" and grid:
                guards.update(("pitchX","pitchY"))
            elif scope in ("孔阵","阵列") and grid:
                guards.update(("pitchX","pitchY",diameter))
            elif scope=="中心孔" and "中心孔径" in aliases:
                guards.update(aliases["中心孔径"][:-1]+axis for axis in "XYD")
            elif target:
                key=hole(target[1])
                guards.update((key+"X",key+"Y"))
            elif scope in aliases:
                guards.add(aliases[scope])
            else:
                raise ValueError("请明确要保持的板尺寸、孔位或孔径")
            continue
        if grid:
            double = re.fullmatch(rf"孔距(?:改为|改成|改到|设为)({_SIZE})[×*xX]({_SIZE})", word)
            if double:
                set_one("pitchX", double[1])
                set_one("pitchY", double[2])
                continue
        pair=re.fullmatch(rf"(?:(?:通)?孔([12]?)|槽)(?:中心|位置)?(?:移动到|移到|移至|改为|设为)\(({_SIGNED}):({_SIGNED})\)",word)
        if pair:
            key="slot" if slot else hole(pair[1])
            set_one(key+"X",number(pair[2]))
            set_one(key+"Y",number(pair[3]))
            continue
        move=re.fullmatch(rf"(?:(?:通)?孔([12]?)|槽)(?:整体)?(?:向|往)?([上下左右])(?:移动|移|平移)({_SIZE})",word)
        if move:
            axis,sign=_AXES[move[2]]
            key=("slot" if slot else hole(move[1]))+axis
            set_one(key,Decimal(str(v[key]))+sign*Decimal(move[3]))
            continue
        symbol = "[Rr]?" if corner else "" if slot else "[DØφΦ]?"
        match=re.fullmatch(rf"(.+?)(?:从({_SIGNED}))?(改为|改成|改到|设为|增加|加|减小|减少|减){symbol}({_SIGNED})",word)
        if slot:
            require(match and match[1] in aliases, "通槽可改总长、宽或中心，如 槽长改为52，槽移到(0,45)")
        if mixed and match and match[1] in ("孔径","孔直径","通孔直径"):
            raise ValueError("有独立孔和孔阵，请指定孔1直径、孔阵孔径等")
        if corner:
            require(match and match[1]=="四角R","请明确四角共用半径，如 四角R改为16")
        require(match and match[1] in aliases, "居中孔阵可整组修改，如 X孔距改为40，孔径加2" if grid
                else "请明确改动，如 板厚改为16，孔1移到(0,0)，孔2直径加2")
        name,old,verb,raw=match.groups()
        key=aliases[name]
        if old is not None:
            require(number(old)==v[key],f"{name}当前为 {v[key]:g} mm，请核对原值")
        val=Decimal(raw)
        if verb.startswith(("增","加","减")):
            require(val>0,"相对改动请给正数")
            val=Decimal(str(v[key]))+(-val if verb.startswith("减") else val)
        set_one(key,val)
    require(changes,"请指定要修改的尺寸")
    new=validate({**v,**changes})
    require(not any(new[k]!=v[k] for k in guards),"改动与不变要求冲突，请核对")
    return new


def assignment(before,after):
    return ",".join(f"{k}={after[k]:.3f}" for k in before if before[k]!=after[k])


def edit(root,text,options):
    import plate90
    _,v,_,_=plate90.previous(root)
    delta=assignment(v,revised(v,text))
    require(delta,"原生参数板尺寸没有变化，请沿用上轮")
    return ["--plate","--next",str(root),"--set",delta,*options]


def summary(root,focus=""):
    import plate90
    _,v,path,_=plate90.previous(root)
    if focus in ("槽","槽1","通槽","通槽1"):
        require("slotAxis" in v, "上轮无长圆通槽")
        return f"{path.stem} {plate90.describe_slot(v)}，底面中心 XY mm"
    if focus and focus not in ("结构","全部","孔位","孔"):
        hit=re.fullmatch("(?:通)?孔([1-9][0-9]?)",focus)
        require(hit and "hole"+hit[1] in plate90.holes(v),"没有该孔号，请查结构")
        x,y,r=plate90.holes(v)["hole"+hit[1]]
        role = ""
        if "gridD" in v:
            role = "，独立孔" if "hole"+hit[1] in plate90.independent(v) else "，孔阵成员，尺寸整组联动"
        return f"{path.stem} 孔{hit[1]} Ø{2*r:g} ({x:g},{y:g}){role}，底面中心 XY mm"
    return f"{path.stem} 原生参数板 {plate90.describe(v)}，底面中心 XY mm"


def sequence(args,first,options):
    """Resolve every intermediate state before a new job or a single final native edit."""
    import plate90
    require(not args.names and not args.on,"参数板初建时可用命名子句，追加加工另用 --on")
    if args.next:
        root=args.next.parent if args.next.name.lower()=="pack" else args.next
        _,start,_,_=plate90.previous(root)
        inputs=[args.do,*args.then]
    else:
        seed=plate90.parser().parse_args(first[1:])
        start=plate90.plan(seed)["values"]
        inputs=args.then
    v=start
    for i,text in enumerate(inputs,1 if args.next else 2):
        try:
            prev,v=v,revised(v,text)
            require(args.final_only or prev!=v,"本步尺寸没有变化")
        except ValueError as e:
            raise ValueError(f"第 {i} 步，{e}") from e
    if args.next and args.final_only:
        require(start!=v,"末版尺寸与原版相同，请沿用上轮")
    if not args.execute:
        keep="仅建末版" if args.final_only else "逐轮保存"
        print(f"预览 {1+len(args.then)} 步，{keep}，原生参数板 {plate90.describe(v)}")
        return 0
    if not args.final_only:
        from flow86 import run_rounds
        initial=["--next",str(root)] if args.next else []
        return run_rounds([*initial,"--do",args.do],args.then,args.out,step=args.step)
    if args.next:
        return plate90.main(["--next",str(root),"--set",assignment(start,v),*options])
    # Preserve metadata and the original hole count, even after several edits.
    req=["--size",*(f"{v[k]:.3f}" for k in plate90.DIMS)]
    if "cornerR" in v:
        req+=["--corner",f"{v['cornerR']:.3f}"]
    if "slotAxis" in v:
        req+=["--slot",*(f"{v[k]:.3f}" for k in plate90.SLOT[:-1]),"XY"[v["slotAxis"]]]
    if "gridCols" in v:
        req+=["--grid",str(v["gridCols"]),str(v["gridRows"]),*(f"{v[k]:.3f}" for k in plate90.grid_keys(v)[2:])]
    for keys in plate90.HOLES:
        if keys[0] in v:
            req+=["--hole",*(f"{v[k]:.3f}" for k in keys)]
    for flag in ("--material","--title"):
        if flag in first:
            req+=first[first.index(flag):first.index(flag)+2]
    return plate90.main(req+options)


def sketch(v):
    """A pure XY projection for the local diagram. Model execution still uses plate90."""
    import plate90
    x,y,a,b = -v["plateL"]/2,-v["plateW"]/2,v["plateL"]/2,v["plateW"]/2
    t = v["plateT"]
    frame = dict(normal=[0,0,1],x_axis=[1,0,0])
    points = [[x,y],[a,y],[a,b],[x,b]]
    if "cornerR" in v:
        # Each arc starts at a tangent point and passes through the 45° point.
        r = v["cornerR"]
        q = r*(1-math.sqrt(.5))
        points = [[x+r,y],[a-r,y,a-q,y+q],[a,y+r],[a,b-r,a-q,b-q],
                  [a-r,b],[x+r,b,x+q,b-q],[x,b-r],[x,y+r,x+q,y+q]]
    operations = [dict(frame,kind="plane_extrude",origin=[0,0,0],length=t,points=points)]
    for u,w,radius in plate90.holes(v).values():
        operations.append(dict(frame,kind="plane_holes",origin=[0,0,-1],length=t+2,
                               centers=[[u,w]],d=2*radius))
    if "slotAxis" in v:
        (u,w,r),(a,b,_) = plate90.slot_ends(v).values()
        dx,dy = (0.,r) if v["slotAxis"] else (r,0.)
        points = [[u+dy,w-dx],[a+dy,b-dx,a+dx,b+dy],
                  [a-dy,b+dx],[u-dy,w+dx,u-dx,w-dy]]
        operations.append(dict(frame,kind="plane_extrude",origin=[0,0,-1],length=t+2,cut=True,points=points))
    return dict(operations=operations), dict(native_plate=True,parameters=v,labels={})


def sketch_request(args, root=None):
    """Return None for ordinary profiles, otherwise an editable plate diagram."""
    import plate90
    if root:
        if not is_job(root):
            return None
        _,v,_,_=plate90.previous(root)
        phrases=([args.do] if args.do else [])+args.then
    else:
        cmd=create(args.do or "")
        if not cmd:
            return None
        v=plate90.plan(plate90.parser().parse_args(cmd[1:]))["values"]
        phrases=args.then
    for text in phrases:
        v=revised(v,text)
    return sketch(v)
