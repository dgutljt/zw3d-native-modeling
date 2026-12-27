// Build from named part copies. Reuse the read-only inspector after the last save.
struct Placement {
    const char *name;
    double matrix[12];
    int state;
    double moving[4],baseFace[4],gap;
    int axisSame,planeSame;
    int face[4];
};
struct SetSpec {const char *name; Placement *items; int count;};
#include "part.h"
#define task readAllAssemblies
#include "inspect.inc"
#undef task

static int absoluteName(const char *name,vxLongPath &dest){
    int n=snprintf(dest,sizeof dest,"%s\\%s",root,name);
    return n<0 || n>=(int)sizeof dest;
}

static int facePair(const char *file,const double *s,int *result){
    vxLongPath path={},dir={},active={};
    CHECK(absoluteName(file,path));
    CHECK(cvxFileOpen(path));
    cvxFileInqActive(active,sizeof active);
    cvxFileDirectoryByLongPath(dir,sizeof dir);
    if(_stricmp(active,file)||_stricmp(dir,root))return 1;
    int ns=0,*shapes=NULL,nf=0,*faces=NULL,axes=0,planes=0;
    CHECK(cvxPartInqShapes(NULL,NULL,&ns,&shapes));
    if(ns!=1)return 1;
    CHECK(cvxPartInqShapeFaces(shapes[0],&nf,&faces));
    for(int j=0;j<nf;j++){
        svxBndBox b={};CHECK(cvxPartInqFaceBox(faces[j],&b));
        const double r=s[0]/2,tol=1e-5;
        bool cyl=fabs(b.X.max-r)<tol&&fabs(b.X.min+r)<tol&&
                 fabs(b.Y.max-r)<tol&&fabs(b.Y.min+r)<tol&&
                 fabs(b.Z.min-s[1])<tol&&fabs(b.Z.max-s[2])<tol;
        bool plane=fabs(b.Z.min-s[3])<tol&&fabs(b.Z.max-s[3])<tol;
        if(!cyl&&!plane)continue;
        svxSrfPrim p={};CHECK(cvxPartInqFaceSrfPrim(faces[j],&p));
        LOG("candidate\t%s\t%d\t%d\n",file,faces[j],(int)p.srfType);
        if(cyl && p.srfType==VX_SF_PRIM_CYL && fabs(p.srfData.cyl.radius-r)<tol){
            result[0]=faces[j];axes++;
        }
        if(plane && p.srfType==VX_SF_PRIM_PLN){result[1]=faces[j];planes++;}
    }
    ZwMemoryFree((void**)&faces);ZwMemoryFree((void**)&shapes);
    CHECK(clearOwn());
    LOG("selection\t%s\t%d\t%d\n",file,axes,planes);
    return axes!=1||planes!=1;
}

static int facePath(const svxEntPath &source,int id,svxEntPath &target){
    if(source.Count<2||source.Count+2>V_PP_LEN)return 1;
    target=source;
    target.Id[target.Count++]=source.Id[1];
    target.Id[target.Count++]=id;
    szwEntityHandle h={};CHECK(ZwEntityPathTransfer(1,&target,&h));
    ZwEntityHandleFree(&h);return 0;
}

static int journal(const Placement &it,const svxEntPath &moving,const svxEntPath &fixed){
    svxEntPath mc={},mp={},bc={},bp={};
    CHECK(facePath(moving,it.face[0],mc));CHECK(facePath(moving,it.face[1],mp));
    CHECK(facePath(fixed,it.face[2],bc));CHECK(facePath(fixed,it.face[3],bp));
    svxConsData c={};c.sameDir=it.axisSame;c.lockRotation=0;
    int id=0;
    CHECK(cvxCompAddConcentricCons(&mc,NULL,&bc,NULL,&c,&id));
    LOG("concentric\t%d\n",id);
    c.sameDir=it.planeSame;c.value=it.gap;
    if(it.gap>0){CHECK(cvxCompAddDistanceCons(&mp,NULL,&bp,NULL,&c,&id));}
    else {CHECK(cvxCompAddCoincidentCons(&mp,NULL,&bp,NULL,&c,&id));}
    LOG("plane\t%d\t%.15g\n",id,it.gap);
    return 0;
}

static int place(const SetSpec &set,int index,svxEntPath &anchor){
    const Placement &it=set.items[index];
    vxLongPath file={};CHECK(absoluteName(it.name,file));
    if(GetFileAttributesA(file)==INVALID_FILE_ATTRIBUTES)return 1;
    szwComponentInsertData d={};CHECK(ZwComponentInsertInit(&d));
    if(strlen(file)>=sizeof(d.pathFile))return 1;
    strcpy(d.pathFile,file);
    d.instanceData.copyPart=0;d.instanceData.overwrite=0;d.anchor=(it.state==VX_FIXED);d.root[0]=0;
    const double *r=it.matrix;
    szwMatrix f={0,r[0],r[1],r[2],r[3],r[4],r[5],r[6],r[7],r[8],r[9],r[10],r[11],0,0,0,1};
    CHECK(ZwMatrixIdentityFlagRefresh(&f));d.frame=&f;
    szwEntityHandle h={};CHECK(ZwComponentInsert(d,NULL,&h));
    svxEntPath q={};CHECK(ZwEntityPathGet(1,&h,&q));
    int id=0;CHECK(ZwEntityIdGet(1,&h,&id));
    LOG("placed\t%s\t%d\t%d\t%s\n",set.name,index,id,it.name);
    if(!index)anchor=q;
    if(it.state==VX_UNDER_CONSTRAINED){CHECK(journal(it,q,anchor));}
    else if(it.state==VX_WELL_CONSTRAINED){
        int cons=0;CHECK(cvxCompAddLockCons(&anchor,&q,NULL,&cons));
        LOG("lock\t%d\n",cons);
    }
    ZwEntityHandleFree(&h);return 0;
}

static int createSet(const SetSpec &set,int index){
    for(int i=1;i<set.count;i++){
        Placement &it=set.items[i];
        if(it.state!=VX_UNDER_CONSTRAINED)continue;
        CHECK(facePair(it.name,it.moving,it.face));
        CHECK(facePair(set.items[0].name,it.baseFace,it.face+2));
    }
    vxLongPath temp={},path={},active={};
    CHECK(absoluteName(set.name,path));
    if(GetFileAttributesA(path)!=INVALID_FILE_ATTRIBUTES)return 1;
    snprintf(temp,sizeof temp,"A_%s_%d",SESSION,index);
    LOG("new\t%s\n",path);
    CHECK(cvxFileNewSingle(temp,VX_FILE_ASSEMBLY,VX_NORMAL_ASSEMBLY,NULL,NULL));
    cvxFileInqActive(active,sizeof active);if(!strstr(active,temp))return 1;
    svxAttribute a={};strcpy(a.data,unsetMaterial);
    CHECK(cvxPartAtItemSet(VX_AT_MATERIAL,&a));
    svxEntPath anchor={};
    for(int j=0;j<set.count;j++){CHECK(place(set,j,anchor));}
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSaveAs(path));
    LOG("saved\t%s\n",path);
    CHECK(clearOwn());
    return 0;
}

#ifdef FIT_SERIES
// Independent flat alternatives share the same immutable external leaves.
static int buildDrafts(){
    int i=0;
    for(auto &set:plans){
        DWORD start=GetTickCount();
        LOG("draft_begin\t%s\n",set.name);
        CHECK(createSet(set,i++));
        CHECK(assembly(set.name,1));
        LOG("draft_end\t%s\t%lu\n",set.name,(unsigned long)(GetTickCount()-start));
    }
    return 0;
}
#endif

static int buildAssembly(){
    if(snprintf(root,sizeof root,"%s\\pack",work)>=(int)sizeof root)return 1;
    int idx=0;
    for(auto &set:plans){CHECK(createSet(set,idx++));}
    CHECK(readAllAssemblies());
    for(auto &set:plans){
        vxLongPath step={},path={};CHECK(absoluteName(set.name,path));strcpy(step,path);
        strcpy(strrchr(step,'.'),".stp");
        if(GetFileAttributesA(step)!=INVALID_FILE_ATTRIBUTES)return 1;
        CHECK(cvxFileOpen(path));
#ifdef CHECK_PAIR
        int count=0; szwEntityHandle *items=NULL;
        CHECK(ZwComponentListGet(NULL,-1,0,0,1,&count,&items));
        if(count!=2)return 1;
        int hit=-1; double volume=0;
        CHECK(ZwComponentShapeInterferenceCheck(items[0],items[1],0,0,&hit,&volume));
        LOG("pair_check\t%d\t%.15g\n",hit,volume);
        ZwEntityHandleListFree(count,&items);
#endif
        svxSTEPData data={};CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&data));
        data.OutPut=1;data.AppProtocol=1;
        CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,step,&data));
        LOG("step\t%s\n",step);CHECK(clearOwn());
    }
    return 0;
}

#ifndef BUILD_STAGES
static int task(){return buildAssembly();}
#endif
