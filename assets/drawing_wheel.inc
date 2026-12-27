// New blank, axial cuts and a helical space calculated from dimension evidence.
// A is the +Z face, z=0. All positions below are derived in the current job.
#include "part.h"
#ifdef THREAD_SURFACES
#include "tap_surfaces.inc"
#endif

static int lastOperation(int &id){
    int n=0,*v=nullptr;
    CHECK(cvxPartInqFtrList(&n,&v));
    if(n>0)id=v[n-1];
    if(v)ZwMemoryFree((void**)&v);
    return n<=0 || id<=0;
}
static int ring(int n,double diameter,const char *label){
    int seed=0,pattern=0;
    CHECK(lastOperation(seed));
    svxPtnData p={};CHECK(cvxPtnDataInit(VX_PATTERN_CIRCULAR,&p));
    p.deriveType=0;p.relocateBase=0;
    auto &v=p.ptnData.circular;
    v.axis={{0,0,0},{0,0,1}};v.diameter=diameter;
    v.num[0]=n;v.angle=360./n;v.useSecondDir=0;
    svxPtnFtr request={};request.inpData=&p;
    LOG("repeat\t%s\t%d\t%.12g\n",label,n,diameter);
    CHECK(cvxPartPatternFtr(1,&seed,&request,&pattern));
    return 0;
}

static int spin(double x,double y,svxPoint *p,int count,evxBoolType op){
    int edges[24]={},loop=0,shape=0;
    if(count<3 || count>24)return 1;
    for(int i=0;i<count;i++)CHECK(cvxPartLine2pt(p+i,p+((i+1)%count),edges+i));
    CHECK(cvxPartCrvList(count,edges,&loop));
    svxRevolveData rev={};CHECK(cvxPartRevolveInit(&rev));
    rev.Combine=op;rev.idProfile=loop;
    rev.Start=0;rev.End=360;rev.Axis={{x,y,0},{0,0,1}};
    CHECK(cvxPartRevolve(&rev,&shape));
    return 0;
}

static int channel(){
    // Path travels from back to A. The profile is extended past both blank faces.
    int ids[6]={},profile=0,line=0;
    const int last=flankSamples-1;
    CHECK(cvxPartFittingCrv(flankSamples,lower,0.000001,0,&ids[0]));
    CHECK(cvxPartArc3pt(&lower[last],&upper[0],&tipVia,&ids[1]));
    CHECK(cvxPartFittingCrv(flankSamples,upper,0.000001,0,&ids[2]));
    CHECK(cvxPartArc3pt(&upper[last],&rootHigh,&joinHigh,&ids[3]));
    CHECK(cvxPartArc3pt(&rootHigh,&rootLow,&floorVia,&ids[4]));
    CHECK(cvxPartArc3pt(&rootLow,&lower[0],&joinLow,&ids[5]));
    CHECK(cvxPartCrvList(6,ids,&profile));
    svxPoint low={0,0,lower[0].z},high={0,0,pathEnd};
    CHECK(cvxPartLine2pt(&low,&high,&line));
    svxSweepData sw={};CHECK(cvxPartSweepInit(&sw));
    sw.Combine=VX_BOOL_REMOVE;sw.idProfile=profile;sw.idPath=line;
    sw.Option=VX_SWP_AT_PROFILE;sw.useStartPnt=1;sw.StartPnt=low;
    sw.twistData.type=VX_SWEEP_SCALE_TWIST_LINEAR;
    sw.twistData.data.linear.rotationStartAngle=0.;
    sw.twistData.data.linear.rotationEndAngle=pathTurn;
    LOG("sweep\t%.12g\t%.12g\n",high.z-low.z,pathTurn);
    CHECK(cvxPartSweep(&sw,nullptr,nullptr));
    return 0;
}

static int task(){
    vxLongPath file={},step={};
    snprintf(file,sizeof file,"%s\\pack\\%s.Z3PRT",work,partName);
    snprintf(step,sizeof step,"%s\\pack\\%s.stp",work,partName);
    CHECK(cvxFileNewSingle(partName,VX_FILE_PART,VX_NORMAL_PART,nullptr,nullptr));
    svxAttribute at={};snprintf(at.data,sizeof at.data,"%s",metal);
    CHECK(cvxPartAtItemSet(VX_AT_MATERIAL,&at));
    LOG("turning\n");
    CHECK(spin(0,0,blank,sizeof(blank)/sizeof(*blank),VX_BOOL_NONE));
    LOG("drill\n");
    CHECK(drillRing(true));
    CHECK(drillRing(false));
    CHECK(channel());
    CHECK(ring(zCount,pitchDia,"space"));
    CHECK(cvxFileSaveAs(file));CHECK(clearOwn());CHECK(cvxFileOpen(file));
#ifdef THREAD_SURFACES
    CHECK(verifyBores(tapN,holePitch,phaseAngle,minorDia,majorDia,tapPitch,threadReach));
#endif
    int n=0,*ids=nullptr;CHECK(cvxPartInqFtrList(&n,&ids));
    for(int k=0;k<n;k++){
        vxName type={};char status=-1;
        CHECK(cvxPartInqFtrRegenStat(ids[k],&status));
        CHECK(cvxPartInqFtrTemplate(ids[k],type));
        LOG("history\t%d\t%s\t%d\n",k+1,type,int(status));
        if(status!=0)return 1;
    }
    if(ids)ZwMemoryFree((void**)&ids);
    int bodies=0;ids=nullptr;
    CHECK(cvxPartInqShapes(nullptr,nullptr,&bodies,&ids));
    if(bodies!=1 || !ids)return 1;
    svxMassProp mp={};svxBndBox b={};svxAttribute tag={};
    CHECK(cvxPartInqShapeMass(ids[0],0.,&mp));
    CHECK(cvxPartInqShapeBox(ids[0],nullptr,&b));
    CHECK(cvxPartAtItemGet(VX_AT_MATERIAL,&tag));
    LOG("reopened\t%d\t%s\t%.14g\t%.12g\t%.12g\n",n,tag.data,mp.Volume,b.Z.min,b.Z.max);
    svxSTEPData opt={};CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&opt));
    opt.OutPut=0;opt.ExportType=1;opt.EntCnt=1;opt.EntList=ids;
    opt.ExcludeGeom=VX_EXCLUDE_CURVE;
    CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,step,&opt));
    ZwMemoryFree((void**)&ids);
    return clearOwn();
}
