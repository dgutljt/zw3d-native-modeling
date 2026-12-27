// First feature only: fully constrain a planar contour in the supplied sketch frame.
#pragma once
#include "zwapi_entity.h"
#include "zwapi_sketch_dimension.h"
#include "zwapi_sketch_constraint.h"

struct SectionDriver { const char* key; double value; };
struct SectionEdge { double z,r; const char *dz,*dr,*fillet; };

static int sectionStatus(bool final) {
    szwSketchGeometryConstraintData d={};
    int state=-1;
    CHECK(ZwSketchConstraintStatusGet(1,&state,&d));
    const int well=d.countWellDefined, under=d.countUnderDefined, over=d.countOverDefined;
    CHECK(ZwSketchConstraintStatusDataFree(&d));
    if(!final)return 0; // This first solve creates the SDK's automatic arc dimensions.
    LOG("section_constraint\t%d\t%d\t%d\t%d\n",state,well,under,over);
    return state!=1 || !well || under || over;
}

static int sectionBind(szwEntityHandle* handle,const char* key) {
    int did=0,ref=-1;
    CHECK(ZwEntityIdGet(1,handle,&did));
    CHECK(cvxSkInqDimRefFlag(did,&ref));
    if(ref) {
        CHECK(ZwSketchDimensionReferenceStateSet(1,handle,0));
        CHECK(cvxSkInqDimRefFlag(did,&ref));
        if(ref)return 1;
    }
    char expression[256];
    if(strlen(key)>=sizeof expression)return 1;
    strcpy(expression,key);
    CHECK(cvxDimValMod(did,expression));
    return 0;
}

static int sectionDimension(const SectionEdge& edge,int i,int axis,const char* key,
                            szwSketchDimensionPoint origin,szwSketchDimensionPoint pt,bool autoArc) {
    if(axis==2 && autoArc) {
        int count=0;
        szwEntityHandle* dims=NULL;
        CHECK(ZwSketchGeometryDimensionListGet(pt.entityHandle,&count,&dims));
        int result=(count==1 && dims) ? sectionBind(dims,key) : 1;
        if(dims)CHECK(ZwEntityHandleListFree(count,&dims));
        return result;
    }
    szwEntityHandle dim={};
    if(axis==2) {
        CHECK(ZwSketchRadialDimensionCreate(ZW_SKETCH_RADIAL_DIMENSION,pt.entityHandle,
                                            NULL,zwInvalidDimensionValue,&dim));
    } else {
        szwPoint2 pos=axis ? szwPoint2{edge.z+(i%2?6.:-6.),edge.r/2}
                           : szwPoint2{edge.z/2,58.+(i%9)*7};
        CHECK(ZwSketchLinearDimensionCreate(axis?ZW_SKETCH_LINEAR_VERTICAL:ZW_SKETCH_LINEAR_HORIZONTAL,
                                             origin,pt,&pos,zwInvalidDimensionValue,&dim));
    }
    int result=sectionBind(&dim,key);
    ZwEntityHandleFree(&dim);
    return result;
}

template <size_t M,size_t N>
static int drivenSketch(const SectionDriver (&values)[M], const SectionEdge (&edges)[N],
                        svxMatrix plane,int& sketch) {
    constexpr int n=(int)N;
    for(const auto& item:values) {
        svxVariable v={};
        if(strlen(item.key)>=sizeof v.Name)return 1;
        strcpy(v.Name,item.key);
        v.type=VX_VAR_NUM;v.sub_type=VX_VAR_DST;v.unit_type=VX_UNIT_MILLIMETER;
        v.Value=item.value;
        if(fabs(v.Value-round(v.Value*1000)/1000)>1e-8)
            snprintf(v.Expression,sizeof v.Expression,"%.13f",v.Value);
        CHECK(cvxPartVarAdd(&v));
    }
    int ids[N]={},arcs=0;
    CHECK(cvxPartSkNew(&plane,&sketch));
    for(int i=0;i<n;i++) {
        const auto &a=edges[i], &b=edges[(i+1)%n];
        svxPoint2 start={a.z,a.r},end={b.z,b.r};
        if(*a.fillet) {
            ++arcs;
            const bool vertical=edges[(i+n-1)%n].z==a.z;
            const double z=vertical?b.z:a.z,r=vertical?a.r:b.r;
            svxPoint2 mid={z+(a.z+b.z-2*z)*sqrt(.5),r+(a.r+b.r-2*r)*sqrt(.5)};
            CHECK(cvxSkArc3pt(&start,&end,&mid,&ids[i]));
        } else CHECK(cvxSkLine2pt(&start,&end,&ids[i]));
    }
    CHECK(cvxSkAutoAddCoinCons(-1));
    svxPoint2 zero={0,0};
    int base=0;
    CHECK(cvxSkPnt(&zero,&base));
    svxConsGeom g[2]={};
    g[0].idEntity=base;g[0].critPnt=VX_NO_POINT;
    CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,0,1,g,NULL,NULL));
    for(int i=0;i<n;i++) {
        const auto &a=edges[i], &b=edges[(i+1)%n];
        g[0].idEntity=ids[i];g[0].critPnt=VX_NO_POINT;
        if(*a.fillet) {
            g[1].idEntity=ids[i];g[1].critPnt=VX_NO_POINT;
            for(int j=-1;j<=1;j+=2) {
                g[0].idEntity=ids[(i+n+j)%n];
                CHECK(cvxSkAddGeomCons(VX_SK_CONS_TANG,0,2,g,NULL,NULL));
            }
            continue;
        }
        if(a.z==b.z || a.r==b.r)
            CHECK(cvxSkAddGeomCons(a.z==b.z?VX_SK_CONS_VER:VX_SK_CONS_HOR,0,1,g,NULL,NULL));
        g[0].critPnt=VX_START_POINT;
        if(*a.dz=='0')CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,VX_SK_CONS_X_COORD_CONS,1,g,NULL,NULL));
        if(*a.dr=='0')CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,VX_SK_CONS_Y_COORD_CONS,1,g,NULL,NULL));
    }
    CHECK(sectionStatus(false));
    szwSketchDimensionPoint origin={};
    CHECK(ZwEntityIdTransfer(1,&base,&origin.entityHandle));
    origin.pointType=ZW_SKETCH_DIMENSION_START_POINT;
    int pre=0,*existing=NULL;
    if(arcs) {
        CHECK(cvxSkInqDim(&pre,&existing));
        if(existing)ZwMemoryFree((void**)&existing);
    }
    for(int i=0;i<n;i++) {
        const auto& edge=edges[i];
        szwSketchDimensionPoint pt={};
        CHECK(ZwEntityIdTransfer(1,&ids[i],&pt.entityHandle));
        pt.pointType=ZW_SKETCH_DIMENSION_START_POINT;
        const char* keys[]={edge.dz,edge.dr,edge.fillet};
        for(int axis=0;axis<3;axis++) {
            const char* key=keys[axis];
            if(!*key || *key=='0')continue;
            if(sectionDimension(edge,i,axis,key,origin,pt,pre>0)) {
                LOG("section_dimension_failed\t%d\t%s\n",i,key);
                ZwEntityHandleFree(&pt.entityHandle);
                ZwEntityHandleFree(&origin.entityHandle);
                return 1;
            }
        }
        ZwEntityHandleFree(&pt.entityHandle);
    }
    ZwEntityHandleFree(&origin.entityHandle);
    CHECK(sectionStatus(true));
    CHECK(cvxSkActivate(0,0));
    return 0;
}

template <size_t M,size_t N>
static int drivenRevolve(const SectionDriver (&values)[M], const SectionEdge (&edges)[N]) {
    svxMatrix plane={};plane.xz=plane.yx=plane.zy=1;
    int sketch=0;
    CHECK(drivenSketch(values,edges,plane,sketch));
    svxRevolveData rev;
    CHECK(cvxPartRevolveInit(&rev));
    rev.idProfile=sketch;rev.Combine=VX_BOOL_NONE;rev.Start=0;rev.End=360;
    rev.Axis={{0,0,0},{0,0,1}};
    int feature=0;
    CHECK(cvxPartRevolve(&rev,&feature));
    return 0;
}
