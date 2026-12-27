// One standalone part, its native dimensional configurations and optional fixed instances.
#include "zwapi_part_config.h"
#include "zwapi_linkmanager.h"
#include "zwapi_component.h"
#include "zwapi_matrix.h"
#include "zwapi_cmd_assembly.h"
#include "zwapi_file.h"
#include "zwapi_file_path.h"
#include <stdlib.h>
struct Row82 {const char *name; int existing, changed, id;};
struct Place82 {int row; double x,y,z; int seen;};
#include "part.h"
static vxLongPath folder82={}, part82={}, asm82={};

static int open82(const char *file, const char *leaf, bool single) {
    vxLongPath active={},dir={};
    CHECK(cvxFileOpen(file));
    cvxFileInqActive(active,sizeof active);
    cvxFileDirectoryByLongPath(dir,sizeof dir);
    if(_stricmp(active,leaf)||_stricmp(folder82,dir))return 1;
    if(single) {
        int n=0;szwPartLinkManagerFileData* links=NULL;
        CHECK(ZwLinkManagerFileListGet(ZW_LINK_MANAGER_ALL,&n,&links));
        if(n){LOG("blocked\texternal references\t%d\n",n);return 1;}
    }
    return 0;
}

static int lookup82(bool reopened) {
    int n=0,*ids=NULL;
    CHECK(cvxPartInqCfgList(&n,&ids));
    for(auto &r:cfgRows)r.id=0;
    for(int i=0;i<n;i++){
        svxPartCfgInfo *info=NULL;
        CHECK(cvxPartInqCfgTblInfos(ids[i],&info));
        if(!info)return 1;
        LOG("config\t%d\t%d\t%s\t%d\n",reopened,ids[i],info->ConfigName,info->CntROF);
        for(auto &r:cfgRows)if(!strcmp(info->ConfigName,r.name)) {
            if(r.id||info->CntROF||( !reopened && !r.existing ))return 1;
            r.id=ids[i];
        }
        cvxPartFreeCfgTbl(&info);
    }
    if(ids)ZwMemoryFree((void**)&ids);
    for(auto &r:cfgRows)if((reopened||r.existing)&&r.id<=0)return 1;
    return 0;
}

static int driver82(svxVariable &v, int j) {
    if(strlen(cfgCols[j])>=sizeof v.Name)return 1;
    strcpy(v.Name,cfgCols[j]);
    CHECK(cvxPartVarGet(&v));
    if(v.type!=VX_VAR_NUM||v.sub_type!=VX_VAR_DST||v.unit_type!=VX_UNIT_MILLIMETER)return 1;
    if(*v.Expression) {
        char *tail=NULL;double d=strtod(v.Expression,&tail);
        if(tail==v.Expression||!isfinite(d)||fabs(d-v.Value)>1e-7)return 1;
        while(*tail==' ')++tail;
        if(*tail&&_stricmp(tail,".mm")&&_stricmp(tail,"mm"))return 1;
    }
    return 0;
}

static int select82(int i) {
    CHECK(cvxPartCfgActivate(cfgRows[i].id));
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    int id=0;CHECK(cvxPartInqActiveCfg(&id));
    if(id!=cfgRows[i].id)return 1;
    return 0;
}

static int verify82(int i) {
    CHECK(select82(i));
    for(int j=0;j<ncols;j++) {
        svxVariable v={};CHECK(driver82(v,j));
        LOG("cell\t%s\t%s\t%.16g\t%.16g\n",cfgRows[i].name,cfgCols[j],v.Value,cfgValues[i][j]);
        if(!isfinite(v.Value)||fabs(v.Value-cfgValues[i][j])>1e-7)return 1;
    }
    int n=0,*ids=NULL;
    CHECK(cvxPartInqFtrList(&n,&ids));
    for(int j=0;j<n;j++){
        char st=-1;CHECK(cvxPartInqFtrRegenStat(ids[j],&st));
        if(st){LOG("failed_feature\t%d\t%d\n",ids[j],st);return 1;}
    }
    if(ids)ZwMemoryFree((void**)&ids);
    ids=NULL;CHECK(cvxPartInqShapes(NULL,NULL,&n,&ids));
    if(n!=1)return 1;
    svxMassProp mass={};svxBndBox box={};
    CHECK(cvxPartInqShapeBox(ids[0],NULL,&box));
    CHECK(cvxPartInqShapeMass(ids[0],0.,&mass));
    ZwMemoryFree((void**)&ids);
    if(!(mass.Volume>0.)||!isfinite(mass.Volume))return 1;
    LOG("shape\t%s\t%.15g\t%.15g\t%.15g\t%.15g\n",cfgRows[i].name,mass.Volume,
        box.X.max-box.X.min,box.Y.max-box.Y.min,box.Z.max-box.Z.min);
    return 0;
}

static int family82(){
    CHECK(open82(part82,cfgPart,true));
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    if(cfgResume)CHECK(lookup82(false));
    svxVariable values[ncols]={};
    for(int j=0;j<ncols;j++)CHECK(driver82(values[j],j));
    for(int i=0;i<nrows;i++) {
        auto &r=cfgRows[i];
        if(!r.existing){
            vxName name={};if(strlen(r.name)>=sizeof name)return 1;
            strcpy(name,r.name);CHECK(cvxPartCfgTblAdd(name,NULL,&r.id));
        }
        LOG("write\t%s\t%d\t%d\t%d\n",r.name,r.id,r.existing,r.changed);
        if(!r.changed)continue;
        for(int j=0;j<ncols;j++){
            values[j].Value=cfgValues[i][j];
            snprintf(values[j].Expression,sizeof values[j].Expression,"%.15g",cfgValues[i][j]);
        }
        CHECK(cvxPartCfgTblVarsSet(0,r.id,ncols,values));
    }
    CHECK(ZwConfigTableRefresh());
    CHECK(select82(cfgActive));
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSave(0));CHECK(clearOwn());
    CHECK(open82(part82,cfgPart,true));
    CHECK(lookup82(true));
    int active=0;CHECK(cvxPartInqActiveCfg(&active));
    LOG("active\t%d\t%d\t%s\n",active,cfgRows[cfgActive].id,cfgRows[cfgActive].name);
    if(active!=cfgRows[cfgActive].id)return 1;
    for(int i=0;i<nrows;i++)if(i!=cfgActive)CHECK(verify82(i));
    CHECK(verify82(cfgActive));CHECK(clearOwn());
    return 0;
}

static int place82(){
    vxLongPath temp={};
    if(GetFileAttributesA(asm82)!=INVALID_FILE_ATTRIBUTES)return 1;
    snprintf(temp,sizeof temp,"FC_%s",SESSION);
    CHECK(cvxFileNewSingle(temp,VX_FILE_ASSEMBLY,VX_NORMAL_ASSEMBLY,NULL,NULL));
    for(int i=0;i<nplaces;i++){
        const auto &p=cfgPlaces[i];const char *name=cfgRows[p.row].name;
        szwComponentInsertData d={};CHECK(ZwComponentInsertInit(&d));
        if(strlen(part82)>=sizeof d.pathFile||strlen(name)>=sizeof d.configName)return 1;
        strcpy(d.pathFile,part82);strcpy(d.configName,name);
        d.instanceData.copyPart=0;d.instanceData.overwrite=0;d.anchor=1;
        szwMatrix f={0,1,0,0,p.x,0,1,0,p.y,0,0,1,p.z,0,0,0,1};
        CHECK(ZwMatrixIdentityFlagRefresh(&f));d.frame=&f;
        szwEntityHandle h={};CHECK(ZwComponentInsert(d,NULL,&h));
        LOG("placed\t%s\n",name);ZwEntityHandleFree(&h);
    }
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSaveAs(asm82));CHECK(clearOwn());
    CHECK(open82(asm82,cfgAssembly,false));
    int n=0;szwEntityHandle *handles=NULL;
    CHECK(ZwComponentListGet(NULL,-1,0,0,1,&n,&handles));
    if(n!=nplaces)return 1;
    for(int i=0;i<n;i++){
        auto h=handles[i];int lost=1,id=0;
        CHECK(ZwComponentFileLostCheck(h,&lost));
        if(lost)return 1;
        vxLongPath name={},root={},actual={};
        CHECK(ZwComponentFileAndRootGet(h,sizeof name,name,sizeof root,root));
        const char *leaf=strrchr(name,'\\');leaf=leaf?leaf+1:name;
        if(_stricmp(leaf,cfgPart)||cvxPathFindByFileName(leaf,actual,sizeof actual)!=2||_stricmp(actual,part82))return 1;
        szwMatrix f={};CHECK(ZwEntityTransformMatrixGet(h,&f));
        szwEntityHandle c={};CHECK(ZwComponentConfigGet(h,&c));
        CHECK(ZwEntityIdGet(1,&c,&id));ZwEntityHandleFree(&c);
        LOG("instance_id\t%d\t%.15g\t%.15g\t%.15g\n",id,f.xt,f.yt,f.zt);
        int j=0;
        for(;j<nplaces;j++){
            auto &p=cfgPlaces[j];auto &r=cfgRows[p.row];
            if(!p.seen&&id==r.id&&fabs(f.xt-p.x)<1.e-6&&fabs(f.yt-p.y)<1.e-6&&fabs(f.zt-p.z)<1.e-6){
                LOG("instance\t%s\t%s\t%.15g\t%.15g\t%.15g\n",leaf,r.name,f.xt,f.yt,f.zt);
                p.seen=1;break;
            }
        }
        if(j==nplaces)return 1;
    }
    ZwEntityHandleListFree(n,&handles);
    CHECK(clearOwn());return 0;
}

static int task(){
    if(snprintf(folder82,sizeof folder82,"%s\\pack",work)>=(int)sizeof folder82 ||
       snprintf(part82,sizeof part82,"%s\\%s",folder82,cfgPart)>=(int)sizeof part82 ||
       snprintf(asm82,sizeof asm82,"%s\\%s",folder82,cfgAssembly)>=(int)sizeof asm82)return 1;
    CHECK(family82());
    if(nplaces)CHECK(place82());
    return 0;
}
