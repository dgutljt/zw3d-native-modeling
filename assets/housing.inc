// Reuse the native feature generator. Measure all cylindrical faces after cold reopen.
#define task buildHousing
#include "features.inc"
#undef task

static int housingRead(const char *phase,const char *folder,const char *name){
    vxLongPath path={};
    if(snprintf(path,sizeof path,"%s\\%s\\%s.Z3PRT",work,folder,name)>=(int)sizeof path)return 1;
    CHECK(cvxFileOpen(path));
    int n=0,*shapes=nullptr,nf=0,*faces=nullptr;
    CHECK(cvxPartInqShapes(NULL,NULL,&n,&shapes));
    if(n!=1)return 1;
    CHECK(cvxPartInqShapeFaces(shapes[0],&nf,&faces));
    ZwMemoryFree((void**)&shapes);
    int found=0;
    for(int i=0;i<nf;i++){
        svxSrfPrim s={};
        CHECK(cvxPartInqFaceSrfPrim(faces[i],&s));
        if(s.srfType!=VX_SF_PRIM_CYL)continue;
        auto &c=s.srfData.cyl;
        svxBndBox b={};
        CHECK(cvxPartInqFaceBox(faces[i],&b));
        // The bounding box of an extruded sketch circle encloses its control polygon.
        // Use the cylindrical primitive for the axis center; keep only axial trim lengths.
        if(fabs(c.form.zz)>1.-1.e-9 || fabs(c.form.zy)>1.-1.e-9){
            b.X.min=c.form.xt-c.radius; b.X.max=c.form.xt+c.radius;
            if(fabs(c.form.zz)>1.-1.e-9){
                b.Y.min=c.form.yt-c.radius; b.Y.max=c.form.yt+c.radius;
            }else{
                b.Z.min=c.form.zt-c.radius; b.Z.max=c.form.zt+c.radius;
            }
        }
        LOG("cyl\t%s\t%d\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\t%.15g\n",
            phase,faces[i],c.radius,b.X.min,b.Y.min,b.Z.min,b.X.max,b.Y.max,b.Z.max,c.form.zz);
        found++;
    }
    ZwMemoryFree((void**)&faces);
    LOG("housing\t%s\t%d\t%d\n",phase,nf,found);
    CHECK(clearOwn());
    return !found;
}

static int task(){
    CHECK(buildHousing());
    CHECK(housingRead("nominal","pack",partStem));
    CHECK(housingRead("edited","trial","FeatureTest"));
    CHECK(housingRead("restored","pack",partStem));
    return 0;
}
