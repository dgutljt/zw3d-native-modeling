// One new or copied Z3PRT, with isolated one-variable trials after reopening.
#include "zwapi_linkmanager.h"
#include "zwapi_file.h"
#include "zwapi_cmd_shape.h"
#include "zwapi_face.h"
#include "section_drive.inc"
#include <stdlib.h>
#include "part.h"
#ifdef PLATE90
#include "plate90.inc"
#else
#include "drive83_section.inc"
#include "drive83_ring.inc"
#endif
#include "drive83_check.inc"

static int open83(const char *folder, const char *leaf){
    vxLongPath dir={}, file={}, actual={}, active={};
    if(snprintf(dir,sizeof dir,"%s\\%s",work,folder)>=(int)sizeof dir ||
       snprintf(file,sizeof file,"%s\\%s",dir,leaf)>=(int)sizeof file)return 1;
    CHECK(cvxFileOpen(file));
    cvxFileInqActive(active,sizeof active);
    cvxFileDirectoryByLongPath(actual,sizeof actual);
    if(_stricmp(active,leaf)||_stricmp(actual,dir))return 1;
    int n=0;szwPartLinkManagerFileData *links=nullptr;
    CHECK(ZwLinkManagerFileListGet(ZW_LINK_MANAGER_ALL,&n,&links));
    if(n){LOG("blocked\texternal links\t%d\n",n);return 1;}
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    return 0;
}

static int independent83(const char* key, svxVariable &v){
    if(strlen(key)>=sizeof v.Name)return 1;
    strcpy(v.Name,key);
    CHECK(cvxPartVarGet(&v));
    if(v.type!=VX_VAR_NUM || v.sub_type!=VX_VAR_DST ||
       v.unit_type!=VX_UNIT_MILLIMETER || !isfinite(v.Value))return 1;
    if(*v.Expression){
        char *tail=nullptr;
        double d=strtod(v.Expression,&tail);
        if(tail==v.Expression||!isfinite(d)||fabs(d-v.Value)>1e-7)return 1;
        while(*tail==' ')++tail;
        if(*tail&&_stricmp(tail,".mm")&&_stricmp(tail,"mm"))return 1;
    }
    return 0;
}

static int read83(const char *stage,const SectionDriver *expected,const SectionDriver *trial=nullptr){
    LOG("stage83\t%s\n",stage);
    svxAttribute a={};CHECK(cvxPartAtItemGet(VX_AT_MATERIAL,&a));
    if(strcmp(a.data,material83))return 1;
    for(size_t i=0;i<sizeof drivers83/sizeof *drivers83;i++){
        const auto &d=expected[i];
        svxVariable v={};
        CHECK(independent83(d.key,v));
        const double value=trial&&!strcmp(trial->key,d.key)?trial->value:d.value;
        LOG("var83\t%s\t%s\t%.16g\t%.16g\n",stage,d.key,v.Value,value);
        if(fabs(v.Value-value)>1e-7)return 1;
    }
    return check83(stage);
}

static int change83(const SectionDriver *edits,int count){
    svxVariable vars[sizeof drivers83/sizeof *drivers83]={};
    if(count<1||count>(int)(sizeof vars/sizeof *vars))return 1;
    for(int i=0;i<count;i++){
        auto &v=vars[i];
        CHECK(independent83(edits[i].key,v));
        LOG("set83\t%s\t%.16g\t%.16g\n",edits[i].key,v.Value,edits[i].value);
        v.Value=edits[i].value;v.Expression[0]=0;
    }
    CHECK(cvxPartVarSet(count,vars,0));
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSave(0));
    return clearOwn();
}

static int task(){
    vxLongPath part={};
    if(snprintf(part,sizeof part,"%s\\pack\\%s",work,leaf83)>=(int)sizeof part)return 1;
    if(editCount83){
        CHECK(open83("pack",leaf83));
        CHECK(read83("before",before83));
        CHECK(change83(edits83,editCount83));
    }else{
        if(GetFileAttributesA(part)!=INVALID_FILE_ATTRIBUTES)return 1;
        CHECK(cvxFileNewSingle(SESSION,VX_FILE_PART,VX_NORMAL_PART,NULL,NULL));
        CHECK(section83());
        CHECK(ring83());
        svxAttribute a={};
        if(strlen(material83)>=sizeof a.data)return 1;
        strcpy(a.data,material83);CHECK(cvxPartAtItemSet(VX_AT_MATERIAL,&a));
        cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
        CHECK(cvxFileSaveAs(part));CHECK(clearOwn());
    }
    CHECK(open83("pack",leaf83));CHECK(read83("nominal",drivers83));
    if(export83){
        vxLongPath step={};
        if(snprintf(step,sizeof step,"%s\\pack\\%s",work,step83)>=(int)sizeof step ||
           GetFileAttributesA(step)!=INVALID_FILE_ATTRIBUTES)return 1;
        svxSTEPData s={};CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&s));
        s.OutPut=0;s.ExcludeGeom=VX_EXCLUDE_CURVE;
        CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,step,&s));
    }
    CHECK(clearOwn());
    for(int i=0;i<trialCount83;i++){
        const SectionDriver &d=trials83[i];
        vxLongPath path={},leaf={};
        snprintf(leaf,sizeof leaf,"Trial_%s.Z3PRT",d.key);
        if(snprintf(path,sizeof path,"%s\\trial\\%s",work,leaf)>=(int)sizeof path ||
           !CopyFileA(part,path,TRUE))return 1;
        CHECK(open83("trial",leaf));CHECK(change83(&d,1));
        CHECK(open83("trial",leaf));CHECK(read83(d.key,drivers83,&d));CHECK(clearOwn());
    }
    if(trialCount83){
        CHECK(open83("pack",leaf83));CHECK(read83("restored",drivers83));CHECK(clearOwn());
    }
    return 0;
}
