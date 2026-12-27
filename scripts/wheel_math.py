"""Analytic construction from normal-system dimensions; A at z=0."""
from cmath import phase, rect
from math import acos, atan, cos, degrees, hypot, pi, radians, remainder, sin, sqrt, tan
import re
from assembly import require


def solve(p, root_radius, point_angle):
    m,z,b=p['mn'],p['teeth'],p['width']
    a,beta=map(radians,(p['alpha'],p['beta']))
    k=p['span_count']
    require(0<a<pi/2 and 0<beta<pi/2 and m>0 and z==int(z) and 8<=z<=300 and
            k==int(k) and 1<k<z and p['hand'] in ('左旋','右旋'),"法向制齿轮参数无效")
    at=atan(tan(a)/cos(beta))
    inv=lambda t:tan(t)-t
    d=m*z/cos(beta)
    lead=pi*d/tan(beta)
    db=d*cos(at)
    df=d-2*m*(p['ha']+p['clearance']-p['shift'])
    da=d+2*m*(p['ha']+p['shift'])
    for key,val in dict(pitch=d,pitch_ref=d,lead=lead,base=db,root=df,outside=da).items():
        require(abs(p[key]-val)<.0001,f"齿轮关系冲突 {key} 推导 {val:.6f}，图标 {p[key]}")
    mid=sum(p['span_range'])/2
    delta=mid/(m*z*cos(a))-(k-1)*pi/z-inv(at)
    sn=m*z*delta
    require(min(p['sn_range'])<=sn<=max(p['sn_range']),"公法线中值与法向齿厚范围冲突")
    rate=(1 if p['hand']=='右旋' else -1)*360/lead
    angle=p['phase']
    pin=angle+p['offset']
    n=p['tap_count']
    require(int(n)==n==p['pin_count'] and 3<=n<=128,"仅支持两组同圈、同数量均布孔")
    disk=p['pcd']
    major=p['tap_d']
    pin_open=p['pin_d']+2*p['pin_c']
    largest=max(major,pin_open)
    require(0<p['minor']<major and 0<p['thread_pitch'] and 0<p['pin_c']<p['pin_depth']<b and
            0<p['thread_depth']<p['drill'] and p['pin_d']>0,"孔径、倒角或盲孔深度无效")
    require(0<p['land_c']<p['land']<b and 0<p['register']<p['through'] and
            max(p['through'],p['register']+2*p['land_c'])+largest<disk<df-largest,
            "止口或孔圈与内外轮廓冲突")
    require(disk*sin(pi/n)>largest and disk*sin(radians(abs(remainder(pin-angle,360/n))/2))>
            (major+pin_open)/2,"邻孔或孔口相交")
    require(0<point_angle<180,"钻尖夹角无效")
    bottom=p['drill']+p['minor']/2/tan(radians(point_angle/2))
    require(bottom<b,'钻尖穿过背面')
    rb,rf,ra=db/2,df/2,da/2
    f=root_radius
    require(0<f<m and rb<rf<ra,'仅支持齿根在基圆外的非根切轮，圆角须小于模数')
    flank=lambda r:delta+inv(at)-inv(acos(rb/r))
    rt=hypot(rb,sqrt((rf+f)**2-rb**2)-f)
    center=rect(rt,flank(rt))+rect(f,flank(rt)+pi/2-acos(rb/rt))
    require(rf<rt<ra and 0<flank(ra+.5)<flank(rt)<phase(center)<pi/z and
            abs(abs(center)-f-rf)<1e-6,'齿顶变尖或齿根过渡相交，请核对圆角')
    return dict(pitch=d,base=db,root=df,outside=da,lead=lead,alpha_t_deg=degrees(at),
                span=mid,sn=sn,half_rad=delta,contact_r=rt,twist_deg_mm=rate,
                face_deg=angle+rate*b/2,back_deg=angle-rate*b/2,mid_deg=angle,
                seat_length=p['land']-p['land_c'],relief_length=b-p['land'],
                step_deg=360/n,pcd_radius=disk/2,pin_deg=pin,bottom_depth=bottom)


def header(name,p,r,f):
    from native import literal
    require(re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9_-]{1,32}",name) and
            re.fullmatch(r"[a-zA-Z0-9_-]{1,28}",p["material"]),"名称或材料格式不支持")
    lines=['#define THREAD_SURFACES',f'static const char *partName={literal(name)}, *metal={literal(p["material"])};']
    def number(x):return str(float(x))
    def point(a):return '{'+','.join(map(number,a))+'}'
    def points(key,a):
        lines.append('static svxPoint '+key+'[]={'+','.join(map(point,a))+'};')
    b=p['width']
    rb,rf,ra=r['base']/2,r['root']/2,r['outside']/2
    bore,seat,c,l=p['through']/2,p['register']/2,p['land_c'],p['land']
    contour=[(bore,-b),(ra,-b),(ra,0),(seat+c,0),(seat,-c),(seat,-l),(bore,-l)]
    points('blank',[(x,0,z) for x,z in contour])
    pilot=p['minor']/2
    low,end=-b-.2,.2
    theta=radians(p['phase']+r['twist_deg_mm']*(low+b/2))
    psi=theta+pi/p['teeth']
    at=radians(r['alpha_t_deg'])
    def pt(t):return (t.real,t.imag,low)
    def opposite(t):return t.conjugate()*rect(1,2*psi)
    rt,cap=r['contact_r'],ra+.5
    def side(rad):
        alpha=acos(rb/rad)
        return rect(rad,theta+r['half_rad']+tan(at)-at-tan(alpha)+alpha)
    n=49
    curve=[side(rt+(cap-rt)*j/(n-1)) for j in range(n)]
    points("lower",map(pt,curve))
    points("upper",(pt(opposite(t)) for t in reversed(curve)))
    hit=curve[0]
    center=hit+rect(f,phase(hit)+pi/2-acos(rb/rt))
    root=center*rf/(rf+f)
    join=center+rect(f,phase(hit+root-2*center))
    for key,t in dict(tipVia=rect(cap,psi),floorVia=rect(rf,psi),rootLow=root,rootHigh=opposite(root),
                      joinLow=join,joinHigh=opposite(join)).items():
        lines.append('static svxPoint '+key+'='+point(pt(t))+';')
    for key,x in dict(flankSamples=n,tapN=p['tap_count'],pinN=p['pin_count'],zCount=p['teeth']).items():
        lines.append(f'static const int {key}={int(x)};')
    for key,x in dict(holePitch=p['pcd'],
                      pitchDia=r['pitch'],pathEnd=end,pathTurn=r['twist_deg_mm']*(end-low),
                      phaseAngle=p['phase'],minorDia=p['minor'],majorDia=p['tap_d'],
                      tapPitch=p['thread_pitch'],threadReach=p['thread_depth'],drillDepth=p['drill'],
                      drillAngle=2*degrees(atan(pilot/(r['bottom_depth']-p['drill']))),pinAngle=r['pin_deg'],
                      pinDia=p['pin_d'],pinDepth=p['pin_depth'],pinChamfer=p['pin_c']).items():
        lines.append(f'static const double {key}={number(x)};')
    return '\n'.join(lines)+'\n'
