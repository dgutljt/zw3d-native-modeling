// Read-only single-folder, single-root parts and assemblies.
#include "zwapi_component.h"
#include "zwapi_entity.h"
#include "zwapi_matrix.h"
#include "zwapi_asm_constraint.h"
#include "zwapi_asm_comp.h"
#include "zwapi_cmd_assembly.h"
#include "zwapi_brep_shape.h"
#include "zwapi_file_path.h"
static vxLongPath root;
static const char *base(const char *file){
 const char* p=strrchr(file,'\\');if(!p)p=strrchr(file,'/');return p?p+1:file;
}
static void printPath(const svxEntPath &p){
 for(int i=0;i<p.Count && i<V_PP_LEN;++i)fprintf(fp,"%s%d",i?"/":"",p.Id[i]);
}
template<class M> static void matrix(const M &m){
 fprintf(fp,"\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g",
 m.xx,m.yx,m.zx,m.xt,m.xy,m.yy,m.zy,m.yt,m.xz,m.yz,m.zz,m.zt);
}
static int valid(const char*,const char*,int);
static int traverse(){
 int n=0;szwEntityHandle* handles=NULL;
 CHECK(ZwComponentListGet(NULL,-1,0,0,1,&n,&handles));
 LOG("recursive\t%d\n",n);
 int bad=0;
 for(int i=0;i<n;++i){
    auto h=handles[i];vxLongPath name={},part={},full={};int lost=-1;
    CHECK(ZwComponentFileAndRootGet(h,sizeof name,name,sizeof part,part));
    svxEntPath q={}; CHECK(ZwEntityPathGet(1,&h,&q));
    szwMatrix m={};CHECK(ZwEntityTransformMatrixGet(h,&m));
    int lr=ZwComponentFileLostCheck(h,&lost);
    int found=cvxPathFindByFileName(base(name),full,sizeof full);
    fprintf(fp,"world\t");printPath(q);
    fprintf(fp,"\t%s\t%d\t%d\t%d\t%s",base(name),lr,lost,found,full);
    matrix(m);LOG("\n");
    CHECK(valid(base(name),full,found));if(lr||lost)bad=1;
 }
 ZwEntityHandleListFree(n,&handles);
 return bad;
}

#include "zwapi_file.h"
#include "part.h"
static int valid(const char *name,const char *actual,int rc){
 vxLongPath expected={};snprintf(expected,sizeof expected,"%s\\%s",root,name);
 if(rc!=2||_stricmp(expected,actual)){LOG("wrong location\t%s\t%s\t%d\n",expected,actual,rc);return 1;}return 0;
}
static int openOne(const char *fn){
 vxLongPath f={},a={},dir={};cvxFileInqActive(a,sizeof a);if(*a)return 1;
 snprintf(f,sizeof f,"%s\\%s",root,fn);LOG("open\t%s\n",f);
 CHECK(cvxFileOpen(f));cvxFileInqActive(a,sizeof a);cvxFileDirectoryByLongPath(dir,sizeof dir);
 LOG("active\t%s\t%s\n",a,dir);
 if(_stricmp(a,fn)||_stricmp(dir,root))return 1;
 vxLongPath modelName={};cvxRootInqActive(modelName,sizeof modelName);
 LOG("root_name\t%s\t%s\n",fn,modelName);
 svxAttribute mat={},num={};int rm=cvxPartAtItemGet(VX_AT_MATERIAL,&mat),rn=cvxPartAtItemGet(VX_AT_NUMBER,&num);
 LOG("attr\t%s\t%d\t%s\t%d\t%s\n",fn,rm,mat.data,rn,num.data);return 0;
}
#ifdef MESH_OUTPUT
#include "mesh.inc"
#endif
static int part(const char *fn){
 CHECK(openOne(fn));int n=0,*ids=0;CHECK(cvxPartInqShapes(NULL,NULL,&n,&ids));if(!n)return 1;
 int solidsHere=0;
 for(int j=0;j<n;j++){
 int isOpen=0;CHECK(cvxPartInqShapeOpen(ids[j],&isOpen));
 if(isOpen){LOG("open_surface\t%s\t%d\n",fn,ids[j]);continue;}
 ++solidsHere;
#ifdef EXCHANGE_REOPEN
 // An import needs a closed shape count, not mass integration on each spline.
 LOG("import_solid\t%s\t%d\n",fn,ids[j]);
#else
 svxBndBox b={};CHECK(cvxPartInqShapeBox(ids[j],NULL,&b));
 svxMassProp m={};int e=cvxPartInqShapeMass(ids[j],0.,&m);
 LOG("body\t%s\t%d\t%d\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\t%.12g\n",fn,ids[j],e,m.Volume,b.X.min,b.Y.min,b.Z.min,b.X.max,b.Y.max,b.Z.max);
#endif
 }
 ZwMemoryFree((void**)&ids);ids=NULL;
 if(!solidsHere)return 1;
#ifdef EXCHANGE_REOPEN
 CHECK(clearOwn());return 0;
#else
 int r=cvxPartInqFtrList(&n,&ids);LOG("history\t%s\t%d\t%d\n",fn,r,n);
 if(!r)for(int j=0;j<n;j++){
 vxName t={};char st=0;int a=cvxPartInqFtrTemplate(ids[j],t),b=cvxPartInqFtrRegenStat(ids[j],&st);
 LOG("feature\t%s\t%d\t%d\t%s\t%d\t%d\n",fn,ids[j],a,t,b,(int)st);}
 if(ids)ZwMemoryFree((void**)&ids);
 svxVariable* vv=NULL;n=0;r=cvxPartInqVars(NULL,NULL,&n,&vv);
 LOG("vars\t%s\t%d\t%d\n",fn,r,n);
 if(!r)for(int j=0;j<n;j++)LOG("var\t%s\t%s\t%.15g\t%s\n",fn,vv[j].Name,vv[j].Value,vv[j].Expression);
 if(vv)ZwMemoryFree((void**)&vv);
#ifdef MESH_OUTPUT
 CHECK(exportMesh(fn));
#endif
 CHECK(clearOwn());return 0;
#endif
}
static int assembly(const char *fn,int deep){
 CHECK(openOne(fn));int n=0,*ids=0;CHECK(cvxPartInqComps(NULL,NULL,&n,&ids));
 LOG("assembly\t%s\t%d\n",fn,n);
 int num=0;zwPath *paths=NULL;zwRootName *names=NULL;
 CHECK(ZwComponentPathAndRootListGet(&num,&paths,&names));
 for(int u=0;u<num;u++){
 LOG("actual\t%s\t%s\t%s\n",fn,paths[u],names[u]);
 if(strchr(paths[u],':'))CHECK(valid(base(paths[u]),paths[u],2));
 }
 if(paths)ZwMemoryFree((void**)&paths);if(names)ZwMemoryFree((void**)&names);
 for(int j=0;j<n;j++){
 int id=ids[j],lost=-1,sup=-1;vxLongPath file={},pn={},full={},display={};
 CHECK(cvxCompInqPart(id,file,sizeof file,pn,sizeof pn));
 svxMatrix m={};CHECK(cvxEntMatrix(id,&m));
 evxConsState state=VX_UNKNOWN;int sr=cvxCompInqConsState(id,&state);
 svxEntPath p={};p.Count=2;p.Id[0]=-1;p.Id[1]=id;
 int lr=cvxCompIsFileLost(&p,&lost),su=cvxCompSuppressGet(id,&sup);
 int found=cvxPathFindByFileName(base(file),full,sizeof full);
 fprintf(fp,"local\t%s\t%d\t%s\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%s",fn,id,base(file),sr,(int)state,lr,lost,su,sup,found,full);
 matrix(m);LOG("\n");CHECK(valid(base(file),full,found));if(sr||lr||lost||su||sup||state==VX_OVER_CONSTRAINED)return 1;
 int er=cvxEntName(id,display,sizeof display);
 LOG("display\t%s\t%d\t%s\t%s\t%d\t%s\n",fn,id,base(file),pn,er,display);
 int count=0,*co=0;int cc=cvxCompInqConstraints(&p,&count,&co);
 fprintf(fp,"mates\t%s\t%d\t%d\t%d",fn,id,cc,count);if(co){for(int t=0;t<count;t++)fprintf(fp,"\t%d",co[t]);ZwMemoryFree((void**)&co);} LOG("\n");
 }
 if(ids)ZwMemoryFree((void**)&ids);
 if(deep)CHECK(traverse());

 CHECK(clearOwn());
 return 0;
}
static int task() {
 if(snprintf(root,sizeof root,"%s\\pack",work)>=(int)sizeof root)return 1;
 cvxFileSessionClear(NULL);
 for(auto &op:inputs) {
    if(op.type==0) { CHECK(part(op.name)); }
    else { CHECK(assembly(op.name,op.type==2)); }
 }
 return 0;
}
