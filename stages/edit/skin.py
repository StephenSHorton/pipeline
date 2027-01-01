"""Skin weights by heat diffusion (Baran and Popovic, "Automatic Rigging and Animation of 3D Characters", 2007),
written here on scipy: each bone's weight is the steady temperature when the bone nearest each spot heats it and heat
spreads over the surface. Each body part may only take the bones that belong to it (a leg its own leg's bones, the tail
its tail's, the lower jaw the jaw and head), so a tail lying against a leg or a hanging ear never follows the wrong
bone; heat still flows across the borders, so the bends stay soft. The trunk follows the spine; the outer skin round
each upper leg follows that leg, the belly's middle none (docs/decisions.md D56, D57). At most four bones per spot, as glTF carries.
"""
from __future__ import annotations

import numpy as np
from scipy.sparse import diags
from scipy.sparse.linalg import splu

from body import Body
from mesh import Mesh
from skeleton import Skeleton


# where the trunk's skin follows a leg, as (all of it, none of it): shares of the way from the body's middle out to the
# leg (ACROSS), of the way from the knee up to the leg's own joint (UP), and of half the leg's depth at its top (ALONG)
ACROSS = (0.85, 0.25)
UP = (0.7, 1.5)
ALONG = (0.8, 1.6)
MIDDLE = (0.8, 0.2)  # the same way out as ACROSS, after the evening out: the belly's middle line stays with the body
TAIL_SOFT = 0.05   # of a tail's length: how softly one of its bones hands over to the next
EVEN = 0.08        # of the leg's length: how far that is evened out over the skin


def _ease(x, full, none):
    t = np.clip((x - none) / (full - none), 0, 1)
    return t * t * (3 - 2 * t)


def leg_hold(m: Mesh, sk: Skeleton, b: Body, L, area) -> np.ndarray:
    """(spots, legs): how much of each spot follows each leg. A leg holds itself, and on the trunk the haunch (or
    shoulder) round its upper bone on its own side, so that is seen to swing; not the belly, nor the skin between the
    legs, which two legs would pull opposite ways."""
    V = m.V
    legs = list(sk.legs)
    parts = np.array([b.parts[leg] for leg in legs])
    other = np.any([b.parts[k] for k in b.parts if k not in legs], 0) & ~parts.any(0)
    a, z = sk.pos[sk.ix("hips")], sk.pos[sk.ix("chest")]
    mid = np.interp(V[:, 2], *zip(*sorted([(a[2], a[0]), (z[2], z[0])])))
    out = np.zeros((len(V), len(legs)))
    for i, leg in enumerate(legs):
        root, knee = sk.pos[sk.legs[leg][0]], sk.pos[sk.legs[leg][1]]
        own = parts[i]
        if not own.any():
            continue
        band = own & (V[:, 1] > 0.75 * knee[1])
        half = max(float(np.ptp(V[band if band.sum() > 3 else own, 2])) / 2, 0.05 * knee[1])
        side = 1.0 if leg.endswith("_l") else -1.0
        reach = max(side * float(knee[0] - np.interp(knee[2], *zip(*sorted([(a[2], a[0]), (z[2], z[0])])))), 1e-6)
        across = side * (V[:, 0] - mid) / reach
        u = (V[:, 1] - knee[1]) / max(root[1] - knee[1], 1e-6)
        axis = knee[2] + (root[2] - knee[2]) * np.clip(u, 0, 1)
        h = (_ease(across, *ACROSS) * _ease(u, *UP) * _ease(np.abs(V[:, 2] - axis) / half, *ALONG))
        h[other | (parts.any(0) & ~own)] = 0
        h[own] = 1
        t = (EVEN * knee[1]) ** 2
        h = splu((diags(area) + t * L).tocsc()).solve(area * h)
        h = np.where(own, h, h * _ease(across, *MIDDLE))
        low = own & (V[:, 1] < 0.7 * knee[1])
        h[low] = 1
        h[other | (parts.any(0) & ~own)] = 0
        out[:, i] = np.clip(h, 0, 1)
    return out / np.maximum(out.sum(1, keepdims=True), 1.0)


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


def along_tail(V, W, sk: Skeleton) -> np.ndarray:
    """What the tail holds of each spot, shared out among its bones by how far down the tail the spot is. The heat runs down a tail made of loose
    ribbons (a horse's) and up none of them, so one lock's tip went with the root and the next one's with the third bone: any bend split it."""
    tail = [j for j in sk.chains.get("tail", []) if sk.deform[j]]
    if len(tail) < 2:
        return W
    ends = np.concatenate([[sk.pos[tail[0]]], [sk.tip[j] for j in tail]])
    at = np.r_[0, np.cumsum(np.linalg.norm(np.diff(ends, axis=0), axis=1))]
    D, S = np.zeros((2, len(V), len(tail)))
    for i, (a, e) in enumerate(zip(ends, ends[1:])):
        t = np.clip((V - a) @ (e - a) / max((e - a) @ (e - a), 1e-12), 0, 1)
        D[:, i], S[:, i] = np.linalg.norm(V - a - t[:, None] * (e - a), axis=1), at[i] + t * (at[i + 1] - at[i])
    s = S[np.arange(len(V)), D.argmin(1)]
    past = np.ones((len(V), len(tail) + 1))                                # how far each spot is past the start of each bone, softly
    past[:, 1:-1] = 1 / (1 + np.exp(-(s[:, None] - at[1:-1]) / (TAIL_SOFT * at[-1])))
    past[:, -1] = 0
    W = W.copy()
    W[:, tail] = W[:, tail].sum(1, keepdims=True) * (past[:, :-1] - past[:, 1:])
    return W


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
    # weighed without the leg bones, and each leg's own bones come in only where leg_hold says
    names = sk.names
    legless = A.copy()
    legless[:, [j for j, x in enumerate(names) if x.startswith(("front_", "back_"))]] = False
    for leg, chain in sk.legs.items():                        # a leg's own top fades into the bone it hangs from
        legless[b.parts[leg], sk.parent[chain[0]]] = True
    T = _heat(m, sk, b, D, legless, L, area)[0]
    # what a leg does not hold goes to the body, not to a tail hanging beside it: the tail keeps at most what it had
    tail = [j for j, x in enumerate(names) if x.startswith("tail")]
    if tail:
        T[:, tail] = np.minimum(T[:, tail], W[:, tail])
        T[T.sum(1) < 1e-9, sk.ix("hips")] = 1.0
        body = [j for j in range(nj) if j not in tail]
        T[:, body] *= ((1 - T[:, tail].sum(1)) / np.maximum(T[:, body].sum(1), 1e-12))[:, None]
    hold = leg_hold(m, sk, b, L, area)
    W = (1 - hold.sum(1, keepdims=True)) * T
    for i, (leg, chain) in enumerate(sk.legs.items()):
        mine = np.zeros_like(A)
        up = [sk.parent[chain[0]]] if leg.startswith("front") else []
        mine[:, list(chain) + up] = True
        W += hold[:, i:i + 1] * _heat(m, sk, b, D, mine, L, area)[0]
    W /= np.maximum(W.sum(1, keepdims=True), 1e-12)
    W = along_tail(V, W, sk)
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
