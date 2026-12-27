// Reuse V8.3's standalone import, link and solid guards, wall normal test,
// direct edits and coaxial end chamfers. Keep its job entry point private.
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

namespace selection84 {
#include "locate83.inc"
#include "select84_scan.inc"

using namespace direct;
using local83::stop;
struct Goal {
    DirectOp op;
    double lo,hi;
    int parts,sign,bevel,offset;
};
static Goal goals[128];
static int total=0;

// Only numeric geometry in a single bounded reply in this private job.
// No SDK IDs, paths, source code or command strings from the client.
static int targets(){
    char file[1024]={};
    snprintf(file,sizeof file,"%s\\targets84.bin",work);
    FILE* input=nullptr;
    for(int i=0;i<600&&!input;i++){
        input=fopen(file,"rb");
        if(!input)Sleep(50);
    }
    if(!input)return stop("selection timed out");
    struct Close {FILE* f; ~Close(){fclose(f);}} close{input};
    char token[sizeof TOKEN]={};
    if(fread(token,1,sizeof token-1,input)!=sizeof token-1 || strcmp(token,TOKEN) ||
       fread(&total,sizeof total,1,input)!=1 || total<0 || total>128)return stop("invalid selection");
    for(int i=0;i<total;i++){
        double r[13];
        if(fread(r,sizeof r,1,input)!=1)return stop("truncated selection");
        for(double x:r)if(!isfinite(x)||fabs(x)>1.e7)return 1;
        for(int j=0;j<13;j++)if((j<3||j>9)&&r[j]!=(int)r[j])return 1;
        Goal& g=goals[i];auto& o=g.op;
        o={(int)r[0],(int)r[1],r[3],r[4],r[0]==2,r[5],r[6],r[7],(int)r[2]};
        g.lo=r[8];g.hi=r[9];g.parts=(int)r[10];g.sign=(int)r[11];g.bevel=(int)r[12];
        if(o.axis<0||o.axis>2||fabs(o.to-o.from)<=2*tol||fabs(o.to)>1.e6)return 1;
        if(o.kind==1){
            if(o.side||abs(g.sign)!=1||g.parts!=1||g.bevel<0||g.bevel>1)return 1;
        }else if(o.kind==2){
            g.offset=g.bevel;g.bevel=0;
            if(g.offset && (g.offset!=1 || o.side!=1))return 1;
            if(o.side<1||o.side>2||g.sign||g.parts<1||g.parts>2||g.bevel||
               o.from<=2*tol||o.to<=2*tol||g.hi-g.lo<=tol)return 1;
        }else return 1;
    }
    return fgetc(input)==EOF && !ferror(input)?0:1;
}

static bool together(const Goal& a,const Goal& b){
    return a.op.kind==2 && b.op.kind==2 && a.op.side==b.op.side &&
        a.parts==b.parts && a.offset==b.offset && a.op.axis==b.op.axis &&
        fabs(a.op.from-b.op.from)<1.e-5 && fabs(a.op.to-b.op.to)<1.e-5;
}
// Walk fresh geometry once per group, including when adjacent operations
// have renumbered faces. Distinct axial spans on the same line stay distinct.
static int change(int first,int end){
    const auto& g=goals[first];
    const auto& op=g.op;
    const int k=op.axis;
    IDs shapes,faces;
    CHECK(local83::single(shapes));
    CHECK(cvxPartInqShapeFaces(shapes.p[0],&faces.n,&faces.p));
    Pick hit;int found[64]={};
    for(int j=0;j<faces.n;j++){
        int id=faces.p[j];
        svxSrfPrim s={};CHECK(cvxPartInqFaceSrfPrim(id,&s));
        if(s.srfType==VX_SF_PRIM_NURB){cvxSurfaceFree(&s.srfData.srf);continue;}
        int which=-1;
        if(op.kind==1){
            if(s.srfType!=VX_SF_PRIM_PLN)continue;
            const auto& f=s.srfData.pln.form;
            if(local83::direction(f)!=k || fabs(coord({f.xt,f.yt,f.zt},k)-op.from)>tol)continue;
            svxBndBox b={};CHECK(cvxPartInqFaceBox(id,&b));
            if(!sameLine(geometry84::mid(b),{op.x,op.y,op.z},k))continue;
            svxLimit u={},v={};svxVector normal={};svxPoint sample={};
            CHECK(cvxFaceParam(id,&u,&v));
            CHECK(cvxFaceEval(id,(u.min+u.max)*.5,(v.min+v.max)*.5,&sample,&normal));
            if(coord({normal.x,normal.y,normal.z},k)*g.sign<.999999)continue;
            which=first;hit.value=coord(sample,k);
        }else{
            if(s.srfType!=VX_SF_PRIM_CYL)continue;
            const auto& f=s.srfData.cyl.form;
            double d=s.srfData.cyl.radius*2;
            if(local83::direction(f)!=k||fabs(d-op.from)>tol)continue;
            svxPoint origin={f.xt,f.yt,f.zt};
            for(int i=first;i<end;i++){
                const Goal& v=goals[i];
                if(!sameLine(origin,{v.op.x,v.op.y,v.op.z},k))continue;
                svxBndBox b={};CHECK(cvxPartInqFaceBox(id,&b));
                const auto& span=local83::extent(b,k);
                if(fabs(span.min-v.lo)>.001||fabs(span.max-v.hi)>.001)continue;
                if(wallSide(id,origin,k,d*.5)!=op.side)continue;
                if(which!=-1)return stop("overlapping targets");
                which=i;hit.value=d;
            }
        }
        if(which<0)continue;
        if(hit.n>=64||++found[which-first]>g.parts)return stop("ambiguous selection");
        hit.ids[hit.n++]=id;
        LOG("picked84\t%d\t%d\t%.15g\n",which,id,hit.value);
    }
    for(int i=first;i<end;i++)
        if(found[i-first]!=g.parts)return stop("target changed or missing");
    if(g.bevel){CHECK(local83::chamfers(hit,op));}
    if(end-first==1 && !g.offset)return apply(op,hit);
    int feature=0;
    if(g.parts==2 || g.offset){
        svxDEOffset a;CHECK(cvxPartDEOffsetInit(&a));
        a.numEnt=hit.n;a.idEnts=hit.ids;
        a.dist=(op.to-op.from)*.5*(op.side==1?-1.:1.);
        a.side=VX_DE_SIDE_FACE_NO_CREATE;
        CHECK(cvxPartDEOffset(&a,&feature));
    }else{
        svxDERad a;CHECK(cvxPartDERadInit(&a));
        a.numEnt=hit.n;a.idEnts=hit.ids;a.R=op.to*.5;
        CHECK(cvxPartDERad(&a,&feature));
    }
    LOG("direct_feature\t%d\t%d\n",op.kind,feature);
    return 0;
}
static int run(){
    if(stepMaterial){CHECK(local83::importPart());}
    CHECK(openLocalPart("trial",partLeaf));
    IDs initial;CHECK(local83::single(initial));
    CHECK(inspectEdit("before"));CHECK(scan84("before"));
    if(!edit84)return clearOwn();
    LOG("ready84\t%s\n",SESSION);
    CHECK(targets());
    if(!total)return clearOwn();
    for(int first=0;first<total;){
        int end=first+1;
        while(end<total && (end-first+1)*goals[first].parts<=64 &&
              together(goals[first],goals[end]))++end;
        CHECK(change(first,end));
        first=end;
    }
    CHECK(cvxFileSave(0));CHECK(clearOwn());CHECK(openLocalPart("trial",partLeaf));
    CHECK(inspectEdit("after"));IDs finalShapes;CHECK(local83::single(finalShapes));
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
static int task(){return selection84::run();}
