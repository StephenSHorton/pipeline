"""The poses the skin is made for: moments of the clips given, and a fixed set that bends every leg, the neck and the
back about as far as sitting, reaching, folding, grazing and standing at ease do, so the weights suit those clips too.
Every turn is in degrees about the animal's own side axis (+ takes a hanging bone backwards), side to side or round."""
from __future__ import annotations

import numpy as np

import muscle_geom as G

HIND = {"stand": (0, 0, 0), "fold": (-45, 75, -60), "tuck": (-8, 60, -70), "reach": (-35, 15, 10), "push": (30, -12, 10)}
FORE = {"stand": (0, 0, 0, 0), "fold": (-6, -20, -70, 70), "reach": (-10, -35, 5, 15), "push": (12, 28, -20, 10), "tuck": (0, 15, -60, 40)}
# name: (left hind, right hind, left fore, right fore, how far the legs are spread in degrees, neck down, neck round,
# back bent, back round)
POSES = {
    "stand": ("stand", "stand", "stand", "stand", 0, 0, 0, 0, 0),
    "stride left": ("reach", "push", "push", "reach", 0, 0, 0, 4, 4),
    "stride right": ("push", "reach", "reach", "push", 0, 0, 0, 4, -4),
    "folded": ("fold", "fold", "fold", "fold", 0, -10, 0, -4, 0),
    "stretched": ("push", "push", "reach", "reach", 0, -10, 0, 5, 0),
    "sitting": ("tuck", "tuck", "push", "push", 0, -8, 0, -8, 0),
    "spread": ("stand", "reach", "stand", "reach", 12, 10, 20, 0, 6),
    "closed": ("reach", "stand", "reach", "stand", -6, 10, -20, 0, -6),
    "grazing": ("stand", "stand", "tuck", "push", 0, 85, 0, 0, 0),
}


def _turn(axis, deg):
    a = np.radians(deg) / 2
    return np.r_[np.eye(3)[axis] * np.sin(a), np.cos(a)]


def _mul(a, b):
    av, bv = a[:3], b[:3]
    return np.r_[a[3] * bv + b[3] * av + np.cross(av, bv), a[3] * b[3] - av @ bv]


def fixed(sk) -> tuple[np.ndarray, np.ndarray]:
    """(poses, J, 3) joint places and (poses, J, 4) turns of the fixed set for this skeleton."""
    J = len(sk.names)
    order = []
    while len(order) < J:
        order += [j for j in range(J) if j not in order and (sk.parent[j] < 0 or sk.parent[j] in order)]
    Pw, Qw = np.zeros((len(POSES), J, 3)), np.zeros((len(POSES), J, 4))
    for i, (bl, br, fl, fr, spread, neck, look, bend, sway) in enumerate(POSES.values()):
        local = np.tile([0., 0, 0, 1], (J, 1))

        def turn(name, axis, deg):
            if name in sk.names:
                j = sk.names.index(name)
                local[j] = _mul(local[j], _turn(axis, deg))

        for leg, kind in (("back_l", bl), ("back_r", br), ("front_l", fl), ("front_r", fr)):
            if leg not in sk.legs:
                continue
            ch = sk.legs[leg]
            a = HIND[kind] if leg.startswith("back") else FORE[kind]
            line = ch[:3] if len(a) == 3 else [sk.parent[ch[0]]] + list(ch[:3])
            out = 1 if leg.endswith("_l") else -1
            local[ch[0]] = _turn(2, out * spread)
            for j, deg in zip(line, a):
                local[j] = _mul(local[j], _turn(0, deg))
        turn("neck_1", 0, neck * 0.8), turn("neck_2", 0, neck * 0.2)
        turn("neck_1", 1, look * 0.6), turn("neck_2", 1, look * 0.4)
        for name in ("spine_1", "spine_2", "chest"):
            turn(name, 0, bend / 3), turn(name, 1, sway / 3)
        for j in order:
            p = sk.parent[j]
            if p < 0:
                Pw[i, j], Qw[i, j] = sk.pos[j], local[j]
            else:
                Pw[i, j] = Pw[i, p] + G.quat_mat(Qw[i, p]) @ (sk.pos[j] - sk.pos[p])
                Qw[i, j] = _mul(Qw[i, p], local[j])
    return Pw, Qw


def moments(clips, most: int = 14) -> tuple[np.ndarray, np.ndarray]:
    """Evenly spaced moments of each (joint places, turns) clip, at most `most` a clip, put end to end."""
    P, Q = [], []
    for Pw, Qw in clips:
        k = np.unique(np.linspace(0, len(Pw), min(most, len(Pw)), endpoint=False).round().astype(int))
        P.append(Pw[k]), Q.append(Qw[k])
    return np.concatenate(P), np.concatenate(Q)


def furthest(sk, clips, have, most: int) -> tuple[np.ndarray, np.ndarray]:
    """The `most` moments of these clips that are least like the poses there are (have: their turns) and like each other, by how the
    trunk, neck and legs are turned against the hips. The same skeleton gives the same moments."""
    P, Q = (np.concatenate([c[k] for c in clips]) for k in (0, 1))
    hips = sk.names.index("hips")
    use = [j for j, x in enumerate(sk.names) if sk.deform[j] and not x.startswith(("tail", "ear", "jaw", "hips"))]

    def against(q):                                # the turns of the bones in the hips' own frame, as matrices
        R = G.quat_mat(q)
        return np.einsum("fba,fjbc->fjac", R[:, hips], R[:, use]).reshape(len(q), -1)

    A, B = against(Q), against(np.asarray(have))
    far = np.min([((A - b) ** 2).sum(1) for b in B], 0)
    keep = []
    for _ in range(min(most, len(A))):
        keep.append(int(far.argmax()))
        far = np.minimum(far, ((A - A[keep[-1]]) ** 2).sum(1))
    return P[keep], Q[keep]
