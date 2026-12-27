"""Orthographic STEP thumbnail using native surface normals and a CPU depth buffer."""
from io import BytesIO
import math

from OCP.BRep import BRep_Tool
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepLib import BRepLib_ToolTriangulatedShape
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.Bnd import Bnd_Box
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
import numpy as np
from PIL import Image, ImageFilter

from assembly import require

WIDTH, HEIGHT = 1280, 1024
MAX_TRIANGLES, MAX_NODES = 180_000, 240_000
MAX_EDGE_NODES = 32_768


def _meshed_faces(shape, linear_mm, info=None):
    """Count before expanding vertices. Retry only on budget overflow, once."""
    for retry, angle in enumerate((.13, .23)):
        if retry:
            # OCC otherwise reuses the finer triangulations even on a coarser request.
            BRepTools.Clean_s(shape)
        mesh = BRepMesh_IncrementalMesh(shape, linear_mm, False, angle, False)
        require(mesh.IsDone(), "STEP 曲面离散失败")
        faces = []
        triangles = nodes = 0
        it = TopExp_Explorer(shape, TopAbs_FACE)
        while it.More():
            face, loc = TopoDS.Face_s(it.Current()), TopLoc_Location()
            t = BRep_Tool.Triangulation_s(face, loc)
            require(t is not None and t.NbTriangles(), "存在无法预览的面")
            triangles += t.NbTriangles()
            nodes += t.NbNodes()
            if triangles > MAX_TRIANGLES or nodes > MAX_NODES:
                break
            faces.append((face, loc, t))
            it.Next()
        else:
            require(faces, "没有可预览的面")
            if info is not None:
                info.update(coarsened=bool(retry), angular_rad=angle, linear_mm=linear_mm,
                            max_deflection_mm=max(t.Deflection() for _, _, t in faces))
            return faces
        faces.clear()
    raise ValueError("曲面过于复杂，降低角度精度后仍超出预览预算，请选较小的单件")


def _single_solid(shape):
    # A STEP export may also contain a sketch or the start wire of a through cut.
    # Use only the material body for triangulation and the displayed extents.
    solids = TopExp_Explorer(shape, TopAbs_SOLID)
    require(solids.More(), "没有可预览的实体")
    solid = solids.Current()
    solids.Next()
    require(not solids.More(), "含多个实体，请先拆件")
    return solid


def _sharp_edges(faces, positions, normals):
    """Use only shared B-rep boundaries. Return indices into the existing vertex array."""
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopTools import TopTools_IndexedMapOfShape
    # A skipped overlay must never cause more tessellation or partial linework.
    if len(faces) > 4096:
        return []
    keys, pending, indices = TopTools_IndexedMapOfShape(), {}, []
    offset, budget = -1, MAX_EDGE_NODES
    threshold = 2 * math.sin(math.radians(8))  # Unit normals differ by at least 16 degrees.
    for fi, (face, loc, mesh) in enumerate(faces):
        exp = TopExp_Explorer(face, TopAbs_EDGE)
        while exp.More():
            edge = TopoDS.Edge_s(exp.Current())
            exp.Next()
            key = keys.Add(edge)
            if key > 8192:
                return []
            poly = BRep_Tool.PolygonOnTriangulation_s(edge, mesh, loc)
            if poly is None:
                continue
            other = pending.pop(key, None)
            if other is None:
                budget -= poly.NbNodes()
                if budget < 0:
                    return []
                pending[key] = fi, offset, poly
                continue
            face_id, start, twin = other
            if fi == face_id or poly.NbNodes() != twin.NbNodes():
                continue  # Periodic seam or unrelated samples.
            previous = None
            for j in range(1, poly.NbNodes()+1):
                a, b = start+twin.Node(j), offset+poly.Node(j)
                if (math.dist(positions[a], positions[b]) > 1.e-6 or
                        math.dist(normals[a], normals[b]) < threshold):
                    previous = None
                    continue
                if previous is not None:
                    indices.extend((previous, a))
                previous = a
        offset += mesh.NbNodes()
    return indices


def _mesh(raw, info=None, *, extents=False):
    reader = STEPControl_Reader()
    require(reader.ReadStream("part.stp", BytesIO(raw)) == IFSelect_RetDone
            and reader.NbRootsForTransfer() == 1 and reader.TransferRoots() == reader.NbShapes() == 1,
            "STEP 需为一个完整的几何根")
    shape = reader.OneShape()
    shape = _single_solid(shape)
    bounds = Bnd_Box()
    BRepBndLib.Add_s(shape, bounds)
    box = bounds.Get()
    span = math.dist(box[:3], box[3:])
    require(math.isfinite(span) and span > 0, "几何尺寸无效")
    if extents and info is not None:
        # The mesh may miss circular extrema. Use the imported shape for the readout.
        exact = Bnd_Box()
        BRepBndLib.AddOptimal_s(shape, exact, False, False)
        limits = exact.Get()
        lengths = [limits[i+3]-limits[i] for i in range(3)]
        require(all(math.isfinite(v) and v > 0 for v in lengths), "包围盒无效")
        info["extent"] = lengths
    vertices, normals, triangles = [], [], []
    faces = _meshed_faces(shape, span/5200, info)
    for face, loc, t in faces:
        BRepLib_ToolTriangulatedShape.ComputeNormals_s(face, t)
        offset = len(vertices)-1
        triangles.extend(tuple(k+offset for k in t.Triangle(i).Get()) for i in range(1,t.NbTriangles()+1))
        rev = face.Orientation() == TopAbs_REVERSED
        tr = loc.Transformation()
        for i in range(1, t.NbNodes()+1):
            pos, normal = t.Node(i), t.Normal(i)
            if not loc.IsIdentity():
                pos.Transform(tr)
                normal.Transform(tr)
            vertices.append(pos.Coord())
            normals.append((normal.Reversed() if rev else normal).Coord())
    if extents and info is not None:
        try:
            info["lines"] = _sharp_edges(faces, vertices, normals)
        except (ImportError, AttributeError, RuntimeError, TypeError, ValueError, IndexError):
            info["lines"] = []  # Optional topology API, keep the existing shaded preview.
    return np.asarray(vertices), np.asarray(normals), np.asarray(triangles)


def _ranges(lo, hi):
    """Expand short integer spans into row indices and pixel positions."""
    counts = np.maximum(hi-lo, 0)
    rows = np.repeat(np.arange(len(lo)), counts)
    return rows, np.arange(len(rows)) + (lo+counts-np.cumsum(counts))[rows]


def _raster(vertices, normals, triangles, azimuth, elevation):
    a, e = map(math.radians, (azimuth % 360, elevation))
    eye = [math.cos(a)*math.cos(e), math.sin(a)*math.cos(e), math.sin(e)]
    right = [-math.sin(a), math.cos(a), 0]
    camera = np.stack([right, np.cross(eye, right), eye])
    xyz, n = vertices@camera.T, normals@camera.T
    xyz[:,1] *= -1
    dx, dy = np.ptp(xyz[:,:2], axis=0)
    require(min(dx, dy) > 0 and np.isfinite(xyz).all() and np.isfinite(n).all(), "投影无效")
    xyz -= (xyz.max(axis=0)+xyz.min(axis=0))/2
    xyz *= .90*min(WIDTH/dx, HEIGHT/dy)
    xyz[:,:2] += [WIDTH/2, HEIGHT/2]
    faces = triangles[n[triangles,2].max(axis=1) > -1e-5]
    faces = np.take_along_axis(faces, xyz[faces,1].argsort(axis=1), axis=1)
    a, b, c = xyz[faces].transpose(1,0,2)
    u, v = b-a, c-a
    det = u[:,0]*v[:,1]-v[:,0]*u[:,1]
    # Bound both overdraw and the peak number of interpolated samples.
    valid = np.flatnonzero(abs(det)>1e-9)
    effort = np.cumsum((abs(det)*.5 + v[:,1] + abs(u[:,0]) + abs(v[:,0]) + 1)[valid])
    require(len(effort) and effort[-1] < 36_000_000, "视图为空或重叠面过多")
    depth = np.full(WIDTH*HEIGHT, -1e8, np.float32)
    normal = np.zeros((WIDTH*HEIGHT, 3), np.float32)
    for block in np.split(valid, np.flatnonzero(np.diff(effort//220_000))+1):
        rows, y = _ranges(np.ceil(a[block,1]).astype(int), np.ceil(c[block,1]).astype(int))
        i = block[rows]
        left = a[i,0] + (y-a[i,1])*v[i,0]/v[i,1]
        first = (y < b[i,1])[:,None]
        p, q = np.where(first,a[i],b[i]), np.where(first,b[i],c[i])
        right = p[:,0]+(q[:,0]-p[:,0])*(y-p[:,1])/(q[:,1]-p[:,1])
        rows, x = _ranges(np.ceil(np.minimum(left,right)-1e-6).astype(int),
                          np.floor(np.maximum(left,right)+1e-6).astype(int)+1)
        y, i = y[rows], i[rows]
        pos = y*WIDTH+x
        dx, dy = x-a[i,0], y-a[i,1]
        s, t = (dx*v[i,1]-dy*v[i,0])/det[i], (u[i,0]*dy-u[i,1]*dx)/det[i]
        z = (a[i,2]+s*u[i,2]+t*v[i,2]).astype(np.float32)
        np.maximum.at(depth, pos, z)
        visible = z == depth[pos]
        f = faces[i[visible]]
        s, t = s[visible,None], t[visible,None]
        normal[pos[visible]] = n[f[:,0]]*(1-s-t) + n[f[:,1]]*s + n[f[:,2]]*t
    return depth.reshape(HEIGHT, WIDTH), normal.reshape(HEIGHT, WIDTH, 3)


def _shade(z, n):
    n /= np.sqrt((n*n).sum(axis=2, keepdims=True)+1e-15)
    mask = z > -1e8
    require(mask.any(), "该角度未得到可见几何")
    # Local shading inside holes and under overhangs from visible depth only.
    d = z[::2,::2]
    nx, ny, nz = n[::2,::2].transpose(2,0,1)
    occ = np.zeros_like(d)
    for i in range(32):
        r = 45**(i/31)
        x, y = round(math.cos(i*2.4)*r), round(math.sin(i*2.4)*r)
        dz = np.roll(d, (-y,-x), axis=(0,1))-d
        length = np.sqrt(dz*dz+4*(x*x+y*y))
        occ += np.maximum((2*x*nx-2*y*ny+dz*nz)/length-.04, 0)*np.maximum(1-length/260, 0)
    shadows = Image.fromarray(np.clip(occ*33,0,230).astype("uint8")).filter(ImageFilter.GaussianBlur(.85))
    ao = np.asarray(shadows.resize((WIDTH,HEIGHT), Image.Resampling.BILINEAR))[mask]/255
    nx, ny, nz = n[mask].T
    rx, ry, rz = 2*nx*nz, 2*ny*nz, 2*nz*nz-1
    light = 118+46*np.maximum(0,-.52*nx+.72*ny+.47*nz)+22*ny-12*rz
    light += 38*np.exp(-((rx+.37*rz+.23*ry)/.23)**2) + 32*np.exp(-((rx-.64*rz-.25*ry)/.22)**2)
    light += 16*np.tanh((ry+.05*rx+.07)*7) + 23*(1-np.clip(nz,0,1))**3
    edge = np.zeros_like(z)
    for shift in ((0,1),(0,-1),(1,0),(-1,0)):
        gap = (z-np.roll(z, shift, axis=(0,1))-3)/6
        jump = (.92-(n*np.roll(n, shift, axis=(0,1))).sum(axis=2))*1.5
        edge = np.maximum(edge, np.maximum(gap, jump))
    light *= (1-.4*np.minimum(1,edge[mask]))*(1-.72*ao)
    rgb = np.full((*mask.shape,3), 255, np.uint8)
    rgb[mask] = np.clip(light[:,None]*[.84,.98,1.10]+[-12,2,13], 7, 250).astype(np.uint8)
    return Image.fromarray(rgb).resize((960,768), Image.Resampling.LANCZOS)


def render(raw, azimuth, elevation, info=None):
    z, n = _raster(*_mesh(raw, info), azimuth, elevation)
    buf = BytesIO()
    _shade(z,n).save(buf, "PNG")
    return buf.getvalue()
