"""Build a constraint plan for a stepped shaft or through-bored sleeve (mm, +Z)."""
from math import isfinite, pi, isclose
import re


def dimension(x, *, allow_zero=False):
    if type(x) not in (float, int) or not isfinite(x) or not (0 <= x <= 1e5):
        raise ValueError(f"Invalid dimension in mm: {x!r}")
    if (not allow_zero and x == 0) or abs(x - round(x, 3)) > 1e-10:
        raise ValueError("Use positive dimensions with at most three decimal places")
    return round(float(x), 3)


def plan(spec):
    """Place a single driving dimension on each horizontal/vertical edge."""
    if set(spec) != {"name", "material", "bore_mm", "segments"}:
        raise ValueError("Specify exactly name, material, bore_mm, segments")
    name, mat = spec["name"], spec["material"]
    if (not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,40}", name)
            or re.fullmatch(r"(?i)CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]", name)):
        raise ValueError("Choose a short valid file stem (letters, digits, hyphens, underscores)")
    if not isinstance(mat, str) or not mat.strip() or not mat.isprintable() or len(mat) > 40:
        raise ValueError("Use a short material label. Use 待定 if unspecified.")
    pieces = spec["segments"]
    if not isinstance(pieces, list) or not 1 <= len(pieces) <= 16:
        raise ValueError("Template supports 1..16 constant-OD segments")
    bore = dimension(spec["bore_mm"], allow_zero=True)
    variables = {"sBore": bore} if bore else {}
    z, volume, prev = 0.0, 0.0, None
    edges = [[0, bore/2, "fix_x"]]
    stations = []
    for i, row in enumerate(pieces, 1):
        if set(row) != {"od_mm","length_mm"}:
            raise ValueError(f"Segment {i}: provide od_mm and length_mm")
        d, w = dimension(row["od_mm"]), dimension(row["length_mm"])
        if d <= bore or d == prev:
            raise ValueError("OD must exceed bore; merge adjacent identical ODs")
        if prev is not None and abs(d-prev)<0.021:
            raise ValueError("Tiny radial step near SDK tolerance. Use a nominal fit, keep deviations in the drawing.")
        prev = d
        variables.update({f"sOD{i}": d, f"sLen{i}": w})
        stations.append(f"sLen{i}")
        edges.append([z, d/2, f"sOD{i}/2"])
        z = round(z+w, 3)
        edges.append([z, d/2, "+".join(stations)])
        volume += pi*(d*d-bore*bore)*w/4
    edges.append([z, bore/2, "sBore/2" if bore else "fix_y"])
    # A single intentional width change has a closed-form volume response.
    delta = round(max(0.1, pieces[0]["length_mm"] * 0.05), 3)
    dv = pi*(pieces[0]["od_mm"]**2-bore**2)*delta/4
    return dict(name=name, material=mat, variables_mm=variables, edges=edges,
                length_mm=z, diameter_mm=max(s["od_mm"] for s in pieces),
                volume_mm3=volume, trial_delta_mm=delta, trial_volume_mm3=volume+dv)


def header(p, literal):
    v = p["variables_mm"]
    lines = ["static Driver drivers[]={"]
    lines.extend('{"%s",%.3f},' % (k,x) for k,x in v.items())
    lines += ["};", "static Vertex vertices[]={"]
    for z, r, expr in p["edges"]:
        lines.append('{%.3f,%.4f,"%s",0},' % (z, r, expr))
    return "\n".join(lines + ["};", "static const char *material = "+literal(p["material"])+";",
            "static const char *stem = "+literal(p["name"])+";",
            "static const double trial_width = %.3f;" % (v["sLen1"]+p["trial_delta_mm"])])


def verify(p, run, rows):
    """Check persisted geometry and the sacrificial edit against analytic values."""
    from pathlib import Path
    results = {}
    for phase in ("nominal", "edited", "restored"):
        sample = [r for r in rows if r[:2] == ["measure", phase]]
        if len(sample)!=1:
            raise ValueError("Missing or ambiguous readback: "+phase)
        _, _, lo, hi, diameter, volume, dims, features, mat = sample[0]
        edited = phase == "edited"
        height = p["length_mm"] + (p["trial_delta_mm"] if edited else 0)
        expected = p["trial_volume_mm3" if edited else "volume_mm3"]
        if not (abs(float(lo)) < 1e-5 and abs(float(hi)-height) < 1e-5
                and abs(float(diameter)-p["diameter_mm"]) < 1e-5
                and isclose(float(volume),expected,rel_tol=1e-7,abs_tol=1e-6)
                and int(dims) == len(p["variables_mm"]) and int(features)>0
                and mat == p["material"]):
            raise ValueError("Unexpected regenerated geometry or material: "+repr(sample[0]))
        actual = {r[2]:float(r[3]) for r in rows if r[:2]==["driver",phase]}
        for k,x in p["variables_mm"].items():
            want = x + (p["trial_delta_mm"] if edited and k=="sLen1" else 0)
            if k not in actual or not isclose(actual[k],want,rel_tol=0,abs_tol=1e-7):
                raise ValueError(f"{phase} variable {k} did not persist")
        results[phase] = dict(length_mm=float(hi),diameter_mm=float(diameter),
                              volume_mm3=float(volume),drivers_mm=actual,features=int(features))
    if results["nominal"] != results["restored"]:
        raise ValueError("Nominal part changed after trial")
    for file in (Path("pack")/(p["name"]+".Z3PRT"), Path("pack")/(p["name"]+".stp"),
                 Path("trial")/"Variant.Z3PRT"):
        if not (run/file).is_file() or not (run/file).stat().st_size:
            raise ValueError("Output missing: "+str(file))
    return results
