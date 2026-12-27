"""Numeric profile handles and local SVG feedback. Never send a task to CAD."""
import point90
from sketch88 import _bounds, _edges, _number


def outlines(spec, doc, rows):
    ops = spec["operations"]
    u0, v0, u1, v1 = _bounds(_edges(ops[0]["points"]))
    px = min(580/(u1-u0), 442/(v1-v0))
    # Same drawing area as sketch88. Keep its scale fixed while editing.
    center = [405-(u0+u1)*px/2, 366+(v0+v1)*px/2]
    loops = []
    original = doc.get("model", {}).get("operations", [])
    if len(original) == len(ops) and not doc.get("native_plate"):
        for i, (raw, view) in enumerate(zip(original, ops)):
            if i and raw.get("profile_cut") not in ("window", "pocket"):
                continue
            if point90.can_edit(raw):
                name = rows[i-1][0] if i else "轮廓"
                points = [[_number(v) for v in p] for p in view["points"]]
                loops.append(dict(name=name, op=i, points=points))
    return dict(loops=loops, px=px, center=center)


STYLE = r"""
[hidden]{display:none!important}
#switch{display:flex;padding:3px;border-radius:9px;background:#ecf2f6;gap:2px}
#switch button{flex:1;background:none;border-color:transparent;font-weight:600;padding:6px 4px}
#switch button[aria-pressed=true]{color:#00665f;background:white;border-color:#d4e5e8;box-shadow:0 1px 3px #10425713}
#scope,#search{border:1px solid #c2d1dc;border-radius:7px;background:#fcfdff;padding:7px 8px;color:var(--ink);font-size:14px;min-width:0}
#scope{flex:1}
#featurebar{margin-top:12px}
#featurebar.plain{margin-top:0}
#featurebar.plain h2{display:block}
#featurebar.plain #search{width:48%}
#featurebar:not(.plain) h2{display:none}
#featurebar:not(.plain) #search{width:auto;flex:1}
.legend .change:before{width:16px;height:0;border:0;border-top:2px dashed #bc4219;background:none;border-radius:0;vertical-align:4px}
#trace{font-size:13px;padding:0 23px 14px;color:#864021}
figure svg{touch-action:pinch-zoom}
svg .pin{touch-action:none;cursor:grab}
svg .pin:active{cursor:grabbing}
figure g[data-part]:hover :is(path,circle){stroke:var(--blue);stroke-width:3}
svg .pin:hover .dot,svg .pin:focus-visible .dot{stroke:#123048;stroke-width:2.8}
@media(max-width:760px){#trace{padding:0 15px 12px}.legend{gap:8px}.legend span{font-size:12px}}
"""

SCRIPT = r"""
const svgNode=(tag,attrs={})=>{
  const n=document.createElementNS("http://www.w3.org/2000/svg",tag);
  for(const [key,value] of Object.entries(attrs))n.setAttribute(key,String(value));
  return n;
};
const mapUV=(u,v)=>[model.center[0]+u*model.px,model.center[1]-v*model.px];
const ghost=svgNode("g",{"pointer-events":"none",fill:"none",stroke:"#d05022","stroke-width":2.5,"stroke-dasharray":"6 4"});
const handles=svgNode("g"), group=el("scope");
graph.append(ghost,handles);
let activeLoop=null, drag=null;
function setupPoints(){
  for(const c of cards){
    if(!["pocket","window"].includes(c.kind))continue;
    c.note+="　平移按本页初始位置计算。";
    for(const axis of ["U","V"])c.fields.push({name:"整体 Δ"+axis,mode:"shift",unit:"mm",
        key:"move"+c.ids[0]+axis,value:0,target:c.name+"平移"+axis,axis});
  }
  const supported=model.loops.length>0;
  el("switch").hidden=!supported;
  el("featurebar").classList.toggle("plain",!supported);
  for(const loop of model.loops){
    const option=node("option",loop.op===0?"外轮廓":loop.name);
    option.value=loop.name;group.add(option);
    loop.indices=[];
    for(const [j,row] of loop.points.entries()){
      const refs=[];
      for(let a=0;a<row.length;a+=2){
        const id=cards.length, short=(a?"经点":"顶点")+(j+1), name=loop.name+short;
        const note=a?"弧经点按起始顶点编号。改点后由三点重新确定圆弧。":"U 向右，V 向上。仅移动选中的点。";
        const fields=["U","V"].map((axis,f)=>({name:"坐标 "+axis,unit:"mm",mode:"signed",
          target:name+axis,value:row[a+f],key:"p"+id+axis}));
        cards.push({name,short,note,fields,kind:"vertex",ids:[],loop:loop.name,via:!!a});
        refs.push(id);
      }
      loop.indices.push(refs);
    }
  }
  el("dimensionMode").onclick=()=>goTo(0);
  el("pointMode").onclick=()=>{
    const c=cards[selected];
    if(c.kind==="vertex")return;
    const l=model.loops.find(x=>c.ids.includes(x.op))||model.loops[0];
    goTo(l.indices[0][0]);
  };
  group.onchange=()=>goTo(model.loops.find(x=>x.name===group.value).indices[0][0]);
  graph.addEventListener("pointermove",move);
  for(const event of ["pointerup","pointercancel","lostpointercapture"])graph.addEventListener(event,()=>{drag=null});
}
function goTo(i){
  const c=cards[i];
  activeLoop=c.loop||null;
  if(activeLoop)group.value=activeLoop;
  group.hidden=!activeLoop;
  el("pointMode").setAttribute("aria-pressed",String(!!activeLoop));
  el("dimensionMode").setAttribute("aria-pressed",String(!activeLoop));
  el("search").value="";el("search").placeholder=activeLoop?"顶点或经点":"编号或类型";
  populate();choose(i);
}
function coords(i){
  return cards[i].fields.map(f=>{
    const t=fieldText(f),v=Number(t);
    return isDirty(f)&&t!==""&&Number.isFinite(v)&&Math.abs(v)<=100000?v:f.value;
  });
}
function pinDown(e,i){
  if(e.button!==0||!e.isPrimary)return;
  const matrix=graph.getScreenCTM().inverse(),start=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix);
  e.preventDefault();
  const fields=axes(cards[i]);
  drag={id:e.pointerId,i,start,matrix,fields,
    base:fields.map(f=>isDirty(f)&&Number.isFinite(+fieldText(f))?+fieldText(f):f.value)};
  graph.setPointerCapture(e.pointerId);
  if(cards[i].kind==="vertex")choose(i);else goTo(i);
}
function axes(c){
  return c.fields.filter(f=>f.mode==="signed"||f.mode==="shift");
}
function move(e){
  if(!drag||drag.id!==e.pointerId)return;
  const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(drag.matrix);
  const delta=[(p.x-drag.start.x)/model.px,(drag.start.y-p.y)/model.px];
  const round=e.shiftKey?10:1;
  for(const [j,f] of drag.fields.entries()){
    const box=el("fields").querySelector('[data-key="'+f.key+'"]');
    const v=normal(drag.base[j]+Math.round(delta[j]*round)/round);
    if(v===box.value)continue;
    box.value=v;
    if(v===normal(f.value))values.delete(f.key);else values.set(f.key,v);
    box.parentElement.classList.toggle("changed",isDirty(f));
  }
  collect();
}
function pins(){
  handles.replaceChildren();
  if(!activeLoop)return;
  const loop=model.loops.find(x=>x.name===activeLoop);
  for(const i of loop.indices.flat()){
    const c=cards[i], [x,y]=mapUV(...coords(i)), focus=i===selected;
    const g=svgNode("g",{"class":"pin","data-pin":c.name,"transform":"translate("+x+" "+y+") scale("+(1/scale)+")"});
    const color=c.fields.some(isDirty)?"#bf4210":focus?"#0959ba":c.via?"#8a459a":"#076d72";
    const tip=svgNode("title");tip.textContent=c.name;
    g.append(tip,svgNode("circle",{r:9,fill:"transparent"}));
    const s=c.via?svgNode("path",{d:"M0 -6L6 0L0 6L-6 0Z"}):svgNode("circle",{r:focus?6:4.7});
    s.setAttribute("class","dot");s.setAttribute("fill",focus?color:"white");
    s.setAttribute("stroke",color);s.setAttribute("stroke-width","2");g.append(s);
    if(focus){
      const text=svgNode("text",{x:x>617?-10:10,y:-11,"font-size":15,fill:color,stroke:"white","stroke-width":4,
        "text-anchor":x>617?"end":"start","paint-order":"stroke","font-weight":650});
      text.textContent=c.short;g.append(text);
    }
    g.onpointerdown=e=>pinDown(e,i);
    handles.append(g);
  }
}
// Three actual design points determine the circle. The SVG y-axis points down.
function arc(a,m,b){
  const u=m[0]-a[0],v=m[1]-a[1],w=b[0]-a[0],h=b[1]-a[1],cross=u*h-v*w;
  if(Math.abs(cross)<1e-8)throw Error("圆弧的三个点不能共线或重合。");
  const r=Math.hypot(u,v)*Math.hypot(w,h)*Math.hypot(u-w,v-h)/(2*Math.abs(cross));
  const major=u*(u-w)+v*(v-h)>1e-9?1:0;
  return " A"+r+" "+r+" 0 "+major+" "+(cross>0?1:0)+" "+b.join(" ");
}
function drawLoops(){
  for(const loop of model.loops){
    if(!loop.indices.some(ids=>ids.some(i=>cards[i].fields.some(isDirty))))continue;
    const rows=loop.indices.map(ids=>ids.map(i=>mapUV(...coords(i))));
    let path="M"+rows[0][0].join(" ");
    for(const [j,[a,m]] of rows.entries()){
      const b=rows[(j+1)%rows.length][0];
      if(Math.hypot(a[0]-b[0],a[1]-b[1])<1e-8)throw Error("相邻顶点不能重合。");
      path+=m?arc(a,m,b):" L"+b.join(" ");
    }
    ghost.append(svgNode("path",{d:path+" Z"}));
  }
}
function drawShifts(curr){
  for(const c of cards){
    if(!["window","pocket"].includes(c.kind))continue;
    const [du,dv]=axes(c).map(f=>curr.get(f.key));
    if(!du&&!dv)continue;
    if(cards.some(x=>x.loop===c.name&&x.fields.some(isDirty)))
      throw Error(c.name+" 的整体平移与移点请分两轮进行。");
    const path=symbols.find(g=>+g.dataset.part===c.ids[0]).querySelector("path");
    ghost.append(svgNode("path",{d:path.getAttribute("d"),transform:"translate("+du*model.px+" "+(-dv*model.px)+")"}));
  }
}
function checkPlate(values){
  const at=k=>values.get(k),L=at("plateL"),W=at("plateW"),r=at("cornerR")||0;
  if(Math.min(at("plateT"),L-2*r,W-2*r)<.02-1e-9||(at("cornerR")!==undefined&&r<.02))
    return "板厚、圆角半径和剩余直边须至少为 0.02 mm。";
  const holes=[];
  if(values.has("pitchX")){
    const {cols,rows}=cards[1],x=at("pitchX"),y=at("pitchY"),d=at("gridD")??at("holeD");
    for(let j=1-rows;j<rows;j+=2)for(let i=1-cols;i<cols;i+=2)holes.push([i*x/2,j*y/2,d/2]);
  }
  for(const key of ["hole","hole2"])if(values.has(key+"X"))
    holes.push([at(key+"X"),at(key+"Y"),at(key+"D")/2]);
  for(let i=0;i<holes.length;i++)for(let j=0;j<i;j++){
    const [a,b,c]=holes[i],[x,y,z]=holes[j];
    if(Math.hypot(a-x,b-y)-c-z<.02-1e-9)return "两孔净距须至少为 0.02 mm。";
  }
  function fits(x,y,h){
    const u=L/2-Math.abs(x),v=W/2-Math.abs(y);
    const margin=u<r&&v<r?r-Math.hypot(r-u,r-v):Math.min(u,v);
    return h>=.01&&margin-h>=.02-1e-9;
  }
  for(const [x,y,h] of holes)if(!fits(x,y,h))
    return "孔径和孔到板边的净距须至少为 0.02 mm。";
  if(values.has("slotL")){
    const x=at("slotX"),y=at("slotY"),rad=at("slotW")/2,b=at("slotL")/2-rad;
    const vertical=cards.find(c=>c.kind==="slot").axis===1;
    const dx=vertical?0:b,dy=vertical?b:0;
    if(b<.01-5e-10||rad<.01)return "槽宽和总长减去槽宽的差值须至少为 0.02 mm。";
    if(!fits(x+dx,y+dy,rad)||!fits(x-dx,y-dy,rad))return "槽到板边的净距须至少为 0.02 mm。";
    for(const [u,v,h] of holes){
      const gap=Math.hypot(Math.max(0,Math.abs(x-u)-dx),Math.max(0,Math.abs(y-v)-dy));
      if(gap-rad-h<.02-1e-9)return "孔到槽的净距须至少为 0.02 mm。";
    }
  }
  return "";
}
function feedback(curr,edited,warn){
  ghost.replaceChildren();pins();
  let hint="";
  if(!warn&&edited){
    try{
      drawLoops();drawShifts(curr);
      hint=drawFeatures(ghost,curr);
    }catch(error){
      ghost.replaceChildren();
      warn=error.message||"请检查输入的尺寸。";
    }
  }
  const note=el("trace");
  const guide=activeLoop?"圆点为顶点，菱形为弧经点。可拖动，Shift 微调。":
        cards.some(c=>c.kind!=="vertex"&&axes(c).length===2)?"拖动带坐标的特征可移位，按住 Shift 微调 0.1 mm。":"";
  note.textContent=[guide,hint].filter(Boolean).join(" ");
  note.hidden=!note.textContent;
  return warn;
}
"""
