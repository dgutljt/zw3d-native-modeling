// Read fresh history and trimmed geometry after regeneration. IDs are session-local.
#pragma once
#include "zwapi_part_history.h"
#include "zwapi_brep_shape.h"
#include "zwapi_brep_face.h"

struct List83 {
    int n=0, *p=nullptr;
    ~List83(){ if(p)ZwMemoryFree((void**)&p); }
};

static int check83(const char* stage){
    List83 history, bodies, faces;
    CHECK(cvxPartInqFtrList(&history.n,&history.p));
    for(int i=0;i<history.n;i++){
        int id=history.p[i];
        char suppressed=-1;
        evxFtrRegenStatus state=VX_FTR_REGEN_DEFAULT;
        vxName type={};
        CHECK(cvxPartInqFtrTemplate(id,type));
        CHECK(cvxPartInqFtrRegenStat(id,&suppressed));
        CHECK(cvxPartInqFtrRegenStatus(id,&state));
        LOG("feature83\t%s\t%d\t%s\t%d\t%d\n",stage,id,type,(int)suppressed,(int)state);
        if(suppressed || state!=VX_FTR_REGEN_DEFAULT)return 1;
    }
    CHECK(cvxPartInqShapes(NULL,NULL,&bodies.n,&bodies.p));
    if(bodies.n!=1){LOG("bodies83\t%s\t%d\n",stage,bodies.n);return 1;}
    int body=bodies.p[0], open=-1;
    svxMassProp mass={};
    svxBndBox box={};
    CHECK(cvxPartInqShapeOpen(body,&open));
    CHECK(cvxPartInqShapeMass(body,0.,&mass));
    CHECK(cvxPartInqShapeBox(body,NULL,&box));
    LOG("solid83\t%s\t%d\t%d\t%.16g\t%.16g\t%.16g\t%.16g\t%.16g\t%.16g\t%.16g\n",
        stage,history.n,open,mass.Volume,box.X.min,box.Y.min,box.Z.min,box.X.max,box.Y.max,box.Z.max);
    if(open || history.n<1 || !(mass.Volume>0.))return 1;
    CHECK(cvxPartInqShapeFaces(body,&faces.n,&faces.p));
    for(int i=0;i<faces.n;i++){
        int id=faces.p[i];
        svxSrfPrim surface={};
        CHECK(cvxPartInqFaceSrfPrim(id,&surface));
        if(surface.srfType==VX_SF_PRIM_NURB){cvxSurfaceFree(&surface.srfData.srf);continue;}
        if(surface.srfType!=VX_SF_PRIM_CYL)continue;
        const auto &c=surface.srfData.cyl;
        svxBndBox trim={};
        CHECK(cvxPartInqFaceBox(id,&trim));
        LOG("cyl83\t%s\t%d\t%.16g\t%.16g\t%.16g\t%.16g\t%.16g\t%.16g\n",
            stage,id,c.form.xt,c.form.yt,c.radius,trim.Z.min,trim.Z.max,c.form.zz);
    }
    return 0;
}
