"""Prepare per-definition geometry and flat occurrences for STEP fitting (mm)."""
from io import BytesIO
import math
from pathlib import Path
import random

import assemble
from assembly import require
import blind_features
import exchange
import step_frames


def read(path):
    try:
        from OCP.STEPControl import STEPControl_Reader
        from OCP.IFSelect import IFSelect_RetDone
    except ImportError as e:
        raise ValueError("自动装配需可导入 OCP 的 Python 环境") from e
    r = STEPControl_Reader()
    require(r.ReadStream("part.stp", BytesIO(Path(path).read_bytes())) == IFSelect_RetDone,
            "不能读取独立 STEP 几何")
    require(r.TransferRoots() > 0, "独立几何转换失败")
    shape = r.OneShape()
    require(not shape.IsNull(), "空几何")
    return shape


def transform(shape, matrix):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf
    t = gp_Trsf()
    t.SetValues(*matrix)
    return BRepBuilderAPI_Transform(shape, t, True).Shape()


def random_frame(rng, center, distance):
    """Independent uniform orientation and a new origin near the part."""
    q = [rng.gauss(0, 1) for _ in range(4)]
    w,x,y,z = (u/math.hypot(*q) for u in q)
    rows = [(1-2*(y*y+z*z), 2*(x*y-w*z), 2*(x*z+w*y)),
            (2*(x*y+w*z), 1-2*(x*x+z*z), 2*(y*z-w*x)),
            (2*(x*z-w*y), 2*(y*z+w*x), 1-2*(x*x+y*y))]
    return [u for row in rows for u in (*row, rng.uniform(-distance,distance)-step_frames.dot(row,center))]


def features(shape, nsolid):
    f = blind_features.extract(shape)
    require(f['nsolid'] == nsolid, "独立 STEP 实体数与定义不一致")
    return f


def flatten(info):
    def walk(node, frame, group):
        for c in info['assemblies'][node]:
            f = c['file']
            pose = assemble._compose(frame, c['matrix'])
            if f in info['assemblies']:
                yield from walk(f, pose, group or f)
            else:
                yield f, pose, group or info['root']
    return list(walk(info['root'], assemble._placement({}), None))


def scene(source, data, mode):
    """Daily-use adapter. No tree or input filenames in the solver payload."""
    require(mode in ('partial','named','anonymous'), "未知装配模式")
    rng = random.Random(79)
    parts, links, aliases = {}, {}, {}
    defs = list(data['parts'])
    rng.shuffle(defs)
    for j, p in enumerate(defs):
        key = f"P{j+1:04d}"
        shape = read(source/p['file'])
        f = features(shape,p['nsolid'])
        g = assemble._placement({})
        if mode == 'anonymous':
            g = random_frame(rng,f['com'],max(f['size'])/3)
            f = features(transform(shape,g),p['nsolid'])
        dest = Path(p['file']).stem+'.Z3PRT'
        aliases[dest] = key
        links[key] = dict(file=dest,frame=g)
        parts[key] = dict(name='' if mode=='anonymous' else p['name'],features=f)
    rows = flatten(assemble.plan(exchange.tree_spec(data)))
    rng.shuffle(rows)
    instances = []
    stride = max(math.hypot(*p['features']['size']) for p in parts.values())*1.1
    width = math.ceil(math.sqrt(len(rows)))
    for j, (name, pose, _) in enumerate(rows):
        key = aliases[name]
        if mode != 'partial':
            com = parts[key]['features']['com']
            pose = assemble._placement({'xyz_mm':[x-c for x,c in zip(
                [stride*(j%width),stride*(j//width),0],com)]})
        instances.append(dict(id=f"I{j+1:05d}",part=key,matrix=pose))
    return dict(mode=mode,parts=parts,instances=instances),links
