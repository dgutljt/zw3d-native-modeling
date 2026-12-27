"""In-memory assembly hypotheses in mm. Poses map definition to world.

Only partial input supplies measured positions. A proposal is a hypothesis,
not an interference test, proof of uniqueness, or mechanical validation.
"""
from collections import Counter, defaultdict
from copy import copy
import heapq

import numpy as np

import blind_solver as bs
import fit_joints
import fit_protect


def _describe(g):
    # Preserve the whole profile for checks, even if seed generation is capped.
    g.edges = [bs._edges(x) for x in g.groups.values() if len(x) > 1]
    g.chords = {round(float(d)*100) for _, edges in g.edges for d in edges}
    g.bo = np.unique(g.dims[g.inner])
    g.od = np.unique(g.dims[~g.inner])


def _affinity(a, b):
    """A cheap, bidirectional upper bound on likely mate types."""
    chords = len(a.chords & b.chords)
    strength = 0.
    for inner, outer in ((a.bo, b.od), (b.bo, a.od)):
        if not len(inner) or not len(outer):
            continue
        ix = np.searchsorted(inner, outer - np.maximum(.05, outer*.002))
        gap = inner[np.minimum(ix, len(inner)-1)] - outer
        good = (ix < len(inner)) & (gap <= np.maximum(.15, .18*outer))
        if np.any(good):
            strength = max(strength, 1 - float(np.min(abs(gap[good])/outer[good])))
    return strength + (1. + min(10, chords)*.2 if chords else 0.), bool(chords), bool(strength)


def _graph(parts, active):
    """Use the union of short lists so high-degree hubs can keep their leaves."""
    graph = defaultdict(dict)
    keys = list(parts)
    for i, a in enumerate(keys):
        for b in keys[:i]:
            if a not in active and b not in active:
                continue
            edge = _affinity(parts[a], parts[b])
            if edge[0]:
                graph[a][b] = graph[b][a] = edge
    shortlist = defaultdict(dict)
    for a in keys:
        neighbours = sorted(graph[a], key=lambda b: -graph[a][b][0])
        limit = max(6, 16 - len(parts[a].c)//3)
        for b in neighbours[:limit]:
            shortlist[a][b] = shortlist[b][a] = graph[a][b]
    return shortlist


def _seeds(g, other, limit):
    if len(g.c) <= limit:
        return g
    p = copy(g)
    # Keep distinct sizes before spending the remaining budget on repeats.
    unique = {}
    matching = []
    for j, c in enumerate(g.c):
        dims = other.od if c.inner else other.bo
        if not len(dims):
            continue
        low, high = (c.d-max(.15, .15*c.d), c.d+max(.04, .001*c.d))
        if not c.inner:
            low, high = (c.d-max(.04, .001*c.d), c.d+max(.15, .15*c.d))
        k = dims.searchsorted(low)
        if k == len(dims) or dims[k] > high:
            continue
        matching.append(j)
        unique.setdefault((c.inner, round(c.d, 4)), j)
    ix = list(dict.fromkeys([*unique.values(), *matching]))[:limit]
    p.c = [g.c[j] for j in ix]
    p.dims, p.inner = g.dims[ix], g.inner[ix]
    return p


def _pairs(a, b, edge, need):
    """Cacheable relative poses. Preserve slot diversity for repeated parts."""
    _, patterns, single = edge
    hits = list(fit_joints.propose(a, b))
    if patterns:
        hits.extend(bs._patterns(a, b))
    if single:
        # Limiting both seed lists only matters on combinatorial pairs.
        if len(a.c)*len(b.c) > 400:
            a, b = _seeds(a, b, max(16, min(128, need*2))), _seeds(b, a, 16)
        hits.extend(bs._single(a, b))
    hits.sort(key=lambda h: -h[0])
    out = []
    seen = set()
    for score, reason, m in hits:
        if score < 31:
            break
        k = _key(m[:3])
        if k not in seen:
            seen.add(k)
            out.append((float(score), reason, m))
            if len(out) >= min(512, max(36, 8*need)):
                break
    return out


def _key(x):
    return np.rint(x*1.e4).astype(np.int64).tobytes()


def _signature(g, m):
    if g.sym == "sphere":
        return _key(bs._at(m, g.com))
    if g.sym == "axial" and g.heads:
        v = m[:3,:3] @ g.heads[0].u
        if g.flip and v[np.argmax(abs(v))] < 0:
            v = -v
        return _key(bs._at(m, g.com)) + _key(v)
    return _key(m[:3])


def _frames(want, fixed):
    """Learn repeated local transforms only from two independent contacts."""
    by_part = defaultdict(list)
    for p in fixed:
        by_part[p.part].append(p)
    for target in want:
        if len(by_part[target]) < 2:
            continue
        learned = {}
        for p in by_part[target]:
            for h in fixed:
                if (h.part == target or len(by_part[h.part]) < 2 or
                        h.g.radius*3 < p.g.radius or not p.near(h)):
                    continue
                rel = bs._inv(h.m) @ p.m
                k = (h.part, _signature(p.g, rel))
                if k not in learned:
                    learned[k] = (rel, set(), set())
                _, roots, children = learned[k]
                roots.add(h)
                children.add(p)
        for (parent, _), (rel, roots, children) in learned.items():
            if min(len(roots), len(children)) >= 2:
                for host in by_part[parent]:
                    if host not in roots:
                        yield target, 129., "peer_frame", host.m @ rel


class _World:
    """Quick broad phase before checking radial conflicts on actual neighbours."""
    def __init__(self, items):
        self.items = items
        self.center = np.zeros((len(items), 3))
        self.half = np.zeros_like(self.center)
        self.active = np.zeros(len(items), dtype=bool)

    def add(self, i, p):
        self.items[i] = p
        self.center[i], self.half[i], self.active[i] = p.center, p.half, True

    def conflicts(self, p, ignore=None):
        mask = self.active & np.all(abs(self.center-p.center) <= self.half+p.half+.3, axis=1)
        for j in np.flatnonzero(mask):
            if j == ignore:
                continue
            q = self.items[j]
            if bs._blocked(p, [q]) or _overfull(p, q):
                yield int(j)

    def ambiguous(self, vote, g, alternatives, demand):
        """One missing part and two equal free seats is not a repair datum."""
        if demand != 1 or not g.heads or vote.reason == "array_gap":
            return False
        origin = bs._at(vote.pose, g.com)
        axis = vote.pose[:3, :3] @ g.heads[0].u
        for alt in alternatives:
            if alt is vote or abs(alt.rank-vote.rank) > .1:
                continue
            # Reversing a fastener in the very same hole isn't a second slot.
            v = alt.pose[:3, :3] @ g.heads[0].u
            offset = bs._at(alt.pose, g.com) - origin
            if (abs(axis @ v) > .999999 and
                    np.linalg.norm(offset-axis*(offset @ axis)) < .02):
                continue
            p = bs._Placed(vote.target, g, alt.pose)
            if next(self.conflicts(p), None) is None:
                return True
        return False


def _overfull(p, q):
    """Measured single solids cannot exceed the union of their enclosing boxes."""
    if not (p.g.measured and q.g.measured):
        return False
    size = np.minimum(p.center+p.half, q.center+q.half) - np.maximum(
        p.center-p.half, q.center-q.half)
    if min(size) <= .02:
        return False
    union = 8*(np.prod(p.half)+np.prod(q.half)) - np.prod(size)
    return p.g.volume + q.g.volume > 1.001*union


class _Vote:
    __slots__ = ("score", "reason", "pose", "sources", "rank", "seq", "target", "host")

    def __init__(self, seq, target):
        self.seq, self.target = seq, target
        self.sources = set()
        self.score = self.rank = 0.

    def add(self, score, reason, pose, host):
        if host is not None:
            self.sources.add(host)
        if score > self.score:
            self.score, self.reason, self.pose, self.host = score, reason, pose, host
        # A host gets one vote even if it exposes many coincident bands.
        bonus = min(2, max(0, len(self.sources)-1))*23.
        value = self.score + bonus
        if value <= self.rank:
            return False
        self.rank = value
        return True

    def method(self):
        return "multi_host" if len(self.sources) > 1 and self.score < 110 else self.reason


def solve(case):
    """Return the V7.9 placement contract, preserving every undecided input."""
    mode = case["mode"]
    if mode not in ("partial", "named", "anonymous"):
        raise ValueError("Expected partial, named or anonymous")
    partial = mode == "partial"
    raw = case["instances"]
    if not raw or len({x["id"] for x in raw}) != len(raw):
        raise ValueError("Expected nonempty unique instance identifiers")
    count = Counter(x["part"] for x in raw)
    parts = {}
    for key in count:
        definition = case["parts"][key]
        g = parts[key] = bs._Part(definition, False)
        features = definition["features"]
        g.measured = bool(features.get("volume") and features.get("nsolid") == 1)
        g.flip = bool((features.get("symmetry") or {}).get("flip"))
        _describe(g)
    items = [bs._Placed(x["part"], parts[x["part"]], bs._read(x["matrix"])) for x in raw]
    world = _World(items)
    result = [dict(id=x["id"], matrix=list(x["matrix"]), status="unresolved",
                   reason="no_supported_mate") for x in raw]
    groups = []
    if partial:
        protection = fit_protect.protect(items)
        groups = [tuple(x) for x in protection["groups"]]
        retained = set(protection["locked"])
        for i in retained:
            result[i].update(status="kept", reason="connected")
        retained.difference_update(i for group in groups for i in group)
    else:
        retained = set()
    graph = _graph(parts, {x.part for i, x in enumerate(items) if i not in retained})

    def priority(i):
        p = items[i]
        return p.g.priority(count[p.part])*(1 + .1*min(10, len(graph[p.part])))

    observable = [i for i, p in enumerate(items) if graph[p.part]]
    anchor = max(sorted(retained) or observable or range(len(items)), key=priority)
    cache = {}
    if not partial and observable:
        # A topological neighbour may have no geometrically valid contact.
        # Test actual relative placements before committing the global datum.
        tried = set()
        for i in sorted(observable, key=priority, reverse=True):
            tag = items[i].part
            if tag in tried:
                continue
            tried.add(tag)
            for other, edge in graph[tag].items():
                pair = tag, other
                cache[pair] = _pairs(parts[tag], parts[other], edge, count[other])
                if cache[pair]:
                    anchor = i
                    break
            else:
                continue
            break
    if not partial:
        p = items[anchor]
        items[anchor] = bs._Placed(p.part, p.g, bs._pose())
        result[anchor].update(status="placed", reason="datum",
                              matrix=items[anchor].m[:3].ravel().tolist())
        retained.add(anchor)
    for i in sorted(retained):
        world.add(i, items[i])

    # A target is one bucket of interchangeable singletons, or one rigid island.
    remaining = defaultdict(list)
    targets = defaultdict(list)
    group_keys = {}
    for i, p in enumerate(items):
        if i not in retained and (not partial or i in protection["suspect"]):
            remaining[p.part].append(i)
    for key in remaining:
        targets[key].append((key, None))
    for group in groups:
        tag = object()
        remaining[tag].append(group)
        group_keys[tag] = group
        for i in group:
            targets[items[i].part].append((tag, bs._inv(items[i].m)))

    votes, heap = {}, []
    choices = defaultdict(list)
    quality, strength = {}, {}
    parents = {}
    ambiguous = {}
    stats = Counter(tested=0, blocked=0)
    rejected = []

    def offer(part, score, reason, m, host=None):
        for tag, inv in targets[part]:
            if not remaining[tag]:
                continue
            pose = m if inv is None else m @ inv
            key = (tag, _signature(parts[part], m) if inv is None else _key(pose[:3]))
            vote = votes.get(key)
            if vote is None:
                vote = votes[key] = _Vote(len(votes), tag)
                choices[tag].append(vote)
            if vote.add(score, reason, pose, host):
                heapq.heappush(heap, (-vote.rank, vote.seq, vote))

    def expand(i):
        host = items[i]
        penalty = quality.get(i, 0.)
        for key, edge in graph[host.part].items():
            if not any(remaining[tag] for tag, _ in targets[key]):
                continue
            pair = (host.part, key)
            if pair not in cache:
                reverse = cache.get(pair[::-1])
                if reverse is not None and count[host.part] >= count[key]:
                    cache[pair] = [(s, r, bs._inv(m)) for s, r, m in reverse]
                else:
                    cache[pair] = _pairs(host.g, parts[key], edge, count[key])
            for score, reason, rel in cache[pair]:
                # Weakly supported leaves cannot seed chains of weak mates.
                if penalty >= 12 and score < 48:
                    continue
                offer(key, score-penalty, reason, host.m @ rel, i)

    fixed = [items[i] for i in sorted(retained)]
    if partial and targets:
        for part in targets:
            peers = [p for p in fixed if p.part == part]
            for m in bs._array(peers, count[part]):
                offer(part, 150., "array_gap", m)
        for args in _frames(targets, fixed):
            offer(*args)
        for args in bs._templates(targets, fixed):
            offer(*args)
    for i in sorted(retained):
        expand(i)

    def commit(i, candidate, reason, vote):
        world.add(i, candidate)
        result[i].update(status="placed", reason=reason,
                         matrix=candidate.m[:3].ravel().tolist())
        parents[i] = vote.sources.copy()
        strength[i] = vote.rank
        inherited = quality.get(vote.host, 0.)
        quality[i] = (0. if vote.rank >= 64 else
                      min(18., inherited + (4. if vote.rank >= 46 else 12.)))

    while heap:
        neg, _, vote = heapq.heappop(heap)
        tag = vote.target
        if not remaining[tag] or -neg != vote.rank:
            continue
        stats["tested"] += 1
        reason = vote.method()
        if partial and (vote.rank < 41 or vote.rank <= ambiguous.get(tag, 0.)):
            continue
        if tag in group_keys:
            group = group_keys[tag]
            delta = vote.pose
            proposed = [bs._Placed(items[i].part, items[i].g, delta @ items[i].m) for i in group]
            if (any(next(world.conflicts(p), None) is not None for p in proposed) or
                    not fit_protect.accept_group(group, delta, items, protection, reason)):
                stats["blocked"] += 1
                continue
            remaining[tag].pop()
            for i, candidate in zip(group, proposed):
                commit(i, candidate, "group_fit", vote)
            for i in group:
                expand(i)
            continue
        candidate = bs._Placed(tag, parts[tag], vote.pose)
        conflict = next(world.conflicts(candidate), None)
        if conflict is not None:
            stats["blocked"] += 1
            if not partial and conflict in parents and len(rejected) < 1024:
                rejected.append((vote, conflict))
            continue
        if partial:
            i = remaining[tag][-1]
            if not fit_protect.accept(i, candidate, items, protection, reason):
                stats["blocked"] += 1
                continue
            if world.ambiguous(vote, parts[tag], choices[tag], len(remaining[tag])):
                stats["ambiguous"] += 1
                ambiguous[tag] = vote.rank
                continue
        i = remaining[tag].pop()
        commit(i, candidate, reason, vote)
        expand(i)

    # Bounded one-leaf repair. Never invalidate a descendant or a measured pose.
    # Only move to a comparable alternative, then close the blocked mate.
    used = {j for roots in parents.values() for j in roots}
    changed = set()
    trials = 0
    for vote, j in rejected:
        key = vote.target
        if (not remaining[key] or j in used or j in changed or j in vote.sources
                or vote.sources & changed or trials >= 96):
            continue
        p = bs._Placed(key, parts[key], vote.pose)
        if next(world.conflicts(p, j), None) is not None:
            continue
        for alt in sorted(choices[items[j].part], key=lambda x: -x.rank):
            if trials >= 96 or alt.rank < max(41, strength[j]-12):
                break
            if alt.sources & (changed | {j}):
                continue
            trials += 1
            q = bs._Placed(items[j].part, items[j].g, alt.pose)
            if (bs._blocked(p, [q]) or _overfull(p, q)
                    or next(world.conflicts(q, j), None) is not None):
                continue
            commit(j, q, alt.method(), alt)
            commit(remaining[key].pop(), p, vote.method(), vote)
            changed.add(j)
            used.update(vote.sources | alt.sources)
            stats["repairs"] += 1
            break
    return dict(instances=result, anchor=raw[anchor]["id"],
                stats=dict(stats, pairs=len(cache), candidates=len(votes),
                           methods=dict(Counter(x["reason"] for x in result))))
