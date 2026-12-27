"""Skin weights by heat diffusion (Baran and Popovic, "Automatic Rigging and Animation of 3D Characters", 2007),
written here on scipy: each bone's weight is the steady temperature when the bone nearest each spot heats it and heat
spreads over the surface. Each body part may only take the bones that belong to it (a leg its own leg's bones, the tail
its tail's, the lower jaw the jaw and head), so a tail lying against a leg or a hanging ear never follows the wrong
bone; heat still flows across the borders, so the bends stay soft. The trunk follows the spine, and the leg
bones let go of it with distance from each leg (docs/decisions.md D56). At most four bones per spot, as glTF carries.
"""
from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix, csgraph, diags
from scipy.sparse.linalg import splu

from body import Body
from mesh import Mesh
from skeleton import Skeleton


LET_GO = 0.5     # of the leg's length: how far from the top of a leg, over the skin, its bones still move the trunk


def leg_hold(m: Mesh, sk: Skeleton, b: Body) -> np.ndarray:
    """Per spot, how much of the leg bones' pull it keeps: 1 on a leg and where the leg joins the trunk, fading to 0
    over LET_GO of the leg's length, measured over the surface."""
    e = np.unique(np.sort(np.r_[m.T[:, :2], m.T[:, 1:], m.T[:, [0, 2]]], 1), axis=0)
    ln = np.linalg.norm(m.V[e[:, 0]] - m.V[e[:, 1]], axis=1) + 1e-12
    G = coo_matrix((np.r_[ln, ln], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(len(m.V),) * 2).tocsr()
    hold = np.zeros(len(m.V))
    for leg, chain in sk.legs.items():
        if not b.parts[leg].any():
            continue
        far = LET_GO * sk.pos[chain[0]][1]
        d = csgraph.dijkstra(G, indices=np.where(b.parts[leg])[0], min_only=True, limit=far)
        t = np.clip(1 - d / far, 0, 1)
        hold = np.maximum(hold, t * t * (3 - 2 * t))
    return hold


def seg_dist(P, a, b):
    """Distance from points P (n,3) to the segment a-b."""
    ab = b - a
    t = np.clip(((P - a) @ ab) / max(ab @ ab, 1e-12), 0, 1)
    return np.linalg.norm(P - (a + t[:, None] * ab), axis=1)


def allowed(sk: Skeleton, b: Body, n: int, V: np.ndarray | None = None) -> np.ndarray:
    """(n, J) bool: which bones each spot may take."""
    names = sk.names
    A = np.zeros((n, len(names)), bool)
    trunk = [k for k in ("hips", "spine_1", "spine_2", "chest", "neck_1", "neck_2") if k in names]
    upper = [x for x in names if x.startswith(("front_shoulder", "front_upper", "back_thigh"))]
    tails = [names[j] for j in sk.chains.get("tail", [])]
    rest = np.ones(n, bool)
    def let(mask, bones):
        A[np.ix_(mask, [names.index(x) for x in bones])] = True

    for leg, chain in sk.legs.items():
        m = b.parts[leg]
        # its own leg's bones, and the body bone it hangs from, so the weights fade into the body at its top
        let(m, [names[j] for j in chain] + [names[sk.parent[chain[0]]]])
        rest &= ~m
    if "tail" in b.parts:
        m = b.parts["tail"] & rest
        let(m, tails + ["hips"])
        rest &= ~m
    for s in ("l", "r"):
        if f"ear_{s}" in b.parts and f"ear_{s}" in names:
            m = b.parts[f"ear_{s}"] & rest
            let(m, [f"ear_{s}", "head"])
            rest &= ~m
    jaw = b.parts["jaw"] & rest
    let(jaw, ["jaw", "head"])
    rest &= ~jaw
    head = b.parts["head"] & rest
    # the head may take the jaw too, so its weight fades out over the cheek rather than stopping at a line; not the
    # ears (a hanging ear's bone lies along the cheek, and the face would follow it): an ear fades into the head
    # inside its own piece
    let(head, ["head", "neck_2", "jaw"])
    rest &= ~head
    # the shoulder blades and thighs reach only over the trunk, not up the neck or onto the head
    zc, zh = sk.pos[names.index("chest")][2], sk.pos[names.index("hips")][2]
    span = abs(zc - zh)
    lo_z, hi_z = min(zc, zh) - 0.35 * span, max(zc, zh) + 0.2 * span
    on_trunk = rest & (V[:, 2] > lo_z) & (V[:, 2] < hi_z) if V is not None else rest
    let(rest, trunk + ["head"] + tails[:1])
    let(on_trunk, upper)
    return A


def _heat(m: Mesh, sk: Skeleton, b: Body, D, A, L, area) -> tuple[np.ndarray, np.ndarray]:
    """The steady heat of each bone over the surface, each spot taking only the bones A allows it: (weights, the bone
    that heats each spot). D: distance from every spot to every bone."""
    n = len(D)
    Da = np.where(A, D, np.inf)
    near = np.argmin(Da, 1)
    # the head, the jaw and each ear are heated by their own bone alone (the neck's bone ends at the skull and lies as
    # near the back of the head as the head's own: the skull would follow the neck); the others' heat still flows in
    for part, bone in (("head", "head"), ("jaw", "jaw"), ("ear_l", "ear_l"), ("ear_r", "ear_r")):
        if part in b.parts and bone in sk.names:
            mk = b.parts[part] & A[:, sk.ix(bone)]
            near[mk] = sk.ix(bone)
    dmin = np.maximum(np.where(np.isfinite(Da[np.arange(n), near]), Da[np.arange(n), near], D.min(1)), 1e-3 * m.height)
    h = area / dmin ** 2
    lu = splu((L + diags(h)).tocsc())
    W = np.zeros_like(D)
    for j in np.unique(near):
        W[:, j] = lu.solve(h * (near == j))
    W = np.where(A, np.clip(W, 0, None), 0.0)
    return W / np.maximum(W.sum(1, keepdims=True), 1e-12), near


def weights(m: Mesh, sk: Skeleton, b: Body, top: int = 4) -> tuple[np.ndarray, dict]:
    V = m.V
    n, nj = len(V), len(sk.names)
    D = np.full((n, nj), np.inf)
    for j in range(nj):
        if sk.deform[j]:
            D[:, j] = seg_dist(V, sk.pos[j], sk.tip[j])
    A = allowed(sk, b, n, V)
    L, area = m.laplacian()
    W, near = _heat(m, sk, b, D, A, L, area)
    # the nearest bone is a poor guide on the trunk: a shoulder blade lies just under the skin and the spine runs
    # through the middle, so the blades and thighs took most of the back and every step squeezed it. The trunk is
    # weighed a second time without the leg bones, and theirs fade into that away from each leg
    legless = A.copy()
    on_leg = np.any([b.parts[leg] for leg in sk.legs], 0)
    legless[np.ix_(~on_leg, [j for j, x in enumerate(sk.names) if x.startswith(("front_", "back_"))])] = False
    hold = leg_hold(m, sk, b)[:, None]
    T = _heat(m, sk, b, D, legless, L, area)[0]
    # what a leg lets go of goes to the body, not to a tail hanging beside it: the tail keeps at most what it had
    tail = [j for j, x in enumerate(sk.names) if x.startswith("tail")]
    if tail:
        T[:, tail] = np.minimum(T[:, tail], W[:, tail])
        T[T.sum(1) < 1e-9, sk.ix("hips")] = 1.0
        body = [j for j in range(nj) if j not in tail]
        T[:, body] *= ((1 - T[:, tail].sum(1)) / np.maximum(T[:, body].sum(1), 1e-12))[:, None]
    W = hold * W + (1 - hold) * T
    W /= np.maximum(W.sum(1, keepdims=True), 1e-12)
    # the sole goes with the toe bone alone: a paw that is down must not be pulled along by the wrist or hock above
    # it (a blend of the two slid the planted paw forward as the paw rolled off its toes), easing into the blend
    # over the toe joint's own height above it
    for leg, chain in sk.legs.items():
        jt = chain[3]
        ty = sk.pos[jt][1]
        m = b.parts[leg]
        share = np.clip((V[:, 1] - 0.6 * ty) / max(0.6 * ty, 1e-6), 0, 1)[m]
        W[m] = W[m] * share[:, None]
        W[m, jt] += 1 - share
    # at most `top` bones, summing to 1
    order = np.argsort(-W, 1)
    keep = np.zeros_like(W, bool)
    np.put_along_axis(keep, order[:, :top], True, 1)
    W = np.where(keep, W, 0)
    W[W < 0.01] = 0
    s = W.sum(1)
    W[s <= 0, :] = 0
    W[s <= 0, near[s <= 0]] = 1.0
    W /= W.sum(1, keepdims=True)
    rep = {"bones_used": int((W.max(0) > 0).sum()), "max_per_spot": int((W > 0).sum(1).max()),
           "nearest_only_spots": int((s <= 0).sum())}
    return W, rep
