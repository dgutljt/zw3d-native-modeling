"""Row-major rectangular patterns with editable, independently numbered holes."""
from decimal import Decimal
import re

from assembly import require
from profile87 import POINT, SIZE


_GRID = re.compile(rf"(?:矩形)?(?:通)?孔阵列({POINT})([1-9][0-9]?)列([1-9][0-9]?)行"
                   rf"列距{SIZE}行距{SIZE}(?:[DdØφΦ⌀]|直径){SIZE}")


def add(part, frame, text, number, first, remaining):
    hit = _GRID.fullmatch(text)
    require(hit,"请给首孔中心、列数、行数、两个间距及孔径，如 孔阵列(14,14)8列6行列距20行距20D6")
    point,cols,rows,du,dv,d = hit.groups()
    cols,rows = int(cols),int(rows)
    require(min(cols,rows)>=2 and cols*rows<=remaining,"矩形阵列至少2列2行，轮廓累计最多64处孔槽")
    u,v = map(Decimal,point[1:-1].split(","))
    du,dv,d = map(Decimal,(du,dv,d))
    require(0<d<min(du,dv),"阵列孔径须为正且小于列距和行距")
    prefix = f"grid{number}"
    # Fixed membership keeps hole numbers stable after individual exceptions.
    part.params.update({prefix+"First":first,prefix+"Cols":cols,prefix+"Rows":rows,
                        prefix+"StartU":float(u),prefix+"StartV":float(v)})
    for axis,label,value in (("U","列距",du),("V","行距",dv),("D","基准孔径",d)):
        key = prefix+axis
        part.bind(key,f"阵列{number}"+label,value)
        for suffix in ([label,"孔径"] if axis=="D" else [label]):
            part.labels[f"阵列{number}"+suffix] = key
            part.labels[f"孔阵列{number}"+suffix] = key
    for i in range(cols*rows):
        row,col = divmod(i,cols)
        center = [float(u+col*du),float(v+row*dv)]
        index = first+i
        key = f"bore{index}"
        part.bind(key,f"通孔{index}直径",d)
        part.labels[f"孔{index}直径"] = key
        part.labels[f"孔{index}孔径"] = key
        part.add("plane_holes",**frame,length="=profileT+2",d="="+key,centers=[center])
    return cols*rows


def aliases(part):
    for axis,label in (("U","列距"),("V","行距"),("D","基准孔径"),("D","孔径")):
        for prefix in ("阵列","孔阵列"):
            part.labels[prefix+label] = "grid1"+axis
        if label!="孔径":
            part.labels[label] = "grid1"+axis


def _range(params,prefix):
    first,cols,rows = (params.get(prefix+field) for field in ("First","Cols","Rows"))
    require(all(type(n) is int for n in (first,cols,rows)) and first>=1 and min(cols,rows)>=2
            and first+cols*rows<=65,"阵列编号或范围异常，请核对上轮设计")
    return first,cols,rows


def follow(doc, changes, words):
    """Move actual coordinates by the pitch delta, keeping manual offsets.

    Every bore stores its current absolute position and diameter, so individual
    moves, original-value checks and the existing partial-edit syntax still work.
    Return the dependent values separately to keep the edit receipt compact.
    """
    params = doc["parameters"]
    linked = {}
    for key,target in changes.items():
        if not key.startswith("grid"):
            continue
        match = re.fullmatch(r"grid([1-9][0-9]?)([UVD])",key)
        require(match,"阵列首孔编号和行列数固定，重新布孔请另建轮廓")
        number,axis = match.groups()
        prefix = key[:-1]
        first,cols,rows = _range(params,prefix)
        diameter = axis=="D"
        if diameter:
            text = re.sub(r"\s+","",words)
            explicit = any(name in text for name,k in doc["labels"].items()
                           if k==key and name.endswith("基准孔径"))
        delta = Decimal(str(target))-Decimal(str(params[key]))
        for i in range(cols*rows):
            row,col = divmod(i,cols)
            var = f"bore{first+i}"+("" if diameter else axis)
            require(var in params,"阵列中缺少独立孔，请核对上轮设计")
            require(var not in changes,f"孔{first+i}与阵列{number}重复指定同一尺寸，请分两步改")
            if diameter and params[var]!=params[key]:
                require(explicit,
                        f"阵列{number}已有不同孔径。如需保留直径差，请用“阵列{number}基准孔径改为{target:g}”")
            factor = 1 if diameter else col if axis=="U" else row
            if not factor or not delta:
                continue
            value = float(Decimal(str(params[var]))+factor*delta)
            require((0<value<=100000 if diameter else abs(value)<=100000),
                    f"阵列{number}联动后孔{first+i}尺寸或孔位越界")
            linked[var] = value
    return linked


def summary(params):
    lines = []
    for i in range(1,17):
        prefix = f"grid{i}"
        if prefix+"D" not in params:
            break
        first,cols,rows = _range(params,prefix)
        u,v,du,dv,d = (params[prefix+k] for k in ("StartU","StartV","U","V","D"))
        end = first+cols*rows-1
        line = f"阵列{i} 孔{first}–{end} 基点({u:g},{v:g}) {cols}列{rows}行，列距{du:g}行距{dv:g}，基准孔径{d:g}"
        exceptions = []
        for index in range(first,end+1):
            row,col = divmod(index-first,cols)
            key = f"bore{index}"
            if (params[key]!=d or abs(params[key+"U"]-u-col*du)>1.e-7
                    or abs(params[key+"V"]-v-row*dv)>1.e-7):
                exceptions.append(f"孔{index}")
        if exceptions:
            line += "，单改"+"、".join(exceptions[:3])+(f"等{len(exceptions)}孔" if len(exceptions)>3 else "")
        lines.append(line)
    return "；".join(lines[:2])+(f"等{len(lines)}组" if len(lines)>2 else "")
