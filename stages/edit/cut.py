"""Cut the surface where a generated model fused two parts that should move apart, and close each side.

A generator (TRELLIS.2 and the reduce after it) seals what the drawing showed open: a mouth drawn open comes out
as one closed muzzle with only the lips painted on, and a long tail hanging behind the hind legs comes out joined to
them. Skinning cannot open either: whatever the weights, the skin between the two parts stretches. So the step cuts
the surface along the line between the two parts (the spots there get a second copy for the triangles on one side)
and closes each side's opening with a fan of new triangles (a cap): the two caps lie together inside the body at
rest and part as the parts move apart. A mouth's caps are its inside (palate and tongue), coloured from the darkest
texel of the model's own painted mouth.

The cut copies sit a hair (CUT_GAP) inside their own side, so a tool that welds corners by position still sees two
spots there. No model, CPU only.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from mesh import Mesh

CUT_GAP = 5e-5   # metres: a cut copy sits this far into its own side (welders join corners within 1e-5)


@dataclass
class Cap:
    side: str            # "a" or "b"
    spot: int            # the new spot at the cap's middle
    ring: np.ndarray     # the cut spots the cap closes, in order along the cut
    tris: np.ndarray     # indices into m.T of the cap's triangles


@dataclass
class Cut:
    name: str
    origin: np.ndarray            # (u',) for every spot, the spot it was before the cut (a cap's middle: -1)
    a_spots: np.ndarray           # the new copies (side a)
    caps: list = field(default_factory=list)


def _ensure(m: Mesh) -> None:
    n = len(m.P)
    if m.src is None:
        m.src = np.arange(n)
    if m.uv is None:
        m.uv = np.full((n, 2), np.nan)
    if m.nrm is None:
        m.nrm = np.full((n, 3), np.nan)


def _add_corner(m: Mesh, p, src: int, spot: int, uv=None, nrm=None) -> int:
    m.P = np.vstack([m.P, p])
    m.src = np.r_[m.src, src]
    m.uv = np.vstack([m.uv, np.full(2, np.nan) if uv is None else uv])
    m.nrm = np.vstack([m.nrm, np.full(3, np.nan) if nrm is None else nrm])
    m.corner_of = np.r_[m.corner_of, spot]
    return len(m.P) - 1


def split(m: Mesh, side_a: np.ndarray, where: np.ndarray, name: str = "cut") -> Cut:
    """Cut between the triangles in side_a (mask over m.T) and the rest, at the spots in `where` only (elsewhere
    the two sides stay joined). Changes m in place: the cut spots get a copy for side a's triangles, appended after
    the existing spots, and those triangles' corners there are new corners."""
    _ensure(m)
    V, T = m.V, m.T
    ta = np.unique(T[side_a])
    tb = np.unique(T[~side_a])
    cut = np.intersect1d(np.intersect1d(ta, tb), np.where(where)[0])
    u = len(V)
    new_of = {int(s): u + k for k, s in enumerate(cut)}
    origin = np.r_[np.arange(u), cut]
    # each copy moves a hair towards the middle of side a's triangles around it
    Vn = np.vstack([V, V[cut]])
    for s in cut:
        ring = T[side_a & (T == s).any(1)]
        c = V[ring].reshape(-1, 3).mean(0) - V[s]
        Vn[new_of[int(s)]] = V[s] + CUT_GAP * c / max(np.linalg.norm(c), 1e-12)
    m.V = Vn
    # the triangles over corners: side a's corners at cut spots become new corners at the copy
    Fc = m.F
    for t in np.where(side_a & np.isin(T, cut).any(1))[0]:
        for k in range(3):
            s = int(T[t, k])
            if s in new_of:
                c = int(Fc[t, k])
                Fc[t, k] = _add_corner(m, m.V[new_of[s]], int(m.src[c]), new_of[s])
                T[t, k] = new_of[s]
    m.F, m.T = Fc, T
    return Cut(name=name, origin=origin, a_spots=np.arange(u, u + len(cut)))


def _chains(edges: np.ndarray) -> list[np.ndarray]:
    """Group boundary edges (k, 2) into connected chains; each chain's spots in order where it is a path."""
    from collections import defaultdict
    nb = defaultdict(list)
    for a, b in edges:
        nb[a].append(b)
        nb[b].append(a)
    seen, out = set(), []
    for s0 in nb:
        if s0 in seen:
            continue
        comp, stack = [], [s0]
        while stack:
            s = stack.pop()
            if s in seen:
                continue
            seen.add(s)
            comp.append(s)
            stack += nb[s]
        ends = [s for s in comp if len(nb[s]) == 1]
        order, prev, cur = [], None, ends[0] if ends else comp[0]
        while cur is not None and cur not in order:
            order.append(cur)
            nxt = [x for x in nb[cur] if x != prev and x not in order]
            prev, cur = cur, (nxt[0] if nxt else None)
        out.append(np.array(order if len(order) == len(comp) else comp))
    return out


def close(m: Mesh, cut: Cut, side_a: np.ndarray, open_before: set, middle=None, uv=None, shared: bool = False) -> list[Cap]:
    """Close each side's opening left by `cut` with a fan to a new middle spot (`middle`: a point, or a function of
    the side and its ring's points; default the ring's centre). The fan continues each side's own winding, so its
    triangles face out of that side. uv: one texture point for every cap corner, else each cap triangle takes the
    texture under its first corner (one flat colour, never a smear across the atlas). shared: both sides' fans meet
    at one middle spot (a mouth, whose two sides turn about that point), so the inside is closed all round; else
    each side has its own middle and the two may part (a tail and a leg), leaving the two edges from a cut's ends to
    its middles open."""
    mid_spot = None
    T = m.T
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    tri_of = np.tile(np.arange(len(T)), 3)
    key = np.sort(E, 1)
    _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    single = cnt[inv.ravel()] == 1
    caps = []
    for side, mask in (("a", side_a), ("b", ~side_a)):
        sel = single & mask[tri_of] & np.array([tuple(k) not in open_before for k in key])
        if not sel.any():
            continue
        dir_edges = E[sel]              # as each owning triangle winds them
        owner = tri_of[sel]
        for chain in _chains(dir_edges):
            inch = np.isin(dir_edges[:, 0], chain) & np.isin(dir_edges[:, 1], chain)
            pts = m.V[chain]
            mid = (middle(side, pts) if callable(middle) else middle) if middle is not None else pts.mean(0)
            if shared and mid_spot is not None:
                spot = mid_spot
                mid = m.V[spot]
            else:
                spot = len(m.V)
                m.V = np.vstack([m.V, mid])
                cut.origin = np.r_[cut.origin, -1]
                mid_spot = spot
            new_t = []
            for (a, b), t in zip(dir_edges[inch], owner[inch]):
                # the corner of the owning triangle at each spot gives the copied attributes
                cb = int(m.F[t][list(T[t]).index(b)])
                tri = np.array([m.V[b], m.V[a], mid])
                nrm = np.cross(tri[1] - tri[0], tri[2] - tri[0])
                nrm = nrm / max(np.linalg.norm(nrm), 1e-12)
                # every corner copies the first corner's attributes: without a given uv the whole triangle takes the
                # texture point under it (one flat colour, never a smear across the atlas)
                src = int(m.src[cb])
                cs = [_add_corner(m, m.V[b], src, b, uv, nrm), _add_corner(m, m.V[a], src, a, uv, nrm),
                      _add_corner(m, mid, src, spot, uv, nrm)]
                m.F = np.vstack([m.F, cs])
                m.T = np.vstack([m.T, [b, a, spot]])
                new_t.append(len(m.T) - 1)
            caps.append(Cap(side, spot, np.array(chain), np.array(new_t)))
            T = m.T
    cut.caps += caps
    return caps


def open_edges(m: Mesh) -> set:
    """The surface's own open edges (a sealed master has none), so close() caps only what a cut opened."""
    T = m.T
    key = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
    u, cnt = np.unique(key, axis=0, return_counts=True)
    return {tuple(k) for k in u[cnt == 1]}



def slice_plane(m: Mesh, n: np.ndarray, d: float, region: np.ndarray, file_uv: np.ndarray, file_nrm: np.ndarray) -> np.ndarray:
    """Split every triangle in `region` (mask over m.T) that the plane n.x = d crosses into pieces on either side,
    with new spots where its edges cross (shared by the triangles on both sides of each edge). The new corners take
    the texture point and normal part way between their edge's two corners. Returns the new spots (on the plane).
    The plane is moved a hair off any spot lying on it, so no piece comes out flat."""
    _ensure(m)
    V = m.V
    s = V @ n - d
    near = np.abs(s[np.unique(m.T[region])]) < 1e-4
    if near.any():
        d += 3e-4
        s = V @ n - d

    def att(c, what):
        own = m.uv[c] if what == "uv" else m.nrm[c]
        if not np.isnan(own[0]):
            return own
        return (file_uv if what == "uv" else file_nrm)[m.src[c]]

    made = {}
    new_spots = []
    Tn, Fn = [], []
    keep = np.ones(len(m.T), bool)
    # every triangle in the region the plane crosses; a triangle outside it that shares a split edge is then cut in
    # two at that edge's new spot (else the edge would have a spot on one side and none on the other: a crack)
    queue = list(np.where(region)[0])
    by_edge = {}
    for t, tri in enumerate(m.T):
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            by_edge.setdefault((min(a, b), max(a, b)), []).append(t)
    while queue:
        t = int(queue.pop())
        if not keep[t]:
            continue
        sp, cs = m.T[t], m.F[t]
        side = s[sp] > 0
        if side.all() or (~side).all():
            continue
        keep[t] = False
        lone = [k for k in range(3) if side[k] != side[(k + 1) % 3] and side[k] != side[(k + 2) % 3]][0]
        k0, k1, k2 = lone, (lone + 1) % 3, (lone + 2) % 3          # winding kept: k0 -> k1 -> k2
        cut_pts = []
        for ka in (k1, k2):
            a, b = int(sp[k0]), int(sp[ka])
            key = (min(a, b), max(a, b))
            f = s[a] / (s[a] - s[b])
            if key not in made:
                made[key] = len(m.V)
                m.V = np.vstack([m.V, m.V[a] + f * (m.V[b] - m.V[a])])
                new_spots.append(made[key])
            ca, cb = int(cs[k0]), int(cs[ka])
            uv = att(ca, "uv") + f * (att(cb, "uv") - att(ca, "uv"))
            nr = att(ca, "nrm") + f * (att(cb, "nrm") - att(ca, "nrm"))
            nr = nr / max(np.linalg.norm(nr), 1e-12)
            cut_pts.append(_add_corner(m, m.V[made[key]], int(m.src[ca if f < 0.5 else cb]), made[key], uv, nr))
        p1, p2 = cut_pts                                            # on edges k0-k1 and k0-k2
        s1, s2 = made[tuple(sorted((int(sp[k0]), int(sp[k1]))))], made[tuple(sorted((int(sp[k0]), int(sp[k2]))))]
        Tn += [[sp[k0], s1, s2], [s1, sp[k1], sp[k2]], [s1, sp[k2], s2]]
        Fn += [[cs[k0], p1, p2], [p1, cs[k1], cs[k2]], [p1, cs[k2], p2]]
    for (a, b), sp_new in made.items():
        for t in by_edge.get((a, b), []):
            if not keep[t]:
                continue
            keep[t] = False
            tri, cs = list(m.T[t]), list(m.F[t])
            ia, ib = tri.index(a), tri.index(b)
            if (ib - ia) % 3 != 1:                    # walk the edge in the triangle's own winding
                ia, ib = ib, ia
            ic = 3 - ia - ib
            ca, cb = int(cs[ia]), int(cs[ib])
            f = float(np.linalg.norm(m.V[sp_new] - m.V[tri[ia]]) / max(np.linalg.norm(m.V[tri[ib]] - m.V[tri[ia]]), 1e-12))
            uv = att(ca, "uv") + f * (att(cb, "uv") - att(ca, "uv"))
            nr = att(ca, "nrm") + f * (att(cb, "nrm") - att(ca, "nrm"))
            nr = nr / max(np.linalg.norm(nr), 1e-12)
            cp = _add_corner(m, m.V[sp_new], int(m.src[ca if f < 0.5 else cb]), sp_new, uv, nr)
            Tn += [[tri[ia], sp_new, tri[ic]], [sp_new, tri[ib], tri[ic]]]
            Fn += [[cs[ia], cp, cs[ic]], [cp, cs[ib], cs[ic]]]
    if Tn:
        m.T = np.vstack([m.T[keep], np.array(Tn)])
        m.F = np.vstack([m.F[keep], np.array(Fn)])
    return np.array(new_spots, int)


def dark_uv(m: Mesh, file_uv: np.ndarray, tex: np.ndarray, corners: np.ndarray) -> np.ndarray:
    """The texture point of the darkest of `corners` (the painted mouth or nose), else of any corner: a mouth's
    inside is coloured from the model's own darkest paint."""
    def lum(c):
        uv = file_uv[m.src[c]] if m.src is not None else file_uv[c]
        h, w = tex.shape[:2]
        px = tex[np.clip((uv[:, 1] * h).astype(int), 0, h - 1), np.clip((uv[:, 0] * w).astype(int), 0, w - 1), :3]
        return px.astype(float) @ [0.3, 0.59, 0.11] / 255, uv
    for pool in (corners, np.arange(len(m.P))):
        if len(pool):
            l, uv = lum(pool)
            i = int(np.argmin(l))
            if l[i] < 0.3 or pool is not corners:
                return uv[i]
    return np.array([0.0, 0.0])

