// The section frame is the datum for the flange, aperture, holes and gussets.
// Each sketch is extruded in its own positive normal, as in spatial.inc.
static int endSketch83(svxPoint o,svxPoint x,svxPoint y,svxPoint z,int *sk){
    svxMatrix m={};
    m.xt=o.x;m.yt=o.y;m.zt=o.z;
    m.xx=x.x;m.xy=x.y;m.xz=x.z;
    m.yx=y.x;m.yy=y.y;m.yz=y.z;
    m.zx=z.x;m.zy=z.y;m.zz=z.z;
    CHECK(cvxPartSkNew(&m,sk));
    return 0;
}

static int endExtrude83(int sketch,double depth,evxBoolType mode){
    CHECK(cvxSkActivate(0,0));
    svxExtrudeData ex={};CHECK(cvxPartExtrudeInit(&ex));
    ex.idProfile=sketch;ex.Combine=mode;ex.Start=0;ex.End=depth;
    int id=0;CHECK(cvxPartExtrude(&ex,&id));
    return single83(&id);
}

static int endLoop83(const Profile &s,double grow){
    const double a=s.w*.5+grow,b=s.h*.5+grow;
    int id=0;
    if(s.round){
        svxPoint2 origin={};
        CHECK(cvxSkCirRad(&origin,a,&id));
    }else if(s.r>0){
        const double r=s.r+grow,x=a-r,y=b-r,m=x+r*sqrt(.5),k=y+r*sqrt(.5);
        svxPoint2 p[]={{x,b},{-x,b},{-a,y},{-a,-y},{-x,-b},{x,-b},{a,-y},{a,y}};
        svxPoint2 mid[]={{-m,k},{-m,-k},{m,-k},{m,k}};
        for(int i=0;i<8;i+=2){
            CHECK(cvxSkLine2pt(p+i,p+i+1,&id));
            CHECK(cvxSkArc3pt(p+i+1,p+(i+2)%8,mid+i/2,&id));
        }
    }else{
        svxPoint2 p[]={{a,b},{-a,b},{-a,-b},{a,-b}};
        for(int i=0;i<4;i++)CHECK(cvxSkLine2pt(p+i,p+(i+1)%4,&id));
    }
    return 0;
}

static svxPoint2 boltOffset83(const Profile &s,double rim){
    if(s.r>0){
        const double c=(s.r+.5*rim)*sqrt(.5)-s.r;
        return {.5*s.w+c,.5*s.h+c};
    }
    const double f=(s.round?sqrt(.5):1.)*.5;
    return {(s.w+rim)*f,(s.h+rim)*f};
}

static int flange83(const Variant &job,int side){
    if(job.depth<=0)return 0;
    const Profile &s=job.sections[side?job.count-1:0];
    const auto base=at83(s,0,0,-.5*job.depth);
    int sk=0,id=0;
    LOG("flange83\t%d\t%.12g\t%.12g\n",side,job.rim,job.depth);
    CHECK(endSketch83(base,s.u,s.v,s.n,&sk));
    CHECK(endLoop83(s,job.rim));
    CHECK(endExtrude83(sk,job.depth,VX_BOOL_ADD));
    CHECK(endSketch83(base,s.u,s.v,s.n,&sk));
    CHECK(endLoop83(s,0));
    CHECK(endExtrude83(sk,job.depth,VX_BOOL_REMOVE));
    if(job.bolt>0){
        const auto c=boltOffset83(s,job.rim);
        CHECK(endSketch83(base,s.u,s.v,s.n,&sk));
        for(int i=0;i<4;i++){
            svxPoint2 at={(i==0||i==3)?c.x:-c.x,i<2?c.y:-c.y};
            CHECK(cvxSkCirRad(&at,.5*job.bolt,&id));
        }
        CHECK(endExtrude83(sk,job.depth,VX_BOOL_REMOVE));
        LOG("bolts83\t%d\t4\t%.12g\t%.12g\t%.12g\n",side,c.x,c.y,job.bolt);
    }
    return 0;
}

static int ribs83(const Variant &job,int side){
    if(job.ribLen<=0)return 0;
    const Profile &s=job.sections[side?job.count-1:0];
    const double inward=side?-1.:1.,radius=.5*s.w+job.wall;
    const double root=radius-.5*job.wall,peak=radius+job.ribHeight;
    const double lap=.25*job.depth,half=.5*job.ribThick;
    // The exposed triangle starts at the back face of the flange. Its two
    // short extensions are embedded in the flange and wall for a volume join.
    for(int sign=-1;sign<=1;sign+=2){
        const double across=-sign*inward; // (+/-u) cross (+/-n) = -/+v
        const svxPoint x={sign*s.u.x,sign*s.u.y,sign*s.u.z};
        const svxPoint y={inward*s.n.x,inward*s.n.y,inward*s.n.z};
        const svxPoint z={across*s.v.x,across*s.v.y,across*s.v.z};
        const auto origin=at83(s,0,-across*half,inward*.5*job.depth);
        int sk=0,id=0;
        LOG("rib83\t%d\t%d\t%.12g\t%.12g\t%.12g\n",side,sign,
            job.ribLen,job.ribHeight,job.ribThick);
        CHECK(endSketch83(origin,x,y,z,&sk));
        svxPoint2 p[]={{root,-lap},{peak,-lap},{peak,0},
                       {radius,job.ribLen},{root,job.ribLen}};
        for(int i=0;i<5;i++)CHECK(cvxSkLine2pt(p+i,p+(i+1)%5,&id));
        CHECK(endExtrude83(sk,job.ribThick,VX_BOOL_ADD));
    }
    return 0;
}
