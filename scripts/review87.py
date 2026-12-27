"""Portable review of one or two meshes. No filenames, metadata or external content."""
from base64 import b64encode
from io import BytesIO
import json
import math

from assembly import require

HTML_LIMIT = 8 * 1024 * 1024


def _encode(stream):
    return b64encode(stream).decode("ascii")


def build(raw_parts, angles, renderer):
    """Use one coordinate frame for both states. Quantize only display data."""
    import numpy as np
    from PIL import Image
    require(1 <= len(raw_parts) <= 2 and len(angles)==2 and all(map(math.isfinite, angles)),
            "选择一个零件，或另给一份同坐标系的旧版")
    shapes,notes=[],[]
    for raw in raw_parts:
        info={}
        pos,norm,faces=renderer._mesh(raw, info=info, extents=True)
        require(np.isfinite(pos).all() and np.isfinite(norm).all()
                and 0 < len(pos) <= 240000 and 0 < len(faces) <= 180000
                and faces.min() >= 0 and faces.max() < len(pos), "网格异常")
        shapes.append((pos,norm,faces))
        notes.append(info)
    low=np.min([v.min(axis=0) for v,_,_ in shapes],axis=0)
    high=np.max([v.max(axis=0) for v,_,_ in shapes],axis=0)
    center=(high+low)*.5
    scale=max(np.linalg.norm(v-center,axis=1).max() for v,_,_ in shapes)
    require(math.isfinite(scale) and scale>0, "网格范围无效")
    views=[]
    for (pos,norm,faces),info in zip(shapes,notes):
        size=info["extent"]
        require(max(size) > scale/100, "两份模型相距过远或尺寸相差过大，请先对齐坐标系与单位")
        pts=np.rint((pos-center)*(32760./scale)).astype("<i2")
        normals=np.rint(np.clip(norm,-1.,1.)*127).astype("i1")
        wide=len(pos)>65535
        tri=faces.astype("<u4" if wide else "<u2")
        # Provide an independently fitted static preview where WebGL is unavailable.
        z,n=renderer._raster(pos.copy(),norm.copy(),faces.copy(),*angles)
        im=renderer._shade(z,n)
        im.thumbnail((640,512),Image.Resampling.LANCZOS)
        out=BytesIO()
        im.save(out,format="PNG",optimize=True)
        views.append(dict(v=_encode(pts),n=_encode(normals),t=_encode(tri),wide=wide,
                          img=_encode(out.getvalue()),count=len(faces),
                          extent=[float(x) for x in size]))
        lines = info.pop("lines", [])
        if lines:
            views[-1]["lines"] = _encode(np.asarray(lines, dtype=tri.dtype))
        del z,n
    payload=dict(items=views,az=float(angles[0])%360,el=float(angles[1]))
    encoded=json.dumps(payload,separators=(",",":"),allow_nan=False)
    if len(encoded)+len(PAGE.encode("utf8")) > HTML_LIMIT:
        for item in views:
            item.pop("lines",None)
        encoded=json.dumps(payload,separators=(",",":"),allow_nan=False)
    require("<" not in encoded and ">" not in encoded, "非法的显示数据")
    return PAGE.replace("__MODEL__",encoded).encode("utf8"),notes


PAGE=r'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; img-src data:; object-src 'none'; form-action 'none'; base-uri 'none'">
<title>零件视图 · ZW3D Native Modeling</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#edf2f5;color:#162f43;font:15px/1.6 'Segoe UI','Microsoft YaHei',sans-serif}
main{max-width:1490px;width:94%;margin:auto;padding:2vh 0}
header,nav,section,footer,.info{display:flex;align-items:center;flex-wrap:wrap;gap:6px}
header,nav,footer,.info{justify-content:space-between}
header{padding:1vh 0 2vh}
h1{margin:0;font-size:22px;letter-spacing:.01em}
small,.info,footer{font-size:13px;color:#556e7c}
.panel{border-radius:14px;overflow:hidden;background:white;border:1px solid #d3dfe5;box-shadow:0 8px 28px #17324409}
button{background:transparent;color:#2d4959;border:1px solid transparent;border-radius:6px;font:inherit;cursor:pointer;white-space:nowrap;padding:7px 13px}
button:hover{background:#e9f0f5}
button[aria-pressed=true]{background:#17334b;color:white}
button:focus-visible,canvas:focus-visible{outline:3px solid #159b92;outline-offset:-2px}
#switch{background:#dde8ec;border-radius:8px;padding:3px;gap:2px}
#switch button[aria-pressed=true]{background:#006d68}
nav,.info{padding:13px 19px}
.viewer{position:relative;height:clamp(330px,67vh,910px);background:radial-gradient(#bdcdd966 .9px,transparent 1px) 0 0/20px 20px,#f9fbfc;isolation:isolate;overflow:hidden}
canvas,img{position:absolute;inset:0;display:block;width:100%;height:100%;touch-action:none}
canvas{cursor:grab}
canvas:active{cursor:grabbing}
img{object-fit:contain;mix-blend-mode:multiply}
footer{padding:13px 2px}
#status{color:#006d68;font-weight:600}
#dims{font-variant-numeric:tabular-nums}
[hidden]{display:none!important}
@media(max-width:670px){main{padding:6px 0}nav,.info{padding:10px}header{gap:10px}h1{font-size:19px}button{padding:6px 8px;font-size:13px}nav,section{gap:3px}.viewer{height:52vh}footer{gap:8px}.info{font-size:12px}}
</style></head><body>
<main>
<header><h1>中望 3D　·　<span id="label">零件视图</span></h1>
<section id="switch" aria-label="版本"><button id="old">改型前</button><button id="new">改型后</button></section></header>
<div class="panel">
<nav id="toolbar"><section id="angles"></section><section>
<button id="edges" aria-pressed="true" title="显示锐边并区分前后深度">棱线</button>
<button id="less" aria-label="缩小">−</button><button id="home">复位</button><button id="more" aria-label="放大">＋</button></section></nav>
<div class="viewer"><canvas id="part" tabindex="0" aria-label="拖动或按方向键旋转，滚轮缩放，双击复位"></canvas>
<img id="static" alt="当前版本的静态预览" hidden></div>
<div class="info"><span id="status" aria-live="polite"></span><span id="dims"></span></div>
</div>
<footer><span id="help">拖动旋转　滚轮缩放　双击复位</span><span>文件含完整显示网格，分享前请确认授权。显示尺寸取自 STEP 轴向包围盒，仅供查看。</span></footer>
</main>
<script>
"use strict";
const data=__MODEL__,parts=data.items,$=s=>document.getElementById(s),canvas=$('part');
const cams=[[data.az,data.el],[data.az+180,-data.el],[0,90],[0,-90],[-90,0],[0,0]];
let a=data.az,e=data.el,zoom=1,current=parts.length-1,gl=null,program=null,drag=null,accent=true;
const decoded=s=>Uint8Array.from(atob(s),x=>x.charCodeAt(0));
function setup(){
 gl=canvas.getContext("webgl",{antialias:true,alpha:true,preserveDrawingBuffer:true});
 if(!gl || parts.some(p=>p.wide)&&!gl.getExtension("OES_element_index_uint"))throw Error("No WebGL");
 const vs="attribute vec3 P,N;uniform vec3 R,U,V;uniform vec2 k,d,band;varying vec3 n;varying float depth;void main(){vec3 p=vec3(dot(P,R),dot(P,U),dot(P,V));gl_Position=vec4((p.xy-d)*k,-p.z*.86,1.);depth=clamp((band.x-p.z)*band.y,0.,1.);n=vec3(dot(N,R),dot(N,U),dot(N,V));}";
 const fs="precision mediump float;uniform bool wire;varying vec3 n;varying float depth;void main(){if(wire){gl_FragColor=vec4(.07,.19,.26,1.);return;}vec3 L=normalize(vec3(.48,.88,.74));vec3 N=normalize(n);float i=.31+.25*(.5+.5*N.y)+.54*max(0.,dot(L,N))+.16*max(0.,N.z);float shine=pow(max(0.,dot(N,normalize(L+vec3(0.,0.,1.)))),27.);gl_FragColor=vec4((vec3(.58,.74,.84)*i+.3*shine)*(1.-.28*sqrt(depth)),1.);}";
 program=gl.createProgram();
 for(const [type,source]of[[gl.VERTEX_SHADER,vs],[gl.FRAGMENT_SHADER,fs]]){
  const shader=gl.createShader(type);gl.shaderSource(shader,source);gl.compileShader(shader);
  if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error("Shader");
  gl.attachShader(program,shader);gl.deleteShader(shader)
 }
 gl.linkProgram(program);
 if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error("Program");
 gl.useProgram(program);gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);
 function buffer(bytes,slot){const h=gl.createBuffer();gl.bindBuffer(slot,h);gl.bufferData(slot,bytes,gl.STATIC_DRAW);return h}
 for(const p of parts){
  p.pos=new Int16Array(decoded(p.v).buffer);
  p.vertex=buffer(p.pos,gl.ARRAY_BUFFER);
  p.normal=buffer(decoded(p.n),gl.ARRAY_BUFFER);
  p.tri=buffer(decoded(p.t),gl.ELEMENT_ARRAY_BUFFER);
  if(p.lines){
   const line=decoded(p.lines);p.line=buffer(line,gl.ELEMENT_ARRAY_BUFFER);
   p.lineCount=line.byteLength/(p.wide?4:2);
  }
 }
 if(gl.getError()!==gl.NO_ERROR)throw Error("Buffer");
}
function draw(){
 if(!gl)return;
 const b=canvas.getBoundingClientRect(),pr=Math.min(2,devicePixelRatio||1);
 const w=Math.max(1,Math.round(b.width*pr)),h=Math.max(1,Math.round(b.height*pr));
 if(w!==canvas.width||h!==canvas.height){canvas.width=w;canvas.height=h}
 gl.viewport(0,0,w,h);gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
 const para=t=>gl.getUniformLocation(program,t),r=Math.PI/180,c=Math.cos(a*r),s=Math.sin(a*r),t=Math.sin(e*r),q=Math.cos(e*r);
 gl.uniform3f(para("R"),-s,c,0);gl.uniform3f(para("U"),-c*t,-s*t,q);gl.uniform3f(para("V"),c*q,s*q,t);
 // Fit the union in the same model axes even when switching revisions.
 let loX=2,hiX=-2,loY=2,hiY=-2,loZ=2,hiZ=-2;
 for(const p of parts){
   const vs=p.pos;
   for(let i=0;i<vs.length;i+=3){
    const x=(-s*vs[i]+c*vs[i+1])/32767,y=(-c*t*vs[i]-s*t*vs[i+1]+q*vs[i+2])/32767;
    const z=(c*q*vs[i]+s*q*vs[i+1]+t*vs[i+2])/32767;
    loX=Math.min(x,loX);hiX=Math.max(x,hiX);loY=Math.min(y,loY);hiY=Math.max(y,hiY);
    loZ=Math.min(z,loZ);hiZ=Math.max(z,hiZ)
   }
 }
 const f=1.75*zoom*Math.min(w/Math.max(1e-6,hiX-loX),h/Math.max(1e-6,hiY-loY));
 gl.uniform2f(para("k"),f/w,f/h);gl.uniform2f(para("d"),(loX+hiX)/2,(loY+hiY)/2);
 const m=parts[current];
 for(const [key,slot,type]of[["P",m.vertex,gl.SHORT],["N",m.normal,gl.BYTE]]){
  const id=gl.getAttribLocation(program,key);gl.bindBuffer(gl.ARRAY_BUFFER,slot);gl.enableVertexAttribArray(id);
  gl.vertexAttribPointer(id,3,type,true,0,0)
 }
 const type=m.wide?gl.UNSIGNED_INT:gl.UNSIGNED_SHORT,ink=accent&&m.line;
 gl.uniform2f(para("band"),hiZ,accent?1/Math.max(1e-6,hiZ-loZ):0);
 gl.uniform1i(para("wire"),0);
 if(ink){gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(1,1)}
 gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,m.tri);gl.drawElements(gl.TRIANGLES,3*m.count,type,0);
 if(ink){
  gl.disable(gl.POLYGON_OFFSET_FILL);gl.uniform1i(para("wire"),1);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,m.line);gl.drawElements(gl.LINES,m.lineCount,type,0);
 }
}
function render(index){
 current=index;const p=parts[current],multi=parts.length>1;
 $('switch').hidden=!multi;$('old').setAttribute('aria-pressed',String(current===0));$('new').setAttribute('aria-pressed',String(current===1));
 $('label').textContent=multi?'改型对照':'零件视图';
 $('edges').textContent=p.lines?'棱线':'层次';
 $('edges').title=p.lines?'显示锐边并区分前后深度':'区分前后深度';
 $('status').textContent=(multi?['改型前','改型后'][current]:'单件')+'　·　'+p.count.toLocaleString('zh-CN')+' 三角面';
 $('dims').textContent='X × Y × Z　约 '+p.extent.map(v=>Number(v.toFixed(2))).join(' × ')+' mm';
 if(gl){draw();return}
 canvas.hidden=true;$('toolbar').hidden=true;$('static').hidden=false;
 $('static').src="data:image/png;base64,"+p.img;
 $('help').textContent='当前为独立缩放的静态预览。可用 WebGL 浏览器查看原位对照。'
}
function camera(index){
 if(index>=0){[a,e]=cams[index];zoom=1}
 Array.from($('angles').children).forEach((b,j)=>b.setAttribute('aria-pressed',String(j===index)));
 draw()
}
let pending=false;
function rotate(x,y){
 a=(a-.4*x)%360;e=Math.min(90,Math.max(-90,e+.4*y));
 if(!pending){pending=true;requestAnimationFrame(()=>{pending=false;camera(-1)})}
}
function scale(f){zoom=Math.min(6,Math.max(.3,zoom*f));draw()}
["立体","背面","俯视","仰视","正视","右视"].forEach((name,i)=>{
 const b=document.createElement("button");b.textContent=name;b.onclick=()=>camera(i);$('angles').appendChild(b)
});
$('old').onclick=()=>render(0);$('new').onclick=()=>render(1);
$('edges').onclick=()=>{accent=!accent;$('edges').setAttribute('aria-pressed',String(accent));draw()};
$('less').onclick=()=>scale(.83);$('more').onclick=()=>scale(1.2);
$('home').onclick=canvas.ondblclick=()=>camera(0);
canvas.onpointerdown=ev=>{drag=[ev.clientX,ev.clientY,ev.pointerId];canvas.setPointerCapture(ev.pointerId)};
canvas.onpointermove=ev=>{if(drag&&drag[2]===ev.pointerId){rotate(ev.clientX-drag[0],ev.clientY-drag[1]);drag=[ev.clientX,ev.clientY,ev.pointerId]}};
canvas.onlostpointercapture=()=>drag=null;
canvas.onwheel=ev=>{ev.preventDefault();scale(Math.exp(-.0015*ev.deltaY))};
canvas.onkeydown=ev=>{
 const dirs={ArrowLeft:[25,0],ArrowRight:[-25,0],ArrowDown:[0,-25],ArrowUp:[0,25]};
 if(dirs[ev.key]){ev.preventDefault();rotate(...dirs[ev.key])}
 if(ev.key==="Home")camera(0);
 if(ev.key===" "&&parts.length===2){ev.preventDefault();render(1-current)}
};
window.addEventListener('resize',draw);
canvas.addEventListener('webglcontextlost',ev=>{ev.preventDefault();gl=null;render(current)});
try{setup()}catch(err){gl=null}
if(gl&&parts.length===2)$('help').textContent+="　空格切换改型前后";
render(current);camera(0);
</script></body></html>'''
