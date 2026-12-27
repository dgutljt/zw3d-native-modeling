"""Preserve source STEP precision and bounded cone pcurves without changing 3D edges."""
import math
import re
import step_xcaf


def source_precision_mm(payload):
    """Use a single explicit, assigned millimetre uncertainty. Otherwise keep the writer default."""
    clean = re.sub(rb"/\*.*?\*/|'(?:[^']|'')*'", b" ", payload, flags=re.S)
    data = re.sub(rb"\s+", b"", clean).upper()
    if data.count(b"LENGTH_UNIT(") != 1 or data.count(b"UNCERTAINTY_MEASURE_WITH_UNIT(") != 1:
        return None
    unit = re.search(rb"(#\d+)=\(LENGTH_UNIT\(\)NAMED_UNIT\(\*\)SI_UNIT\(\.MILLI\.,\.METRE\.\)\);", data)
    value = re.search(rb"(#\d+)=UNCERTAINTY_MEASURE_WITH_UNIT\(LENGTH_MEASURE\(([+\d.E-]+)\),(#\d+),", data)
    if not unit or not value or value[3] != unit[1]:
        return None
    ctx = b"GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((" + value[1] + b"))GLOBAL_UNIT_ASSIGNED_CONTEXT(("
    if data.count(b"GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(") != 1 or ctx not in data:
        return None
    if unit[1] not in data.split(ctx, 1)[1].split(b"))", 1)[0].split(b","):
        return None
    try:
        tol = float(value[2])
    except ValueError:
        return None
    return tol if math.isfinite(tol) and tol > 0 else None


def prepare_step_copy(work, volume_mm3):
    """Clip only non-periodic, non-seam cone pcurves to their true edge intervals."""
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.Geom2d import Geom2d_BSplineCurve
    from OCP.GeomAbs import GeomAbs_Cone
    from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE
    from OCP.TopoDS import TopoDS
    from mass_input import _measure

    result = BRepBuilderAPI_Copy(work, True, False).Shape()
    builder = BRep_Builder()
    count = 0
    for face in step_xcaf._subshapes(result, TopAbs_FACE):
        f = TopoDS.Face_s(face)
        if BRepAdaptor_Surface(f).GetType() != GeomAbs_Cone:
            continue
        for edge in step_xcaf._subshapes(f, TopAbs_EDGE):
            e = TopoDS.Edge_s(edge)
            if BRep_Tool.IsClosed_s(e, f) or not BRep_Tool.SameRange_s(e) or not BRep_Tool.SameParameter_s(e):
                continue
            curve = BRep_Tool.CurveOnSurface_s(e, f, 0., 0.)
            if not isinstance(curve, Geom2d_BSplineCurve) or curve.IsPeriodic():
                continue
            lo, hi = BRep_Tool.Range_s(e, f)
            left, right = lo - curve.FirstParameter(), curve.LastParameter() - hi
            if min(left, right) < -1e-10 or max(left, right) <= 1e-9 or hi <= lo:
                continue
            bounded = curve.Copy()
            bounded.Segment(lo, hi)
            builder.UpdateEdge(e, bounded, f, BRep_Tool.Tolerance_s(e))
            builder.Range(e, f, lo, hi)
            count += 1
    after = _measure([result])
    if after["solids"] != 1 or abs(after["volume_mm3"] - volume_mm3) > 1e-5:
        raise ValueError("Cone pcurve preparation changed the solid")
    return result, {"bounded_pcurves":count, "prepared_volume_mm3":after["volume_mm3"]}
