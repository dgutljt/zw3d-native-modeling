// Each direct parent is processed in a private folder. No filesystem rename of CAD files.
#define task unusedReadTask
#include "inspect.inc"
#undef task
#include <stdlib.h>
static int editParent(const char *folder,const char *file){
    if(snprintf(root,sizeof root,"%s\\%s",work,folder)>=(int)sizeof root)return 1;
    CHECK(openOne(file));
    int count=0; szwFileRootItem *files=nullptr;
    CHECK(ZwFileRenameLinkedFileListGet(0,0,&count,&files));
    if(count<1||!files)return 1;
    szwFileRenameItem *items=(szwFileRenameItem*)calloc(count,sizeof(szwFileRenameItem));
    if(!items)return 1;
    int k=0;
    for(int j=0;j<count;j++){
        auto &src=files[j]; const char* current=base(src.filePath);
        CHECK(valid(current,src.filePath,2));
        for(const auto &r:mapping){
            if(strcmp(r.oldName,current)||!strcmp(r.oldName,r.newName))continue;
            if(!strcmp(current,file)&&!r.top)continue;
            auto &dst=items[k++];
            if(strlen(src.filePath)>=sizeof dst.oldFileName||strlen(src.rootName)>=sizeof dst.oldRootName||
               strlen(r.newName)>=sizeof dst.newFileName||strlen(r.newName)-6>=sizeof dst.newRootName)return 1;
            strcpy(dst.oldFileName,src.filePath);
            strcpy(dst.oldRootName,src.rootName);
            strcpy(dst.newFileName,r.newName);
            const char *extension=strrchr(r.newName,'.');
            if(!extension||extension-r.newName>=sizeof dst.newRootName)return 1;
            memcpy(dst.newRootName,r.newName,extension-r.newName);
            LOG("rename\t%s\t%s\t%s\n",file,current,r.newName);
            break;
        }
    }
    ZwMemoryFree((void**)&files);
    if(k){
        szwFileRenameData request={k,items,0,0};
        LOG("rename_batch\t%s\t%d\n",file,k);
        CHECK(ZwFileListRename(request));
    }
    free(items);
    vxLongPath now={},dir={};
    cvxFileInqActive(now,sizeof now);
    cvxFileDirectoryByLongPath(dir,sizeof dir);
    if(*now){
        if(_stricmp(dir,root))return 1;
        if(k)CHECK(cvxFileSave3(0,1,1));
        CHECK(clearOwn());
    }else cvxFileSessionClear(NULL);
    return 0;
}
static int task(){
    cvxFileSessionClear(NULL);
    for(auto &op:ops){
        if(op.edit){ CHECK(editParent(op.a,op.b)); }
        else {
            vxLongPath src={},dest={};
            if(snprintf(src,sizeof src,"%s\\%s",work,op.a)>=(int)sizeof src ||
               snprintf(dest,sizeof dest,"%s\\%s",work,op.b)>=(int)sizeof dest)return 1;
            if(!CopyFileA(src,dest,TRUE)){
                LOG("copy_error\t%lu\t%s\t%s\n",GetLastError(),src,dest);
                return 1;
            }
        }
    }
    return 0;
}
