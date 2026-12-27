"""Optional XCAF reader for self-contained STEP models. No CAD session or file output."""
from io import BytesIO
import math
from pathlib import Path
import re


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _finite(values):
    numbers = list(values)
    _require(all(map(math.isfinite, numbers)), "Non-finite STEP geometry")
    return numbers


def _subshapes(shape, kind):
    from OCP.TopExp import TopExp_Explorer

    items = TopExp_Explorer(shape, kind)
    while items.More():
        yield items.Current()
        items.Next()


def bounds_mm(shape):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    _require(not box.IsVoid() and not box.IsOpen(), "Empty or unbounded STEP occurrence")
    return _finite(box.Get())


def _volume(shape):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_SOLID

    # Open surfaces can yield misleading signed integrals. Only count closed solids.
    volumes = []
    for solid in _subshapes(shape, TopAbs_SOLID):
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(solid, props, True)
        volumes.append(props.Mass())
    if not volumes or any(v <= 0 or not math.isfinite(v) for v in volumes):
        return len(volumes), None
    return len(volumes), math.fsum(volumes)


def _name(label):
    from OCP.TDataStd import TDataStd_Name

    value = TDataStd_Name()
    if label.FindAttribute(TDataStd_Name.GetID_s(), value):
        return value.Get().ToExtString() or "?"
    return "?"


def _entry(label):
    from OCP.TDF import TDF_Tool
    from OCP.TCollection import TCollection_AsciiString

    entry = TCollection_AsciiString()
    TDF_Tool.Entry_s(label, entry)
    return entry.ToCString()


def _occurrences(tool, units):
    from OCP.TDF import TDF_Label, TDF_LabelSequence
    from OCP.TopLoc import TopLoc_Location

    result = []

    def visit(label, frame, indices, names, ancestors):
        instance = _name(label)
        # Reuse is valid across branches. Detect cycles only along this ancestry.
        while True:
            key = _entry(label)
            _require(key not in ancestors, "Cyclic STEP reference at " + key)
            ancestors = ancestors | {key}
            if not tool.IsReference_s(label):
                break
            target = TDF_Label()
            _require(tool.GetReferredShape_s(label, target), "Missing STEP reference at " + key)
            frame = frame.Multiplied(tool.GetLocation_s(label))
            label = target

        part = _name(label)
        names = names + [instance + ":" + part]
        if tool.IsAssembly_s(label):
            children = TDF_LabelSequence()
            _require(tool.GetComponents_s(label, children) and children.Length(),
                     "Empty STEP assembly at " + key)
            frame = frame.Multiplied(tool.GetLocation_s(label))
            for i in range(children.Length()):
                visit(children.Value(i+1), frame, indices + [str(i)], names, ancestors)
            return

        shape = tool.GetShape_s(label)
        _require(not shape.IsNull(), "Unresolved STEP shape at " + key)
        world = shape.Moved(frame)
        tr = world.Location().Transformation()
        count, volume = _volume(world)
        row = dict(id=len(result), part=part, path="/".join(names), occurrence="/".join(indices),
                   definition=key, source_units=units.copy(), nsolid=count, volume_mm3=volume,
                   bounds_mm=bounds_mm(world),
                   matrix=_finite(tr.Value(i,j) for i in range(1,4) for j in range(1,5)))
        result.append((row, world))

    roots = TDF_LabelSequence()
    tool.GetFreeShapes(roots)
    _require(roots.Length(), "No transferable STEP roots")
    for i in range(roots.Length()):
        visit(roots.Value(i+1), TopLoc_Location(), [str(i)], [], set())
    return result


def _read_bytes(data):
    # Only self-contained Part 21 input. Avoid resolving document references
    # relative to the current working directory or to the source directory.
    _require(data.lstrip().upper().startswith(b"ISO-10303-21;") and
             data.rstrip().upper().endswith(b"END-ISO-10303-21;"), "Expected complete STEP Part 21")
    _require(not re.search(rb"\b(?:DOCUMENT_FILE|EXTERNAL_SOURCE)\s*\(|\bREFERENCE\s*;", data, re.I),
             "Use a self-contained STEP without external references")
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TColStd import TColStd_SequenceOfAsciiString
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFDoc import XCAFDoc_DocumentTool

    doc = TDocStd_Document(TCollection_ExtendedString("MDTV-XCAF"))
    XCAFDoc_DocumentTool.SetLengthUnit_s(doc, 0.001)  # metres per internal unit
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    stream = BytesIO(data)
    _require(reader.ReadStream("model.stp", stream) == IFSelect_RetDone, "STEP import failed")
    lengths, angles, solid_angles = (TColStd_SequenceOfAsciiString() for _ in range(3))
    reader.Reader().FileUnits(lengths, angles, solid_angles)
    units = [lengths.Value(i+1).ToCString() for i in range(lengths.Length())]
    _require(units and all(v.strip() for v in units), "Missing STEP length units")
    reader.ChangeReader().SetSystemLengthUnit(1.0)  # OpenCascade transfer target in mm
    _require(reader.Transfer(doc), "STEP transfer failed")
    _require(reader.Reader().SystemLengthUnit() == 1.0, "STEP transfer target is not millimetres")
    return _occurrences(tool, units)


def read_step(path, encoding=None):
    """Return (metadata, world shape) pairs in root and component traversal order.

    Occurrence indices and definition labels are local to this import. A readable
    path can repeat when several instances share the same name.
    """
    data=Path(path).read_bytes()
    if encoding:
        _require(encoding in ("gbk","gb18030","utf-8","cp1252"),"Unsupported STEP text encoding")
        data=data.decode(encoding,errors="strict").encode("utf-8")
    elif not data.isascii():
        try:
            data.decode("utf-8",errors="strict")
        except UnicodeDecodeError as err:
            raise ValueError("Legacy STEP text. Confirm the original encoding and supply --encoding.") from err
    return _read_bytes(data)


def _line(axis):
    """Canonicalize an unoriented infinite line by its closest point to (0,0,0)."""
    d = axis.Direction().Coord()
    if next(v for v in d if abs(v) > 1e-9) < 0:
        d = [-v for v in d]
    a = axis.Location().Coord()
    t = math.fsum(x*y for x,y in zip(a,d))
    return _finite(d), _finite(x-t*y for x,y in zip(a,d))


def axes(shape):
    """Rank candidate axes by area of supporting analytic faces in world space.

    Grouping uses rounded keys (8 decimals for directions, 5 for origin in mm).
    A candidate does not establish a bore, fit, mating relation or motion.
    """
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Cone
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopoDS import TopoDS

    groups = {}
    for face in _subshapes(shape, TopAbs_FACE):
        surface = BRepAdaptor_Surface(TopoDS.Face_s(face))
        kind = surface.GetType()
        if kind not in (GeomAbs_Cylinder, GeomAbs_Cone):
            continue
        geom = surface.Cylinder() if kind == GeomAbs_Cylinder else surface.Cone()
        direction, origin = _line(geom.Axis())
        key = tuple(round(v,8) for v in direction) + tuple(round(v,5) for v in origin)
        if key not in groups:
            groups[key] = dict(direction=direction, origin_mm=origin, face_count=0,
                               area_mm2=0.0, cylinder_faces=0, cone_faces=0,
                               radii_mm=set(), semi_angles_deg=set())
        item = groups[key]
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(face, props)
        area = props.Mass()
        _require(math.isfinite(area) and area >= 0, "Invalid STEP face area")
        item["area_mm2"] += area
        item["face_count"] += 1
        if kind == GeomAbs_Cylinder:
            item["cylinder_faces"] += 1
            item["radii_mm"].add(round(geom.Radius(), 6))
        else:
            item["cone_faces"] += 1
            item["semi_angles_deg"].add(round(abs(math.degrees(geom.SemiAngle())), 6))
    for item in groups.values():
        for field in ("radii_mm","semi_angles_deg"):
            item[field] = sorted(item[field])
    return sorted(groups.values(), key=lambda row: (-row["area_mm2"], -row["face_count"]))
