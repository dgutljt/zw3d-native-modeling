// ZW3D 2026. Include at file scope after the caller's printf-style LOG macro.
// Active part, mm. Entry face at Z=0, material towards -Z. No picks or UI.
#pragma once
#include <math.h>

#include "zwapi_entity.h"
#include "zwapi_shape.h"
#include "zwapi_face.h"
#include "zwapi_brep_face.h"
#include "zwapi_cmd_shape.h"
#include "zwapi_xn.h"

namespace tap_detail {
struct Handles {
    int n = 0;
    szwEntityHandle *p = nullptr;
    ~Handles() { if (p) ZwEntityHandleListFree(n, &p); }
};
struct Bore {
    int face = 0;
    double x = 0, y = 0;
    
};
struct Bores {
    Bore values[128]{};
    int n=0;
    int size() const {return n;}
    Bore* begin(){return values;}
    Bore* end(){return values+n;}
    const Bore* begin() const{return values;}
    const Bore* end() const{return values+n;}
    Bore& operator[](int i){return values[i];}
};
static bool nearValue(double x, double y) { return fabs(x-y) < 0.001; }

// Match by geometry, never by persistent IDs. Reject a boss or an ambiguous pair.
static int locate(int count, double pcd, double phaseDeg, double minorD,
                  double nominal, double pitch, double depth, Bores& holes) {
    if (count > 128 || count < 1 || !(pcd > nominal && nominal > minorD && minorD > 0 &&
        pitch > 0 && depth > 0 && depth <= drillDepth) || !isfinite(phaseDeg) ||
        !isfinite(pcd) || !isfinite(pitch)) {
        LOG("tap: invalid bore or thread parameters\n"); return 1;
    }
    Handles shapes;
    int rc = ZwShapeListGet(&shapes.n, &shapes.p);
    if (rc || shapes.n != 1) {
        LOG("tap: expected a single shape, got %d (rc=%d)\n",shapes.n,rc); return 2;
    }
    Handles faces;
    rc = ZwShapeFaceListGet(shapes.p[0], &faces.n, &faces.p);
    if (rc || faces.n < count) {
        LOG("tap: face enumeration failed n=%d rc=%d\n",faces.n,rc); return 3;
    }
    holes.n=count;
    for (int i=0; i<count; ++i) {
        const double a = (phaseDeg + 360.0*i/count)*0.017453292519943295;
        holes[i].x = pcd*0.5*cos(a);
        holes[i].y = pcd*0.5*sin(a);
    }
    int cylindrical = 0, candidates = 0;
    for (int j=0; j<faces.n; ++j) {
        int isCylinder = 0;
        if (ZwFaceCylinderialCheck(faces.p[j], &isCylinder) || !isCylinder) continue;
        ++cylindrical;
        szwPoint b{}, t{}, axis{};
        double r = 0, height = 0;
        if (ZwFaceCylinderGeometricInformationGet(faces.p[j], &r, &height, &b, &t, &axis)) continue;
        if (b.z > t.z) { szwPoint tmp=b; b=t; t=tmp; }
        int id=0;
        svxBndBox box{};
        if(ZwEntityIdGet(1,&faces.p[j],&id) || id<=0 || cvxPartInqFaceBox(id,&box))continue;
        if (!nearValue(2*r, minorD) || !nearValue(box.Z.max,0) ||
            !(nearValue(box.Z.min,-drillDepth) || (nearValue(box.Z.min,-depth))) ||
            !nearValue(t.x,b.x) || !nearValue(t.y,b.y)) continue;
        ++candidates;
        for (Bore &h : holes) {
            if (!nearValue(h.x,t.x) || !nearValue(h.y,t.y)) continue;
            if (h.face) {
                LOG("tap: missing or duplicate wall id=%d prev=%d at (%.4f,%.4f)\n",id,h.face,h.x,h.y);
                return 4;
            }
            // Nearest end of the cylindrical face is A. Test the outward normal
            // against the radial vector at a point away from the usual seam.
            svxPoint q{h.x+0.8*r,h.y+0.6*r,-0.5};
            svxPoint pick{};
            double u=0,v=0;
            svxVector n{};
            if (cvxFacePntProj(id,&q,&u,&v) || cvxFaceEval(id,u,v,&pick,&n) ||
                !nearValue(q.x,pick.x) || !nearValue(q.y,pick.y) ||
                !nearValue(q.z,pick.z) || 0.8*n.x+0.6*n.y > -0.999) {
                LOG("tap: cannot confirm inner cylindrical wall face=%d\n",id); return 5;
            }
            h.face=id;
        }
    }
    for (int i=0; i<count; ++i) if (!holes[i].face) {
        LOG("tap: no unique bore %d at (%.5f,%.5f), D=%.4f depth=%.4f cylinders=%d candidates=%d\n",
            i+1,holes[i].x,holes[i].y,minorD,drillDepth,cylindrical,candidates); return 6;
    }
    return 0;
}

static int readback(const Bores& holes, double nominal, double pitch, double depth) {
    for (const Bore &h : holes) {
        szwEntityHandle face{};
        int rc=ZwEntityIdTransfer(1,&h.face,&face);
        if (rc) { LOG("tap: handle for %d unavailable rc=%d\n",h.face,rc); return 7; }
        szwExternThreadData d{};
        rc=ZwFaceExternThreadDataGet(face,&d);
        ZwEntityHandleFree(&face);
        if (rc || !nearValue(d.diameter,nominal) || !nearValue(d.threadPitch,pitch) ||
            !nearValue(d.length,depth) || !nearValue(d.startPoint.z,0) ||
            !nearValue(d.extensionDirection.z,-1) || d.endChamfer) {
            LOG("tap: readback mismatch face=%d rc=%d D=%.5f P=%.5f L=%.5f startZ=%.5f dirZ=%.5f chamfer=%d\n",
                h.face,rc,d.diameter,d.threadPitch,d.length,d.startPoint.z,d.extensionDirection.z,d.endChamfer);
            return 8;
        }
    }
    // The SDK exposes the axial extension direction, not helix hand or 6H.
    LOG("tap: verified %d cosmetic threads D=%.5f P=%.5f L=%.5f, A towards -Z; hand and fit unavailable\n",
        int(holes.size()),nominal,pitch,depth);
    return 0;
}
} // namespace tap_detail

static int verifyBores(int count, double pcd, double phaseDeg, double minorD,
                       double nominal, double pitch, double threadLength) {
    tap_detail::Bores holes;
    int rc=tap_detail::locate(count,pcd,phaseDeg,minorD,nominal,pitch,threadLength,holes);
    if(rc)return rc;
    return tap_detail::readback(holes,nominal,pitch,threadLength);
}

static int drillRing(bool tap){
    svxHoleData hole;
    CHECK(cvxPartHoleInit(tap ? VX_THREAD_HOLE : VX_GENERAL_HOLE, VX_HOLE_SIMPLE,&hole));
    svxPoint points[128]={};
    const int n=tap ? tapN : pinN;
    if(n<1 || n>128)return 1;
    for(int j=0;j<n;j++){
        double a=((tap ? phaseAngle : pinAngle)+360.*j/n)*0.017453292519943295;
        points[j]={holePitch*.5*cos(a),holePitch*.5*sin(a),0};
    }
    hole.Count=n;hole.Points=points;
    hole.End=VX_BLIND;
    hole.Diameter1=tap ? minorDia : pinDia;
    hole.Depth1=tap ? drillDepth : pinDepth;
    hole.TipAngle=tap ? drillAngle : 180.;
    hole.UseDirection=1;
    hole.Direction={0,0,-1};
    hole.NoProjPntLoc=1;
    if(tap){
        hole.ThreadType=VX_THREAD_CUSTOM;hole.ThreadSize[0]=0;
        hole.ThreadDiameter=majorDia;hole.ThreadPitch=tapPitch;
        // CUSTOM uses reciprocal millimetres in a metric part. Verify pitch after reopen.
        hole.ThreadsPerUnit=1./tapPitch;
        hole.threadDepthType=VX_FLAG_THREAD_DEPTH_CUSTOM;
        hole.ThreadLength=threadReach;
    }else{
        hole.sCham={1,1,pinChamfer,45};
    }
    int id=0;
    CHECK(cvxPartHole(&hole,&id));
    LOG("hole group\t%d\t%d\t%g\t%g\n",id,n,hole.Diameter1,hole.Depth1);
    return id<=0;
}
