// Reuse direct edit's wall classifier, fresh ID lookups, DE and hole commands.
#include "zwapi_brep_shape.h"
#include "zwapi_brep_edge.h"
#include "zwapi_math_point.h"
#include "zwapi_asm_comp.h"
struct Request83 {
    int kind,axis,sign,relative;
    double value;
    int offsetAxis;
    double offset;
};
#define task explicitDirect83
#include "direct_edit.inc"
#undef task

namespace local83 {
using namespace direct;
static int stop(const char* why){LOG("blocked\t%s\n",why);return 1;}
static const svxLimit& extent(const svxBndBox& b,int k){return k==0?b.X:k==1?b.Y:b.Z;}
static double& component(svxPoint& p,int k){return k==0?p.x:k==1?p.y:p.z;}
static int direction(const svxMatrix& f){
    for(int k=0;k<3;k++)
        if(fabs(coord({f.zx,f.zy,f.zz},k))>1.-1.e-10)return k;
    return -1;
}
static int single(IDs& shapes){
    CHECK(cvxPartInqShapes(NULL,NULL,&shapes.n,&shapes.p));
    if(shapes.n!=1)return stop("expected one solid");
    int open=0;CHECK(cvxPartInqShapeOpen(shapes.p[0],&open));
    return open?stop("open body"):0;
}
static int importPart(){
    vxLongPath src={},path={},title={};
    snprintf(src,sizeof src,"%s\\input.stp",work);
    int n=snprintf(path,sizeof path,"%s\\trial\\%s",work,partLeaf);
    if(n<0||n>=(int)sizeof path||GetFileAttributesA(path)!=INVALID_FILE_ATTRIBUTES)return 1;
    snprintf(title,sizeof title,"P_%s",SESSION);
    CHECK(cvxFileNewSingle(title,VX_FILE_PART,VX_NORMAL_PART,nullptr,nullptr));
    svxImportData op={};svxImportSTEPData settings={};
    CHECK(cvxFileImportInit(&op,VX_IMPORT_TYPE_STEP,&settings));
    settings.isAll=0;settings.isSubPart=0;settings.isActivatePart=1;
    settings.isSewParts=0;settings.isForceClose=0;
    strcpy(op.filePath,src);op.type=VX_IMPORT_TYPE_STEP;op.general=&settings;
    op.importTo=0;op.importTarget=1;
    CHECK(cvxFileImport(&op));
    IDs comps,shapes;
    CHECK(cvxPartInqComps(nullptr,nullptr,&comps.n,&comps.p));
    if(comps.n)return stop("assembly STEP");
    CHECK(single(shapes));
    svxAttribute material={};strcpy(material.data,stepMaterial);
    CHECK(cvxPartAtItemSet(VX_AT_MATERIAL,&material));
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSaveAs(path));return clearOwn();
}

struct Wall {
    int k=-1,n=0;
    svxPoint center={};
    double d=0,lo=0,hi=0;
    svxBndBox bounds={};
    bool complete() const {
        for(int j=0;j<3;j++)if(j!=k){
            auto span=extent(bounds,j);
            if(fabs(span.max-span.min-d)>.001 ||
               fabs((span.max+span.min)*.5-coord(center,j))>.001)return false;
        }
        return n==1||n==2;
    }
};
// A STEP seam splits a circular wall. Merge only same axis, radius AND axial span.
static int walls(const IDs& faces,bool bore,Wall out[2]){
    int total=0;
    for(int i=0;i<faces.n;i++){
        int id=faces.p[i];
        svxSrfPrim s={};CHECK(cvxPartInqFaceSrfPrim(id,&s));
        if(s.srfType==VX_SF_PRIM_NURB){cvxSurfaceFree(&s.srfData.srf);continue;}
        if(s.srfType!=VX_SF_PRIM_CYL)continue;
        auto& c=s.srfData.cyl;
        int k=direction(c.form);
        if(k<0)return stop("inclined cylinder");
        svxPoint center={c.form.xt,c.form.yt,c.form.zt};
        int side=wallSide(id,center,k,c.radius);
        if(!side)return stop("unknown wall normal");
        if(side!=(bore?1:2))continue;
        svxBndBox b={};CHECK(cvxPartInqFaceBox(id,&b));
        auto span=extent(b,k);
        double d=c.radius*2.;
        LOG("wall83\t%d\t%d\t%d\t%.12g\t%.12g\t%.12g\n",id,side,k,d,span.min,span.max);
        int j=0;
        for(;j<total;j++){
            Wall& w=out[j];
            if(w.k==k&&sameLine(w.center,center,k)&&fabs(w.d-d)<=tol&&
               fabs(w.lo-span.min)<=tol&&fabs(w.hi-span.max)<=tol)break;
        }
        if(j==total){
            if(total>=(bore?1:2))return stop(bore?"multiple bore candidates":"multiple outside steps");
            out[j]={k,1,center,d,span.min,span.max,b};
            ++total;
        }else{
            auto& box=out[j].bounds;
            auto merge=[](svxLimit& a,svxLimit v){a.min=fmin(a.min,v.min);a.max=fmax(a.max,v.max);};
            merge(box.X,b.X);merge(box.Y,b.Y);merge(box.Z,b.Z);out[j].n++;
        }
    }
    if(total!=(bore?1:2))return stop(bore?"no unique bore":"expected two cylindrical outside steps");
    for(int j=0;j<total;j++){
        if(!out[j].complete())return stop("incomplete cylindrical wall");
        component(out[j].center,out[j].k)=(out[j].lo+out[j].hi)*.5;
    }
    return 0;
}
static int clearRim(int face,svxPoint point,double radius){
    IDs edges;CHECK(cvxPartInqFaceEdges(face,&edges.n,&edges.p));
    if(!edges.n)return stop("no edges");
    for(int i=0;i<edges.n;i++){
        svxPoint nearest={};double distance=0;
        CHECK(cvxPntEntDist(&point,edges.p[i],&nearest,&distance));
        if(!(distance>radius+tol))return stop("insufficient hole rim");
    }
    return 0;
}
// Move complete adjacent chamfers with the selected terminal face so an outward
// shift does not run the trimmed conical surfaces past their endpoints.
static int chamfers(Pick& pick,const DirectOp& op){
    IDs edges;CHECK(cvxPartInqFaceEdges(pick.ids[0],&edges.n,&edges.p));
    for(int j=0;j<edges.n;j++){
        IDs fs;CHECK(cvxPartInqEdgeFaces(edges.p[j],&fs.n,&fs.p));
        for(int i=0;i<fs.n;i++){
            int id=fs.p[i];
            bool found=false;
            for(int n=0;n<pick.n;n++)if(pick.ids[n]==id)found=true;
            if(found)continue;
            svxSrfPrim s={};CHECK(cvxPartInqFaceSrfPrim(id,&s));
            if(s.srfType==VX_SF_PRIM_NURB){cvxSurfaceFree(&s.srfData.srf);return stop("freeform flange border");}
            if(s.srfType==VX_SF_PRIM_CYL)continue;
            if(s.srfType!=VX_SF_PRIM_CON)return stop("unsupported flange border");
            const auto& f=s.srfData.con.form;
            if(pick.n>=64||direction(f)!=op.axis||!sameLine({f.xt,f.yt,f.zt},{op.x,op.y,op.z},op.axis))
                return stop("noncoaxial bevel");
            pick.ids[pick.n++]=id;
        }
    }
    LOG("end_group83\t%d\n",pick.n);
    return 0;
}
static int resolve(int index,DirectOp& op,int& sign){
    const auto& r=requests[index];
    IDs shapes,faces;
    CHECK(single(shapes));
    CHECK(cvxPartInqShapeFaces(shapes.p[0],&faces.n,&faces.p));
    svxBndBox shape={};CHECK(cvxPartInqShapeBox(shapes.p[0],nullptr,&shape));
    Wall pair[2]={};
    int k=r.axis;
    sign=r.sign;
    svxPoint p={};
    double from=0,to=r.value;
    if(r.kind==2){
        CHECK(walls(faces,true,pair));
        const Wall& w=pair[0];
        p=w.center;k=w.k;from=w.d;
        if(abs(r.relative)==1)to=from+r.relative*r.value;
        if((to-from)*r.relative<0)return stop("bore change in wrong direction");
    }else{
        double shaft=0;
        if(k<0){
            CHECK(walls(faces,false,pair));
            const Wall& flange=pair[pair[1].d>pair[0].d];
            const Wall& shank=pair[pair[1].d<=pair[0].d];
            p=flange.center;k=flange.k;shaft=shank.d;
            if(shank.k!=k||!sameLine(shank.center,p,k)||flange.d-shaft<=tol)
                return stop("expected concentric unequal steps");
            sign=flange.hi<=shank.lo+tol?-1:flange.lo>=shank.hi-tol?1:0;
            if(!sign)return stop("overlapping outside steps");
        }
        const auto span=extent(shape,k);
        double end=sign>0?span.max:span.min;
        int selected=0;
        for(int i=0;i<faces.n;i++){
            int id=faces.p[i];svxSrfPrim s={};CHECK(cvxPartInqFaceSrfPrim(id,&s));
            if(s.srfType==VX_SF_PRIM_NURB){cvxSurfaceFree(&s.srfData.srf);continue;}
            if(s.srfType!=VX_SF_PRIM_PLN)continue;
            const auto& f=s.srfData.pln.form;
            double pos=coord({f.xt,f.yt,f.zt},k);
            if(direction(f)!=k||fabs(pos-end)>.001)continue;
            if(selected)return stop("ambiguous terminal plane");
            svxLimit u={},v={};svxPoint sample={};svxVector normal={};
            CHECK(cvxFaceParam(id,&u,&v));
            CHECK(cvxFaceEval(id,(u.min+u.max)*.5,(v.min+v.max)*.5,&sample,&normal));
            if(coord({normal.x,normal.y,normal.z},k)*sign<.999999)return stop("unexpected end normal");
            svxBndBox b={};CHECK(cvxPartInqFaceBox(id,&b));
            for(int j=0;j<3;j++)if(j!=k){
                const auto t=extent(b,j);
                if(r.axis<0){
                    if(t.max-t.min<=shaft+tol||fabs((t.min+t.max)*.5-coord(p,j))>.001)
                        return stop("flange end not confirmed");
                }else component(p,j)=(t.min+t.max)*.5;
            }
            component(p,k)=pos;selected=id;
        }
        if(!selected)return stop("no terminal plane");
        if(r.kind==1){
            from=coord(p,k);to=from+sign*r.relative*r.value;
        }else{
            if(r.offsetAxis==k)return stop("offset parallel to bore");
            if(r.offsetAxis>=0)component(p,r.offsetAxis)+=r.offset;
            svxVector normal={};
            if(!inside(selected,p,normal))return stop("hole point outside face");
            CHECK(clearRim(selected,p,to*.5));
        }
    }
    if(!isfinite(from)||!isfinite(to)||fabs(to)>1.e6||fabs(to-from)<=2*tol||
       (r.kind!=1&&to<=2*tol))return stop("invalid target");
    op={r.kind,k,from,to,r.kind!=1,p.x,p.y,p.z,r.kind==2?1:0};
    LOG("resolved83\t%d\t%d\t%d\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\n",
        index,k,sign,from,to,p.x,p.y,p.z);
    return 0;
}
} // local83

static int task(){
    using namespace local83;
    if(stepMaterial){CHECK(importPart());}
    CHECK(openLocalPart("trial",partLeaf));CHECK(inspectEdit("before"));
    for(int i=0;i<direct::count;i++){
        auto& op=directOps[i];int sign=0;
        CHECK(resolve(i,op,sign));
        Pick hit;CHECK(locate(op,false,hit));
        LOG("direct\tbefore\t%d\t%.15g\t%d\n",i,hit.value,op.kind==3?0:hit.n);
        if(op.kind==1&&requests[i].axis<0){CHECK(chamfers(hit,op));}
        CHECK(apply(op,hit));
    }
    CHECK(cvxFileSave(0));CHECK(clearOwn());CHECK(openLocalPart("trial",partLeaf));
    CHECK(inspectEdit("after"));
    IDs shapes;CHECK(single(shapes));
    Pick saved[direct::count];
    CHECK(locateMany(directOps,direct::count,true,saved));
    for(int i=0;i<direct::count;i++){
        const auto& hit=saved[i];
        LOG("direct\tafter\t%d\t%.15g\t%d\n",i,hit.value,hit.n);
    }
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

