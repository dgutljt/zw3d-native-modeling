"""Local rigid joint hypotheses from measured planes and cylindrical bands (mm).

propose(a, b) maps b to a. No dependence on world placement, filenames or CAD.
An axial seat determines insertion depth and direction but may leave roll free.
Scores order hypotheses only. A surface centroid does not prove face contact.
"""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass

import numpy as np


@dataclass(eq=False)
class _Port:
    c: object                 # first bore or protruding cylindrical band
    track: list
    side: int                 # outward face normal, relative to canonical axis
    z: float                  # contact plane station along that axis
    area: float               # zero if inferred from a step or band end
    collar: float             # diameter immediately behind a protrusion

    def __post_init__(self):
        self.n = self.side * self.c.u
        self.p = self.c.foot + self.z*self.c.u


def _ports(g):
    """Attach a bore mouth or projecting boss to a plane, including recesses.

    The outward direction at the root of a boss is opposite the normal at
    the same end of a free cylinder. Do not turn free ends into shoulders.
    """
    planes = defaultdict(list)
    for normal, center, area in g.planes:
        planes[tuple(np.round(normal, 4))].append((center, float(area)))
    for key, raw in g.tracks.items():
        track = raw[:20]
        for c in track:
            if not c.full or c.length < .04:
                continue
            for side in (1, -1):
                end = c.hi if (side == 1) == c.inner else c.lo
                tol = min(.8, max(.05, .08*c.d))
                # A shoulder runs away from the projecting band, behind its root.
                collar = 0.
                if not c.inner:
                    collar = max((t.d for t in track if not t.inner and t.full
                                  and t.d > c.d+.05 and
                                  -.02 <= side*(end-(t.hi if side == 1 else t.lo)) <= tol),
                                 default=0.)
                face = planes.get(tuple(side*x for x in key[:3]), ())
                best, area, z = tol+.0001, 0., end
                for center, size in face:
                    station = float(center @ c.u)
                    gap = (station-end)*side*(1 if c.inner else -1)
                    if -.015 <= gap <= tol and abs(gap) < best:
                        best, area, z = abs(gap), size, station
                if not c.inner and not collar and area < .08*c.d**2:
                    continue
                yield _Port(c, track, side, z, area, collar)


class _Index:
    """Built once per immutable part. Pair work starts with sparse lookups."""
    def __init__(self, g):
        self.pins, self.bores = [], []
        faces = defaultdict(dict)
        for p in _ports(g):
            (self.bores if p.c.inner else self.pins).append(p)
            # Parallel lands may be staggered. Preserve each measured height,
            # but never count two steps of one hole as independent axes.
            faces[p.c.key[:3], p.side].setdefault((p.c.key, round(p.z, 4)), p)
        self.bores.sort(key=lambda p: p.c.d)
        self.diameters = [p.c.d for p in self.bores]
        self.edges = defaultdict(list)
        self.faces = []
        for row in sorted(faces.values(), key=len, reverse=True)[:16]:
            if len(row) < 2:
                continue
            ports = sorted(row.values(), key=lambda p:
                           (not bool(p.area or p.collar), p.c.inner, -p.c.d))[:48]
            xyz = np.array([p.p for p in ports])
            i, j = np.triu_indices(len(ports), 1)
            feet = np.array([p.c.foot for p in ports])
            distances = np.linalg.norm(feet[i]-feet[j], axis=1)
            k = len(self.faces)
            self.faces.append((ports, xyz, len({p.c.key for p in ports})))
            for u, v, d in zip(i, j, distances):
                if d > .1:
                    height = abs(ports[u].z-ports[v].z)
                    self.edges[round(float(d)*100), round(height*100)].append((k, u, v))


def _index(g):
    if not hasattr(g, "_joint_index"):
        g._joint_index = _Index(g)
    return g._joint_index


def _frame(n, direction):
    if direction is None:
        direction = np.eye(3)[np.argmin(abs(n))]
    x = direction - n*float(n @ direction)
    x /= np.linalg.norm(x)
    return np.column_stack((x, np.cross(n, x), n))


def _seat(a, b, x=None, y=None):
    r = _frame(a.n, x) @ _frame(-b.n, y).T
    m = np.eye(4)
    m[:3, :3] = r
    m[:3, 3] = a.p - r @ b.p
    return m


def _compatible(a, b):
    if a.c.inner == b.c.inner:
        return a.c.inner and abs(a.c.d-b.c.d) <= max(.2, .30*min(a.c.d, b.c.d))
    hole, pin = (a, b) if a.c.inner else (b, a)
    return -max(.04, .001*pin.c.d) <= hole.c.d-pin.c.d <= max(.15, .18*pin.c.d)


def _engagement(hole, pin):
    """Compare bands at the proposed stop, positive depth into the support.

    Disjoint coaxial layers can all support the same shank. A smaller bore
    farther down, or a head too large for the recess, vetoes this station.
    """
    intervals, recessed = [], False
    for h in hole.track:
        if not h.inner or not h.full:
            continue
        z = (hole.z-h.z)*hole.side
        lo, hi = z-h.length*.5, z+h.length*.5
        for p in pin.track:
            if p.inner or not p.full:
                continue
            q = (p.z-pin.z)*pin.side
            left, right = max(lo, q-p.length*.5), min(hi, q+p.length*.5)
            if right-left <= .02:
                continue
            if p.d-h.d > max(.04, .001*h.d):
                return None
            if p is pin.c and h.d-p.d <= max(.15, .18*p.d):
                intervals.append((left, right))
            elif hi <= .02 and p.d > hole.c.d+.05:
                recessed = True
    if not intervals:
        return None
    # Several concentric solids may describe the same occupied length.
    layers, depth, end = 0, 0., -float("inf")
    for left, right in sorted(intervals):
        if left >= end-.01:
            layers += 1
        depth += max(0., right-max(left, end))
        end = max(end, right)
    return layers, min(1., depth/pin.c.length), recessed


def _support(pa, pb, x, y, m):
    """Verify non-seed contacts and reject conflicting protrusions at a seat."""
    delta = y @ m[:3, :3].T + m[:3, 3]
    dist = np.sum((delta[:, None, :] - x)**2, axis=2)
    used_a, used_b = set(), set()
    pins = exact = planes = 0
    for s, t in zip(*np.nonzero(dist < .015**2)):
        p, q = pa[t], pb[s]
        if not _compatible(p, q):
            if not (p.c.inner and q.c.inner):
                return None
            continue
        if p.c.key in used_a or q.c.key in used_b:
            continue
        if p.c.inner != q.c.inner:
            h, spigot = (p, q) if p.c.inner else (q, p)
            if _engagement(h, spigot) is None:
                return None
            pins += 1
        exact += abs(p.c.d-q.c.d) < .04
        planes += bool(p.area) + bool(q.area)
        used_a.add(p.c.key)
        used_b.add(q.c.key)
    count = len(used_a)
    if count < 2 or (not pins and planes < 2*count):
        return None
    return count, pins, exact, planes/count


def _groups(a, b):
    """One chord fixes roll. Confirm *independent* axes on opposing faces."""
    common = a.edges.keys() & b.edges.keys()
    rare = sorted(common, key=lambda d: (len(a.edges[d])*len(b.edges[d]), -d[0], -d[1]))
    seen = set()
    budget = 768
    for d in rare[:16]:
        for ia, i, j in a.edges[d][:16]:
            pa, x, na = a.faces[ia]
            for ib, u, v in b.edges[d][:16]:
                pb, y, nb = b.faces[ib]
                for k, l in ((u, v), (v, u)):
                    budget -= 1
                    if budget < 0 or len(seen) >= 48:
                        return
                    if not (_compatible(pa[i], pb[k]) and _compatible(pa[j], pb[l])):
                        continue
                    step = (pa[i].z-pa[j].z)*pa[i].side + (pb[k].z-pb[l].z)*pb[k].side
                    if abs(step) > .015:
                        continue
                    if not (pa[i].area or pa[i].collar or pb[k].area or pb[k].collar
                            or pa[j].area or pa[j].collar or pb[l].area or pb[l].collar):
                        continue
                    m = _seat(pa[i], pb[k], x[j]-x[i], y[l]-y[k])
                    key = (ia, ib, tuple(m[:3].round(5).flat))
                    if key in seen:
                        continue
                    seen.add(key)
                    support = _support(pa, pb, x, y, m)
                    if not support:
                        continue
                    count, pins, exact, planes = support
                    coverage = count/min(na, nb)
                    score = 47 + planes*3 + min(9, count)*6 + min(3, exact) + 6*coverage
                    if pins:
                        yield min(120., score+15+min(2, pins)*3), "joint_register", m
                    else:
                        yield float(score), "joint_group", m


def _transverse(g, p):
    """Use a measured transverse direction to resolve otherwise free roll."""
    if g.sym == "axial":
        return None
    normal = g.roll(p.n)
    if normal is not None:
        return normal
    for c in g.heads[:12]:
        if abs(c.u @ p.n) < 1.e-5:
            return c.u
    off = g.com-p.p
    if np.linalg.norm(off-p.n*(p.n @ off)) > .02:
        return off
    return None


def _shoulders(a, b, support, shaft, reverse):
    """Both insertion directions come from measured mouths and shoulders."""
    if not support.bores or not shaft.pins:
        return
    ds = support.diameters
    budget = 128
    for p in shaft.pins:
        d = p.c.d
        lo = bisect_left(ds, d-max(.04, .001*d))
        hi = bisect_right(ds, d+max(.15, .18*d))
        for h in support.bores[lo:hi]:
            if p.collar and p.collar <= h.c.d+.04:
                continue
            if not p.collar and not h.area:
                continue
            budget -= 1
            if budget < 0:
                return
            fit = _engagement(h, p)
            if fit is None:
                continue
            layers, fraction, recess = fit
            gap = abs(h.c.d-d)
            score = (44 + 4*bool(h.area) + 3*bool(p.area) + 6*bool(p.collar)
                     + (9 if gap < max(.03, .0005*d) else 3-25*gap/d)
                     + min(2, layers-1)*3 + 4*fraction + 4*recess)
            stack = recess or layers > 1 or (p.collar and p.c.length >= 1.5*d and gap > .04)
            reason = "joint_stack" if stack else "joint_shoulder"
            left, right = (p, h) if reverse else (h, p)
            x, y = _transverse(a, left), _transverse(b, right)
            if x is None or y is None:
                yield min(74., score), reason, _seat(left, right)
            else:
                for tangent in (y, -y):
                    yield min(74., score), reason, _seat(left, right, x, tangent)


def propose(a, b):
    """Return a bounded, descending list of (score, reason, b-to-a transform)."""
    if not a.c or not b.c:
        return []
    ia, ib = _index(a), _index(b)
    candidates = list(_groups(ia, ib))
    candidates.extend(_shoulders(a, b, ia, ib, False))
    candidates.extend(_shoulders(a, b, ib, ia, True))
    candidates.sort(key=lambda hit: -hit[0])
    result, seen = [], set()
    for hit in candidates:
        key = tuple(hit[2][:3].round(5).flat)
        if key not in seen:
            seen.add(key)
            result.append(hit)
            if len(result) >= 64:
                break
    return result
