"""Windowless D3D11 rendering, using native ctypes bindings for Windows 10/11."""
import ctypes as c
from pathlib import Path
P=c.c_void_p
I=c.c_uint
F=c.c_float
ptr=c.byref
def arg(z):
    if isinstance(z,int):return I
    if isinstance(z,F):return F
    return P
def method(obj,index,result,*args):
    v=c.cast(obj,c.POINTER(c.POINTER(P)))[0][index]
    return c.WINFUNCTYPE(result,P,*map(arg,args))(v)(obj,*args)
def checked(v):
    if v<0:raise RuntimeError(hex(v&0xffffffff))
    return v
def desc(*a):return (I*len(a))(*a)
class Layout(c.Structure):
    _fields_=[('name',c.c_char_p),('index',I),('format',I),('slot',I),('offset',I),('class_',I),('step',I)]
class GPU:
    def __init__(self,w,h,ss,source,v):
        self.keep=[]
        self.w=w;self.h=h;self.ss=ss
        d=P();C=P();self.C=C
        for driver in (1,5):  # hardware, then the system WARP device
            rc=c.windll.d3d11.D3D11CreateDevice(None,driver,None,0,desc(0xb000),1,7,ptr(d),None,ptr(C))
            if rc>=0:break
        checked(rc)
        self.keep.extend([d,C])
        def create(index,*a):
            x=P()
            checked(method(d,index,c.c_int,*a,ptr(x)))
            self.keep.append(x)
            return x
        def shader(entry,kind=15):
            code=P();err=P()
            res=c.windll.d3dcompiler_47.D3DCompile(source,len(source),None,None,None,entry,b'vs_5_0' if kind==12 else b'ps_5_0',0x8000,0,ptr(code),ptr(err))
            if err:print(c.string_at(method(err,3,P)).decode(),flush=True)
            checked(res)
            p=P(method(code,3,P));n=method(code,4,c.c_size_t)
            if entry==b'vertex':
                l=(Layout*6)(Layout(b'POSITION',0,6,0,0,0,0),Layout(b'NORMAL',0,6,0,12,0,0),*[Layout(b'MAT',k,2,1,k*16,1,1) for k in range(3)],Layout(b'COLOR',0,2,1,48,1,1))
                self.layout=create(11,l,6,p,n)
            s=create(kind,p,n,None)
            method(code,2,I)
            return s
        self.vs=shader(b'vertex',12);self.quad=shader(b'quad',12);self.ps=shader(b'surface');self.shade=shader(b'shade')
        def tex(mult,fmt,bind,usage=0,cpu=0):
            return create(5,desc(w*mult,h*mult,1,1,fmt,1,0,usage,bind,cpu,0),None)
        geo=tex(ss,2,40);material=tex(ss,28,40)
        self.rt=(P*2)(create(9,geo,None),create(9,material,None))
        self.srv=(P*2)(create(7,geo,None),create(7,material,None))
        self.ds=create(10,tex(ss,40,64),None)
        self.pixels=tex(1,28,32);self.out=create(9,self.pixels,None)
        self.stage=tex(1,28,0,3,0x20000)
        self.rs=create(22,desc(3,1,0,0,0,0,1,0,0,0))
        self.vb=create(3,desc(v.nbytes,1,1,0,0,0),(P*2)(v.ctypes.data,None))
        self.ib=create(3,desc(65536,2,1,65536,0,0),None)
        method(C,18,None,0,2,(P*2)(self.vb,self.ib),desc(24,64),desc(0,0))
        method(C,17,None,self.layout);method(C,24,None,4);method(C,43,None,self.rs)
    def draw(self,instances,groups,out):
        if instances.shape[1]!=16 or instances.nbytes>65536 or instances.dtype.name!='float32' or not instances.flags.c_contiguous:
            raise ValueError("Expected 1..1024 packed transforms")
        if out.shape!=(self.h,self.w,4) or out.dtype.name!="uint8" or not out.flags.c_contiguous:
            raise ValueError("Expected a packed RGBA image")
        C=self.C
        m=(P*2)()
        checked(method(C,14,c.c_int,self.ib,0,4,0,m))
        c.memmove(m[0],instances.ctypes.data,instances.nbytes)
        method(C,15,None,self.ib,0)
        def vp(t):method(C,44,None,1,(F*6)(0,0,self.w*t,self.h*t,0,1))
        method(C,33,None,2,self.rt,self.ds)
        method(C,50,None,P(self.rt[0]),(F*4)(0,0,0,-999999))
        method(C,53,None,self.ds,1,F(1),0)
        vp(self.ss)
        method(C,11,None,self.vs,None,0);method(C,9,None,self.ps,None,0)
        for a in groups.tolist():method(C,21,None,*a)
        method(C,33,None,1,ptr(self.out),None);vp(1)
        method(C,11,None,self.quad,None,0);method(C,9,None,self.shade,None,0)
        method(C,8,None,0,2,self.srv)
        method(C,13,None,3,0)
        method(C,8,None,0,2,(P*2)())
        method(C,47,None,self.stage,self.pixels)
        checked(method(C,14,c.c_int,self.stage,0,1,0,m))
        pitch=m[1]&0xffffffff
        if pitch==self.w*4:c.memmove(out.ctypes.data,m[0],out.nbytes)
        else:
            dst=out.ctypes.data
            for y in range(self.h):c.memmove(dst+y*self.w*4,m[0]+y*pitch,self.w*4)
        method(C,15,None,self.stage,0)
        return 0
    def release(self):
        for v in reversed(self.keep):method(v,2,I)
        self.keep=[]
