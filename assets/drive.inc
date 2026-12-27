// Drive two free, direct components without saving any file. Reopen via the inspector.
#define task inspectDriveParts
#include "inspect.inc"
#undef task

static int driveFrames(){
    if(snprintf(root,sizeof root,"%s\\pack",work)>=(int)sizeof root)return 1;
    vxLongPath path={},active={},dir={};
    if(snprintf(path,sizeof path,"%s\\%s",root,driveRoot)>=(int)sizeof path)return 1;
    CHECK(cvxFileOpen(path));
    cvxFileInqActive(active,sizeof active);
    cvxFileDirectoryByLongPath(dir,sizeof dir);
    if(_stricmp(active,driveRoot)||_stricmp(dir,root))return 1;
    int n=0;
    szwEntityHandle *handles=NULL;
    CHECK(ZwComponentListGet(NULL,-1,0,0,1,&n,&handles));
    if(n!=2)return 1;
    int pos[2]={-1,-1};
    szwMatrix start[2]={};
    for(int i=0;i<n;i++){
        auto h=handles[i];
        vxLongPath file={},model={},full={};
        CHECK(ZwComponentFileAndRootGet(h,sizeof file,file,sizeof model,model));
        int j=!_stricmp(base(file),gears[0])?0:(!_stricmp(base(file),gears[1])?1:-1);
        if(j<0||pos[j]!=-1)return 1;
        pos[j]=i;
        int lost=-1, id=0, suppressed=-1;
        CHECK(ZwComponentFileLostCheck(h,&lost));
        CHECK(valid(gears[j],full,cvxPathFindByFileName(gears[j],full,sizeof full)));
        CHECK(ZwEntityIdGet(1,&h,&id));
        CHECK(cvxCompSuppressGet(id,&suppressed));
        evxConsState state=VX_UNKNOWN;
        CHECK(cvxCompInqConsState(id,&state));
        auto &m=start[j];
        CHECK(ZwEntityTransformMatrixGet(h,&m));
        fprintf(fp,"initial\t%d\t%s\t%d\t%d",j,gears[j],id,(int)state);matrix(m);LOG("\n");
        if(lost||suppressed||state!=VX_UN_CONSTRAINED||fabs(m.zz-1)>1.e-8||
           fabs(m.zx)+fabs(m.zy)+fabs(m.xz)+fabs(m.yz)>1.e-8)return 1;
    }
    if(hypot(start[0].xt-start[1].xt,start[0].yt-start[1].yt)<1.e-6)return 1;
    // Trace, optional fractional-pitch collision probes, final explicit reset.
    for(int k=0;k<=driveSteps+probeCount+1;k++){
        bool trace=k<=driveSteps, reset=k==driveSteps+probeCount+1;
        int i=trace?k:(reset?0:k-driveSteps-1);
        double angle=trace?turnAngle*i/driveSteps:(reset?0:probeStep*i);
        for(int j=0;j<2;j++){
            szwMatrix m=start[j];
            if(!reset){
                // Local Rz after the initial transform: centers and axial offsets are unchanged.
                double a=angle*(j?drivenFactor:1), c=cos(a), s=sin(a);
                const auto &b=start[j];
                m.xx=c*b.xx+s*b.yx; m.yx=c*b.yx-s*b.xx;
                m.xy=c*b.xy+s*b.yy; m.yy=c*b.yy-s*b.xy;
                m.xz=c*b.xz+s*b.yz; m.yz=c*b.yz-s*b.xz;
            }
            CHECK(ZwMatrixIdentityFlagRefresh(&m));
            CHECK(ZwEntityMatrixSet(handles[pos[j]],m));
        }
        // Query only after both changes; the second assignment could disturb the first.
        for(int j=0;j<2;j++){
            szwMatrix m={};
            CHECK(ZwEntityTransformMatrixGet(handles[pos[j]],&m));
            fprintf(fp,"%s\t%d\t%d",trace?"trace":(reset?"reset":"sample"),i,j);
            matrix(m);LOG("\n");
        }
        if(!trace&&!reset){
            int hit=-1;double volume=0;
            CHECK(ZwComponentShapeInterferenceCheck(handles[pos[0]],handles[pos[1]],1,0,&hit,&volume));
            LOG("interference\t%d\t%d\t%.17g\n",i,hit,volume);
        }
    }
    ZwEntityHandleListFree(n,&handles);
    CHECK(clearOwn()); // discard all in-memory poses
    return 0;
}

static int task(){
    CHECK(driveFrames());
    CHECK(inspectDriveParts());
    return 0;
}
