// Edit only a staged standalone part, validate saved result after a fresh open.
#include "zwapi_linkmanager.h"
#include "zwapi_file.h"
#include <stdlib.h>
struct EditDriver { const char* key; double value; };
#include "part.h"

static int openLocalPart(const char* folder,const char* leaf) {
    vxLongPath dir={},file={},actual={},active={};
    snprintf(dir,sizeof dir,"%s\\%s",work,folder);
    snprintf(file,sizeof file,"%s\\%s",dir,leaf);
    CHECK(cvxFileOpen(file));
    cvxFileInqActive(active,sizeof active);
    cvxFileDirectoryByLongPath(actual,sizeof actual);
    if(_stricmp(active,leaf)||_stricmp(dir,actual))return 1;
    int count=0;szwPartLinkManagerFileData* linked=NULL;
    CHECK(ZwLinkManagerFileListGet(ZW_LINK_MANAGER_ALL,&count,&linked));
    if(count){LOG("blocked\texternal references\t%d\n",count);return 1;}
    return 0;
}
static bool canSet(const svxVariable &v) {
    if(v.type!=VX_VAR_NUM||v.sub_type!=VX_VAR_DST||v.unit_type!=VX_UNIT_MILLIMETER)return false;
    if(!*v.Expression)return true;
    char* tail=NULL;
    double number=strtod(v.Expression,&tail);
    if(tail==v.Expression||!isfinite(number)||!isfinite(v.Value)||fabs(number-v.Value)>1e-7)return false;
    if(!_stricmp(tail,".mm"))return tail[-1]!='.';
    while(*tail==' ')++tail;
    return !*tail||!_stricmp(tail,"mm");
}
// A validated standalone revision may be inspected as it was persisted.
// Never skip feature status, variable, body or reference checks.
static int inspectEdit(const char* phase, int* outCount=NULL, svxVariable** outVars=NULL,
                       bool regenerate=true) {
    auto tick=GetTickCount64();
    auto elapsed=[&](const char* name){
        const auto now=GetTickCount64();
        LOG("edit_ms\t%s\t%s\t%llu\n",phase,name,(unsigned long long)(now-tick));
        tick=now;
    };
    if(regenerate){CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));}
    else if(strcmp(phase,"before"))return 1;
    elapsed(regenerate?"history":"persisted");
    if(preserveName) {
        vxLongPath rootName={};
        cvxRootInqActive(rootName,sizeof rootName);
        if(!*rootName||strpbrk(rootName,"\r\n\t"))return 1;
        LOG("edit_root\t%s\t%s\n",phase,rootName);
    }
    int n=0,*ids=NULL;
    svxVariable* vars=NULL;
    CHECK(cvxPartInqVars(NULL,NULL,&n,&vars));
    for(int i=0;i<n;++i) {
        auto &v=vars[i];
        if(strpbrk(v.Name,"\r\n\t")||strpbrk(v.Expression,"\r\n\t"))return 1;
        LOG("var\t%s\t%s\t%.16g\t%d\t%d\t%d\t%d\t%s\n",phase,v.Name,v.Value,
            (int)v.type,(int)v.sub_type,(int)v.unit_type,(int)canSet(v),v.Expression);
    }
    if(outVars){*outVars=vars;*outCount=n;}
    else if(vars)ZwMemoryFree((void**)&vars);
    svxAttribute a={};CHECK(cvxPartAtItemGet(VX_AT_MATERIAL,&a));
    LOG("material\t%s\t%s\n",phase,a.data);
    elapsed("variables_material");
    CHECK(cvxPartInqFtrList(&n,&ids));
    for(int j=0;j<n;++j) {
        vxName t={};char st=-1;
        CHECK(cvxPartInqFtrTemplate(ids[j],t));
        CHECK(cvxPartInqFtrRegenStat(ids[j],&st));
        LOG("feature\t%s\t%d\t%s\t%d\n",phase,j,t,(int)st);
        if(st)return 1;
    }
    if(ids)ZwMemoryFree((void**)&ids);
    elapsed("features");
    ids=NULL;CHECK(cvxPartInqShapes(NULL,NULL,&n,&ids));
    if(n<1)return 1;
    for(int i=0;i<n;++i) {
        svxBndBox b={};svxMassProp m={};
        CHECK(cvxPartInqShapeBox(ids[i],NULL,&b));
        CHECK(cvxPartInqShapeMass(ids[i],0.,&m));
        LOG("shape\t%s\t%d\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\n",
            phase,i,m.Volume,b.X.min,b.Y.min,b.Z.min,b.X.max,b.Y.max,b.Z.max);
    }
    ZwMemoryFree((void**)&ids);
    elapsed("shapes_mass");
    return 0;
}
#ifndef QUICK_BATCH
static int task() {
    vxLongPath nominal={},exchange={};
    snprintf(nominal,sizeof nominal,"%s\\pack\\%s",work,editedLeaf);
    snprintf(exchange,sizeof exchange,"%s\\pack\\%s",work,stepLeaf);
    if(GetFileAttributesA(nominal)!=INVALID_FILE_ATTRIBUTES||
       GetFileAttributesA(exchange)!=INVALID_FILE_ATTRIBUTES)return 1;
    CHECK(openLocalPart("source",sourceLeaf));
    CHECK(inspectEdit("before"));
    if(!editCount){CHECK(clearOwn());return 0;}
    if(preserveName) {
        CHECK(clearOwn());
        vxLongPath src={};
        int n=snprintf(src,sizeof src,"%s\\source\\%s",work,sourceLeaf);
        if(n<0||n>=(int)sizeof src||_stricmp(sourceLeaf,editedLeaf)||!CopyFileA(src,nominal,TRUE))return 1;
        CHECK(openLocalPart("pack",editedLeaf));
        CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    }
    svxVariable changes[sizeof(edits)/sizeof(*edits)]={};
    for(int i=0;i<editCount;++i) {
        auto &v=changes[i];
        if(strlen(edits[i].key)>=sizeof v.Name)return 1;
        strcpy(v.Name,edits[i].key);CHECK(cvxPartVarGet(&v));
        if(!canSet(v)){
            LOG("blocked\tdriver\t%s\t%d\t%d\t%d\t%s\n",v.Name,(int)v.type,
                (int)v.sub_type,(int)v.unit_type,v.Expression);return 1;
        }
        v.Value=edits[i].value;v.Expression[0]=0;
    }
    CHECK(cvxPartVarSet(editCount,changes,0));
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    if(preserveName){CHECK(cvxFileSave(0));}
    else {CHECK(cvxFileSaveAs(nominal));}
    CHECK(clearOwn());
    CHECK(openLocalPart("pack",editedLeaf));CHECK(inspectEdit("after"));
    svxSTEPData step={};
    CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&step));step.OutPut=0;
    if(preserveName)step.ExcludeGeom=VX_EXCLUDE_CURVE;
    CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,exchange,&step));
    CHECK(clearOwn());
    CHECK(openLocalPart("source",sourceLeaf));CHECK(inspectEdit("baseline"));CHECK(clearOwn());
    return 0;
}
#endif
