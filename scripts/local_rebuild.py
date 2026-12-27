"""Local, subtractive trial on one isolated STEP solid. Does not write native CAD files."""
import argparse
from io import BytesIO
import math
from pathlib import Path
import sys

import step_xcaf
import feature_probe
from mass_input import _measure
from step_study import file_hash, new_dir, read_json, require, save


def _number(v):
    require(type(v) in (int,float) and math.isfinite(v),"Expected a finite millimetre value")
    return v


def _solid(entries):
    from OCP.TopAbs import TopAbs_SOLID
    require(len(entries)==1 and entries[0][0]["nsolid"]==1,"Select one standalone solid, not an assembly")
    shape=entries[0][1]
    solid,=step_xcaf._subshapes(shape,TopAbs_SOLID)
    return solid


def _aligned(a,b,tol=2e-5):
    return math.dist(a["origin_mm"],b["origin_mm"])<=tol and math.dist(a["direction"],b["direction"])<1e-7


def _tool(frame,outline):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon,BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCP.gp import gp_Ax1,gp_Pnt,gp_Dir
    d,p=frame["direction"],frame["origin_mm"]
    u,_=feature_probe._basis(d)
    wire=BRepBuilderAPI_MakePolygon()
    for z,r in outline:
        require(r>0 and math.isfinite(r),"Invalid radial cut")
        wire.Add(gp_Pnt(*(p[i]+z*d[i]+r*u[i] for i in range(3))))
    wire.Close()
    face=BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    return BRepPrimAPI_MakeRevol(face,gp_Ax1(gp_Pnt(*p),gp_Dir(*d))).Shape()


def _profile(solid,features,spec):
    ids=spec["ids"]
    require(type(ids) is list and ids and all(type(k) is int for k in ids) and len(set(ids))==len(ids),
            "Enter unique cylindrical band IDs")
    data={r["id"]:r for r in features["cylinders"]}
    selected=[data[i] for i in ids]
    a=selected[0]
    require(all(_aligned(a,r) for r in selected),"The requested bands are not coaxial")
    if not all(r["full_ring"] for r in selected):
        require(spec.get("allow_interrupted") is True,"Interrupted cylinder requires explicit review")
    common={"source_sha256","operation","ids","allow_interrupted","expected_removed_mm3","volume_tolerance_mm3"}
    old=_number(spec["diameter_mm"])
    require(old>0 and abs(a["diameter_mm"]-old)<1e-5,"Source diameter mismatch")
    if spec["operation"]=="enlarge_bore":
        require(set(spec)<=common|{"diameter_mm","new_diameter_mm","end_allowance_mm"},"Unexpected bore option")
        require(all(r["surface"]=="inner" and abs(r["diameter_mm"]-old)<1e-5 for r in selected),
                "Use only equal-diameter inner bands")
        new=_number(spec["new_diameter_mm"])
        start,stop=map(_number,spec.get("end_allowance_mm",[0,0]))
        require(new>old+1e-5 and min(start,stop)>=0 and max(start,stop)<=min(r["length_mm"] for r in selected)/2,
                "Only enlargements with explicit bounded end allowance are supported")
        profile=[]
        for row in selected:
            lo,hi=row["span_mm"]
            r=old/2-min(old/10,1.e-4)
            profile.append([(lo-start,r),(hi+stop,r),(hi+stop,new/2),(lo-start,new/2)])
        return a,profile,dict(diameter_mm=new,count=len(ids),surface="inner")
    require(spec["operation"]=="extend_pilot" and len(ids)==2 and
            set(spec)<=common|{"diameter_mm","new_length_mm","length_mm"},"Unsupported pilot request")
    b=selected[1]
    require(a["surface"]==b["surface"]=="outer" and b["diameter_mm"]>old and b["full_ring"],
            "Expected an external pilot followed by a complete larger journal")
    require(abs(_number(spec["length_mm"])-a["length_mm"])<1e-5,"Pilot length mismatch")
    delta=_number(spec["new_length_mm"])-a["length_mm"]
    require(1e-5<delta<b["length_mm"]-1e-4,"Pilot can only extend within the next band")
    joint,=[s for s in features["steps"] if s["cylinder_ids"]==ids]
    require(joint["transition_types"] in (["plane"],["plane","cone"]),"Only square or chamfered shoulders")
    z=a["span_mm"][1]
    r=old/2
    big=b["diameter_mm"]/2
    corner=b["span_mm"][0]-z
    if "cone" in joint["transition_types"]:
        from OCP.TopAbs import TopAbs_FACE
        from OCP.TopoDS import TopoDS
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        faces=list(step_xcaf._subshapes(solid,TopAbs_FACE))
        cone=BRepAdaptor_Surface(TopoDS.Face_s(faces[joint["transition_faces"][1]])).Cone()
        require(corner>0 and abs(abs(cone.SemiAngle())-math.pi/4)<1e-7 and big-corner>r,
                "Expected a 45 degree chamfer")
    else:
        require(abs(corner)<1e-6,"Unsupported shoulder gap")
        corner=0
    end=z+delta
    clearance=min(a["length_mm"]/4,1e-3)
    outline=[(z-clearance,r),(end,r)]
    if corner:
        outline.extend([(end,big-corner),(end+corner,big)])
    outline.extend([(end+corner,big+clearance),(z-clearance,big+clearance)])
    return a,[outline],dict(diameter_mm=old,length_mm=a["length_mm"]+delta,delta_mm=delta,
                             chamfer_mm=corner,surface="outer",
                             analytic_removed_mm3=math.pi*(big*big-r*r)*delta)


def _unchanged(a,b):
    return (a["surface"]==b["surface"] and _aligned(a,b)
            and abs(a["diameter_mm"]-b["diameter_mm"])<2e-5
            and math.dist(a["span_mm"],b["span_mm"])<2e-5
            and abs(a["area_mm2"]-b["area_mm2"])<max(2e-4,1e-6*a["area_mm2"]))


def _verify(old,new,spec,target):
    ids=spec["ids"]
    source={r["id"]:r for r in old["cylinders"]}
    pool=list(new["cylinders"])
    for i,r in source.items():
        if i in ids:continue
        match=next((x for x in pool if _unchanged(r,x)),None)
        require(match is not None,"Non-target cylindrical feature changed: "+str(i))
        pool.remove(match)
    require(len(pool)==len(ids),"Unexpected number of modified bands")
    changed=[]
    for n,i in enumerate(ids):
        a=source[i]
        left,right=a["span_mm"]
        desired=target["diameter_mm"]
        if spec["operation"]=="extend_pilot":
            if n==0:right+=target["delta_mm"]
            else:
                left+=target["delta_mm"]
                desired=a["diameter_mm"]
        # An enlarged bore may intersect its existing lead-in at a different height.
        tol=max(spec.get("end_allowance_mm",[0,0]))+2e-5
        matches=[b for b in pool if b["surface"]==a["surface"] and _aligned(a,b)
                 and abs(b["diameter_mm"]-desired)<2e-5 and
                 max(abs(x-y) for x,y in zip(b["span_mm"],(left,right)))<=tol]
        require(len(matches)==1,"Cannot uniquely verify target band "+str(i))
        b=matches[0]
        pool.remove(b)
        changed.append(dict(before_id=i,after_id=b["id"],before_diameter_mm=a["diameter_mm"],
                            after_diameter_mm=b["diameter_mm"],before_span_mm=a["span_mm"],after_span_mm=b["span_mm"]))
    def slots(f):
        return sorted((s["width_mm"],s["depth_mm"],*s["span_mm"]) for s in f["end_slots"])
    x,y=slots(old),slots(new)
    require(len(x)==len(y) and all(math.dist(i,j)<2e-5 for i,j in zip(x,y)),"End slot changed")
    return dict(changed=changed,other_cylinders_checked=len(source)-len(ids),end_slots_checked=len(x))


def _write_bytes(shape,precision_mm=None):
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Writer,STEPControl_AsIs
    writer=STEPControl_Writer()
    if precision_mm is not None:
        writer.SetTolerance(precision_mm)
    require(writer.Transfer(shape,STEPControl_AsIs)==IFSelect_RetDone,"STEP transfer failed")
    stream=BytesIO()
    require(writer.WriteStream(stream)==IFSelect_RetDone,"STEP write failed")
    return stream.getvalue()


def _roundtrip(work,kind,precision_mm=None):
    if kind=="step":
        payload=_write_bytes(work,precision_mm)
        return payload,_solid(step_xcaf._read_bytes(payload))
    require(kind=="brep","Unknown trial format")
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Shape
    from OCP.BRep import BRep_Builder
    stream=BytesIO()
    BRepTools.Write_s(work,stream)
    payload=stream.getvalue()
    reopened=TopoDS_Shape()
    BRepTools.Read_s(reopened,BytesIO(payload),BRep_Builder())
    require(not reopened.IsNull(),"BREP round trip failed")
    return payload,reopened


def _route(old,spec,kind,method):
    require(method in {"auto","analytic","boolean"},"Unknown construction method")
    interrupted=(kind=="step" and spec["operation"]=="enlarge_bore" and
                 spec.get("allow_interrupted") is True and
                 all(not row["full_ring"] for row in old["cylinders"] if row["id"] in spec["ids"]))
    if method=="auto":return "analytic" if interrupted else "boolean"
    require(method!="analytic" or interrupted,"Analytic construction requires interrupted STEP bore sectors")
    return method


def _analytic(source,encoding,shape,old,before,spec,target,report):
    from step_bore import build
    from step_prepare import source_precision_mm,prepare_step_copy
    source_bytes=source.read_bytes()
    precision=source_precision_mm(source_bytes)
    require(precision is not None,"Analytic bore requires unambiguous millimetre STEP context")
    def reopen(payload):
        return _solid(step_xcaf._read_bytes(payload.decode(encoding or "utf-8").encode("utf-8")))
    # Construct the unmodified control using the same intersections, not a file copy.
    control,_=build(source_bytes,old,spec,encoding,control=True)
    ctrl=reopen(control)
    ctrl_delta=_measure([ctrl])["volume_mm3"]-before["volume_mm3"]
    require(abs(ctrl_delta)<=1e-5 and math.dist(step_xcaf.bounds_mm(ctrl),step_xcaf.bounds_mm(shape))<1e-4,
            "Unchanged intersection control failed")
    _verify(old,feature_probe.probe(ctrl),spec,dict(target,diameter_mm=spec["diameter_mm"]))
    payload,model=build(source_bytes,old,spec,encoding)
    work=reopen(payload)
    raw=_measure([work])
    removed=before["volume_mm3"]-raw["volume_mm3"]
    expected=model["shell_removed_mm3"]
    require(expected>0 and abs(removed-expected)<=min(1e-8*before["volume_mm3"],.01*expected),
            "Analytic annular volume mismatch")
    require(math.dist(step_xcaf.bounds_mm(shape),step_xcaf.bounds_mm(work))<1e-4,"Overall bounds changed")
    checked=_verify(old,feature_probe.probe(work),spec,target)
    if "expected_removed_mm3" in spec:
        require(abs(_number(spec["expected_removed_mm3"])-removed)<=spec.get("volume_tolerance_mm3",1e-3),
                "Unexpected removal: "+str(removed))
    # Keep the analytic STEP with its original topology. Independently transfer it
    # through the kernel and apply the same round-trip guards as the Boolean route.
    copy,prep=prepare_step_copy(work,raw["volume_mm3"])
    _,again=_roundtrip(copy,"step",precision)
    exchanged=_measure([again])
    delta=exchanged["volume_mm3"]-raw["volume_mm3"]
    require(math.isclose(exchanged["volume_mm3"],raw["volume_mm3"],rel_tol=1e-8,abs_tol=1e-5)
            and abs(delta)<=.01*removed,"Volume changed during independent STEP round trip")
    require(math.dist(step_xcaf.bounds_mm(shape),step_xcaf.bounds_mm(again))<1e-4,
            "Overall bounds changed during independent STEP round trip")
    _verify(old,feature_probe.probe(again),spec,target)
    require(file_hash(source)==spec["source_sha256"],"Input changed during operation")
    report.update(status="step_reopened",after=raw,removed_mm3=removed,checks=checked,
                  intersections=model,control_delta_mm3=ctrl_delta,shell_residual_mm3=removed-expected,
                  step_transfer=dict(prep,source_uncertainty_mm=precision,independent_reexport=exchanged),
                  before_exchange_mm3=raw["volume_mm3"],exchange_delta_mm3=delta,
                  output_encoding=encoding or "utf-8")
    return report,payload


def run(source,spec,encoding=None,build=False,kind="step",method="auto"):
    require(source.is_file() and source.suffix.lower() in (".step",".stp"),"Expected STEP part")
    require(file_hash(source)==spec["source_sha256"],"Source changed after measurement")
    shape=_solid(step_xcaf.read_step(source,encoding))
    old=feature_probe.probe(shape)
    before=_measure([shape])
    anchor,profiles,target=_profile(shape,old,spec)
    tol=_number(spec.get("volume_tolerance_mm3",1e-3))
    require(tol>0,"Positive volume tolerance required")
    method=_route(old,spec,kind,method)
    report=dict(source_sha256=spec["source_sha256"],request=spec,target=target,before=before,format=kind,
                method=method,status="planned",native_edited=False,assembly_checked=False)
    if method=="boolean":report["cutter_profiles_zr_mm"]=profiles
    if not build:return report,None
    if method=="analytic":return _analytic(source,encoding,shape,old,before,spec,target,report)
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopTools import TopTools_ListOfShape
    work=shape
    for outline in profiles:
        args,tools=TopTools_ListOfShape(),TopTools_ListOfShape()
        args.Append(work)
        tools.Append(_tool(anchor,outline))
        cut=BRepAlgoAPI_Cut()
        cut.SetArguments(args)
        cut.SetTools(tools)
        cut.SetNonDestructive(True)
        cut.Build()
        require(cut.IsDone(),"Local cut failed")
        if spec["operation"]=="extend_pilot":
            # The cutter continues an existing pilot. Join its tangent axial bands.
            cut.SimplifyResult(True,True)
        solids=list(step_xcaf._subshapes(cut.Shape(),TopAbs_SOLID))
        require(len(solids)==1,"Cut split or removed the original solid")
        work=solids[0]
    raw=_measure([work])
    precision=None
    if kind=="step":
        from step_prepare import source_precision_mm,prepare_step_copy
        precision=source_precision_mm(source.read_bytes())
        work,prep=prepare_step_copy(work,raw["volume_mm3"])
        report["step_transfer"]=dict(prep,source_uncertainty_mm=precision)
    payload,reopened=_roundtrip(work,kind,precision)
    after=_measure([reopened])
    require(after["solids"]==1,"Expected one solid after exchange")
    require(math.isclose(after["volume_mm3"],raw["volume_mm3"],rel_tol=1e-8,abs_tol=1e-5)
            and abs(after["volume_mm3"]-raw["volume_mm3"]) <= .01*(before["volume_mm3"]-raw["volume_mm3"]),
            f"Volume changed during {kind} round trip: {raw['volume_mm3']:.9f} -> {after['volume_mm3']:.9f} mm3")
    require(math.dist(step_xcaf.bounds_mm(shape),step_xcaf.bounds_mm(reopened))<1e-4,
            "Overall bounds changed")
    removed=before["volume_mm3"]-after["volume_mm3"]
    require(removed>0,"No measurable reduction")
    if "analytic_removed_mm3" in target:
        require(abs(target["analytic_removed_mm3"]-removed)<=tol,"Shoulder volume mismatch")
    if "expected_removed_mm3" in spec:
        require(abs(_number(spec["expected_removed_mm3"])-removed)<=tol,"Unexpected removal: "+str(removed))
    checked=_verify(old,feature_probe.probe(reopened),spec,target)
    report.update(status=kind+"_reopened",after=after,removed_mm3=removed,checks=checked,
                  before_exchange_mm3=raw["volume_mm3"],exchange_delta_mm3=after["volume_mm3"]-raw["volume_mm3"])
    require(file_hash(source)==spec["source_sha256"],"Input changed during operation")
    return report,payload


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("request",type=Path)
    p.add_argument("--encoding")
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--build",action="store_true",help="Export checked standalone solid trial")
    p.add_argument("--method",choices=("auto","boolean","analytic"),default="auto",
                   help="Auto uses analytic intersections for explicitly selected interrupted STEP bores")
    p.add_argument("--format",choices=("step","brep"),default="step",help="Explicit output format, never converted on failure")
    args=p.parse_args(argv)
    try:
        require(not args.out.exists(),"Use a new output directory")
        report,data=run(args.source,read_json(args.request),args.encoding,args.build,args.format,args.method)
        out=new_dir(args.out)
        if data:
            path=out/("trial.stp" if args.format=="step" else "trial.brep")
            with path.open("xb") as stream:stream.write(data)
            report["trial_sha256"]=file_hash(path)
            require(path.read_bytes()==data,"Trial write mismatch")
        save(out/"rebuild.json",report)
        print(report["status"],report.get("removed_mm3"),out/"rebuild.json")
        return 0
    except Exception as exc:
        print("Local rebuild failed:",type(exc).__name__,exc,file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
