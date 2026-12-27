// Geometry in the active part's coordinates. IDs are local to this snapshot.
// The caller runs inspectEdit(phase) for shape boxes and flushes after scan84.
#include "zwapi_brep_shape.h"
#include "zwapi_brep_edge.h"
#include "zwapi_part_objs.h"
#include "zwapi_general_ent.h"
#include "zwapi_math_nurbscurve.h"

namespace geometry84 {
using direct::IDs;
static svxPoint mid(const svxBndBox& b){
    return {(b.X.min+b.X.max)*.5,(b.Y.min+b.Y.max)*.5,(b.Z.min+b.Z.max)*.5};
}
static int axis(svxPoint v){
    double r=sqrt(v.x*v.x+v.y*v.y+v.z*v.z);
    if(!(r>1.e-12))return -1;
    for(int k=0;k<3;k++)if(fabs(direct::coord(v,k))>r*(1.-1.e-10))return k;
    return -1;
}
static svxPoint projected(svxPoint x,svxPoint origin,svxPoint n){
    double t=(x.x-origin.x)*n.x+(x.y-origin.y)*n.y+(x.z-origin.z)*n.z;
    return {origin.x+t*n.x,origin.y+t*n.y,origin.z+t*n.z};
}
static int face(const char* phase,int body,int id){
    svxBndBox b={};CHECK(cvxPartInqFaceBox(id,&b));
    svxSrfPrim s={};CHECK(cvxPartInqFaceSrfPrim(id,&s));
    svxPoint p=mid(b),n={};
    const char* kind="other";
    double d=0,area=0;
    int sign=0,k=-1;
    if(s.srfType==VX_SF_PRIM_NURB)cvxSurfaceFree(&s.srfData.srf);
    else if(s.srfType==VX_SF_PRIM_PLN){
        svxLimit u={},v={};svxVector normal={};svxPoint sample={};
        CHECK(cvxFaceParam(id,&u,&v));
        CHECK(cvxFaceEval(id,(u.min+u.max)*.5,(v.min+v.max)*.5,&sample,&normal));
        n={normal.x,normal.y,normal.z};k=axis(n);
        if(k>=0)sign=direct::coord(n,k)>0?1:-1;
        // A box center can be off an inclined plane. Project onto its support.
        auto q=projected(p,sample,n);
        p={p.x+sample.x-q.x,p.y+sample.y-q.y,p.z+sample.z-q.z};
        kind="plane";
    }else if(s.srfType==VX_SF_PRIM_CYL||s.srfType==VX_SF_PRIM_CON){
        bool cyl=s.srfType==VX_SF_PRIM_CYL;
        const auto& f=cyl?s.srfData.cyl.form:s.srfData.con.form;
        svxPoint o={f.xt,f.yt,f.zt};
        n={f.zx,f.zy,f.zz};k=axis(n);p=projected(p,o,n);
        kind="cone";
        if(cyl){
            d=2.*s.srfData.cyl.radius;
            int side=0;
            if(k>=0)side=direct::wallSide(id,o,k,d*.5);
            else{
                svxLimit u={},v={};svxVector norm={};svxPoint q={};
                if(!cvxFaceParam(id,&u,&v)&&
                   !cvxFaceEval(id,(u.min+u.max)*.5,(v.min+v.max)*.5,&q,&norm)){
                    auto a=projected(q,o,n);
                    double dot=(q.x-a.x)*norm.x+(q.y-a.y)*norm.y+(q.z-a.z)*norm.z;
                    if(fabs(fabs(dot)-.5*d)<=direct::tol+d*5.e-7&&fabs(dot)>.495*d)
                        side=dot<0?1:2;
                }
            }
            kind=side==1?"hole":side==2?"shaft":"cylinder";
        }
    }
    if(s.srfType==VX_SF_PRIM_CYL||s.srfType==VX_SF_PRIM_PLN||s.srfType==VX_SF_PRIM_CON){
        if(cvxFaceGetArea(id,1.e-4,&area)||!isfinite(area)||area<0)area=0;
    }
    fprintf(fp,"face84\t%s\t%d\t%d\t%s\t%d\t%d\t%.15g\t%.15g\t%.15g\t%.15g"
               "\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\n",
            phase,body,id,kind,k,sign,d,p.x,p.y,p.z,b.X.min,b.Y.min,b.Z.min,
            b.X.max,b.Y.max,b.Z.max,n.x,n.y,n.z,area);
    return 0;
}
// Imported circular trims can be represented by NURBS. Only promote when two
// adjacent analytic supports prove a circular intersection, never by box shape.
static bool rim(const IDs& adj,svxPoint& p,int& k,double& d){
    if(adj.n!=2)return false;
    svxMatrix plane={},wall={};double diameter=0;
    for(int i=0;i<2;i++){
        svxSrfPrim s={};
        if(cvxPartInqFaceSrfPrim(adj.p[i],&s))return false;
        if(s.srfType==VX_SF_PRIM_PLN)plane=s.srfData.pln.form;
        else if(s.srfType==VX_SF_PRIM_CYL){
            wall=s.srfData.cyl.form;diameter=2.*s.srfData.cyl.radius;
        }else{
            if(s.srfType==VX_SF_PRIM_NURB)cvxSurfaceFree(&s.srfData.srf);
            return false;
        }
    }
    double parallel=wall.zx*plane.zx+wall.zy*plane.zy+wall.zz*plane.zz;
    if(!(diameter>0&&fabs(fabs(parallel)-1.)<1.e-12))return false;
    svxPoint n={wall.zx,wall.zy,wall.zz};
    p=projected({plane.xt,plane.yt,plane.zt},{wall.xt,wall.yt,wall.zt},n);
    d=diameter;k=axis(n);return true;
}
static bool valid(const svxBndBox& b){
    auto ok=[](svxLimit a){return isfinite(a.min)&&isfinite(a.max)&&a.min<=a.max;};
    return ok(b.X)&&ok(b.Y)&&ok(b.Z)&&
           (b.X.min<b.X.max||b.Y.min<b.Y.max||b.Z.min<b.Z.max);
}
static bool edgeBox(int id,svxBndBox& b){
    int num=0;svxPoint* pts=nullptr;
    int rc=cvxCrvExtremum(id,&num,&pts,&b);
    if(pts)ZwMemoryFree((void**)&pts);
    if(!rc&&valid(b))return true;
    return !cvxEntBndBox(id,&b)&&valid(b);
}
static int edge(const char* phase,int body,int id){
    evxEdgeType type=VX_EDGE_UNKNOWN;
    if(!cvxPartInqEdgeType(id,&type)&&(type==VX_EDGE_SEAM||type==VX_EDGE_DEGEN))return 0;
    IDs adj;
    if(cvxPartInqEdgeFaces(id,&adj.n,&adj.p)||!adj.n){
        fprintf(fp,"skip84\t%s\t%d\t%d\tadjacency\n",phase,body,id);return 0;
    }
    svxCurve c={};bool got=!cvxPartInqCurve(id,0,&c);
    svxBndBox b={};svxPoint p={};
    const char* kind="other";int k=-1;double d=0;
    if(got&&c.Type==VX_CRV_LINE){
        auto span=[](double x,double y)->svxLimit{return {fmin(x,y),fmax(x,y)};};
        b={span(c.P1.x,c.P2.x),span(c.P1.y,c.P2.y),span(c.P1.z,c.P2.z)};
        p=mid(b);kind="line";
        k=axis({c.P2.x-c.P1.x,c.P2.y-c.P1.y,c.P2.z-c.P1.z});
    }else{
        bool arc=got&&(c.Type==VX_CRV_ARC||c.Type==VX_CRV_CIRCLE)&&c.R>0;
        if(arc){
            kind="circle";d=2.*c.R;
            k=axis({c.Frame.zx,c.Frame.zy,c.Frame.zz});
            p={c.Frame.xt,c.Frame.yt,c.Frame.zt};
            if(c.Type==VX_CRV_CIRCLE&&k>=0){
                auto span=[&](int j)->svxLimit{
                    double x=direct::coord(p,j),r=j==k?0.:c.R;
                    return {x-r,x+r};
                };
                b={span(0),span(1),span(2)};
            }
        }else if(rim(adj,p,k,d))kind="circle";
    }
    if(got)cvxCurveFree(&c);
    if(!valid(b)){
        if(!edgeBox(id,b)){
            fprintf(fp,"skip84\t%s\t%d\t%d\tbox\n",phase,body,id);return 0;
        }
        if(d==0)p=mid(b);
    }
    fprintf(fp,"edge84\t%s\t%d\t%d\t%s\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g"
               "\t%.15g\t%.15g\t%.15g\t%d\t%.15g",
            phase,body,id,kind,p.x,p.y,p.z,b.X.min,b.Y.min,b.Z.min,b.X.max,b.Y.max,b.Z.max,k,d);
    for(int i=0;i<adj.n;i++)fprintf(fp,"\t%d",adj.p[i]);
    fputc('\n',fp);
    return 0;
}
}

static int scan84(const char* phase){
    direct::IDs shapes;CHECK(cvxPartInqShapes(nullptr,nullptr,&shapes.n,&shapes.p));
    for(int j=0;j<shapes.n;j++){
        direct::IDs faces,edges;
        CHECK(cvxPartInqShapeFaces(shapes.p[j],&faces.n,&faces.p));
        for(int i=0;i<faces.n;i++){CHECK(geometry84::face(phase,j,faces.p[i]));}
        CHECK(cvxPartInqShapeEdges(shapes.p[j],&edges.n,&edges.p));
        for(int i=0;i<edges.n;i++){CHECK(geometry84::edge(phase,j,edges.p[i]));}
    }
    return ferror(fp)?1:0;
}
