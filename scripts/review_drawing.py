"""Optional untrusted-text-safe drawing index and separate layout previews."""
import os
from html import escape
from pathlib import Path

def previews(db,out):
    from ezdxf.addons.drawing import Frontend,RenderContext,layout,pymupdf
    result=[]
    # Change only the in-memory raster preview, not the dimensional data, CAD file or DXF.
    if (Path(os.environ.get("SystemRoot","."))/"Fonts/simhei.ttf").is_file():
        for style in db.styles:
            style.dxf.font="simhei.ttf"
            style.dxf.bigfont=""
    for i,sheet in enumerate(db.layouts):
        if not len(sheet):continue
        try:
            dev=pymupdf.PyMuPdfBackend()
            Frontend(RenderContext(db),dev).draw_layout(sheet)
            png=dev.get_pixmap_bytes(layout.Page(297,210),dpi=252)
            name=f"layout_{i:03d}.png"
            (out/name).write_bytes(png)
            result.append(dict(space=sheet.name,preview=name))
        except Exception as e:result.append(dict(space=sheet.name,warning=type(e).__name__))
    return result

def index(data,out):
    parts=['''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>工程图读图复核</title><style>
body{margin:2.6% auto;max-width:1280px;padding:0 3%;color:#102e41;font:16px/1.65 "Microsoft YaHei",sans-serif}
h1{letter-spacing:.03em}h2{margin-top:2em} small{color:#50687b}table{border-collapse:collapse;width:100%}
td,th{padding:7px 10px;text-align:left;border-bottom:1px solid #d5e1e8}
th{position:sticky;top:0;background:#18394f;color:white}tr:nth-child(2n){background:#f1f6fa}
a{color:#016b73}summary{cursor:pointer;padding:.6em 0}img{width:100%}b{color:#9f4919}
</style><h1>工程图读图复核</h1><small>对照原生尺寸和图面文字。上下偏差以 ^ 分隔。相同文字只算一条线索，需确认视图、引线、单位和公差。</small>''']
    e=lambda x:escape(str(x))
    docs=data.get("cad",{})
    pdf=data.get("pdf",{})
    for title,sheets in [("CAD",docs.get("layouts",[])),("PDF",pdf.get("pages",[]))]:
        for item in sheets:
            label=e(item.get("space",item.get("page")))
            if "preview" not in item:
                parts.append(f"<p>{title} {label} 预览失败，请打开原图</p>");continue
            f=e(item["preview"])
            note=" · 需对照扫描原图" if item.get("manual_review") else ""
            parts.append(f'<details><summary>{title}　{label}{note}　<a href="{f}">查看大图</a></summary><img src="{f}" loading="lazy" alt="{label}"></details>')
    comparison=data.get("comparison",{})
    if comparison:parts.append(f'<h2>找到相同标注　{comparison["same_label"]} / {comparison["count"]}</h2>')
    links={t["cad"]:t["pdf"] for t in comparison.get("dimensions",[])}
    for which,records in [("原生尺寸",[r for r in docs.get("records",[]) if r["entity"]=="DIMENSION"]),
                          ("CAD 文字",[r for r in docs.get("records",[]) if "text" in r and r["entity"]!="DIMENSION"]),
                          ("PDF 文字",pdf.get("records",[])),("OCR 候选",pdf.get("ocr",[]))]:
        if not records:continue
        parts.append(f"<h2>{which}　{len(records)}</h2><table><tr><th>编号</th><th>图面文字</th><th>来源</th><th>几何读数</th><th>对应文字</th></tr>")
        for r in records:
            n=e(r["id"])
            geom=r.get("measurement","")
            if type(geom) is float:geom=f"{geom:.6f}".rstrip("0").rstrip(".")
            s=("第 "+str(r["page"])+" 页") if "page" in r else r["space"]+" · "+r["layer"]
            a=" ".join(f'<a href="#{e(t)}">{e(t)}</a>' for t in links.get(n,[]))
            if n in links and not a:a="<b>人工复核</b>"
            tip=e(r.get("anchor",r.get("bbox_pt",r.get("bbox_px",""))))
            parts.append(f'<tr id="{n}" title="{tip}"><td>{n}</td><td>{e(r["text"])}</td><td>{e(s)}</td><td>{e(geom)}</td><td>{a}</td></tr>')
        parts.append("</table>")
    (out/"review.html").write_text("\n".join(parts)+"</html>",encoding="utf8")
