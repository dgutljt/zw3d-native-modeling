"""Self-contained report for STEP studies. Model strings are always escaped."""
from html import escape as esc
from step_section import COLORS

CSS = """
*{box-sizing:border-box}body{margin:0 auto;padding:34px 20px;max-width:1240px;background:#f1f4f6;color:#172f44;font:15px/1.6 "Segoe UI","Microsoft YaHei",sans-serif}
header{border-top:4px solid #087c79;padding-top:18px}h1{font:600 32px/1.3 "Segoe UI",sans-serif;margin:6px 0 15px;overflow-wrap:anywhere}h2{font-size:20px;margin:0 0 12px}small,p,summary{color:#536d7d}small{letter-spacing:.04em}
.stats,.key{display:flex;flex-wrap:wrap;gap:8px 20px;align-items:baseline}.stats{margin-bottom:12px;gap:10px 35px}.stats b{font-size:25px;font-weight:600;color:#087370;margin-right:6px}
section{padding:20px;background:white;border:1px solid #dbe3e6;margin:18px 0;border-radius:8px}svg{width:100%;height:auto;display:block;margin:8px 0 18px}input{max-width:100%;accent-color:#087370}input[type=search]{padding:7px 11px;border:1px solid #afc2cc;border-radius:4px;width:320px}
label,summary,button{cursor:pointer}label i{display:inline-block;height:4px;width:20px;vertical-align:middle;margin:0 5px 2px 3px}button{background:#e5f3f1;color:#146662;border:none;padding:5px 12px;border-radius:4px}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{vertical-align:top;text-align:left;padding:9px 10px;border-bottom:1px solid #e5ebef}tr:hover{background:#f2f8f8}th{position:sticky;top:0;background:#e9eff2;white-space:nowrap}
.scroll{overflow:auto;max-height:560px;margin-top:14px}code,td{font-variant-numeric:tabular-nums}td{white-space:nowrap}td details{max-width:430px;overflow-wrap:anywhere;white-space:normal}td summary{font-weight:600;color:#254e6a}code{overflow-wrap:anywhere}a{color:#096864}
article{margin-bottom:16px}article:only-of-type{margin:0}p{font-size:14px}footer{font-size:13px;color:#4c667a}
@media print{body{padding:0;background:white}section{break-inside:avoid;padding:6px}section:last-of-type{break-inside:auto}.scroll{max-height:none;overflow:visible}table{font-size:9px}td,th{padding:3px}td{white-space:normal}button,input{display:none}}
"""
JS = """
const all=(s,base=document)=>Array.from(base.querySelectorAll(s));
const keys=all('.key input');
function draw(){
 let visible=new Set();
 keys.forEach((k,i)=>{
    all('[data-group="'+i+'"]').forEach(g=>g.style.display=k.checked?'':'none');
    if(k.checked)k.dataset.ids.split(',').forEach(id=>visible.add(id))
 });
 const q=document.querySelector('#q').value.toLowerCase();
 let n=0;
 all('tbody tr').forEach(r=>{
  r.hidden=(document.querySelector('#focus').checked&&!visible.has(r.dataset.id))||!r.innerText.toLowerCase().includes(q)&&!r.textContent.toLowerCase().includes(q);
  if(!r.hidden)n++;
 });
 document.querySelector('#total').textContent=n+' 条';
}
keys.forEach(k=>{k.onchange=draw;k.parentNode.onmouseenter=()=>all('[data-group]').forEach(g=>g.style.opacity=g.dataset.group===k.value?'1':'.17');
 k.parentNode.onmouseleave=()=>all('[data-group]').forEach(g=>g.style.opacity='1')});
document.querySelector('#reset').onclick=()=>{keys.forEach(k=>k.checked=true);document.querySelector('#q').value='';draw()};
document.querySelector('#none').onclick=()=>{keys.forEach(k=>k.checked=false);draw()};
document.querySelector('#q').oninput=draw;document.querySelector('#focus').onchange=draw;draw();
"""


def fmt(values):
    return ", ".join(f"{x:.5f}".rstrip("0").rstrip(".") if abs(x)>5e-6 else "0" for x in values)


def render(data,charts):
    s=data["summary"]
    name=esc(data["file"])
    sel=data["selection"]
    out=[f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{name} · STEP 结构核查</title><style>{CSS}</style><body>',
         f'<header><small>STEP　/　装配结构核查　　　　世界坐标 · mm</small><h1>{name}</h1>',
         '<div class="stats">']
    for k,t in [(s["leaves"],"末级实例"),(s["solid_leaves"],"含实体实例"),(s["solids"],"实体"),(s["leaves"]-s["solid_leaves"],"无实体实例"),(len(sel["ids"]),"选中实例")]:
        out.append(f'<span><b>{k}</b>{t}</span>')
    out.append('</div></header><section><h2>局部选择</h2><div class="key">')
    for i,g in enumerate(sel["groups"]):
        ids=",".join(map(str,g["ids"]))
        out.append(f'<label title="实例 {ids}"><input type="checkbox" value="{i}" data-ids="{ids}" checked><i style="background:{COLORS[i%len(COLORS)]}"></i>{esc(g["name"])} · {len(g["ids"])}</label>')
    out.append('<button id="reset">全选</button><button id="none">清空</button></div><p>勾选分组以显示截线，悬停可突出该组。人工分组只标示查阅范围。实例编号限本次读取，体积来自封闭实体，单位 mm³。</p>')
    for s,svg in zip(data["sections"],charts,strict=True):
        if svg:
            out.append(f'<article><a href="{s["svg"]}">查看矢量截线</a>　{len(s["intersected_ids"])} 个实例相交 · {s["edge_count"]} 条截边{svg}</article>')
        else:
            out.append(f'<p>{esc(s["frame"]["title"])} 未获得截线，请检查所选范围与坐标。</p>')
    out.append('</section><section><h2>装配实例</h2><input type="search" id="q" placeholder="按名称、编号或路径搜索">　<label><input type="checkbox" id="focus" checked>仅显示选中实例</label>　<span id="total"></span>')
    out.append('<div class="scroll"><table><thead><tr><th>编号</th><th>定义名称 · 展开看路径与轴线</th><th>实体</th><th>体积 mm³</th><th>世界包围盒 X / Y / Z，mm</th></tr></thead><tbody>')
    for r in data["instances"]:
        i=r["id"]
        vol="—" if r["volume_mm3"] is None else f'{r["volume_mm3"]:,.3f}'
        out.append(f'<tr data-id="{i}"><td>{i}</td><td><details><summary>{esc(r["part"])}</summary>{esc(r["path"])}<br>实例路径 {esc(r["occurrence"])}')
        if "axes" in r:
            out.append(f'<br>候选轴线 {len(r["axes"])} 条，以下至多列三条')
            for a in r["axes"][:3]:
                out.append(f'<br>过点 ({fmt(a["origin_mm"])})，方向 ({fmt(a["direction"])})，{a["face_count"]} 个支持面')
        out.append(f'</details></td><td>{r["nsolid"]}</td><td>{vol}</td><td>{fmt(r["bounds_mm"][:3])}<br>{fmt(r["bounds_mm"][3:])}</td></tr>')
    out.append('</tbody></table></div><p>包围盒邻近无法证明接触。圆柱面与锥面提供轴线线索，配合、传力与运动需另核。曲线显示有采样误差，精确尺寸请回查几何。</p></section>')
    out.append(f'<footer><a href="tree.csv">实例明细</a>　<a href="axes.csv">轴线明细</a>　<a href="study.json">完整读数</a><br>STEP SHA-256　<code>{data["sha256"]}</code></footer><script>{JS}</script></body></html>')
    return "".join(out)
