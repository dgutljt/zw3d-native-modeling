// Compiled per task. This module never registers commands or exits ZW3D.
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include "VxApi.h"
#include "zwapi_entity.h"
#include "config.h"
static FILE *fp;
#define LOG(...) do {fprintf(fp,__VA_ARGS__);fflush(fp);} while(0)
#define CHECK(x) do {int rc_=(x);if(rc_){LOG("error\t%d\t%s\t%d\n",__LINE__,#x,rc_);return 1;}} while(0)
static int clearOwn(){
    cvxFileClose2(NULL,2);
    int rc=cvxFileSessionClear(NULL);
    vxLongPath name={};cvxFileInqActive(name,sizeof name);
    return rc || *name!=0;
}
#include JOB_INCLUDE

extern "C" __declspec(dllexport) int ZWSessionTask(const char* name,const char* token,const char* dir){
    static bool started=false;
    if(started || strcmp(name,SESSION) || strcmp(token,TOKEN) || strcmp(dir,work))return 1;
    started=true;
    char path[1024];
    snprintf(path,sizeof path,"%s\\read.log",work);
    HANDLE h=CreateFileA(path,GENERIC_WRITE,0,nullptr,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(h==INVALID_HANDLE_VALUE)return 1;
    CloseHandle(h);
    fp=fopen(path,"a");if(!fp)return 1;
    LOG("session\t%s\t%lu\t%s\n",SESSION,GetCurrentProcessId(),TOKEN);
    LOG("begin\t%s\n",SESSION);
    vxLongPath active={};cvxFileInqActive(active,sizeof active);
    int result=1;
    if(*active)LOG("error\tunexpected active document\n");
    else{
        int prev=0;cvxUserActionStatusGet(&prev);cvxUserActionStatusSet(-2);
        result=task();
        active[0]=0;cvxFileInqActive(active,sizeof active);
        if(*active){
            LOG("error\tactive document after task\n");
            clearOwn();
            result=1;
        }
        cvxUserActionStatusSet(prev);
    }
    LOG("end\t%d\n",result);
    int failed=ferror(fp);
    if(fclose(fp) || failed)return 1;
    return result;
}
