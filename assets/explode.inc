// Replay translation stages on fresh unconstrained instances. Persist a separate fixed snapshot.
#define BUILD_STAGES
#include "assemble.inc"

static int task(){
    if(snprintf(root,sizeof root,"%s\\pack",work)>=(int)sizeof root)return 1;
    vxLongPath temp={};
    snprintf(temp,sizeof temp,"Expl_%s",SESSION);
    CHECK(cvxFileNewSingle(temp,VX_FILE_ASSEMBLY,VX_NORMAL_ASSEMBLY,NULL,NULL));
    szwEntityHandle handles[instanceCount]={};
    for(int j=0;j<instanceCount;j++){
        vxLongPath path={}; CHECK(absoluteName(plans[0].items[j].name,path));
        szwComponentInsertData d={}; CHECK(ZwComponentInsertInit(&d));
        if(strlen(path)>=sizeof d.pathFile)return 1;
        strcpy(d.pathFile,path); d.anchor=0;d.root[0]=0;
        d.instanceData.overwrite=0;d.instanceData.copyPart=0;
        const double *r=original[j];
        szwMatrix m={0,r[0],r[1],r[2],r[3],r[4],r[5],r[6],r[7],r[8],r[9],r[10],r[11],0,0,0,1};
        CHECK(ZwMatrixIdentityFlagRefresh(&m));d.frame=&m;
        CHECK(ZwComponentInsert(d,NULL,&handles[j]));
    }
    for(int k=0;k<=2*stageCount;k++){
        const int current=(k<=stageCount?k:2*stageCount-k);
        for(int j=0;j<instanceCount;j++){
            if(!k)continue;
            const double *r=original[j];
            szwMatrix m={0,r[0],r[1],r[2],r[3],r[4],r[5],r[6],r[7],r[8],r[9],r[10],r[11],0,0,0,1};
            for(const auto &a:motions)if(a.item==j && a.phase<=current){
                m.xt+=a.x;m.yt+=a.y;m.zt+=a.z;
            }
            CHECK(ZwMatrixIdentityFlagRefresh(&m));
            CHECK(ZwEntityMatrixSet(handles[j],m));
        }
        for(int j=0;j<instanceCount;j++){
            szwMatrix m={};CHECK(ZwEntityTransformMatrixGet(handles[j],&m));
            vxLongPath name={},part={},full={};int lost=0;
            CHECK(ZwComponentFileAndRootGet(handles[j],sizeof name,name,sizeof part,part));
            CHECK(ZwComponentFileLostCheck(handles[j],&lost));
            if(lost||_stricmp(base(name),plans[0].items[j].name))return 1;
            CHECK(valid(base(name),full,cvxPathFindByFileName(base(name),full,sizeof full)));
            fprintf(fp,"stage\t%d\t%d",k,j);matrix(m);LOG("\n");
        }
    }
    for(auto &h:handles)ZwEntityHandleFree(&h);
    CHECK(clearOwn());
    return buildAssembly();
}
