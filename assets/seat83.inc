// A real driver controls the bore. Only the slot ends need local edits.
// Bundle direct_edit.inc for its limited, location-checked surface picker.
#define task oldDirectTask83
#include "direct_edit.inc"
#undef task

#ifndef HOLE_SET
#ifdef SEAT_GROUP
static_assert(direct::count>5 && direct::count<=133,"invalid combined count");
#else
static_assert(direct::count==5,"one bore and four slot ends");
#endif
static int moveSeatEnds(){
    using namespace direct;
    LOG("seat_slots\tmove\n");
    for(int i=1;i<5;i++){
        Pick p;
        CHECK(locate(directOps[i],false,p)); // Each move may renumber the other faces.
        CHECK(apply(directOps[i],p));
    }
    return 0;
}

static int editSeatEnds(){
#ifdef SEAT_OFFSET
    using namespace direct;

    // A slot end's outward normal points into the cut. Increasing the
    // diameter therefore needs a negative offset on all four planes.
    const auto& bore=directOps[0];
    const double dist=(bore.from-bore.to)*.5;
    int ids[4]={};
    Pick slots[4];
    CHECK(locateMany(directOps+1,4,false,slots)); // Fresh IDs after driver regeneration.
    for(int i=0;i<4;i++){
        const auto& op=directOps[i+1];
        const auto& p=slots[i];
        if(p.n!=1)return 1;
        for(int j=0;j<i;++j)if(ids[j]==p.ids[0])return 1;
        ids[i]=p.ids[0];
        const double normal=op.axis==0?p.normal.x:p.normal.y;
        if(!(fabs(fabs(normal)-1.)<=1.e-8 && fabs(p.value+normal*dist-op.to)<=tol)){
            LOG("seat_fallback\tplane\t%d\t%.15g\n",i,normal);
            return moveSeatEnds();
        }
    }
    svxDEOffset offset;
    if(cvxPartDEOffsetInit(&offset)){
        LOG("seat_fallback\tinit\n");
        return moveSeatEnds();
    }
    offset.numEnt=4;offset.idEnts=ids;offset.dist=dist;
    offset.side=VX_DE_SIDE_FACE_NO_CREATE;
    LOG("seat_slots\toffset\n");
    int feature=0;
    // Never retry a submitted command on a possibly modified model.
    CHECK(cvxPartDEOffset(&offset,&feature));
    LOG("seat_offset\t%d\t%.15g\n",feature,dist);
    return 0;
#else
    return moveSeatEnds();
#endif
}
#endif

#if defined(HOLE_SET) || defined(SEAT_GROUP)
// Input walls are always re-resolved after the last topology change.
static int offsetGroup(int start,const direct::Pick* initial){
    int ids[direct::count*4]={};
    int n=0;
    for(int i=start;i<direct::count;i++){
        const auto& op=directOps[i];
        const auto& p=initial[i];
        if(op.kind!=2||op.axis!=2||op.side!=1||!op.at||
           op.from!=directOps[start].from||op.to!=directOps[start].to||
           p.n<1||p.n>4||!(p.lo<op.z&&op.z<p.hi))return 1;
        for(int j=0;j<p.n;j++){
            for(int m=0;m<n;m++)if(ids[m]==p.ids[j])return 1;
            ids[n++]=p.ids[j];
        }
    }
    int id=0;
    svxDEOffset offset;
    CHECK(cvxPartDEOffsetInit(&offset));
    offset.numEnt=n;offset.idEnts=ids;
    offset.dist=(directOps[start].from-directOps[start].to)*.5;
    offset.side=VX_DE_SIDE_FACE_NO_CREATE;
    CHECK(cvxPartDEOffset(&offset,&id));
    LOG("hole_offset\t%d\t%d\t%.15g\n",id,n,offset.dist);
    return 0;
}
#endif

static int task(){
    using namespace direct;
    auto tick=GetTickCount64();
    auto phase=[&](const char* name){
        const auto now=GetTickCount64();
        LOG("seat_ms\t%s\t%llu\n",name,(unsigned long long)(now-tick));
        tick=now;
    };
    CHECK(openLocalPart("trial",partLeaf));
    LOG("edit_ms\tbefore\topen_links\t%llu\n",(unsigned long long)(GetTickCount64()-tick));
#ifdef SEAT_VERIFIED
    CHECK(inspectEdit("before",NULL,NULL,false));
#else
    CHECK(inspectEdit("before"));
#endif
    phase("open_inspect");
    Pick initial[direct::count];
    CHECK(locateMany(directOps,direct::count,false,initial));
    for(int i=0;i<direct::count;i++)
        LOG("direct\tbefore\t%d\t%.15g\t%d\n",i,initial[i].value,initial[i].n);
#ifdef HOLE_SET
    static_assert(direct::count>=1 && direct::count<=128,"invalid hole count");
    phase("pick_before");
    CHECK(offsetGroup(0,initial));
    phase("offset_holes");
#else
    svxVariable var={};
    if(strlen(seatKey)>=sizeof(var.Name))return 1;
    strcpy(var.Name,seatKey);
    CHECK(cvxPartVarGet(&var));
    if(!canSet(var)||fabs(var.Value-directOps[0].from)>tol){
        LOG("blocked\tdriver is linked or differs from geometry\n");return 1;
    }
    phase("pick_before");
    var.Expression[0]=0;var.Value=directOps[0].to;
    CHECK(cvxPartVarSet(1,&var,0));
    auto setEnd=GetTickCount64();
    LOG("edit_ms\tdriver\tset\t%llu\n",(unsigned long long)(setEnd-tick));
    Pick changed;
#ifdef SEAT_PROBE
    // Setting an existing variable can already update the solid. Only
    // proceed with its measured bore, never the stored variable alone.
    if(locate(directOps[0],true,changed) || changed.n!=initial[0].n ||
       !(changed.lo<directOps[0].z&&directOps[0].z<changed.hi) ||
       fabs(changed.lo-initial[0].lo)>tol || fabs(changed.hi-initial[0].hi)>tol){
        LOG("seat_driver\trebuild\n");
        CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
        CHECK(locate(directOps[0],true,changed));
    }else{
        LOG("seat_driver\tmeasured\n");
    }
#else
#ifdef SEAT_CHANGED
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_OUTDATED_OBJECTS,1));
#else
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
#endif
    CHECK(locate(directOps[0],true,changed));
#endif
    LOG("edit_ms\tdriver\tregen_and_pick\t%llu\n",(unsigned long long)(GetTickCount64()-setEnd));
    phase("driver_regen_check");
    CHECK(editSeatEnds());
    phase("slot_ends");
#ifdef SEAT_GROUP
    // The independent hole group must be intact after the seat edit.
    Pick refreshed[direct::count];
    CHECK(locateMany(directOps+5,direct::count-5,false,refreshed+5));
    for(int i=5;i<direct::count;i++){
        if(initial[i].n!=refreshed[i].n || fabs(initial[i].lo-refreshed[i].lo)>tol ||
           fabs(initial[i].hi-refreshed[i].hi)>tol)return 1;
    }
    IDs ids;
    CHECK(cvxPartInqShapes(NULL,NULL,&ids.n,&ids.p));
    if(ids.n!=1)return 1;
    svxMassProp m={};
    CHECK(cvxPartInqShapeMass(ids.p[0],0.,&m));
    LOG("seat_intermediate_volume\t%.15g\n",m.Volume);
    CHECK(offsetGroup(5,refreshed));
    phase("offset_holes");
#endif
#endif
    CHECK(cvxFileSave(0));CHECK(clearOwn());
    phase("save_close");
    CHECK(openLocalPart("trial",partLeaf));
    LOG("edit_ms\tafter\topen_links\t%llu\n",(unsigned long long)(GetTickCount64()-tick));
    CHECK(inspectEdit("after"));
    phase("reopen_inspect");
    Pick saved[direct::count];
    CHECK(locateMany(directOps,direct::count,true,saved));
    for(int i=0;i<direct::count;i++){
        const auto& p=saved[i];
        if(directOps[i].kind==2 && !(p.lo<directOps[i].z&&directOps[i].z<p.hi))return 1;
        LOG("direct\tafter\t%d\t%.15g\t%d\n",i,p.value,p.n);
    }
    phase("pick_after");
    if(stepLeaf){
        vxLongPath file={};
        int size=snprintf(file,sizeof file,"%s\\trial\\%s",work,stepLeaf);
        if(size<0||size>=(int)sizeof file||GetFileAttributesA(file)!=INVALID_FILE_ATTRIBUTES)return 1;
        svxSTEPData s={};CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&s));
        s.OutPut=0;s.ExcludeGeom=VX_EXCLUDE_CURVE;
        CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,file,&s));
        phase("export_step");
    }
    return clearOwn();
}
