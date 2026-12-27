// Read numeric inputs from history operations. Never reuse an entity id after regeneration.
#pragma once
#include "zwapi_part_history.h"
#include "zwapi_cmd_paramdefine_param.h"
#include "zwapi_general_ent.h"
#include "zwapi_part_var.h"
#include <stdlib.h>
#ifndef ZW_QUERY_FIELDS
#include "zwapi_file.h"
#include "zwapi_linkmanager.h"
#include "part.h"
#endif

struct FieldSnapshot {
    int id=0,n=0;
    bool fallback=false;
    svxFldData* fields=nullptr;
    ~FieldSnapshot(){
        if(fields)cvxFldDataFree(n,&fields);
        if(id>0)cvxDataFree(id);
    }
    int read(int feature){
        int rc=cvxPartInqFtrData(feature,0,&id);
        if(rc||id<=0){
            if(id>0)cvxDataFree(id);
            id=0;fallback=true;
            rc=cvxPartInqFtrData(feature,1,&id);
        }
        if(rc||id<=0)return rc?rc:-1;
        return cvxDataGetAll(id,&n,&fields);
    }
};

static int fieldKind(const char* t){
    if(!strncmp(t,"FtAllExt",8)||!strncmp(t,"FtExtrude",9))return 1;
    if(!strncmp(t,"FtFillet",8))return 2;
    if(!strncmp(t,"FtChamfer",9))return 3;
    return 0;
}
static bool fieldScalar(const svxFldData& f){
    return f.count==1 && f.fld_data && f.fld_data->isNumber && isfinite(f.fld_data->Num)
        && (f.fld_type==VX_FLD_DST||f.fld_type==VX_FLD_NUM||f.fld_type==VX_FLD_ANG);
}
static bool fieldLiteral(const svxFldData& f){
    if(!fieldScalar(f)||f.fld_type!=VX_FLD_DST||f.fld_data->Num<=0)return false;
    const char* text=f.fld_data->Text;
    if(!*text)return true;
    char* tail=nullptr;
    double val=strtod(text,&tail);
    if(tail==text||!isfinite(val)||fabs(val-f.fld_data->Num)>1.e-7)return false;
    while(*tail==' ')++tail;
    return !*tail||!_stricmp(tail,"mm")||!_stricmp(tail,".mm");
}
static void probeFeatureFields(int fid,int order,const char* t,const char* stage){
    const int kind=fieldKind(t);
#ifdef ZW_QUERY_FIELDS
    if(!kind)return;
#else
    if((wantedOrder&&wantedOrder!=order)||(wantedKind&&wantedKind!=kind))return;
#endif
    vxLongName name={};
    if(cvxEntName(fid,name,sizeof name)||strpbrk(name,"\t\r\n"))*name=0;
    FieldSnapshot data;
    int rc=data.read(fid);
    LOG("field_head\t%s\t%d\t%s\t%s\t%s\t%d\n",stage,order,t,name,
        rc?"unavailable":data.fallback?"cached":"evaluated",rc);
    if(rc)return;
    for(int i=0;i<data.n;i++){
        const auto& f=data.fields[i];
        if(!fieldScalar(f))continue;
        const char* unit=f.fld_type==VX_FLD_DST?"mm":f.fld_type==VX_FLD_ANG?"deg":"number";
        double value=f.fld_data->Num;
        if(f.fld_type==VX_FLD_ANG)value*=57.29577951308232;
        const char* label=strpbrk(f.fld_name,"\t\r\n")?"":f.fld_name;
        LOG("field_value\t%s\t%d\t%d\t%s\t%s\t%.16g\t%d\n",stage,order,f.fld_id,label,unit,
            value,(int)(!data.fallback&&*name&&fieldLiteral(f)));
    }
}

#ifndef ZW_QUERY_FIELDS
static int openFieldCopy(){
    vxLongPath dir={},path={},actual={},leaf={};
    if(snprintf(dir,sizeof dir,"%s\\trial",work)>=(int)sizeof dir||
       snprintf(path,sizeof path,"%s\\%s",dir,partLeaf)>=(int)sizeof path)return 1;
    CHECK(cvxFileOpen(path));
    cvxFileInqActive(leaf,sizeof leaf);
    cvxFileDirectoryByLongPath(actual,sizeof actual);
    if(_stricmp(leaf,partLeaf)||_stricmp(dir,actual))return 1;
    int count=0;szwPartLinkManagerFileData* list=nullptr;
    CHECK(ZwLinkManagerFileListGet(ZW_LINK_MANAGER_ALL,&count,&list));
    if(count){LOG("blocked\texternal references\t%d\n",count);return 1;}
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    return 0;
}

static int checkFieldTarget(int id,const char* templ,double expected,svxVariable& variable){
    vxLongName name={};
    if(!fieldKind(templ)||strcmp(templ,wantedTemplate))return 1;
    CHECK(cvxEntName(id,name,sizeof name));
    if(!*name||strcmp(name,wantedName)||strpbrk(name,"<>:\n\r\t"))return 1;
    FieldSnapshot data;
    CHECK(data.read(id));
    if(data.fallback)return 1;
    int matches=0;
    for(int i=0;i<data.n;i++){
        const auto& f=data.fields[i];
        if(f.fld_id!=wantedField)continue;
        if(!fieldLiteral(f)||fabs(f.fld_data->Num-expected)>1.e-7)return 1;
        matches++;
    }
    if(matches!=1)return 1;
    int n=snprintf(variable.Name,sizeof variable.Name,"<%s:%d>",name,wantedField);
    if(n<=0||n>=(int)sizeof variable.Name)return 1;
    variable.type=VX_VAR_NUM;
    variable.sub_type=VX_VAR_DST;
    variable.unit_type=VX_UNIT_MILLIMETER;
    variable.Value=newValue;
    return 0;
}

static int fieldPass(const char* stage,double value,svxVariable& variable){
    int n=0,*ids=nullptr;
    CHECK(cvxPartInqFtrList(&n,&ids));
    int found=0;
    for(int i=0;i<n;i++){
        vxName t={};char status=-1;
        CHECK(cvxPartInqFtrTemplate(ids[i],t));
        if(changeField){
            CHECK(cvxPartInqFtrRegenStat(ids[i],&status));if(status)return 1;
            vxLongName key={};
            if(!cvxEntName(ids[i],key,sizeof key)&&!strcmp(key,wantedName))++found;
            if(i+1==wantedOrder)CHECK(checkFieldTarget(ids[i],t,value,variable));
        }
        probeFeatureFields(ids[i],i+1,t,stage);
    }
    if(ids)ZwMemoryFree((void**)&ids);
    if(!changeField)return 0;
    if(found!=1||wantedOrder>n||!*variable.Name)return 1;
    ids=nullptr;
    int count=0;
    CHECK(cvxPartInqShapes(NULL,NULL,&count,&ids));
    if(count!=1)return 1;
    svxMassProp mass={};CHECK(cvxPartInqShapeMass(ids[0],0.,&mass));
    ZwMemoryFree((void**)&ids);
    if(!isfinite(mass.Volume)||mass.Volume<=0)return 1;
    LOG("field_body\t%s\t%d\t%.16g\n",stage,n,mass.Volume);
    return 0;
}

static int task(){
    CHECK(openFieldCopy());
    svxVariable variable={};
    CHECK(fieldPass("nominal",oldValue,variable));
    if(!changeField)return clearOwn();
    CHECK(cvxPartVarSet(1,&variable,0));
    CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
    CHECK(cvxFileSave(0));CHECK(clearOwn());
    CHECK(openFieldCopy());
    svxVariable saved={};CHECK(fieldPass("after",newValue,saved));
    return clearOwn();
}
#endif
