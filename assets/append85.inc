// Append to a staged standalone part. Transfer world coordinates, dimensions
// and the measured frame as numbers only. SDK IDs never cross the boundary.
#include "zwapi_brep_shape.h"
#include "zwapi_brep_edge.h"
#include "zwapi_math_point.h"
#include "zwapi_asm_comp.h"
#include "zwapi_cmd_direct_edit.h"
#include "zwapi_cmd_shape.h"
#include "zwapi_brep_face.h"
#include "zwapi_linkmanager.h"
#include "zwapi_file.h"
#include "zwapi_part_objs.h"
#include "zwapi_general_ent.h"
#include "zwapi_math_nurbscurve.h"
#include <stdlib.h>

namespace append85 {
#include "locate83.inc"
#include "select84_scan.inc"
using namespace direct;
using local83::stop;
constexpr double pi=3.141592653589793;
constexpr int limit=64;
enum Type { Hole=1, Boss, Pad, Pocket, Slot, Mouth, Straight, Ring, RoundEdge, CounterBore };
static double dot86(const svxVector& a,const svxVector& b){
    return a.x*b.x+a.y*b.y+a.z*b.z;
}
struct Op {
    int kind,axis,sign;
    svxPoint p;
    double length,width,depth,angle,chamfer;
    bool through;
    svxVector normal, u;
    double position() const {return axis<0 ? normal.x*p.x+normal.y*p.y+normal.z*p.z : coord(p,axis);}
    bool add() const {return kind==Boss||kind==Pad;}
    bool finish() const {return kind==Mouth||kind==Straight||kind==RoundEdge;}
    bool drill() const {return kind==Hole||kind==CounterBore;}
    // Positive angles always start on +Y/+Z/+X for the X/Y/Z support.
    svxPoint at(double x,double y) const {
        double a=angle*pi/180.;
        svxPoint q=p;
        local83::component(q,(axis+1)%3)+=x*cos(a)-y*sin(a);
        local83::component(q,(axis+2)%3)+=x*sin(a)+y*cos(a);
        return q;
    }
};
static Op ops[limit];
static int total=0;

static int targets(){
    char file[1024]={};
    snprintf(file,sizeof file,"%s\\targets85.bin",work);
    FILE* input=nullptr;
    for(int i=0;i<600&&!input;i++){
        input=fopen(file,"rb");
        if(!input)Sleep(50);
    }
    if(!input)return stop("append timed out");
    struct Close {FILE* f; ~Close(){fclose(f);}} close{input};
    char token[sizeof TOKEN]={};
    if(fread(token,1,sizeof token-1,input)!=sizeof token-1 || strcmp(token,TOKEN) ||
       fread(&total,sizeof total,1,input)!=1 || total<0 || total>limit)return stop("invalid append");
    for(int i=0;i<total;i++){
        double r[12];
        if(fread(r,sizeof r,1,input)!=1)return stop("truncated append");
        for(double x:r)if(!isfinite(x)||fabs(x)>1.e7)return stop("invalid dimension");
        if(r[0]!=(int)r[0]||r[0]<Hole||r[0]>CounterBore||r[1]!=(int)r[1]||
           r[1]<-1||r[1]>2||fabs(r[2])!=1||(r[11]!=0&&r[11]!=1))return stop("invalid append flags");
        Op& o=ops[i];
        o={(int)r[0],(int)r[1],(int)r[2],{r[3],r[4],r[5]},r[6],r[7],r[8],r[9],r[10],r[11]!=0,{},{}};
        if(o.axis==-1){
            double f[6]={};
            if(fread(f,sizeof f,1,input)!=1)return stop("missing support frame");
            for(double x:f)if(!isfinite(x)||fabs(x)>1.000001)return stop("invalid frame component");
            o.normal={f[0],f[1],f[2]};o.u={f[3],f[4],f[5]};
            if((o.kind!=Hole&&o.kind!=Boss)||o.sign!=1||o.through||o.chamfer||o.length||o.angle||
               fabs(dot86(o.normal,o.normal)-1.)>1.e-7||fabs(dot86(o.u,o.u)-1.)>1.e-7||
               fabs(dot86(o.normal,o.u))>1.e-7||(i&&dot86(ops[0].normal,o.normal)<1.-1.e-10))
                return stop("invalid oblique operation");
        }
        if(o.length<0||o.width<0||o.depth<0||o.chamfer<0||
           (o.kind!=Straight&&o.width<=2*tol)||
           (o.kind>=Pad&&o.kind!=Mouth&&o.length<=2*tol)||
           (o.kind==Slot&&o.length<=o.width+2*tol)||
           (o.kind==Ring&&(total!=1||o.width<=o.length+2*tol||o.chamfer||o.angle||o.through))||
           (o.kind==RoundEdge&&(o.chamfer||o.width*2.+tol>=o.length))||
           (o.kind==CounterBore&&(o.length<=o.width+2*tol||!o.through||o.chamfer||o.angle))||
           (o.finish()&&((o.kind!=RoundEdge&&o.chamfer<=tol)||o.depth!=0||o.through))||
           (!o.finish()&&(o.depth<=tol&&!(o.kind==Hole&&o.through)))||
           (o.add()&&o.through)||(o.kind>Hole&&o.kind<Mouth&&o.chamfer!=0)||
           (o.kind==Hole&&!o.through&&o.chamfer>=o.depth-tol))return stop("invalid append dimensions");
        // Each request is one homogeneous pattern on one support plane.
        const Op& a=ops[0];
        if(i&&(o.kind!=a.kind||o.axis!=a.axis||o.sign!=a.sign||fabs(o.position()-a.position())>tol||
               o.chamfer!=a.chamfer||o.through!=a.through||
               (o.kind==CounterBore&&o.length!=a.length)||
               ((o.drill()||o.kind==RoundEdge)&&(o.depth!=a.depth||o.width!=a.width))))return stop("mixed pattern");
        for(int j=0;j<i;j++){
            const auto& q=ops[j];
            double x=q.p.x-o.p.x,y=q.p.y-o.p.y,z=q.p.z-o.p.z;
            double sep=(o.kind==Hole||o.kind==Mouth||o.kind==Boss)?(o.width+q.width)*.5+o.chamfer+q.chamfer:0.;
            if(o.kind==CounterBore)sep=o.length;
            if(sqrt(x*x+y*y+z*z)<=sep+tol)return stop("overlapping pattern");
        }
    }
    return fgetc(input)==EOF&&!ferror(input)?0:stop("extra append bytes");
}

// Disc coverage proves clearance from every trim, including internal loops.
// Subdivide a long slot or rectangle only when its bounding disc is too large.
static bool fits(int face,const IDs& edges,const Op& o,double x,double y,double a,double b,int level=0){
    svxPoint p=o.at(x,y);svxVector normal={};
    if(!inside(face,p,normal)||coord({normal.x,normal.y,normal.z},o.axis)*o.sign<.999999)return false;
    bool slot=o.kind==Slot;
    double required=slot?a+b:sqrt(a*a+b*b);
    for(int i=0;i<edges.n;i++){
        svxPoint nearPoint={};double d=0;
        if(cvxPntEntDist(&p,edges.p[i],&nearPoint,&d)||!isfinite(d)||d<=tol)return false;
        if(d>required+tol)continue;
        if(level>=10||d<=(slot?b:fmin(a,b))+tol)return false;
        if(slot||a>=b)
            return fits(face,edges,o,x-a*.5,y,a*.5,b,level+1)&&fits(face,edges,o,x+a*.5,y,a*.5,b,level+1);
        return fits(face,edges,o,x,y-b*.5,a,b*.5,level+1)&&fits(face,edges,o,x,y+b*.5,a,b*.5,level+1);
    }
    return true;
}

static int inclinedSupport(int first,int end){
    IDs bodies,faces;
    CHECK(cvxPartInqShapes(NULL,NULL,&bodies.n,&bodies.p));
    if(bodies.n!=1)return stop("expected single solid");
    CHECK(cvxPartInqShapeFaces(bodies.p[0],&faces.n,&faces.p));
    const auto& o=ops[first];
    int face=0;
    for(int i=0;i<faces.n;i++){
        int id=faces.p[i];
        svxSrfPrim s={};
        CHECK(cvxPartInqFaceSrfPrim(id,&s));
        if(s.srfType==VX_SF_PRIM_NURB){cvxSurfaceFree(&s.srfData.srf);continue;}
        if(s.srfType!=VX_SF_PRIM_PLN)continue;
        const auto& f=s.srfData.pln.form;
        if(fabs(f.zx*o.normal.x+f.zy*o.normal.y+f.zz*o.normal.z)<.999999)continue;
        svxVector n={};
        if(!inside(id,o.p,n)||dot86(n,o.normal)<.999999)continue;
        if(face)return stop("ambiguous inclined support");
        face=id;
    }
    if(!face)return stop("point outside inclined support");
    for(int i=first;i<end;i++){
        svxVector n={};
        if(!inside(face,ops[i].p,n)||dot86(n,o.normal)<.999999)
            return stop("inclined pattern outside support");
        CHECK(local83::clearRim(face,ops[i].p,ops[i].width*.5));
        LOG("support85\t%d\t%d\n",i,face);
    }
    return 0;
}

// Cover the entire annular band by discs centred on the mid-radius.
// The farthest point in a sector is one of its two outer corners.
static bool clearSector(int face,const IDs& edges,const Op& o,double phi,double half,int level){
    double mid=(o.width+o.length)*.25,r=o.width*.5;
    svxPoint p=o.at(mid*cos(phi),mid*sin(phi));
    svxVector n={};
    if(!inside(face,p,n)||coord({n.x,n.y,n.z},o.axis)*o.sign<.999999)return false;
    double cover=sqrt((r-mid)*(r-mid)+2.*r*mid*(1.-cos(half)));
    for(int i=0;i<edges.n;i++){
        svxPoint q={};double d=0;
        if(cvxPntEntDist(&p,edges.p[i],&q,&d)||!isfinite(d)||d<=r-mid+tol)return false;
        if(d>cover+tol)continue;
        if(level>=8)return false;
        return clearSector(face,edges,o,phi-half*.5,half*.5,level+1)&&
               clearSector(face,edges,o,phi+half*.5,half*.5,level+1);
    }
    return true;
}

static int support(int first,int end){
    const Op& a=ops[first];
    if(a.axis<0)return inclinedSupport(first,end);
    const auto at=a.kind==Ring?a.at((a.width+a.length)*.25,0.):a.p;
    DirectOp drill={3,a.axis,0.,a.width,true,at.x,at.y,at.z};
    Pick pick;
    CHECK(locate(drill,false,pick));
    int face=pick.ids[0];
    IDs edges;CHECK(cvxPartInqFaceEdges(face,&edges.n,&edges.p));
    if(!edges.n)return stop("unbounded support");
    for(int i=first;i<end;i++){
        const Op& o=ops[i];
        if(o.kind==Ring){
            for(int j=0;j<16;j++)if(!clearSector(face,edges,o,j*pi/8.,pi/16.,0))
                return stop("annular groove crosses support trim");
        }else if(o.drill()||o.kind==Boss){
            svxVector n={};
            if(!inside(face,o.p,n)||coord({n.x,n.y,n.z},o.axis)*o.sign<.999999)
                return stop("point off trimmed face or normal changed");
            CHECK(local83::clearRim(face,o.p,o.kind==CounterBore?o.length*.5:o.width*.5+o.chamfer));
        }else if(!fits(face,edges,o,0,0,(o.length-(o.kind==Slot?o.width:0.))*.5,o.width*.5))
            return stop("profile crosses trimmed face");
        LOG("support85\t%d\t%d\n",i,face);
    }
    return 0;
}

static int holes(int& id){
    const Op& o=ops[0];
    svxPoint p[limit];
    for(int i=0;i<total;i++)p[i]=ops[i].p;
    svxHoleData h;
    CHECK(cvxPartHoleInit(VX_GENERAL_HOLE,o.kind==CounterBore?VX_HOLE_COUNTER_BORE:VX_HOLE_SIMPLE,&h));
    h.Points=p;h.Count=total;h.End=o.through?VX_THROUGH_ALL:VX_BLIND;
    h.Diameter1=o.width;h.TipAngle=180.;h.NoProjPntLoc=1;
    if(o.kind==CounterBore){
        h.Diameter2=o.length;
        h.Depth2=o.depth;
    }
    if(!o.through)h.Depth1=o.depth;
    if(o.chamfer>0)h.sCham={1,1,o.chamfer,45.};
    h.UseDirection=1;h.Direction=along(o.axis,-o.sign);
    if(o.axis<0)h.Direction={-o.normal.x,-o.normal.y,-o.normal.z};
    CHECK(cvxPartHole(&h,&id));
    return 0;
}

static int extrusion(const Op& o,int& id){
    // Capture history before creating the sketch. The extrude may absorb it.
    IDs prior;CHECK(cvxPartInqFtrList(&prior.n,&prior.p));
    // Rotate the in-plane long axis, then orient local +Z along the extrusion.
    // All supported profiles are symmetric about the long axis.
    svxMatrix f={};
    f.xt=o.p.x;f.yt=o.p.y;f.zt=o.p.z;
    if(o.axis<0){
        f.xx=o.u.x;f.xy=o.u.y;f.xz=o.u.z;
    }else{
        svxPoint t=o.at(1,0);
        f.xx=t.x-o.p.x;f.xy=t.y-o.p.y;f.xz=t.z-o.p.z;
    }
    svxVector z=o.axis<0 ? o.normal : along(o.axis,o.add()?o.sign:-o.sign);
    f.zx=z.x;f.zy=z.y;f.zz=z.z;
    f.yx=f.zy*f.xz-f.zz*f.xy;
    f.yy=f.zz*f.xx-f.zx*f.xz;
    f.yz=f.zx*f.xy-f.zy*f.xx;
    int sketch=0,curve=0;
    CHECK(cvxPartSkNew(&f,&sketch));
    double b=o.width*.5;
    if(o.kind==Boss||o.kind==Ring){
        svxPoint2 p={};
        CHECK(cvxSkCirRad(&p,b,&curve));
        if(o.kind==Ring)CHECK(cvxSkCirRad(&p,o.length*.5,&curve));
    }else{
        bool slot=o.kind==Slot;
        double a=o.length*.5-(slot?b:0.);
        svxPoint2 p[4]={{-a,-b},{a,-b},{a,b},{-a,b}};
        for(int i=0;i<4;i++){
            svxPoint2 mid={i==1?a+b:-a-b,0};
            if(slot&&(i&1)){CHECK(cvxSkArc3pt(p+i,p+(i+1)%4,&mid,&curve));}
            else CHECK(cvxSkLine2pt(p+i,p+(i+1)%4,&curve));
        }
    }
    CHECK(cvxSkActivate(0,0));
    svxExtrudeData ex={};CHECK(cvxPartExtrudeInit(&ex));
    ex.idProfile=sketch;ex.Combine=o.add()?VX_BOOL_ADD:VX_BOOL_REMOVE;
    ex.Start=0;ex.End=o.depth;
    // The output of cvxPartExtrude is a NEW SHAPE, often zero when the
    // Boolean modifies an existing solid. Read the feature from history.
    int shape=0;CHECK(cvxPartExtrude(&ex,&shape));
    IDs history;CHECK(cvxPartInqFtrList(&history.n,&history.p));
    if(history.n<=prior.n||!history.p)return stop("extrusion history did not grow");
    id=history.p[history.n-1];
    for(int i=0;i<prior.n;i++)
        if(prior.p[i]==id)return stop("extrusion history did not append a new feature");
    if(id<=0||id==sketch)return stop("missing extrusion feature in history");
    vxName kind={};CHECK(cvxPartInqFtrTemplate(id,kind));
    LOG("extrude85\t%d\t%d\t%d\t%d\t%d\t%s\n",shape,sketch,prior.n,history.n,id,kind);
    return 0;
}

static bool same(svxPoint a,svxPoint b){
    return fabs(a.x-b.x)<=tol&&fabs(a.y-b.y)<=tol&&fabs(a.z-b.z)<=tol;
}
static bool endpoints(const Op& o,const svxCurve& line){
    svxPoint a=o.at(-o.length*.5,0),b=o.at(o.length*.5,0);
    return (same(a,line.P1)&&same(b,line.P2))||(same(b,line.P1)&&same(a,line.P2));
}

// Require the original face normal, not just a coincident supporting plane.
// Straight chamfers are limited to mutually perpendicular planar neighbours.
static bool sidePair(const IDs& adj,const Op& o,int& face){
    bool neighbour=false;face=0;
    if(adj.n!=2)return false;
    for(int i=0;i<2;i++){
        int id=adj.p[i];
        svxSrfPrim s={};
        if(cvxPartInqFaceSrfPrim(id,&s))return false;
        if(s.srfType==VX_SF_PRIM_NURB){cvxSurfaceFree(&s.srfData.srf);return false;}
        if(s.srfType==VX_SF_PRIM_PLN){
            svxLimit u={},v={};svxPoint p={};svxVector n={};
            if(cvxFaceParam(id,&u,&v)||cvxFaceEval(id,(u.min+u.max)*.5,(v.min+v.max)*.5,&p,&n))return false;
            double projected=coord({n.x,n.y,n.z},o.axis);
            if(projected*o.sign>.999999&&fabs(coord(p,o.axis)-o.position())<=tol)face=id;
            if((o.kind==Straight||o.kind==RoundEdge)&&fabs(projected)<1.e-8)neighbour=true;
        }else if(o.kind==Mouth&&s.srfType==VX_SF_PRIM_CYL){
            neighbour=wallSide(id,o.p,o.axis,o.width*.5)==1;
        }
    }
    return face&&neighbour;
}

static int chamfers(int& id){
    IDs shape,edges;CHECK(local83::single(shape));
    CHECK(cvxPartInqShapeEdges(shape.p[0],&edges.n,&edges.p));
    const bool round=ops[0].kind==Mouth;
    double lengths[limit]={};int hits[limit]={};
    int selected[2*limit]={},n=0,supportFace=0;
    for(int j=0;j<edges.n;j++){
        int edge=edges.p[j],which=-1;
        IDs adj;
        if(cvxPartInqEdgeFaces(edge,&adj.n,&adj.p)||adj.n!=2)continue;
        if(round){
            int axis=-1;double d=0;svxPoint p={};
            if(!geometry84::rim(adj,p,axis,d)||axis!=ops[0].axis)continue;
            for(int i=0;i<total;i++)
                if(same(ops[i].p,p)&&fabs(ops[i].width-d)<=tol)which=i;
        }else{
            svxCurve c={};
            if(cvxPartInqCurve(edge,0,&c))continue;
            if(c.Type==VX_CRV_LINE)
                for(int i=0;i<total;i++)if(endpoints(ops[i],c))which=i;
            cvxCurveFree(&c);
        }
        if(which<0)continue;
        int face=0;
        if(!sidePair(adj,ops[which],face))return stop("unexpected chamfer neighbours");
        if(supportFace&&supportFace!=face)return stop("chamfers span multiple faces");
        supportFace=face;
        if(++hits[which]>(round?2:1)||n>=2*limit)return stop("ambiguous chamfer edge");
        double length=0;CHECK(cvxCrvLen(edge,&length));
        if(!isfinite(length)||length<=tol)return stop("invalid edge length");
        lengths[which]+=length;
        selected[n++]=edge;
        LOG("edge85\t%d\t%d\t%d\t%.15g\n",which,face,edge,length);
    }
    for(int i=0;i<total;i++){
        double expected=round?pi*ops[i].width:ops[i].length;
        if(!hits[i]||fabs(lengths[i]-expected)>fmax(.001,expected*1.e-5))
            return stop("missing or incomplete chamfer edge");
    }
    const bool fillet=ops[0].kind==RoundEdge;
    svxChamFlltData spec={};
    if(fillet)CHECK(cvxPartFilletAllInit(&spec));
    else CHECK(cvxPartChamferAllInit(&spec));
    spec.type=VX_CHAMFLLT_SYMMETRIC;
    spec.nEdges=n;spec.idEdge=selected;spec.setback1=fillet?ops[0].width:ops[0].chamfer;
    if(fillet)CHECK(cvxPartFilletAll(&spec,&id));
    else CHECK(cvxPartChamferAll(&spec,&id));
    return 0;
}

static int measure(double& volume){
    IDs shape;CHECK(local83::single(shape));
    svxMassProp mass={};CHECK(cvxPartInqShapeMass(shape.p[0],0.,&mass));
    volume=mass.Volume;
    return isfinite(volume)&&volume>0.?0:stop("invalid solid volume");
}

static int run(){
    if(stepMaterial){CHECK(local83::importPart());}
    CHECK(openLocalPart("trial",partLeaf));
    CHECK(inspectEdit("before"));
    double volume=0;CHECK(measure(volume));CHECK(scan84("before"));
    LOG("ready85\t%s\n",SESSION);
    CHECK(targets());
    if(!total)return clearOwn();

    for(int first=0;first<total;){
        const auto& o=ops[first];
        int id=0,end=(o.drill()||o.finish())?total:first+1;
        if(o.finish()){CHECK(chamfers(id));}
        else{
            CHECK(support(first,end));
            if(o.drill()){CHECK(holes(id));}
            else CHECK(extrusion(o,id));
        }
        if(id<=0)return stop("missing feature");
        double next=0;CHECK(measure(next));
        if((o.add()?next-volume:volume-next)<=1.e-8)return stop("unexpected volume change");
        LOG("volume85\t%d\t%.15g\t%.15g\n",first,volume,next);
        for(int i=first;i<end;i++)LOG("append85\t%d\t%d\n",i,id);
        volume=next;
        first=end;
    }
    CHECK(cvxFileSave(0));CHECK(clearOwn());CHECK(openLocalPart("trial",partLeaf));
    CHECK(inspectEdit("after"));
    double saved=0;CHECK(measure(saved));
    if(fabs(saved-volume)>fmax(1.e-5,volume*1.e-7))return stop("volume changed on reopen");
    CHECK(scan84("after"));
    if(stepLeaf){
        vxLongPath path={};
        int n=snprintf(path,sizeof path,"%s\\trial\\%s",work,stepLeaf);
        if(n<0||n>=(int)sizeof path||GetFileAttributesA(path)!=INVALID_FILE_ATTRIBUTES)return 1;
        svxSTEPData step={};CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&step));
        step.OutPut=0;step.ExcludeGeom=VX_EXCLUDE_CURVE;
        CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,path,&step));
    }
    return clearOwn();
}
}
static int task(){return append85::run();}
