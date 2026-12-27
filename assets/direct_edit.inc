// Work exclusively on one staged, unlinked trial part. Resolve fresh face IDs
// after every command. Values are plane coordinates or diameters in mm.
#include "zwapi_cmd_direct_edit.h"
#include "zwapi_cmd_shape.h"
#include "zwapi_brep_face.h"
struct DirectOp {
    int kind,axis; // 1: move plane, 2: resize cylinder, 3: drill through. X/Y/Z = 0/1/2.
    double from,to;
    bool at; // plane interior point or point on the cylinder axis
    double x,y,z;
    int side=0; // kind 2 only: 0 either, 1 bore, 2 outside
};
#define QUICK_BATCH
#include "edit.inc"

namespace direct {
static constexpr double tol=1.e-4;
static constexpr int count=sizeof(directOps)/sizeof(directOps[0]);
struct IDs {
    int n=0,*p=nullptr;
    ~IDs(){if(p)ZwMemoryFree((void**)&p);}
};
struct Pick {
    int ids[64]={},n=0;
    double value=0,lo=0,hi=0;
    svxPoint center={};
    svxVector normal={};
};
static double coord(svxPoint p,int k){
    return k==0?p.x:k==1?p.y:p.z;
}
static svxVector along(int k,double magnitude){
    return {k==0?magnitude:0.,k==1?magnitude:0.,k==2?magnitude:0.};
}
static bool sameLine(svxPoint a,svxPoint b,int axis){
    for(int k=0;k<3;++k)
        if(k!=axis && !(fabs(coord(a,k)-coord(b,k))<=tol))return false;
    return true;
}
// The sign of the outward normal projected onto the radial vector is
// invariant on a cylindrical support, including split or trimmed portions.
static int wallSide(int id,const svxPoint& origin,int axis,double radius){
    svxLimit u={},v={};
    svxPoint p={};
    svxVector n={};
    if(cvxFaceParam(id,&u,&v)||
       cvxFaceEval(id,(u.min+u.max)*.5,(v.min+v.max)*.5,&p,&n))return 0;
    const double radial[]={p.x-origin.x,p.y-origin.y,p.z-origin.z};
    const double normal[]={n.x,n.y,n.z};
    double dot=0.;
    for(int k=0;k<3;++k)if(k!=axis)dot+=normal[k]*radial[k];
    if(!(fabs(fabs(dot)-radius)<=tol+radius*1.e-6)||!(fabs(dot)>.99*radius))return 0;
    return dot<0.?1:2;
}
// A point on the underlying infinite plane is insufficient. Check trimmed UV.
static bool inside(int face,svxPoint p,svxVector& normal){
    double u=0,v=0;
    svxPoint actual={};
    evxPntLocation where=VX_PNT_NULL;
    if(cvxFacePntProj(face,&p,&u,&v)||cvxFacePntLoc(face,u,v,&where)||where!=VX_PNT_IN||
       cvxFaceEval(face,u,v,&actual,&normal))return false;
    for(int k=0;k<3;++k)
        if(!(fabs(coord(actual,k)-coord(p,k))<=tol))return false;
    return true;
}
// A batch is valid only for a single, unchanged topology. Always rescan
// after an edit, regeneration or reopen. Do not cache SDK-owned primitives.
static int locateMany(const DirectOp* ops,int size,bool after,Pick* hits){
    if(size<1||size>count)return 1;
    for(int j=0;j<size;++j){
        const auto& op=ops[j];
        if(op.kind==1 && op.at &&
           !(fabs(coord({op.x,op.y,op.z},op.axis)-op.from)<=tol))return 1;
        hits[j]=Pick{};
    }
    IDs shapes,faces;
    CHECK(cvxPartInqShapes(NULL,NULL,&shapes.n,&shapes.p));
    if(shapes.n!=1){LOG("blocked\texpected one solid\t%d\n",shapes.n);return 1;}
    CHECK(cvxPartInqShapeFaces(shapes.p[0],&faces.n,&faces.p));
    for(int i=0;i<faces.n;++i){
        int id=faces.p[i];
        svxSrfPrim s={};
        CHECK(cvxPartInqFaceSrfPrim(id,&s));
        if(s.srfType==VX_SF_PRIM_NURB){cvxSurfaceFree(&s.srfData.srf);continue;}
        if(s.srfType!=VX_SF_PRIM_PLN && s.srfType!=VX_SF_PRIM_CYL)continue;
        for(int j=0;j<size;++j){
            const auto& op=ops[j];
            auto& hit=hits[j];
            const bool drill=op.kind==3;
            const bool plane=op.kind==1||(drill&&!after);
            const int k=op.axis;
            const double value=after?op.to:op.from;
            svxPoint anchor={op.x,op.y,op.z};
            if(op.kind==1 && op.at){
                if(k==0)anchor.x=value;else if(k==1)anchor.y=value;else anchor.z=value;
            }
            if(s.srfType!=(plane?VX_SF_PRIM_PLN:VX_SF_PRIM_CYL))continue;
            const auto& f=plane?s.srfData.pln.form:s.srfData.cyl.form;
            const svxPoint origin={f.xt,f.yt,f.zt};
            if(!(fabs(coord({f.zx,f.zy,f.zz},k))>1.-1.e-10))continue;
            if(plane){
                const double pos=coord(origin,k);
                if(!(fabs(pos-(drill?coord(anchor,k):value))<=tol))continue;
                if(op.at&&!inside(id,anchor,hit.normal))continue;
                if(hit.n){LOG("blocked\tambiguous plane\t%d\t%d\n",hit.ids[0],id);return 1;}
                hit.value=drill?0.:pos;
            }else{
                const double diameter=2*s.srfData.cyl.radius;
                if(!(fabs(diameter-value)<=tol)||(op.at&&!sameLine(origin,anchor,k)))continue;
                const int side=drill?1:op.side;
                if(side){
                    int actual=wallSide(id,origin,k,diameter*.5);
                    if(!actual){LOG("blocked\tunknown wall normal\t%d\n",id);return 1;}
                    if(actual!=side)continue;
                }
                svxBndBox b={};CHECK(cvxPartInqFaceBox(id,&b));
                const auto& span=k==0?b.X:k==1?b.Y:b.Z;
                if(!(span.max-span.min>tol))return 1;
                // STEP often divides a single wall into two half-cylinders. Accept
                // only coincident axes with matching trimmed axial intervals.
                if(hit.n&&(!sameLine(origin,hit.center,k)||fabs(span.min-hit.lo)>tol||
                           fabs(span.max-hit.hi)>tol||hit.n>=64)){
                    LOG("blocked\tambiguous cylinder\t%d\t%d\n",hit.ids[0],id);return 1;
                }
                hit.lo=span.min;hit.hi=span.max;hit.center=origin;hit.value=diameter;
            }
            hit.ids[hit.n++]=id;
        }
    }
    for(int j=0;j<size;++j){
        const auto& op=ops[j];
        const auto& hit=hits[j];
        if(!hit.n){
            LOG("blocked\tno matching face\t%d\t%d\t%.12g\n",op.kind,op.axis,after?op.to:op.from);
            return 1;
        }
        if(op.kind==3&&after){
            const double z=coord({op.x,op.y,op.z},op.axis);
            if(fabs(hit.lo-z)>tol&&fabs(hit.hi-z)>tol){
                LOG("blocked\tmissing hole entrance\n");return 1;
            }
        }
    }
    return 0;
}
static int locate(const DirectOp& op,bool after,Pick& hit){
    return locateMany(&op,1,after,&hit);
}
static int apply(const DirectOp& op,Pick& faces){
    int feature=0;
    if(op.kind==1){
        svxDEMove m;
        CHECK(cvxPartDEMoveInit(VX_DE_MOVE_ALONG_DIR,&m));
        m.numEnt=faces.n;m.idEnts=faces.ids;
        auto& d=m.move.direction;
        d.dir.useDir=1;d.dir.dir=along(op.axis,op.to>faces.value?1.:-1.);
        d.dist=fabs(op.to-faces.value);d.angOption=0;
        CHECK(cvxPartDEMove(&m,&feature));
    }else if(op.kind==2 && faces.n==2 && op.side){
        // Seam-split STEP cylinders can yield a second, inward body with
        // DE Radius. Keep both trimmed walls together in one offset feature.
        svxDEOffset offset;
        CHECK(cvxPartDEOffsetInit(&offset));
        offset.numEnt=faces.n;offset.idEnts=faces.ids;
        offset.dist=(op.to-faces.value)*.5*(op.side==1?-1.:1.);
        offset.side=VX_DE_SIDE_FACE_NO_CREATE;
        CHECK(cvxPartDEOffset(&offset,&feature));
    }else if(op.kind==2){
        svxDERad r;
        CHECK(cvxPartDERadInit(&r));
        r.numEnt=faces.n;r.idEnts=faces.ids;r.R=op.to*.5;
        CHECK(cvxPartDERad(&r,&feature));
    }else{
        svxHoleData h;
        CHECK(cvxPartHoleInit(VX_GENERAL_HOLE,VX_HOLE_SIMPLE,&h));
        svxPoint point={op.x,op.y,op.z};
        h.Points=&point;h.Count=1;h.End=VX_THROUGH_ALL;
        h.Diameter1=op.to;h.TipAngle=180.;h.NoProjPntLoc=1;
        h.UseDirection=1;h.Direction={-faces.normal.x,-faces.normal.y,-faces.normal.z};
        CHECK(cvxPartHole(&h,&feature));
    }
    LOG("direct_feature\t%d\t%d\n",op.kind,feature);
    return 0;
}
}

static int task(){
    using namespace direct;
    CHECK(openLocalPart("trial",partLeaf));
    CHECK(inspectEdit("before"));
    DirectOp checks[direct::count];
    for(int j=0;j<direct::count;++j){
        const auto& op=directOps[j];
        if(op.axis<0||op.axis>2||op.kind<1||op.kind>3||!isfinite(op.from)||!isfinite(op.to)||
           op.side<0||op.side>2||(op.side&&op.kind!=2)||
           (op.at&&(!isfinite(op.x)||!isfinite(op.y)||!isfinite(op.z)))||
           fabs(op.from-op.to)<=2*tol||(op.kind!=1&&op.to<=tol)||
           (op.kind==2&&op.from<=tol)||(op.kind==3&&(!op.at||op.from!=0.)))return 1;
        Pick hit;
        CHECK(locate(op,false,hit));
        LOG("direct\tbefore\t%d\t%.15g\t%d\n",j,hit.value,op.kind==3?0:hit.n);
        checks[j]=op;
        if(op.kind==2){
            checks[j].at=true;checks[j].x=hit.center.x;checks[j].y=hit.center.y;checks[j].z=hit.center.z;
        }
        // Direct features update their own result immediately. inspectEdit
        // regenerates the full history once on reopen, not after every face.
        CHECK(apply(op,hit));
    }
    CHECK(cvxFileSave(0));CHECK(clearOwn());
    CHECK(openLocalPart("trial",partLeaf));CHECK(inspectEdit("after"));
    for(int j=0;j<direct::count;++j){
        Pick saved;
        CHECK(locate(checks[j],true,saved));
        LOG("direct\tafter\t%d\t%.15g\t%d\n",j,saved.value,saved.n);
    }
    if(stepLeaf){
        vxLongPath file={};
        int size=snprintf(file,sizeof file,"%s\\trial\\%s",work,stepLeaf);
        if(size<0||size>=(int)sizeof file||GetFileAttributesA(file)!=INVALID_FILE_ATTRIBUTES)return 1;
        svxSTEPData step={};
        CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&step));
        step.OutPut=0;step.ExcludeGeom=VX_EXCLUDE_CURVE;
        CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,file,&step));
    }
    return clearOwn();
}
