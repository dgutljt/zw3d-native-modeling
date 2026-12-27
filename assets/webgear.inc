// The involute/rack-envelope tooth and sBore trial use the V3 public template.
#define task solidRimTask
#include "gear.inc"
#undef task

#ifndef INTEGRAL_PINION
static int webPocket(double z0,double z1) {
    svxMatrix plane={};
    plane.xz=plane.yx=plane.zy=1;
    int sk=0,id=0;
    CHECK(cvxPartSkNew(&plane,&sk));
    svxPoint2 pts[]={{z0,hubR},{z0,rimR},{z1,rimR},{z1,hubR}};
    for(int i=0;i<4;i++) CHECK(cvxSkLine2pt(&pts[i],&pts[(i+1)%4],&id));
    CHECK(cvxSkActivate(0,0));
    svxRevolveData rev={};
    CHECK(cvxPartRevolveInit(&rev));
    rev.idProfile=sk;rev.Combine=VX_BOOL_REMOVE;rev.Start=0;rev.End=360;
    rev.Axis={{0,0,0},{0,0,1}};
    CHECK(cvxPartRevolve(&rev,&id));
    return 0;
}
static int lightening() {
    double v0=0,v1=0,v2=0;
    CHECK(volumeRead(v0));
    CHECK(webPocket(-1,(width-webT)/2));
    CHECK(webPocket((width+webT)/2,width+1));
    CHECK(volumeRead(v1));
    int id=0;
    svxCylData c={};
    CHECK(cvxPartCylInit(&c));
    c.Center={holePcd/2,0,-1};c.Radius=holeR;c.Length=width+2;c.Combine=VX_BOOL_REMOVE;
    CHECK(cvxPartCyl(&c,&id));
    int n=0,*ids=nullptr;CHECK(cvxPartInqFtrList(&n,&ids));
    if(n<1)return 1;
    int seed=ids[n-1];ZwMemoryFree((void**)&ids);
    svxPtnData pat={};CHECK(cvxPtnDataInit(VX_PATTERN_CIRCULAR,&pat));
    pat.deriveType=0;pat.relocateBase=0;
    auto &ring=pat.ptnData.circular;
    ring.axis={{0,0,0},{0,0,1}};ring.diameter=holePcd;ring.useSecondDir=0;
    ring.num[0]=holeN;ring.angle=360./holeN;
    svxPtnFtr pf={};pf.inpData=&pat;
    CHECK(cvxPartPatternFtr(1,&seed,&pf,&id));
    CHECK(volumeRead(v2));
    LOG("web\t%.12f\t%.12f\n",v0-v1,v1-v2);
    return 0;
}
#endif
static int task() {
    vxLongPath nominal={},exchange={},variant={},active={};
    snprintf(nominal,sizeof nominal,"%s\\pack\\%s.Z3PRT",work,stem);
    snprintf(exchange,sizeof exchange,"%s\\pack\\%s.stp",work,stem);
    snprintf(variant,sizeof variant,"%s\\trial\\Variant.Z3PRT",work);
    const char* outputs[]={nominal,exchange,variant};
    for(const char *file:outputs)
        if(GetFileAttributesA(file)!=INVALID_FILE_ATTRIBUTES)return 1;
    cvxFileInqActive(active,sizeof active);if(*active)return 1;
    CHECK(cvxFileNewSingle(SESSION,VX_FILE_PART,VX_NORMAL_PART,NULL,NULL));
    CHECK(turn());
    CHECK(toothSpace());
#ifndef INTEGRAL_PINION
    CHECK(lightening());
    CHECK(keyway());
#endif
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSaveAs(nominal));
    svxSTEPData step={};
    CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&step));step.OutPut=0;
    CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,exchange,&step));
    CHECK(clearOwn());
    CHECK(cvxFileOpen(nominal));CHECK(measure("nominal"));CHECK(clearOwn());
    if(!CopyFileA(nominal,variant,TRUE))return 1;
    CHECK(cvxFileOpen(variant));
    svxVariable change={};
#ifdef INTEGRAL_PINION
    strcpy(change.Name,trialParameter);
    CHECK(cvxPartVarGet(&change));change.Value=trialLength;
#else
    strcpy(change.Name,"sBore");
    CHECK(cvxPartVarGet(&change));change.Value=trial_bore;
#endif
    change.Expression[0]=0;
    CHECK(cvxPartVarSet(1,&change,0));
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    CHECK(cvxFileSave(0));CHECK(clearOwn());
    CHECK(cvxFileOpen(variant));CHECK(measure("edited"));CHECK(clearOwn());
    CHECK(cvxFileOpen(nominal));CHECK(measure("restored"));CHECK(clearOwn());
    return 0;
}
