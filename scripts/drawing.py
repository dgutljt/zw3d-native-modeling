"""Read trusted CAD drawings and/or local PDF. All measurements are candidates until bound."""
from pathlib import Path
import json,math,shutil,re,argparse,unicodedata
from collections import Counter
from assembly import digest,require

def norm(s):
    s=unicodedata.normalize("NFKC",s).strip().replace("−","-").replace("%%p","±").replace("%%c","Ø")
    return re.sub("[Φφ⌀ø]","Ø",s)

def identify(s):
    s=norm(s)
    m=re.match(r"^\s*(?:\d+[\u00d7xX])?\s*(?P<ref>\()?(?P<p>Ø|[Mm]|[Rr]|Ra|[Cc]|[≥≤])?\s*(?P<n>\d+(?:\.\d+)?)",s)
    if not m:return {}
    p=m["p"]
    kind={"Ø":"diameter","M":"thread","m":"thread","R":"radius","r":"radius","C":"chamfer","c":"chamfer","Ra":"roughness","≥":"limit","≤":"limit"}.get(p,"number")
    tail=s[m.end():].strip()
    if tail.startswith(("°","'")):kind="angle"
    elif tail.startswith(":"):kind="ratio"
    return dict(value=float(m["n"]),kind=kind,reference=bool(m["ref"]),annotation=tail)

def loc(v):
    return [round(float(a),6) for a in v]

def cad(p,out=None):
    import ezdxf
    db=ezdxf.readfile(p)
    rows=[];layers=Counter();counts=Counter();warn=[]
    def extract(e,space,prefix="",level=0):
        k=e.dxftype();layer=e.dxf.layer;h=prefix+(e.dxf.handle or str(len(rows)))
        counts[space+"/"+k]+=1;layers[layer]+=1
        if k=="INSERT":
            if level>=6:
                warn.append("nested block "+h);return
            for a in e.attribs:extract(a,space,h+"/",level+1)
            for i,a in enumerate(e.virtual_entities()):
                extract(a,space,h+"/"+str(i)+"/",level+1)
            return
        if k not in ("DIMENSION","TEXT","MTEXT","ATTRIB","ARC","CIRCLE","LINE","LWPOLYLINE","VIEWPORT"):return
        r=dict(id="D"+str(len(rows)+1),handle=h,layer=layer,space=space,entity=k)
        if k=="DIMENSION":
            r.update(style=e.dxf.dimstyle,override=e.dxf.text,subtype=e.dimtype,
                     anchor=loc(e.dxf.text_midpoint),scale=e.override().get("dimlfac",1))
            try:
                value=e.get_measurement()
                r["measurement"]=float(value) if isinstance(value,(int,float)) else loc(value)
                r["text"]=" ".join(v.plain_text() for v in e.virtual_entities() if v.dxftype() in ("TEXT","MTEXT"))
            except Exception as exc:warn.append(h+" "+type(exc).__name__)
            if not r.get("text"):r["text"]=e.dxf.text or ""
        elif k in ("TEXT","MTEXT","ATTRIB"):
            r.update(anchor=loc(e.dxf.insert),text=e.plain_text())
        elif k in ("ARC","CIRCLE"):
            r.update(center=loc(e.dxf.center),radius=e.dxf.radius)
            if k=="ARC":r.update(start_deg=e.dxf.start_angle,end_deg=e.dxf.end_angle)
        elif k=="LINE":r.update(start=loc(e.dxf.start),end=loc(e.dxf.end))
        elif k=="LWPOLYLINE":r.update(points=[loc(v) for v in e.get_points("xyb")],closed=e.closed)
        else:r.update(center=loc(e.dxf.center),height=e.dxf.height,view_height=e.dxf.view_height)
        if "text" in r:r.update(identify(r["text"]))
        rows.append(r)
    for l in db.layouts:
        for e in l:extract(e,l.name)
    from review_drawing import previews
    return dict(layouts=previews(db,out) if out else [],units_code=int(db.units),layers=dict(layers),counts=dict(counts),warnings=warn,records=rows)

def paper(path,out,ocr=False):
    import pymupdf as pdf
    rows=[];pages=[];scans=[]
    with pdf.open(path) as doc:
        require(doc.is_pdf and not doc.needs_pass,"Expected unlocked PDF")
        for i,p in enumerate(doc,1):
            raw=p.get_text("dict",flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES)
            before=len(rows)
            for b in raw["blocks"]:
                for line in b.get("lines",[]):
                    s="".join(z["text"] for z in line["spans"]).strip()
                    if not s:continue
                    rows.append(dict(id="P"+str(len(rows)+1),page=i,bbox_pt=loc(line["bbox"]),direction=loc(line["dir"]),
                                     text=s,**identify(s)))
            file=f"page_{i:03d}.png"
            scale=min(3,3550/max(p.rect.width,p.rect.height))
            p.get_pixmap(matrix=pdf.Matrix(scale,scale),alpha=False).save(out/file)
            if ocr:
                import scan
                for row in scan.lines(out/file):
                    scans.append(dict(id="O"+str(len(scans)+1),page=i,**row,**identify(row["text"])))
            pages.append(dict(page=i,preview=file,rect_pt=loc(p.rect),rotation=p.rotation,scale=scale,
                       vector_paths=len(p.get_drawings()),lines=len(rows)-before,manual_review=len(rows)==before))
    return dict(pages=pages,records=rows,ocr=scans)

def compare(cadrows,pdfrows):
    # One-to-one textual corroboration. Never measure pixels, infer a dimension or discard repeats.
    pool={};out=[]
    key=lambda s:re.sub(r"\s+","",norm(s))
    for t in pdfrows:pool.setdefault(key(t["text"]),[]).append(t["id"])
    dims=[r for r in cadrows if r.get("entity")=="DIMENSION"]
    for d in dims:
        s=key(d["text"]);ids=[]
        if s and pool.get(s):ids=[pool[s].pop(0)]
        elif "^" in s:
            parts=s.split("^")
            if all(len(pool.get(k,[]))>=n for k,n in Counter(parts).items()):ids=[pool[k].pop(0) for k in parts]
        out.append(dict(cad=d["id"],label=d["text"],pdf=ids,review=not bool(ids)))
    return dict(count=len(out),same_label=sum(not t["review"] for t in out),dimensions=out)

def bind(data,spec):
    rows={r["id"]:r for k in ["cad","pdf"] for r in data.get(k,{}).get("records",[])}
    require(spec.get("confirmed") is True and spec.get("sha256")==data["sha256"] and spec.get("unit")=="mm","Confirm exact input hash and mm units")
    params={}
    for name,m in spec["fields"].items():
        require(m["id"] in rows,"Only explicit text or dimension IDs may drive parameters")
        r=rows[m["id"]]
        require(name.isascii() and name.isidentifier() and not name.startswith("_") and m["label"]==r["text"],"Bad label or parameter")
        require(r.get("kind") in ("diameter","radius","number","chamfer") and not r.get("reference"),"Not a direct dimension")
        require(type(m["value"]) in (int,float) and math.isfinite(m["value"]) and m["value"]==r["value"],"Check value")
        if r.get("entity")=="DIMENSION":
            require(data["cad"]["units_code"] in (0,4),"CAD units not mm")
            require(r["subtype"] in (0,1,3,4) and isinstance(r.get("measurement"),(int,float)) and
                    abs(r["measurement"]*abs(r["scale"])-r["value"])<1.e-5,"Displayed label differs from geometry")
        if m.get("pdf_id"):
            require(any(t["cad"]==r["id"] and m["pdf_id"] in t["pdf"] for t in data["comparison"]["dimensions"]),"No PDF corroboration")
        params[name]=m["value"]
    require(params,"No confirmed values")
    return dict(parameters=params)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for x in ("cad","pdf","bind","out"):ap.add_argument("--"+x,type=Path,required=x=="out")
    ap.add_argument("--execute",action="store_true",help="Run isolated CAD on a trusted DWG copy")
    ap.add_argument("--ocr",action="store_true",help="Also use local Windows OCR. Manual review only.")
    a=ap.parse_args()
    require(not a.ocr or a.pdf,"--ocr requires --pdf")
    require(a.cad or a.pdf,"Provide --cad and/or --pdf")
    sources={k:p.resolve(strict=True) for k,p in (("cad",a.cad),("pdf",a.pdf)) if p}
    out=a.out.absolute()
    require(out.resolve()==out and not out.exists(),"New plain output directory required")
    if a.cad:
        ext=a.cad.suffix.lower()
        require(ext==".dxf" or (ext==".dwg" and a.execute),"Trusted .dwg requires --execute. Or give a DXF.")
        if ext==".dwg":
            import client_config
            try:
                client_config.zwcad_install()
            except (OSError,ValueError) as exc:
                ap.error(str(exc))
    out.mkdir(parents=True)
    hashes=lambda:{k:digest(p) for k,p in sources.items()}
    data=dict(sha256=hashes())
    if a.pdf:data["pdf"]=paper(a.pdf,out,a.ocr)
    if a.cad:
        p=out/("copy"+ext)
        shutil.copyfile(a.cad,p)
        require(digest(p)==data["sha256"]["cad"],"DWG changed")
        if ext==".dwg":
            import dwg_host
            dwg_host.convert(out)
            p=out/"decoded.dxf"
        data["cad"]=cad(p,out)
        if a.pdf:data["comparison"]=compare(data["cad"]["records"],data["pdf"]["records"])
    require(hashes()==data["sha256"],"Source changed")
    def save(n,d):(out/n).write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")
    save("drawing.json",data)
    import review_drawing
    review_drawing.index(data,out)
    if a.bind:save("parameters.json",bind(data,json.loads(a.bind.read_text("utf-8-sig"))))
    print(out,{k:len(data[k]["records"]) for k in sources},"same labels",data.get("comparison",{}).get("same_label"))

if __name__=="__main__":main()
