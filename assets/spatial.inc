// Included after Step, CutPoint and loopPoints, inside the per-part namespace.
static int sketchOnFrame(const Step& op,evxBoolType mode){
    if(op.count<2)return 1;
    const double* a=op.a;
    const CutPoint& u=loopPoints[op.first];
    svxMatrix p={};
    p.xt=a[0];p.yt=a[1];p.zt=a[2];
    p.xx=u.x;p.xy=u.y;p.xz=u.m;
    p.zx=a[3];p.zy=a[4];p.zz=a[5];
    p.yx=p.zy*p.xz-p.zz*p.xy;
    p.yy=p.zz*p.xx-p.zx*p.xz;
    p.yz=p.zx*p.xy-p.zy*p.xx;
    int sk=0,id=0;
    CHECK(cvxPartSkNew(&p,&sk));
    for(int i=1;i<op.count;i++){
        const CutPoint& v=loopPoints[op.first+i];
        svxPoint2 start={v.x,v.y};
        if(op.kind==10){
            CHECK(cvxSkCirRad(&start,a[7],&id));
        }else{
            const CutPoint& w=loopPoints[op.first+(i+1==op.count?1:i+1)];
            svxPoint2 end={w.x,w.y},mid={v.m,v.n};
            if(v.arc)CHECK(cvxSkArc3pt(&start,&end,&mid,&id));
            else CHECK(cvxSkLine2pt(&start,&end,&id));
        }
    }
    CHECK(cvxSkActivate(0,0));
    svxExtrudeData ex={};CHECK(cvxPartExtrudeInit(&ex));
    ex.idProfile=sk;ex.Combine=mode;ex.Start=0;ex.End=a[6];
    CHECK(cvxPartExtrude(&ex,&id));
    LOG("plane_feature\t%d\t%d\t%d\n",op.kind,op.count-1,id);
    return 0;
}

static int pickEdge(const CutPoint& p,int count,const int* edges,int* selected){
    // Test every edge of the current solid, not a persistent topology index.
    const svxPoint at={p.x,p.y,p.m};
    int matches=0;
    double nearest=1.e30;
    for(int i=0;i<count;i++){
        svxPoint foot={};double d=0;
        CHECK(cvxPntEntDist(&at,edges[i],&foot,&d));
        if(!isfinite(d)||d<0)return 1;
        if(d<nearest)nearest=d;
        if(d<=1.e-4){*selected=edges[i];++matches;}
    }
    if(matches!=1){
        LOG("edge_pick_failed\t%.12g\t%.12g\t%.12g\t%d\t%.12g\n",at.x,at.y,at.z,matches,nearest);
        return 1;
    }
    return 0;
}

// Step.a = size, selector (0 picks / 1 parallel / 2 rim), unit axis XYZ,
//          length or diameter, expected count. No topology id survives a rebuild.
static bool parallelEdge(const svxCurve& c,const double* a){
    svxPoint start={},end={};
    if(c.Type==VX_CRV_LINE){
        start=c.P1;end=c.P2;
    }else if(c.Type==VX_CRV_NURB && c.T.degree==1 && c.P.num_cp==2 &&
             c.P.dim==3 && !c.P.rat && c.P.coord){
        const double* p=c.P.coord;
        start={p[0],p[1],p[2]};end={p[3],p[4],p[5]};
    }else return false;
    double x=end.x-start.x,y=end.y-start.y,z=end.z-start.z;
    double length=sqrt(x*x+y*y+z*z);
    double along=x*a[2]+y*a[3]+z*a[4];
    return fabs(length-a[5])<=1.e-4 && fabs(along)>=length*(1.-1.e-9);
}

static int rimEdge(const Step& op,int edge,bool* match){
    *match=false;
    for(int k=0;k<op.count;k++){
        const CutPoint& p=loopPoints[op.first+k];
        const svxPoint at={p.x,p.y,p.m};
        svxPoint foot={};double d=0;
        CHECK(cvxPntEntDist(&at,edge,&foot,&d));
        if(!isfinite(d)||d<0)return 1;
        if(d>1.e-4)return 0;
    }
    // A single edge must contain the entire rim, not just one selected arc.
    svxCurve c={};CHECK(cvxPartInqCurve(edge,0,&c));
    bool circle=c.Type==VX_CRV_CIRCLE && fabs(c.R-op.a[5]*.5)<=1.e-4;
    bool other=c.Type==VX_CRV_ARC || c.Type==VX_CRV_NURB;
    cvxCurveFree(&c);
    if(circle){*match=true;return 0;}
    if(!other)return 0;
    // Some imported or trimmed circular edges are reported as a spline/arc.
    // Require a plane-cylinder intersection and a full circumference in that case.
    int n=0,*faces=nullptr;
    CHECK(cvxPartInqEdgeFaces(edge,&n,&faces));
    int plane=0,cylinder=0,rc=0;
    for(int i=0;n==2 && i<n;i++){
        svxSrfPrim sf={};
        rc=(int)cvxPartInqFaceSrfPrim(faces[i],&sf);
        if(rc)break;
        if(sf.srfType==VX_SF_PRIM_PLN)plane++;
        if(sf.srfType==VX_SF_PRIM_CYL && fabs(sf.srfData.cyl.radius-op.a[5]*.5)<=1.e-4)cylinder++;
        if(sf.srfType==VX_SF_PRIM_NURB)cvxSurfaceFree(&sf.srfData.srf);
    }
    if(faces)ZwMemoryFree((void**)&faces);
    if(rc)return 1;
    if(plane && cylinder){
        double length=0;CHECK(cvxCrvLen(edge,&length));
        *match=fabs(length-3.141592653589793*op.a[5])<=1.e-4;
    }
    return 0;
}

static int queryEdges(const Step& op,int ne,const int* edges,int* selected,int expected){
    int hits=0;
    bool straight=op.a[1]==1;
    for(int i=0;i<ne;i++){
        bool match=false;
        if(straight){
            svxCurve c={};CHECK(cvxPartInqCurve(edges[i],0,&c));
            match=parallelEdge(c,op.a);
            cvxCurveFree(&c);
        }else if(rimEdge(op,edges[i],&match))return 1;
        if(!match)continue;
        if(hits<expected)selected[hits]=edges[i];
        hits++;
    }
    LOG("edge_query\t%s\t%d\t%d\t%.12g\t%.12g\t%.12g\t%.12g\n",
        straight?"parallel":"rim",hits,expected,op.a[5],op.a[2],op.a[3],op.a[4]);
    return hits!=expected;
}

static int edgeFinish(const Step& op){
    int expected=op.a[1]?int(op.a[6]):op.count;
    if(expected<1||expected>128)return 1;
    if(op.a[1]==2 && (op.count!=8||expected!=1))return 1;
    int bodies=0,*shape=nullptr,ne=0,*edges=nullptr;
    CHECK(cvxPartInqShapes(NULL,NULL,&bodies,&shape));
    int rc=(bodies==1)?(int)cvxPartInqShapeEdges(shape[0],&ne,&edges):1;
    if(shape)ZwMemoryFree((void**)&shape);
    int selected[128]={};
    if(!rc && op.a[1])rc=queryEdges(op,ne,edges,selected,expected);
    for(int i=0;!rc && i<expected;i++){
        if(!op.a[1])rc=pickEdge(loopPoints[op.first+i],ne,edges,selected+i);
        if(rc)break;
        for(int j=0;j<i;j++)if(selected[i]==selected[j]){
            LOG("edge_pick_duplicate\t%d\t%d\n",j,i);rc=1;break;
        }
    }
    if(edges)ZwMemoryFree((void**)&edges);
    if(rc)return 1;
    svxChamFlltData spec={};
    if(op.kind==11)CHECK(cvxPartFilletAllInit(&spec));
    else CHECK(cvxPartChamferAllInit(&spec));
    spec.type=VX_CHAMFLLT_SYMMETRIC;
    spec.nEdges=expected;spec.idEdge=selected;spec.setback1=op.a[0];
    int id=0;
    if(op.kind==11)CHECK(cvxPartFilletAll(&spec,&id));
    else CHECK(cvxPartChamferAll(&spec,&id));
    LOG("edge_finish\t%d\t%d\t%.12g\t%d\n",op.kind,expected,op.a[0],id);
    return 0;
}

static int spatialStep(const Step& op,evxBoolType mode){
    if(op.kind==9||op.kind==10)return sketchOnFrame(op,mode);
    if(op.kind==11||op.kind==12)return edgeFinish(op);
    return 1;
}
