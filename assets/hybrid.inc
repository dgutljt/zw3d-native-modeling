// Native ZW3D variable-section transitions. Each profile has four matching seams.
#include "zwapi_cmd_shape.h"
#include "zwapi_cmd_freeform.h"
#include "zwapi_cmd_wireframe.h"
#include "zwapi_feature_shape.h"
#include "zwapi_brep_shape.h"
#include "zwapi_math_insect.h"
struct Profile {double x,y,z,w,h; int round;};
struct Variant {
    const char* stem;
    const Profile* sections;
    int count;
    double wall,rim,depth,bolt;
    int solidOnly,exportStep;
};
#include "part.h"

static int single(int expectOpen,int *body){
    int n=0,*ids=nullptr;
    CHECK(cvxPartInqShapes(NULL,NULL,&n,&ids));
    if(n!=1){LOG("bodies\t%d\n",n);return 1;}
    *body=ids[0];ZwMemoryFree((void**)&ids);
    int open=-1;
    CHECK(cvxPartInqShapeOpen(*body,&open));
    LOG("body\t%d\t%d\n",*body,open);
    return open!=expectOpen;
}
static int loft(const Variant &job, double grow, bool sheet){
    // Profile contours follow +Z, beginning at 45 degrees for every section.
    szwLoftProfile prof[12]={};
    szwEntityHandle curves[48]={};
    int ids[48]={};
    for(int k=0;k<job.count;k++){
        const auto &s=job.sections[k];
        double rx=s.w/2+grow,ry=s.h/2+grow;
        svxPoint ends[4]={};
        for(int j=0;j<4;j++){
            double f=s.round?sqrt(.5):1.;
            ends[j]={s.x+(j==0||j==3?1.:-1.)*f*rx,s.y+(j<2?1.:-1.)*f*ry,s.z};
        }
        for(int j=0;j<4;j++){
            auto p=ends[j],q=ends[(j+1)%4];
            if(s.round){
                svxPoint mid={s.x+(j==1?-rx:j==3?rx:0.),s.y+(j==0?ry:j==2?-ry:0.),s.z};
                CHECK(cvxPartArc3pt(&p,&q,&mid,ids+4*k+j));
            }else CHECK(cvxPartLine2pt(&p,&q,ids+4*k+j));
        }
        CHECK(ZwEntityIdTransfer(4,ids+4*k,curves+4*k));
        prof[k].count=4;prof[k].curves=curves+4*k;
        prof[k].profileDirection=(s.round!=job.sections[0].round);
        prof[k].useStartPoint=1;
        prof[k].startPoint={ends[0].x,ends[0].y,ends[0].z};
    }
    szwLoftData l={};
    CHECK(ZwFeatureLoftDataInit(&l));
    l.combine=ZW_BOOL_BASE;
    l.type=ZW_LOFT_PROFILES;l.profilesNumber=job.count;l.profiles=prof;
    l.endCap=sheet?3:0;l.close=0;
    LOG("loft\t%d\t%d\t%.12g\n",job.count,(int)sheet,grow);
    CHECK(ZwFeatureLoftCreate(l,nullptr,nullptr));
    for(int j=0;j<4*job.count;j++)ZwEntityHandleFree(&curves[j]);
    CHECK(cvxEntBlank(0,4*job.count,ids));
    return 0;
}
static int profileShell(const Variant &job){
    // Outer capped loft and an open lofted surface carrying the exact inner loop.
    // Their common section planes avoid singular normal offsets at rectangle corners.
    CHECK(loft(job,job.wall,false));
    int base=0;CHECK(single(0,&base));
    CHECK(loft(job,0,true));
    int n=0,*ids=nullptr;
    CHECK(cvxPartInqShapes(NULL,NULL,&n,&ids));
    if(n!=2){LOG("bodies\t%d\n",n);return 1;}
    int surf=ids[0]==base?ids[1]:ids[0];ZwMemoryFree((void**)&ids);
    int open=0;CHECK(cvxPartInqShapeOpen(surf,&open));
    LOG("trim\t%d\t%d\t%d\n",base,surf,open);
    if(!open)return 1;
    svxTrimData trim={};CHECK(cvxPartTrimInit(&trim));
    trim.numBase=1;trim.idBase=&base;trim.numTrimm=1;trim.idTrimmer=&surf;
    trim.trimCap=1;trim.keepTrimm=0;trim.flip=0;trim.extend=0;
    CHECK(cvxPartTrim(&trim,nullptr,nullptr));
    return 0;
}
static int sewWall(const Variant &job){
    CHECK(loft(job,job.wall,true));
    CHECK(loft(job,0,true));
    for(int side=0;side<2;side++){
        Profile p=job.sections[side?job.count-1:0],q=p;
        q.w+=2*job.wall;q.h+=2*job.wall;
        Profile end[2]={side?p:q,side?q:p};
        Variant ring=job;ring.sections=end;ring.count=2;
        CHECK(loft(ring,0,true));
    }
    int n=0,*ids=nullptr;
    CHECK(cvxPartInqShapes(NULL,NULL,&n,&ids));
    LOG("sheets\t%d\n",n);
    if(n!=4)return 1;
    svxSewData sew={};sew.tol=.01;sew.multEdg=1;sew.forceClose=0;
    int f=0;CHECK(cvxPartFacesetSew(n,ids,&sew,&f));
    ZwMemoryFree((void**)&ids);
    return 0;
}
static int checkWall(const Variant &job){
    // Reject an inverted trim (solid core) before the flanges can hide it.
    // The annular witness must hit the end face and the centre must not.
    int id=0;CHECK(single(0,&id));
    for(int side=0;side<2;side++){
        const auto &s=job.sections[side?job.count-1:0];
        const double dz=side?-1.:1.;
        svxAxis rim={{s.x+(s.w+job.wall)*.5,s.y,s.z-dz},{0.,0.,dz}};
        svxAxis centre={{s.x,s.y,s.z-dz},{0.,0.,dz}};
        svxPoint p={},q={};
        int a=cvxIsectRayShape(id,VX_TRIM_ALL,&rim,&p,nullptr);
        int b=cvxIsectRayShape(id,VX_TRIM_ALL,&centre,&q,nullptr);
        LOG("opening\t%d\t%d\t%.12g\t%d\t%.12g\n",side,a,p.z,b,q.z);
        if(a || fabs(p.z-s.z)>.01 || (!b && fabs(q.z-s.z)<.01)){
            LOG("blocked\twrong side or ambiguous opening\n");return 1;
        }
    }
    return 0;
}
static int boss(const Profile &s,double z,double thickness,double pad,evxBoolType mode){
    int id=0;
    if(s.round){
        svxCylData c={};CHECK(cvxPartCylInit(&c));
        c.Center={s.x,s.y,z};c.Radius=s.w/2+pad;c.Length=thickness;c.Combine=mode;
        CHECK(cvxPartCyl(&c,&id));
    }else{
        svxBoxData b={};CHECK(cvxPartBoxInit(&b));
        b.Center={s.x,s.y,z+thickness*.5};b.X=s.w+2*pad;b.Y=s.h+2*pad;
        b.Z=thickness;b.Combine=mode;CHECK(cvxPartBox(&b,&id));
    }
    return 0;
}
static int flange(const Variant &job,bool top){
    const Profile &s=job.sections[top?job.count-1:0];
    const double z=top?job.sections[job.count-1].z+.5*job.depth-job.depth:0;
    LOG("flange\t%d\t%.12g\n",(int)top,z);
    CHECK(boss(s,z,job.depth,job.rim,VX_BOOL_ADD));
    CHECK(boss(s,z,job.depth,0,VX_BOOL_REMOVE));
    if(job.bolt>0){
        for(int i=0;i<4;i++){
            double r=s.round?sqrt(.5):1.;
            Profile hole={s.x+(i==0||i==3?1.:-1.)*r*(s.w+job.rim)*.5,
                          s.y+(i<2?1.:-1.)*r*(s.h+job.rim)*.5,
                          z,job.bolt,job.bolt,1};
            CHECK(boss(hole,z,job.depth,0,VX_BOOL_REMOVE));
        }
    }
    return 0;
}
static int measure(const char *stage){
    int id=0;CHECK(single(0,&id));
    svxMassProp mass={};CHECK(cvxPartInqShapeMass(id,0.,&mass));
    svxBndBox b={};CHECK(cvxPartInqShapeBox(id,NULL,&b));
    LOG("measure\t%s\t%.15g\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\n",
        stage,mass.Volume,b.X.min,b.X.max,b.Y.min,b.Y.max,b.Z.min,b.Z.max);
    return !(mass.Volume>0.);
}
static int make(const Variant &job){
    LOG("variant\t%s\n",job.stem);
    vxLongPath part={},step={};
    if(snprintf(part,sizeof part,"%s\\pack\\%s.Z3PRT",work,job.stem)>=(int)sizeof part ||
       snprintf(step,sizeof step,"%s\\pack\\%s.stp",work,job.stem)>=(int)sizeof step)return 1;
    const char *paths[]={part,step};
    for(const char* path : paths)
        if(GetFileAttributesA(path)!=INVALID_FILE_ATTRIBUTES)return 1;
    CHECK(cvxFileNewSingle(SESSION,VX_FILE_PART,VX_NORMAL_PART,NULL,NULL));
    if(job.solidOnly==0){
        CHECK(profileShell(job));
    }else if(job.solidOnly==1){
        CHECK(sewWall(job));
    }else{
        CHECK(loft(job,0,true));
        int id=0;CHECK(single(1,&id));
        svxThickenData t={};CHECK(cvxPartThickenInit(&t));
        svxBndBox bb={};CHECK(cvxPartInqShapeBox(id,NULL,&bb));
        LOG("sheet\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\n",bb.X.min,bb.X.max,bb.Y.min,bb.Y.max,bb.Z.min,bb.Z.max);
        t.type=0;t.idShape=id;t.keep=0;t.thick=job.wall;
        int result=0;CHECK(cvxPartThicken(&t,&result));
    }
    CHECK(measure("wall"));
    if(job.solidOnly!=2)CHECK(checkWall(job));
    if(job.depth>0){CHECK(flange(job,false));CHECK(flange(job,true));}
    CHECK(measure("built"));
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSaveAs(part));
    if(job.exportStep){
        svxSTEPData s={};CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&s));s.OutPut=0;
        CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,step,&s));
    }
    CHECK(clearOwn());CHECK(cvxFileOpen(part));
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    CHECK(measure("reopened"));
    int n=0,*ids=nullptr;CHECK(cvxPartInqFtrList(&n,&ids));
    for(int i=0;i<n;i++){
        vxName name={};char status=-1;
        CHECK(cvxPartInqFtrTemplate(ids[i],name));
        CHECK(cvxPartInqFtrRegenStat(ids[i],&status));
        LOG("feature\t%d\t%s\t%d\n",ids[i],name,(int)status);
        if(status)return 1;
    }
    if(ids)ZwMemoryFree((void**)&ids);
    CHECK(clearOwn());
    return 0;
}
static int task(){
    for(const auto &job:jobs)CHECK(make(job));
    return 0;
}
