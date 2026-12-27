// Generated part.h instantiates the same modeling operations for each independent part.
#include "feature_base.inc"
#define FEATURE_BATCH

// The saved file stays closed. Only the fresh run's disposable copy is edited.
static int openCheckpoint(int completed,bool save){
    vxLongPath leaf={},copy={},active={},folder={};
    snprintf(leaf,sizeof leaf,"continued%d.Z3PRT",completed);
    if(snprintf(copy,sizeof copy,"%s\\%s",work,leaf)>=(int)sizeof copy)return 1;
    if(save){
        vxLongPath path={};
        if(snprintf(path,sizeof path,"%s\\checkpoint%d.Z3PRT",work,completed)>=(int)sizeof path ||
           GetFileAttributesA(path)!=INVALID_FILE_ATTRIBUTES ||
           GetFileAttributesA(copy)!=INVALID_FILE_ATTRIBUTES)return 1;
        CHECK(cvxFileSaveAs(path));
        CHECK(clearOwn());
        if(!CopyFileA(path,copy,TRUE))return 1;
    }
    DWORD attrs=GetFileAttributesA(copy);
    if(attrs==INVALID_FILE_ATTRIBUTES||(attrs&(FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT)))return 1;
    CHECK(cvxFileOpen(copy));
    cvxFileInqActive(active,sizeof active);
    cvxFileDirectoryByLongPath(folder,sizeof folder);
    return _stricmp(leaf,active)||_stricmp(work,folder);
}

#include "part.h"
