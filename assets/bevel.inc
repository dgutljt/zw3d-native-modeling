// 90-degree straight bevel, +Z from common apex, tooth centered on +X.
#include "zwapi_sketch_dimension.h"
#include "zwapi_sketch_constraint.h"
#include "zwapi_sketch_general.h"
#include "zwapi_linkmanager.h"
struct Driver { const char* key; double value; };
struct Vertex { double z,r; const char *dz,*dr; int id; };
struct Curve {int n; svxPoint2 samples[48];};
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
        if(fabs(v.Value-round(v.Value*1000)/1000)>1.e-10)sprintf(v.Expression,"%.13f",v.Value);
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
        Vertex &q=vertices[(i+1)%n];
        if(p.z==q.z || p.r==q.r) {
            g.idEntity=p.id;g.critPnt=VX_NO_POINT;
            CHECK(cvxSkAddGeomCons(p.z==q.z?VX_SK_CONS_VER:VX_SK_CONS_HOR,0,1,&g,NULL,NULL));
        }
    }
    szwSketchDimensionPoint origin={};
    CHECK(ZwEntityIdTransfer(1,&base,&origin.entityHandle));
    origin.pointType=ZW_SKETCH_DIMENSION_START_POINT;
    for(int i=0;i<n;i++){
        Vertex &p=vertices[i];
        szwSketchDimensionPoint pt={};
        CHECK(ZwEntityIdTransfer(1,&p.id,&pt.entityHandle));
        pt.pointType=ZW_SKETCH_DIMENSION_START_POINT;
        for(int j=0;j<2;j++){
            const char *eq=j?p.dr:p.dz;
            if(!*eq) continue;
            szwPoint2 pos=j?szwPoint2{p.z+(i%2?6.:-6.),p.r/2}:szwPoint2{p.z/2,vertices[3].r+6.+i*7};
            szwEntityHandle dim={};
            CHECK(ZwSketchLinearDimensionCreate(j?ZW_SKETCH_LINEAR_VERTICAL:ZW_SKETCH_LINEAR_HORIZONTAL,origin,pt,&pos,zwInvalidDimensionValue,&dim));
            int id=0,ref=-1;
            CHECK(ZwEntityIdGet(1,&dim,&id));
            CHECK(cvxSkInqDimRefFlag(id,&ref));
            if(ref)CHECK(ZwSketchDimensionReferenceStateSet(1,&dim,0));
            char expr[256];strcpy(expr,eq);
            CHECK(cvxDimValMod(id,expr));
            ZwEntityHandleFree(&dim);
        }
        ZwEntityHandleFree(&pt.entityHandle);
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
static int toothSpace(){
    const double a=3.14159265358979323846/teeth;
    svxMatrix plane={};
    plane.xx=cos(cone)*cos(a);plane.xy=cos(cone)*sin(a);plane.xz=-sin(cone);
    plane.yx=-sin(a);plane.yy=cos(a);
    plane.zx=sin(cone)*cos(a);plane.zy=sin(cone)*sin(a);plane.zz=cos(cone);
    plane.xt=start*plane.zx;plane.yt=start*plane.zy;plane.zt=start*plane.zz;
    int sk=0;
    CHECK(cvxPartSkNew(&plane,&sk));
    for(const auto& c:curves){
        svxPoint p[48]={};
        if(c.n<4 || c.n>48) return 1;
        for(int j=0;j<c.n;j++)p[j]={c.samples[j].x,c.samples[j].y,0};
        svxCrvIntData crv={};int id=0;
        CHECK(cvxSkCrvIntInit(&crv));crv.Degree=3;crv.Count=c.n;crv.Points=p;
        CHECK(cvxSkCrvInt(&crv,&id));
    }
    CHECK(cvxSkAutoAddCoinCons(-1));CHECK(cvxSkActivate(0,0));
    svxPoint p={plane.xt,plane.yt,plane.zt};
    svxPoint q={finish*plane.zx,finish*plane.zy,finish*plane.zz};
    int path=0;CHECK(cvxPartLine2pt(&p,&q,&path));
    svxSweepData sw={};CHECK(cvxPartSweepInit(&sw));
    sw.Combine=VX_BOOL_REMOVE;sw.idProfile=sk;sw.idPath=path;
    sw.StartPnt=p;sw.useStartPnt=1;sw.Option=VX_SWP_AT_PROFILE;
    sw.xOpt=VX_SWP_X_MIN_TWIST;sw.zOpt=VX_SWP_Z_TANG_TO_PATH;
    sw.CapType=VX_END_CAP_BOTH;
    sw.scaleData.type=VX_SWEEP_SCALE_TWIST_LINEAR;
    sw.scaleData.data.linear={1.,finish/start};
    CHECK(cvxPartSweep(&sw,nullptr,nullptr));
    int n=0,*ids=nullptr;
    CHECK(cvxPartInqFtrList(&n,&ids));
    if(n<2)return 1;
    int seed=ids[n-1],id=0;ZwMemoryFree((void**)&ids);
    svxPtnData pd={};CHECK(cvxPtnDataInit(VX_PATTERN_CIRCULAR,&pd));
    pd.deriveType=0;pd.relocateBase=0;
    auto& circular=pd.ptnData.circular;
    circular.axis={{0,0,0},{0,0,1}};circular.diameter=pitch;
    circular.useSecondDir=0;circular.num[0]=teeth;circular.angle=360./teeth;
    svxPtnFtr pf={};pf.inpData=&pd;
    CHECK(cvxPartPatternFtr(1,&seed,&pf,&id));
    LOG("cut\t%d\t%.12f\t%.12f\t%.12f\n",teeth,cone,pitch,finish/start);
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
