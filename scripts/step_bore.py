"""Restricted analytic check for interrupted, axial bores in an isolated STEP part.

Call after STEP/XCAF validation, feature_probe and local_rebuild._profile.
Re-intersect the supporting planes and cones. Preserve other STEP records.
This constructs a different model from a BRep Boolean; never claim the latter
survived exchange. Reopen and verify geometry before keeping the result.
"""
from collections import defaultdict
import hashlib
import math
import re


def check(condition, message):
    if not condition:
        raise ValueError(message)


def number(x):
    check(math.isfinite(x), "Non-finite geometry")
    s = format(x, ".15g").upper()
    a, b, c = s.partition("E")
    return a + ("" if "." in a else ".") + b + c


def vector(values):
    return ",".join(map(number, values))


def blend(a, b, t):
    return tuple(x + t * (y - x) for x, y in zip(a, b))


def project(h):
    return tuple(x / h[3] for x in h[:3])


def trim_conic(record, poles, start, end, radial, goal):
    """Keep the outer segment of a positive-weight quadratic rational Bezier."""
    wm = re.search(r"RATIONAL_B_SPLINE_CURVE\(\(([^)]+)\)\)", record)
    km = re.search(r"WITH_KNOTS\(\(3,3\),\(([^)]+)\)", record)
    check(wm and km and "B_SPLINE_CURVE(2," in record and ".HYPERBOLIC_ARC." in record
          and len(poles) == 3, "Expected one rational quadratic hyperbola segment")
    weights = list(map(float, wm[1].split(",")))
    ka, kc = map(float, km[1].split(","))
    check(len(weights) == 3 and min(weights) > 0 and ka < kc, "Invalid conic weights or knots")
    a, b, c = [tuple(x*w for x in (*q, 1.)) for q, w in zip(poles, weights)]
    ascending = radial(poles[0]) < radial(poles[2])
    # The derivative of this rational segment is a positive weighted sum
    # of control-polygon directions. Require monotone radial projection.
    sign = 1 if ascending else -1
    for x, y in zip(poles, poles[1:]):
        check(sign * (radial(y) - radial(x)) > 0, "Non-monotone conic control polygon")
    check(min(map(radial, poles)) - 1e-7 <= goal < max(map(radial, poles)) - 1e-6,
          "New bore would consume the lead-in")
    lo, hi = 0., 1.
    for _ in range(60):
        t = (lo + hi) / 2
        q, m = blend(a, b, t), blend(b, c, t)
        h = blend(q, m, t)
        if (radial(project(h)) < goal) == ascending:
            lo = t
        else:
            hi = t
    knot = ka + t * (kc - ka)
    if ascending:
        a, b, ka = h, m, knot
    else:
        b, c, kc = q, h, knot
    check(math.dist(project(a), start) < 1e-6 and math.dist(project(c), end) < 1e-6,
          "New hyperbola endpoints do not agree with the support intersections")
    updated = record
    # Equal numeric strings can occur in unrelated fields, including multiplicities.
    for (i,j), value in sorted([(wm.span(1),vector((a[3],b[3],c[3]))),
                                (km.span(1),vector((ka,kc)))],reverse=True):
        updated = updated[:i] + value + updated[j:]
    return updated, [project(h) for h in (a, b, c)]


def build(data, features, spec, encoding=None, *, control=False):
    """Return STEP bytes in original encoding and analytic checks. No file writes.

    control=True regenerates the ORIGINAL diameter for the no-change control.
    The original request must still specify a genuine enlargement.
    """
    from step_prepare import source_precision_mm
    check(source_precision_mm(data) is not None, "Expected one assigned millimetre STEP uncertainty")
    check(hashlib.sha256(data).hexdigest() == spec["source_sha256"], "Wrong source STEP")
    check(spec["operation"] == "enlarge_bore" and spec.get("allow_interrupted") is True,
          "Requires an explicitly reviewed interrupted bore")
    ids = spec["ids"]
    check(isinstance(ids,list) and all(type(k) is int for k in ids) and len(set(ids))==len(ids),
          "Expected distinct integer band IDs")
    chosen = [row for row in features["cylinders"] if row["id"] in ids]
    check(chosen and len(chosen) == len(ids), "Band selection is incomplete or ambiguous")
    axis = chosen[0]["origin_mm"]
    old = spec["diameter_mm"] / 2
    goal = spec["new_diameter_mm"] / 2
    check(0 < old < goal and math.isfinite(goal), "Requires a finite enlargement")
    for row in chosen:
        check(row["surface"] == "inner" and not row["full_ring"]
              and math.dist(axis, row["origin_mm"]) < 1e-6
              and math.dist(row["direction"], (0, 0, 1)) < 1e-8
              and abs(row["diameter_mm"]/2 - old) < 1e-6, "Expected coaxial +Z inner sectors")
    enc = encoding or "utf-8"
    text = data.decode(enc)
    check(text.encode(enc) == data, "Lossless encoding round trip required")
    check(text.count("\nDATA;") == 1 and text.split("\nDATA;",1)[1].count("ENDSEC;") == 1,
          "Expected one STEP data section")
    pattern = re.compile(r"^#(\d+)=([^\r\n;]+);(?=\r?$)", re.M)
    rows = {}
    parents = defaultdict(list)
    refs = {}
    for line in text.split("\nDATA;", 1)[1].split("ENDSEC;", 1)[0].splitlines():
        if not line.strip() or (line.startswith("/*") and line.endswith("*/")):
            continue
        check("/*" not in line and "*/" not in line, "Embedded comments unsupported")
        match = pattern.fullmatch(line)
        check(match, "Only single-line unambiguous STEP records are supported")
        key, expr = int(match[1]), match[2]
        check(key not in rows, "Duplicate STEP record")
        rows[key] = expr
        refs[key] = list(map(int, re.findall(r"#(\d+)", re.sub(r"'[^']*'", "", expr))))
        for other in refs[key]:
            parents[other].append(key)

    def istype(i, name):
        return rows[i].startswith(name + "(")

    check(all(j in rows for j in parents), "STEP contains unresolved references")
    check(sum(istype(i,"CLOSED_SHELL") for i in rows) == 1 and
          sum(istype(i,"MANIFOLD_SOLID_BREP") for i in rows) == 1, "Expected one closed solid")
    angles = [i for i in rows if "PLANE_ANGLE_UNIT()" in rows[i]]
    check(len(angles)==1 and "SI_UNIT($,.RADIAN.)" in rows[angles[0]] and
          any("GLOBAL_UNIT_ASSIGNED_CONTEXT(" in rows[i] for i in parents[angles[0]]),
          "Expected explicit radians")

    def obj(i):
        return refs[i][-1]

    def xyz(i):
        check(istype(i, "CARTESIAN_POINT") or istype(i, "DIRECTION"), "Unsupported coordinates")
        a, b, c = map(float, rows[i].split(",(")[1][:-2].split(","))
        check(all(map(math.isfinite,(a,b,c))), "Non-finite coordinates")
        return a, b, c

    def point(i):
        check(istype(i, "VERTEX_POINT"), "Missing edge vertex")
        return xyz(obj(i))

    def radius(i):
        return float(rows[i].rsplit(",", 1)[1][:-1])

    def frame(i):
        check(istype(obj(i), "AXIS2_PLACEMENT_3D"), "Expected 3D support frame")
        pos, n, _ = refs[obj(i)]
        return xyz(pos), xyz(n)

    def vertical(n):
        return math.hypot(*n[:2]) < 1e-8 and abs(abs(n[2])-1) < 1e-8

    matches = []
    for i in rows:
        if istype(i, "CYLINDRICAL_SURFACE") and abs(radius(i)-old) < 1e-6:
            pos, n = frame(i)
            if vertical(n) and math.dist(pos[:2], axis[:2]) < 1e-6:
                matches.append(i)
    check(len(matches) == 1, "Expected exactly one shared STEP cylinder")
    cyl, = matches
    cx, cy, _ = frame(cyl)[0]
    r = radius(cyl)
    check(goal > r, "Requested radius must exceed the actual support")
    if control:
        goal = r
    faces = parents[cyl]
    check(len(faces) == sum(len(b["face_ids"]) for b in chosen),
          "Every sector sharing the cylinder must be selected")

    def radial(q):
        return math.hypot(q[0]-cx, q[1]-cy)

    def incident(edge):
        current = [edge]
        for kinds in (("ORIENTED_EDGE",), ("EDGE_LOOP",), ("FACE_OUTER_BOUND", "FACE_BOUND"), ("ADVANCED_FACE",)):
            current = [j for k in current for j in parents[k]]
            check(len(current) == 2 and all(any(istype(j, t) for t in kinds) for j in current),
                  "Requires a two-sided manifold edge")
        return [obj(j) for j in current]

    boundaries = {}
    vertices = set()
    for face in faces:
        check(istype(face, "ADVANCED_FACE") and len(refs[face]) == 2
              and rows[face].endswith(",.F.)"), "Expected an inner single-loop sector")
        bound = refs[face][0]
        check(istype(bound, "FACE_OUTER_BOUND") and istype(obj(bound), "EDGE_LOOP"), "Unexpected face loop")
        edges = [obj(i) for i in refs[obj(bound)]]
        check(len(edges) in (4, 5), "Expected an unbroken sector with optional short seam")
        boundaries[face] = edges
        for e in edges:
            vertices.update(refs[e][:2])
    edges = sorted({e for v in vertices for e in parents[v]})
    check(all(istype(e, "EDGE_CURVE") and rows[e].endswith(",.T.)") for e in edges),
          "Unsupported edge orientation or vertex dependency")
    supports = {e: incident(e) for e in edges}
    local = {}
    for v in vertices:
        q = point(v)
        check(abs(radial(q)-r) < 1e-6, "Off-cylinder vertex")
        side = []
        slopes = []
        flat = 0
        for surface in {s for e in parents[v] for s in supports[e]} - {cyl}:
            pos, n = frame(surface)
            if istype(surface, "PLANE"):
                check(abs(sum((x-y)*d for x, y, d in zip(q, pos, n))) < 1e-6, "Vertex off support plane")
                if vertical(n):
                    flat += 1
                else:
                    check(abs(n[2]) < 1e-8, "Oblique side plane unsupported")
                    side.append(n)
            elif istype(surface, "CONICAL_SURFACE"):
                rho, ang = map(float, rows[surface][:-1].rsplit(",", 2)[1:])
                check(vertical(n) and math.dist(pos[:2], (cx, cy)) < 1e-6 and 0 < ang < math.pi/2,
                      "Non-coaxial or unsupported cone")
                slope = n[2] / math.tan(ang)
                check(abs(pos[2]+(r-rho)*slope-q[2]) < 1e-6, "Cone misses bore endpoint")
                slopes.append(slope)
            else:
                raise ValueError("Only plane and cone neighbours are supported")
        check(len(side) <= 1 and flat + len(slopes) == 1
              and (side or (slopes and len(parents[v]) == 2)), "Unsupported seam or ambiguous end")
        local[v] = (q, side[0] if side else None, slopes[0] if slopes else 0.)

    def intersect(v, rho):
        (x, y, z), n, slope = local[v]
        x -= cx
        y -= cy
        if n:
            dx, dy = -n[1], n[0]
            dot = x*dx + y*dy
            check(abs(dot) > 1e-5, "Tangent sector boundary")
            s = math.copysign(math.sqrt(dot*dot + rho*rho - x*x - y*y), dot) - dot
            x += dx*s
            y += dy*s
        else:
            x, y = x*rho/r, y*rho/r
        return cx+x, cy+y, z+(rho-r)*slope

    def sector(face, rho):
        spans, angles = [], []
        for e in boundaries[face]:
            c = obj(e)
            if not istype(c, "CIRCLE"):
                continue
            pos, n = frame(c)
            check(abs(radius(c)-r) < 1e-6 and vertical(n)
                  and math.dist(pos[:2], (cx, cy)) < 1e-6, "Non-coaxial boundary arc")
            a, b = (intersect(v, rho) for v in refs[e][:2])
            check(abs(a[2]-b[2]) < 1e-6, "Non-planar arc")
            spans.append(a[2])
            if any(istype(s, "PLANE") for s in supports[e]):
                # Use the complete arc on the planar end. A split at the STEP
                # seam on the conical end need not be an exact circle.
                theta = (math.atan2(b[1]-cy, b[0]-cx) - math.atan2(a[1]-cy, a[0]-cx)) * n[2]
                angles.append(theta % math.tau)
        check(len(spans) == 2 and angles and max(angles) < math.pi and min(angles) > 1e-5
              and max(angles)-min(angles) < 1e-6, "Unsupported or inconsistent sector boundary")
        return sorted(spans), sum(angles)/len(angles)

    allowance = spec.get("end_allowance_mm", [0., 0.])
    check(len(allowance)==2 and all(type(x) in (int,float) and math.isfinite(x) and
          0 <= x <= min(row["length_mm"] for row in chosen)/2 for x in allowance),
          "Unsupported end allowances")
    counts = defaultdict(int)
    for face in faces:
        span, _ = sector(face, r)
        changed, _ = sector(face, goal)
        band = [row for row in chosen if math.dist(span, row["span_mm"]) < 1e-6]
        check(len(band) == 1, "Sector cannot be mapped to a unique selected band")
        counts[band[0]["id"]] += 1
        check(0 <= span[0]-changed[0]+1e-7 <= allowance[0]+2e-7
              and 0 <= changed[1]-span[1]+1e-7 <= allowance[1]+2e-7, "Lead-in allowance exceeded")
    check(all(counts[b["id"]] == len(b["face_ids"]) for b in chosen), "Missing selected sector")

    def layer(rho):
        total = 0.
        for face in faces:
            (low, high), angle = sector(face, rho)
            total += rho * (high-low) * angle
        return total

    def integrate(n):
        dr = (goal-r)/n
        values = [layer(r+j*dr) for j in range(n+1)]
        return dr/3 * (values[0]+values[-1]+4*sum(values[1:-1:2])+2*sum(values[2:-1:2]))

    removed = integrate(8)
    err = abs(removed - integrate(4))
    check(err < 1e-6, "Shell integration did not converge")
    updated = {}

    def assign(i, record):
        check(i not in updated and (i == cyl or len(parents[i]) == 1),
              "Shared geometric representation would change an unrelated entity")
        updated[i] = record

    def coords(i, values):
        if math.dist(xyz(i), values) > 1e-9:
            assign(i, rows[i].split(",(")[0]+",("+vector(values)+"))")

    def last(i, value):
        if abs(radius(i)-value) > 1e-9:
            assign(i, rows[i].rsplit(",", 1)[0]+","+number(value)+")")

    moved = {v: intersect(v, goal) for v in vertices}
    last(cyl, goal)
    for v, q in moved.items():
        coords(obj(v), q)
    nlines = narcs = nconics = 0
    for e in edges:
        v, w, curve = refs[e]
        check(len(parents[curve]) == 1, "Shared boundary curve")
        a, b = (moved.get(i, point(i)) for i in (v, w))
        if istype(curve, "LINE"):
            loc, vec = refs[curve]
            check(istype(vec, "VECTOR") and len(parents[vec]) == 1 and
                  math.dist(xyz(loc), point(v)) < 1e-6,
                  "Expected a line originating at its start vertex")
            start_to_end = tuple(x + d * radius(vec) for x, d in zip(xyz(loc), xyz(obj(vec))))
            check(math.dist(start_to_end, point(w)) < 1e-6,
                  "Expected vector trimmed to the original end vertex")
            length = math.dist(a, b)
            check(length > 1e-6 and sum((y-x)*d for x, y, d in zip(a, b, xyz(obj(vec)))) > 0,
                  "Enlargement would eliminate or reverse a side edge")
            if cyl in supports[e] and any(istype(i, "CONICAL_SURFACE") for i in supports[e]):
                check(abs(a[2]-b[2]) < 1e-6 and abs(radial(blend(a,b,.5))-goal) < .002,
                      "Only an existing short conical seam chord is supported")
            if cyl not in supports[e]:
                # This line belongs to two fixed planes. Vertices are stored
                # independently from its exact support and may differ within
                # the source tolerance. Slide on the original support rather
                # than rotating the support to hit fuzzy vertices.
                check(all(istype(i, "PLANE") for i in supports[e]), "Expected fixed intersecting planes")
                direction = xyz(obj(vec))
                check(abs(math.hypot(*direction)-1.) < 1e-8, "Invalid line direction")
                def shift(v, new):
                    d = tuple(y-x for x,y in zip(point(v), new))
                    amount = sum(m*n for m,n in zip(d,direction))
                    check(math.dist(d, tuple(amount*t for t in direction)) < 1e-7, "Motion off fixed line")
                    return amount
                u0 = shift(v, a)
                u1 = shift(w, b)
                coords(loc, tuple(x+u0*dx for x,dx in zip(xyz(loc),direction)))
                length = radius(vec) + u1 - u0
                check(length > 1e-6, "Line trim reversed")
            else:
                coords(loc, a)
                coords(obj(vec), [(y-x)/length for x,y in zip(a,b)])
            last(vec, length)
            nlines += 1
        elif istype(curve, "CIRCLE"):
            check(cyl in supports[e] and len(parents[obj(curve)]) == 1, "Unexpected circle dependency")
            center, _, ref = refs[obj(curve)]
            coords(center, (cx, cy, a[2]))
            # Keep the original signed angular offset between the start
            # vertex and circle seam. A merged topological vertex is not
            # necessarily exactly on the STEP trim curve.
            start = point(v)
            delta = math.atan2(a[1]-cy, a[0]-cx) - math.atan2(start[1]-cy, start[0]-cx)
            x, y, z = xyz(ref)
            check(abs(z)<1e-8 and math.dist((x,y),((start[0]-cx)/r,(start[1]-cy)/r))<1e-6,
                  "Expected circle seam aligned to the original arc start")
            ct, st = math.cos(delta), math.sin(delta)
            coords(ref, (x*ct-y*st,x*st+y*ct,z))
            last(curve, goal)
            narcs += 1
        else:
            check(any(istype(i, "CONICAL_SURFACE") for i in supports[e]), "Unexpected spline support")
            record, poles = trim_conic(rows[curve], [xyz(k) for k in refs[curve]], a, b, radial, goal)
            assign(curve, record)
            for k, q in zip(refs[curve], poles):
                coords(k, q)
            nconics += 1

    check(nconics > 0 and narcs == 2*len(faces), "Only interrupted bores with a conical entry")
    def patch(m):
        k = int(m[1])
        return "#"+m[1]+"="+updated[k]+";" if k in updated else m[0]

    header, body = text.split("\nDATA;")
    result = (header + "\nDATA;" + pattern.sub(patch, body)).encode(enc)
    return result, dict(control=control, sectors=len(faces), vertices=len(vertices), lines=nlines,
                        arcs=narcs, rational_trims=nconics, total_records=len(rows),
                        modified_records=sum(rows[k] != x for k, x in updated.items()),
                        shell_removed_mm3=removed, integration_change_mm3=err,
                        fixed_line_parameterization=True, angular_seam_offset_preserved=True)
