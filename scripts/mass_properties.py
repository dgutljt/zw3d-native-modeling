"""Offline mass and centre of gravity from a declared set of physical instances."""
from collections import defaultdict
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import sys


FORMAT = "mass-properties/1"
DENSITY = {"kg/m3":1.0, "kg/L":1e3, "g/cm3":1e3, "g/mm3":1e6, "kg/mm3":1e9}
UNKNOWN = {"?", "-", "待定", "未知", "未指定", "未定义", "未设置", "unknown", "undefined", "none", "n/a"}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _number(n):
    return type(n) in (float, int) and math.isfinite(n)


def _positive(n):
    return _number(n) and n > 0


def _text(s):
    return isinstance(s, str) and s.strip().casefold() not in UNKNOWN and bool(s.strip())


def _xyz(v):
    return isinstance(v, (list, tuple)) and len(v) == 3 and all(map(_number, v))


def _mass(volume, rho):
    if not (_positive(volume) and _positive(rho)):
        return None
    m = (volume * 1e-9) * rho
    _require(_positive(m), "Mass out of range")
    return m


def _material(part):
    errors = []
    name, declared = part.get("material"), part.get("declared_material")
    if not _text(name):
        errors.append("missing_material")
    if "declared_material" in part and (not _text(declared) or name != declared):
        errors.append("material_mismatch")
    if part.get("mixed", False) is not False:
        errors.append("unresolved_mixed_material")
    if part.get("density_basis","uniform") not in ("uniform", "effective"):
        errors.append("unverified_density_basis")
    if not _text(part.get("density_source")):
        errors.append("missing_density_source")
    rho, unit = part.get("density"), part.get("density_unit")
    factor = DENSITY.get(unit.strip().replace("³","3")) if isinstance(unit, str) else None
    if not factor:
        errors.append("unknown_density_unit")
    if not _positive(rho):
        errors.append("missing_or_invalid_density")
    # Do not let a software default, a material name or an unknown unit substitute
    # for the density approved for this calculation.
    normalized = rho*factor if factor and _positive(rho) else None
    if normalized is not None:
        _require(_positive(normalized), "Density out of range")
    if not _positive(part.get("volume_mm3")) or part.get("volume_unit","mm3") not in ("mm3","mm³"):
        errors.append("missing_or_invalid_volume")
    return normalized, errors


def _aggregate(rows):
    """Only publish totals over fully covered sets. Never use a partial centroid."""
    known = [r for r in rows if r["mass_kg"] is not None]
    subtotal = math.fsum(r["mass_kg"] for r in known)
    mass = subtotal if rows and len(known) == len(rows) else None
    default = None
    if rows and all(r["default_mass_kg"] is not None for r in rows):
        default = math.fsum(r["default_mass_kg"] for r in rows)
    center = None
    if mass and all(r["centroid_mm"] is not None for r in rows):
        center = [math.fsum(r["mass_kg"]*r["centroid_mm"][j] for r in rows)/mass for j in range(3)]
        _require(_xyz(center), "Centroid out of range")
    return dict(quantity=len(rows), known_quantity=len(known), known_mass_kg=subtotal,
                mass_kg=mass, default_mass_kg=default,
                project_minus_default_kg=mass-default if mass and default else None,
                centroid_mm=center)


def _rank(row):
    return (row["mass_kg"] is None, -row["known_mass_kg"])


def calculate(spec):
    """Return a mass report for one model in millimetres. Each instance counts once.

    The supplied centroids must already be in one common world frame. Mixed parts
    require body-level records or an explicitly documented homogeneous equivalent.
    """
    parts, instances = spec["parts"], spec["instances"]
    _require(isinstance(parts, dict) and isinstance(instances, list) and instances,
             "Provide a parts object and nonempty list of physical instances")
    _require(spec.get("unit","mm") == "mm" and spec.get("centroid_unit","mm") == "mm"
             and spec.get("volume_unit","mm3") in ("mm3","mm³"), "Use mm, mm3 and world coordinates")
    frame = spec.get("frame")
    _require(frame is None or _text(frame), "Invalid world frame label")
    by_part, by_group = defaultdict(list), defaultdict(list)
    rows, issues, definitions, seen = [], [], [], set()
    mismatch, missing_default, effective, missing_center = [], [], [], []
    coverage_ok = True
    for inst in instances:
        name, ident = inst["part"], inst["id"]
        _require(_text(name) and ((isinstance(ident,str) and ident.strip()) or type(ident) is int),
                 "Each physical instance needs a part and unique id")
        _require(str(ident) not in seen, "Duplicate instance: "+str(ident))
        seen.add(str(ident))
        group = inst.get("group")
        _require(group is None or _text(group), "Invalid instance group")
        _require(inst.get("quantity",1)==1 and type(inst.get("quantity",1)) is int,
                 "Expand repeated instances, never multiply an occurrence")
        by_part[name].append(inst)
    for name in [*parts, *sorted(set(by_part)-parts.keys())]:
        _require(_text(name), "Invalid part name")
        data = parts.get(name, {})
        _require(type(data) is dict, "Part definition must be an object")
        found, measured = by_part[name], []
        quantity = data.get("quantity")
        if "quantity" in data:
            _require(type(quantity) is int and quantity > 0,"Quantity must be a positive integer")
        if not found or (quantity is not None and quantity != len(found)):
            coverage_ok = False
            issues.append(dict(part=name,code="quantity_mismatch",expected=quantity,observed=len(found)))
        rho, errors = _material(data)
        if name not in parts:
            errors.append("missing_part_definition")
        issues.extend(dict(part=name,code=code) for code in errors)
        volume = data.get("volume_mm3")
        if "missing_or_invalid_volume" in errors:
            volume = None
        default = data.get("default_density_kg_m3")
        if not _positive(default):
            default = None
            missing_default.append(name)
        elif rho is not None and not math.isclose(default, rho, rel_tol=1e-10):
            mismatch.append(name)
        if data.get("density_basis") == "effective":
            effective.append(name)
        unit_mass = _mass(volume,rho) if not errors else None
        for inst in found:
            ident = inst["id"]
            center = inst.get("centroid_mm")
            if not _xyz(center) or inst.get("centroid_unit","mm") != "mm":
                center = None
                missing_center.append(ident)
            valid = True
            if "material" in inst and inst["material"] != data.get("material"):
                issues.append(dict(part=name,id=ident,code="instance_material_mismatch"))
                valid = False
            if "volume_mm3" in inst and not (_positive(inst["volume_mm3"]) and volume
                                             and math.isclose(inst["volume_mm3"],volume,rel_tol=1e-8)):
                issues.append(dict(part=name,id=ident,code="instance_volume_mismatch"))
                valid = False
            row = dict(id=ident,part=name,group=inst.get("group"),centroid_mm=center,
                       mass_kg=unit_mass if valid else None,default_mass_kg=_mass(volume,default) if valid else None)
            measured.append(row)
            rows.append(row)
            by_group[row["group"]].append(row)
        definitions.append(dict(part=name,material=data.get("material"),declared_material=data.get("declared_material"),
                                expected_quantity=quantity,volume_mm3=volume,density_kg_m3=rho,
                                default_density_kg_m3=default,density_source=data.get("density_source"),
                                density_basis=data.get("density_basis","uniform"),unit_mass_kg=unit_mass,
                                **_aggregate(measured)))
    total = _aggregate(rows)
    if not coverage_ok:
        total.update(mass_kg=None,default_mass_kg=None,project_minus_default_kg=None,centroid_mm=None)
    status = ("incomplete" if total["mass_kg"] is None else
              "mass_only" if total["centroid_mm"] is None else "complete")
    groups = [dict(group=k,**_aggregate(v)) for k,v in by_group.items()]
    return dict(format=FORMAT,status=status,frame=frame,provenance=spec.get("provenance"),
                **total,parts=sorted(definitions,key=_rank),groups=sorted(groups,key=_rank),
                instances=rows,issues=issues,missing_centroid_ids=missing_center,
                default_mismatch_parts=mismatch,default_unverified_parts=missing_default,
                effective_parts=effective)


def compare(before, after):
    """Delta of complete mass results. Match literal names only, no implicit registration."""
    indexes = []
    for result in (before,after):
        _require(result["format"]==FORMAT and result["status"] in ("complete","mass_only")
                 and _positive(result["mass_kg"]), "Cannot compare incomplete mass totals")
        index = {r["part"]:r["mass_kg"] for r in result["parts"]}
        _require(len(index)==len(result["parts"]) and all(_positive(v) for v in index.values())
                 and math.isclose(math.fsum(index.values()),result["mass_kg"],rel_tol=1e-10),
                 "Inconsistent part mass totals")
        indexes.append(index)
    a,b = indexes
    rows = [dict(part=n,before_kg=a.get(n),after_kg=b.get(n),
                 delta_kg=b.get(n,0)-a.get(n,0)) for n in sorted(a.keys() | b.keys())]
    center = None
    if (_text(before.get("frame")) and before["frame"]==after.get("frame") and
            all(_xyz(r.get("centroid_mm")) for r in (before,after))):
        center = [y-x for x,y in zip(before["centroid_mm"],after["centroid_mm"])]
    delta = after["mass_kg"]-before["mass_kg"]
    return dict(before_kg=before["mass_kg"],after_kg=after["mass_kg"],delta_kg=delta,
                delta_percent=100*delta/before["mass_kg"],centroid_delta_mm=center,
                parts=sorted(rows,key=lambda row:-abs(row["delta_kg"])))


def _read(path):
    def unique(pairs):
        result = dict(pairs)
        _require(len(result)==len(pairs), "Duplicate key in "+path.name)
        return result
    raw = path.read_bytes()
    return (json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique),
            hashlib.sha256(raw).hexdigest())


def _csv(path,rows):
    def cell(value):
        if isinstance(value,str) and value.lstrip().startswith(("=","+","-","@")):
            return "'"+value
        return value
    with path.open("x",encoding="utf-8-sig",newline="") as stream:
        writer = csv.writer(stream)
        keys = [k for k in rows[0] if k!="centroid_mm"]
        writer.writerow(keys+["cx_mm","cy_mm","cz_mm"])
        for row in rows:
            writer.writerow([cell(row[k]) for k in keys]+list(row["centroid_mm"] or [None]*3))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input",type=Path)
    p.add_argument("--baseline",type=Path,help="Previous mass.json with complete mass coverage")
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--require-centroid",action="store_true")
    args = p.parse_args(argv)
    try:
        out = args.out.absolute()
        _require(not out.exists() and out.resolve()==out,"Use a new output directory without links or ..")
        spec, source = _read(args.input)
        report = calculate(spec)
        report["input_sha256"] = source
        if args.baseline:
            previous, digest = _read(args.baseline)
            report["baseline_sha256"] = digest
            report["comparison"] = compare(previous,report) if report["mass_kg"] else None
        text = json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)
        out.mkdir(parents=True,exist_ok=False)
        for key in ("parts","groups","instances"):
            _csv(out/(key+".csv"),report[key])
        with (out/"mass.json").open("x",encoding="utf-8") as f:
            f.write(text+"\n")
    except (OSError,TypeError,ValueError,LookupError,OverflowError,AttributeError) as e:
        print("Invalid mass input:",e,file=sys.stderr)
        return 1
    print(report["status"],"mass kg",report["mass_kg"],"world centroid mm",report["centroid_mm"])
    print("Default density conflicts",len(report["default_mismatch_parts"]),
          "default not checked",len(report["default_unverified_parts"]),
          "equivalent density parts",len(report["effective_parts"]),out/"mass.json")
    return 2 if report["status"]=="incomplete" or (args.require_centroid and not report["centroid_mm"]) else 0


if __name__=="__main__":
    raise SystemExit(main())
