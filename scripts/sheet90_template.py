"""Static first-party HTML for an offline edit request. The CAD model stays untouched."""
PAGE = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';script-src 'unsafe-inline';style-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>中望 3D · 轮廓选改</title>
<style>
:root{color-scheme:light;--ink:#142f45;--sub:#486679;--line:#d5e0e6;--blue:#1164bd;--teal:#006a67;--light:#e7f5f2;--paper:#f3f6f8;--danger:#9d3518;font:15px/1.55 'Segoe UI','Microsoft YaHei',sans-serif;color:var(--ink);background:var(--paper)}
*{box-sizing:border-box}
body,h1,h2,p{margin:0}
h1{font-size:19px;display:flex;align-items:center;gap:10px}
h2{font-size:18px}
button,textarea,input{font:inherit;color:inherit;min-width:0}
button{cursor:pointer;background:white;border:1px solid var(--line);border-radius:7px;padding:6px 12px;font-size:14px}
button:hover{border-color:var(--teal);background:#f3fbfa}
button:disabled{cursor:default;opacity:.42}
:focus-visible{outline:3px solid #177e9e;outline-offset:2px}
header{background:#142e42;color:white}
.top,main{width:min(1380px,94%);margin:auto}
.top,.row,.legend,.tools,.fit,.chip{display:flex;align-items:center;gap:10px}
.row,.tools,.top,.fit{justify-content:space-between}
.top{min-height:62px}
header small{color:#a1e1d7;letter-spacing:1px;font-size:13px}
.tag{font-size:12px;background:#d7f3ea;color:var(--teal);border-radius:5px;padding:3px 8px}
main{padding:21px 0}
.layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(350px,35%);background:white;border:1px solid var(--line);border-radius:14px;overflow:hidden}
section{display:flex;flex-direction:column;min-width:0}
figure{margin:0;padding:0 12px;flex:1;display:flex;align-items:center;overflow:hidden;position:relative}
figure svg{width:100%;max-height:65vh;min-height:260px;overflow:hidden}
figure text{pointer-events:none;user-select:none}
figure g[data-part]{cursor:pointer}
figure g.active :is(path,circle){stroke:var(--blue);stroke-width:2.7;fill:#cde7ff}

.tools{padding:18px 24px 0;flex-wrap:wrap}
#info{font-size:15px;font-weight:600}
.tools button{padding:2px 9px;min-width:32px}
.tools output{font-size:13px;min-width:42px;text-align:center}
.legend{font-size:13px;gap:17px;padding:10px 24px 20px;flex-wrap:wrap;color:var(--sub)}
.legend span:before{content:"";width:11px;height:11px;display:inline-block;margin-right:5px;vertical-align:-1px;border-radius:50%;border:2px solid var(--teal)}
.legend span:nth-child(2):before{border-color:#a35714;background:#ffe5c5}
.legend span:nth-child(3):before{border-color:var(--blue);background:#cde7ff}
.legend small{margin-left:auto;font-size:12px}
aside{min-width:0;padding:22px;border-left:1px solid var(--line)}
#search{border:1px solid #c2d1dc;border-radius:7px;font-size:14px;padding:6px 10px;width:48%;background:#fcfdff}
#picks{display:flex;flex-wrap:wrap;gap:6px;margin:15px 0;overflow:auto;max-height:150px;padding:3px}
#picks button{flex:1 0 66px;position:relative}
#picks button[aria-pressed=true]{background:var(--ink);color:white;border-color:var(--ink)}
#picks button.changed:after{content:"";position:absolute;right:4px;top:4px;width:6px;height:6px;background:#e5a235;border-radius:7px}
#detail{padding:18px 0 0;border-top:1px solid var(--line)}
#title{font-size:22px}
#note{margin:7px 0 12px;min-height:25px}
#fields{display:grid;grid-template-columns:1fr 1fr;gap:13px}
label{display:block;font-size:13px;color:var(--sub);min-width:0}
label div{display:flex;align-items:center;padding:8px 10px;border:1px solid #c4d4dc;background:white;border-radius:7px;margin-top:4px}
label input{width:100%;font-size:17px;color:var(--ink);background:transparent;border:0;outline:none!important;font-variant-numeric:tabular-nums;appearance:textfield}
label div:focus-within{box-shadow:0 0 0 2px var(--blue)}
label div.changed{background:#fff8e8;border-color:#efbd67}
#fields small{font-size:12px}
small,p,.sub{color:var(--sub);font-size:13px}
#revisions{margin-top:19px;border-top:1px solid var(--line);padding-top:12px}
#summary{margin-top:6px;display:flex;gap:5px;flex-wrap:wrap;overflow:auto;max-height:110px}
#summary button{font-size:13px;background:#fff8ed;color:#814310;border-color:#f3dfbd;padding:4px 8px;overflow-wrap:anywhere;text-align:left}
#summary button:hover{border-color:#b4610a}
#picks{display:grid;grid-template-columns:repeat(auto-fill,minmax(62px,1fr))}
#picks button{padding:7px 3px}
#picks:has(p){display:block}
#clearOne{font-size:13px;padding:4px 8px}
.request{border-radius:13px;margin-top:15px;background:white;border:1px solid var(--line);padding:18px 23px}
#saveBox95{margin:10px 0}#note95{font-size:12px;line-height:1.5;margin-inline-start:8px}
#save95{font-size:13px;color:var(--teal)}
#copy{background:var(--teal);border-color:var(--teal);color:white;font-weight:600}
#copy:enabled:hover{background:#00524f}
#cmd{background:#f4f7fa;border:1px solid var(--line);resize:vertical;padding:10px 13px;border-radius:8px;margin:12px 0 6px;width:100%;display:block;min-height:54px;font-size:15px}
#warn{color:var(--danger)}
#count{color:var(--teal);font-size:13px;margin-left:7px;font-weight:400}
footer{margin-top:12px;color:#4b6679;font-size:12px}
@media(max-width:930px){aside{padding:16px}main{padding:14px 0}.layout{grid-template-columns:minmax(0,1fr) 316px}.legend small{margin-left:0}}
@media(max-width:760px){.layout{display:block}.top,main{width:95%}.top{min-height:54px}header small{display:none}aside{border-left:0;border-top:1px solid var(--line)}.legend{padding:8px 15px 13px;gap:10px}.legend small{margin-left:auto}figure{padding:0 4px}figure svg{max-height:49vh;min-height:190px}.tools{padding:12px 15px 0;gap:5px}#info{font-size:13px}.tools .row{gap:4px}.tools button{padding:2px 5px;min-width:26px}#picks{max-height:120px;margin:10px 0}#detail{padding-top:12px}.request{padding:14px}.request .row{gap:5px}.request button{font-size:13px;padding:6px 8px}#title,h1{font-size:18px}.legend small{display:none}}
@media(max-width:390px){.tools{justify-content:center}#info{width:100%;text-align:center}.request h2{font-size:16px}.request .fit{align-items:flex-start}#count{display:block;margin-left:0}#picks button{flex-basis:53px;font-size:13px;padding:5px}.tag{padding:2px 6px}}
__POINT_STYLE__
</style></head><body>
<header><div class="top"><h1><svg viewBox="0 0 32 32" width="29" height="29" aria-hidden="true"><path d="M6 5H26Q29 5 29 8V24Q29 27 26 27H6Q3 27 3 24V8Q3 5 6 5Z" fill="none" stroke="#8ce8db" stroke-width="2"/><circle cx="10" cy="11" r="2.2" fill="#fff"/><circle cx="22" cy="21" r="2.2" fill="#fff"/><path d="M16 8V24M7 16H25" stroke="#8ce8db" stroke-dasharray="2 2"/></svg>中望 3D　轮廓选改</h1><small>局部 U / V　 ·　毫米</small><span class="tag">离线预览</span></div></header>
<main>
<div class="layout"><section aria-label="几何预览">
<div class="tools"><div id="info"></div>
<div class="row"><button id="out" aria-label="缩小">−</button><output id="ratio">100%</output><button id="in" aria-label="放大">＋</button><button id="home">复位</button></div></div>
<figure>__FIGURE__</figure>
<div class="legend"><span>贯通</span><span>有深度</span><span>已选中</span><span class="change">拟改尺寸</span><small>实线与标注保留原版</small></div>
<p id="trace" hidden></p>
</section>
<aside>
<div id="switch" hidden><button id="dimensionMode" aria-pressed="true">特征尺寸</button><button id="pointMode" aria-pressed="false">轮廓点</button></div>
<div id="featurebar" class="row"><h2>选择特征</h2><select id="scope" aria-label="选择轮廓" hidden></select><input id="search" type="search" placeholder="编号或类型" aria-label="筛选特征"></div>
<div id="picks" aria-label="特征列表"></div>
<div id="detail"><div class="row"><h2 id="title"></h2><button id="clearOne">还原此项</button></div><p id="note"></p><div id="fields"></div></div>
<div id="revisions" hidden><small>已编辑尺寸　·　点选可继续修改</small><div id="summary"></div></div>
</aside></div>
<div class="request">
<div class="fit"><h2>改型请求<span id="count"></span></h2><div class="row"><button id="clear">全部还原</button><button id="copy">复制改动</button></div></div>
<textarea id="cmd" readonly rows="2" aria-label="改型请求文本" placeholder="点击轮廓内的孔、槽或腔，输入目标尺寸。"></textarea>
<p id="warn" role="status"></p>
<div id="saveBox95" hidden><button id="save95" type="button" disabled>保存设计 .txt</button>
<span id="note95"></span></div>
<p id="tip">将这段话用于相同版本的下一轮改型。虚线仅辅助定位，请在建模入口预览并核对尺寸、相交和余量。</p></div>
<footer>本页只含轮廓数据，不连接中望。坐标取自局部平面。关闭页面将清空输入。</footer>
</main>
<script>
"use strict";
const model=__MODEL__, cards=model.cards, el=id=>document.getElementById(id);
const graph=document.querySelector("figure svg"), picks=el("picks");
const symbols=Array.from(graph.querySelectorAll("[data-part]"));
let selected=0,scale=1;
const values=new Map();
const normal=x=>Math.abs(x)<1e-10?"0":Number(x.toFixed(6)).toString();
function fieldText(f){return values.get(f.key)??normal(f.value)}
function isDirty(f){return values.has(f.key)}
function node(tag,text,cls){const v=document.createElement(tag);v.textContent=text;if(cls)v.className=cls;return v}
el("info").textContent="厚 "+normal(model.thickness)+" mm　·　"+model.stats;
__POINT_SCRIPT__
__GHOST_SCRIPT__
function resize(mult){
  scale=Math.max(1,Math.min(4,scale*mult));
  let x=374,y=369.5;
  const focus=symbols.filter(v=>v.classList.contains("active"));
  if(focus.length){
    const boxes=focus.map(v=>v.getBBox());
    x=(Math.min(...boxes.map(b=>b.x))+Math.max(...boxes.map(b=>b.x+b.width)))/2;
    y=(Math.min(...boxes.map(b=>b.y))+Math.max(...boxes.map(b=>b.y+b.height)))/2;
  }
  if(cards[selected].kind==="vertex")[x,y]=mapUV(...coords(selected));
  const w=748/scale,h=565/scale;
  graph.setAttribute("viewBox",[Math.min(Math.max(0,x-w/2),748-w),Math.min(Math.max(87,y-h/2),652-h),w,h].join(" "));
  el("ratio").textContent=Math.round(scale*100)+"%";
  el("out").disabled=scale<=1;el("in").disabled=scale>=4;pins();
}
el("out").onclick=()=>resize(2/3);el("in").onclick=()=>resize(1.5);el("home").onclick=()=>resize(0);
function choose(i,scroll=true){
  selected=i;
  const c=cards[i];
  for(const v of symbols)v.classList.toggle("active",c.ids.includes(+v.dataset.part));
  if(!drag)resize(1);
  for(const b of picks.querySelectorAll("button")){
    b.setAttribute("aria-pressed",String(+b.dataset.index===i));
    if(scroll&&+b.dataset.index===i){
      const offset=b.getBoundingClientRect().top-picks.getBoundingClientRect().top;
      if(offset<0||offset+b.offsetHeight>picks.clientHeight)picks.scrollTop+=offset-8;
    }
  }
  el("title").textContent=c.name;el("note").textContent=c.note;
  const list=el("fields");list.replaceChildren();
  if(!c.fields.length)list.append(node("small",model.loops.some(l=>c.ids.includes(l.op))?"切换到「轮廓点」即可改形状。":"轮廓固定，供定位核对。"));
  for(const f of c.fields){
    const l=node("label",f.name), box=node("div",""), input=node("input","");
    input.value=fieldText(f);input.inputMode="decimal";input.autocomplete="off";input.maxLength=16;
    input.dataset.key=f.key;input.setAttribute("aria-label",f.target);
    box.classList.toggle("changed",isDirty(f));
    input.oninput=()=>{
      const raw=input.value.trim().replace("−","-");
      if(raw===normal(f.value))values.delete(f.key);else values.set(f.key,raw);
      box.classList.toggle("changed",isDirty(f));collect();
    };
    box.append(input,node("small",f.unit));l.append(box);list.append(l)
  }
  collect();
}
function populate(){
  const q=el("search").value.trim().replace(/\s/g,"");
  picks.replaceChildren();
  for(const [i,c] of cards.entries()){
    if((c.loop||null)!==activeLoop)continue;
    if(q && !c.name.includes(q) && !(c.kind==="hole"&&("通"+c.name).includes(q)))continue;
    const b=node("button",c.short||c.name);b.dataset.index=i;b.onclick=()=>choose(i,false);picks.append(b)
  }
  if(!picks.children.length)picks.append(node("p","没有匹配的特征"));
}
function collect(){
  const words=[],edits=[],curr=new Map();
  let warn="";
  for(const b of picks.querySelectorAll("button"))b.classList.toggle("changed",cards[+b.dataset.index].fields.some(isDirty));
  for(const c of cards)for(const f of c.fields){
    const text=fieldText(f),n=Number(text);
    curr.set(f.key,isDirty(f)?n:f.value);
    if(!isDirty(f))continue;
    const valid=/^-?(?:\d{1,6}(?:\.\d{1,6})?|\.\d{1,6})$/.test(text);
    if(!valid||!Number.isFinite(n)||Math.abs(n)>100000||(f.mode==="positive"&&n<=0)||(f.mode==="angle"&&Math.abs(n)>360)){
      warn=f.target+" 的数值超出范围或格式有误。";break;
    }
    if(model.native&&(text.split(".")[1]||"").length>3){
      warn=f.target+" 最多三位小数。";break;
    }
    if(n===f.value)continue;
    if(model.seed95&&f.mode==="positive"&&n!==Number(n.toFixed(3))){
      warn=f.target+" 最多三位小数。坐标和角度可保留六位。";break;
    }
    if(f.mode==="shift")words.push(c.name+"整体沿"+(n>0?"+":"-")+f.axis+"移动"+normal(Math.abs(n)));
    else words.push(f.target+"改为"+normal(n)+(f.unit==="°"?"度":""));
    edits.push([c,f])
  }
  if(!warn&&model.native)warn=checkPlate(curr);
  const t=curr.get("profileT")??model.thickness;
  for(const c of cards)for(const f of c.fields){
    const v=curr.get(f.key);
    if(!warn&&f.name.endsWith("深度")&&v>=t)warn=c.name+f.name+" 必须小于板厚。";
    if(!warn&&f.name==="沉孔直径"&&v<=curr.get(f.key.slice(0,-3)))warn=c.name+"沉孔直径须大于通孔直径。";
    if(!warn&&f.name==="长度"&&v<=curr.get(f.key.slice(0,-1)+"W"))warn=c.name+"长度须大于槽宽。";
  }
  for(const [c,f] of edits.filter(pair=>pair[0].kind==="grid")){
    for(const [other,g] of edits){
      if(other.kind!=="hole"||!c.ids.includes(other.ids[0]))continue;
      const axis={通孔直径:"D","中心 U":"U","中心 V":"V"}[g.name];
      if(axis&&f.key.endsWith(axis))warn="整组和单孔改到了同一尺寸，请分两轮修改。";
    }
  }
  const changed=el("summary");
  changed.replaceChildren();
  let changes=0;
  for(const [i,c] of cards.entries()){
    for(const f of c.fields.filter(isDirty)){
      const name=f.target+"　"+normal(f.value)+" → "+(fieldText(f)||"…");
      const b=node("button",name);b.type="button";
      b.onclick=()=>{
        goTo(i);
        el("fields").querySelector('[data-key="'+f.key+'"]').focus();
      };
      changed.append(b);changes++;
    }
  }
  el("revisions").hidden=!changes;
  const cmd=words.join("，");
  if(cmd.length>500||words.length>16)warn="改动过多，请分两轮提交。";
  warn=feedback(curr,words.length,warn);
  if(model.seed95){
    const limit=edits.some(([,f])=>f.mode!=="shift"&&Math.abs(curr.get(f.key))>=100000);
    el("save95").disabled=!!warn||limit;
    el("save95").textContent=cmd&&!warn?"另存含改动的设计 .txt":"保存当前设计 .txt";
    el("note95").textContent=limit?"另存时尺寸和坐标绝对值须小于 100000 mm。":model.notice95+" 新建前请用 --design-file 预览。";
  }
  el("cmd").value=warn?"":cmd;el("copy").disabled=!!warn||!cmd;el("warn").textContent=warn;
  el("clearOne").disabled=!cards[selected].fields.some(isDirty);el("clear").disabled=!values.size;
  el("count").textContent=warn?"请检查输入":words.length?words.length+" 项修改":"暂无修改";
}
setupPoints();
for(const g of symbols){
  const index=cards.findIndex(c=>c.ids.includes(+g.dataset.part));
  if(index>=0&&axes(cards[index]).length===2){
    g.style.touchAction="none";
    g.style.cursor="grab";
    g.onpointerdown=e=>{if(!activeLoop)pinDown(e,index)};
  }
  g.onclick=()=>{
  // Individual profile holes have their own cards first. A centered native
  // array has one card for all members, even when a user clicks the last one.
  const i=cards.findIndex(c=>c.ids.includes(+g.dataset.part));
  const loop=activeLoop&&model.loops.find(x=>x.op===+g.dataset.part);
  if(loop)goTo(loop.indices[0][0]);
  else if(i>=0)goTo(i)
  };
}
el("search").oninput=()=>{populate();const b=picks.querySelector("button");choose(b?+b.dataset.index:selected,false)};
el("clearOne").onclick=()=>{for(const f of cards[selected].fields)values.delete(f.key);choose(selected,false)};
el("clear").onclick=()=>{values.clear();choose(selected,false)};
if(model.seed95){
  el("saveBox95").hidden=false;
  el("save95").onclick=()=>{
    if(el("save95").disabled||el("warn").textContent)return;
    const change=el("cmd").value;
    const payload=model.seed95+(change?"\n改型 "+change:"")+"\n";
    const blob=new Blob([payload],{type:"text/plain;charset=utf-8"});
    const a=document.createElement("a");
    const local=URL.createObjectURL(blob);
    a.download="ZW3D-profile.txt";a.href=local;document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(local),8000);
  };
}
el("copy").onclick=async()=>{
  const cmd=el("cmd");cmd.select();
  try{await navigator.clipboard.writeText(cmd.value);el("count").textContent="已复制"}
  catch(e){el("count").textContent="已选中，请手动复制"}
};
goTo(0);
</script>
</body></html>'''
