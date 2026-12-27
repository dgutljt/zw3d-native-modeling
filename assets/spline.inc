// Reuse the constrained meridian of a turned blank, then cut one space and pattern it.
#define task unusedPlainTurn
#include "turn.inc"
#undef task

static int slotPattern() {
    svxMatrix plane={};
    plane.xx=plane.yy=plane.zz=1;
    plane.zt=-1;
    int sketch=0, id=0;
    CHECK(cvxPartSkNew(&plane,&sketch));
    for(int j=0;j<4;j++) {
        svxPoint2 a={profile[j][0],profile[j][1]};
        svxPoint2 b={profile[(j+1)%4][0],profile[(j+1)%4][1]};
        svxPoint2 mid={profile[j][2],profile[j][3]};
        if(j==1 || j==3){CHECK(cvxSkArc3pt(&a,&b,&mid,&id));}
        else {CHECK(cvxSkLine2pt(&a,&b,&id));}
    }
    CHECK(cvxSkAutoAddCoinCons(-1));
    CHECK(cvxSkActivate(0,0));
    svxExtrudeData cut={};
    CHECK(cvxPartExtrudeInit(&cut));
    cut.idProfile=sketch; cut.Combine=VX_BOOL_REMOVE;
    cut.Start=0; cut.End=cutLength; cut.CapType=VX_END_CAP_BOTH;
    CHECK(cvxPartExtrude(&cut,&id));
    int nf=0,*ids=NULL;
    CHECK(cvxPartInqFtrList(&nf,&ids));
    if(nf<2)return 1;
    int seed=ids[nf-1];ZwMemoryFree((void**)&ids);
    svxPtnData pattern={};
    CHECK(cvxPtnDataInit(VX_PATTERN_CIRCULAR,&pattern));
    pattern.deriveType=0; pattern.relocateBase=0;
    auto &ring=pattern.ptnData.circular;
    ring.axis={{0,0,0},{0,0,1}}; ring.diameter=pitchDiameter;
    ring.useSecondDir=0;ring.num[0]=teeth;ring.angle=360./teeth;
    svxPtnFtr pf={};pf.inpData=&pattern;
    CHECK(cvxPartPatternFtr(1,&seed,&pf,&id));
    LOG("spline\t%s\t%d\t%d\t%d\n",stem,teeth,seed,id);
    return 0;
}

static int readSpline(const char *stage) {
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    int count=0,*ids=NULL;
    CHECK(cvxPartInqShapes(NULL,NULL,&count,&ids));if(count!=1)return 1;
    svxBndBox box={};svxMassProp mass={};
    CHECK(cvxPartInqShapeMass(ids[0],0.,&mass));
    CHECK(cvxPartInqShapeBox(ids[0],NULL,&box));
    ZwMemoryFree((void**)&ids);
    svxAttribute attr={};
    CHECK(cvxPartAtItemGet(VX_AT_MATERIAL,&attr));
    CHECK(cvxPartInqFtrList(&count,&ids));
    for(int j=0;j<count;j++) {
        char state=-1;vxName kind={};
        CHECK(cvxPartInqFtrRegenStat(ids[j],&state));if(state)return 1;
        CHECK(cvxPartInqFtrTemplate(ids[j],kind));
        LOG("feature\t%s\t%s\n",stage,kind);
    }
    ZwMemoryFree((void**)&ids);
    LOG("splineBody\t%s\t%d\t%.15g\t%.15g\t%.15g\t%s\n",
        stage,count,box.Z.min,box.Z.max,mass.Volume,attr.data);
    for(auto &d:drivers) {
        svxVariable v={};strcpy(v.Name,d.key);
        CHECK(cvxPartVarGet(&v));
        LOG("driver\t%s\t%s\t%.15g\n",stage,v.Name,v.Value);
    }
    int links=0;szwPartLinkManagerFileData *linked=NULL;
    CHECK(ZwLinkManagerFileListGet(ZW_LINK_MANAGER_ALL,&links,&linked));
    return links!=0;
}

static int task() {
    vxLongPath prt={},step={},trial={};
    if(snprintf(prt,sizeof prt,"%s\\pack\\%s.Z3PRT",work,stem)>=(int)sizeof prt||
       snprintf(step,sizeof step,"%s\\pack\\%s.stp",work,stem)>=(int)sizeof step||
       snprintf(trial,sizeof trial,"%s\\trial\\Variant.Z3PRT",work)>=(int)sizeof trial)return 1;
    const char *out[]={prt,step,trial};
    for(auto file:out)if(GetFileAttributesA(file)!=INVALID_FILE_ATTRIBUTES)return 1;
    CHECK(cvxFileNewSingle(SESSION,VX_FILE_PART,VX_NORMAL_PART,NULL,NULL));
    CHECK(turn());
    CHECK(slotPattern());
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSaveAs(prt));
    svxSTEPData st={};CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&st));st.OutPut=0;
    CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,step,&st));
    CHECK(clearOwn());
    CHECK(cvxFileOpen(prt));CHECK(readSpline("nominal"));CHECK(clearOwn());
    if(!CopyFileA(prt,trial,TRUE))return 1;
    CHECK(cvxFileOpen(trial));
    svxVariable length={};strcpy(length.Name,"sLen1");
    CHECK(cvxPartVarGet(&length));length.Value=trial_width;length.Expression[0]=0;
    CHECK(cvxPartVarSet(1,&length,0));
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    CHECK(cvxFileSave(0));CHECK(clearOwn());
    CHECK(cvxFileOpen(trial));CHECK(readSpline("edited"));CHECK(clearOwn());
    CHECK(cvxFileOpen(prt));CHECK(readSpline("restored"));CHECK(clearOwn());
    return 0;
}
