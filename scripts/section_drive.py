"""Plan independent sketch dimensions for a closed meridian in (Z,r) millimetres."""
import math


def _require(ok, message):
    if not ok:
        raise ValueError("全约束回转截面" + message)


def _corner(prev, start, end, following, i):
    """Only a tangent quarter circle is determined by one radius and its two neighbours."""
    z, r, mz, mr = start
    a, b = end[:2]
    vertical = prev[0] == z and following[1] == b
    horizontal = prev[1] == r and following[0] == a
    _require(len(prev) == len(end) == 2 and (vertical or horizontal)
             and abs(z-a) > 1e-7 and abs(abs(z-a)-abs(r-b)) < 1e-7,
             f"第 {i+1} 段只支持连接水平线和竖线的相切四分之一圆弧")
    cz, cr = (a, r) if vertical else (z, b)
    mid = (cz + (z+a-2*cz)*math.sqrt(.5), cr + (r+b-2*cr)*math.sqrt(.5))
    _require(math.hypot(mz-mid[0], mr-mid[1]) < 1e-6 and
             (z-prev[0])*(a-z)+(r-prev[1])*(b-r) > 0 and
             (following[0]-a)*(a-z)+(following[1]-b)*(b-r) > 0,
             f"第 {i+1} 段圆弧不相切，请核对弧中点与相邻边方向")
    return abs(a-z)


def plan(points, share_radii=False):
    """A four-value point starts an arc through the given midpoint to the next point.

    Indices refer to original vertices. Each constant coordinate needs one dimension;
    two tangent points of a quarter circle are solved by its radius and adjacent lines.
    The SDK uses unsigned distances from the sketch origin, including for negative Z.
    """
    _require(type(share_radii) is bool, "的 share_radii 必须是布尔值")
    _require(isinstance(points, (list, tuple)) and 3 <= len(points) <= 80,
             "需要 3 至 80 个点，末尾无需重复首点")
    vertices = []
    for i, pt in enumerate(points):
        _require(isinstance(pt, (list, tuple)) and len(pt) in (2, 4)
                 and all(type(x) in (int, float) and -1e5 <= x <= 1e5 for x in pt)
                 and min(pt[1::2]) >= 0, f"第 {i+1} 个点应给出 [Z,半径]，圆弧另给弧中点，半径不能为负")
        vertices.append(tuple(map(float, pt)))
    n = len(vertices)
    _require(len({p[:2] for p in vertices}) == n, "含有重复点，请去掉重复的首尾点或折返点")
    drivers, edges, shared = {}, [], {}

    def bind(key, value):
        # A zero coordinate gets a geometric constraint, never a zero-length dimension.
        if value == 0:
            return "0"
        _require(abs(value) > 1e-7, "有尺寸过于接近零，请核对坐标")
        drivers[key] = abs(value)
        return key

    for i, pt in enumerate(vertices):
        prev, end, following = vertices[i-1], vertices[(i+1) % n], vertices[(i+2) % n]
        z, r = pt[:2]
        _require(math.dist(pt[:2], end[:2]) > 1e-7, f"第 {i+1} 段过短")
        dz = dr = arc = ""
        if len(pt) == 4:
            arc = bind(f"Fillet{i:02}", _corner(prev, pt, end, following, i))
        else:
            _require(len(prev) != 2 or not (prev[0] == z == end[0] or prev[1] == r == end[1]),
                     f"第 {i+1} 点处的连续水平或竖直边请合并")
            if z == end[0] or (len(prev) == 2 and z != prev[0]):
                dz = bind(f"bZ{i:02}", z)
            if r == end[1] or (len(prev) == 2 and r != prev[1]):
                if share_radii and r in shared:
                    dr = shared[r]
                else:
                    dr = bind(f"bR{i:02}", r)
                    shared[r] = dr
        edges.append([z, r, dz, dr, arc])
    _require(drivers, "缺少有效尺寸")
    return dict(drivers_mm=drivers, edges=edges, share_radii=share_radii)


def header(data, literal):
    """Emit data after section_drive.inc. The generated keys double as SDK expressions."""
    lines = ["#define SECTION_DRIVEN 1", "static const SectionDriver sectionDrivers[]={"]
    lines.extend("{%s,%.17g}," % (literal(key), val) for key, val in data["drivers_mm"].items())
    lines.extend(["};", "static const SectionEdge sectionEdges[]={"])
    for z, r, dz, dr, arc in data["edges"]:
        lines.append("{%.17g,%.17g,%s,%s,%s}," % (z, r, literal(dz), literal(dr), literal(arc)))
    return "\n".join(lines + ["};"]) + "\n"
