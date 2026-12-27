#include "zwapi_part_opts.h"
// Isolated ZW3D 2026 job. Start with a single active, staged part. Leave no file open.
#include "zwapi_cmd_assembly.h"
#include "zwapi_asm_comp.h"
#include "zwapi_brep_shape.h"
#include "zwapi_math_matrix.h"
#include "zwapi_file.h"
#include <stdlib.h>

namespace split78 {
struct Ids {
    int count=0,*list=NULL;
    ~Ids(){if(list)ZwMemoryFree((void**)&list);}
};
struct Shape {
    int id;
    double g[11]; // volume, bounds, centroid and surface area
};
struct Storage {
    Shape *items;
    ~Storage(){free(items);}
};

static int plainPart(){
    ezwFileType kind=ZW_FILE_ALL;
    CHECK(ZwFileTypeGet(NULL,&kind));
    Ids comps;
    CHECK(cvxPartInqComps(NULL,NULL,&comps.count,&comps.list));
    if(kind!=ZW_FILE_PART || comps.count){
        LOG("split78_wrong_input\t%d\t%d\n",(int)kind,comps.count);return 1;
    }
    return 0;
}
static int measure(int id,Shape &out){
    int open=-1;
    CHECK(cvxPartInqShapeOpen(id,&open));
    if(open){LOG("split78_open_shape\t%d\n",id);return 1;}
    svxBndBox b={};svxMassProp m={};
    CHECK(cvxPartInqShapeBox(id,NULL,&b));
    CHECK(cvxPartInqShapeMass(id,0.,&m));
    out={id,{m.Volume,b.X.min,b.Y.min,b.Z.min,b.X.max,b.Y.max,b.Z.max,
             m.Center.x,m.Center.y,m.Center.z,m.Area}};
    for(double v:out.g)if(!isfinite(v))return 1;
    return m.Volume<=0. || m.Area<=0.;
}
static int filename(const char *dir,int index,vxLongPath &path,vxLongName &name){
    int n=snprintf(name,sizeof name,"Body_%04d.Z3PRT",index+1);
    if(n<=0 || n>=(int)sizeof name)return 1;
    n=snprintf(path,sizeof path,"%s\\%s",dir,name);
    return n<=0 || n>=(int)sizeof path;
}
static int available(const char *path){
    if(GetFileAttributesA(path)==INVALID_FILE_ATTRIBUTES && GetLastError()==ERROR_FILE_NOT_FOUND)return 0;
    LOG("split78_not_new\t%s\n",path);return 1;
}
static int expect(const char *name,const char *dir){
    vxLongPath active={},folder={};
    cvxFileInqActive(active,sizeof active);cvxFileDirectoryByLongPath(folder,sizeof folder);
    if(_stricmp(active,name) || _stricmp(folder,dir)){
        LOG("split78_wrong_file\t%s\t%s\t%s\n",name,active,folder);return 1;
    }
    return 0;
}
static int publish(int id,const char *path,const char *name,const char *dir,
                   const char *source,const char *sourceDir){
    CHECK(expect(source,sourceDir));
    CHECK(available(path));
    // Only the freshly imported, saved work copy is open. Keep one shape
    // in memory, Save As a new file and reload the pristine source each time.
    vxLongPath from={};
    if(snprintf(from,sizeof from,"%s\\%s",sourceDir,source)>=(int)sizeof from)return 1;
    Ids remove;
    CHECK(cvxPartInqShapes(NULL,NULL,&remove.count,&remove.list));
    int n=0;
    for(int j=0;j<remove.count;j++)if(remove.list[j]!=id)remove.list[n++]=remove.list[j];
    if(n+1!=remove.count)return 1;
    if(n>0)CHECK(cvxPartErase(n,remove.list));
    Ids published;CHECK(cvxPartInqShapes(NULL,NULL,&published.count,&published.list));
    LOG("published\t%s\t%d\n",name,published.count);
    if(published.count!=1)return 1;
    cvxViewStd(VX_VIEW_ISO,0);cvxDispZoomAll(1);
    CHECK(cvxFileSaveAs(path));
    CHECK(expect(name,dir));
    CHECK(clearOwn());
    CHECK(cvxFileOpen(from));
    return expect(source,sourceDir);
}
static int verify(const char *path,const char *name,const char *dir,const Shape &src){
    CHECK(cvxFileOpen(path));
    CHECK(expect(name,dir));
    CHECK(plainPart());
    int links=0;vxLongPath *files=NULL;
    CHECK(cvxFileInqAssociatedListByLongPath(&links,&files));
    // The associated-file list can include the reopened file itself.
    bool external=false;
    for(int i=0;i<links;i++)if(!files || _stricmp(files[i],path)){
        LOG("split78_external\t%s\t%d\t%s\n",name,links,files?files[i]:"");
        external=true;
    }
    if(files)ZwMemoryFree((void**)&files);
    if(external)return 1;
    Ids dst;CHECK(cvxPartInqShapes(NULL,NULL,&dst.count,&dst.list));
    if(dst.count!=1 || !dst.list){LOG("split78_shapes\t%s\t%d\n",name,dst.count);return 1;}
    Shape copy={};CHECK(measure(dst.list[0],copy));
    for(int j=0;j<11;++j){
        double tol=(j==0 || j==10) ? 1e-7*fabs(src.g[j]) : 1e-5;
        if(fabs(src.g[j]-copy.g[j])>tol){
            LOG("split78_diff\t%s\t%d\t%.15g\t%.15g\n",name,j,src.g[j],copy.g[j]);return 1;
        }
    }
    CHECK(clearOwn());
    const double *g=copy.g;
    LOG("split78\t%s\t%d\t%d\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\n",
        name,src.id,copy.id,g[0],g[1],g[2],g[3],g[4],g[5],g[6]);
    return 0;
}
static int run(const char *dir){
    DWORD attrs=GetFileAttributesA(dir);
    if(attrs==INVALID_FILE_ATTRIBUTES || !(attrs&FILE_ATTRIBUTE_DIRECTORY) || (attrs&FILE_ATTRIBUTE_REPARSE_POINT))return 1;
    vxLongPath source={},sourceDir={},path={};vxLongName name={};
    cvxFileInqActive(source,sizeof source);cvxFileDirectoryByLongPath(sourceDir,sizeof sourceDir);
    if(!*source)return 1;
    CHECK(plainPart());
    Ids src;CHECK(cvxPartInqShapes(NULL,NULL,&src.count,&src.list));
    LOG("split78_count\t%d\n",src.count);
    if(src.count<1 || !src.list)return 1;
    Storage shapes={(Shape*)calloc(src.count,sizeof(Shape))};
    if(!shapes.items)return 1;
    for(int i=0;i<src.count;++i){
        CHECK(filename(dir,i,path,name));
        if(!_stricmp(source,name))return 1;
        CHECK(available(path));
        CHECK(measure(src.list[i],shapes.items[i]));
    }
    for(int i=0;i<src.count;++i){
        CHECK(filename(dir,i,path,name));
        CHECK(publish(shapes.items[i].id,path,name,dir,source,sourceDir));
    }
    CHECK(expect(source,sourceDir));
    CHECK(clearOwn()); // discard the staged part without saving and release the session cache
    for(int i=0;i<src.count;++i){
        CHECK(filename(dir,i,path,name));
        CHECK(verify(path,name,dir,shapes.items[i]));
    }
    return 0;
}
}
static int splitParts78(const char *absoluteOutputDir){
    return split78::run(absoluteOutputDir);
}
