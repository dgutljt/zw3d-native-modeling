"""Index vector PDF drawing candidates locally. Never convert paper lengths to dimensions."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import unicodedata


def _pdf():
    """Existing views.json indexes can be queried with the standard library."""
    try:
        import pymupdf as pdf
    except ImportError:
        try:
            import fitz as pdf
        except ImportError as exc:
            raise ValueError("矢量 PDF 需要本机 PyMuPDF，已有索引可用 --from 查询") from exc
    return pdf


NUM = r"(?:\d+(?:\.\d+)?|\.\d+)"
DEV = rf"(?:[+-]{NUM}|0(?:\.0+)?)"
STANDARD = r"\b(?:GB(?:\s*/\s*[TZ])?|JB(?:\s*/\s*T)?|DIN|ISO|JIS|ANSI|ASME)\s*[A-Z]*\s*\d+(?:[.-]\d+)*(?:\s*[-—–:]\s*\d+)?"
NOTE = r"孔|槽|键|配合|间隙|过盈|跳动|同轴|均布|等分|止口|倒角|钻|螺|齿|基准|旋|视图|测量|定位|粗糙|硬度|淬火|倒圆|[通深铰]|[Ø±≤≥]|\d+\s*[:°]"
MATERIAL = r"(?:(?:\d{1,3}|G)(?:(?:Cr|Mn|Ni|Mo|Si|Ti|V|Cu|Al|W|B)\d*)+|(?:Q|HT|QT|ZG|SUS)\d{2,4}(?:-\d+|[A-Z])?|\d{1,3}钢)"
PRIVATE = r"学号|姓名|签字|制图|设计者|校核|审核|指导|批准|签名|身份证|电话|邮箱|(?<![.\d])\d{9,}"


def normalize(text):
    s = unicodedata.normalize("NFKC", text).strip().replace("−", "-")
    s = re.sub(r"%%[cC]|[Φφ⌀ø]", "Ø", s)
    return re.sub(r"%%[pP]", "±", s).replace("%%d", "°")


def parse_label(text):
    """Only parse whole labels or explicitly delimited annotations, never a numeric prefix of an ID."""
    raw = normalize(text)
    standard = re.search(STANDARD, raw, re.I)
    if standard:
        return dict(kind="standard", standard=standard.group())
    if re.search(r"\d\s+\d", raw):
        return {}  # never collapse e.g. two neighbouring numbers into a new nominal
    s = re.sub(r"\s+", "", raw)
    s = re.sub(r"(?<=\d)[Xx*](?=[ØMRC\d.])", "×", s)
    s = s.replace("°±","±") if s.endswith("°") else s
    if re.fullmatch(rf"{NUM}:{NUM}", s):
        return dict(kind="ratio")
    if re.fullmatch(MATERIAL, s):
        return dict(kind="material")
    if re.fullmatch(r"(?=[A-Z\d.-]*[A-Z])(?=[A-Z\d.-]*\d)[A-Z0-9]{1,10}(?:[-.][A-Z0-9]{1,10}){2,}", s):
        return dict(kind="drawing_no")
    meta = {}
    if s.startswith("(") and s.endswith(")"):
        s, meta["reference"] = s[1:-1], True
    m = re.search(r"(?:右旋|左旋|均布|通孔|通|底孔|深|配铰|\(另限\))", s)
    if m:
        s, meta["annotation"] = s[:m.start()], s[m.start():]
    if re.fullmatch(r"\d+齿",s):
        return dict(kind="tooth_count",value=int(s[:-1]),**meta)
    m = re.search(r"(mm|μm|°)$", s)
    if m:
        meta["unit"], s = m[1], s[:m.start()]
    m = re.fullmatch(rf"(Ra|Rz)?([+-]?{NUM})[~至]([+-]?{NUM})", s)
    if m:
        return dict(kind="roughness" if m[1] else "range", limits=[float(m[2]), float(m[3])], **meta)
    m = re.fullmatch(rf"(≥|≤|±|>|<)({NUM})", s)
    if m:
        return dict(kind="limit", operator=m[1], value=float(m[2]), **meta)
    m = re.fullmatch(rf"({NUM}(?:×{NUM})+)", s)
    if m:
        return dict(kind="product", factors=list(map(float, s.split("×"))), **meta)
    m = re.match(r"(\d+)(?:×|-)(?=[ØMmRrCc])", s)
    if m:
        meta["count"], s = int(m[1]), s[m.end():]
    m = re.fullmatch(rf"[Mm]({NUM})(?:×({NUM}))?(?:-([0-9][A-Za-z]+(?:[0-9][A-Za-z]+)?))?", s)
    if m:
        if m[2]:
            meta["pitch"] = float(m[2])
        if m[3]:
            meta["fit"] = m[3]
        return dict(kind="thread", value=float(m[1]), **meta)
    m = re.fullmatch(rf"(Ø|[Rr]|[Cc]|Ra|Rz)?({NUM})([A-Za-z]{{1,2}}\d{{1,2}}(?:/[A-Za-z]{{1,2}}\d{{1,2}})?)?"
                     rf"(?:±({NUM})|(\()?({DEV})/({DEV})(?(5)\)))?", s)
    if not m:
        return {}
    if m[3]:
        meta["fit"] = m[3]
    if m[4]:
        meta["tolerance"] = dict(upper=float(m[4]), lower=-float(m[4]))
    if m[6]:
        meta["tolerance"] = dict(upper=float(m[6]), lower=float(m[7]))
    kind = {"ø":"diameter", "r":"radius", "c":"chamfer", "ra":"roughness", "rz":"roughness"}
    return dict(kind=kind.get((m[1] or "").lower(),
                              "angle" if meta.get("unit") == "°" else "number"), value=float(m[2]), **meta)


def rounded(coords):
    return [round(v, 4) for v in coords]


def center(box):
    return (box[0]+box[2])/2, (box[1]+box[3])/2


def fragments(page):
    """Project spans onto their own baseline, including rotated dimensions."""
    pdf = _pdf()
    raw = page.get_text("dict", flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES)
    bins = defaultdict(list)
    for b in raw["blocks"]:
        for line in b.get("lines", []):
            u, v = line["dir"]
            for s in line["spans"]:
                if not s["text"].strip() or s["size"] <= 0:
                    continue
                x, y = s["origin"]
                t = x*u+y*v
                bins[tuple(rounded((u,v)))].append(dict(text=s["text"], box=pdf.Rect(s["bbox"]),
                    h=s["size"], a=t, b=t+pdf.recover_quad((u,v),s).width, y=y*u-x*v))
    result = []
    for d, spans in bins.items():
        rows = []
        for s in sorted(spans, key=lambda a:a["y"]):
            if not rows or s["y"] - rows[-1][0]["y"] > .13*s["h"]:
                rows.append([])
            rows[-1].append(s)
        for row in rows:
            last = None
            for s in sorted(row, key=lambda a:a["a"]):
                if last and -.25*s["h"] <= s["a"]-last["b"] <= .22*s["h"]:
                    last["text"] += s["text"]
                    last["box"] |= s["box"]
                    last["b"] = s["b"]
                else:
                    result.append(dict(s, d=d))
                    last = result[-1]
    for i, s in enumerate(sorted(result, key=lambda r:(r["box"].y0,r["box"].x0)), 1):
        s["id"] = f"P{page.number+1}T{i}"
        s["text"] = s["text"].strip()
    return result


def read_records(spans, page, frames):
    pdf = _pdf()
    offsets = [s for s in spans if re.fullmatch(DEV, normalize(s["text"]))]
    used, rows = set(), []
    for s in spans:
        info = parse_label(s["text"])
        if not info:
            if not re.search(NOTE, normalize(s["text"])):
                continue
            info = dict(kind="note")
        if info["kind"] == "number":
            x,y = center(s["box"])
            if any(a < x < b and t < y < z for a,t,b,z in frames):
                info["kind"] = "framed"
            # Numbered Chinese notes and date cells are not lengths.
            elif re.fullmatch(r"\d{1,2}", s["text"]) and any(
                z["d"]==s["d"] and 0 < z["a"]-s["b"] < 2*s["h"] and abs(z["y"]-s["y"]) < .4*s["h"]
                and len(z["text"]) > 7 and re.search(r"[一-龥]", z["text"]) for z in spans):
                continue
            elif re.fullmatch(r"(?:19|20)\d\d\.\d{1,2}", s["text"]) and any(
                z["text"] in ("设计","日期","时间") and abs(z["y"]-s["y"]) < s["h"] and
                0 < s["a"]-z["b"] < 15*s["h"] for z in spans):
                continue
        r = dict(id=s["id"], page=page, text=s["text"], direction=list(s["d"]), **info)
        box = pdf.Rect(s["box"])
        if info["kind"] in ("diameter", "number", "radius") and "tolerance" not in info:
            h = s["h"]
            nearby = [z for z in offsets if z["d"] == s["d"] and z["h"] < .94*h
                      and -.3*h <= z["a"]-s["b"] <= .55*h and abs(z["y"]-s["y"]) < .85*h]
            if len(nearby) == 2:
                hi, lo = sorted(nearby, key=lambda z:z["y"])
                up, low = (float(normalize(z["text"])) for z in (hi, lo))
                if hi["y"] < s["y"] < lo["y"] and up > low and abs(hi["a"]-lo["a"]) < .4*h:
                    r["tolerance"] = dict(upper=up, lower=low)
                    r["deviations"] = [dict(id=z["id"], text=z["text"], bbox_pt=rounded(z["box"])) for z in (hi,lo)]
                    box |= hi["box"] | lo["box"]
                    used.update((hi["id"],lo["id"]))
        rows.append(dict(r,bbox_pt=rounded(box)))
    return [r for r in rows if r["id"] not in used]


def read_tables(spans, paths, page):
    """Recognize ruled tables and flag small segmented frames separately."""
    grids, verticals = defaultdict(set), []
    for path in paths:
        for item in path["items"]:
            if item[0] != "l":
                continue
            (x,y),(u,v) = item[1:]
            if abs(y-v) < .1 and abs(x-u) > 30:
                grids[tuple(sorted((round(x,1),round(u,1))))].add(round(y,1))
            elif abs(x-u) < .1:
                verticals.append((x,min(y,v),max(y,v)))
    tables, frames = [], []
    for (a,b), ys in grids.items():
        if len(ys) < 2:
            continue
        ys = sorted(ys)
        top = ys[1] if len(ys)>3 else ys[0]
        cols = sorted({round(x,1) for x,y,v in verticals if a-1 < x < b+1 and y <= top+1 and v >= ys[-1]-1})
        cuts = [x for x in cols if a+1 < x < b-1]
        if len(ys)==2 and len(cols)>=4 and abs(cols[0]-a)<1 and abs(cols[-1]-b)<1:
            frames.append([a,ys[0],b,ys[-1]])
        if len(ys) < 4 or not cuts:
            continue
        rows = []
        for t,z in zip(ys,ys[1:]):
            cells = [[] for _ in range(len(cuts)+1)]
            for s in spans:
                x,y = center(s["box"])
                if a < x < b and t <= y < z:
                    cells[sum(x>cut for cut in cuts)].append(s)
            if not cells[0] or not cells[-1]:
                continue
            for cell in cells:
                cell.sort(key=lambda z:z["box"].x0)
            values = [" ".join(s["text"] for s in c) for c in cells]
            if re.search(PRIVATE," ".join(values)):
                continue
            row = dict(name=values[0], bbox_pt=[a,t,b,z], ids=[s["id"] for c in cells for s in c])
            if len(values) <= 3:
                row.update(symbol=values[1].replace(" ","") if len(values)==3 else "", text=values[-1])
                if "/" in values[0] and values[-1].count("/")==1:
                    row["parts"] = [dict(text=v.strip(),**parse_label(v)) for v in values[-1].split("/")]
                else:
                    row.update(parse_label(values[-1]))
            else:
                row["cells"] = [dict(text=v,**parse_label(v)) for v in values]
            rows.append(row)
        if len(rows) >= 3:
            tables.append(dict(page=page, bbox_pt=[a,ys[0],b,ys[-1]], rows=rows))
    return tables, frames


def circles(paths, page):
    for i,p in enumerate(paths,1):
        parts = p["items"]
        if p["type"] not in ("s","fs") or not parts or any(k[0] != "c" for k in parts):
            continue
        if any(math.dist(k[-1],n[1]) > .03 for k,n in zip(parts,parts[1:]+parts[:1])):
            continue
        box = p["rect"]
        x,y = center(box)
        radius = (box[2]-box[0]+box[3]-box[1])/4
        if radius < .3 or abs(box[2]-box[0]-box[3]+box[1]) > .005*radius:
            continue
        points = [k[1] for k in parts] + [tuple((a+3*b+3*c+d)/8 for a,b,c,d in zip(*k[1:])) for k in parts]
        if max(abs(math.dist((x,y),q)-radius) for q in points) < .005*radius:
            yield dict(id=f"P{page}C{i}", page=page, center_pt=rounded((x,y)), radius_pt=round(radius,4))


def patterns(items, page):
    centers = defaultdict(list)
    for c in items:
        centers[tuple(round(v,1) for v in c["center_pt"])].append(c)
    for same in centers.values():
        if len({round(c["radius_pt"],1) for c in same}) < 2:
            continue
        x,y = same[0]["center_pt"]
        yield dict(kind="concentric",page=page,center_pt=[x,y],ids=[c["id"] for c in same])
        rings = defaultdict(list)
        for c in items:
            u,v = c["center_pt"]
            r = math.hypot(u-x,v-y)
            if r > c["radius_pt"]:
                rings[round(c["radius_pt"],1),round(r,1)].append(
                    (math.degrees(math.atan2(y-v,u-x))%360,r,c))
        for ring in rings.values():
            n = len(ring)
            if n < 3:
                continue
            step = 360/n
            ring.sort(key=lambda q:q[0])
            if any(abs((q[0]-p[0])%360-step) > min(.15,step/20) for p,q in zip(ring,ring[1:]+ring[:1])):
                continue
            phase = sum(q[0]-i*step for i,q in enumerate(ring))/n % step
            if step-phase < .001:
                phase = 0.
            yield dict(kind="bolt_circle",page=page,center_pt=[x,y],count=n,
                       pitch_radius_pt=round(sum(q[1] for q in ring)/n,4),radius_pt=ring[0][2]["radius_pt"],
                       phase_deg=round(phase,4),step_deg=round(step,4),ids=[q[2]["id"] for q in ring])


def diameter_rows(records, page):
    """Order aligned callouts across a view. This does not measure an axis or infer shoulders."""
    by_direction = defaultdict(list)
    for r in records:
        if r["kind"] not in ("diameter","thread") or "count" in r:
            continue
        u,v = r["direction"]
        x,y = center(r["bbox_pt"])
        by_direction[u,v].append((x*u+y*v,y*u-x*v,r["id"]))
    for (u,v), points in by_direction.items():
        rows = []
        for point in sorted(points):
            if not rows or point[0]-rows[-1][0][0] > 3:
                rows.append([])
            rows[-1].append(point)
        for row in rows:
            if len(row)>=3:
                yield dict(kind="diameter_row", page=page, direction=[-v,u],
                           ids=[q[2] for q in sorted(row,key=lambda q:q[1])])


def read_views(path, page=None, box=None):
    pdf = _pdf()
    raw = Path(path).read_bytes()
    data = dict(sha256=hashlib.sha256(raw).hexdigest(), candidate_only=True,
                pages=[], records=[], tables=[], circles=[], groups=[], warnings=[])
    if box is not None and (len(box)!=4 or not all(map(math.isfinite,box)) or pdf.Rect(box).is_empty):
        raise ValueError("Expected finite, increasing x0 y0 x1 y1 in unrotated paper pt")
    with pdf.open(stream=raw,filetype="pdf") as doc:
        if doc.needs_pass or not doc.is_pdf:
            raise ValueError("Expected unlocked PDF")
        if page is not None and not 1 <= page <= len(doc):
            raise ValueError("Page out of range (1-based)")
        for i in ([page] if page is not None else range(1,len(doc)+1)):
            p = doc[i-1]
            rect = p.rect * p.derotation_matrix
            area = rect & pdf.Rect(box) if box is not None else rect
            if area.is_empty:
                raise ValueError(f"Box outside page {i}")
            paths = p.get_cdrawings()
            spans = fragments(p)
            selected = {s["id"] for s in spans if pdf.Point(center(s["box"])) in area}
            data["pages"].append(dict(page=i,rect_pt=rounded(rect),box_pt=rounded(area),
                                      rotation=p.rotation,vector_paths=len(paths),text_fragments=len(selected)))
            if not selected:
                data["warnings"].append(f"P{i}: no embedded text in region. Check outlines or scans manually.")
            # Parse before clipping. A partial crop must not promote a deviation to a dimension.
            tables, frames = read_tables(spans, paths, i)
            used = {k for t in tables for r in t["rows"] for k in r["ids"]}
            for table in tables:
                table["rows"] = [r for r in table["rows"] if selected.intersection(r["ids"])]
                if table["rows"]:
                    data["tables"].append(table)
            body = [s for s in spans if s["id"] not in used and not re.search(PRIVATE,s["text"])]
            records = [r for r in read_records(body,i,frames) if r["id"] in selected]
            data["records"].extend(records)
            cc = list(circles(paths,i))
            visible = {c["id"] for c in cc if pdf.Point(c["center_pt"]) in area}
            data["circles"].extend(c for c in cc if c["id"] in visible)
            data["groups"].extend(g for g in patterns(cc,i) if visible.issuperset(g["ids"]))
            data["groups"].extend(diameter_rows(records,i))
    return data


def ring_pairs(data):
    """Same pitch circle, small-hole phase to large-hole phase modulo one step."""
    rings=sorted((g for g in data["groups"] if g["kind"]=="bolt_circle"),key=lambda r:r["radius_pt"])
    for i,a in enumerate(rings):
        for b in rings[i+1:]:
            if (a["page"]!=b["page"] or a["count"]!=b["count"] or
                    math.dist(a["center_pt"],b["center_pt"])>.2 or
                    abs(a["pitch_radius_pt"]-b["pitch_radius_pt"])>.2 or
                    b["radius_pt"]-a["radius_pt"]<.1):
                continue
            period=360/a["count"]
            offset=(b["phase_deg"]-a["phase_deg"])%period
            yield dict(page=a["page"],count_each=a["count"],step_deg=round(period,5),
                       offset_mod_step_deg=round(offset if offset<period-.00001 else 0,5),
                       groups=[a["ids"][0],b["ids"][0]])


def lookup(data,term):
    """Bounded lookup of evidence on disk. An ID selects the whole table row."""
    if not term.strip():raise ValueError("Empty search")
    if term=="孔组":return dict(pairs=list(ring_pairs(data))[:8],
            patterns=summary(data)["patterns"])
    def norm(s):return re.sub(r"\s+","",s).casefold()
    query=norm(term)
    matches=[]
    def append(ids,text):
        if any(query==norm(x) for x in ids) or query in norm(text):
            matches.append(["/".join(ids),text[:90]])
    for table in data["tables"]:
        for row in table["rows"]:
            append(row["ids"]," ".join([row["name"],row.get("symbol",""),row["text"]]))
    for r in data["records"]:
        append([r["id"]],r["text"]+"".join(" "+dev["text"] for dev in r.get("deviations",[])))
    return dict(hits=len(matches),items=matches[:6])


def summary(data):
    labels = {}
    for r in sorted(data["records"],key=lambda r:r["kind"] not in ("diameter","thread","radius")):
        if r["kind"] in ("note","ratio","material","drawing_no","framed","roughness"):
            continue
        text = r["text"].split("   ")[0][:32]
        if "deviations" in r:
            text += " " + "/".join(z["text"] for z in r["deviations"])
        labels[text] = True
    return dict(pages=len(data["pages"]), kinds=dict(Counter(r["kind"] for r in data["records"])),
                labels=list(labels)[:20],
                table_rows=[len(t["rows"]) for t in data["tables"]], circles=len(data["circles"]),
                patterns=[(g["count"],g["phase_deg"]) for g in data["groups"] if g["kind"]=="bolt_circle"][:8],
                warnings=data["warnings"][:4])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    src=parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--pdf",type=Path)
    src.add_argument("--from",dest="folder",type=Path,help="Directory with views.json")
    parser.add_argument("--find",help="Text, label ID, or 孔组")
    parser.add_argument("--out",type=Path,help="Fresh local output directory")
    parser.add_argument("--page",type=int)
    parser.add_argument("--box",type=float,nargs=4,metavar=("X0","Y0","X1","Y1"))
    args = parser.parse_args()
    if args.folder:
        if args.out or args.page is not None or args.box:parser.error("Use --pdf to select a new region")
        data=json.loads((args.folder/"views.json").read_text(encoding="utf-8"))
    else:
        if not args.out:parser.error("Use --out with --pdf")
        try:
            data = read_views(args.pdf,args.page,args.box)
        except ValueError as exc:
            parser.error(str(exc))
        args.out.mkdir(parents=True,exist_ok=False)
        (args.out/"views.json").write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2),encoding="utf-8")
    result=lookup(data,args.find) if args.find is not None else summary(data)
    print(json.dumps(result,ensure_ascii=(sys.stdout.encoding or "").lower()!="utf-8"))


if __name__ == "__main__":
    main()
