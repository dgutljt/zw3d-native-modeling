// Fixed callback on one private desktop. Only a fresh authenticated request
// can activate one bundled task, in this host's own folder, exactly once.
#include <windows.h>
#include <bcrypt.h>
#include <stdio.h>
#include <string.h>
#include <stddef.h>
#include "VxApi.h"
#include "zwapi_global_apply.h"
#include "config.h"

#pragma pack(push,1)
struct Request {
    DWORD seq,pid,action;
    char name[16],token[41],dir[160];
    BYTE sha[32];
};
#pragma pack(pop)
struct Slot {
    volatile LONG state;
    DWORD code;
    Request req;
    BYTE mac[32];
    volatile BYTE startup;  // Byte 301, outside the signed request.
};
static_assert(sizeof(Request)==261 && sizeof(Slot)==304);
static_assert(offsetof(Slot,startup)==301);
static Slot *slot;
static HANDLE mapping;
static DWORD lastSeq;
static bool registered,poisoned;
static bool observing;
static char key[65];

// An application notification is only a hint to try a read-only probe.
// Never run a command in the reactor or authorize a model change here.
static int onStarted(){
    if(slot)slot->startup=2;
    return 0;
}

static void observeStartup(){
    char mode[8]={};
    const auto length=GetEnvironmentVariableA("ZW3D_HOST_READY",mode,sizeof mode);
    if(length && (length!=5 || strcmp(mode,"probe")))return;
    szwApplicationReactorData data={};
    strcpy(data.uniqueName,SESSION);
    data.callbackFunction=onStarted;
    slot->startup=1;
    observing=ZwApplicationReactorSet(ZW_APPLICATION_STARTED,data)==ZW_API_NO_ERROR;
    if(!observing)slot->startup=3;
}

static bool match(){
    char token[96]={},desk[96]={},folder[1024]={};DWORD n=0;
    if(GetEnvironmentVariableA("ZW_NATIVE_JOB",token,sizeof token)!=40
       || GetEnvironmentVariableA("ZW_NATIVE_DIR",folder,sizeof folder)!=strlen(work)
       || !GetUserObjectInformationA(GetThreadDesktop(GetCurrentThreadId()),UOI_NAME,desk,sizeof desk,&n))return false;
    return !strcmp(token,TOKEN) && !strcmp(desk,SESSION) && !_stricmp(folder,work);
}

static bool checkHash(BYTE *data,DWORD size,const BYTE *expected,bool auth){
    BCRYPT_ALG_HANDLE alg=nullptr;
    BCRYPT_HASH_HANDLE hash=nullptr;
    BYTE digest[32]={};
    bool ok=BCryptOpenAlgorithmProvider(&alg,BCRYPT_SHA256_ALGORITHM,nullptr,
                                       auth?BCRYPT_ALG_HANDLE_HMAC_FLAG:0)==0
         && BCryptCreateHash(alg,&hash,nullptr,0,auth?(BYTE*)key:nullptr,auth?64:0,0)==0
         && BCryptHashData(hash,data,size,0)==0
         && BCryptFinishHash(hash,digest,sizeof digest,0)==0;
    if(hash)BCryptDestroyHash(hash);
    if(alg)BCryptCloseAlgorithmProvider(alg,0);
    unsigned diff=0;
    for(unsigned i=0;i<sizeof digest;i++)diff|=digest[i]^expected[i];
    return ok && !diff;
}

static bool verifiedFile(HANDLE file,const BYTE *expected){
    BY_HANDLE_FILE_INFORMATION info={};
    if(!GetFileInformationByHandle(file,&info) || info.nNumberOfLinks!=1
       || (info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT)
       || info.nFileSizeHigh || !info.nFileSizeLow || info.nFileSizeLow>128*1024*1024)return false;
    HANDLE map=CreateFileMappingW(file,nullptr,PAGE_READONLY,0,0,nullptr);
    if(!map)return false;
    BYTE *view=(BYTE*)MapViewOfFile(map,FILE_MAP_READ,0,0,0);
    bool ok=view && checkHash(view,info.nFileSizeLow,expected,false);
    if(view)UnmapViewOfFile(view);
    CloseHandle(map);
    return ok;
}

static DWORD executeTask(const Request& r){
    if(r.name[14] || strncmp(r.name,"ZT",2) || strspn(r.name+2,"0123456789abcdef")!=12
       || r.token[40] || r.dir[159])return 11;
    char path[1024];
    snprintf(path,sizeof path,"%s\\%s.dll",work,r.name);
    if(GetModuleHandleA(path))return 12;
    // Keep a deny-write, deny-delete handle from hashing through FreeLibrary.
    HANDLE f=CreateFileA(path,GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,
                         FILE_FLAG_OPEN_REPARSE_POINT,nullptr);
    if(f==INVALID_HANDLE_VALUE)return 13;
    DWORD error=14;
    if(verifiedFile(f,r.sha)){
        HMODULE module=LoadLibraryExA(path,nullptr,
            LOAD_LIBRARY_SEARCH_APPLICATION_DIR|LOAD_LIBRARY_SEARCH_SYSTEM32);
        if(module){
            using Job=int (*)(const char*,const char*,const char*);
            auto fn=(Job)GetProcAddress(module,"ZWSessionTask");
            error=!fn?16:fn(r.name,r.token,r.dir)?17:0;
            if(!FreeLibrary(module) || GetModuleHandleA(path))error=18;
        }else error=1000+GetLastError();
    }
    CloseHandle(f);
    return error;
}

static int dispatch(int){
    if(!slot || !match() || InterlockedCompareExchange(&slot->state,2,1)!=1)return 1;
    Request r=slot->req;
    DWORD error=10;
    if(r.pid==GetCurrentProcessId() && r.seq==lastSeq+1 &&
       checkHash((BYTE*)&r,sizeof r,slot->mac,true)){
        lastSeq=r.seq;
        if(r.action==2){
            InterlockedExchange(&slot->state,5);
            cvxNotifyExit(0);
            return 0;
        }
        if(!poisoned && r.action==3 && r.seq==1 && observing && slot->startup==2){
            // Same registered command, HMAC, process, desktop and user session
            // as an ordinary task. No task DLL or document is loaded.
            vxLongPath active={};
            cvxFileInqActive(active,sizeof active);
            error=*active?19:0;
        }
        if(!poisoned && r.action==1)error=executeTask(r);
    }
    if(error)poisoned=true;
    slot->code=error;
    InterlockedExchange(&slot->state,error?4:3);
    return error?1:0;
}

extern "C" __declspec(dllexport) int BEGIN_JOB(int,void*){
    if(!match())return 0;
    if(GetEnvironmentVariableA("ZW_NATIVE_CHANNEL",key,sizeof key)!=64)return 1;
    char tag[64];snprintf(tag,sizeof tag,"Local\\ZWSession_%.32s",key);
    mapping=OpenFileMappingA(FILE_MAP_READ|FILE_MAP_WRITE,FALSE,tag);
    if(!mapping)return 1;
    slot=(Slot*)MapViewOfFile(mapping,FILE_MAP_READ|FILE_MAP_WRITE,0,0,sizeof(Slot));
    if(!slot || slot->state || cvxCmdFunc(SESSION,(void*)dispatch,VX_CODE_GENERAL))return 1;
    registered=true;
    observeStartup();
    char path[1024];snprintf(path,sizeof path,"%s\\read.log",work);
    FILE *fp=fopen(path,"w");if(!fp)return 1;
    fprintf(fp,"session\t%s\t%lu\t%s\n",SESSION,GetCurrentProcessId(),TOKEN);
    return fclose(fp)?1:0;
}

extern "C" __declspec(dllexport) int END_JOB(int,void*){
    if(observing){
        szwApplicationReactorData data={};
        strcpy(data.uniqueName,SESSION);
        ZwApplicationReactorSet(ZW_APPLICATION_STARTED,data);
        observing=false;
    }
    Slot* active=slot;slot=nullptr;
    if(registered)cvxCmdFuncUnload(SESSION);
    if(active)UnmapViewOfFile(active);
    if(mapping)CloseHandle(mapping);
    SecureZeroMemory(key,sizeof key);
    return 0;
}
