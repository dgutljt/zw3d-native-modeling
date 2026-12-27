// The Python caller has already isolated and fingerprinted every trial.
struct QuickDriver { const char* key; double target, before; bool checkBefore; };
struct QuickPart { const char* leaf; const char* step; const QuickDriver* drivers; int count; };
#define QUICK_BATCH
#include "edit.inc"

static int applyDrivers(const QuickPart &part,int n,const svxVariable* vars){
    svxVariable changes[64]={};
    if(part.count<1 || part.count>64)return 1;
    for(int i=0;i<part.count;++i){
        const auto &d=part.drivers[i];
        const svxVariable* v=NULL;
        for(int j=0;j<n;++j)if(!strcmp(vars[j].Name,d.key)){
            if(v)return 1;
            v=&vars[j];
        }
        if(!v || !canSet(*v) || !isfinite(v->Value) ||
           (d.checkBefore && fabs(v->Value-d.before)>1e-7) || fabs(v->Value-d.target)<=1e-7){
            LOG("blocked\tdriver\t%s\t%s\n",part.leaf,d.key);
            return 1;
        }
        changes[i]=*v;
        changes[i].Value=d.target;
        changes[i].Expression[0]=0;
    }
    CHECK(cvxPartVarSet(part.count,changes,0));
    return 0;
}

static int task(){
    for(const auto &part:batchParts){
        LOG("batch_part\t%s\n",part.leaf);
        if(!part.count){
            CHECK(openLocalPart("source",part.leaf));
            CHECK(inspectEdit("before"));
        }else{
            CHECK(openLocalPart("trial",part.leaf));
            int n=0;svxVariable* vars=NULL;
            CHECK(inspectEdit("before",&n,&vars));
            int rc=applyDrivers(part,n,vars);
            if(vars)ZwMemoryFree((void**)&vars);
            if(rc)return rc;
            CHECK(ZwEntityAutoRegen(ZW_REGEN_FOR_HISTORY,1));
            CHECK(cvxFileSave(0));
            CHECK(clearOwn());
            CHECK(openLocalPart("trial",part.leaf));
            CHECK(inspectEdit("after"));
            if(part.step){
                vxLongPath file={};
                int size=snprintf(file,sizeof file,"%s\\trial\\%s",work,part.step);
                if(size<0 || size>=(int)sizeof file || GetFileAttributesA(file)!=INVALID_FILE_ATTRIBUTES)return 1;
                svxSTEPData step={};
                CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STEP,0,&step));
                step.OutPut=0;step.ExcludeGeom=VX_EXCLUDE_CURVE;
                CHECK(cvxFileExport(VX_EXPORT_TYPE_STEP,file,&step));
            }
        }
        CHECK(clearOwn());
        LOG("batch_done\t%s\n",part.leaf);
    }
    return 0;
}
