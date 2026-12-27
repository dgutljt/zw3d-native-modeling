// A stepped meridian cut around a line in its own sketch.  The axis and
// both walls move together when pcd changes; the array only rotates the cut.
#pragma once
#include "zwapi_cmd_shape.h"
#include "zwapi_part_history.h"

static int ring83(){
    if(holeCount<3 || !(cboreDepth>0 && cboreDepth<plateT &&
                         cboreD>holeD && holeD>0 && pcd>cboreD))return 1;
    const double a=angleDeg*0.017453292519943295, c=cos(a), s=sin(a);
    const double r=pcd*.5, rb=r+holeD*.5, rc=r+cboreD*.5, floorZ=plateT-cboreDepth;
    // Local X is the part's +Z, local Y is radial at the first hole.
    svxMatrix frame={};
    frame.xz=1;
    frame.yx=c;frame.yy=s;
    frame.zx=-s;frame.zy=c;
    const SectionEdge profile[]={
        {0,      r,  "",                  "pcd/2",         ""},
        {0,      rb, "",                  "(pcd+holeD)/2", ""},
        {floorZ, rb, "plateT-cboreDepth", "",              ""},
        {floorZ, rc, "",                  "(pcd+cboreD)/2",""},
        {plateT, rc, "plateT",            "",              ""},
        {plateT, r,  "",                  "",              ""}
    };
    constexpr int n=sizeof profile / sizeof profile[0];
    int sk=0,ids[n]={},base=0;
    CHECK(cvxPartSkNew(&frame,&sk));
    for(int i=0;i<n;i++){
        const auto &p=profile[i], &q=profile[(i+1)%n];
        svxPoint2 from={p.z,p.r},to={q.z,q.r};
        CHECK(cvxSkLine2pt(&from,&to,&ids[i]));
    }
    CHECK(cvxSkAutoAddCoinCons(-1));
    svxPoint2 zero={0,0};
    CHECK(cvxSkPnt(&zero,&base));
    svxConsGeom g={};
    g.idEntity=base;g.critPnt=VX_NO_POINT;
    CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,0,1,&g,NULL,NULL));
    for(int i=0;i<n;i++){
        g.idEntity=ids[i];
        const bool vertical=profile[i].z==profile[(i+1)%n].z;
        CHECK(cvxSkAddGeomCons(vertical?VX_SK_CONS_VER:VX_SK_CONS_HOR,0,1,&g,NULL,NULL));
    }
    // The back face of the plate is z=0. Anchor just this coordinate.
    g.idEntity=ids[0];g.critPnt=VX_START_POINT;
    CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,VX_SK_CONS_X_COORD_CONS,1,&g,NULL,NULL));
    CHECK(sectionStatus(false));
    szwSketchDimensionPoint origin={};
    CHECK(ZwEntityIdTransfer(1,&base,&origin.entityHandle));
    origin.pointType=ZW_SKETCH_DIMENSION_START_POINT;
    for(int i=0;i<n;i++){
        const auto &p=profile[i];
        if(!*p.dz && !*p.dr)continue;
        szwSketchDimensionPoint point={};
        int result=ZwEntityIdTransfer(1,&ids[i],&point.entityHandle);
        point.pointType=ZW_SKETCH_DIMENSION_START_POINT;
        const int axis=*p.dr?1:0;
        const char *formula=axis?p.dr:p.dz;
        if(!result){
            result=sectionDimension(p,i,axis,formula,origin,point,false);
            ZwEntityHandleFree(&point.entityHandle);
        }
        LOG("ring_dimension\t%d\t%s\t%d\n",i,formula,result);
        if(result){
            ZwEntityHandleFree(&origin.entityHandle);
            return 1;
        }
    }
    ZwEntityHandleFree(&origin.entityHandle);
    CHECK(sectionStatus(true));
    CHECK(cvxSkActivate(0,0));
    svxRevolveData rev={};
    CHECK(cvxPartRevolveInit(&rev));
    rev.idProfile=sk;rev.Combine=VX_BOOL_REMOVE;rev.Start=0;rev.End=360;
    rev.Axis={{r*c,r*s,0},{0,0,-1}};
    rev.idParent=sk;rev.idAxis=ids[n-1];
    LOG("ring_axis\t%d\t%d\t%.15g\t%.15g\n",sk,rev.idAxis,r*c,r*s);
    int shape=0;
    CHECK(cvxPartRevolve(&rev,&shape));
    // cvxPartRevolve's output is a shape, never a seed feature ID.
    int count=0,*features=NULL;
    CHECK(cvxPartInqFtrList(&count,&features));
    int seed=count>0 && features ? features[count-1] : 0;
    if(features)ZwMemoryFree((void**)&features);
    if(seed<=0)return 1;
    svxPtnData pat={};
    CHECK(cvxPtnDataInit(VX_PATTERN_CIRCULAR,&pat));
    pat.deriveType=0;pat.relocateBase=0;
    auto &ring=pat.ptnData.circular;
    ring.axis={{0,0,0},{0,0,1}};ring.diameter=pcd;
    ring.useSecondDir=0;ring.num[0]=holeCount;ring.angle=360./holeCount;
    svxPtnFtr request={};request.inpData=&pat;
    int pattern=0;
    CHECK(cvxPartPatternFtr(1,&seed,&request,&pattern));
    LOG("ring_pattern\t%d\t%d\t%d\t%.15g\t%.15g\n",seed,pattern,holeCount,pcd,angleDeg);
    return 0;
}
