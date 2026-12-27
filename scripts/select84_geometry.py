"""Decode measured faces and edges. Entity numbers belong only to one scan."""
from collections import defaultdict
import math

from assembly import require
from edit import _sample

EPS = .001
WALLS = ("hole", "shaft", "cylinder")
EDGES = ("line", "circle", "edge")


def near(a, b, eps=EPS):
    return abs(a-b) <= eps


def same_axis(a, b):
    k = a["axis"]
    return k >= 0 and k == b["axis"] and all(
        near(a["p"][i], b["p"][i], .0001) for i in range(3) if i != k)


def _join(faces):
    """Merge only patches of one supporting cylinder with equal axial limits."""
    groups = defaultdict(list)
    merged = []
    for f in faces:
        k, box, d = f["axis"], f["box"], f["d"]
        if f["kind"] in WALLS and k >= 0:
            same = groups[f["kind"], k]
            hit = next((a for a in same if near(a["d"], d, .0001) and same_axis(a, f)
                        and all(near(a["box"][i], box[i], .0001) for i in (k, k+3))), None)
            if hit is not None:
                hit["ids"].extend(f["ids"])
                hit["area"] += f["area"]
                hit["adj"].update(f["adj"])
                hit["box"] = [(min if i<3 else max)(x,y)
                              for i,(x,y) in enumerate(zip(box,hit["box"]))]
                continue
            same.append(f)
        merged.append(f)
    for f in merged:
        f["adj"] = sorted(f["adj"].difference(f["ids"]))
        d, k, box = f["d"], f["axis"], f["box"]
        if f["kind"] in WALLS and k >= 0:
            span = box[k+3]-box[k]
            full = math.pi*d*span
            # A tooth root, slot or fillet is not a free standing bore.
            f["complete"] = (span > .0001 and d > .0002 and
                all(near(box[i],f["p"][i]-d/2) and near(box[i+3],f["p"][i]+d/2)
                    for i in range(3) if i != k) and
                abs(f["area"]-full) <= max(.00001, .001*full))
    return merged


def _trim_wall(a, incident):
    """Use both circular trims when the SDK face box bounds its support too.

    Check all exterior edges, both rim centers and diameters, measured area
    and coverage at each end. Internal seams between two patches don't count.
    """
    k, d, box = a["axis"], a["d"], a["box"]
    if k < 0 or a["kind"] not in WALLS or len(a["ids"]) > 2:
        return
    ids = set(a["ids"])
    rims = [e for i in ids for e in incident[i] if not ids.issuperset(e["adj"])]
    if not rims or not all(e["kind"] == "circle" and same_axis(a,e) and near(e["d"],d,.0001)
                           for e in rims):
        return
    lo,hi = (op(e["p"][k] for e in rims) for op in (min,max))
    if hi-lo<=.0001 or lo<box[k]-EPS or hi>box[k+3]+EPS:
        return
    full = math.pi*d*(hi-lo)
    if not d>.0002 or abs(a["area"]-full)>max(.00001,.001*full):
        return
    if any(not (near(e["p"][k],lo,.0001) or near(e["p"][k],hi,.0001)) for e in rims):
        return
    for end in (lo,hi):
        ring = [e for e in rims if near(e["p"][k],end,.0001)]
        if not all(any(i in e["adj"] for e in ring) for i in ids):
            return
        for j in range(3):
            if j==k:
                continue
            if not (near(min(e["box"][j] for e in ring),a["p"][j]-d/2) and
                    near(max(e["box"][j+3] for e in ring),a["p"][j]+d/2)):
                return
    # Native re-location uses the original SDK limits, not corrected trim limits.
    a["native_span"] = [box[k],box[k+3]]
    a["p"][k] = (lo+hi)/2
    a["box"] = [v-d/2 for v in a["p"]]+[v+d/2 for v in a["p"]]
    a["box"][k],a["box"][k+3] = lo,hi
    a["complete"] = True
    a["rim_ids"] = sorted(e["ids"][0] for e in rims)


def geometry(rows, phase="before"):
    sample = _sample(rows, phase)
    require(len(sample["bodies"]) == 1, "请选择独立的单实体零件")
    faces, edges, skipped = {}, [], 0
    for row in rows:
        if len(row) < 2 or row[1] != phase or row[0] not in ("face84","edge84","skip84"):
            continue
        if row[0] == "skip84":
            skipped += 1
            continue
        face = row[0] == "face84"
        require((len(row) == 21 if face else len(row) >= 17) and row[2] == "0", "几何记录不完整")
        i, kind = int(row[3]), row[4]
        if face:
            k, sign, d = int(row[5]), int(row[6]), float(row[7])
            data = list(map(float,row[8:]))
            n, area, adj = data[9:12], data[12], set()
        else:
            if kind == "other":
                kind = "edge"
            k, sign, d = int(row[14]), 0, float(row[15])
            data = list(map(float,row[5:14]))
            n, area, adj = [0.,0.,0.], 0., sorted(set(map(int,row[16:])))
        box = data[3:9]
        require(i > 0 and k in (-1,0,1,2) and sign in (-1,0,1) and d >= 0 and area >= 0
                and all(math.isfinite(v) and abs(v) <= 1.e7 for v in [d,*data[:9],*n])
                and math.isfinite(area) and all(box[j] <= box[j+3] for j in range(3)),
                "几何记录超限或损坏")
        item = dict(kind=kind, ids=[i], axis=k, sign=sign, d=d, p=data[:3], box=box,
                    n=n, area=area, adj=adj, complete=False)
        if face:
            require(i not in faces, "重复面记录")
            faces[i] = item
        else:
            edges.append(item)
    require(faces, "未读取到零件表面")
    incident = defaultdict(list)
    for e in edges:
        for i in e["adj"]:
            require(i in faces, "边的邻面不在扫描结果内")
            faces[i]["adj"].update(e["adj"])
            incident[i].append(e)
    items = _join(faces.values())
    for a in items:
        _trim_wall(a,incident)
    return dict(items=items+edges, box=sample["bodies"][0]["box_mm"], skipped=skipped)


def reacquire(target, items, to=None):
    """Never carry SDK IDs across a save, reopen or change of input."""
    k, kind = target["axis"], target["kind"]
    def fits(a):
        if (a["kind"],a["axis"],a["sign"]) != (kind,k,target["sign"]):
            return False
        if to is None:
            return (near(a["d"],target["d"],.0001)
                    and all(near(x,y) for key in ("box","p") for x,y in zip(a[key],target[key])))
        if kind == "plane":
            return same_axis(target,a) and near(a["p"][k],to,.0001)
        return (same_axis(target,a) and near(a["d"],to,.0001) and a["complete"]
                and a["box"][k]-EPS <= target["p"][k] <= a["box"][k+3]+EPS)
    matches = [a for a in items if fits(a)]
    require(len(matches) == 1, "几何指代已变化或不唯一，请重新指定方向、孔径和位置")
    return matches[0]


def closed_edges(g):
    # The shape flag alone can miss detached inner trims after a radius change.
    # Seams and degenerate edges were excluded in the native scan.
    require(not any(a["kind"] in EDGES and len(a["adj"]) < 2 for a in g["items"]),
            "存在单侧边，无法确认实体闭合。保留上轮，不交付本轮")


def verify(rows, plan, old, new):
    closed_edges(new)
    before, after = (_sample(rows,p) for p in ("before","after"))
    roots = [r[1:] for r in rows if r[0] == "edit_root"]
    require(len(roots)==2 and roots[0][1] and roots==[[p,roots[0][1]] for p in ("before","after")]
            and before["material"]==after["material"] and len(after["features"])>len(before["features"]),
            "重开后根名、材料或特征历史不符")
    ops = plan["operations"]
    picked = defaultdict(list)
    for r in rows:
        if r[0] == "picked84":
            picked[int(r[1])].append(float(r[3]))
    require(len(picked)==len(ops), "选面记录不完整")
    results, measurements, used = [], [], set()
    extent = old["box"].copy()
    permitted = set()
    for i,(a,op) in enumerate(zip(plan["selected"],ops)):
        k = a["axis"]
        require(len(picked[i])==len(a["ids"]) and all(near(x,op["before"],.0001) for x in picked[i]),
                "编辑前实测目标不符")
        b = reacquire(a,new["items"],op["to"])
        require(not used.intersection(b["ids"]), "重开后多个目标合为一处")
        used.update(b["ids"])
        if op["kind"] == 1:
            end = k+(3 if a["sign"]>0 else 0)
            if near(extent[end],op["before"]):
                extent[end] = op["to"]
        elif op["side"] == 2:
            for j in range(3):
                if j != k:
                    for t in (j,j+3):
                        if near(extent[t],a["box"][t]):
                            permitted.add(t)
        results.append(b)
        value = b["p"][k] if op["kind"] == 1 else b["d"]
        measurements.append(dict(before_mm=picked[i][0],after_mm=value,faces=len(b["ids"])))
    require(all(j in permitted or near(x,y) for j,(x,y) in enumerate(zip(extent,new["box"]))),
            "重开后外包络发生意外变化")
    # For a diameter-only change, retain every complete axial wall, including
    # non-selected holes of the same diameter and concentric adjacent steps.
    if all(o["kind"] == 2 for o in ops):
        def walls(g):
            return [a for a in g["items"] if a["kind"] in ("hole","shaft") and a["complete"]]
        remaining = walls(new)
        updates = {tuple(a["ids"]):o["to"] for a,o in zip(plan["selected"],ops)}
        for a in walls(old):
            to = updates.get(tuple(a["ids"]),a["d"])
            b = reacquire(a,remaining,to)
            remaining.remove(b)
        require(not remaining, "重开后出现额外的完整圆柱壁")
    signs = {math.copysign(1,(o["to"]-o["before"])*(
        a["sign"] if o["kind"]==1 else (1 if o["side"]==2 else -1)))
        for a,o in zip(plan["selected"],ops)}
    if len(signs)==1:
        require((after["volume_mm3"]-before["volume_mm3"])*next(iter(signs))>1.e-8,
                "重开后体积变化方向不符")
    record = dict(before=before,after=after,measurements=measurements,root=roots[0][1],
                  operations=ops,geometry_references=results)
    return results, record
