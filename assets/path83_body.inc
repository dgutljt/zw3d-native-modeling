// A station is expressed in its own right-handed frame (u,v,n).
// Matching seams must be preserved when the station planes turn or roll.
static int contour83(const Profile &s,double grow,int count,int *ids,svxPoint &start){
    const double a=.5*s.w+grow,b=.5*s.h+grow,d=sqrt(.5);
    svxPoint p[8]={},mid[8]={};
    bool arc[8]={};
    if(count==8){
        // Start on the top tangent, then alternate a line and a quadrant.
        // The outer quadrants are concentric with the aperture quadrants.
        if(s.round || s.r<=0 || 2*s.r>=s.w || 2*s.r>=s.h)return 1;
        const double r=s.r+grow,x=a-r,y=b-r,m=x+r*d,k=y+r*d;
        p[0]=at83(s, x, b);p[1]=at83(s,-x, b);
        p[2]=at83(s,-a, y);p[3]=at83(s,-a,-y);
        p[4]=at83(s,-x,-b);p[5]=at83(s, x,-b);
        p[6]=at83(s, a,-y);p[7]=at83(s, a, y);
        mid[1]=at83(s,-m, k);mid[3]=at83(s,-m,-k);
        mid[5]=at83(s, m,-k);mid[7]=at83(s, m, k);
        arc[1]=arc[3]=arc[5]=arc[7]=true;
    }else{
        // A circle shares four diagonal seams with a sharp rectangle.
        if(s.r!=0 || (s.round && s.w!=s.h))return 1;
        const double x=s.round?a*d:a,y=s.round?b*d:b;
        p[0]=at83(s, x, y);p[1]=at83(s,-x, y);
        p[2]=at83(s,-x,-y);p[3]=at83(s, x,-y);
        if(s.round){
            mid[0]=at83(s,0,b);mid[1]=at83(s,-a,0);
            mid[2]=at83(s,0,-b);mid[3]=at83(s,a,0);
            arc[0]=arc[1]=arc[2]=arc[3]=true;
        }
    }
    start=p[0];
    for(int j=0;j<count;j++){
        svxPoint from=p[j],to=p[(j+1)%count];
        if(arc[j])CHECK(cvxPartArc3pt(&from,&to,mid+j,ids+j));
        else CHECK(cvxPartLine2pt(&from,&to,ids+j));
    }
    return 0;
}

static int sheet83(const Profile *sections,int count,double grow){
    if(!sections || count<2 || count>64)return 1;
    const int edges=sections[0].r>0?8:4;
    szwLoftProfile profiles[64]={};
    int ids[64*8]={};
    struct Handles {
        szwEntityHandle curves[64*8]={};
        ~Handles(){for(auto &h:curves)if(h.innerData)ZwEntityHandleFree(&h);}
    } handles;
    for(int i=0;i<count;i++){
        const Profile &s=sections[i];
        svxPoint p={};
        CHECK(contour83(s,grow,edges,ids+i*edges,p));
        auto &profile=profiles[i];
        profile.count=edges;
        profile.curves=handles.curves+i*edges;
        CHECK(ZwEntityIdTransfer(edges,ids+i*edges,profile.curves));
        // Same mixed circle/line direction convention as hybrid.inc.
        profile.profileDirection=(s.round!=sections[0].round);
        profile.useStartPoint=1;
        profile.startPoint={p.x,p.y,p.z};
    }
    szwLoftData loft={};CHECK(ZwFeatureLoftDataInit(&loft));
    loft.combine=ZW_BOOL_BASE;
    loft.type=ZW_LOFT_PROFILES;
    loft.profilesNumber=count;
    loft.profiles=profiles;
    loft.endCap=3;
    loft.close=0;
    LOG("loft83\t%d\t%d\t%.12g\n",count,edges,grow);
    CHECK(ZwFeatureLoftCreate(loft,nullptr,nullptr));
    CHECK(cvxEntBlank(0,count*edges,ids));
    return 0;
}

static int body83(const Variant &job){
    if(job.wall<=0)return 1;
    CHECK(sheet83(job.sections,job.count,job.wall));
    CHECK(sheet83(job.sections,job.count,0));
    // Two annuli close only the wall. Reverse their order at the inlet.
    for(int side=0;side<2;side++){
        Profile inner=job.sections[side?job.count-1:0],outer=inner;
        outer.w+=2*job.wall;outer.h+=2*job.wall;
        if(outer.r>0)outer.r+=job.wall;
        Profile rim[2]={side?inner:outer,side?outer:inner};
        CHECK(sheet83(rim,2,0));
    }
    svxSewData sew={};CHECK(cvxPartFacesetSewInit(&sew));
    sew.tol=.01;sew.multEdg=1;sew.forceClose=0;
    int n=0,*ids=nullptr,feature=0;
    CHECK(cvxPartInqShapes(NULL,NULL,&n,&ids));
    LOG("sheets83\t%d\n",n);
    int rc=n==4?(int)cvxPartFacesetSew(n,ids,&sew,&feature):1;
    if(ids)ZwMemoryFree((void**)&ids);
    if(rc){LOG("sew83_failed\t%d\n",rc);return 1;}
    int body=0;
    CHECK(single83(&body));
    return 0;
}
