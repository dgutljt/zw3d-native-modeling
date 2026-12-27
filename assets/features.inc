// ZW3D SDK build, save and controlled readback for a single solid.
#ifndef FEATURE_BATCH
#include "feature_base.inc"
#include "part.h"
#endif

// Select a unique coaxial cylindrical face by radius and both axial limits.
static int markThread(const double* a) {
    int n=0,*bodies=nullptr,m=0,*faces=nullptr,selected=0;
    CHECK(cvxPartInqShapes(NULL,NULL,&n,&bodies));if(n!=1)return 1;
    CHECK(cvxPartInqShapeFaces(bodies[0],&m,&faces));
    ZwMemoryFree((void**)&bodies);
    for(int i=0;i<m;i++){
        svxBndBox box={};CHECK(cvxPartInqFaceBox(faces[i],&box));
        if(fabs(box.Z.min-a[0])>.002||fabs(box.Z.max-a[1])>.002)continue;
        svxSrfPrim surf={};CHECK(cvxPartInqFaceSrfPrim(faces[i],&surf));
        if(surf.srfType!=VX_SF_PRIM_CYL)continue;
        auto &c=surf.srfData.cyl;
        if(fabs(c.form.zz)<1.-1e-9||fabs(c.form.xt)>.002||fabs(c.form.yt)>.002||
           fabs(c.radius-a[2]/2)>.002)continue;
        if(selected){LOG("blocked\tambiguous thread face\n");return 1;}
        selected=faces[i];
    }
    if(faces)ZwMemoryFree((void**)&faces);
    if(!selected){LOG("blocked\tno thread face\n");return 1;}
    svxFlagExtThreadData t={};CHECK(cvxPartFlagExtThreadInit(&t));
    double inset=fmin(.2,(a[1]-a[0])/4);
    svxPoint hit={0,a[2]/2,a[4]?a[1]-inset:a[0]+inset};
    t.count=1;t.Faces=&hit;t.IdFaces=&selected;t.type[0]=t.size[0]=0;
    t.custom={a[2],0,a[3],1};t.isChamfer=0;t.LengthType=VX_FLAG_THREAD_DEPTH_FULL;
    int id=0;CHECK(cvxPartFlagExtThread(&t,&id));
    LOG("thread_mark\t%g\t%g\t%g\t%g\t%d\n",a[2],a[3],a[0],a[1],id);
    return 0;
}

static int radialBore(const Step& op) {
    const double *a=op.a;
    svxVariable v={};
    strcpy(v.Name,op.variable);v.Value=a[3]*2;
    v.type=VX_VAR_NUM;v.sub_type=VX_VAR_DST;v.unit_type=VX_UNIT_MILLIMETER;
    CHECK(cvxPartVarAdd(&v));
    svxMatrix plane={};plane.xx=plane.yy=plane.zz=1;plane.zt=a[2];
    int sk=0,circle=0;
    CHECK(cvxPartSkNew(&plane,&sk));
    svxPoint2 at={a[0],a[1]};
    CHECK(cvxSkCirRad(&at,a[3],&circle));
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
    bool radius=fabs(readback.Value-a[3])<1.e-6;
    if(!radius && fabs(readback.Value-a[3]*2)>1.e-6)return 1;
    char formula[64];snprintf(formula,sizeof formula,"%s%s",v.Name,radius?"/2":"");
    CHECK(cvxDimValMod(dim,formula));
    CHECK(cvxSkInqDimRefFlag(dim,&ref));if(ref)return 1;
    ZwEntityHandleFree(&ent);ZwEntityHandleFree(&dh);
    szwSketchGeometryConstraintData status={};int ok=0;
    CHECK(ZwSketchConstraintStatusGet(1,&ok,&status));
    LOG("driven\t%s\t%s\t%d\n",v.Name,formula,ok);
    ZwSketchConstraintStatusDataFree(&status); if(ok!=1)return 1;
    CHECK(cvxSkActivate(0,0));
    svxExtrudeData e={};CHECK(cvxPartExtrudeInit(&e));
    e.idProfile=sk;e.Combine=VX_BOOL_REMOVE;e.Start=0;e.End=a[4];
    int id=0;CHECK(cvxPartExtrude(&e,&id));
    return 0;
}
#include "spatial.inc"
static int executeStep(const Step& op,evxBoolType mode) {
    const double *a=op.a;
    int id=0;
    if(op.kind==1) {
        svxBoxData box={};CHECK(cvxPartBoxInit(&box));
        box.Center={a[0]+a[3]/2,a[1]+a[4]/2,a[2]+a[5]/2};
        box.X=a[3];box.Y=a[4];box.Z=a[5];box.Combine=mode;
        CHECK(cvxPartBox(&box,&id));
    } else if(op.kind==2) {
        svxCylData c={};CHECK(cvxPartCylInit(&c));
        c.Center={a[0],a[1],a[2]};c.Radius=a[3];c.Length=a[4];c.Combine=mode;
        if(a[5]!=0 || a[6]!=0 || a[7]!=1){
            c.useAxis=1;c.axis={{a[0],a[1],a[2]},{a[5],a[6],a[7]}};
        }
        CHECK(cvxPartCyl(&c,&id));
    } else if(op.kind==3) {
        int n=0,*ids=nullptr;CHECK(cvxPartInqFtrList(&n,&ids));
        if(n<1)return 1;
        int seed=ids[n-1];ZwMemoryFree((void**)&ids);
        svxPtnData pat={};CHECK(cvxPtnDataInit(VX_PATTERN_CIRCULAR,&pat));
        pat.deriveType=0;pat.relocateBase=0;
        auto &ring=pat.ptnData.circular;
        ring.axis={{a[2],a[3],0},{0,0,1}};ring.diameter=a[1];ring.useSecondDir=0;
        ring.num[0]=int(a[0]);ring.angle=360./a[0];
        svxPtnFtr pf={};pf.inpData=&pat;
        CHECK(cvxPartPatternFtr(1,&seed,&pf,&id));
    } else if(op.kind==4) {
        CHECK(radialBore(op));
    } else if(op.kind>=9 && op.kind<=12) {
        CHECK(spatialStep(op,mode));
    } else if(op.kind==8) {
        CHECK(markThread(a));
    } else if(op.kind==5 || op.kind==6 || op.kind==7 || op.kind==13) {
#ifdef SECTION_DRIVEN
        if(&op==sequence)return drivenRevolve(sectionDrivers,sectionEdges);
#endif
        svxMatrix plane={};
        // No axis in a legacy step: its zero-initialized arguments select world Z.
        const bool placed=op.kind==5 && (a[3]!=0. || a[4]!=0. || a[5]!=0.);
        if(placed){
            // Local (Z,r) maps to origin + Z*X + r*Y. A complete turn has no clocking.
            plane.xt=a[0];plane.yt=a[1];plane.zt=a[2];
            plane.xx=a[3];plane.xy=a[4];plane.xz=a[5];
            if(fabs(a[5])>.8){
                double n=sqrt(a[3]*a[3]+a[5]*a[5]);
                plane.yx=a[5]/n;plane.yz=-a[3]/n;
            }else{
                double n=sqrt(a[3]*a[3]+a[4]*a[4]);
                plane.yx=-a[4]/n;plane.yy=a[3]/n;
            }
            plane.zx=plane.xy*plane.yz-plane.xz*plane.yy;
            plane.zy=plane.xz*plane.yx-plane.xx*plane.yz;
            plane.zz=plane.xx*plane.yy-plane.xy*plane.yx;
        }
        else if(op.kind==5)plane.xz=plane.yx=plane.zy=1;
        else if(op.kind==13){
            plane.xx=1;plane.yz=a[3];plane.zy=-a[3];
            plane.xt=a[0];plane.yt=a[1];plane.zt=a[2];
        }
        else{plane.xx=plane.yy=plane.zz=1;plane.zt=a[0];}
        int sk=0;CHECK(cvxPartSkNew(&plane,&sk));
        for(int i=0;i<op.count;i++){
            const CutPoint &p=loopPoints[op.first+i],&q=loopPoints[op.first+(i+1)%op.count];
            svxPoint2 u={p.x,p.y},v={q.x,q.y},m={p.m,p.n};
            if(op.kind==7) { CHECK(cvxSkCirRad(&u,a[2],&id)); }
            else if(p.arc) { CHECK(cvxSkArc3pt(&u,&v,&m,&id)); }
            else { CHECK(cvxSkLine2pt(&u,&v,&id)); }
        }
        CHECK(cvxSkActivate(0,0));
        if(op.kind==5 || op.kind==13){
            svxRevolveData rev={};CHECK(cvxPartRevolveInit(&rev));
            rev.idProfile=sk;rev.Combine=mode;rev.Start=0;rev.End=360;rev.Axis={{0,0,0},{0,0,1}};
            if(placed)rev.Axis={{a[0],a[1],a[2]},{a[3],a[4],a[5]}};
            else if(op.kind==13)rev.Axis={{a[0],a[1],a[2]},{0,0,1}};
            CHECK(cvxPartRevolve(&rev,&id));
        } else {
            svxExtrudeData e={};CHECK(cvxPartExtrudeInit(&e));
            e.idProfile=sk;e.Combine=mode;e.Start=0;e.End=a[1];
            CHECK(cvxPartExtrude(&e,&id));
        }
    } else return 1;
    return 0;
}
static int oneBody(svxBndBox& box,double& vol){
    int count=0,*ids=nullptr;CHECK(cvxPartInqShapes(NULL,NULL,&count,&ids));
    if(count!=1) {LOG("bodies\t%d\n",count);return 1;}
    int id=ids[0];ZwMemoryFree((void**)&ids);
    svxMassProp mass={};CHECK(cvxPartInqShapeMass(id,0.,&mass));
    vol=mass.Volume;
    CHECK(cvxPartInqShapeBox(id,NULL,&box));return !(vol>0.);
}
static int applyMaterial(){
    svxAttribute a={};if(strlen(partMaterial)>=sizeof a.data)return 1;
    strcpy(a.data,partMaterial);CHECK(cvxPartAtItemSet(VX_AT_MATERIAL,&a));
    return 0;
}
static constexpr int stepCount=sizeof sequence/sizeof sequence[0];
static int readShape(const char *stage,int completed=0){
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    int n=0,*ids=nullptr;CHECK(cvxPartInqFtrList(&n,&ids));
    for(int i=0;i<n;++i){
        vxName type={};char state=-1;
        CHECK(cvxPartInqFtrTemplate(ids[i],type));CHECK(cvxPartInqFtrRegenStat(ids[i],&state));
        if(!completed||state)LOG("feature\t%s\t%d\t%s\t%d\n",stage,ids[i],type,(int)state);
        if(state)return 1;
#ifdef ZW_QUERY_FIELDS
        if(!strcmp(stage,"nominal")) probeFeatureFields(ids[i],i+1,type,stage);
#endif
    }
    if(ids)ZwMemoryFree((void**)&ids);
    int links=0;szwPartLinkManagerFileData* data=nullptr;
    CHECK(ZwLinkManagerFileListGet(ZW_LINK_MANAGER_ALL,&links,&data));if(links)return 1;
    svxAttribute material={};CHECK(cvxPartAtItemGet(VX_AT_MATERIAL,&material));
    if(strcmp(material.data,partMaterial))return 1;
#ifdef SECTION_DRIVEN
    for(const auto& d:sectionDrivers){
        svxVariable var={};strcpy(var.Name,d.key);
        CHECK(cvxPartVarGet(&var));
        if(completed&&!(fabs(var.Value-d.value)<=1.e-7))return 1;
        if(!completed)LOG("parameter\t%s\t%s\t%.15g\n",stage,var.Name,var.Value);
    }
#endif
    for(int j=0;j<(completed?completed:stepCount);++j){
        const Step& op=sequence[j];if(op.kind!=4)continue;
        svxVariable var={};strcpy(var.Name,op.variable);
        CHECK(cvxPartVarGet(&var));
        if(completed&&!(fabs(var.Value-op.a[3]*2)<=1.e-7))return 1;
        if(!completed)LOG("parameter\t%s\t%s\t%.15g\n",stage,var.Name,var.Value);
    }
    double v=0;svxBndBox b={};CHECK(oneBody(b,v));
    if(completed){
        if(n<completed)return 1;
        const double observed[]={double(n),v,b.X.min,b.Y.min,b.Z.min,b.X.max,b.Y.max,b.Z.max};
        for(double x:observed)if(!isfinite(x))return 1;
#ifdef ZW_RESUME_SHAPE
        if(!strcmp(stage,"resumed")){
            const double expected[]=ZW_RESUME_SHAPE;
            static_assert(sizeof expected==sizeof observed,"Incomplete saved shape");
            if(n!=expected[0]||fabs(v-expected[1])>fmax(1.e-5,fabs(expected[1])*1.e-7))return 1;
            for(int k=2;k<8;k++)if(fabs(observed[k]-expected[k])>1.e-4)return 1;
        }
#endif
        LOG("%s\t%d\t%d\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\n",stage,completed,n,v,b.X.min,b.Y.min,b.Z.min,b.X.max,b.Y.max,b.Z.max);
        return 0;
    }
    LOG("solid\t%s\t%d\t%s\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\n",stage,n,material.data,v,b.X.min,b.Y.min,b.Z.min,b.X.max,b.Y.max,b.Z.max);
    return 0;
}
static int task(){
    vxLongPath prt={},step={},trial={};
    if(snprintf(prt,sizeof prt,"%s\\pack\\%s.Z3PRT",work,partStem)>=(int)sizeof prt ||
       snprintf(step,sizeof step,"%s\\pack\\%s.stp",work,partStem)>=(int)sizeof step ||
       snprintf(trial,sizeof trial,"%s\\trial\\FeatureTest.Z3PRT",work)>=(int)sizeof trial)return 1;
    const char* names[]={prt,step,trial};
    for(const auto path:names)if(GetFileAttributesA(path)!=INVALID_FILE_ATTRIBUTES)return 1;
    int i=0;double volume=0;
#ifdef ZW_RESUME_AT
    static_assert(ZW_RESUME_AT>0&&ZW_RESUME_AT<stepCount,"Invalid checkpoint");
    i=ZW_RESUME_AT;
    CHECK(openCheckpoint(i,false));
    CHECK(readShape("resumed",i));
#else
    CHECK(cvxFileNewSingle(SESSION,VX_FILE_PART,VX_NORMAL_PART,NULL,NULL));
#endif
    while(i<stepCount){
        const Step& op=sequence[i];
        LOG("building\t%d\t%d\n",i,op.kind);
        CHECK(executeStep(op,i?(op.cut?VX_BOOL_REMOVE:VX_BOOL_ADD):VX_BOOL_NONE));
#ifdef MEASURE_AT_END
        int bodies=0,*shapeIds=nullptr;
        CHECK(cvxPartInqShapes(NULL,NULL,&bodies,&shapeIds));
        if(shapeIds)ZwMemoryFree((void**)&shapeIds);
        if(bodies!=1){LOG("bodies\t%d\n",bodies);return 1;}
        LOG("built\t%d\n",i);
#else
        svxBndBox b={};CHECK(oneBody(b,volume));
        LOG("step\t%d\t%.15g\n",i,volume);
#endif
        ++i;
#ifdef ZW_SAVE_EVERY
        static_assert(ZW_SAVE_EVERY>0,"Invalid checkpoint interval");
        if(i<stepCount&&i%ZW_SAVE_EVERY==0){
            CHECK(applyMaterial());
            CHECK(openCheckpoint(i,true));
            CHECK(readShape("checkpoint",i));
        }
#endif
    }
#ifdef MEASURE_AT_END
    svxBndBox b={};CHECK(oneBody(b,volume));LOG("step\t%d\t%.15g\n",i-1,volume);
#endif
    CHECK(applyMaterial());
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSaveAs(prt));
#ifndef ZW_SKIP_STEP
    svxSTEPData s={};CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&s));s.OutPut=0;
    s.ExcludeGeom |= VX_EXCLUDE_CURVE; // Exclude standalone construction wires from the part export.
    CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,step,&s));
#endif
    CHECK(clearOwn());
    CHECK(cvxFileOpen(prt));CHECK(readShape("nominal"));CHECK(clearOwn());
    if(*trialName){
        if(!CopyFileA(prt,trial,TRUE))return 1;
        CHECK(cvxFileOpen(trial));svxVariable v={};strcpy(v.Name,trialName);
        CHECK(cvxPartVarGet(&v));v.Value=trialValue;v.Expression[0]=0;
        CHECK(cvxPartVarSet(1,&v,0));CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
        CHECK(cvxFileSave(0));CHECK(clearOwn());
        CHECK(cvxFileOpen(trial));CHECK(readShape("edited"));CHECK(clearOwn());
        CHECK(cvxFileOpen(prt));CHECK(readShape("restored"));CHECK(clearOwn());
    }
    return 0;
}
