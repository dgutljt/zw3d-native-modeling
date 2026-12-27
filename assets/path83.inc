// One empty native part per revision. Coordinates are always in world space.
#include "zwapi_cmd_shape.h"
#include "zwapi_cmd_freeform.h"
#include "zwapi_cmd_wireframe.h"
#include "zwapi_feature_shape.h"
#include "zwapi_brep_shape.h"
#include "zwapi_math_insect.h"

struct Profile {
    svxPoint p,u,v,n;
    double w,h,r;
    int round;
    int segment; // 0 station, 1 line end, 2 arc end
    svxPoint mid;
};
struct Variant {
    const char* stem;
    const Profile* sections;
    int count;
    double wall,rim,depth,bolt,ribLen,ribHeight,ribThick;
    int exportStep;
};
#include "part.h"

static svxPoint at83(const Profile &s,double x,double y,double z=0){
    return {s.p.x+x*s.u.x+y*s.v.x+z*s.n.x,
            s.p.y+x*s.u.y+y*s.v.y+z*s.n.y,
            s.p.z+x*s.u.z+y*s.v.z+z*s.n.z};
}
static int single83(int *body){
    int n=0,*ids=nullptr;
    CHECK(cvxPartInqShapes(NULL,NULL,&n,&ids));
    if(n==1)*body=ids[0];
    if(ids)ZwMemoryFree((void**)&ids);
    if(n!=1){LOG("bodies83\t%d\n",n);return 1;}
    int open=-1;CHECK(cvxPartInqShapeOpen(*body,&open));
    if(open){LOG("open83\t%d\n",open);return 1;}
    return 0;
}
#include "path83_body.inc"
#include "path83_ends.inc"

// Preserve exact tangent arcs as hidden construction curves. The surface loft
// uses section curves sampled on this route, not an assumed exact pipe sweep.
static int guide83(const Variant &j){
    svxPoint p=j.sections[0].p;
    int ids[64]={},k=0;
    for(int i=1;i<j.count;i++){
        const Profile &s=j.sections[i];
        if(!s.segment)continue;
        svxPoint q=s.p,mid=s.mid;
        if(s.segment==2)CHECK(cvxPartArc3pt(&p,&q,&mid,ids+k));
        else CHECK(cvxPartLine2pt(&p,&q,ids+k));
        LOG("guide83\t%d\t%d\t%d\n",i,s.segment,ids[k]);
        k++;p=q;
    }
    if(!k)return 1;
    CHECK(cvxEntBlank(0,k,ids));
    return 0;
}
static int mass83(const char *stage){
    int body=0;CHECK(single83(&body));
    svxMassProp mass={};CHECK(cvxPartInqShapeMass(body,0.,&mass));
    svxBndBox b={};CHECK(cvxPartInqShapeBox(body,NULL,&b));
    LOG("mass83\t%s\t%.15g\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\n",
        stage,mass.Volume,b.X.min,b.X.max,b.Y.min,b.Y.max,b.Z.min,b.Z.max);
    return !(mass.Volume>0.);
}
static int ray83(int body,const char *kind,int station,int index,svxPoint p,svxPoint dir,
                 double sign,double expected,double tolerance=.05){
    svxAxis ray={p,{sign*dir.x,sign*dir.y,sign*dir.z}};
    svxPoint q={};
    CHECK(cvxIsectRayShape(body,VX_TRIM_ALL,&ray,&q,nullptr));
    const double d=sign*((q.x-p.x)*dir.x+(q.y-p.y)*dir.y+(q.z-p.z)*dir.z);
    LOG("ray83\t%s\t%d\t%d\t%.12g\t%.12g\n",kind,station,index,expected,d);
    return !(fabs(d-expected)<=tolerance);
}
static int verify83(const Variant &j){
    int body=0;CHECK(single83(&body));
    // Four inside dimensions per intermediate station, in that station's frame.
    for(int i=1;i+1<j.count;i++){
        const Profile &s=j.sections[i];
        for(int sign=-1;sign<=1;sign+=2){
            CHECK(ray83(body,"u",i,sign,s.p,s.u,sign,.5*s.w));
            CHECK(ray83(body,"v",i,sign,s.p,s.v,sign,.5*s.h));
        }
    }
    for(int side=0;side<2;side++){
        const Profile &s=j.sections[side?j.count-1:0];
        const double inward=side?-1.:1.,outside=-inward*(1+.5*j.depth);
        svxPoint p=at83(s,0,0,outside),q={};
        svxAxis ray={p,{inward*s.n.x,inward*s.n.y,inward*s.n.z}};
        int rc=cvxIsectRayShape(body,VX_TRIM_ALL,&ray,&q,nullptr);
        const double d=inward*((q.x-p.x)*s.n.x+(q.y-p.y)*s.n.y+(q.z-p.z)*s.n.z);
        LOG("mouth83\t%d\t%d\t%.12g\n",side,rc,d);
        if(!rc && d<1+j.depth-.01)return 1;
        CHECK(ray83(body,"land",side,0,at83(s,(s.w+j.wall)/2,0,outside),s.n,inward,1.));
        if(!j.depth)continue;
        // Start inside the flange thickness, clear of the original seam.
        svxPoint centre=at83(s,0,0,-inward*.25*j.depth);
        CHECK(ray83(body,"portU",side,0,centre,s.u,1,.5*s.w));
        CHECK(ray83(body,"portV",side,0,centre,s.v,1,.5*s.h));
        if(j.bolt){
            const auto c=boltOffset83(s,j.rim);
            for(int k=0;k<4;k++){
                svxPoint hole=at83(s,(k&1)?-c.x:c.x,(k&2)?-c.y:c.y);
                CHECK(ray83(body,"bolt",side,k,hole,s.u,1,.5*j.bolt));
            }
        }
        if(j.ribLen)for(int sign=-1;sign<=1;sign+=2){
            const double z=inward*(.5*j.depth+.25*j.ribLen);
            const double x=.5*s.w+j.wall+j.ribHeight+1.;
            CHECK(ray83(body,"rib",side,sign,at83(s,sign*x,0,z),s.u,-sign,1.+.25*j.ribHeight));
        }
    }
    return 0;
}
static int make83(const Variant &j){
    LOG("variant83\t%s\n",j.stem);
    vxLongPath part={},step={};
    if(snprintf(part,sizeof part,"%s\\pack\\%s.Z3PRT",work,j.stem)>=(int)sizeof part ||
       snprintf(step,sizeof step,"%s\\pack\\%s.stp",work,j.stem)>=(int)sizeof step)return 1;
    if(GetFileAttributesA(part)!=INVALID_FILE_ATTRIBUTES || GetFileAttributesA(step)!=INVALID_FILE_ATTRIBUTES)return 1;
    CHECK(cvxFileNewSingle(SESSION,VX_FILE_PART,VX_NORMAL_PART,NULL,NULL));
    CHECK(guide83(j));
    CHECK(body83(j));CHECK(mass83("wall"));
    if(j.depth){
        CHECK(flange83(j,0));CHECK(flange83(j,1));CHECK(mass83("flanges"));
    }
    if(j.ribLen){CHECK(ribs83(j,0));CHECK(ribs83(j,1));}
    CHECK(mass83("built"));
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSaveAs(part));
    if(j.exportStep){
        svxSTEPData s={};CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&s));s.OutPut=0;
        CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,step,&s));
    }
    CHECK(clearOwn());CHECK(cvxFileOpen(part));
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));CHECK(mass83("reopened"));
    int n=0,*ids=nullptr;CHECK(cvxPartInqFtrList(&n,&ids));
    for(int i=0;i<n;i++){
        vxName name={};char status=-1;
        CHECK(cvxPartInqFtrTemplate(ids[i],name));
        CHECK(cvxPartInqFtrRegenStat(ids[i],&status));
        LOG("feature83\t%d\t%s\t%d\n",ids[i],name,(int)status);
        if(status)return 1;
    }
    if(ids)ZwMemoryFree((void**)&ids);
    CHECK(verify83(j));CHECK(clearOwn());
    return 0;
}
static int task(){
    for(const auto &j:jobs)CHECK(make83(j));
    return 0;
}
