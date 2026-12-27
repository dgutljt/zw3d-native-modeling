// One job per isolated ZW3D 2026 process. No interactive files or external commands.
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include "VxApi.h"
#include "zwapi_entity.h"
#include "config.h"
static FILE *fp;
static bool registered=false, started=false;
#define LOG(...) do {fprintf(fp,__VA_ARGS__);fflush(fp);} while(0)
#define CHECK(x) do {int rc_=(x);if(rc_){LOG("error\t%d\t%s\t%d\n",__LINE__,#x,rc_);return 1;}} while(0)
static int clearOwn(){
    cvxFileClose2(NULL,2);
    cvxFileSessionClear(NULL);
    vxLongPath name={};cvxFileInqActive(name,sizeof name);
    return *name!=0;
}
#include JOB_INCLUDE
static bool match(){
    char token[96]={},desk[96]={},folder[1024]={};DWORD n=0;
    if(!GetEnvironmentVariableA("ZW_NATIVE_JOB",token,sizeof token)
       ||!GetEnvironmentVariableA("ZW_NATIVE_DIR",folder,sizeof folder)
       ||!GetUserObjectInformationA(GetThreadDesktop(GetCurrentThreadId()),UOI_NAME,desk,sizeof desk,&n))return false;
    return !strcmp(token,TOKEN) && !strcmp(desk,SESSION) && !_stricmp(folder,work);
}
static int runOnce(int){
    if(started || !match())return 1;
    started=true;
    LOG("begin\t%s\n",SESSION);
    char active[1024]={};cvxFileInqActive(active,sizeof active);
    if(*active){LOG("error\tunexpected active document\n");return 1;}
    int prev=0;cvxUserActionStatusGet(&prev);cvxUserActionStatusSet(-2);
    int result=task();
    if(result){
        cvxFileInqActive(active,sizeof active);
        if(*active)clearOwn();
    }
    cvxUserActionStatusSet(prev);
    LOG("end\t%d\n",result);
    cvxNotifyExit(0);
    return result;
}
extern "C" __declspec(dllexport) int BEGIN_JOB(int,void*){
    if(!match())return 0;
    char logfile[1024];snprintf(logfile,sizeof logfile,"%s\\read.log",work);
    fp=fopen(logfile,"w");if(!fp)return 1;
    cvxCmdFunc(SESSION,(void*)runOnce,VX_CODE_GENERAL);
    registered=true;
    LOG("session\t%s\t%lu\t%s\n", SESSION,GetCurrentProcessId(),TOKEN);
    return 0;
}
extern "C" __declspec(dllexport) int END_JOB(int,void*){
    if(registered)cvxCmdFuncUnload(SESSION);
    if(fp)fclose(fp);
    return 0;
}
