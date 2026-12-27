"""Offline UV overlays for plate sizes, bores, counterbores, slots and grids."""
import math

from assembly import require
from sketch88 import _number


def ghost_model(spec, doc, cards):
    """Only supplement values absent from the editable cards. Never emit source text."""
    if doc.get("native_plate") is True:
        return {}
    fields = {f["key"] for c in cards for f in c["fields"]}
    extra = {}
    holes = slots = 0
    for op in spec["operations"][1:]:
        if op["kind"] == "plane_holes":
            holes += 1
            # Shared diameters and older profiles can have fixed centres.
            if f"bore{holes}U" not in fields or f"bore{holes}V" not in fields:
                extra.setdefault("fixed", {})[holes] = [
                    [_number(u), _number(v)] for u,v in op["centers"]]
        elif op["kind"] == "plane_extrude" and not op.get("profile_cut"):
            slots += 1
            if any(f"slot{slots}"+s not in fields for s in ("U","V","_deg")):
                a,b,c,_ = (complex(_number(p[0]),_number(p[1])) for p in op["points"])
                centre, axis = (a+c)/2, b-a
                extra.setdefault("slots", {})[slots] = [
                    centre.real, centre.imag, math.degrees(math.atan2(axis.imag,axis.real))]
    p = doc["parameters"]
    for i in range(1,17):
        key = f"grid{i}"
        if key+"D" not in p:
            break
        row = [p[key+s] for s in ("First","Cols","Rows")]
        require(all(type(n) is int and n > 0 for n in row) and row[0]+row[1]*row[2]-1<=holes,
                "阵列编号和轮廓孔数不符")
        extra.setdefault("grids", []).append(row)
    return extra


GHOST = r'''
function drawFeatures(layer,curr){
  const px=model.px,extra=model.ghost||{},old=new Map(),pending=[];
  let depth=false,hull=false;
  for(const c of cards)for(const f of c.fields){
    old.set(f.key,f.value);
    if(curr.has(f.key)&&curr.get(f.key)!==f.value&&
       /^(?:plateT|profileT|slot\d+D|bore\d+CbH|pocket\d+D)$/.test(f.key))depth=true;
  }
  const val=k=>curr.get(k)??old.get(k);
  const delta=k=>old.has(k)?val(k)-old.get(k):0;
  function circle(u,v,d){
    const [cx,cy]=mapUV(u,v);
    pending.push(["circle",{cx,cy,r:d*px/2}]);
  }
  function slot(u,v,len,w,angle){
    const [cx,cy]=mapUV(u,v),width=len*px,height=w*px;
    pending.push(["rect",{x:cx-width/2,y:cy-height/2,width,height,rx:height/2,ry:height/2,
                          transform:"rotate("+(-angle)+" "+cx+" "+cy+")"}]);
  }
  if(model.native){
    if(["slotL","slotW","slotX","slotY"].some(key=>delta(key)))
      slot(val("slotX"),val("slotY"),val("slotL"),val("slotW"),90*cards.find(c=>c.kind==="slot").axis);
    if(delta("plateL")||delta("plateW")||delta("cornerR")){
      const l=val("plateL"),w=val("plateW"),[x,y]=mapUV(-l/2,w/2);
      pending.push(["rect",{x,y,width:l*px,height:w*px,rx:px*(val("cornerR")||0)}]);
    }
    if(old.has("pitchX")){
      const {cols,rows}=cards.find(c=>c.kind==="grid"),dia=old.has("gridD")?"gridD":"holeD";
      for(let j=1-rows;j<rows;j+=2)for(let i=1-cols;i<cols;i+=2)
        if(i*delta("pitchX")||j*delta("pitchY")||delta(dia))
          circle(i*val("pitchX")/2,j*val("pitchY")/2,val(dia));
    }
    if(old.has("holeX")){
      for(const k of ["hole","hole2"])
        if(delta(k+"X")||delta(k+"Y")||delta(k+"D"))
          circle(val(k+"X"),val(k+"Y"),val(k+"D"));
    }
  }else{
    // Match grid89.follow: retain individual positions and diameter exceptions.
    const offsets=new Map();
    (extra.grids||[]).forEach(([first,cols,rows],index)=>{
      const k="grid"+(index+1),du=delta(k+"U"),dv=delta(k+"V"),dd=delta(k+"D");
      if(du||dv||dd)for(let i=0;i<rows*cols;i++)
        offsets.set(first+i,[(i%cols)*du,Math.floor(i/cols)*dv,dd]);
    });
    for(const k of old.keys()){
      if(/^bore\d+$/.test(k)){
        const n=Number(k.slice(4)),[du,dv,dd]=offsets.get(n)||[0,0,0];
        const moved=du||dv||delta(k+"U")||delta(k+"V");
        const bore=moved||dd||delta(k),seat=moved||delta(k+"CbD");
        if(old.has("hullR"+n)&&(moved||delta("hullR"+n)))hull=true;
        if(!bore&&!seat)continue;
        const d=val(k)+dd,cb=val(k+"CbD");
        if(d<=0||d>100000||cb!==undefined&&cb<=d)
          return "联动后孔径无效，请核对单孔和沉孔尺寸。";
        const centres=extra.fixed?.[n]||[[val(k+"U")+du,val(k+"V")+dv]];
        for(const [u,v] of centres){
          if(bore)circle(u,v,d);
          if(seat&&cb!==undefined)circle(u,v,cb);
        }
      }else if(/^slot\d+L$/.test(k)){
        const s=k.slice(0,-1),fixed=extra.slots?.[Number(s.slice(4))];
        if(!["L","W","U","V","_deg"].some(a=>delta(s+a)))continue;
        slot(val(s+"U")??fixed?.[0],val(s+"V")??fixed?.[1],val(k),val(s+"W"),val(s+"_deg")??fixed?.[2]);
      }
    }
  }
  for(const [tag,attrs] of pending)layer.append(svgNode(tag,attrs));
  return (hull?"包络外形保留原版，联动结果请重新生成草图。":"")+
         (depth?"厚度和深度请看改动数值。":"");
}
'''
