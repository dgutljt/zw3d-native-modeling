"""Orthographic studio views and triangle-plane sections of actual reopen meshes."""
import os,math,re
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from assembly import digest,require
import studio

def section(tris,colors,cut,w,h):
    # Slice the physical triangles, intersect each contour with horizontal scanlines and fill even/odd spans.
    out=Image.new("RGB",(2*w,2*h),"#f0f5f8")
    draw=ImageDraw.Draw(out)
    lines=[]
    for vertices in tris:
        y=vertices[:,:,1]
        faces=vertices[(y.min(1)<cut)&(y.max(1)>=cut)]
        a=faces.reshape(-1,3)
        b=np.roll(faces,1,axis=1).reshape(-1,3)
        hit=(a[:,1]<cut)!=(b[:,1]<cut)
        a,b=a[hit],b[hit]
        pts=a+(b-a)*((cut-a[:,1])/(b[:,1]-a[:,1]))[:,None]
        lines.append(pts[:,[0,2]].reshape(-1,2,2))
    pts=np.concatenate(lines).reshape(-1,2)
    require(len(pts),"Empty Y slice. Choose cut_y_mm inside a solid")
    lo,hi=pts.min(0),pts.max(0)
    sc=min(np.array([2*w,2*h])*.89/np.maximum(hi-lo,1e-6))
    for i,edges in enumerate(lines):
        edges=(edges-(lo+hi)/2)*sc+[w,h]
        rows={}
        for a,b in edges:
            if b[1]<a[1]:a,b=b,a
            for iy in range(math.ceil(a[1]),math.ceil(b[1])):
                rows.setdefault(iy,[]).append(a[0]+(iy-a[1])*(b[0]-a[0])/(b[1]-a[1]))
        rgb=tuple(int(235*x+5) for x in colors[i][:3])
        for y,x in rows.items():
            x.sort()
            for u,v in zip(x[::2],x[1::2]):
                draw.line((u,y,v,y),fill=rgb)
                start=int(u)+(y*(1 if i%2 else -1)-int(u))%24
                for j in range(start,int(v),24):draw.line((j,y,j+2,y),fill="#e0ebee")
        for a,b in edges:draw.line((*a,*b),fill="#213849",width=2)
    return out.resize((w,h),Image.Resampling.LANCZOS)

def render(run,parts,spec):
    from d3d import GPU
    w,h,ss=1440,960,2
    dest=run/"views";dest.mkdir()
    files=[n for n,m in parts]
    poses=np.asarray([m for n,m in parts],float).reshape(-1,3,4)
    require(0<len(parts)<=1024 and np.isfinite(poses).all(),"Invalid pose table")
    names=list(dict.fromkeys(files))
    meshes={n:studio.mesh(run/"mesh",n) for n in names}
    table={};buf=[];off=0
    for n,v in meshes.items():
        a=studio.normals(v)
        table[n]=[len(a),off]
        off+=len(a)
        buf.append(a)
    geo=np.concatenate(buf)
    world=[meshes[n]@m[:,:3].T+m[:,3] for n,m in zip(files,poses)]
    bounds=np.array([[x.reshape(-1,3).min(0),x.reshape(-1,3).max(0)] for x in world])
    low,high=bounds[:,0].min(0),bounds[:,1].max(0)
    dia=np.linalg.norm(high-low)
    mid=(low+high)/2
    require(0<dia<1e6,"Invalid extents")
    case=set(spec.get("case",[]))
    focus=set(spec.get("focus",[]))
    idx=list(range(len(parts)))
    inside=[i for i in idx if files[i] not in case]
    focus_ids=[i for i in idx if files[i] in focus]
    palette=[[.15,.56,.60,.57],[.39,.59,.78,.66],[.88,.54,.20,.64],[.66,.38,.25,.62],[.48,.61,.64,.68]]
    def hardware(n):
        return bool(re.match(r"(?:Bolt|Pin)\d",Path(n).stem,re.I))
    def color(n):
        stem=Path(n).stem
        if n in case:return [.51,.63,.70,.65]
        if hardware(n):return [.28,.38,.45,.73]
        if stem.startswith("B"):return [.42,.53,.61,.65]
        if stem.startswith("S"):return [.59,.65,.68,.75]
        if stem in ("G1","G2"):return [.08,.56,.57,.58]
        if stem in ("G3","G4"):return [.84,.46,.13,.58]
        return palette[names.index(n)%len(palette)]
    colors=np.asarray([color(f) for f in files])
    src=(f"#define W {w}\n#define H {h}\n#define SS {ss}\n"+(Path(__file__).resolve().parents[1]/"assets/metal.hlsl").read_text("utf8"))
    rgba=np.empty((h,w,4),"u1")
    gpu=GPU(w,h,ss,src.encode("ascii"),geo)
    views=[]
    def snap(select,look,delta=None,frame=None):
        eye=studio.viewport(look) if abs(look[1])!=1 or look[0] or look[2] else np.array([[1,0,0],[0,0,look[1]],[0,look[1],0]])
        if delta is None:delta=np.zeros((len(parts),3))
        if frame is None:
            projected=[world[i].reshape(-1,3)@eye.T+eye@delta[i] for i in select]
            lo=np.min([v.min(0) for v in projected],axis=0)
            hi=np.max([v.max(0) for v in projected],axis=0)
            scale=min(w*.90/(hi[0]-lo[0]),h*.88/(hi[1]-lo[1]))
            shift=[w/2,h/2,0]-scale*(hi+lo)/2
        else:scale,shift=frame
        ids=np.array(sorted(select,key=lambda i:table[files[i]][1]))
        meta=np.array([table[files[i]] for i in ids])
        starts=np.r_[0,np.flatnonzero(np.diff(meta[:,1]))+1]
        groups=np.column_stack((meta[starts,0],np.diff(np.r_[starts,len(ids)]),meta[starts,1],starts)).astype("i4")
        moved=poses[ids].copy()
        moved[:,:,3]+=delta[ids]
        pos=scale*(eye@moved)
        pos[:,:,3]+=shift
        inst=np.ascontiguousarray(np.column_stack([pos.reshape(-1,12),colors[ids]]),dtype="f4")
        gpu.draw(inst,groups,rgba)
        return Image.fromarray(rgba).convert("RGB"),(scale,shift)
    def store(tag,caption,im):
        p=dest/(tag+".png")
        arr=np.asarray(im.convert("L"))
        require(np.std(arr)>2 and arr.max()-arr.min()>35,"Blank projection "+tag)
        im.save(p)
        views.append(dict(file=p.name,caption=caption,sha256=digest(p)))
    iso=[.65,.52,1]
    try:
        main,frame=snap(idx,iso)
        store("01_iso","整机轴测",main)
        for i,(name,caption,eye) in enumerate([("front","主视  +Z",[0,0,1]),("back","后视  −Z",[0,0,-1]),
                ("left","左视  −X",[-1,0,0]),("right","右视  +X",[1,0,0]),("top","俯视  +Y",[0,1,0]),("bottom","仰视  −Y",[0,-1,0])],2):
            store(f"{i:02d}_"+name,caption,snap(idx,eye)[0])
        if case and inside:
            mechanism=[i for i in inside if not hardware(files[i])]
            store("08_drive","内部机构",snap(mechanism or inside,[-.30,.38,-1])[0])
            store("09_ghost","箱体透视叠图",Image.blend(main,snap(inside,iso,frame=frame)[0],.72))
        if focus_ids:store("10_focus","指定连接局部",snap(focus_ids,[-.30,.35,1])[0])
        if len(idx)>1:
            delta=(bounds.mean(1)-mid)*[.28,.25,1.15]
            for i,n in enumerate(files):
                if n in case:delta[i]=[0,0,1 if bounds[i].mean(0)[2]>=mid[2] else -1];delta[i]*=dia*.56
                elif hardware(n):delta[i,2]=-dia*.81
            store("11_explode","空间分解示意",snap(idx,[-.92,.55,1],delta)[0])
        cut=spec.get("cut_y_mm",float(mid[1]+dia*1e-6))
        try:im=section(world,colors,cut,w,h)
        except ValueError:
            if "cut_y_mm" in spec:raise
            v=world[int(np.argmax(np.prod(bounds[:,1]-bounds[:,0],axis=1)))]
            y=v[:,:,1];row=y[np.argmax(np.ptp(y,axis=1))]
            cut=float(row.min()+.501*(row.max()-row.min()))
            im=section(world,colors,cut,w,h)
        store("12_section",f"水平断面  Y = {cut:.3f} mm",im)
    finally:gpu.release()
    cols=3
    blue="#123449"
    families=Path(os.environ["SystemRoot"])/"Fonts"
    def font(n,b=False):return ImageFont.truetype(str(families/("msyhbd.ttc" if b else "msyh.ttc")),n)
    panel=Image.new("RGB",(1936,122+math.ceil(len(views)/cols)*464),"#e4ecf0")
    draw=ImageDraw.Draw(panel)
    draw.rectangle((0,0,1936,104),fill=blue)
    draw.text((32,24),"装配复核   /   "+Path(spec["root"]).stem[:30],font=font(37,True),fill="white")
    draw.text((1900,36),f"{len(names)} 种零件    {len(parts)} 个实例    {len(views)} 个视图",font=font(24),fill="#bcdee3",anchor="ra")
    for j,rec in enumerate(views):
        x,y=16+640*(j%3),120+464*(j//3)
        draw.rectangle((x,y,x+623,y+447),fill="white")
        with Image.open(dest/rec["file"]) as img:panel.paste(img.resize((600,400),Image.Resampling.LANCZOS),(x+12,y+4))
        draw.text((x+19,y+410),f"{j+1:02d}",font=font(20,True),fill="#087874")
        draw.text((x+67,y+408),rec["caption"],font=font(22,True),fill=blue)
    panel.save(run/"overview.png")
    return dict(extent_mm=(high-low).tolist(),cut_y_mm=cut,frames=views,triangles=sum(len(x) for x in world))

