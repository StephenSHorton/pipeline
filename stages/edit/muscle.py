"""Skin weights with muscle under them, for any four-legged rig of skeleton.py.

`skin(...)` fills the animal with soft tissue (muscle_tissue.py), poses it by its bones at moments of the clips given and
in a fixed set of poses (muscle_poses.py), and finds the weights on those same bones, at most four a spot, whose plain
blend comes nearest the skin over that tissue (muscle_fit.py), pushed clear of the body where it would go in
(muscle_contact.py). The outer skin of a fore leg goes with the leg from the middle of the upper arm down, and the flank,
chest and breast round it give way (docs/decisions.md D62). No single edge is left to take the whole stretch between a leg
and the trunk, and the lower leg is fitted too, from its own bones (D78). A triangle that is ruined all the same is mended by
itself (muscle_mend.py, D80). A few moments of the big ready-made moves (moves.py) are fitted to as well, lightly, and the skin of the neck, tail and
ears where those tear it; the walk and the trot come first (D85). At last all weights move together on what those moves crush and draw out (muscle_ease.py, D87).
Nothing is added to the file: no bones, no shapes, nothing an engine must know about.

When the tissue cannot be made, does not settle, or gives a worse skin in the clips than the weights it began from (the
fixed poses are fitted to but not judged), the plain rule is used: the outer skin of the thigh and upper fore leg goes with its bone and the rest relaxes round it; and when that is
no better either, the weights it began from. The answer says which was used and why. The same input gives the same weights: there is no chance in it and no clock.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

import muscle_geom as G
import muscle_poses as PO
import muscle_tissue as TS
from muscle_contact import AT, Finder
from muscle_ease import Ease, around
from muscle_fit import Fit, blend
from muscle_mend import Mend

SOFT = ("tail", "head", "jaw", "ear_l", "ear_r")    # the parts that keep the weights they came with
NECK = 0.3           # so does skin that follows the neck or head more than this, but for the breast (BREAST): the throat folds
                     # when the head goes down
ROOT = 2             # the skin of a tail's root is fitted all the same, this many spots deep, where it meets fitted skin of the legs or trunk
OWN = 0.95           # and follows the tail less than this: kept, all the way from the tail to a leg opened in one ring of triangles
LOW = 0.62           # below this share of its elbow's or stifle's height a leg has no tissue: its skin keeps the shape it had,
SHANK = 1.0          # held to it this firmly, and finds new weights among the leg's own bones only,
SOLE = 1.2           # down to this many heights of the toe's joint; the foot under it keeps the weights it came with
HOLD = 6.0           # how firmly the skin stays on the muscle, against keeping its own shape
SLIDE = 0.15         # the share of that along the surface: skin slides over muscle
LOOSE = 0.3          # where the muscle's surface is strained this much, the skin holds to it half as firmly: loose skin
OUTER = {"back": 5.0, "front": 0.7}   # held this much more: the outside of the thigh and upper fore leg, where muscle shows
FIRM = 0.1           # below the elbow and stifle the skin keeps its own shape more than it follows the muscle's
SHARP = 3.0          # how much more a badly stretched edge counts than a slightly stretched one
LIMIT = 8.0          # how hard an edge is pulled back once it is past these shares of its rest length, a short edge as hard as
WITHIN = (0.75, 1.3)   # a long one: SHARP alone lets one edge take the whole difference between a leg and the trunk
TURN = 6.0           # and an edge of a triangle about to turn over
TIED = 8.0           # the plain rule: how firmly the outside of an upper leg goes with its bone
ROUNDS = (None, 4, 4, 4)     # how many bones a spot may keep, round after round of looking for buried skin: those whose loss
                     # changes the skin least, not the heaviest (neighbours then kept different bones, and the edge between tore)
PRESS = 8.0          # how hard skin found inside the body is pushed out; much more pinches the leg
GAP = 0.002          # and how far, as a share of the height
TORN = (0.55, 1.8)   # skin with no part in all this (neck, tail, ears, toes) is fitted where the weights it came with stretch it past these,
AROUND = 2           # this many spots round,
HANG = 2.0           # and held this firmly to where they put it: less, and the neck's base gets corners when the head goes down,
STAND = 0.7          # but for the sole, below this many heights of the toe's joint: what stands on the ground does not move
FACE = (0.15, 0.6)   # nor the face: this far along the head's bone, and led by the skull's bones more than this
PICKS = 12           # how many moments of the ready-made moves, those least like the walk, the trot and each other,
BIG = 0.07           # and how much they count together, beside the walk's and the trot's 1 - FIXED and the fixed poses' FIXED: more helps them
                     # hardly at all, for the folds are what they are, and costs the trot
RINGS = 2            # at the end all weights are eased together for those moves (muscle_ease.py): a spot may take the bones of the skin this many spots round it,
RATES = (0.02,) * 3  # how large the first steps are, round after round: it settles in the nearest of many valleys, a deep one or not, mostly by which bones it
                     # let go of first. So each round sets out from the best so far with all its bones to choose from again,
GAINS = 0.97         # as long as the last one brought the cost under this share of the best before it
SAME = 0.05          # how much more of the skin the walk or the trot may leave badly stretched for it, as a share of what it was,
UNDER = (0.1, 1.25)  # how much more skin may be buried in them (share of the height squared, in 1/10,000), and how many times as much where a tail lies
                     # against the legs: it hangs there, and swings a little into them before this too; no picture shows a little more or less of that
FIXED = 0.35         # how much the fixed poses count together, beside the clips
MOST = 4000          # triangles: past this the time runs towards the twenty minutes the app waits (docs/decisions.md D62)
MOVED = 2500         # and past this only the walk and the trot are fitted to: with the big moves 4,000 took thirteen minutes on a busy Mac
LEG = (1.0, 6.0)     # the outer skin of a fore leg does not slide: how firmly it stays on the muscle, upper arm and forearm
WIDE = 2.0           # how far round an upper fore leg the trunk's skin gives way for it, in lengths of that bone
BREAST = 1.3         # and how far round it skin that follows the neck does too: the breast, not the throat
LAX = 0.15           # the trunk's skin round it, below the shoulder, is held to the muscle only this much of the rest
SPOILT = 0.05        # a skin is refused when it leaves this much more of any one lower leg badly stretched than the weights it began from
KEEP = 2e-3          # a slight pull to the weights it began from, where nothing else decides
CALM = 200.0         # and up to this much more of it on the breast, the more the neck led the skin there


@dataclass
class Skin:
    weights: np.ndarray              # (spots, bones), at most four a spot, each row summing to 1
    used: str                        # "muscle", "tied" (the plain rule) or "base" (the weights it was given)
    why: str = ""                    # why it is not muscle
    report: dict = field(default_factory=dict)


@dataclass
class _Job:
    """What every step needs: the mesh, the skeleton, the poses and what the plain weights make of them."""
    m: object
    sk: object
    parts: dict
    base: np.ndarray
    Pw: np.ndarray
    Qw: np.ndarray
    share: np.ndarray                # (poses,) how much each counts
    clips: int                       # how many of the poses are moments of the clips
    ends: list                       # where each clip's moments end
    big: tuple                       # from which pose to which the moves' moments are
    free: np.ndarray                 # (spots,) weights to find
    allow: np.ndarray                # (spots, bones) which bones each may take
    torn: np.ndarray                 # (spots,) of the skin that is otherwise kept, what the weights it came with tear in some pose (none without big moves)
    left: np.ndarray                 # (spots,) no tissue under these
    shank: np.ndarray                # (spots,) of those, the lower leg's, whose weights are still found
    arm: np.ndarray                  # (spots,) how much each is the outer skin of a fore leg, below the middle of its upper arm
    firm: np.ndarray                 # (spots,) how firmly that skin is held
    calm: np.ndarray                 # (spots,) how much each is breast skin that the neck led
    beside: np.ndarray               # (spots,) how much each is the trunk's skin round a fore leg, below the shoulder
    legs: dict                       # leg -> how far up its upper bone each spot is, how far outside it, how far along
    R: np.ndarray = None
    plain: np.ndarray = None         # (poses, spots, 3) the skin of the base weights
    look: Finder = None              # over the skin round the leg tops
    lower: dict = field(default_factory=dict)      # leg -> the triangles of its fitted lower part that look leaves out


def _job(m, parts, sk, clips, base, moves=()) -> _Job:
    V, names = m.V, sk.names
    Pw, Qw = PO.fixed(sk)
    share, n, ends = np.full(len(Pw), 1 / len(Pw)), 0, []
    if clips:
        Pc, Qc = PO.moments(clips)
        n, ends = len(Pc), np.cumsum([len(PO.moments([c])[0]) for c in clips]).tolist()
        share = np.r_[np.full(n, (1 - FIXED) / n), share * FIXED]
        Pw, Qw = np.concatenate([Pc, Pw]), np.concatenate([Qc, Qw])
    if len(moves):
        Pm, Qm = PO.furthest(sk, moves, Qw, PICKS)
        ends.append(n + len(Pm))
        share = np.r_[share[:n], np.full(len(Pm), BIG / len(Pm)), share[n:]]
        Pw, Qw = np.concatenate([Pw[:n], Pm, Pw[n:]]), np.concatenate([Qw[:n], Qm, Qw[n:]])
    tail = [j for j, x in enumerate(names) if x.startswith("tail")]
    soft = np.any([parts[k] for k in SOFT if k in parts] or [np.zeros(len(V), bool)], 0)
    soft = soft | (base[:, tail].sum(1) > 0.5)
    neck = [names.index(x) for x in ("neck_1", "neck_2", "head", "jaw") if x in names]    # kept where a spot has some
    follows = base[:, tail].sum(1)
    root = soft & (follows > 0.5) & (follows < OWN)
    high = base[:, neck].sum(1) > NECK
    low, shank = np.zeros(len(V), bool), np.zeros(len(V), bool)
    for leg, ch in sk.legs.items():
        under = V[:, 1] < LOW * sk.pos[ch[1]][1]
        low |= (parts[leg] | (base[:, ch[1:]].sum(1) > 0.9)) & under
        shank |= parts[leg] & under & (V[:, 1] > SOLE * sk.pos[ch[3]][1])
    mid = middle(sk, V[:, 2])
    allow = np.zeros((len(V), len(names)), bool)
    allow[:, [sk.ix(x) for x in ("hips", "spine_1", "spine_2", "chest")]] = True
    allow[:, neck] = base[:, neck] > 0.02
    allow[:, tail] = base[:, tail] > 0.02      # and the tail: skin beside it that let go of it tore from the tail's own, which is kept
    legs, near = {}, np.zeros(len(V), bool)
    arm, hold, beside, calm = (np.zeros(len(V)) for _ in range(4))
    hind = [leg for leg in sk.legs if leg.startswith("back")]
    back = np.any([parts[leg] for leg in hind], 0) | (base[:, [j for leg in hind for j in sk.legs[leg]]].sum(1) > 0.02)
    fore = np.any([parts[leg] for leg in sk.legs if leg not in hind], 0)
    for leg, ch in sk.legs.items():
        r, k = sk.pos[ch[0]], sk.pos[ch[1]]
        side = 1.0 if leg.endswith("_l") else -1.0
        size = float(np.linalg.norm(r - k))
        u = ((V - k) @ (r - k)) / size ** 2
        on = k + np.clip(u, 0, 1)[:, None] * (r - k)
        along = np.abs(V[:, 2] - on[:, 2]) / size
        legs[leg] = (u, side * (V[:, 0] - on[:, 0]), along)
        # a spot on the trunk takes the bones of a leg on its own side, one near the middle line none
        apart = side * (V[:, 0] - mid) > 0.12 * abs(r[0] - middle(sk, r[2]))
        mine = parts[leg] | (apart & (along < 1.0) & (u < 1.9))
        blade = sk.parent[ch[0]]
        blade = [blade] if "shoulder" in names[blade] else []
        allow[np.ix_(mine, list(ch[:3]) + blade)] = True
        near |= (along < 1.05) & (u > -0.6) & (u < 1.9)
        if leg.startswith("front"):
            outer, lower = _arm(V, parts[leg], r, k, sk.pos[ch[2]], side, mid)
            arm, hold = np.maximum(arm, outer), np.maximum(hold, outer * (LEG[0] + (LEG[1] - LEG[0]) * lower))
            # the flank and chest beside the leg give way for it
            d = G.seg_dist(V, r, k) / size
            wide = (d < WIDE) & ~back
            near |= wide
            beside = np.maximum(beside, wide * np.clip((1.0 - u) / 0.3, 0, 1))
            allow[np.ix_(wide & apart, list(ch[:2]) + blade)] = True
            # and so does the breast: it goes along with the neck, but does not nod with the head; no leg follows the neck
            breast = wide & (d < BREAST)
            high &= ~breast
            calm = np.maximum(calm, breast * (1 - outer) * np.clip((base[:, neck].sum(1) / NECK - 0.5) / 0.5, 0, 1))
            allow[np.ix_(breast & ~fore, [i for i in neck if names[i].startswith("neck")])] = True
            allow[np.ix_(breast & (V[:, 1] < r[1]), [i for i in neck if not names[i].startswith("neck")])] = False
    free = near & ~soft & ~low & ~high
    for _ in range(ROOT):
        by = np.zeros(len(V), bool)
        by[m.T[free[m.T].any(1)]] = True
        free |= root & by & near & ~low & ~high
    allow[~free] = False
    shank &= ~soft
    for leg, ch in sk.legs.items():
        allow[np.ix_(shank & parts[leg], ch)] = True
    R = G.quat_mat(Qw)
    plain = blend(V, base, sk.pos, Pw, R)
    sole = np.zeros(len(V), bool)
    for leg, ch in sk.legs.items():
        sole |= parts[leg] & (V[:, 1] < STAND * sk.pos[ch[3]][1])
    torn, takes = np.zeros(len(V), bool), allow.copy()
    if len(moves):
        torn, takes = _torn(m, base, plain, free | shank, sole | _face(V, sk, base))
    legs_own = [j for ch in sk.legs.values() for j in ch]
    takes[:, legs_own] &= base[:, legs_own] > 0.02                                       # a tail beside a leg must not begin to walk with it
    allow[torn] = takes[torn]
    j = _Job(m, sk, parts, base, Pw, Qw, share, n, ends, (n, ends[-1] if len(moves) else n), free | shank | torn, allow, torn, soft | low, shank, arm, hold, calm, beside * (1 - arm), legs)
    j.R, j.plain = R, plain
    top = free[m.T].any(1)
    j.look = Finder(V, m.T, top, m.height)
    j.lower = {leg: np.where((shank & parts[leg])[m.T].any(1) & ~top)[0] for leg in sk.legs}
    return j


def _torn(m, base, plain, fitted, sole):
    """(spots,) the skin that keeps its weights but should not: what stands near a triangle they tear; and the bones each spot may take,
    those of the skin round it."""
    s = G.stretches(m.V, m.T, plain)
    bad = (s[..., 0].max(0) > TORN[1]) | (s[..., 1].min(0) < TORN[0])
    near, has = np.zeros(len(m.V), bool), base > 0.02
    near[m.T[bad]] = True
    for k in range(AROUND):
        by, more = near.copy(), has.copy()
        for a in range(3):
            by[m.T[near[m.T].any(1), a]] = True
            np.logical_or.at(more, m.T[:, a], has[m.T].any(1))
        near, has = by, more
    return near & ~fitted & ~sole, has


def _face(V, sk, base):
    """(spots,) the skin on the skull, from a little before the head's joint on: a cheek or a chin that begins to follow the neck squeezes the
    face as the head goes down, and no measure of single triangles sees it."""
    k = sk.ix("head")
    a = sk.tip[k] - sk.pos[k]
    skull = [j for j, x in enumerate(sk.names) if x.startswith(("head", "jaw", "ear"))]
    return ((V - sk.pos[k]) @ a > FACE[0] * (a @ a)) & (base[:, skull].sum(1) > FACE[1])


def _arm(V, part, shoulder, elbow, wrist, side, mid):
    """(spots,) 1 on the outer skin of a fore leg from half way up the upper arm down, 0 at the shoulder, on the trunk and
    between the legs; and (spots,) how much the forearm's each is."""
    size, a = np.linalg.norm(shoulder - elbow), wrist - elbow
    u, t = ((V - elbow) @ (shoulder - elbow)) / size ** 2, ((V - elbow) @ a) / (a @ a)
    ring = part & (t > 0.25) & (t < 0.85)
    if not ring.any():
        return np.zeros(len(V)), np.zeros(len(V))
    x0, half = (V[ring, 0].min() + V[ring, 0].max()) / 2, np.ptp(V[ring, 0]) / 2
    on = elbow + np.clip(u, 0, 1)[:, None] * (shoulder - elbow)
    up = np.clip((0.75 - u) / 0.35, 0, 1) * np.clip((0.55 - np.abs(V[:, 2] - on[:, 2]) / size) / 0.2, 0, 1)
    down = np.where(part | (np.linalg.norm(V - elbow - np.clip(t, 0, 1)[:, None] * a, axis=1) < 0.45 * np.linalg.norm(a)), 1.0, 0.0)
    return (np.where(t > 0.2, down, up) * (side * (V[:, 0] - x0) > -0.6 * half) * (side * (V[:, 0] - mid) > 0),
            np.clip((t - 0.1) / 0.2, 0, 1))


def middle(sk, z):
    return TS.middle(sk.pos[sk.ix("hips")], sk.pos[sk.ix("chest")], z)


def tissue_skin(j: _Job):
    """The skin the muscle gives in every pose, how firmly each spot is held to it, and the tissue's own report."""
    m = j.m
    t = TS.build(m.V, m.T, j.sk, j.left, j.base, m.height)
    n = len(t.spots)

    def apart(x):
        """How far the tissue's skin has to move so that none is buried; the parts without tissue stand as they are."""
        whole = j.plain.copy()
        whole[:, t.spots] = x[:, :n]
        out = np.zeros_like(x)
        out[:, :n] = j.look.apart(whole, GAP * m.height)[:, t.spots]
        return out

    X, note = TS.solve(t, j.sk, j.Pw, j.Qw, apart)
    goal = j.plain.copy()
    kept = j.left[t.spots] | ~t.bound
    goal[:, t.spots] = np.where(kept[None, :, None], goal[:, t.spots], X[:, :n])
    outer, shank = np.zeros(len(m.V)), np.zeros(len(m.V))
    for leg, (u, out, along) in j.legs.items():
        outer = np.maximum(outer, OUTER[leg.split("_")[0]] * np.clip((u + 0.1) / 0.2, 0, 1) * np.clip((1.05 - u) / 0.3, 0, 1)
                           * np.clip((0.5 - along) / 0.15, 0, 1) * (out > 0))
        shank = np.maximum(shank, j.parts[leg] * np.clip((0.1 - u) / 0.3, 0, 1))
    under = np.zeros(len(m.V))
    under[t.spots[~kept]] = 1
    # where the tissue's own skin still lies in the body, and the skin over that place, nothing is asked for
    lost = np.zeros(goal.shape[:2], bool)
    f, a, _, b, *_ = j.look.find(goal)
    for k in range(3):
        lost[f, m.T[a, k]] = lost[f, m.T[b, k]] = True
    loose = 1 / (1 + (_strain(m, goal) / LOOSE) ** 2)
    firm = HOLD * under * j.free * ~lost * ((loose + outer) * (1 - shank) + FIRM * shank)
    # a fore leg's own skin goes with it; the trunk's beside it gives way
    return goal, firm * (1 - j.arm) * (1 - (1 - LAX) * j.beside) + under * j.free * j.firm + SHANK * j.shank + HANG * j.torn, note


def tied_skin(j: _Job):
    """The plain rule: the outside of each upper leg goes with its bone, the lower leg stays as it was; no
    other spot is asked for anything."""
    goal, on = j.plain.copy(), np.zeros(len(j.m.V))
    for leg, (u, out, along) in j.legs.items():
        k = (u > 0.1) & (u < 0.75) & (out > 0) & (along < 0.35) & j.free
        b = j.sk.legs[leg][0]
        goal[:, k] = np.einsum("fab,vb->fva", j.R[:, b], j.m.V[k] - j.sk.pos[b]) + j.Pw[:, None, b]
        on[k] = TIED
    on[j.shank], on[j.torn] = SHANK, HANG
    return goal, np.tile(on, (len(j.Pw), 1))


def weights_for(j: _Job, goal, on, slide) -> np.ndarray:
    """The weights nearest that skin, brought down to four a spot while skin found in the body is pushed out."""
    L, area = j.m.laplacian()
    f = Fit(j.m.V, j.m.T, L, area, j.sk.pos, j.Pw, j.R, j.base, j.free, j.allow, j.share, 1 + CALM * j.calm)
    f.sharp, f.turned, f.limit, f.within = SHARP, TURN, LIMIT, WITHIN
    N = np.stack([G.normals(x, j.m.T) for x in goal])
    f.sweep(goal, N, on, slide, KEEP, 12)
    for most in ROUNDS:
        f.contacts(j.look.find(f.X), PRESS, GAP * j.m.height)
        if most:
            f.sweep(goal, N, on, slide, KEEP, 2, most=most)
        f.sweep(goal, N, on, slide, KEEP, 8)
    return f.weights()


def mended(j: _Job, W, moves: bool = False) -> tuple[np.ndarray, dict]:
    """Those weights with the triangles they ruin, anywhere on the fitted skin, mended (muscle_mend.py), and how many there were: in the
    clips and the fixed poses, or with `moves` in the big moves too, where the clips' own triangles may lose nothing past what a mend is for."""
    k = np.arange(len(j.Pw))
    if not moves:
        k = k[(k < j.big[0]) | (k >= j.big[1])]
    ends = [0, *[e for e in j.ends if moves or e <= j.big[0]], len(k)]
    m = Mend(j.m.V, j.m.T, j.m.height, j.sk.pos, j.Pw[k], j.R[k], W, j.free, j.allow, [slice(a, b) for a, b in zip(ends, ends[1:])],
             Finder(j.m.V, j.m.T, j.free[j.m.T].any(1), j.m.height), j.arm, first=len(ends) - 3 if moves else 0)
    note = m.run()
    return m.W, note


def eased(j: _Job, W, clips, moves) -> tuple[np.ndarray, dict]:
    """Those weights with every triangle's width looked after in all the clips at once (muscle_ease.py). The sole and the face stay as they are. They are
    kept when the moves have fewer ruined triangles for it and the clips and the fixed poses lose nothing; `tried` says what was wrong with any that were not."""
    m, sk = j.m, j.sk
    sole, lower = (np.any([j.parts[leg] & (m.V[:, 1] < top * sk.pos[ch[i]][1]) for leg, ch in sk.legs.items()], 0) for i, top in ((3, STAND), (1, LOW)))
    allow = around(m.T, W > 0.02, RINGS)
    allow[:, ~sk.deform] = False
    own, legs_own = W > 0.02, [i for ch in sk.legs.values() for i in ch]
    soft = np.any([j.parts[k] for k in SOFT if k in j.parts] or [np.zeros(len(W), bool)], 0)
    allow[np.ix_(soft, legs_own)] &= own[np.ix_(soft, legs_own)]                         # a tail or an ear beside a leg must not begin to walk with it,
    for leg, ch in sk.legs.items():                                                      # nor one leg with another
        others = [i for i in legs_own if i not in ch]
        allow[np.ix_(j.parts[leg], others)] &= own[np.ix_(j.parts[leg], others)]
    turned = lambda sets: [(P, G.quat_mat(q)) for P, q in sets]
    sets = turned(clips), turned(moves), [(j.Pw[j.big[1]:], j.R[j.big[1]:])]
    e = Ease(m.V, m.T, m.height, sk.pos, *sets, W, ~sole & ~_face(m.V, sk, W), allow, lower, j.arm, _core(j))
    tail = (W[:, [i for i, x in enumerate(sk.names) if x.startswith("tail")]].sum(1) > 0.5)[m.T].any(1)

    def look(W):
        """Over every key: the ruined triangles of the clips, the moves and the fixed poses; the share of each clip's skin badly
        stretched; the skin buried at the moments judge() looks at, without what a tail and another part bury of each other, and that."""
        ruins, bad = [0, 0, 0], []
        for i, those in enumerate(sets):
            for P, R in those:
                s = G.stretches(m.V, m.T, blend(m.V, W, sk.pos, P, R))
                ruins[i] += int(((s[..., 0] > G.RUINED[1]) | (s[..., 1] < G.RUINED[0])).any(0).sum())
                if not i:
                    bad.append(float((((s[..., 0] > 1.5) | (s[..., 1] < 0.67)) @ (j.look.area / j.look.area.sum())).mean()))
        k = slice(0, j.clips or len(j.Pw))
        found = j.look.find(blend(m.V, W, sk.pos, j.Pw[k], j.R[k]))
        by = tail[found[1]] | tail[found[3]]
        size = j.look.area[found[1]] / len(AT) / k.stop / m.height ** 2 * 1e4
        return dict(ruined=ruins, bad=bad, buried=[round(float(size[x].sum()), 2) for x in (~by, by)])

    was, tried, best, kept = look(W), [], None, None
    for rate in RATES:
        new, note = e.run(rate, None if best is None else best[0])
        if not np.isfinite(new).all():
            tried.append("not a number")
            break
        gains = best is None or note["cost"] < GAINS * best[1]
        if best is None or note["cost"] < best[1]:
            best = new, note["cost"]
        now = look(new)
        note |= dict(rate=rate, ruined_before=was["ruined"], ruined=now["ruined"], buried_before=was["buried"], buried=now["buried"])
        why = [x for x, no in (
            (f"ruined {now['ruined']} triangles (clips, moves, fixed poses) against {was['ruined']}",
             now["ruined"][1] >= was["ruined"][1] or any(now["ruined"][i] > was["ruined"][i] for i in (0, 2))),
            ("stretched more of a clip's skin", any(b > (1 + SAME) * a + 5e-4 for a, b in zip(was["bad"], now["bad"]))),
            (f"buried {now['buried']} (the body, a tail) against {was['buried']}",
             now["buried"][0] > was["buried"][0] + UNDER[0] or now["buried"][1] > max(UNDER[1] * was["buried"][1], UNDER[0]))) if no]
        if why:
            tried.append("; ".join(why))
        elif kept is None or (now["ruined"][1], note["cost"]) < (kept[1]["ruined"][1], kept[1]["cost"]):
            kept = new, note
        if not gains:
            break
    if kept is not None:
        return kept[0], kept[1] | dict(tried=tried)
    return W, dict(left_out=True, tried=tried, ruined_before=was["ruined"], buried_before=was["buried"])


def _core(j: _Job):
    """(spots,) the leg bone that each spot of a leg lies round, -1 elsewhere, and (spots, 3) which way is out from it."""
    V, pos = j.m.V, j.sk.pos
    bone, out, near = np.full(len(V), -1), np.zeros((len(V), 3)), np.full(len(V), np.inf)
    for leg, ch in j.sk.legs.items():
        for b, to in zip(ch, ch[1:]):
            a = pos[to] - pos[b]
            way = V - pos[b] - np.clip((V - pos[b]) @ a / max(a @ a, 1e-12), 0, 1)[:, None] * a
            d = np.linalg.norm(way, axis=1)
            k = j.parts[leg] & (d < near) & (d > 1e-9)
            bone[k], out[k], near[k] = b, way[k] / d[k, None], d[k]
    return bone, out


def judge(j: _Job, W, k: slice | None = None) -> dict:
    """What a skin does at the moments of the clips (of the fixed poses when there are none; or at the poses k): the share of the skin round
    the leg tops stretched over 1.5 times or under 0.67, skin buried (share of the height squared, in 1/10,000), and the
    most triangles turned over at once. `lower` is the share stretched of each leg's lower part, by itself: beside the leg tops'
    gain a spoiled lower leg would not show. `ruined` counts the single triangles that collapse or shear, anywhere on the model:
    one is too little skin to show in any of these shares, and its edges may hardly change (D80); `narrowest` and `widest` are the worst."""
    k = k or slice(0, j.clips or len(j.Pw))
    T = j.m.T[j.look.look]
    X = blend(j.m.V, W, j.sk.pos, j.Pw[k], j.R[k])
    s = G.stretches(j.m.V, T, X)
    torn = lambda s, a: round(float((((s[..., 0] > 1.5) | (s[..., 1] < 0.67)) @ (a / max(a.sum(), 1e-12))).mean()), 4)
    n0 = np.cross(j.m.V[T[:, 1]] - j.m.V[T[:, 0]], j.m.V[T[:, 2]] - j.m.V[T[:, 0]])
    n = np.cross(X[:, T[:, 1]] - X[:, T[:, 0]], X[:, T[:, 2]] - X[:, T[:, 0]])
    a, b = np.linalg.norm(n0, axis=1), np.linalg.norm(n, axis=2)
    over = ((n * n0).sum(2) < -0.5 * a * b) & (a > np.percentile(a, 10))
    bad, wide, narrow, _ = G.ruined(j.m.V, j.m.T, X, j.m.height)
    return dict(stretched=torn(s, a), ruined=len(bad), narrowest=round(float(narrow.min()), 2), widest=round(float(wide.max()), 2),
                buried=round(float(j.look.buried(j.look.find(X), len(X)).mean() / j.m.height ** 2 * 1e4), 2),
                turned_over=int(over.sum(1).max()),
                lower={leg: torn(G.stretches(j.m.V, j.m.T[t], X), j.look.area[t]) for leg, t in j.lower.items()})


def _strain(m, X):
    """(poses, spots) how far the skin round each spot is from its rest shape."""
    e = np.sqrt(((G.stretches(m.V, m.T, X) - 1) ** 2).sum(2))
    a = np.linalg.norm(np.cross(m.V[m.T[:, 1]] - m.V[m.T[:, 0]], m.V[m.T[:, 2]] - m.V[m.T[:, 0]]), axis=1)
    top, bot = np.zeros((len(m.V), len(X))), np.zeros(len(m.V))
    for k in range(3):
        np.add.at(top, m.T[:, k], (e * a).T)
        np.add.at(bot, m.T[:, k], a)
    return (top / np.maximum(bot, 1e-12)[:, None]).T


def worse(now: dict, first: dict) -> bool:
    """More skin buried, or more stretched; a third more stretched is still better when half the buried skin came out.
    And one lower leg spoiled (SPOILT), or more single triangles ruined than before, whatever the leg tops gained."""
    if now["ruined"] > first["ruined"]:
        return True
    if any(now["lower"][leg] > was + SPOILT for leg, was in first["lower"].items()):
        return True
    room = 1.33 if first["buried"] > 1 and now["buried"] < 0.5 * first["buried"] else 1.0
    return now["buried"] > first["buried"] + 0.5 or now["stretched"] > room * first["stretched"]


def skin(m, parts, sk, clips, base, muscle: bool = True, moves=()) -> Skin:
    """m: the welded mesh (mesh.Mesh). parts: body.read's part masks over its spots. sk: the skeleton, joints at rest.
    clips: (joint places (frames, bones, 3), turns (frames, bones, 4)) of each clip, in the model's space; may be empty.
    base: (spots, bones) weights to begin from (skin.weights), kept on the head, tail and feet.
    moves: clips too, big ones (moves.py), of which a few moments are fitted to beside those.
    muscle: False goes straight to the plain rule."""
    clock = time.process_time()
    if len(m.T) > MOST:
        return Skin(base, "base", f"the model has {len(m.T)} triangles and the muscle is made for at most {MOST}")
    whys, rep = [] if muscle else ["the plain rule was asked for"], {}

    def made(name, make) -> np.ndarray | None:
        """The weights make() gives when they are better than the first ones; else None, and why."""
        try:
            W = make()
            if isinstance(W, str):
                whys.append(W)
                return None
            now = judge(j, W)
        except (np.linalg.LinAlgError, ValueError, IndexError, RuntimeError, MemoryError) as e:     # Qhull's is a RuntimeError
            whys.append(f"the {name} skin could not be made ({type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''})")
            return None
        rep[name] = now
        ruins = now["ruined"] > first["ruined"]                # not yet a reason: the mends are for that
        if not np.isfinite(W).all() or worse(now | {"ruined": 0}, first):
            whys.append(f"the {name} skin was worse than the one before ({now} against {first})")
            return None
        better, rep["mended"] = mended(j, W)
        after = judge(j, better)
        # the mends are left out then, not the skin. A mend may put the triangle beside it just past the count's limit: only against first
        if worse(after | {"ruined": min(after["ruined"], now["ruined"])}, now) or worse(after, first):
            rep["mended"]["left_out"] = True
            if ruins:
                whys.append(f"the {name} skin ruined more triangles than the one before ({now} against {first})")
            return None if ruins else W
        rep[name] = after
        if j.big[1] > j.big[0]:                                # and the big moves' own, for as long as the clips lose nothing by it
            more, rep["mended_moves"] = mended(j, better, True)
            last = judge(j, more)
            if worse(last, first) or last["ruined"] > after["ruined"]:
                rep["mended_moves"]["left_out"] = True
            else:
                rep[name], better = last, more
        return better

    def tissue():
        goal, on, note = tissue_skin(j)
        rep["tissue"] = note
        if not np.isfinite(goal).all() or note["last_step"] > 0.02:
            return "the muscle did not settle"
        if note["inverted_worst"] > 0.01 * note["cells"]:
            return f"{note['inverted_worst']} of the muscle's {note['cells']} cells turned inside out"
        return weights_for(j, goal, on, SLIDE + (1 - SLIDE) * j.arm)

    used, W = "base", base
    try:
        j = _job(m, parts, sk, clips, base, moves)
        if not j.free.any():
            raise ValueError("no skin round the leg tops was found")
        first = judge(j, base)
    except (ValueError, IndexError, MemoryError) as e:
        return Skin(base, "base", f"the skin could not be posed ({type(e).__name__}: {e})")
    rep.update(poses=len(j.Pw), spots=int(j.free.sum()), before=first)
    if j.big[1] > j.big[0]:
        rep["moves_before"] = judge(j, base, slice(*j.big))
    for name, make in ([("muscle", tissue)] if muscle else []) + [("tied", lambda: weights_for(j, *tied_skin(j), 1.0))]:
        found = made(name, make)
        if found is not None:
            used, W = name, found
            break
    if "moves_before" in rep:
        try:
            W, rep["eased"] = eased(j, W, clips, moves)
        except (ValueError, IndexError, MemoryError) as e:
            rep["eased"] = dict(left_out=True, tried=[f"could not be made ({type(e).__name__}: {e})"])
        if used != "base" and not rep["eased"].get("left_out"):
            rep[used] = judge(j, W)
        rep["moves"] = judge(j, W, slice(*j.big))
    rep["cpu_seconds"] = round(time.process_time() - clock, 1)
    return Skin(W, used, "" if used == "muscle" else "; ".join(whys), rep)
