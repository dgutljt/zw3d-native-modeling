"""Preserve observed placements in a partially disturbed assembly (mm).

All indices refer to the input list. Groups are locked against individual
moves. Only accept_group may release them, by a single world-frame transform.
This is a local evidence gate, not an interference or uniqueness certificate.
"""
from collections import defaultdict

import numpy as np

import blind_solver as bs


def _islands(nodes, adj):
    left = set(nodes)
    while left:
        q = [left.pop()]
        for i in q:
            fresh = adj[i] & left
            left.difference_update(fresh)
            q.extend(fresh)
        yield sorted(q)


def _gap(a, b):
    """Separating distance lower bound along the two boxes' own directions."""
    u, v = a.m[:3, :3], b.m[:3, :3]
    d = b.center - a.center
    cross = abs(u.T @ v)
    return max(max(abs(d @ u) - a.g.half - cross @ b.g.half),
               max(abs(d @ v) - b.g.half - cross.T @ a.g.half))


def _aligned(a, b):
    if a.g.sym == "sphere" or b.g.sym == "sphere":
        return True
    x = a.axes if len(a.axes) else a.m[:3, :3].T
    y = b.axes if len(b.axes) else b.m[:3, :3].T
    return bool(np.any(abs(x @ y.T) > 1.-1.e-7))


def _seat(a, b):
    """0 no support, 1 shared datum, 2 engaged bore, 3 stopped or multi-hole.

    Count independent tracks, not concentric counterbore segments. Work in
    the larger part's local frame. Only use planes as weak retention evidence.
    """
    if len(a.g.c) < len(b.g.c):
        a, b = b, a
    rel = bs._inv(a.m) @ b.m
    r = rel[:3, :3]
    best = 0
    ax, bx = set(), set()
    if a.g.c:
        dense = len(a.g.c) > 24
        if dense:
            axes = np.array([x.u for x in a.g.c])
            origins = np.array([x.p for x in a.g.c])
        for y in b.g.c:
            u = r @ y.u
            p = bs._at(rel, y.p)
            possible = a.g.c
            if dense:
                offsets = p - origins
                z = np.einsum("ij,ij->i", offsets, axes)
                residual = offsets - axes*z[:, None]
                on_line = ((abs(axes @ u) >= .999999) &
                           (np.einsum("ij,ij->i", residual, residual) <= .015**2))
                possible = (a.g.c[k] for k in np.flatnonzero(on_line))
            for x in possible:
                if abs(x.d-y.d) > max(.2, .3*min(x.d, y.d)):
                    continue
                s = x.u @ u
                if abs(s) < .999999:
                    continue
                offset = p - x.p
                z = x.u @ offset
                radial = offset - z*x.u
                if radial @ radial > .015**2:
                    continue
                span = .5*(x.length+y.length) - abs(z)
                if x.inner == y.inner:
                    if abs(span) < .025:
                        best = max(best, 1)
                        if x.inner:
                            ax.add(x.key)
                            bx.add(y.key)
                            if min(len(ax), len(bx)) >= 2:
                                return 3
                    continue
                clearance = (x.d-y.d) * (1 if x.inner else -1)
                if (span < max(.01, .2*min(x.length, y.length))
                        or clearance < -max(.04, min(x.d, y.d)*.001)
                        or clearance > max(.15, .15*min(x.d, y.d))):
                    continue
                score, stop = bs._mate(bs._profile(a.g.tracks[x.key], x),
                                       bs._profile(b.g.tracks[y.key], y),
                                       s, x.z + z - s*y.z)
                if score < 18:
                    continue
                if stop or (x.full and y.full and
                            abs(abs(z) - abs(x.length-y.length)/2) < .02):
                    return 3
                best = max(best, 2 if x.full or y.full else 1)
    if best:
        return best
    for n, p, area in b.g.planes[:8]:
        n, p = r @ n, bs._at(rel, p)
        for m, q, other in a.g.planes[:8]:
            if (n @ m < -.999999 and abs(m @ (p-q)) < .02
                    and (p-q) @ (p-q) < .4*(area+other)):
                return 1
    return 0


def protect(items):
    """Return a disjoint partition (locked, suspect), plus rigid exceptions.

    Nearness alone cannot authorize a move. A dominant, directionally
    coherent island is needed to interpret distant items as disturbances.
    """
    n = len(items)
    near, aligned = [set() for _ in items], [set() for _ in items]
    centers = np.array([p.center for p in items])
    halves = np.array([p.half for p in items])
    radii = np.array([p.g.radius for p in items])
    for i, p in enumerate(items):
        gap = np.max(abs(centers[:i]-p.center)-halves[:i]-p.half, axis=1)
        tol = np.maximum(.5, .04*np.maximum(radii[:i], radii[i]))
        for j in np.flatnonzero(gap <= tol).tolist():
            q = items[j]
            if _gap(p, q) > tol[j]:
                continue
            near[i].add(j)
            near[j].add(i)
            if _aligned(p, q):
                aligned[i].add(j)
                aligned[j].add(i)

    islands = sorted(_islands(range(n), near), key=lambda c: (-len(c), c[0]))
    core = islands[0] if islands else []
    support = sum(bool(aligned[i]) for i in core)
    groups, suspect = [], set()
    evidence = dict(core=len(core), islands=len(islands), aligned=support,
                    suspects=[], groups=[])
    result = dict(locked=set(range(n)), groups=groups, suspect=suspect,
                  evidence=evidence)
    if (len(core) <= n/2 or support < .7*len(core)
            or (len(islands) > 1 and len(islands[1]) > len(core)/2)):
        evidence["decision"] = "no_dominant_frame"
        return result

    def release(i, cause):
        suspect.add(i)
        result["locked"].remove(i)
        evidence["suspects"].append(dict(index=i, cause=cause, neighbors=len(near[i])))

    # A loose part may be *inside* a generous housing envelope. Keep
    # unfamiliar oblique parts and balls when the orientation is ambiguous.
    peers = defaultdict(list)
    for i in core:
        if aligned[i]:
            peers[items[i].part].append(i)
    for i in core:
        p = items[i]
        if aligned[i] or not len(p.axes) or p.g.sym == "sphere":
            continue
        if any(_seat(p, items[j]) for j in near[i]):
            continue
        if any(_seat(items[k], items[j]) >= 2
               for k in peers[p.part] for j in aligned[k]):
            release(i, "skew_peer")

    # A translation may leave every axis parallel while missing the hole.
    # Require one unsupported member, one independently inferred gap, and
    # actual engagement at that gap before opening an otherwise stable array.
    for part, indices in peers.items():
        if len(indices) < 4 or len(indices) != sum(p.part == part for p in items):
            continue
        loose = []
        for i in indices:
            if not any(_seat(items[i], items[j]) >= 2 for j in aligned[i]
                       if items[j].part != part):
                loose.append(i)
                if len(loose) > 1:
                    break
        if len(loose) == 1:
            i = loose[0]
            active = [items[k] for k in indices if k != i]
            slots = list(bs._array(active, len(indices)))
            if len(slots) != 1:
                continue
            anchor = [items[j] for j in core if j != i and aligned[j]]
            candidate = bs._Placed(part, items[i].g, slots[0])
            if _strength(items[i], anchor) <= 0 and _strength(candidate, anchor) >= 2:
                release(i, "vacant_seat")

    # A gap does not invalidate a common mounting direction. A small assembly
    # may be supported by a parent that is itself temporarily missing. Protect
    # repeated orientations across islands before seeking a new local seat.
    axes = [items[i].axes for i in core if len(items[i].axes) and aligned[i]]
    directions = np.concatenate(axes) if axes else np.empty((0,3))
    def shared(p):
        return (len(p.axes)>0 and len(directions)>0 and
                bool(np.any(abs(p.axes @ directions.T) > 1.-1.e-8)))
    parallel = {i for group in islands[1:] for i in group if shared(items[i])}
    evidence["parallel"] = len(parallel)
    for group in islands[1:]:
        # Require actual clearance from every outside member. Small running
        # gaps or gaps induced by the choice of a global frame are insufficient.
        ext = sorted(set(range(n)) - set(group))
        far = True
        for i in group:
            p = items[i]
            gap = np.max(abs(centers[ext]-p.center)-halves[ext]-p.half, axis=1)
            tol = np.maximum(1., .12*np.maximum(radii[ext], radii[i]))
            if any(_gap(p, items[ext[k]]) <= tol[k] for k in np.flatnonzero(gap <= tol)):
                far = False
                break
        if not far:
            continue
        if any(i in parallel for i in group):
            if len(group)>1 or len(parallel)>1:
                continue
        if len(group) == 1:
            release(group[0], "isolated")
            continue
        ties = defaultdict(set)
        strongest = 0
        for i in group:
            for j in aligned[i]:
                if i < j:
                    strength = _seat(items[i], items[j])
                    if strength:
                        strongest = max(strongest, strength)
                        ties[i].add(j)
                        ties[j].add(i)
        if strongest >= 2 and len(next(_islands(group, ties))) == len(group):
            groups.append(group)
            evidence["groups"].append(dict(size=len(group), witness=strongest))
    evidence["decision"] = "local_review" if groups or suspect else "preserve"
    return result


def _rigid(m):
    return (m.shape == (4, 4) and np.isfinite(m).all()
            and np.allclose(m[3], [0., 0., 0., 1.], atol=1.e-8)
            and np.linalg.det(m[:3, :3]) > 0
            and np.allclose(m[:3, :3].T @ m[:3, :3], np.eye(3), atol=1.e-5))


def _external(items, protection):
    mobile = {i for group in protection["groups"] for i in group}
    return [items[i] for i in sorted(protection["locked"] - mobile)]


def _strength(p, anchors):
    if len(anchors) < 32:
        local = [q for q in anchors if p.near(q)]
    else:
        centers = np.array([q.center for q in anchors])
        halves = np.array([q.half for q in anchors])
        near = np.max(abs(centers-p.center)-halves-p.half, axis=1) <= .3
        local = [anchors[k] for k in np.flatnonzero(near)]
    if bs._blocked(p, local):
        return -1
    best = 0
    for q in local:
        best = max(best, _seat(p, q))
        if best == 3:
            break
    return best


def accept(i, candidate, items, protection, reason):
    """Check a new _Placed against the stable neighbours of the original i."""
    if i not in protection["suspect"] or candidate.part != items[i].part:
        return False
    if candidate.g is not items[i].g or not _rigid(candidate.m):
        return False
    anchors = _external(items, protection)
    score = _strength(candidate, anchors)
    if score < 0:
        return False
    if score < 2 and reason == "array_gap":
        peers = [q for q in anchors if q.part == candidate.part]
        total = sum(q.part == candidate.part for q in items)
        if any(np.allclose(m, candidate.m, atol=1.e-5, rtol=0.)
               for m in bs._array(peers, total)):
            score = 2
    return score >= 2 and _strength(items[i], anchors) < score


def accept_group(group, delta, items, protection, reason):
    """Permit only a whole rigid island gaining a positive external datum."""
    group = sorted(group)
    delta = np.asarray(delta, dtype=float)
    if group not in protection["groups"] or not _rigid(delta):
        return False
    anchors = _external(items, protection)
    best = 0
    for i in group:
        p = items[i]
        if _strength(p, anchors) > 0:
            return False
        score = _strength(bs._Placed(p.part, p.g, delta @ p.m), anchors)
        if score < 0:
            return False
        best = max(best, score)
    return best == 3
