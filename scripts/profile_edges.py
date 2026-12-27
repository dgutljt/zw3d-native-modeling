"""Measure circular edges in single-body STEP exports written by the ZW3D 2026 exporter."""
import math
import re
from features import need


def circles(path):
    data=re.sub(r"\s+","",path.read_text("latin1"))
    need(data.count("MANIFOLD_SOLID_BREP(")==1,"Expected a single solid in STEP")
    points={i:tuple(map(float,s.split(","))) for i,s in
            re.findall(r"#(\d+)=CARTESIAN_POINT\('[^']*',\(([^()]*)\)\);",data)}
    axes=dict(re.findall(r"#(\d+)=AXIS2_PLACEMENT_3D\('[^']*',#(\d+),",data))
    active=set(re.findall(r"EDGE_CURVE\('[^']*',#\d+,#\d+,#(\d+),\.[TF]\.\);",data))
    return [(*points[axes[a]],float(r)) for i,a,r in
            re.findall(r"#(\d+)=CIRCLE\('[^']*',#(\d+),([^()]*)\);",data) if i in active]


def verify(path,expected):
    measured=circles(path)
    need(expected and measured,"Missing circular STEP edges")
    error=max(min(math.dist(p,q) for q in measured) for p in expected)
    need(error<.001,"STEP edge centre, plane or radius does not match: max %.6f mm"%error)
    return dict(circles_checked=len(expected),max_circle_error_mm=error)
