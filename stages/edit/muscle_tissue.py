"""The soft body under the skin: tetrahedra filling the mesh, held by the bones, solved to rest in many poses at once.

Every tetrahedron wants its rest shape and, more strongly, its rest volume. The bones hold it from inside: a thin rod
round each leg bone, thick muscle round the thigh and upper fore leg (firm at the bone, letting go towards the skin,
the body's middle and past the leg's own joint), a firm cuff round the elbow and the top of the forearm, a sheet over each
shoulder blade, and the trunk's core on the spine, deeper where a fore leg slides over it.
Where a leg would pass into the trunk the two skins push each other apart.

The solver is projective dynamics (Bouaziz et al., "Projective Dynamics: Fusing Constraint Projections for Fast
Simulation", 2014) without inertia, written here on numpy and scipy: a local step per tetrahedron, then one linear
solve whose matrix never changes, so its inverse is made once and every pose is solved together. No grid of cubes: the
tetrahedra are a Delaunay mesh of the skin's own spots and points inside. Lengths are in units of the animal's height.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.sparse import csr_matrix, diags
from scipy.spatial import Delaunay, cKDTree

import muscle_geom as G

CELL = 0.055          # the tetrahedra's size, as a share of the height
VOLUME = 3.0          # how much more a tetrahedron keeps its volume than its shape
ROD, MUSCLE, BLADE, CORE = 60.0, 25.0, 8.0, 8.0      # how hard bone, muscle, blade sheet and trunk core hold (shape = 1)
ROD_AT = 0.30         # the rod's radius, as a share of the way from bone to skin
MUSCLE_AT = (0.35, 0.95)   # muscle holds fully inside the first share of that way, not at all past the second
ABOVE = (1.0, 1.45)   # along the upper bone, 0 the knee and 1 its own joint: muscle holds fully below, not at all above
PUSH = 0.4            # how hard buried skin is pushed out, against a cell keeping its shape
STANDS = 0.20         # a cell left with less of its volume than this is pulled back until it stands
THIN = 0.012          # a tetrahedron flatter than this (volume over longest side cubed; an even one is 0.118) is left out
PULL = 1.0            # how much harder each round
YIELD = 0.40          # how far what holds its corners gives, each round
ROUNDS = 36           # of the solve
MORE = 16             # rounds added at most while any does not
INWARD = (0.55, 0.2)  # from the body's middle (0) out to the leg's joint (1): fully outside the first, none inside the second
CORE_DEEP = (0.045, 0.075)   # the core begins this deep under the skin
SLACK = 0.05          # and this much deeper round an upper fore leg: the leg hangs in a sling of muscle and slides on the ribs
SLING = (1.7, 0.7)    # how far round it, in lengths of the upper fore leg: not at all past the first, fully inside the second
CUFF = 40.0           # how hard the flesh round the elbow and the top of the forearm is held, by both bones where they meet
CUFF_AT = (0.5, 1.25)   # fully inside the first share of the way from bone to skin, and still a little at the skin


def ease(x, none, full):
    t = np.clip((x - none) / (full - none), 0, 1)
    return t * t * (3 - 2 * t)


@dataclass
class Tissue:
    X: np.ndarray          # (N, 3) rest nodes; the first len(spots) are the skin's own spots
    spots: np.ndarray      # which spot of the skin each of those is
    bound: np.ndarray      # (len(spots),) it is a corner of some tetrahedron
    tets: np.ndarray
    grad: np.ndarray       # (t, 4, 3): F = sum of node (x) grad
    vol: np.ndarray
    hold: np.ndarray       # (N,) how hard the bones hold each node
    share: np.ndarray      # (N, J) which bones, summing to 1 where held
    inverse: np.ndarray    # of the solve's matrix
    push: np.ndarray       # (N,) the contact's part of the matrix
    scale: float
    centre: np.ndarray
    note: dict


def _points(V, T, skip_tri, h):
    """The skin split until no edge is much longer than h, and points inside it on a jittered lattice."""
    S, t, keep = V, T, ~skip_tri
    for _ in range(2):
        S, t, keep = G.split_long(S, t, keep, 1.6 * h)
    tree = cKDTree(S)
    a = h * 1.12
    lo, hi = V[T[~skip_tri]].min((0, 1)) - a, V[T[~skip_tri]].max((0, 1)) + a
    g = np.stack(np.meshgrid(*[np.arange(l, u, a) for l, u in zip(lo, hi)], indexing="ij"), -1).reshape(-1, 3)
    g = np.r_[g, g + a / 2]
    g = g + np.random.default_rng(0).uniform(-0.12, 0.12, g.shape) * a      # no four neighbours on one circle
    # one layer of points a little way under the skin, so the cells that touch it are well shaped
    n = G.normals(S, t[keep])
    under = S - 0.75 * h * n
    under = under[(np.linalg.norm(n, axis=1) > 0.5) & (tree.query(under)[0] > 0.5 * h)]
    under = under[G.apart(under, 0.6 * h)]
    d = tree.query(g)[0]
    g = g[(d > 0.9 * h) & (d < 1)]
    g = g[cKDTree(under).query(g)[0] > 0.6 * h]
    g = np.r_[under, g]
    return S, g[G.winding(g, V[T]) > 0.5]


def middle(hips, chest, z):
    """The body's middle, side to side, at each place along it."""
    return np.interp(z, *zip(*sorted([(hips[2], hips[0]), (chest[2], chest[0])])))


def _cuff(X, deep, shoulder, elbow, wrist, out):
    """(N,) how firmly the flesh round a fore leg's elbow and upper forearm is held, and the forearm's share of that: the
    point of the elbow is the forearm's, the end of the upper arm sits in it, so near the joint both hold."""
    size = np.linalg.norm(shoulder - elbow)
    u = ((X - elbow) @ (shoulder - elbow)) / size ** 2
    t = ((X - elbow) @ (wrist - elbow)) / ((wrist - elbow) @ (wrist - elbow))
    d = np.minimum(G.seg_dist(X, elbow, shoulder), G.seg_dist(X, elbow, wrist))
    way = d / (d + deep + 1e-6)
    on = ease(way, *CUFF_AT[::-1]) * ease(d, 0.6 * size, 0.35 * size) * ease(u, 0.6, 0.3) * ease(t, 0.8, 0.55)
    return on * np.maximum(ease(out, INWARD[1], INWARD[0]), ease(t, 0.1, 0.35)), ease(np.maximum(t, 0) - np.maximum(u, 0), -0.2, 0.2)


def build(V, T, sk, loose, follow, height) -> Tissue:
    """V, T: the welded skin. loose: spots the tissue leaves alone (head, tail, paws).
    follow: (spots, J) weights the seam to those parts follows."""
    c = V.mean(0)
    V = (V - c) / height
    pos, tip = (sk.pos - c) / height, (sk.tip - c) / height
    skip = loose[T].all(1)
    S, inner = _points(V, T, skip, CELL)
    n = len(V)
    used = np.unique(T[~skip])
    extra = np.arange(n, len(S))
    X = np.r_[S[used], S[extra], inner]
    ns = len(used)
    tets = Delaunay(X).simplices
    P = X[tets]
    D = np.stack([P[:, k] - P[:, 0] for k in (1, 2, 3)], -1)
    det = np.linalg.det(D)
    tets[det < 0] = tets[det < 0][:, [0, 2, 1, 3]]
    P = X[tets]
    longest = np.max([np.linalg.norm(P[:, a] - P[:, b], axis=1) for a in range(4) for b in range(a)], 0)
    vol = np.abs(det) / 6
    ok = (vol > THIN * longest ** 3) & (longest < 4 * CELL)
    tets, P, vol = tets[ok], P[ok], vol[ok]
    B = np.array([[.25] * 4, [.7, .1, .1, .1], [.1, .7, .1, .1], [.1, .1, .7, .1], [.1, .1, .1, .7]])
    q = np.einsum("bk,tki->tbi", B, P)
    skinned = np.where((tets < ns + len(extra)).any(1))[0]                         # not across a gap between two parts
    ok = np.ones(len(tets), bool)
    ok[skinned] = (G.winding(q[skinned].reshape(-1, 3), V[T]).reshape(len(skinned), -1) > 0.5).all(1)
    ok &= ~loose[cKDTree(V).query(P.mean(1))[1]]               # nor in the parts left alone
    tets, P, vol = tets[ok], P[ok], vol[ok]
    Di = np.linalg.inv(np.stack([P[:, k] - P[:, 0] for k in (1, 2, 3)], -1))
    grad = np.concatenate([-Di.sum(1, keepdims=True), Di], 1)
    node_vol = np.bincount(tets.ravel(), np.repeat(vol / 4, 4), len(X))

    # what holds each node
    names, J = sk.names, len(sk.names)
    deep = cKDTree(S).query(X)[0]
    deep[:ns + len(extra)] = 0
    hold, share = np.zeros(len(X)), np.zeros((len(X), J))

    def held(k, bone):
        nonlocal hold, share
        hold = hold + k
        share[:, bone] += k

    hips, chest = pos[sk.ix("hips")], pos[sk.ix("chest")]
    mid = middle(hips, chest, X[:, 2])
    all_muscle, firm, sling = np.zeros(len(X)), np.zeros(len(X)), np.zeros(len(X))
    bones = [j for ch in sk.legs.values() for j in ch]
    near = np.stack([G.seg_dist(X, pos[j], tip[j]) for j in bones], 1)
    mine = np.array(bones)[near.argmin(1)]
    for leg, ch in sk.legs.items():
        side = 1.0 if leg.endswith("_l") else -1.0
        up, knee = ch[0], ch[1]
        r, k = pos[up], pos[knee]
        out = side * (X[:, 0] - mid) / max(side * (r[0] - middle(hips, chest, r[2])), 0.02)
        for j in ch:
            d = G.seg_dist(X, pos[j], tip[j])
            way = d / (d + deep + 1e-6)
            rod = ease(way, ROD_AT + 0.12, ROD_AT) if j == up else ease(way, 0.75, 0.5)
            bend = np.linalg.norm(tip[j] - pos[j])                   # flesh gives where a joint bends
            for end in ((pos[j],) if j == ch[-1] else (pos[j], tip[j])):
                rod = rod * (0.03 + 0.97 * ease(np.linalg.norm(X - end, axis=1), 0.08 * bend, 0.3 * bend))
            held(ROD * rod * (mine == j), j)
            firm = np.maximum(firm, rod * (mine == j))
        d = G.seg_dist(X, r + (r - k) * 0.45, k)
        way = d / (d + deep + 1e-6)
        u = ((X - k) @ (r - k)) / max((r - k) @ (r - k), 1e-9)
        size = np.linalg.norm(r - k)
        m = (ease(way, MUSCLE_AT[1], MUSCLE_AT[0]) * ease(u, ABOVE[1], ABOVE[0]) * ease(out, INWARD[1], INWARD[0])
             * ease(d, 0.75 * size, 0.45 * size) * ease(u, -0.15, 0.1))
        m[(mine != up) & (u < 0.6)] = 0
        if leg.startswith("front"):
            sling = np.maximum(sling, ease(G.seg_dist(X, r, k), SLING[0] * size, SLING[1] * size))
            cuff, lower = _cuff(X, deep, r, k, tip[knee], out)
            held(CUFF * cuff * lower, knee)
            held(CUFF * cuff * (1 - lower), up)
            m = m * (1 - cuff)
            all_muscle = np.maximum(all_muscle, cuff)
        held(MUSCLE * m, up)
        all_muscle = np.maximum(all_muscle, m)
        blade = sk.parent[up]
        if "shoulder" in names[blade]:
            a = pos[blade]
            d = G.seg_dist(X, a, r)
            size = np.linalg.norm(r - a)
            m = ease(d, 0.55 * size, 0.2 * size) * ease(out, INWARD[1], INWARD[0]) * (1 - all_muscle)
            held(BLADE * m, blade)
            all_muscle = np.maximum(all_muscle, m)
    spine = [sk.ix(x) for x in ("hips", "spine_1", "spine_2", "chest", "neck_1", "neck_2") if x in names]
    ds = np.stack([G.seg_dist(X, pos[j], tip[j]) for j in spine], 1)
    w = 1 / (ds + 0.02) ** 4
    w /= w.sum(1, keepdims=True)
    low = min(pos[ch[1]][1] for ch in sk.legs.values())
    core = CORE * ease(deep - SLACK * sling, *CORE_DEEP) * (1 - ease(all_muscle, 0.0, 0.35)) * (X[:, 1] > low)
    strong = (all_muscle > 0.5) | (firm > 0.3)
    if strong.any():                 # and the core gives where muscle slides by it
        core *= 0.05 + 0.95 * ease(cKDTree(X[strong]).query(X)[0], 0.5 * CELL, 2.5 * CELL)
    hold = hold + core
    share[:, spine] += core[:, None] * w
    # the seam: where the tissue stops, it follows the skin that is left alone
    ls = np.where(loose)[0]
    if len(ls):
        ds_, k_ = cKDTree(V[ls]).query(X)
        seam = ROD * ease(ds_, 0.9 * CELL, 0.2 * CELL)
        hold = hold + seam
        share += seam[:, None] * follow[ls[k_]]
    hold = hold + 1e-3
    share[:, sk.ix("hips")] += 1e-3
    share /= share.sum(1, keepdims=True)
    hold = hold * node_vol / CELL ** 2
    hold[node_vol == 0] = 1.0
    # skin can be pushed clear of other skin
    push = np.zeros(len(X))
    shell = ns + len(extra)
    push[:shell] = PUSH * np.maximum(node_vol[:shell], np.median(node_vol)) / CELL ** 2
    N = len(X)
    rows = np.repeat(np.arange(3 * len(tets)), 4)
    A = csr_matrix((np.swapaxes(grad, 1, 2).reshape(-1), (rows, np.repeat(tets, 3, 0).ravel())), shape=(3 * len(tets), N))
    K = (A.T @ diags(np.repeat(vol, 3) * (1 + VOLUME)) @ A + diags(hold + push)).toarray()
    inverse = cho_solve(cho_factor(K, lower=True, overwrite_a=True), np.eye(N), overwrite_b=True).astype(np.float32)
    return Tissue(X, used, node_vol[:ns] > 0, tets, grad, vol, hold, share, inverse, push, height, c,
                  dict(nodes=N, cells=len(tets)))


def solve(t: Tissue, sk, Pw, Qw, contact=None):
    """The tissue at rest in every pose (Pw: joint places, Qw: turns), beginning where the bones would carry each part.
    contact: asked now and then, given the nodes, how far each still has to move to be clear of other skin. Returns the
    nodes (F, N, 3) in the model's own units, and what happened to the cells."""
    R = G.quat_mat(Qw)
    P0 = t.X * t.scale + t.centre
    F, N = len(Pw), len(P0)
    # each node's own place among the bones that hold it, and the bones' turn there as a first guess
    goal = np.zeros((F, N, 3))
    for j in np.where(t.share.max(0) > 0)[0]:
        k = np.where(t.share[:, j] > 0)[0]
        goal[:, k] += t.share[k, j][None, :, None] * (np.einsum("fab,nb->fna", R[:, j], P0[k] - sk.pos[j]) + Pw[:, None, j])
    c = goal.mean(1, keepdims=True)
    y = ((goal - c) / t.scale).astype(np.float32)
    g0 = y.copy()
    x = y
    held = t.hold[None, :, None].astype(np.float32)
    grad, tets = t.grad.astype(np.float32), t.tets
    w = t.vol.astype(np.float32)[None, :, None, None]
    scatter = csr_matrix((np.ones(tets.size, np.float32), (tets.ravel(), np.arange(tets.size))), shape=(N, tets.size))
    push = t.push[None, :, None].astype(np.float32)
    want = np.zeros_like(x)
    save = np.zeros((F, len(tets), 3, 3), np.float32)
    q = np.zeros((F, len(tets), 4), np.float32)
    q[..., 3] = 1
    worst = np.zeros(F, int)

    def cells(k, first):
        """One share of the poses: what each tetrahedron asks of its nodes."""
        Fm = np.einsum("ftka,tkb->ftab", x[k][:, tets], grad, optimize=True)
        q[k], Rm = G.nearest_turn(Fm, q[k], 6 if first else 2)
        keep = G.to_volume(Fm)
        # a cell close to turning inside out is pulled back harder every round until it stands
        det = np.einsum("ftb,ftb->ft", Fm[..., 0], G.cross(Fm[..., 1], Fm[..., 2]))
        worst[k] = (det < 0.02).sum(1)
        if not first:                                       # and what holds its corners gives a little
            for i, b in enumerate(det < STANDS, k.start):
                v = np.unique(tets[b])
                g0[i, v] += YIELD * (x[i, v] - g0[i, v])
        save[k] += np.where((det < STANDS)[..., None, None], PULL * (keep - Fm), 0)
        S = w * (Rm + VOLUME * keep + (1 + VOLUME) * save[k])
        f = np.einsum("ftab,tkb->ftka", S, grad, optimize=True)
        return np.stack([scatter @ g.reshape(tets.size, 3) for g in f])

    for it in range(ROUNDS + MORE):
        if it >= ROUNDS and not worst.any():
            break
        rhs = np.concatenate(G.shared(lambda k: cells(k, it == 0), F)) + held * g0
        if contact is not None and it >= ROUNDS // 3 and it % 4 == 0 and it < ROUNDS - 3:
            want += contact(x * t.scale + c) / t.scale
        rhs += push * (x + want)
        new = (t.inverse @ rhs.transpose(1, 0, 2).reshape(N, -1)).reshape(N, F, 3).transpose(1, 0, 2)
        moved = float(np.abs(new - x).max())
        x = new
    d = np.linalg.det(np.einsum("ftka,tkb->ftab", x[:, tets].astype(float), t.grad, optimize=True))
    note = dict(t.note, rounds=it + 1, last_step=round(moved, 5), inverted=int((d <= 0).sum()),
                inverted_worst=int((d <= 0).sum(1).max()),
                volume_p1=round(float(np.percentile(d, 1)), 3), volume_p99=round(float(np.percentile(d, 99)), 3),
                kept=round(float((d @ t.vol / t.vol.sum()).min()), 3))
    return x * t.scale + c, note
