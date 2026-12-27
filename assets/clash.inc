// Read-only checks on all selected leaf occurrences in a private assembly copy.
#define task inspectForClash
#include "inspect.inc"
#undef task
#include "zwapi_math.h"

struct Occurrence {
    svxEntPath entity;
    char key[16*V_PP_LEN+1];
    vxLongPath name;
    int index;
};
static bool selectItem(const Occurrence &c,const char *key){
    return !strcmp(c.key,key)||!strcmp(c.name,key);
}
static bool matches(const Occurrence &a,const Occurrence &b){
    if(!chosen[0][0])return true;
    for(int i=0;chosen[i][0];i++){
        auto &p=chosen[i];
        if((selectItem(a,p[0])&&selectItem(b,p[1]))||
           (selectItem(a,p[1])&&selectItem(b,p[0])))return true;
    }
    return false;
}
static int task(){
    CHECK(inspectForClash());
    vxLongPath path={};snprintf(path,sizeof path,"%s\\%s",root,clashRoot);
    CHECK(cvxFileOpen(path));
    vxLongPath active={},dir={};cvxFileInqActive(active,sizeof active);
    cvxFileDirectoryByLongPath(dir,sizeof dir);
    if(_stricmp(active,clashRoot)||_stricmp(dir,root))return 1;
    int n=0;
    szwEntityHandle *h=NULL;
    CHECK(ZwComponentListGet(NULL,-1,0,0,1,&n,&h));
    Occurrence *parts=(Occurrence*)calloc(n,sizeof(Occurrence));if(!parts)return 1;
    int count=0;
    for(int j=0;j<n;j++){
        vxLongPath file={},part={},full={};int lost=-1;
        CHECK(ZwComponentFileAndRootGet(h[j],sizeof file,file,sizeof part,part));
        CHECK(ZwComponentFileLostCheck(h[j],&lost));if(lost)return 1;
        int found=cvxPathFindByFileName(base(file),full,sizeof full);
        CHECK(valid(base(file),full,found));
        const char *ext=strrchr(file,'.');
        if(!ext||_stricmp(ext,".Z3PRT"))continue;
        Occurrence &e=parts[count++];e.index=j;strcpy(e.name,base(file));
        CHECK(ZwEntityPathGet(1,&h[j],&e.entity));
        if(e.entity.Count<=0||e.entity.Count>V_PP_LEN)return 1;
        for(int k=0;k<e.entity.Count;k++)
            sprintf(e.key+strlen(e.key),"%s%d",k?"/":"",e.entity.Id[k]);
        szwMatrix m={};CHECK(ZwEntityTransformMatrixGet(h[j],&m));
        fprintf(fp,"position\t%s\t%s",e.key,e.name);matrix(m);LOG("\n");
    }
    if(count<2||(!chosen[0][0]&&count>128))return 1;
    for(int j=0;j<count;j++)for(int k=j+1;k<count;k++){
        Occurrence &a=parts[j],&b=parts[k]; if(!matches(a,b))continue;
        int hit=-1,dr=-1;double vol=0,d=-1;
        int err=ZwComponentShapeInterferenceCheck(h[a.index],h[b.index],0,0,&hit,&vol);
        if(!err&&!hit&&measureGap){
            dr=cvxEntGetDistanceByPath(&a.entity,&b.entity,NULL,NULL,&d);
        }
        LOG("pairStatus\t%s\t%s\t%d\t%d\t%.16g\t%d\t%.16g\n",a.key,b.key,err,hit,vol,dr,d);
    }
    free(parts);ZwEntityHandleListFree(n,&h);
    CHECK(clearOwn());return 0;
}
