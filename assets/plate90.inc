// Rectangular plate centered on XY, bottom Z=0. The disk command's isolated
// open, edit, regen and reopen path is shared. No retained entity ids.
#pragma once
#define ZW_QUERY_FIELDS
#include "feature_fields.inc"
#undef ZW_QUERY_FIELDS

static int section83() {
    svxMatrix plane={};plane.xx=plane.yy=plane.zz=1;
    int sk=0;
#ifdef PLATE90_CORNER
    // The four tangent arcs are native sketch dimensions. Constrain a
    // single perpendicular distance on each straight edge and let the
    // tangencies, not extra point coordinates, determine its endpoints.
    const double x=plateL/2,y=plateW/2,r=cornerR;
    const SectionEdge contour[]={
        {-x+r,-y,   "",        "plateW/2",""},
        { x-r,-y,   "",        "",        "cornerR"},
        { x,  -y+r, "plateL/2","",        ""},
        { x,   y-r, "",        "",        "cornerR"},
        { x-r, y,   "",        "plateW/2",""},
        {-x+r, y,   "",        "",        "cornerR"},
        {-x,   y-r, "plateL/2","",        ""},
        {-x,  -y+r, "",        "",        "cornerR"}
    };
    CHECK(drivenSketch(drivers83,contour,plane,sk));
#else
    for(const auto& d:drivers83) {
        svxVariable v={};
        if(strlen(d.key)>=sizeof v.Name)return 1;
        strcpy(v.Name,d.key);
        v.Value=d.value;
        v.type=VX_VAR_NUM;v.sub_type=VX_VAR_DST;v.unit_type=VX_UNIT_MILLIMETER;
        CHECK(cvxPartVarAdd(&v));
    }
    int lines[4]={},base=0;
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
#endif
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

#if PLATE90_HOLES > 0 || defined(PLATE92_SLOT)
static int plateBindDiameter90(szwEntityHandle& dim,double diameter,const char* key) {
    int id=0;
    CHECK(ZwEntityIdGet(1,&dim,&id));
    svxVariable current={};
    CHECK(cvxDimInqVar(id,&current));
    const bool radial=fabs(current.Value-diameter/2)<1e-6;
    if(!radial && fabs(current.Value-diameter)>1e-6)return 1;
    char expr[64]={};snprintf(expr,sizeof expr,"%s%s",key,radial?"/2":"");
    LOG("%s\t%s\t%.16g\n",!strcmp(key,"slotW")?"plate_slot_dimension":"plate_hole_dimension",expr,current.Value);
    return sectionBind(&dim,expr);
}

static int plateBoreDiameter90(szwEntityHandle circle,double diameter,const char* key) {
    szwEntityHandle dim={};
    int n=0;
#if defined(PLATE90_GRID) || defined(PLATE92_SLOT)
    // Resolve each circle's automatic radial dimension before adding ANY
    // linear dimensions. Equal numeric values do not identify a dimension.
    szwEntityHandle *dims=nullptr;
    CHECK(ZwSketchGeometryDimensionListGet(circle,&n,&dims));
    if(n || dims) {
        int rc=1;
        if(n==1 && dims) {
            ezwSketchDimensionType type={};
            if(!ZwSketchDimensionTypeGet(*dims,&type,nullptr) && type==ZW_SKETCH_DIMENSION_RADIAL)
                rc=plateBindDiameter90(*dims,diameter,key);
            else LOG("plate_grid_dimension_type\t%d\n",(int)type);
        } else LOG("plate_grid_dimensions\t%d\n",n);
        if(dims)CHECK(ZwEntityHandleListFree(n,&dims));
        return rc;
    }
#else
    int *ids=nullptr;
    CHECK(cvxSkInqDim(&n,&ids));
    if(n==1 && ids) {
        const int rc=ZwEntityIdTransfer(1,ids,&dim);
        ZwMemoryFree((void**)&ids);
        if(rc)return 1;
    } else {
        if(ids)ZwMemoryFree((void**)&ids);
        if(n!=0)return 1;
    }
#endif
    if(n==0)CHECK(ZwSketchRadialDimensionCreate(ZW_SKETCH_RADIAL_DIMENSION,circle,nullptr,
                                               zwInvalidDimensionValue,&dim));
    int rc=plateBindDiameter90(dim,diameter,key);
    ZwEntityHandleFree(&dim);
    return rc;
}

// One XY sketch and through-all cut per group. Independent holes use separate
// one-circle sketches, as before. Only the moving lower-left datum is shared.
template<size_t N>
static int plateBores90(const SectionEdge (&centers)[N],double d,const char* key) {
    svxMatrix plane={};plane.xx=plane.yy=plane.zz=1;
    int sk=0,base=0,datum=0,circles[N]={};
    CHECK(cvxPartSkNew(&plane,&sk));
    for(size_t i=0;i<N;i++) {
        svxPoint2 center={centers[i].z,centers[i].r};
        CHECK(cvxSkCirRad(&center,d/2,&circles[i]));
    }
    svxPoint2 zero={0,0},lower={-plateL/2,-plateW/2};
    CHECK(cvxSkPnt(&zero,&base));
    CHECK(cvxSkPnt(&lower,&datum));
    svxConsGeom g={};g.idEntity=base;g.critPnt=VX_NO_POINT;
    CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,0,1,&g,NULL,NULL));
    CHECK(sectionStatus(false));
    szwSketchDimensionPoint origin={},corner={},pts[N]={};
    CHECK(ZwEntityIdTransfer(1,&base,&origin.entityHandle));
    CHECK(ZwEntityIdTransfer(1,&datum,&corner.entityHandle));
    origin.pointType=ZW_SKETCH_DIMENSION_START_POINT;
    corner.pointType=ZW_SKETCH_DIMENSION_START_POINT;
    int rc=0;
    size_t bound=0;
    for(size_t i=0;i<N && !rc;i++) {
        rc=ZwEntityIdTransfer(1,&circles[i],&pts[i].entityHandle);
        if(rc)break;
        ++bound;
        pts[i].pointType=ZW_SKETCH_DIMENSION_ARC_CENTER;
        rc=plateBoreDiameter90(pts[i].entityHandle,d,key);
    }
    const SectionEdge a={-plateL/2,-plateW/2,"plateL/2","plateW/2",""};
    if(!rc)rc=sectionDimension(a,0,0,a.dz,origin,corner,false);
    if(!rc)rc=sectionDimension(a,0,1,a.dr,origin,corner,false);
    for(size_t i=0;i<N && !rc;i++) {
        const auto &c=centers[i];
        rc=sectionDimension(c,(int)i+1,0,c.dz,corner,pts[i],false);
        if(!rc)rc=sectionDimension(c,(int)i+1,1,c.dr,corner,pts[i],false);
    }
    ZwEntityHandleFree(&origin.entityHandle);
    ZwEntityHandleFree(&corner.entityHandle);
    for(size_t i=0;i<bound;i++)ZwEntityHandleFree(&pts[i].entityHandle);
    if(rc)return 1;
    CHECK(sectionStatus(true));
    CHECK(cvxSkActivate(0,0));
    svxExtrudeData cut={};CHECK(cvxPartExtrudeInit(&cut));
    cut.idProfile=sk;cut.Combine=VX_BOOL_REMOVE;cut.Start=0;
    cut.EndType=VX_BY_THROUGH_ALL;
    int shape=0;
    CHECK(cvxPartExtrude(&cut,&shape));
    LOG("plate_bore_cut\t%d\n",(int)N);
    return 0;
}
#endif

#ifdef PLATE90_GRID
// Center coordinates relative to the moving lower-left datum. Keep zero
// offsets independent of pitch and avoid negative sketch dimension values.
static void gridDistance90(char (&out)[64],char axis,int twice) {
    const char side=axis=='X'?'L':'W';
    if(twice)snprintf(out,sizeof out,"plate%c/2%cpitch%c*%d/2",side,twice>0?'+':'-',axis,abs(twice));
    else snprintf(out,sizeof out,"plate%c/2",side);
}

static int plateGrid90() {
    const int nx=(int)gridCols,ny=(int)gridRows;
    if(nx<2 || ny<2 || nx*ny!=PLATE90_GRID || nx*ny>16)return 1;
    SectionEdge centers[PLATE90_GRID]={};
    char x[PLATE90_GRID][64]={},y[PLATE90_GRID][64]={};
    for(int j=0;j<ny;j++)for(int i=0;i<nx;i++) {
        const int dx=2*i+1-nx,dy=2*j+1-ny;
        const int k=j*nx+i;
        gridDistance90(x[k],'X',dx);
        gridDistance90(y[k],'Y',dy);
        centers[k]={dx*pitchX/2,dy*pitchY/2,x[k],y[k],""};
    }
#if PLATE90_SINGLES > 0
    return plateBores90(centers,gridD,"gridD");
#else
    return plateBores90(centers,holeD,"holeD");
#endif
}
#endif

#ifdef PLATE92_SLOT
// A single closed capsule. One straight side fixes the direction. End
// arcs of equal radius tangent to both lines imply the other parallel
// side, so constraining its direction again would overconstrain the slot.
static int plateSlot92() {
    const bool vertical=slotAxis==1;
    const double half=(slotL-slotW)/2,r=slotW/2;
    const double dx=vertical?0:half,dy=vertical?half:0;
    const double ux=vertical?0:r,uy=vertical?r:0;
    if(!(half>0 && r>0))return 1;
    svxPoint2 p[]={{slotX-dx+uy,slotY-dy-ux},{slotX+dx+uy,slotY+dy-ux},
                   {slotX+dx-uy,slotY+dy+ux},{slotX-dx-uy,slotY-dy+ux}};
    svxPoint2 farTip={slotX+dx+ux,slotY+dy+uy},nearTip={slotX-dx-ux,slotY-dy-uy};
    svxMatrix plane={};plane.xx=plane.yy=plane.zz=1;
    int sk=0,ids[4]={},base=0,datum=0;
    CHECK(cvxPartSkNew(&plane,&sk));
    CHECK(cvxSkLine2pt(p,p+1,ids));
    CHECK(cvxSkArc3pt(p+1,p+2,&farTip,ids+1));
    CHECK(cvxSkLine2pt(p+2,p+3,ids+2));
    CHECK(cvxSkArc3pt(p+3,p,&nearTip,ids+3));
    CHECK(cvxSkAutoAddCoinCons(-1));
    svxPoint2 zero={0,0},lower={-plateL/2,-plateW/2};
    CHECK(cvxSkPnt(&zero,&base));
    CHECK(cvxSkPnt(&lower,&datum));
    svxConsGeom g[2]={};
    g[0].critPnt=g[1].critPnt=VX_NO_POINT;
    g[0].idEntity=base;
    CHECK(cvxSkAddGeomCons(VX_SK_CONS_FIX,0,1,g,NULL,NULL));
    g[0].idEntity=ids[0];
    CHECK(cvxSkAddGeomCons(vertical?VX_SK_CONS_VER:VX_SK_CONS_HOR,0,1,g,NULL,NULL));
    for(int i=0;i<=2;i+=2)for(int j=1;j<=3;j+=2) {
        g[0].idEntity=ids[i];g[1].idEntity=ids[j];
        CHECK(cvxSkAddGeomCons(VX_SK_CONS_TANG,0,2,g,NULL,NULL));
    }
    CHECK(sectionStatus(false));
    struct Points {
        szwSketchDimensionPoint v[4]={};
        int n=0;
        ~Points(){while(n)ZwEntityHandleFree(&v[--n].entityHandle);}
    } points;
    int ref[]={base,datum,ids[3],ids[1]};
    auto &pt=points.v;
    for(int i=0;i<4;i++) {
        CHECK(ZwEntityIdTransfer(1,&ref[i],&pt[i].entityHandle));
        points.n++;
        pt[i].pointType=i<2?ZW_SKETCH_DIMENSION_START_POINT:ZW_SKETCH_DIMENSION_ARC_CENTER;
        if(i>=2)CHECK(plateBoreDiameter90(pt[i].entityHandle,slotW,"slotW"));
    }
    const SectionEdge a={-plateL/2,-plateW/2,"plateL/2","plateW/2",""};
    const SectionEdge b={slotX-dx,slotY-dy,
        vertical?"plateL/2+slotX":"plateL/2+slotX-(slotL-slotW)/2",
        vertical?"plateW/2+slotY-(slotL-slotW)/2":"plateW/2+slotY",""};
    const SectionEdge c={slotX+dx,slotY+dy,"","",""};
    CHECK(sectionDimension(a,0,0,a.dz,pt[0],pt[1],false));
    CHECK(sectionDimension(a,0,1,a.dr,pt[0],pt[1],false));
    CHECK(sectionDimension(b,1,0,b.dz,pt[1],pt[2],false));
    CHECK(sectionDimension(b,1,1,b.dr,pt[1],pt[2],false));
    CHECK(sectionDimension(c,2,vertical?1:0,"slotL-slotW",pt[2],pt[3],false));
    CHECK(sectionStatus(true));
    CHECK(cvxSkActivate(0,0));
    svxExtrudeData cut={};CHECK(cvxPartExtrudeInit(&cut));
    cut.idProfile=sk;cut.Combine=VX_BOOL_REMOVE;cut.Start=0;
    cut.EndType=VX_BY_THROUGH_ALL;
    int shape=0;
    CHECK(cvxPartExtrude(&cut,&shape));
    LOG("plate_slot_cut\t%s\t%.16g\t%.16g\n",vertical?"Y":"X",slotL,slotW);
    return 0;
}
#endif

static int ring83() {
    CHECK(plateDepth90());
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
#if PLATE90_SINGLES > 0
    const SectionEdge first[]={{holeX,holeY,"plateL/2+holeX","plateW/2+holeY",""}};
    CHECK(plateBores90(first,holeD,"holeD"));
#endif
#if PLATE90_SINGLES > 1
    const SectionEdge second[]={{hole2X,hole2Y,"plateL/2+hole2X","plateW/2+hole2Y",""}};
    CHECK(plateBores90(second,hole2D,"hole2D"));
#endif
#ifdef PLATE90_GRID
    CHECK(plateGrid90());
#endif
#ifdef PLATE92_SLOT
    CHECK(plateSlot92());
#endif
    return 0;
}
