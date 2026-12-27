// ZW3D 2026. Revolved blank, one rack-envelope/involute gap, and circular feature pattern.
#include "zwapi_sketch_dimension.h"
#include "zwapi_sketch_constraint.h"
#include "zwapi_sketch_general.h"
#include "zwapi_linkmanager.h"
struct Driver { const char* key; double value; };
struct Vertex { double z,r; const char* expression; int id; };
#include "part.h"
static int fullyDefined() {
    szwSketchGeometryConstraintData data={};
    int state=-1;
    CHECK(ZwSketchConstraintStatusGet(1,&state,&data));
    LOG("sketch\t%d\t%d\t%d\t%d\n",state,data.countWellDefined,data.countUnderDefined,data.countOverDefined);
    ZwSketchConstraintStatusDataFree(&data);
    return state!=1;
}
static int turn() {
    for (const auto& item:drivers) {
        svxVariable v={};
        strcpy(v.Name,item.key);
        v.Value=item.value;
        if(!strcmp(item.key,"sTip"))sprintf(v.Expression,"%.13f",v.Value);
        v.type=VX_VAR_NUM; v.sub_type=VX_VAR_DST; v.unit_type=VX_UNIT_MILLIMETER;
        CHECK(cvxPartVarAdd(&v));
    }
    int sketch=0;
    svxMatrix plane={}; plane.xz=plane.yx=plane.zy=1;
    CHECK(cvxPartSkNew(&plane,&sketch));
    const int n=sizeof(vertices)/sizeof(*vertices);
    for(int i=0;i<n;i++) {
        Vertex &p=vertices[i],&q=vertices[(i+1)%n];
        svxPoint2 a={p.z,p.r}, b={q.z,q.r};
        CHECK(cvxSkLine2pt(&a,&b,&p.id));
    }
    CHECK(cvxSkAutoAddCoinCons(-1));
    svxPoint2 zero={0,0};
    int base=0;
    CHECK(cvxSkPnt(&zero,&base));
    svxConsGeom g={}; g.idEntity=base;g.critPnt=VX_NO_POINT;
    CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,0,1,&g,NULL,NULL));
    for(int i=0;i<n;i++) {
        Vertex &p=vertices[i];
        g.idEntity=p.id;g.critPnt=VX_NO_POINT;
        CHECK(cvxSkAddGeomCons(i%2?VX_SK_CONS_HOR:VX_SK_CONS_VER,0,1,&g,NULL,NULL));
        if(!strncmp(p.expression,"fix_",4)) {
            g.critPnt=VX_START_POINT;
            CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,p.expression[4]=='x'?VX_SK_CONS_X_COORD_CONS:VX_SK_CONS_Y_COORD_CONS,1,&g,NULL,NULL));
        }
    }
    szwSketchDimensionPoint origin={};
    CHECK(ZwEntityIdTransfer(1,&base,&origin.entityHandle));
    origin.pointType=ZW_SKETCH_DIMENSION_START_POINT;
    for(int i=0;i<n;i++) {
        Vertex &p=vertices[i];
        if(!strncmp(p.expression,"fix_",4)) continue;
        szwSketchDimensionPoint pt={};
        CHECK(ZwEntityIdTransfer(1,&p.id,&pt.entityHandle));
        pt.pointType=ZW_SKETCH_DIMENSION_START_POINT;
        szwPoint2 pos=i%2?szwPoint2{p.z-6.,p.r/2}:szwPoint2{p.z/2,vertices[1].r+12.+3*i};
        szwEntityHandle dim={};
        CHECK(ZwSketchLinearDimensionCreate(i%2?ZW_SKETCH_LINEAR_VERTICAL:ZW_SKETCH_LINEAR_HORIZONTAL,origin,pt,&pos,zwInvalidDimensionValue,&dim));
        int id=0,ref=-1;
        CHECK(ZwEntityIdGet(1,&dim,&id));
        CHECK(cvxSkInqDimRefFlag(id,&ref));
        if(ref) CHECK(ZwSketchDimensionReferenceStateSet(1,&dim,0));
        char expr[256]; strcpy(expr,p.expression);
        CHECK(cvxDimValMod(id,expr));
        ZwEntityHandleFree(&dim);ZwEntityHandleFree(&pt.entityHandle);
    }
    ZwEntityHandleFree(&origin.entityHandle);
    CHECK(fullyDefined());
    CHECK(cvxSkActivate(0,0));
    svxRevolveData rev;
    CHECK(cvxPartRevolveInit(&rev));
    rev.idProfile=sketch; rev.Combine=VX_BOOL_NONE;
    rev.Start=0;rev.End=360;rev.Axis={{0,0,0},{0,0,1}};
    int feature=0;
    CHECK(cvxPartRevolve(&rev,&feature));
    svxAttribute attr={};
    if(strlen(material)>=sizeof attr.data) return 1;
    strcpy(attr.data,material);
    CHECK(cvxPartAtItemSet(VX_AT_MATERIAL,&attr));
    return 0;
}
constexpr double pi=3.14159265358979323846,deg=180/pi;
static svxPoint2 polar(double r,double a){return {r*cos(a),r*sin(a)};}
static int openSketch(double z,int& sk){
 svxMatrix plane={};plane.xx=plane.yy=plane.zz=1;plane.zt=z;
 CHECK(cvxPartSkNew(&plane,&sk));return 0;
}
static int interpolate(svxPoint *pts,int n){
 svxCrvIntData data={};CHECK(cvxSkCrvIntInit(&data));
 data.Degree=3;data.Count=n;data.Points=pts;int id=0;
 CHECK(cvxSkCrvInt(&data,&id));return 0;
}
static int toothSpace(){
 const double z=teeth,m=mn,c=cos(beta),an=pi/9,at=atan(tan(an)/c),R=m*z/(2*c);
 const double rb=R*cos(at),ra=R+(1+xn-shorten)*m,rf=R+(xn-1.25)*m,rho=.38*m;
 const double halfGap=(pi/2-2*xn*tan(an))/z;
 const double E=m*(pi/4-1.25*tan(an))-rho*(1-sin(an))/cos(an);
 const double k=tan(beta)/R,extra=.075*m,dz=width+2*extra,start=-extra;
 const double center=pi/z-k*dz/2;
 int sk;CHECK(openSketch(start,sk));
 LOG("gear z %.0f m %.4f beta %.12f d %.10f db %.10f da %.10f df %.10f width %.5f mid %.5f\n",z,m,beta*deg,2*R,2*rb,2*ra,2*rf,width,width/2);
 LOG("helix deg/mm %.12f mid tooth 0 gap %.12f\n",k*deg,180./z);
 svxPoint2 inner[2],outer[2];
 for(int side=0;side<2;++side){
   const double s=side?1:-1;svxPoint pts[100]={};double join=0,phi=0;
   // Envelope of a normal rack tip (transverse projection is elliptical).
   const int N=28;
   for(int j=0;j<=N;++j){
     double t=(pi/2-an)*j/N,u=(xn-.87)*m-rho*cos(t),v=(E+rho*sin(t))/c;
     double q=-u*c*tan(t);join=hypot(R+u,q);phi=atan2(q,R+u)-(q-v)/R;
     auto p=polar(join,center+s*phi);pts[j]={p.x,p.y,0};if(!j)inner[side]=p;
   }
   CHECK(interpolate(pts,N+1));
   double t0=acos(rb/join),t1=acos(rb/(ra+.15*m));
   // The flank starts exactly at the envelope/involute junction.
   const int M=32;
   for(int j=0;j<=M;j++){
     double t=t0+(t1-t0)*j/M,theta=halfGap+tan(t)-t-(tan(at)-at);
     if(!j && fabs(theta-phi)>1e-10)return 1;
     auto p=polar(rb/cos(t),center+s*theta);pts[j]={p.x,p.y,0};if(j==M)outer[side]=p;
   }
   CHECK(interpolate(pts,M+1));LOG("join R=%.10f half gap %.12f\n",join,phi*deg);
 }
 int id=0;auto low=polar(rf,center),high=polar(ra+.15*m,center);
 CHECK(cvxSkArc3pt(&inner[0],&inner[1],&low,&id));CHECK(cvxSkArc3pt(&outer[0],&outer[1],&high,&id));
 CHECK(cvxSkAutoAddCoinCons(-1));CHECK(cvxSkActivate(0,0));
 int bodyCount=0,*bodies=NULL;
 CHECK(cvxPartInqShapes(NULL,NULL,&bodyCount,&bodies));
 if(bodyCount!=1)return 1;
 if(beta==0.0) {
   svxExtrudeData e={};CHECK(cvxPartExtrudeInit(&e));
   e.idProfile=sk; e.Combine=VX_BOOL_REMOVE; e.numBooleanEnts=1; e.BooleanEnts=bodies;
   e.Start=0; e.End=dz; e.CapType=VX_END_CAP_BOTH;
   CHECK(cvxPartExtrude(&e,nullptr));
 } else {
 svxPoint a={0,0,start},b={0,0,start+dz};int pathId=0;
 CHECK(cvxPartLine2pt(&a,&b,&pathId));
 svxSweepData sw={};CHECK(cvxPartSweepInit(&sw));
 sw.Combine=VX_BOOL_REMOVE;sw.idProfile=sk;sw.idPath=pathId;
 sw.StartPnt=a;sw.useStartPnt=1;sw.Option=VX_SWP_AT_PROFILE;
 sw.xOpt=VX_SWP_X_MIN_TWIST;sw.zOpt=VX_SWP_Z_TANG_TO_PATH;
 sw.CapType=VX_END_CAP_BOTH;sw.twistData.type=VX_SWEEP_SCALE_TWIST_LINEAR;
 sw.twistData.data.linear={0.,k*dz*deg};
 LOG("sweep twist %.12f axis %d\n",k*dz*deg,pathId);
 CHECK(cvxPartSweep(&sw,nullptr,nullptr));
 }
 ZwMemoryFree((void**)&bodies);
 int count=0,*features=NULL;
 CHECK(cvxPartInqFtrList(&count,&features));if(count<2)return 1;
 int seed=features[count-1];ZwMemoryFree((void**)&features);
 svxPtnData pd={};CHECK(cvxPtnDataInit(VX_PATTERN_CIRCULAR,&pd));
 pd.deriveType=0;pd.relocateBase=0;
 auto &q=pd.ptnData.circular;q.axis={{0,0,0},{0,0,1}};q.diameter=2*R;
 q.useSecondDir=0;q.num[0]=teeth;q.angle=360./teeth;
 svxPtnFtr pf={};pf.inpData=&pd;int ptn=0;
 LOG("pattern seed=%d derive=%d combine=%d teeth=%d\n",seed,pd.deriveType,pd.combine,teeth);
 CHECK(cvxPartPatternFtr(1,&seed,&pf,&ptn));LOG("pattern id %d\n",ptn);
 LOG("cut\t%d\t%.12f\t%.12f\n",teeth,k*width*deg,2*R);
 return 0;
}
static int volumeRead(double& volume){
 int n=0,*ids=nullptr;
 CHECK(cvxPartInqShapes(NULL,NULL,&n,&ids));if(n!=1)return 1;
 svxMassProp mass={};
 CHECK(cvxPartInqShapeMass(ids[0],0.,&mass));
 ZwMemoryFree((void**)&ids);
 volume=mass.Volume;
 return 0;
}
static int keyway(){
 if(keyWidth==0)return 0;
 double before=0,after=0;
 CHECK(volumeRead(before));
 // Fixed radial ceiling. The bore trial intersects a little more of this cut.
 svxBoxData box={};CHECK(cvxPartBoxInit(&box));
 box.Center={keyX/2,0,width/2};box.X=keyX;box.Y=keyWidth;box.Z=width+2;
 box.Combine=VX_BOOL_REMOVE;int id=0;
 CHECK(cvxPartBox(&box,&id));
 CHECK(volumeRead(after));
 LOG("keyway\t%.12f\t%.12f\t%.12f\n",keyWidth,keyX,before-after);
 return 0;
}
static int measure(const char* phase) {
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    svxAttribute attr={}; CHECK(cvxPartAtItemGet(VX_AT_MATERIAL,&attr));
    if(strcmp(material,attr.data))return 1;
    int n=0,*ids=NULL;
    CHECK(cvxPartInqShapes(NULL,NULL,&n,&ids)); if(n!=1)return 1;
    svxBndBox box={};svxMassProp mass={};
    CHECK(cvxPartInqShapeBox(ids[0],NULL,&box));
    CHECK(cvxPartInqShapeMass(ids[0],0.,&mass));
    int faces=0,*faceIds=NULL;
    CHECK(cvxPartInqShapeFaces(ids[0],&faces,&faceIds));
    ZwMemoryFree((void**)&faceIds); ZwMemoryFree((void**)&ids);
    int nf=0;
    CHECK(cvxPartInqFtrList(&nf,&ids));
    for(int j=0;j<nf;++j) {
        vxName kind={};
        CHECK(cvxPartInqFtrTemplate(ids[j],kind));
        LOG("feature\t%s\t%s\n",phase,kind);
        char state=-1;
        CHECK(cvxPartInqFtrRegenStat(ids[j],&state)); if(state)return 1;
    }
    ZwMemoryFree((void**)&ids);
    for(const auto& item:drivers) {
        svxVariable v={};strcpy(v.Name,item.key);
        CHECK(cvxPartVarGet(&v));
        LOG("driver\t%s\t%s\t%.15g\n",phase,item.key,v.Value);
    }
    int count=0;szwPartLinkManagerFileData* linked=NULL;
    CHECK(ZwLinkManagerFileListGet(ZW_LINK_MANAGER_ALL,&count,&linked));
    if(count)return 1;
    LOG("measure\t%s\t%.10f\t%.10f\t%.10f\t%.10f\t%d\t%d\t%s\n",phase,
        box.Z.min,box.Z.max,box.X.max-box.X.min,mass.Volume,faces,nf,attr.data);
    return 0;
}
static int task() {
    vxLongPath nominal={},exchange={},variant={},active={};
    snprintf(nominal,sizeof nominal,"%s\\pack\\%s.Z3PRT",work,stem);
    snprintf(exchange,sizeof exchange,"%s\\pack\\%s.stp",work,stem);
    snprintf(variant,sizeof variant,"%s\\trial\\Variant.Z3PRT",work);
    const char* outputs[]={nominal,exchange,variant};
    for(const char *file:outputs)
        if(GetFileAttributesA(file)!=INVALID_FILE_ATTRIBUTES) return 1;
    cvxFileInqActive(active,sizeof active); if(*active)return 1;
    CHECK(cvxFileNewSingle(SESSION,VX_FILE_PART,VX_NORMAL_PART,NULL,NULL));
    CHECK(turn());
    CHECK(toothSpace());
    CHECK(keyway());
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSaveAs(nominal));
    svxSTEPData step={};
    CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&step));step.OutPut=0;
    CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,exchange,&step));
    CHECK(clearOwn());
    CHECK(cvxFileOpen(nominal));CHECK(measure("nominal"));CHECK(clearOwn());
    // Edit only the externally copied file; never save the nominal model again.
    if(!CopyFileA(nominal,variant,TRUE))return 1;
    CHECK(cvxFileOpen(variant));
    svxVariable change={};strcpy(change.Name,"sBore");CHECK(cvxPartVarGet(&change));
    change.Value=trial_bore;change.Expression[0]=0;
    CHECK(cvxPartVarSet(1,&change,0));
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    CHECK(cvxFileSave(0));CHECK(clearOwn());
    CHECK(cvxFileOpen(variant));CHECK(measure("edited"));CHECK(clearOwn());
    CHECK(cvxFileOpen(nominal));CHECK(measure("restored"));CHECK(clearOwn());
    return 0;
}
