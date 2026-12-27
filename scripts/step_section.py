"""World-coordinate plane sections. OCP is needed only when evaluating a shape."""
from math import ceil, floor, hypot, isfinite, log10
from html import escape


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def _cross(a, b):
    i, j, k = a
    x, y, z = b
    return [j*z-k*y, k*x-i*z, i*y-j*x]


def _unit(v):
    norm = hypot(*v)
    if not isfinite(norm) or norm < 1e-12:
        raise ValueError("Plane normal must be nonzero")
    return [a/norm for a in v]


def plane(spec):
    """Named cuts use conventional screen axes. Oblique distance is along unit normal."""
    basis = [[1,0,0], [0,1,0], [0,0,1]]
    if "=" in spec:
        name, value = spec.upper().split("=", 1)
        if name not in ("X", "Y", "Z"):
            raise ValueError("Use X=35, Y=0, Z=0 or nx,ny,nz,d")
        i = "XYZ".index(name)
        n, d = basis[i], float(value)
        u, v = [a for j, a in enumerate(basis) if j != i]
        labels = [s for s in "XYZ" if s != name]
        title = f"{name} = {d:g} mm"
    else:
        x, y, z, d = map(float, spec.split(","))
        n = _unit([x, y, z])
        u = _unit(_cross(min(basis, key=lambda a:abs(_dot(a,n))), n))
        v = _cross(n, u)
        labels = ["U", "V"]
        title = f"n = ({n[0]:.3g}, {n[1]:.3g}, {n[2]:.3g})   d = {d:g} mm"
    if not isfinite(d):
        raise ValueError("Non-finite cut distance")
    return dict(normal=n, offset_mm=d, origin_mm=[d*x for x in n], u=u, v=v, labels=labels, title=title)


def section(shape, frame, tolerance):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Pln, gp_Pnt, gp_Dir
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    cut = gp_Pln(gp_Pnt(*frame["origin_mm"]), gp_Dir(*frame["normal"]))
    alg = BRepAlgoAPI_Section(shape, cut, False)
    alg.Approximation(True)
    alg.Build()
    if not alg.IsDone():
        raise ValueError("Open CASCADE plane intersection failed")
    ex = TopExp_Explorer(alg.Shape(), TopAbs_EDGE)
    lines = []
    while ex.More():
        curve = BRepAdaptor_Curve(TopoDS.Edge_s(ex.Current()))
        sample = GCPnts_QuasiUniformDeflection(curve, tolerance)
        if not sample.IsDone() or sample.NbPoints() < 2:
            raise ValueError("Unable to sample a section edge")
        line = []
        for k in range(1, sample.NbPoints()+1):
            p = sample.Value(k).Coord()
            if not all(map(isfinite,p)) or abs(_dot(p,frame["normal"])-frame["offset_mm"]) > max(1e-4,tolerance):
                raise ValueError("Invalid plane intersection coordinate")
            line.append([round(_dot(p,frame[a]), 7) for a in ("u","v")])
        lines.append(line)
        ex.Next()
    return lines


COLORS = ("#986439","#355b83","#d54b20","#008079","#903a73","#748591",
          "#5f54a3","#283540","#aa790e","#3e7841","#0678ad","#b43b4c")


def svg(data, groups):
    """Static SVG with matching group IDs for the local HTML viewer."""
    frame, lines = data["frame"], data["lines"]
    points = [p for curves in lines.values() for line in curves for p in line]
    if not points:
        raise ValueError("No section curves")
    xs, ys = zip(*points)
    left, right = min(xs), max(xs)
    bottom, top = min(ys), max(ys)
    w = 1120
    h = max(405, min(787, int(980*(top-bottom)/max(right-left,1e-9))))
    scale = min((w-165)/max(right-left,1e-9), (h-102)/max(top-bottom,1e-9))
    def X(x):return (w+22)/2+(x-(left+right)/2)*scale
    def Y(y):return h/2-(y-(bottom+top)/2)*scale
    labels = frame["labels"]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="Segoe UI,Arial,sans-serif">',
             '<rect width="100%" height="100%" fill="#fcfdfc"/>',
             f'<text x="25" y="26" font-size="15" font-weight="600" fill="#274963">{escape(frame["title"])}</text>']
    rough = 76/scale
    power = 10**floor(log10(rough))
    step = next(t*power for t in (1,2,2.5,5,10) if t*power >= rough)
    for i in (0,1):
        a,b = (left,right) if i==0 else (bottom,top)
        for k in range(ceil((a-24/scale)/step),floor((b+24/scale)/step)+1):
            value = step*k
            x,y = X(value),Y(value)
            if i == 0:
                ends, tx, ty, anchor = (x,34,x,h-34),x,h-13,"middle"
            else:
                ends, tx, ty, anchor = (56,y,w-43,y),49,y+4,"end"
            if (i == 1 and not 40 <= y <= h-32) or (i == 0 and x > w-90):
                continue
            a1,b1,a2,b2 = ends
            style = 'stroke="#e1e8eb"' if k else 'stroke="#89a1af" stroke-dasharray="10 4 2 4"'
            parts += [f'<path d="M{a1:.3f} {b1:.3f} L{a2:.3f} {b2:.3f}" {style}/>',
                      f'<text x="{tx:.3f}" y="{ty:.3f}" text-anchor="{anchor}" fill="#60778b" font-size="13">{value:g}</text>']
    parts += [f'<text x="{w-65}" y="{h-13}" font-size="14" fill="#35546b">{labels[0]} / mm</text>',
              f'<text x="{w-65}" y="26" font-size="14" fill="#35546b">{labels[1]} / mm</text>']
    for j, group in enumerate(groups):
        parts.append(f'<g data-group="{j}" stroke="{COLORS[j%len(COLORS)]}" stroke-width="1.65" fill="none" stroke-linejoin="round"><title>{escape(group["name"])}</title>')
        for ident in group["ids"]:
            curves = lines.get(str(ident), [])
            if not curves:
                continue
            path = " ".join("M"+" L".join(f"{X(x):.3f},{Y(y):.3f}" for x,y in line) for line in curves)
            parts.append(f'<path d="{path}"><title>#{ident} · {escape(group["name"])}</title></path>')
        parts.append('</g>')
    return "\n".join(parts+["</svg>"])
