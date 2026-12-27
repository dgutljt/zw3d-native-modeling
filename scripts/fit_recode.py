"""Optional retry adapter for individually specified single-solid leaves."""
from io import BytesIO
from pathlib import Path

from assembly import digest, require
import fit_geometry
import step_xcaf


def normalized(source, row, index):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.STEPControl import STEPControl_Writer, STEPControl_ManifoldSolidBrep
    from OCP.TopAbs import TopAbs_SOLID

    p = source/row["file"]
    require(row["nsolid"]==1 and not row.get("surface_model_ids"),"仅能重编码无附属曲面的单实体")
    before = fit_geometry.read(p)
    require(BRepCheck_Analyzer(before).IsValid(),"源实体无效")
    merge = ShapeUpgrade_UnifySameDomain(before,True,True,False)
    merge.Build()
    writer = STEPControl_Writer()
    buf = BytesIO()
    require(writer.Transfer(merge.Shape(), STEPControl_ManifoldSolidBrep)==IFSelect_RetDone and
            writer.WriteStream(buf)==IFSelect_RetDone,"重编码失败")
    dest = source/f"Retry_{index:05d}.stp"
    with dest.open("xb") as f:
        f.write(buf.getvalue())
    after = fit_geometry.read(dest)
    require(BRepCheck_Analyzer(after).IsValid(),"重编码实体无效")
    n,v = step_xcaf._volume(before)
    count,w = step_xcaf._volume(after)
    require(n==count==1 and v and w and abs(v-w)<v*1.e-6,"重编码后体积不符")
    err = max(abs(x-y) for x,y in zip(step_xcaf.bounds_mm(before),step_xcaf.bounds_mm(after),strict=True))
    require(err<1.e-5,"重编码后边界不符")
    for a,b in ((before,after),(after,before)):
        diff = BRepAlgoAPI_Cut(a,b)
        require(diff.IsDone() and next(step_xcaf._subshapes(diff.Shape(),TopAbs_SOLID),None) is None,
                "新旧几何相减存在残余实体")
    row["file"] = dest.name
    return dict(source=p.name,encoded=dest.name,input_sha=digest(p),output_sha=digest(dest),
                volume_mm3=v,encoded_mm3=w,extent_delta=err)


def prepare(source, items, requested):
    wanted = set(requested)
    require(wanted and wanted.issubset({r["file"] for r in items}),"按拆件清单指定需要重编码的独立 STEP 零件名")
    return [normalized(Path(source),r,i) for i,r in enumerate(items,1) if r["file"] in wanted]
