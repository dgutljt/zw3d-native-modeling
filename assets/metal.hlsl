// Screen-space ambient occlusion and brushed-metal studio lighting
struct V {float4 clip:SV_POSITION;float4 nz:TEXCOORD0;float4 color:COLOR;};
struct Pixel {float4 nz:SV_TARGET0;float4 color:SV_TARGET1;};
V vertex(float3 p:POSITION,float3 n:NORMAL,float4 a:MAT0,float4 b:MAT1,float4 c:MAT2,float4 color:COLOR){
    V v;
    float4 q=float4(p,1);
    float3 s=float3(dot(a,q),dot(b,q),dot(c,q));
    v.clip=float4(s.x*2/W-1,1-s.y*2/H,0.5-s.z/524288.,1.);
    v.nz=float4(mul(float3x3(a.xyz,b.xyz,c.xyz),n),s.z*SS);
    v.color=color;
    return v;
}
Pixel surface(V v){
    Pixel p;
    p.nz=float4(normalize(v.nz.xyz)*(v.nz.z<0?-1:1),v.nz.w);
    p.color=v.color;
    return p;
}
float4 quad(uint i:SV_VertexID):SV_POSITION{
    return float4((i==1)?3:-1,(i==2)?3:-1,0,1);
}
Texture2D<float4> geo:register(t0);
Texture2D<float4> palette:register(t1);
float sq(float v){return v*v;}
float lobe(float v){return 1/sq(1+v*v);}
float4 lookup(int2 p){return geo.Load(int3(clamp(p,int2(0,0),int2(W*SS-1,H*SS-1)),0));}
float3 paint(int2 p){
    float4 nz=lookup(p);
    float2 xy=float2(p)/float2(W*SS,H*SS);
    if(nz.w < -500000){
        float q=saturate(dot(xy-.5,xy-.5)*1.6+xy.y*.37);
        float3 paper=lerp(float3(.994,.997,1.),float3(.883,.916,.946),q);
        return paper;
    }
    float3 n=nz.xyz;
    float4 m=palette.Load(int3(p,0));
    float edge=0,occ=0,shadow=0;
    [unroll] for(int i=0;i<4;i++){
        int2 o=int2((i<2?1:-1)*(i%2), (i<2?1:-1)*(1-i%2));
        float4 neighbor=lookup(p+o);
        edge=max(edge,(abs(neighbor.w-nz.w)>4)?.63:((dot(n,neighbor.xyz)<.76)?.37:0));
    }
    [unroll] for(int k=0;k<32;k++){
        float a=k*2.399963;
        float r=SS*1.0*exp2(k*.182);
        float2 d=round(r*float2(cos(a),sin(a)));
        float z=lookup(p+int2(d)).w-nz.w;
        float3 vec=float3(d,z);
        occ+=saturate(dot(n,normalize(vec))-.048)/(1+sq(z/(r*3.1)));
    }
    float3 key=normalize(float3(-.47,-.72,.72));
    [unroll] for(int j=1;j<=12;j++){
        float r=SS*(j*j*.38+1);
        float depth=lookup(p+int2(round(r*key.xy))).w-nz.w;
        shadow+=saturate((depth-r*key.z-1.2)/3)/(1+abs(depth)*.007);
    }
    shadow=saturate(shadow*.175);
    float ao=saturate(occ*(2.9/32));
    float kdot=saturate(dot(n,key));
    float3 refl=2*n.z*n-float3(0,0,1);
    float rx=refl.x,ry=refl.y;
    float bands=.42*lobe((ry-.61)*5)+.73*lobe((ry+.56)*4.2)+.38*lobe((rx-.72)*5)
                   -.36*lobe((ry-.31)*7)-.24*lobe((ry+.84)*5)+.27*lobe((rx+.52)*7);
    float spec=.48*lobe((1-saturate(dot(n,normalize(key+float3(0,0,1)))))*(18+26*m.a))*(1-.87*shadow);
    float off=(spec*(.43+.57*m.a)+m.a*bands*.54+.16*sq(1-n.z));
    float intensity=.59+.54*kdot*(1-.75*shadow)+.11*n.x-.13*n.y+.055*n.z+.06*(.5-xy.y);
    float3 c=(1-.69*ao)*(1-.56*edge)*(m.rgb*intensity+off);
    float3 spill=max(c-.87,0);
    return min(c,.87)+.13*spill/(.13+spill);
}
float4 shade(float4 f:SV_POSITION):SV_TARGET{
    int2 p=int2(f.xy)*SS;
    float3 c=0;
    [unroll]for(int y=0;y<SS;y++)[unroll]for(int x=0;x<SS;x++)c+=paint(p+int2(x,y));
    return float4(c/(SS*SS),1);
}
