"""Pick circular interface candidates from one STEP occurrence in a right-handed local frame."""
import argparse
import math
from pathlib import Path
import sys

import feature_probe
import step_study


# Numerical grouping tolerances for analytic surfaces, not design clearances.
EPS = 1e-5
ANGLE_EPS = 1e-8


def _num(value):
    short=round(value,10)
    return 0.0 if short==0 else short


def _band(row):
    return dict(diameter_mm=_num(row["diameter_mm"]), span_mm=list(map(_num,row["span_mm"])),
                cylinder_id=row["id"], face_ids=row["face_ids"])


def _parallel(a,b):
    return a["solid"]==b["solid"] and math.dist(a["direction"],b["direction"])<=ANGLE_EPS


def _reorder(a,b,by_id):
    """Map all b centers back to a in angular order. PCD and count alone are insufficient."""
    if (not _parallel(a,b) or a["count"]!=b["count"]
            or math.dist(a["center_mm"],b["center_mm"])>EPS):
        return None
    ids=b["cylinder_ids"]
    first=by_id[a["cylinder_ids"][0]]["origin_mm"]
    starts=[j for j,k in enumerate(ids) if math.dist(first,by_id[k]["origin_mm"])<=EPS]
    if len(starts)!=1:
        return None
    j=starts[0]
    ordered=ids[j:]+ids[:j]
    if all(math.dist(by_id[u]["origin_mm"],by_id[v]["origin_mm"])<=EPS
           for u,v in zip(a["cylinder_ids"],ordered)):
        return ordered
    return None


def _candidate(group,by_id):
    ref=group[0]
    center=ref["center_mm"]
    x,y=feature_probe._basis(ref["direction"])
    frame=dict(origin_mm=list(map(_num,center)),x_axis=x,y_axis=y,z_axis=ref["direction"])
    xy=[]
    for k in ref["cylinder_ids"]:
        v=[a-b for a,b in zip(by_id[k]["origin_mm"],center)]
        xy.append([_num(feature_probe._dot(v,axis)) for axis in (x,y)])
    layers=[]
    for layer in group:
        ids=_reorder(ref,layer,by_id)
        layers.append(dict(diameter_mm=_num(layer["diameter_mm"]),span_mm=list(map(_num,layer["span_mm"])),
                           cylinder_ids=ids,face_ids=[by_id[i]["face_ids"] for i in ids]))
    center_bands,outer_bands=[],[]
    for row in by_id.values():
        if not (row["full_ring"] and _parallel(ref,row)
                and math.dist(row["origin_mm"],center)<=EPS):
            continue
        if row["surface"]=="inner":center_bands.append(_band(row))
        elif row["surface"]=="outer":outer_bands.append(_band(row))
    for bands in (center_bands,outer_bands):
        bands.sort(key=lambda r:r["span_mm"])
    # A remote boss on the same axis does not set this flange's candidate diameter.
    lo,hi=group[0]["span_mm"][0],group[-1]["span_mm"][1]
    outside=max((r["diameter_mm"] for r in outer_bands
                 if min(hi,r["span_mm"][1])-max(lo,r["span_mm"][0])>EPS),default=None)
    return dict(solid=ref["solid"],frame=frame,count=ref["count"],
                pcd_mm=_num(ref["pitch_circle_diameter_mm"]),
                angle_deg=_num(ref["angles_deg"][0]),centers_xy_mm=xy,
                diameters_mm=sorted({r["diameter_mm"] for r in layers}),layers=layers,
                center_diameters_mm=sorted({r["diameter_mm"] for r in center_bands}),
                center_bands=center_bands,outer_diameter_mm=outside,outer_bands=outer_bands)


def extract(probe,instance_id):
    """Keep full face evidence for the selected occurrence, never infer hole intent or fit."""
    if probe.get("format")!="feature-probe/1" or probe.get("unit")!="mm" or probe.get("frame")!="world":
        raise ValueError("需要世界坐标、毫米单位的 STEP 圆柱面回读")
    found=[r for r in probe["instances"] if r["id"]==instance_id]
    if len(found)!=1:raise ValueError("找不到唯一的实例编号")
    instance=found[0]
    features=instance["features"]
    by_id={r["id"]:r for r in features["cylinders"]}
    if len(by_id)!=len(features["cylinders"]):raise ValueError("圆柱面编号重复")
    groups=[]
    for ring in sorted(features["hole_patterns"],key=lambda p:p["span_mm"]):
        # This list contains only equally spaced full inner rings from feature_probe.
        matched=[]
        for group in groups:
            if abs(group[-1]["span_mm"][1]-ring["span_mm"][0])<=EPS:
                if _reorder(group[0],ring,by_id) is not None:
                    matched.append(group)
        if len(matched)==1:matched[0].append(ring)
        else:groups.append([ring])
    return dict(format="step-interface/1",file=probe["file"],sha256=probe["sha256"],
                unit="mm",id=instance_id,part=instance["part"],path=instance["path"],
                interfaces=[_candidate(group,by_id) for group in groups],evidence=instance,
                limits=probe["limits"]+["geometric_candidates_only","zero_is_closest_axis_point_to_world_origin",
                                         "outer_is_largest_axially_overlapping_coaxial_full_band"])


def brief(result):
    lines=[f"{result['part']}（{result['id']}）接口候选 {len(result['interfaces'])} 组，单位 mm"]
    def ds(values):
        return "/".join(f"Ø{v:.10g}" for v in values) or "未识别"
    for item in result["interfaces"][:3]:
        outer=item["outer_diameter_mm"]
        outside=ds([outer]) if outer is not None else "未识别"
        lines.append(f"{item['count']}×{ds(item['diameters_mm'])}  PCD{item['pcd_mm']:.10g} "
                     f"起角{item['angle_deg']:.10g}°，中心{ds(item['center_diameters_mm'])}，外圆{outside}")
    if len(result["interfaces"])>3:lines.append("其余候选见文件")
    return "\n".join(lines)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("--id",type=int,required=True,help="STEP 实例编号")
    p.add_argument("--out",required=True,type=Path,help="新 JSON 文件")
    p.add_argument("--encoding",choices=("gbk","gb18030","utf-8","cp1252"))
    args=p.parse_args(argv)
    try:
        out=args.out.absolute()
        if out.suffix.lower()!=".json" or out.exists() or out.is_symlink() or out.resolve()!=out:
            raise ValueError("输出须为新 JSON 文件，不能含链接或 ..")
        result=extract(feature_probe.read(args.source,args.encoding,ids=[args.id]),args.id)
        out.parent.mkdir(parents=True,exist_ok=True)
        step_study.save(out,result)
        print(brief(result))
        return 0 if result["interfaces"] else 2
    except Exception as err:
        print("接口提取未完成。"+str(err)[:200],file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
