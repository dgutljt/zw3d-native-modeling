// Rectangular plate centered on XY, bottom Z=0. The disk command's isolated
// open, edit, regen and reopen path is shared. No retained entity ids.
#pragma once
#define ZW_QUERY_FIELDS
#include "feature_fields.inc"
#undef ZW_QUERY_FIELDS

static int section83() {
    for(const auto& d:drivers83) {
        svxVariable v={};
        if(strlen(d.key)>=sizeof v.Name)return 1;
        strcpy(v.Name,d.key);
        v.Value=d.value;
        v.type=VX_VAR_NUM;v.sub_type=VX_VAR_DST;v.unit_type=VX_UNIT_MILLIMETER;
        CHECK(cvxPartVarAdd(&v));
    }
    svxMatrix plane={};plane.xx=plane.yy=plane.zz=1;
    int sk=0,lines[4]={},base=0;
    CHECK(cvxPartSkNew(&plane,&sk));
    const SectionEdge corners[]={
        {-plateL/2,-plateW/2,"plateL/2","plateW/2",""},
        { plateL/2,-plateW/2,"","",""},
        { plateL/2, plateW/2,"plateL/2","plateW/2",""},
        {-plateL/2, plateW/2,"","",""}
    };
    for(int i=0;i<4;i++) {
        const auto& a=corners[i];const auto& b=corners[(i+1)%4];
        svxPoint2 start={a.z,a.r},end={b.z,b.r};
        CHECK(cvxSkLine2pt(&start,&end,&lines[i]));
    }
    CHECK(cvxSkAutoAddCoinCons(-1));
    svxPoint2 zero={0,0};
    CHECK(cvxSkPnt(&zero,&base));
    svxConsGeom g={};g.idEntity=base;g.critPnt=VX_NO_POINT;
    CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,0,1,&g,NULL,NULL));
    for(int i=0;i<4;i++) {
        g.idEntity=lines[i];
        CHECK(cvxSkAddGeomCons((i%2)?VX_SK_CONS_VER:VX_SK_CONS_HOR,0,1,&g,NULL,NULL));
    }
    CHECK(sectionStatus(false));
    szwSketchDimensionPoint origin={};
    CHECK(ZwEntityIdTransfer(1,&base,&origin.entityHandle));
    origin.pointType=ZW_SKETCH_DIMENSION_START_POINT;
    for(int i=0;i<4;i+=2) {
        szwSketchDimensionPoint pt={};
        CHECK(ZwEntityIdTransfer(1,&lines[i],&pt.entityHandle));
        pt.pointType=ZW_SKETCH_DIMENSION_START_POINT;
        const auto& p=corners[i];
        int rc=sectionDimension(p,i,0,p.dz,origin,pt,false);
        if(!rc)rc=sectionDimension(p,i,1,p.dr,origin,pt,false);
        ZwEntityHandleFree(&pt.entityHandle);
        if(rc){ZwEntityHandleFree(&origin.entityHandle);return 1;}
    }
    ZwEntityHandleFree(&origin.entityHandle);
    CHECK(sectionStatus(true));
    CHECK(cvxSkActivate(0,0));
    svxExtrudeData e={};CHECK(cvxPartExtrudeInit(&e));
    e.idProfile=sk;e.Combine=VX_BOOL_NONE;e.Start=0;e.End=plateT;
    int shape=0;
    CHECK(cvxPartExtrude(&e,&shape));
    return 0;
}

// Only the newly created first extrusion may be addressed. Its shape id
// is not a history id. Reacquire the live template and field from history.
static int plateDepth90() {
    int n=0,*ids=nullptr;
    CHECK(cvxPartInqFtrList(&n,&ids));
    struct Guard{int* p;~Guard(){if(p)ZwMemoryFree((void**)&p);}} guard{ids};
    int matches=0,id=0;
    for(int i=0;i<n;i++) {
        vxName t={};
        CHECK(cvxPartInqFtrTemplate(ids[i],t));
        LOG("plate_history\t%d\t%s\n",i+1,t);
        if(fieldKind(t)!=1)continue;
        id=ids[i];++matches;
        probeFeatureFields(id,i+1,t,"depth");
    }
    if(matches!=1)return 1;
    vxLongName name={};CHECK(cvxEntName(id,name,sizeof name));
    if(!*name||strpbrk(name,"<>:\n\r\t"))return 1;
    for(int i=0;i<n;i++){
        if(ids[i]==id)continue;
        vxLongName other={};
        if(!cvxEntName(ids[i],other,sizeof other)&&!strcmp(other,name))return 1;
    }
    FieldSnapshot data;CHECK(data.read(id));
    if(data.fallback)return 1;
    int key=0;matches=0;
    svxData depth={};
    for(int i=0;i<data.n;i++) {
        const auto& f=data.fields[i];
        if(!fieldLiteral(f)||fabs(f.fld_data->Num-plateT)>1e-7)continue;
        key=f.fld_id;depth=*f.fld_data;++matches;
    }
    if(matches!=1||key<=0)return 1;
    depth.NumType=VX_DST;
    strcpy(depth.Text,"plateT");
    LOG("plate_bind_data\t%s\t%d\t%s\n",name,key,depth.Text);
    CHECK(cvxDataSet(data.id,key,&depth));
    CHECK(cvxDataToFeature(data.id,id,1));
    return 0;
}

#if PLATE90_HOLES > 0
static int plateBoreDiameter90(szwEntityHandle circle,double diameter,const char* key) {
    int n=0,*ids=nullptr;
    CHECK(cvxSkInqDim(&n,&ids));
    szwEntityHandle dim={};
    if(n==1 && ids) {
        const int rc=ZwEntityIdTransfer(1,ids,&dim);
        ZwMemoryFree((void**)&ids);
        if(rc)return 1;
    } else {
        if(ids)ZwMemoryFree((void**)&ids);
        if(n!=0)return 1;
        CHECK(ZwSketchRadialDimensionCreate(ZW_SKETCH_RADIAL_DIMENSION,circle,nullptr,
                                            zwInvalidDimensionValue,&dim));
    }
    int id=0;
    CHECK(ZwEntityIdGet(1,&dim,&id));
    svxVariable current={};
    CHECK(cvxDimInqVar(id,&current));
    const bool radial=fabs(current.Value-diameter/2)<1e-6;
    if(!radial && fabs(current.Value-diameter)>1e-6)return 1;
    char expr[64]={};snprintf(expr,sizeof expr,"%s%s",key,radial?"/2":"");
    LOG("plate_hole_dimension\t%s\t%.16g\n",expr,current.Value);
    int rc=sectionBind(&dim,expr);
    ZwEntityHandleFree(&dim);
    return rc;
}

// Independent XY sketch at the bottom face. The end condition is through all,
// never a numerical distance that can become a blind hole after a thickness edit.
static int plateBore90(double x,double y,double d,const char* xExpr,const char* yExpr,const char* key) {
    svxMatrix plane={};plane.xx=plane.yy=plane.zz=1;
    int sk=0,base=0,datum=0,circle=0;
    CHECK(cvxPartSkNew(&plane,&sk));
    svxPoint2 center={x,y},zero={0,0},lower={-plateL/2,-plateW/2};
    CHECK(cvxSkCirRad(&center,d/2,&circle));
    CHECK(cvxSkPnt(&zero,&base));
    CHECK(cvxSkPnt(&lower,&datum));
    svxConsGeom g={};g.idEntity=base;g.critPnt=VX_NO_POINT;
    CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,0,1,&g,NULL,NULL));
    CHECK(sectionStatus(false));
    szwSketchDimensionPoint origin={},corner={},pt={};
    CHECK(ZwEntityIdTransfer(1,&base,&origin.entityHandle));
    CHECK(ZwEntityIdTransfer(1,&datum,&corner.entityHandle));
    CHECK(ZwEntityIdTransfer(1,&circle,&pt.entityHandle));
    origin.pointType=ZW_SKETCH_DIMENSION_START_POINT;
    corner.pointType=ZW_SKETCH_DIMENSION_START_POINT;
    pt.pointType=ZW_SKETCH_DIMENSION_ARC_CENTER;
    // Signed hole coordinates are measured from the plate center. Use the
    // moving lower-left corner to keep driving sketch distances positive.
    const SectionEdge a={-plateL/2,-plateW/2,"plateL/2","plateW/2",""};
    const SectionEdge c={x,y,xExpr,yExpr,""};
    int rc=plateBoreDiameter90(pt.entityHandle,d,key);
    if(!rc)rc=sectionDimension(a,0,0,a.dz,origin,corner,false);
    if(!rc)rc=sectionDimension(a,0,1,a.dr,origin,corner,false);
    if(!rc)rc=sectionDimension(c,1,0,c.dz,corner,pt,false);
    if(!rc)rc=sectionDimension(c,1,1,c.dr,corner,pt,false);
    ZwEntityHandleFree(&origin.entityHandle);
    ZwEntityHandleFree(&corner.entityHandle);
    ZwEntityHandleFree(&pt.entityHandle);
    if(rc)return 1;
    CHECK(sectionStatus(true));
    CHECK(cvxSkActivate(0,0));
    svxExtrudeData cut={};CHECK(cvxPartExtrudeInit(&cut));
    cut.idProfile=sk;cut.Combine=VX_BOOL_REMOVE;cut.Start=0;
    cut.EndType=VX_BY_THROUGH_ALL;
    int shape=0;
    CHECK(cvxPartExtrude(&cut,&shape));
    return 0;
}
#endif

static int ring83() {
    CHECK(plateDepth90());
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
#if PLATE90_HOLES > 0
    CHECK(plateBore90(holeX,holeY,holeD,"plateL/2+holeX","plateW/2+holeY","holeD"));
#endif
#if PLATE90_HOLES > 1
    CHECK(plateBore90(hole2X,hole2Y,hole2D,"plateL/2+hole2X","plateW/2+hole2Y","hole2D"));
#endif
    return 0;
}
