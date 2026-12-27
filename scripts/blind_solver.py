"""Deterministic geometry-only assembly hypotheses, in mm.

Input is a blind case, not a STEP tree. There is deliberately no file, CAD,
reference assembly or scoring dependency here. Matrices map part to world.
A placed hypothesis is not a certificate of fit or absence of interference.
"""
from collections import Counter, defaultdict
import heapq
import math
import re

import numpy as np


def _pose(r=None, t=None):
    m = np.eye(4)
    if r is not None:
        m[:3, :3] = r
    if t is not None:
        m[:3, 3] = t
    return m


def _read(raw):
    m = _pose()
    m[:3] = np.asarray(raw, dtype=float).reshape(3, 4)
    r = m[:3, :3]
    if (not np.isfinite(m).all() or np.linalg.det(r) < 0 or
            not np.allclose(r.T @ r, np.eye(3), atol=1.e-5)):
        raise ValueError("Expected a rigid right-handed placement")
    return m


def _inv(m):
    r = m[:3, :3].T
    return _pose(r, -(r @ m[:3, 3]))


def _at(m, p):
    return np.asarray(p) @ m[:3, :3].T + m[:3, 3]


def _unit(x):
    x = np.asarray(x, dtype=float)
    return x / np.linalg.norm(x)


def _basis(z, x=None):
    if x is None or abs(z @ x) > .999999 * np.linalg.norm(x):
        x = np.eye(3)[np.argmin(abs(z))]
    x = _unit(x - z * (x @ z))
    return np.column_stack((x, np.cross(z, x), z))


def _spin(z, theta):
    x, y, w = z
    k = np.array([[0., -w, y], [w, 0., -x], [-y, x, 0.]])
    return np.eye(3) + math.sin(theta)*k + (1.-math.cos(theta))*(k @ k)


class _Cylinder:
    def __init__(self, f):
        self.p = np.asarray(f["center"], dtype=float)
        self.u = _unit(f["axis"])
        if self.u[np.argmax(abs(self.u) > 1.e-7)] < 0:
            self.u = -self.u
        self.d = float(f["d"])
        self.inner = f["side"] == "inner"
        self.length = float(f["length"])
        self.full = f.get("full", True)
        self.z = float(self.u @ self.p)
        self.lo, self.hi = self.z-self.length/2, self.z+self.length/2
        self.foot = self.p - self.z*self.u
        self.key = tuple(np.round(np.r_[self.u, self.foot], 4))


class _Part:
    def __init__(self, item, named):
        f = item["features"]
        self.center = np.asarray(f["center"], dtype=float)
        self.com = np.asarray(f["com"] if f.get("com") is not None else self.center,
                              dtype=float)
        if "size" in f:
            self.half = np.asarray(f["size"], dtype=float)/2
        else:
            bb = np.array(f["bbox"])
            self.half = (bb[3:] - bb[:3])/2
        self.radius = float(np.linalg.norm(self.half))
        self.volume = float(f.get("volume") or np.prod(2*self.half))
        self.sym = (f.get("symmetry") or {}).get("kind", "none")
        self.c = [_Cylinder(c) for c in f.get("cylinders", [])
                  if c["length"] > .001 and c["d"] > .001]
        self.c.sort(key=lambda c: c.length*c.d, reverse=True)
        self.tracks = defaultdict(list)
        self.groups = defaultdict(list)
        for c in self.c:
            self.tracks[c.key].append(c)
            if c.inner:
                self.groups[c.key[:3]].append(c)
        self.heads = [v[0] for v in self.tracks.values()]
        planes = sorted(f.get("planes", []), key=lambda x: -x["area"])
        self.planes = [(_unit(p["normal"]), np.array(p["center"]), p["area"])
                       for p in planes]
        directions = [c.u for c in self.heads[:4]] + [n for n, _, _ in self.planes[:6]]
        self.axes = np.array(directions).reshape(-1, 3)
        self.dims = np.array([c.d for c in self.c])
        self.inner = np.array([c.inner for c in self.c], dtype=bool)
        name = (item.get("name") or "").lower() if named else ""
        self.body = bool(re.search(r"箱体|壳体|底座|基座|机座|housing|casing|\bbase\b", name))
        self.fastener = bool(re.search(r"螺[栓钉柱]|bolt|screw|dowel", name))
        self.central = {k for k, v in self.tracks.items()
                        if np.linalg.norm(np.cross(self.com-v[0].p, v[0].u))
                        < max(.05, .08*v[0].d)}

    def roll(self, axis):
        return next((n for n, _, _ in self.planes if abs(axis @ n) < 1.e-5), None)

    def priority(self, count):
        return ((self.volume + .01*self.radius**3) * (1 + .05*min(len(self.heads), 40))
                * (2 if self.body else 1) / math.sqrt(count))


class _Placed:
    def __init__(self, part, g, m):
        self.part = part
        self.g = g
        self.m = m
        self.com = _at(m, g.com)
        self.center = _at(m, g.center)
        self.half = abs(m[:3, :3]) @ g.half
        self.axes = g.axes @ m[:3, :3].T

    def near(self, other, gap=.3):
        return max(abs(self.center-other.center) - (self.half+other.half)) <= gap


def _stationary(items):
    """A compact majority with shared surface directions survives partial scatter."""
    if len(items) == 1:
        return {0}
    centers = np.array([p.center for p in items])
    half = np.array([p.half for p in items])
    near = np.zeros((len(items), len(items)), dtype=bool)
    aligned = np.zeros(len(items), dtype=int)
    for i, p in enumerate(items):
        gap = np.max(abs(centers-p.center)-half-p.half, axis=1)
        near[i] = gap <= max(.5, .04*p.g.radius)
        near[i, i] = False
        for j in np.flatnonzero(near[i]):
            q = items[j]
            if (p.g.sym == "sphere" or
                    np.any(abs(p.axes @ q.axes.T) > 1.-1.e-7) or
                    not len(p.axes) and np.any(abs(p.m[:3,:3].T @ q.m[:3,:3]) > 1.-1.e-7)):
                aligned[i] += 1
    # Retain the largest connected group. Only use surface directions to
    # filter skew outliers if most neighbours support this inference.
    unseen = set(range(len(items)))
    components = []
    while unseen:
        start = min(unseen)
        group, todo = {start}, [start]
        unseen.remove(start)
        while todo:
            i = todo.pop()
            for j in np.flatnonzero(near[i] | near[:, i]):
                if j in unseen:
                    unseen.remove(j)
                    todo.append(int(j))
                    group.add(int(j))
        components.append(group)
    core = max(components, key=lambda c: (len(c), sum(aligned[i] for i in c),
                                         sum(items[i].g.volume for i in c)))
    if len(core) <= len(items)/2:
        return set(range(len(items)))
    if sum(aligned[i] > 0 for i in core) >= .7*len(core):
        core = {i for i in core if aligned[i] or not len(items[i].axes)}
    return core


def _array(points, total):
    """Infer only internal gaps of one line or a complete equally spaced circle."""
    if len(points) < 3 or total <= len(points):
        return
    p = np.array([q.com for q in points])
    center = p.mean(axis=0)
    x = p-center
    _, s, axes = np.linalg.svd(x, full_matrices=False)
    if s[0] < .01 or s[2] > .01:
        return
    if s[1] < .01:
        z = x @ axes[0]
        ds = np.diff(np.sort(z))
        pitch = min(ds)
        if pitch < .01 or abs(np.ptp(z)/pitch+1-total) > 1.e-4:
            return
        steps = (z-min(z))/pitch
        if max(abs(steps-np.rint(steps))) > 1.e-4:
            return
        for k in sorted(set(range(total))-set(np.rint(steps).astype(int))):
            yield _pose(t=(k-steps[0])*pitch*axes[0]) @ points[0].m
        return
    xy = x @ axes[:2].T
    a, b, _ = np.linalg.lstsq(np.column_stack((2*xy, np.ones(len(xy)))),
                               np.sum(xy**2, axis=1), rcond=None)[0]
    origin = center + a*axes[0] + b*axes[1]
    if np.ptp(np.linalg.norm(p-origin, axis=1)) > .01:
        return
    angle = np.arctan2(xy[:, 1]-b, xy[:, 0]-a)
    steps = (angle-angle[0]) * total / (2*math.pi)
    if max(abs(steps-np.rint(steps))) > 1.e-4:
        return
    taken = set(np.rint(steps).astype(int) % total)
    if len(taken) != len(points):
        return
    z = np.cross(axes[0], axes[1])
    # Repeated instances may share a global orientation or rotate with the array.
    r0 = points[0].m[:3, :3]
    turns = sum(np.linalg.norm(q.m[:3,:3]-_spin(z, t-angle[0]) @ r0) <
                np.linalg.norm(q.m[:3,:3]-r0) for q, t in zip(points, angle))
    for k in sorted(set(range(total))-taken):
        r = _spin(z, k*2*math.pi/total)
        if turns >= len(points)/2:
            yield _pose(r, origin-r @ origin) @ points[0].m
        else:
            yield _pose(t=(r-np.eye(3)) @ (p[0]-origin)) @ points[0].m


def _bands(track, sign=1, shift=0.):
    for c in track:
        h = sign*c.z + shift
        yield h-c.length*.5, h+c.length*.5, c


def _mate(a, b, s, dz):
    """Score axial engagement and positive stops. Reject crossed shoulders."""
    count, stop, best = 0, 0, 0.
    for lo, hi, ca in _bands(a):
        for x, y, cb in _bands(b, s, dz):
            overlap = min(hi, y)-max(lo, x)
            if ca.inner == cb.inner:
                continue
            d = ca.d-cb.d if ca.inner else cb.d-ca.d
            width = min(ca.d, cb.d)
            if overlap > .01:
                if d < -max(.04, width*.001) and ca.full and cb.full:
                    # Two nested rings can touch in the other radial order.
                    if (not any(t.inner != ca.inner and (t.d-cb.d)*(1 if ca.inner else -1) <= .04
                                and t.lo <= lo+.01 and t.hi >= hi-.01 for t in a)
                            and not any(t.inner != cb.inner and (t.d-ca.d)*(1 if cb.inner else -1) <= .04
                                        and t.lo <= cb.lo+.01 and t.hi >= cb.hi-.01 for t in b)):
                        return -1., False
                if abs(d) <= max(.15, width*.15):
                    frac = overlap/min(ca.length, cb.length)
                    exact = abs(d) <= max(.03, .0005*width)
                    count += 1
                    value = 18*frac + (16 if exact else 9-24*abs(d)/width)
                    if abs(ca.length-cb.length) < .03 and frac > .999:
                        value += 7
                    if ca.full and cb.full:
                        value += 3
                    best = max(best, value)
            elif abs(overlap) <= .01 and d < -.05:
                stop += 1
    return (best + min(2, stop)*11 + min(3, count-1)*5 if best else -1.), bool(stop)


def _profile(track, primary):
    """Bound work on dense multi-solid definitions without discarding the seed."""
    if len(track) <= 16:
        return track
    return [primary] + sorted((c for c in track if c is not primary),
        key=lambda c: (max(c.lo-primary.hi, primary.lo-c.hi, 0.), -c.length))[:15]


def _single(a, b):
    """Match concentric profiles once, including both insertion directions."""
    if not len(a.c) or not len(b.c):
        return
    dif = (a.dims[:, None]-b.dims)*np.where(a.inner[:, None], 1, -1)
    width = np.minimum(a.dims[:, None], b.dims)
    ok = ((a.inner[:, None] != b.inner) & (dif >= -np.maximum(.04, .001*width))
          & (dif <= np.maximum(.15, .15*width)))
    ai, bi = np.nonzero(ok)
    order = np.argsort(dif[ai, bi]/width[ai, bi] - .001*np.log1p(width[ai, bi]), kind="stable")
    seen = set()
    for k in order:
        x, y = a.c[ai[k]], b.c[bi[k]]
        if (x.key, y.key) in seen:
            continue
        seen.add((x.key, y.key))
        if len(seen) > 256:
            break
        at = _profile(a.tracks[x.key], x)
        bt = _profile(b.tracks[y.key], y)
        central = (x.key in a.central if not x.inner else y.key in b.central)
        if not central and len(at) == len(bt) == 1 and not (x.full and y.full):
            continue
        va, vb = a.roll(x.u), b.roll(y.u)
        if va is None or vb is None or x.u @ y.u > .999999:
            va = vb = None
        for sign in (1, -1):
            r = _basis(x.u, va) @ _basis(sign*y.u, vb).T
            shifts = {}
            for dz in (x.z-sign*y.z+(y.length-x.length)/2,
                       x.z-sign*y.z+(x.length-y.length)/2, x.z-sign*y.z):
                shifts.setdefault(round(dz, 5), dz)
            for lo, hi, ca in _bands(at):
                for start, end, cb in _bands(bt, sign):
                    if ca.inner == cb.inner or abs(ca.d-cb.d) > .16*min(ca.d, cb.d)+.15:
                        continue
                    for dz in (lo-start, hi-end, (lo+hi-start-end)/2):
                        shifts.setdefault(round(dz, 5), dz)
            options = sorted(((_mate(at, bt, sign, d), d) for d in list(shifts.values())[:24]),
                             key=lambda v: -v[0][0])
            for (score, stop), dz in options[:3]:
                if score < 18:
                    continue
                score += (4 if central else -5) + min(4., math.log1p(min(x.d, y.d)))
                t = x.foot-r @ y.foot+x.u*dz
                # A protruding shank has a physical stop when its head meets
                # the outside of the support. Prefer such contacts over a
                # centered envelope with no axial datum.
                if a.fastener or b.fastener:
                    score += 1
                yield score, "axis_stop" if stop else "axis_fit", _pose(r, t)


def _edges(group):
    # A counterbore and its pilot are one location, not two independent matches.
    group = list({c.key: c for c in reversed(group)}.values())[:64]
    if len(group) < 2:
        return [], {}
    uv = np.array([c.foot for c in group])
    i, j = np.triu_indices(len(group), 1)
    distances = np.linalg.norm(uv[i]-uv[j], axis=1)
    edges = defaultdict(list)
    for x, y, length in zip(i, j, distances):
        if length > .1:
            edges[round(length, 3)].append((group[x], group[y]))
    return group, edges


def _compatible(x, y):
    return abs(x.d-y.d) <= max(.2, .3*min(x.d, y.d))


def _register(a, b, ga, gb, edges):
    seen = set()
    # Use rare chord lengths first. Confirm on other independent holes.
    ap = np.array([x.foot for x in ga])
    bp = np.array([x.foot for x in gb])
    for x, u, y, v in edges:
        if not (_compatible(x, y) and _compatible(u, v)):
            continue
        for s in (1, -1):
            r = _basis(x.u, u.foot-x.foot) @ _basis(s*y.u, v.foot-y.foot).T
            t = x.foot-r @ y.foot
            key = tuple(np.round(np.r_[r.ravel(), t], 5))
            if key in seen:
                continue
            seen.add(key)
            if len(seen) > 48:
                return
            d2 = np.sum((bp[:, None, :] @ r.T + t - ap)**2, axis=2)
            shifts = Counter()
            for j, i in zip(*np.nonzero(d2 < 1.e-4)):
                ca, cb = ga[i], gb[j]
                if not _compatible(ca, cb):
                    continue
                for side in (-1, 1):
                    za = ca.z + side*.5*ca.length
                    zb = s*cb.z - side*.5*cb.length
                    shifts[(round(za-zb, 6), side)] += 1
                if not (ca.full or cb.full):
                    shifts[(round(ca.z-s*cb.z, 6), 0)] += 1
            for (dz, side), n in shifts.most_common(5):
                if n < 2:
                    break
                move = t+dz*x.u
                ca = a.com @ x.u
                cb = (r @ b.com + move) @ x.u
                if (cb-ca)*side < -.05:
                    continue
                # Of several valid pairings prefer the one registering the
                # widest set of independent axes and centering the flange.
                offset = r @ b.com+move-a.com
                lateral = np.linalg.norm(offset-(cb-ca)*x.u)
                score = 52 + min(18, n)*6 + max(0., 5-lateral/max(a.radius, 1)*10)
                if side == 0:
                    score += 4
                yield score, "hole_group", _pose(r, move)


def _patterns(a, b):
    if not any(len(g) >= 2 for g in a.groups.values()) or not any(
            len(g) >= 2 for g in b.groups.values()):
        return
    if not hasattr(a, "edges"):
        a.edges = [_edges(g) for g in a.groups.values() if len(g) > 1]
    if not hasattr(b, "edges"):
        b.edges = [_edges(g) for g in b.groups.values() if len(g) > 1]
    for ga, ea in a.edges:
        for gb, eb in b.edges:
            common = sorted(ea.keys() & eb.keys(),
                            key=lambda k: (len(ea[k])*len(eb[k]), -k))
            edges = ((x, u, y, v) for d in common[:12] for x, u in ea[d][:16]
                     for p, q in eb[d][:16] for y, v in ((p, q), (q, p)))
            yield from _register(a, b, ga, gb, edges)


def _templates(want, fixed):
    """Clone measured local interfaces of retained neighbouring instances."""
    by_part = defaultdict(list)
    for p in fixed:
        by_part[p.part].append(p)
    used = set()
    for part in want:
        for source in by_part[part]:
            for host in fixed:
                if host.part == part or not source.near(host):
                    continue
                rel = _inv(host.m) @ source.m
                if source.g.radius > 3*host.g.radius:
                    continue
                copied = False
                touched = set()
                for y in source.g.heads[:10]:
                    p = _at(rel, y.p)
                    axis = rel[:3, :3] @ y.u
                    for x in host.g.c:
                        if abs(x.u @ axis) < .999999:
                            continue
                        off = p-x.p
                        axial = off @ x.u
                        if (np.linalg.norm(off-axial*x.u) > .015 or
                                abs(axial) > .5*(y.length+x.length) + .2):
                            continue
                        if not copied:
                            stack = (part, host.part, tuple(np.round(rel[:3].ravel(), 5)))
                            if stack not in used:
                                used.add(stack)
                                for other in by_part[host.part]:
                                    if other is not host:
                                        yield part, 126., "peer_stack", other.m @ rel
                            copied = True
                        signature = (x.inner, round(x.d, 4), round(x.length, 4), x.key[:3])
                        if signature in touched:
                            continue
                        touched.add(signature)
                        relative = _pose(t=-x.p) @ rel
                        slots = (part, host.part, signature, tuple(np.round(relative[:3].ravel(), 5)))
                        if slots in used:
                            continue
                        used.add(slots)
                        for slot in host.g.c:
                            if (slot is x or slot.inner != x.inner or
                                    abs(slot.d-x.d) > .01 or abs(slot.length-x.length) > .01 or
                                    slot.u @ x.u < .999999):
                                continue
                            shifted = _pose(t=slot.p) @ relative
                            for other in by_part[host.part]:
                                yield part, 116., "peer_slot", other.m @ shifted


def _overlap(at, bt, sign, dz):
    """Definite radial conflicts of full coaxial outer bands, not a CAD clash test."""
    for lo, hi, x in _bands(at):
        if x.inner or not x.full:
            continue
        for u, v, y in _bands(bt, sign, dz):
            left, right = max(lo, u), min(hi, v)
            if y.inner or not y.full or right-left <= .03:
                continue
            # Ignore overlaps that could instead be occupancy of a nested bore.
            if any(c.inner and c.d >= y.d-.05 and a < right and b > left
                   for a, b, c in _bands(at)):
                continue
            if any(c.inner and c.d >= x.d-.05 and a < right and b > left
                   for a, b, c in _bands(bt, sign, dz)):
                continue
            return True
    return False


def _blocked(candidate, fixed):
    for q in fixed:
        if not candidate.near(q):
            continue
        if q.part == candidate.part and np.linalg.norm(q.com-candidate.com) < .01:
            return True
        if not q.g.central or not candidate.g.central:
            continue
        rel = _inv(q.m) @ candidate.m
        for ka in q.g.central:
            at = q.g.tracks[ka]
            x = at[0]
            for kb in candidate.g.central:
                bt = candidate.g.tracks[kb]
                y = bt[0]
                s = x.u @ rel[:3,:3] @ y.u
                if abs(s) < .999999:
                    continue
                offset = _at(rel, y.foot)-x.foot
                z = offset @ x.u
                if np.linalg.norm(offset-z*x.u) < .02 and _overlap(at, bt, s, z):
                    return True
    return False


def solve(case):
    """Assemble without access to hidden target positions. Preserve undecided inputs."""
    mode = case["mode"]
    if mode not in ("partial", "named", "anonymous"):
        raise ValueError("Expected partial, named or anonymous")
    raw = case["instances"]
    if not raw or len({i["id"] for i in raw}) != len(raw):
        raise ValueError("Expected nonempty unique instance identifiers")
    count = Counter(i["part"] for i in raw)
    parts = {k: _Part(case["parts"][k], mode != "anonymous") for k in count}
    items = [_Placed(i["part"], parts[i["part"]], _read(i["matrix"])) for i in raw]
    retained = _stationary(items) if mode == "partial" else set()
    # A large nonanalytic shell offers no usable interface by itself. Seed an
    # observable subassembly if no stationary group defines the frame.
    observable = [i for i, p in enumerate(items) if p.g.c]
    anchor = max(sorted(retained) or observable or range(len(items)),
                 key=lambda i: items[i].g.priority(count[items[i].part]))
    out = [dict(id=x["id"], matrix=list(x["matrix"]), status="unresolved",
                reason="no_supported_mate") for x in raw]
    if not retained:
        retained.add(anchor)
        items[anchor] = _Placed(items[anchor].part, items[anchor].g, _pose())
        out[anchor].update(matrix=items[anchor].m[:3].ravel().tolist(),
                           status="placed", reason="datum")
    else:
        for i in retained:
            out[i].update(status="kept", reason="connected")
    fixed = [items[i] for i in sorted(retained)]
    remaining = defaultdict(list)
    for i, p in enumerate(items):
        if i not in retained:
            remaining[p.part].append(i)
    heap, seen, cache = [], set(), {}
    stats = Counter()

    def offer(part, score, reason, m):
        if score < 31 or not remaining.get(part):
            return
        # Collapse exact transforms, and rotations of declared symmetric geometry.
        g = parts[part]
        if g.sym == "sphere":
            key = _at(m, g.com)
        elif g.sym == "axial" and g.heads:
            key = np.r_[_at(m, g.com), m[:3,:3] @ g.heads[0].u]
        else:
            key = m[:3].ravel()
        signature = (part, tuple(np.round(key, 5)))
        if signature in seen:
            return
        seen.add(signature)
        heapq.heappush(heap, (-score, len(seen), part, reason, m))

    def expand(host):
        for part in remaining:
            if host.part == part or not remaining[part]:
                continue
            k = host.part, part
            if k not in cache:
                a, b = host.g, parts[part]
                hits = list(_patterns(a, b))
                hits.extend(_single(a, b))
                hits.sort(key=lambda h: -h[0])
                cache[k] = hits[:max(40, min(512, count[part]*8))]
            for score, reason, pose in cache[k]:
                offer(part, score, reason, host.m @ pose)

    for part in remaining:
        peers = [p for p in fixed if p.part == part]
        for m in _array(peers, count[part]):
            offer(part, 150., "array_gap", m)
    for args in _templates(remaining, fixed):
        offer(*args)
    for p in fixed:
        expand(p)
    while heap:
        _, _, part, reason, m = heapq.heappop(heap)
        if not remaining[part]:
            continue
        stats["tested"] += 1
        candidate = _Placed(part, parts[part], m)
        if _blocked(candidate, fixed):
            stats["blocked"] += 1
            continue
        i = remaining[part].pop()
        out[i].update(status="placed", reason=reason, matrix=m[:3].ravel().tolist())
        fixed.append(candidate)
        expand(candidate)
    return dict(instances=out, anchor=raw[anchor]["id"],
                stats=dict(stats, pairs=len(cache), candidates=len(seen),
                           methods=dict(Counter(r["reason"] for r in out))))
