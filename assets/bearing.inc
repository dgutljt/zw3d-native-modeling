// Interface model of a single-row deep groove bearing. Independent nominal rolling bodies.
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
static int ring(Vertex *vertices) {
    const int n=4;
    int sketch=0;
    svxMatrix plane={}; plane.xz=plane.yx=plane.zy=1;
    CHECK(cvxPartSkNew(&plane,&sketch));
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
    return 0;
}
static int races() {
    svxMatrix plane={};plane.xz=plane.yx=plane.zy=1;
    int sk=0,circle=0;
    CHECK(cvxPartSkNew(&plane,&sk));
    svxPoint2 at={face/2,pitch};
    CHECK(cvxSkCirRad(&at,raceR,&circle));
    svxConsGeom g={};g.idEntity=circle;g.critPnt=VX_CENTER_POINT;
    CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,0,1,&g,NULL,NULL));
    szwEntityHandle ent={},dh={};int n=0,*list=nullptr;
    CHECK(ZwEntityIdTransfer(1,&circle,&ent));
    cvxSkInqDim(&n,&list);
    if(n==1) { CHECK(ZwEntityIdTransfer(1,list,&dh)); }
    else if(!n) { CHECK(ZwSketchRadialDimensionCreate(ZW_SKETCH_RADIAL_DIMENSION,ent,nullptr,zwInvalidDimensionValue,&dh)); }
    else return 1;
    if(list)ZwMemoryFree((void**)&list);
    int dim=0,ref=0;CHECK(ZwEntityIdGet(1,&dh,&dim));
    CHECK(cvxSkInqDimRefFlag(dim,&ref));
    if(ref)CHECK(ZwSketchDimensionReferenceStateSet(1,&dh,0));
    svxVariable readback={};CHECK(cvxDimInqVar(dim,&readback));
    bool radius=fabs(readback.Value-raceR)<1.e-6;
    if(!radius && fabs(readback.Value-raceR*2)>1.e-6)return 1;
    char formula[64];snprintf(formula,sizeof formula,"%s%s","sTrackD",radius?"/2":"");
    CHECK(cvxDimValMod(dim,formula));
    CHECK(cvxSkInqDimRefFlag(dim,&ref));if(ref)return 1;
    ZwEntityHandleFree(&ent);ZwEntityHandleFree(&dh);
    CHECK(fullyDefined());
    CHECK(cvxSkActivate(0,0));
    svxRevolveData r;
    CHECK(cvxPartRevolveInit(&r));
    r.idProfile=sk;r.Combine=VX_BOOL_REMOVE;
    r.Start=0;r.End=360;r.Axis={{0,0,0},{0,0,1}};
    int id=0; CHECK(cvxPartRevolve(&r,&id));
    return 0;
}
static int turn() {
    for (const auto& item:drivers) {
        svxVariable v={};
        strcpy(v.Name,item.key);
        v.Value=item.value;
        v.type=VX_VAR_NUM; v.sub_type=VX_VAR_DST; v.unit_type=VX_UNIT_MILLIMETER;
        CHECK(cvxPartVarAdd(&v));
    }
    CHECK(ring(inner));
    CHECK(ring(outer));
    CHECK(races());
    for(int i=0;i<balls;i++){
        const double angle=2*acos(-1.)*i/balls;
        svxSphereData data; CHECK(cvxPartSphereInit(&data));
        data.Center={pitch*cos(angle),pitch*sin(angle),face/2};
        data.Radius=ballR;data.Combine=VX_BOOL_NONE;
        int id=0;CHECK(cvxPartSphere(&data,&id));
    }
    svxAttribute attr={};
    if(strlen(material)>=sizeof attr.data) return 1;
    strcpy(attr.data,material);
    CHECK(cvxPartAtItemSet(VX_AT_MATERIAL,&attr));
    return 0;
}
static int measure(const char* phase) {
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    svxAttribute attr={}; CHECK(cvxPartAtItemGet(VX_AT_MATERIAL,&attr));
    if(strcmp(material,attr.data))return 1;
    int n=0,*ids=NULL;
    CHECK(cvxPartInqShapes(NULL,NULL,&n,&ids)); if(n!=balls+2)return 1;
    for(int i=0;i<n;++i){
        svxBndBox b={};svxMassProp m={};
        CHECK(cvxPartInqShapeBox(ids[i],NULL,&b));
        CHECK(cvxPartInqShapeMass(ids[i],0.,&m));
        LOG("body\t%s\t%d\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\n",
            phase,ids[i],m.Volume,b.X.min,b.Y.min,b.Z.min,b.X.max,b.Y.max,b.Z.max);
    }
    ZwMemoryFree((void**)&ids);
    int nf=0;
    CHECK(cvxPartInqFtrList(&nf,&ids));
    for(int j=0;j<nf;++j) {
        char state=-1;
        CHECK(cvxPartInqFtrRegenStat(ids[j],&state)); if(state)return 1;
        vxName feature={};CHECK(cvxPartInqFtrTemplate(ids[j],feature));
        LOG("feature\t%s\t%s\n",phase,feature);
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
    int ns=0;szwEntityHandle* list=NULL;
    CHECK(ZwSketchListGet(&ns,&list));if(ns!=3)return 1;
    for(int i=0;i<ns;i++){
        int sk=0;CHECK(ZwEntityIdGet(1,list+i,&sk));
        CHECK(cvxSkActivate(sk,0));
        int count=0,*dimensions=NULL;CHECK(cvxSkInqDim(&count,&dimensions));
        for(int j=0;j<count;j++){
            int ref=-1;CHECK(cvxSkInqDimRefFlag(dimensions[j],&ref));if(ref)return 1;
        }
        ZwMemoryFree((void**)&dimensions);
        CHECK(fullyDefined());
        CHECK(cvxSkActivate(0,0));
    }
    ZwEntityHandleListFree(ns,&list);
    LOG("measure\t%s\t%d\t%d\t%d\t%s\n",phase,n,nf,ns,attr.data);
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
