"""Bind an explicitly requested convex envelope to independent bore centres.

Only the initial ordering needs a geometric search. The saved design contains
ordinary formula bindings for lines and three-point arcs, including the guards
that keep every requested circular support on the outside after an edit.
"""
from math import sqrt
import re

from assembly import require


_ITEM = re.compile(r"(?:通)?孔([1-9][0-9]?)(?:外?[Rr]|外半径)([0-9]{1,5}(?:\.[0-9]{1,3})?)(?:毫米|[Mm]{2})?")
_EPS = 1.e-6


def _anchors(part, text):
    words = text.removeprefix("外").removeprefix("包络").removeprefix(":")
    if words.startswith("(") and words.endswith(")"):
        words = words[1:-1]
    items = re.split("[,、]",words)
    require(2<=len(items)<=8, "包络请指定 2 至 8 个独立孔及外半径，如 包络孔1R16、孔2R20")
    holes = [op for op in part.ops if op["kind"]=="plane_holes"]
    centers,radii = {},{}
    for item in items:
        m = _ITEM.fullmatch(item)
        require(m, "每个支点须指定孔号和同心外半径，如 包络孔1R16、孔2R20")
        i,r = int(m[1]),float(m[2])
        require(i not in centers,f"包络重复指定孔{i}")
        require(i<=len(holes),f"包络引用的孔{i}不存在，请在轮廓后给出对应通孔")
        op = holes[i-1]
        require(len(op["centers"])==1 and op["d"]==f"=bore{i}",
                f"孔{i}不是独立孔，请把参与包络的孔单独列出")
        require(r>part.params[f"bore{i}"]/2+_EPS, f"孔{i}外半径须大于孔半径")
        centers[i] = complex(*op["centers"][0])
        radii[i] = r
    return centers,radii


def _order(centers, radii):
    """Find directed supporting tangents. Never drop a hidden or collinear disk."""
    links = {}
    for i in sorted(centers):
        a = centers[i]
        for j in sorted(centers):
            b = centers[j]
            if i==j:
                continue
            v = b-a
            d,dr = abs(v),radii[i]-radii[j]
            require(d>abs(dr)+_EPS, f"孔{i}和孔{j}同心或一侧外圆被包含，无法形成外公切线")
            # Normal points to the right of a counterclockwise traversal.
            normal = v*complex(dr,-sqrt(d*d-dr*dr))/(d*d)
            gaps = {k:radii[i]-radii[k]-(normal.conjugate()*(p-a)).real
                    for k,p in centers.items() if k not in (i,j)}
            if any(d < -_EPS for d in gaps.values()):
                continue
            for k,d in gaps.items():
                require(d>_EPS, f"孔{i}、孔{j}和孔{k}的外圆共切一条直线，请调整位置或半径")
            require(i not in links, f"孔{i}需要多段外圆弧，请改用逐边轮廓")
            links[i] = j
    for i in sorted(centers):
        require(i in links and i in links.values(), f"孔{i}未形成独立外缘，检查包络支点是否内藏或共切")
    first = min(centers)
    order = [first]
    while links[order[-1]] not in order:
        order.append(links[order[-1]])
    require(len(order)==len(centers) and links[order[-1]]==first,
            "支点未形成单个凸外形，请改用逐边轮廓")
    return order


def bind(part, text):
    centers,radii = _anchors(part,text)
    ids = _order(centers,radii)
    sides = list(zip(ids,ids[1:]+ids[:1]))
    formulas,checks = part.formulas,part.checks
    for i in ids:
        part.bind(f"hullR{i}",f"孔{i}外半径",radii[i])
        part.labels[f"通孔{i}外半径"] = f"hullR{i}"
        checks[f"孔{i}外半径须大于孔半径"] = f"hullR{i}>bore{i}/2+1e-6"

    # profile_edit88.finish supplies bore{i}U/V. Derive the same outward
    # normal whenever a centre or radius changes, rather than freezing points.
    for i,j in sides:
        x,y,r,d,h,u,v = [f"{name}{i}" for name in ("dx","dy","dr","d2_","ht","nx","ny")]
        formulas[x] = f"bore{j}U-bore{i}U"
        formulas[y] = f"bore{j}V-bore{i}V"
        formulas[r] = f"hullR{i}-hullR{j}"
        # Formula evaluation precedes checks. Bound undefined denominators
        # only until a degenerate pair is rejected by the checks below.
        formulas[d] = f"max({x}**2+{y}**2,1e-12)"
        formulas[h] = f"sqrt(max({d}-{r}**2,0))"
        formulas[u] = f"({r}*{x}+{h}*{y})/{d}"
        formulas[v] = f"({r}*{y}-{h}*{x})/{d}"
        checks[f"孔{i}和孔{j}必须保留外公切线"] = f"hypot({x},{y})>abs({r})+1e-6"
        for k in ids:
            if k not in (i,j):
                checks[f"孔{k}破坏孔{i}和孔{j}的外公切线，请调整位置或重建包络"] = (
                    f"(bore{k}U-bore{i}U)*{u}+(bore{k}V-bore{i}V)*{v}+hullR{k}<hullR{i}-1e-6")

    path = []
    for i,j in sides:
        # The clockwise perpendicular to the normal difference bisects the
        # exposed CCW arc. This also works for semicircles and major arcs.
        delta = f"dn{j}"
        formulas[delta] = f"max(hypot(nx{j}-nx{i},ny{j}-ny{i}),1e-12)"
        checks[f"孔{j}的外圆弧过短"] = f"{delta}>1e-7"
        path.append([f"=bore{i}U+hullR{i}*nx{i}",f"=bore{i}V+hullR{i}*ny{i}"])
        path.append([f"=bore{j}U+hullR{j}*nx{i}",f"=bore{j}V+hullR{j}*ny{i}",
                     f"=bore{j}U+hullR{j}*(ny{j}-ny{i})/{delta}",
                     f"=bore{j}V-hullR{j}*(nx{j}-nx{i})/{delta}"])
    part.ops[0]["points"] = path
