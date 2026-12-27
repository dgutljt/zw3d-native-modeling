"""Offline D3D11 studio for native mesh exports and readback poses."""
import math
import os
from pathlib import Path
import subprocess
from assembly import require

def require_tools():
    import numpy
    from PIL import Image, ImageFont
    for filename in ("msyh.ttc","msyhbd.ttc"):
        require((Path(os.environ["SystemRoot"])/"Fonts"/filename).is_file(),"Install Microsoft YaHei for video")
    import native
    f=Path(os.getenv("ZW3D_FFMPEG") or native.resolve_tools()[0]/"ffmpeg.exe")
    require(f.is_absolute() and f.is_file(),"Set ZW3D_FFMPEG to a trusted ffmpeg.exe")
    return str(f)

def settings(data,drive=False):
    if data is False and not drive:return False
    require(type(data) is dict and set(data)<={"fps","width","title","eye","step_s","switch_side"}, "Unknown video option")
    fps=data.get("fps",25)
    w=data.get("width",1920)
    sec=data.get("step_s",1.2)
    require(type(fps) is int and 12<=fps<=60 and type(w) is int and w in (1280,1920),"Use 12..60 fps and width 1280 or 1920")
    require(type(sec) in (int,float) and .25<=sec<=6 and (not drive or "step_s" not in data),"step_s is for explosion only")
    title=data.get("title","外啮合齿轮副" if drive else "装配分解与复位")
    require(type(title) is str and title.strip() and title.isprintable() and len(title)<=24,"Use a short printable title")
    eye=data.get("eye",[-.28,.42,1] if drive else [.93,.62,1])
    require(isinstance(eye,list) and len(eye)==3 and all(type(x) in (float,int) and math.isfinite(x) and abs(x)<=1e6 for x in eye)
            and math.hypot(eye[0],eye[2])>1e-6,"Eye must not be parallel to Y")
    switch=data.get("switch_side",False)
    require(type(switch) is bool and not (switch and (drive or abs(eye[2])<1e-6)), "Use switch_side for Z explosion views")
    return dict(fps=fps,width=w,title=title,eye=eye,step_s=sec,switch_side=switch)



def mesh(folder,name):
    import numpy as np
    p=folder/(Path(name).stem+".stl")
    if not p.is_file():p=Path(str(p)+".stl")
    with p.open("rb") as f:
        h=f.read(84)
        n=int.from_bytes(h[80:84],"little")
        require(n>0 and p.stat().st_size==84+n*50, "Invalid binary mesh: "+name)
        f.seek(0)
        data=f.read()
    points=np.ndarray((n,3,3),'<f4',buffer=data,offset=96,strides=(50,12,4)).copy()
    require(np.isfinite(points).all(),"Non-finite mesh coordinates")
    return points


def normals(v):
    import numpy as np
    n=np.cross(v[:,1]-v[:,0],v[:,2]-v[:,0])
    n/=np.maximum(np.linalg.norm(n,axis=1)[:,None],1e-15)
    # Preserve creases while joining short facets on cylindrical surfaces.
    xyz=v.reshape(-1,3)
    fn=n.repeat(3,axis=0)
    _,inv=np.unique(xyz.view('V12').ravel(),return_inverse=True)
    vec=np.zeros((int(inv.max())+1,3),'f4')
    np.add.at(vec,inv,fn)
    vec/=np.maximum(np.linalg.norm(vec,axis=1)[:,None],1e-12)
    avg=vec[inv]
    keep=np.einsum('ij,ij->i',avg,fn)>.967
    fn[keep]=avg[keep]
    return np.ascontiguousarray(np.column_stack((xyz,fn)),dtype='f4')


def viewport(eye):
    import numpy as np
    z=np.asarray(eye,dtype=float)
    z/=np.linalg.norm(z)
    x=np.cross([0,1,0],z)
    x/=np.linalg.norm(x)
    return np.stack((x,np.cross(x,z),z))


def tween(poses,steps,fps):
    """Lerp translations only. Every rotational pose in a movie is directly measured."""
    import numpy as np
    poses=np.asarray(poses,dtype='f8')
    yield 0,0.,poses[0]
    for i in range(1,len(poses)):
        if i==len(poses)//2+1:
            for _ in range(fps):yield i-1,1.,poses[i-1]
        for j in range(1,steps+1):
            x=j/steps
            yield i,x,poses[i-1]+(poses[i]-poses[i-1])*(x*x*(3-2*x))


def cameras(scene,mats,bounds,w,h,base,initial_scale,initial_shift):
    """Switch sides only while the mechanism is stationary. Fit every intermediate view."""
    import numpy as np
    import itertools
    fixed=[(base,initial_scale,initial_shift)]
    if not scene.get("flip_at"):return fixed
    frames=[]
    corners=[]
    for j,f in enumerate(scene["files"]):
        v=bounds[f]
        b=np.array(list(itertools.product(*zip(v.min(0),v.max(0)))))
        corners.append(b@mats[0,j,:,:3].T + mats[:,j,None,:,3])
    xyz=np.concatenate(corners,axis=1).reshape(-1,3)
    eye=base[2,:]
    start=math.atan2(eye[2],eye[0])
    span=(math.pi if eye[0]<0 else 0)
    for a in np.linspace(0.,1.,1+round(scene["video"]["fps"]*1.5)):
        ease=a*a*(3-2*a)
        angle=start-2*math.remainder(start-span,math.tau)*ease
        d=math.hypot(eye[0],eye[2])
        e=viewport([d*math.cos(angle),eye[1],d*math.sin(angle)])
        q=xyz@e.T
        lo,hi=q.min(0),q.max(0)
        scale=min(w*.91/(hi[0]-lo[0]),h*.70/(hi[1]-lo[1]))
        shift=np.array([w/2,h*.493,0])-scale*(lo+hi)*.5
        frames.append((e,scale,shift))
    return frames


def angles(poses,steps,fps,change,count):
    """Emit extra, explicitly labelled camera-only frames between stage groups."""
    reverse=len(poses)-1-change
    camera=0
    for idx,u,mat in tween(poses,steps,fps):
        yield idx,u,mat,camera,False
        if count>1 and idx in (change,reverse) and u==1:
            for camera in (range(1,count) if idx==change else range(count-2,-1,-1)):
                yield idx,u,mat,camera,True


def film(run,scene):
    import numpy as np
    from PIL import Image,ImageFont,ImageDraw
    from d3d import GPU
    from functools import lru_cache
    from assembly import digest

    opts=scene["video"]
    w=opts["width"]
    h=w*9//16
    fps=opts["fps"]
    moving=scene["kind"]=="movie"
    files=scene["files"]
    mats=np.asarray(scene["poses"],dtype='f8').reshape(-1,len(files),3,4)
    require(2<=len(files)<=1024 and np.isfinite(mats).all(),"Invalid scene")
    tables={}
    parts=[]
    bounds={}
    k=0
    for name in dict.fromkeys(files):
        v=mesh(run/"mesh",name)
        xyz=v.reshape(-1,3)
        parts.append(normals(v))
        tables[name]=(len(xyz),k)
        k+=len(xyz)
        bounds[name]=xyz
    geometry=np.ascontiguousarray(np.concatenate(parts),dtype='f4')
    meta=np.array([tables[f] for f in files])
    ids=np.argsort(meta[:,1],kind="stable")
    ms=meta[ids]
    starts=np.r_[0,np.flatnonzero(np.diff(ms[:,1]))+1]
    groups=np.column_stack((ms[starts,0],np.diff(np.r_[starts,len(ms)]),ms[starts,1],starts)).astype("i4")
    eye=viewport(opts["eye"])
    palette=[[.13,.55,.57,.66],[.85,.51,.19,.56],[.36,.54,.74,.57],[.53,.65,.73,.67],[.70,.34,.26,.63]]
    colors=np.asarray([palette[i%len(palette)] for i in scene.get("color_ids",list(range(len(files))))])
    # Camera stays fixed. Fit the rotation envelope or all translation keyframes.
    lo=np.full(3,np.inf)
    hi=-lo
    for j,f in enumerate(files):
        v=bounds[f]
        if moving:
            radius=np.max(np.linalg.norm(v[:,:2],axis=1))
            low=eye@mats[0,j,:,3]
            pad=radius*np.linalg.norm(eye[:,:2],axis=1)
            a,b=eye[:,2]*v[:,2].min(),eye[:,2]*v[:,2].max()
            ilo,ihi=low-pad+np.minimum(a,b),low+pad+np.maximum(a,b)
        else:
            rot=eye@mats[0,j,:,:3]
            v=v@rot.T
            off=mats[:,j,:,3]@eye.T
            ilo,ihi=v.min(0)+off.min(0),v.max(0)+off.max(0)
        lo=np.minimum(lo,ilo)
        hi=np.maximum(hi,ihi)
    center=(lo+hi)*.5
    scale=min(w*.878/(hi[0]-lo[0]),h*.686/(hi[1]-lo[1]))
    require(np.isfinite(scale) and scale>0 and scale*(hi[2]-lo[2])<500000,"Invalid camera fit")
    shift=np.array([w/2,h*.493,0])-scale*center
    ss=2 if w==1280 else 1
    source=(f"#define W {w}\n#define H {h}\n#define SS {ss}\n"+
            (Path(__file__).resolve().parent.parent/"assets/metal.hlsl").read_text("utf8"))
    rgba=np.empty((h,w,4),'u1')
    factor=w/1920
    sz=lambda x: round(x*factor)
    @lru_cache(None)
    def font(n,heavy):
        return ImageFont.truetype(str(Path(os.environ["SystemRoot"])/"Fonts"/
                                  ("msyhbd.ttc" if heavy else "msyh.ttc")),sz(n))
    dark="#143548"; muted="#496175";green="#047977";orange="#b36014"
    def caption(im,idx,progress,frame,active_total):
        draw=ImageDraw.Draw(im)
        def txt(x,y,s,n,fill=dark,bold=False,anchor="lm",space=1800):
            while n>15 and draw.textlength(s,font=font(n,bold))>sz(space):n-=1
            while len(s)>1 and draw.textlength(s,font=font(n,bold))>sz(space):
                s=s[:-2]+"…"
            draw.text((sz(x),sz(y)),s,fill=fill,font=font(n,bold),anchor=anchor)
        def bar(x,y,x1,y1,c):
            draw.rectangle(tuple(map(sz,(x,y,x1,y1))),fill=c)
        bar(0,0,1920,128,'#fbfcfd')
        bar(64,37,74,91,green)
        txt(97,63,opts["title"],42,dark,True,space=730)
        txt(1850,63,"中望 3D   /   "+("运动学回读" if moving else "装配位姿回读"),28,muted,False,"rm")
        bar(0,939,1920,1080,dark)
        bar(0,939,max(1,round(1920*frame/max(1,active_total-1))),946,'#32c1b2')
        if moving:
            # Superimpose two angle witnesses in gear-local coordinates (no model edits).
            if abs(eye[2,2])>.5:
                for item,f in enumerate(files):
                    verts=bounds[f]
                    radius=np.hypot(verts[:,0],verts[:,1])
                    mark_radius=.58*radius.max()+.42*radius.min()
                    side=verts[:,2].max() if eye[2,2]>0 else verts[:,2].min()
                    local=np.array([mark_radius*math.cos(.57),mark_radius*math.sin(.57),side,1.])
                    x,y,_=(scale*eye@(mats[idx,item]@local)+shift)
                    r=max(3,sz(10))
                    draw.ellipse((x-r,y-r,x+r,y+r),fill=dark,outline="white",width=max(2,sz(3)))
                txt(960,66,"●  转角标记",25,muted,False,"mm")
            r=scene["trace"][idx]
            for j,label in enumerate(("主动轮","从动轮")):
                x=[68,710][j]
                color=["#75ded1","#ffc07b"][j]
                role=["driver","driven"][j]
                txt(x,988,label+"   "+str(scene["teeth"][j])+" 齿",27,color,True)
                val=float(r[role+"_read_deg"])
                txt(x,1039,f"{scene['rpm'][role]:+.3f} r/min     {val:+.2f}°",30,"white",True,space=620)
            txt(1390,988,"播放速度",25,"#c6dbe6",False,"mm")
            speed=float(scene["trace"][-1]["time_s"])*fps/(active_total-1)
            txt(1390,1038,f"{speed:.3g} ×",27,"white",True,"mm")
            txt(1850,988,"物理时间   %.3f s"%float(r["time_s"]),27,"white",True,"rm")
            txt(1850,1039,"中心距   %.3f mm"%scene["center_mm"],26,"#c6dbe6",False,"rm")
        else:
            n=len(scene['labels'])
            if idx==0:phase,label="初始装配",f"共 {len(files)} 个零件实例"
            elif idx==n and progress>=1:phase,label="爆炸视图","各组已分开"
            elif idx==n*2 and progress>=1:phase,label="复装完成","已回到初始位置"
            elif idx<=n:phase,label=f"拆分   {idx:02} / {n:02}",scene["labels"][idx-1]
            else:phase,label=f"复装   {idx-n:02} / {n:02}",scene["labels"][2*n-idx]
            if orbiting:phase,label="转动视角","查看另一端"
            txt(70,1011,phase,36,"#76e4d9",True)
            txt(446,1011,label,34,"white",True,space=1080)
            txt(1850,1011,"轴测视图",25,"#c6dbe6",False,"rm")
        return im
    ff=require_tools()
    name="Motion" if moving else "Explode"
    output=run/(name+".mp4")
    poster=run/(name+".png")
    require(not output.exists() and not poster.exists(), "Use new video filenames")
    steps=round(opts["step_s"]*fps)
    views=cameras(scene,mats,bounds,w,h,eye,scale,shift)
    if moving:
        timeline=((j,1.,m,0,False) for j,m in enumerate(mats))
        total=len(mats)
    else:
        timeline=angles(mats,steps,fps,scene.get("flip_at",0),len(views))
        total=1+steps*(len(mats)-1)+fps+2*(len(views)-1)
    hold=round(.72*fps)
    poster_id=total//2
    before=None
    changed=False
    prior=None
    visibility={}
    renderer=GPU(w,h,ss,source.encode("ascii"),geometry)
    command=[ff,"-hide_banner","-nostdin","-v","error","-n","-f","rawvideo","-pix_fmt","rgb24",
             "-s",f"{w}x{h}","-framerate",str(fps),"-i","-","-an","-vf","scale=out_color_matrix=bt709,format=yuv420p",
             "-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709","-c:v","libx264",
             "-threads","4","-crf","16","-preset","veryfast","-movflags","+faststart",str(output)]
    try:
        with (run/"encode.log").open("wb") as log:
            with subprocess.Popen(command,stdin=subprocess.PIPE,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW) as enc:
                try:
                    for j,(idx,u,matrix,camera,orbiting) in enumerate(timeline):
                        eye,scale,shift=views[camera]
                        pos=scale*(eye@matrix[ids])
                        pos[:,:,3]+=shift
                        gpu_input=np.ascontiguousarray(np.column_stack([pos.reshape(-1,12),colors[ids]]),dtype="f4")
                        renderer.draw(gpu_input,groups,rgba)
                        sample=rgba[::6,::6,:3]
                        if not moving and idx and not orbiting:
                            if prior is not None:
                                score=float((np.max(np.abs(sample.astype(float)-prior),axis=2)>24).mean())
                                visibility[idx]=max(visibility.get(idx,0.),score)
                        if not moving and (idx==0 or u==1 or orbiting):
                            prior=sample.copy()
                        if j==0:
                            before=sample.copy()
                            require((before.mean(axis=2)<200).sum()>=100,"No visible model")
                        elif not changed:
                            changed=np.count_nonzero(np.max(np.abs(sample.astype(float)-before),axis=2)>15)>15
                        im=caption(Image.fromarray(rgba).convert("RGB"),idx,u,j,total)
                        if j==poster_id:im.save(poster)
                        buf=im.tobytes()
                        for _ in range(1+hold*(j==0 or j==total-1)):enc.stdin.write(buf)
                finally:
                    enc.stdin.close()
                require(enc.wait(timeout=180)==0,"Encoding failed; see encode.log")
    finally:
        renderer.release()
    require(changed and j+1==total,"Motion or frame count not confirmed")
    # Decode the entire file and count decoded frames, not just the encoder submissions.
    chk=subprocess.run([ff,"-hide_banner","-nostdin","-v","error","-xerror","-i",str(output),
                        "-progress","pipe:1","-f","null","-"],capture_output=True,check=True,
                        creationflags=subprocess.CREATE_NO_WINDOW,timeout=300)
    decoded=[int(x[6:]) for x in chk.stdout.splitlines() if x.startswith(b"frame=")]
    require(decoded and decoded[-1]==total+2*hold,"Decoded count mismatch")
    return dict(file=output.name,poster=poster.name,width=w,height=h,fps=fps,decoded=decoded[-1],
                seconds=decoded[-1]/fps,review_steps=[i for i,a in visibility.items() if a<.0003],
                sha256=digest(output),triangles=k//3,pose_count=len(mats),
                method="ZW3D mesh and pose readback / D3D11 / H.264",
                physical_seconds=float(scene["trace"][-1]["time_s"]) if moving else None)
