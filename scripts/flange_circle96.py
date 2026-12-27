"""Explicit edits of one complete, coaxial bolt circle. No persistent constraints."""
import cmath
import math
import re

from assembly import require
import design_cn as cn
import lathe93


_PCD = ("分布圆直径","分度圆直径","孔圈直径","PCD")
_SIZE = ("端面孔直径","端面孔孔径","孔组孔径","孔阵孔径")
_P, _D = "_endPCD", "_endD"
_ERROR = "需要绕回转轴完整均布的单圈端面孔（至少3孔），请核对孔位或按孔号修改"


def _fit(spec):
    """Fit one regular polygon at the local origin, returning directions in input order."""
    cuts = spec["operations"][1:]
    n = len(cuts)
    if not 3<=n<=64:
        return None
    points = [complex(*cut["centers"][0]) for cut in cuts]
    order = sorted(range(n),key=lambda i:cmath.phase(points[i]))
    units = [None]*n
    for k,i in enumerate(order):
        units[i] = cmath.rect(1,math.tau*k/n)
    # The fitted vector contains both radius and phase. A rounded input point
    # and the fitted vector can each contribute sqrt(2)/2 * 10^-6 mm error.
    axis = sum(z*w.conjugate() for z,w in zip(points,units))/n
    r = abs(axis)
    if r<=1.e-6 or any(abs(z-axis*w)>min(1.42e-6,r*.001) for z,w in zip(points,units)):
        return None
    pcd = 2*r
    pcd = round(pcd,5) if abs(pcd-round(pcd,5))<=1.42e-6 else round(pcd,6)
    sizes = {cut["d"] for cut in cuts}
    return pcd, (sizes.pop() if len(sizes)==1 else None), [w*axis/r for w in units]


def describe(spec):
    result = _fit(spec)
    require(result,_ERROR)
    pcd,d,units = result
    size = f"孔径{d:.12g} mm" if d is not None else "孔径不等，请按孔号改径"
    return f"{spec['name']} 端面孔阵 {len(units)}孔 PCD{pcd:.12g} mm，{size}"


def parse(doc,before,words,previous):
    """Parse group dimensions using the ordinary grammar, then expand to real drivers."""
    if not re.search(r"分[布度]圆|孔圈直径|PCD|端面孔(?:直径|孔径)|孔[组阵]孔径",words,re.I):
        return cn.parse(doc,words,previous)
    result = _fit(before)
    require(result,_ERROR)
    pcd,d,units = result
    names = {**dict.fromkeys(_PCD,_P),**dict.fromkeys(_SIZE,_D)}
    # These two names only exist while parsing. Never store derived values in the job.
    require(not ({_P,_D}&doc["parameters"].keys() or names.keys()&doc["labels"].keys()),
            "孔阵参数名冲突，请按孔号修改")
    proxy = dict(doc,parameters={**doc["parameters"],_P:pcd,_D:d or 0},
                 labels={**doc["labels"],**names})
    changes,guards = cn.parse(proxy,words,previous)
    require(not {k.casefold() for k in guards}&{k.casefold() for k in (*names,_P,_D)},
            "请直接给孔阵的目标尺寸，保持中心位置可写“孔位不变”")
    target = changes.pop(_P,None)
    size = changes.pop(_D,None)
    require(target is None or target>0,"分布圆直径须为正数")
    require(size is None or d is not None,"各孔直径不一致，请按孔号修改孔径")
    require(size is None or size>0,"端面孔直径须为正数")
    for k,(unit,op) in enumerate(zip(units,doc["model"]["operations"][1:]),1):
        key = f"bore{k}"
        u,v = key+"U",key+"V"
        require(op["d"]=="="+key and op["centers"]==[["="+u,"="+v]],
                "孔阵需要每孔独立的孔径和中心位置")
        require(u not in changes and v not in changes,"孔阵整体修改和单孔移位请分两轮")
        if size is not None:
            require(key not in changes,"整圈改径和单孔改径请分两轮")
            changes[key] = size
        if target is not None and target!=pcd:
            pos = unit*(target/2)
            changes[u],changes[v] = round(pos.real,6) or 0.,round(pos.imag,6) or 0.
    return changes,guards


def short(doc,spec,keys,before=None):
    """Bound receipts while preserving the full per-hole change list on disk."""
    n = len(spec["operations"])-1
    if n<3 or len(keys)<3 or "端面孔" not in doc.get("features",{}) or not lathe93.active(doc):
        return ""
    group = {f"bore{i}" for i in range(1,n+1)}
    uv = {k+a for k in group for a in "UV"}
    changed = set(keys)
    moved = all(k+"U" in changed or k+"V" in changed for k in group)
    sized = group<=changed
    if not (moved or sized):
        return ""
    ring = _fit(spec)
    old = _fit(before) if before else None
    if not ring or sized and ring[1] is None:
        return ""
    parts = []
    for active,i,name,drivers in ((moved,0,"PCD",uv),(sized,1,"孔径",group)):
        if active:
            prefix = f"{old[i]:.12g}→" if old and old[i] is not None and old[i]!=ring[i] else ""
            parts.append(f"{name}{prefix}{ring[i]:.12g}")
            changed -= drivers
    rest = [k for k in keys if k in changed]
    parts.extend(f"{cn.label(doc,k)}{doc['parameters'][k]:.12g}" for k in rest[:3])
    return f"{n}孔 "+"、".join(parts)+(f"等{len(rest)}项" if len(rest)>3 else "")+" mm"
