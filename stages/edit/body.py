"""Read an animal's body from its own mesh: four legs, the trunk, neck and head, the jaw, the ears and the tail, and
from them its own skeleton. No template skeleton and no model: every joint is placed from this mesh (plus, where it
can say more, the drawn side views, see views.py), with the known front (+Z) and up (+Y) of a Pipeline master and its
feet on y = 0.

How the parts are found. A limb, a tail or an ear is a piece that sticks out: swept from its free end towards the body,
it stays its own piece of surface until it joins the body. So the mesh is swept in one direction (up from the ground
for legs, forward from the back for the tail, down from the top or in from the side for ears), joining spots into
pieces as they are reached, and a piece's end is where it first joins a larger one. That is also why the animal pose
(decisions.md D33) helps: legs apart and a tail clear of them stay their own pieces longer.

Joint heights along a leg are a mix of what the mesh says and a body plan: the knee (elbow or stifle) is where the leg
leaves the body; the wrist or hock and the fetlock or paw come from the plan's shares of that height, unless the
mesh or the drawing shows the hock as a clear bend (the rearmost point of the hind leg's back edge). The shoulder, elbow,
hip and stifle are then put at real proportions inside the flesh, each side by itself (upper_joints).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from mesh import Mesh, inside

HIP_UP = 0.65      # the hip joint, as a share of the way from the stifle up to the top of the rump
LEGS = ("front_l", "front_r", "back_l", "back_r")  # "_l" is the animal's own left: +X when it faces +Z


@dataclass(frozen=True)
class Plan:
    """Where the joints below the knee sit, as shares of the knee's height above the ground."""
    name: str
    wrist: float      # front: wrist (carpus) height / elbow height
    hock: float       # back: hock height / stifle height
    fetlock: float    # paw base or fetlock height / knee height
    toe_fold: float   # how far the foot folds back in swing, radians
    head_share: float  # head length / (nose to chest) when no ears say where the skull ends
    thigh: float      # thigh bone length / shin bone length
    stifle: float     # the standing stifle's inner angle, degrees (180: straight)
    shoulder: float   # the standing shoulder joint's inner angle, degrees


# thigh over shin: pig 18.3 / 16.0 cm (PMC2014752); horse and dog from second-hand figures, so those are less sure. The
# standing angles are picks inside the ranges published for a walk (docs/decisions.md D60)
DIGITIGRADE = Plan("digitigrade", wrist=0.33, hock=0.45, fetlock=0.10, toe_fold=1.0, head_share=0.45,
                   thigh=0.95, stifle=138.0, shoulder=116.0)
UNGULIGRADE = Plan("unguligrade", wrist=0.50, hock=0.58, fetlock=0.17, toe_fold=1.2, head_share=0.5,
                   thigh=1.14, stifle=142.0, shoulder=126.0)
HOOVED = ("horse", "pony", "foal", "donkey", "mule", "zebra", "cow", "bull", "calf", "ox", "cattle", "pig", "piglet",
          "boar", "hog", "sheep", "lamb", "ram", "goat", "deer", "stag", "elk", "moose", "reindeer", "camel", "llama",
          "alpaca", "buffalo", "bison", "yak", "giraffe", "antelope", "gazelle")


def plan_for(words: str | None) -> Plan:
    w = set(re.findall(r"[a-z]+", (words or "").lower()))
    w |= {x[:-1] for x in w if x.endswith("s")}
    return UNGULIGRADE if w & set(HOOVED) else DIGITIGRADE


# ---------------------------------------------------------------------------------------------------- the sweep

class _Sets:
    def __init__(self, n):
        self.p = np.arange(n)
        self.size = np.ones(n, int)

    def find(self, a):
        r = a
        while self.p[r] != r:
            r = self.p[r]
        while self.p[a] != r:
            self.p[a], a = r, self.p[a]
        return r

    def join(self, a, b):
        a, b = self.find(a), self.find(b)
        if a == b:
            return a
        if self.size[a] < self.size[b]:
            a, b = b, a
        self.p[b] = a
        self.size[a] += self.size[b]
        return a


def sweep(m: Mesh, key: np.ndarray, mask: np.ndarray | None = None, big: int = 4):
    """Reach the spots in rising `key` order (only those in mask), joining each to its reached neighbours.

    Returns (pieces, joined): every piece that was its own until it met another piece of at least `big` spots, as
    {root spot: (spots in it just before it joined, key at which it joined or inf)}."""
    n = len(m.V)
    mask = np.ones(n, bool) if mask is None else mask
    nb = [[] for _ in range(n)]
    for a, b in m.edges():
        nb[a].append(b)
        nb[b].append(a)
    order = [i for i in np.argsort(key, kind="stable") if mask[i]]
    s = _Sets(n)
    seen = np.zeros(n, bool)
    members: dict[int, list[int]] = {}
    ended: dict[int, tuple[list[int], float]] = {}
    # spots at the same key are reached together (a voxel-like mesh has whole rings at one height): all of them are
    # placed first, then joined, so a ring is never taken for pieces meeting
    groups = []
    for i in order:
        if groups and abs(key[i] - key[groups[-1][0]]) <= 1e-9:
            groups[-1].append(i)
        else:
            groups.append([i])
    old = np.zeros(n, int)   # per piece: how many of its spots were reached before the current group
    for grp in groups:
        now = set(grp)
        for i in grp:
            seen[i] = True
            members[i] = [i]
        # first the joins inside the group (one ring), then the joins to what was reached before. A piece ends only
        # where two pieces that were there before this group meet: a new ring joining one piece only grows it
        for inner in (True, False):
            for i in grp:
                for j in nb[i]:
                    if not seen[j] or (j in now) != inner:
                        continue
                    a, b = s.find(i), s.find(j)
                    if a == b:
                        continue
                    for x, y in ((a, b), (b, a)):
                        if x not in ended and old[x] >= 3 and old[y] >= big:
                            ended[x] = ([k for k in members[x] if k not in now], float(key[i]))
                    r = s.join(a, b)
                    o = b if r == a else a
                    old[r] = old[a] + old[b]
                    members[r] = members[r] + members.pop(o)
        for i in grp:
            r = s.find(i)
            old[r] = s.size[r]
    for r, mem in members.items():
        if r not in ended:
            ended[r] = (mem, float("inf"))
    return ended


# ---------------------------------------------------------------------------------------------------- the body

@dataclass
class Leg:
    name: str
    spots: np.ndarray           # the free leg, below where it joins the body
    top: float                  # height where it joins the body
    line: np.ndarray            # (k, 3) the leg's centre line, foot to top
    limb: tuple | None = None   # its middle and half its width where it joins the body (limb_at_top)
    joints: dict = field(default_factory=dict)  # root, knee, ankle, toe, tip -> (3,)
    found: dict = field(default_factory=dict)   # which joint came from what: "mesh", "drawing", "plan"


@dataclass
class Body:
    plan: Plan
    height: float
    length: float
    legs: dict
    joints: dict                # name -> (3,) for trunk, neck, head, jaw, ears, tail
    parts: dict                 # part name -> spot mask
    notes: list
    mouth_open: bool = False
    fused_tail: bool = False    # the tail is grown onto the hind legs (cut.py frees it)
    mouth_y: float = 0.0        # where the mouth line meets the front of the muzzle (geometry's guess)
    front_z: float = 0.0        # the chest's depth: the head and neck are in front of it


def _centre_line(V, spots, top, step):
    ys = np.arange(V[spots, 1].min(), top + 1e-9, step)
    pts = []
    for y in ys:
        s = spots[np.abs(V[spots, 1] - y) <= step]
        if len(s):
            c = V[s].mean(0)
            pts.append([c[0], y, c[2]])
    return np.array(pts)


def _at(line, y):
    """The centre line's x and z at height y (clamped to its ends)."""
    return np.array([np.interp(y, line[:, 1], line[:, 0]), y, np.interp(y, line[:, 1], line[:, 2])])


def loop(m: Mesh, at, normal):
    """The closed loop in which a plane cuts the surface round `at`: (its points, the furthest one's distance), or None.
    The same rule as the reducer's own (reduce.rs, Loops::cut), without the reach."""
    at, n = np.asarray(at, float), np.asarray(normal, float) / np.linalg.norm(normal)
    h = (m.V - at) @ n
    up = h >= 0
    T = m.T[up[m.T].any(1) & ~up[m.T].all(1)]
    step = {}
    for t in T:
        rise = fall = None
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            if not up[a] and up[b]:
                rise = (a, b)
            elif up[a] and not up[b]:
                fall = (b, a)
        step[rise] = fall
    e1 = np.cross(n, [1, 0, 0] if abs(n[0]) < 0.6 else [0, 1, 0])
    e1 = e1 / np.linalg.norm(e1)
    e2 = np.cross(n, e1)
    best = None
    while step:
        first, e = next(iter(step.items()))
        path = [first]
        del step[first]
        while e in step:
            path.append(e)
            e = step.pop(e)
        if e != first or len(path) < 3:
            continue
        p = np.array([m.V[a] + (m.V[b] - m.V[a]) * (h[a] / (h[a] - h[b])) for a, b in path])
        x, y = (p - at) @ e1, (p - at) @ e2
        x1, y1 = np.roll(x, -1), np.roll(y, -1)
        if abs(np.arctan2(x * y1 - y * x1, x * x1 + y * y1).sum()) < np.pi:
            continue
        far = float(np.linalg.norm(p - at, axis=1).max())
        if best is None or far > best[1]:
            best = (p, far)
    return best


def half_width(p) -> float:
    """Half the width of a loop, by its length."""
    return float(np.linalg.norm(p - np.roll(p, 1, 0), axis=1).sum() / (2 * np.pi))


def limb_at_top(m: Mesh, L: Leg):
    """(the middle, half the width) of the leg where it joins the body, from the loops in which level planes cut it: they
    hardly change with where a cut's few vertices lie. Followed up from the free leg, and carried on from the last loop that
    is still the leg's own: higher up the plane cuts the trunk too, or no closed loop. None when the leg has no such loop."""
    mid = free = None
    for y in np.linspace(0.6, 1.0, 9) * L.top:
        got = loop(m, _at(L.line, y) if mid is None else [mid[0], y, mid[2]], [0, 1, 0])
        if got is None:
            continue
        half, c = half_width(got[0]), (got[0].min(0) + got[0].max(0)) / 2
        if free is None:
            free = half
        elif half > 1.6 * free or np.linalg.norm((c - mid)[[0, 2]]) > 0.5 * free:
            break
        mid, width = c, half
    return None if mid is None else (np.array([mid[0], L.top, mid[2]]), width)


def find_feet(m: Mesh):
    """The four ground contacts as spot lists, by quarter: the lowest pieces at the bottom of the mesh."""
    V = m.V
    H = m.height
    zmid = None
    for share in (0.02, 0.04, 0.06, 0.1, 0.15):
        mask = V[:, 1] < V[:, 1].min() + share * H
        pieces = [np.array(p) for p, _ in sweep(m, V[:, 1], mask, big=10 ** 9).values()]
        pieces = [p for p in pieces if len(p) >= 2]
        if len(pieces) < 4:
            continue
        c = np.array([V[p].mean(0) for p in pieces])
        zs = np.sort(c[:, 2])
        gaps = np.diff(zs)
        zmid = (zs[np.argmax(gaps)] + zs[np.argmax(gaps) + 1]) / 2
        out = {}
        for leg in LEGS:
            front = leg.startswith("front")
            left = leg.endswith("_l")
            pick = [i for i in range(len(pieces)) if (c[i, 2] > zmid) == front]
            if not pick:
                break
            xm = np.median(c[pick, 0]) if len(pick) > 1 else 0.0
            side = [i for i in pick if (c[i, 0] > xm) == left] or pick
            best = min(side, key=lambda i: V[pieces[i], 1].min() + 0.001 * -len(pieces[i]))
            out[leg] = pieces[best]
        if len(out) == 4 and len({tuple(sorted(v)) for v in out.values()}) == 4:
            return out
    raise ValueError("could not find four feet on the ground: is it a four-legged animal standing on y = 0?")


def pull_in(m: Mesh, p: np.ndarray, toward: np.ndarray, margin: float = 0.3) -> np.ndarray:
    """A joint outside the surface moves towards `toward` (a point inside) until it is in, and `margin` of the rest
    of the way further, so it stays inside as the skin around it bends."""
    if inside(m.V, m.T, [p])[0]:
        return p
    for k in np.linspace(0.1, 1.0, 10):
        if inside(m.V, m.T, [p + k * (toward - p)])[0]:
            return p + (k + margin * (1 - k)) * (toward - p)
    return np.asarray(toward, float)


def nudge_in(m: Mesh, p: np.ndarray, r: float) -> np.ndarray:
    """The nearest point to p inside the surface within r (on a small grid), or p itself (a joint in a thin, curved
    piece such as a tail's ribbon, whose middle line runs outside it)."""
    if inside(m.V, m.T, [p])[0]:
        return p
    g = np.linspace(-r, r, 7)
    off = np.array([[x, y, z] for x in g for y in g for z in g])
    off = off[np.argsort(np.linalg.norm(off, axis=1))]
    for chunk in np.array_split(off, 12):
        ok = inside(m.V, m.T, p + chunk)
        if ok.any():
            return p + chunk[np.argmax(ok)]
    return p


def skin_depth(m: Mesh, P: np.ndarray) -> np.ndarray:
    """How far each point is from the skin: + inside the body, - outside it."""
    P = np.atleast_2d(np.asarray(P, float))
    t = m.V[m.T]
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    ln = np.linalg.norm(n, axis=1)
    t, n = t[ln > 1e-12], n[ln > 1e-12] / ln[ln > 1e-12, None]
    out = np.zeros(len(P))
    for i, p in enumerate(P):
        h = ((p - t[:, 0]) * n).sum(1)
        on = p - h[:, None] * n
        over = np.ones(len(t), bool)
        d = np.full(len(t), np.inf)
        for a, b in ((0, 1), (1, 2), (2, 0)):
            e = t[:, b] - t[:, a]
            over &= (np.cross(e, on - t[:, a]) * n).sum(1) >= 0
            k = np.clip(((p - t[:, a]) * e).sum(1) / (e * e).sum(1), 0, 1)
            d = np.minimum(d, np.linalg.norm(p - t[:, a] - k[:, None] * e, axis=1))
        out[i] = np.where(over, np.abs(h), d).min()
    return np.where(inside(m.V, m.T, P), out, -out)


def into_flesh(m: Mesh, p: np.ndarray, depth: float, reach: float) -> np.ndarray:
    """The point nearest p, within reach, that lies at least `depth` under the skin; where the limb is too thin for that,
    the deepest one."""
    if skin_depth(m, p)[0] >= depth:
        return np.asarray(p, float)
    g = np.linspace(-reach, reach, 9)
    off = np.array([[x, y, z] for x in g for y in g for z in g])
    off = off[np.linalg.norm(off, axis=1) <= reach * 1.0001]
    d = skin_depth(m, p + off)
    ok = d >= depth
    if not ok.any():
        return p + off[np.argmax(d)]
    return p + off[ok][np.argmin(np.linalg.norm(off[ok], axis=1))]


def bend_at(a: np.ndarray, c: np.ndarray, ratio: float, angle: float) -> np.ndarray:
    """Where the joint between a (above) and c (below) lies, in the side plane and in front of the line a-c, when the bone
    above is `ratio` times the bone below and the joint's inner angle is `angle` degrees."""
    v = (c - a)[1:]
    d = float(np.linalg.norm(v))
    low = d / np.sqrt(ratio * ratio + 1 - 2 * ratio * np.cos(np.radians(angle)))
    up = ratio * low
    along = (up * up - low * low + d * d) / (2 * d)
    out = np.array([-v[1], v[0]]) / d
    q = a[1:] + v / d * along + (out if out[1] > 0 else -out) * np.sqrt(max(up * up - along * along, 0.0))
    return np.array([0.0, q[0], q[1]])


STRAY = 0.6         # of the leg's half width: how far from the leg's middle its line may be where it joins the body
HIP_BACK = 0.12     # of the thigh's length: the hip joint sits this much behind where the leg leaves the body
ELBOW_UP = 0.12     # of the upper fore leg's length: the elbow is this much above where the leg leaves the body
ELBOW_BACK = 0.12   # of the same: and this much further back
FLESH = 0.55        # of the leg's half width at its top: how deep under the skin its upper joints lie, where there is room


def upper_joints(m: Mesh, legs: dict, J: dict, plan: Plan) -> None:
    """The shoulder, elbow, hip and stifle at the proportions of a real leg, each side by itself, inside the flesh. The
    mesh shows where a leg leaves the body, which on a pig is just above the hock: its knee is not there."""
    V = m.V
    for leg, L in legs.items():
        j = L.joints
        ring = V[L.spots[V[L.spots, 1] > 0.75 * L.top]]
        half = float(np.ptp(ring[:, 0])) / 2 if len(ring) > 3 else 0.1 * L.top
        half = min(half, L.limb[1]) if L.limb else half     # its highest vertices may be the chest's
        deep, reach = FLESH * half, 1.6 * half
        long = float(np.linalg.norm(j["root"] - j["knee"]))
        if leg.startswith("front"):
            top = J["front_shoulder_" + leg[-1]]
            elbow = into_flesh(m, j["knee"] + long * np.array([0, ELBOW_UP, -ELBOW_BACK]), deep, reach)
            point = bend_at(top, elbow, 1.0, plan.shoulder)
            point[0] = j["root"][0]
            j["knee"], j["root"] = elbow, into_flesh(m, point, deep, reach)
        else:
            hip = into_flesh(m, j["root"] - [0, 0, HIP_BACK * long], deep, reach)
            knee = bend_at(hip, j["ankle"], plan.thigh, plan.stifle)
            # no further back than where the leg leaves the body, no further forward than the front of the thigh there: the
            # same proportion of the bones, with the joint as open as that makes it
            front = float(ring[:, 2].max() - 0.2 * np.ptp(ring[:, 2])) if len(ring) > 3 else np.inf
            z = float(np.clip(knee[2], j["knee"][2], max(front, j["knee"][2])))
            if z != knee[2]:
                ys = np.linspace(j["ankle"][1], hip[1], 400)
                up, low = np.hypot(hip[1] - ys, hip[2] - z), np.hypot(ys - j["ankle"][1], z - j["ankle"][2])
                knee = np.array([0.0, ys[np.argmin(np.abs(up - plan.thigh * low))], z])
            knee[0] = j["knee"][0]
            j["root"], j["knee"] = hip, into_flesh(m, knee, deep, reach)
        L.found["knee"] = "mesh+plan"


def read(m: Mesh, words: str | None = None, drawing: dict | None = None) -> Body:
    V = m.V
    H = m.height
    zmin, zmax = V[:, 2].min(), V[:, 2].max()
    Lz = zmax - zmin
    plan = plan_for(words)
    notes = []
    feet = find_feet(m)
    foot_of = {}
    for leg, f in feet.items():
        for i in f:
            foot_of[i] = leg

    # ---- legs: swept up from the ground, each is its own piece until it meets another big one
    up = sweep(m, V[:, 1], big=4)
    legs = {}
    taken = np.zeros(len(V), bool)
    for leg, f in feet.items():
        best = None
        for _, (mem, at) in up.items():
            if set(f) & set(mem) and (best is None or len(mem) > len(best[0])):
                best = (mem, at)
        mem, at = best
        spots = np.array(sorted(mem))
        top = min(at, V[spots, 1].max()) if np.isfinite(at) else V[spots, 1].max()
        top = float(np.clip(top, 0.15 * H, 0.75 * H))
        spots = spots[V[spots, 1] <= top]
        taken[spots] = True
        legs[leg] = Leg(leg, spots, top, _centre_line(V, spots, top, H / 40))
    # the two legs of a pair join the body at the same height: the lower (the sharper) of the two
    for a, b in (("front_l", "front_r"), ("back_l", "back_r")):
        t = min(legs[a].top, legs[b].top)
        for k in (a, b):
            L = legs[k]
            L.spots = L.spots[V[L.spots, 1] <= t]
            L.top = t
            L.line = _centre_line(V, L.spots, t, H / 40)

    def top_at(z, x=None, half=0.03):
        sel = np.abs(V[:, 2] - z) < half * Lz
        return float(V[sel, 1].max()) if sel.any() else H

    def bottom_at(z, half=0.03):
        sel = (np.abs(V[:, 2] - z) < half * Lz) & ~taken
        return float(V[sel, 1].min()) if sel.any() else 0.0

    # the body's own midline: half way between each pair of legs (a mesh need not stand centred on x = 0)
    pair_x = {end: float(np.mean([_at(legs[f"{end}_{s}"].line, legs[f"{end}_{s}"].top)[0] for s in ("l", "r")]))
              for end in ("front", "back")}
    pair_z = {end: float(np.mean([_at(legs[f"{end}_{s}"].line, legs[f"{end}_{s}"].top)[2] for s in ("l", "r")]))
              for end in ("front", "back")}
    if pair_z["front"] - pair_z["back"] > 1e-6:
        cx = lambda z: float(np.interp(z, [pair_z["back"], pair_z["front"]], [pair_x["back"], pair_x["front"]]))
    else:
        cx = lambda z: float(np.mean(list(pair_x.values())))

    J = {}
    found = {}
    for leg, L in legs.items():
        front = leg.startswith("front")
        knee_y = L.top
        kz = _at(L.line, knee_y)
        leglen = knee_y
        # knee: elbow behind the line, stifle in front of it, both inside the leg
        own = L.limb = limb_at_top(m, L)
        if own is not None:
            # the line is a mean of the few vertices near a height. At the top some are the chest's, or all lie on one side
            off = (kz - own[0]) * [1, 0, 1]
            kz = own[0] + off * min(1.0, STRAY * own[1] / max(float(np.linalg.norm(off)), 1e-12))
        knee = kz + np.array([0, 0, (-0.06 if front else 0.06) * leglen])
        ankle_y = knee_y * (plan.wrist if front else plan.hock)
        how = "plan"
        if not front:
            # the hock: the rearmost point of the hind leg's back edge, between the fetlock and the knee
            ys = np.linspace(0.15 * knee_y, 0.8 * knee_y, 14)
            rear = []
            for y in ys:
                s = L.spots[np.abs(V[L.spots, 1] - y) <= knee_y / 14]
                rear.append(V[s, 2].min() if len(s) else np.nan)
            rear = np.array(rear)
            if np.isfinite(rear).sum() >= 6:
                i = int(np.nanargmin(rear))
                ends = np.nanmax(rear[[0, -1]]) if np.isfinite(rear[[0, -1]]).all() else np.nan
                if 0 < i < len(ys) - 1 and np.isfinite(ends) and ends - rear[i] > 0.04 * leglen:
                    ankle_y, how = float(ys[i]), "mesh"
        if drawing and drawing.get(leg + "_ankle") and how == "plan":
            ankle_y, how = drawing[leg + "_ankle"] * H, "drawing"
        ankle = _at(L.line, ankle_y)
        toe_y = max(knee_y * plan.fetlock, V[L.spots, 1].min() + 0.02 * H)
        toe = _at(L.line, toe_y)
        foot = L.spots[V[L.spots, 1] < toe_y + 0.02 * H]
        # the toe tip: the front edge of the sole, where the paw rolls off the ground
        sole = foot[V[foot, 1] < V[foot, 1].min() + 0.01 * H]
        tip = np.array([toe[0], V[foot, 1].min(), V[sole, 2].max()])
        rz = kz[2] + (0.08 if front else -0.03) * leglen
        root = np.array([cx(kz[2]) + 0.75 * (kz[0] - cx(kz[2])), knee_y + (0.45 if front else HIP_UP) * (top_at(rz) - knee_y), rz])
        L.joints = dict(root=root, knee=knee, ankle=ankle, toe=toe, tip=tip)
        L.found = dict(knee="mesh", ankle=how, toe="plan", root="mesh+plan")
        found[leg] = L.found

    # ---- trunk
    fz = np.mean([legs[k].joints["root"][2] for k in ("front_l", "front_r")])
    bz = np.mean([legs[k].joints["root"][2] for k in ("back_l", "back_r")])
    mid = lambda z: (top_at(z) + max(bottom_at(z), np.mean([L.top for L in legs.values()]) * 0.9)) / 2
    for k, z in (("root", bz), ("hips", bz), ("spine_1", bz + (fz - bz) / 3), ("spine_2", bz + 2 * (fz - bz) / 3),
                 ("chest", fz)):
        J[k] = np.array([cx(z), 0.0 if k == "root" else mid(z), z])
    for side in ("l", "r"):
        L = legs[f"front_{side}"]
        r = L.joints["root"]
        J[f"front_shoulder_{side}"] = np.array([cx(r[2]) + 0.6 * (r[0] - cx(r[2])), r[1] + 0.6 * (top_at(r[2]) - r[1]), r[2] - 0.04 * Lz])

    # ---- head and neck: the part in front of the chest
    front_part = V[:, 2] > fz
    nose_i = int(np.argmax(np.where(front_part, V[:, 2], -np.inf)))
    nose = V[nose_i]
    # ears: pieces at the top of the head (swept down) or at its sides (swept in), one on each side
    headish = front_part & (V[:, 2] > fz + 0.35 * (nose[2] - fz)) & (V[:, 1] > J["chest"][1])
    # the head's own midline (a head may sit, or be turned, a little to one side of the trunk's)
    hx = float((V[headish, 0].max() + V[headish, 0].min()) / 2) if headish.any() else cx(fz)
    # every piece on either side is a candidate; the two ears are the pair that best mirror each other about the
    # head's own middle plane (it holds the line to the nose and the up direction: a head may be turned a little),
    # not the largest piece per side (a tuft of the mane is as big as an ear, but nothing mirrors it). An upright ear
    # joins the head at its lowest end; a hanging one at its top
    hc = V[headish].mean(0) if headish.any() else nose
    ax_ = (nose - hc) * [1, 0, 1]
    ax_ = ax_ / max(np.linalg.norm(ax_), 1e-9)
    side_n = np.array([ax_[2], 0.0, -ax_[0]])           # the head's own left (+X for a head pointing +Z)
    lat = lambda P: (np.atleast_2d(P) - hc) @ side_n
    mirror = lambda P: P - 2 * lat(P)[..., None] * side_n if np.ndim(P) > 1 else P - 2 * lat(P)[0] * side_n
    cands = []
    for how, key in (("upright", -V[:, 1]), ("hanging", -np.abs(lat(V)))):
        pieces = [(np.array(mem), at) for mem, at in sweep(m, key, headish, big=6).values()]
        for p, at in pieces:
            if not (4 <= len(p) <= 0.12 * len(V) and np.isfinite(at)):
                continue
            off = float(lat(V[p]).mean())
            if abs(off) <= 0.01 * Lz:
                continue
            order = np.argsort(key[p]) if how == "upright" else np.argsort(V[p, 1])   # free end first
            base_sel = p[order[-max(2, len(p) // 4):]]
            tip_sel = p[order[:max(1, len(p) // 6)]]
            cands.append(("l" if off > 0 else "r", p, V[base_sel].mean(0), V[tip_sel].mean(0), how))
    ears = {}
    best = None
    for cl in [c for c in cands if c[0] == "l"]:
        for cr in [c for c in cands if c[0] == "r"]:
            if cl[4] != cr[4]:
                continue
            miss = (np.linalg.norm(cl[2] - mirror(cr[2])) + 0.5 * np.linalg.norm(cl[3] - mirror(cr[3]))
                    + 0.02 * Lz * abs(np.log(len(cl[1]) / len(cr[1]))))
            if best is None or miss < best[0]:
                best = (miss, cl, cr)
    if best is not None and best[0] < 0.09 * Lz:
        for c in best[1:]:
            ears[c[0]] = (c[1], c[2], c[3], c[4])
    else:
        # no mirrored pair among the pieces (one ear lies against the cheek, say): the piece whose mirror image the
        # mesh fills best gives both, the other ear being the spots on the far side where its mirror image falls
        from scipy.spatial import cKDTree
        hs = np.where(headish)[0]
        tree = cKDTree(V[hs])
        found = None
        for c in cands:
            Mp = mirror(V[c[1]])
            dist, _ = tree.query(Mp)
            near = np.unique(np.concatenate([np.asarray(x, int) for x in tree.query_ball_point(Mp, 0.02 * Lz)] + [np.zeros(0, int)]))
            other = hs[near] if len(near) else np.array([], int)
            other = other[np.sign(lat(V[other])) == -np.sign(lat(V[c[1]]).mean())] if len(other) else other
            if len(other) < 4 or len(set(other) & set(c[1])):
                continue
            score = float(np.mean(dist))
            if found is None or score < found[0]:
                found = (score, c, other)
        if found is not None and found[0] < 0.015 * Lz:
            _, c, other = found
            o_side = "r" if c[0] == "l" else "l"
            snap = lambda P: V[other][np.argsort(np.linalg.norm(V[other] - P, axis=1))[:3]].mean(0)
            ears[c[0]] = (c[1], c[2], c[3], c[4])
            ears[o_side] = (other, mirror(c[2]), snap(mirror(c[3])), c[4])
    # a hanging ear's piece may run on over the cheek: only what hangs out to the side of where the ear joins is ear
    for side_, (p, base, tip, how) in list(ears.items()):
        if how == "hanging":
            keep = np.abs(lat(V[p])) >= 0.6 * abs(float(lat(base)[0]))
            if keep.sum() >= 4:
                ears[side_] = (p[keep], base, tip, how)
    if len(ears) < 2:
        ears = {}
        notes.append("no ears found that stand clear of the head: they move with it")
    # the skull ends at the ears' bases, else at a share of the way from the chest to the nose
    if ears:
        hz = float(np.mean([e[1][2] for e in ears.values()])) - 0.02 * Lz
    else:
        hz = float(nose[2] - plan.head_share * (nose[2] - fz))
    hz = float(np.clip(hz, fz + 0.3 * (nose[2] - fz), nose[2] - 0.15 * (nose[2] - fz)))
    # the head turns about the middle of the skull: half way between the top of the head there and the underside of
    # the muzzle (not the throat's, which hangs lower behind the jaw)
    near = front_part & (np.abs(V[:, 2] - hz) < 0.03 * Lz)
    snout = front_part & (V[:, 2] > hz + 0.3 * (nose[2] - hz))
    hy = float((V[near, 1].max() + V[snout, 1].min()) / 2) if near.any() and snout.any() else nose[1]
    J["head"] = np.array([hx, hy, hz])
    neck_base = J["chest"] + np.array([0, 0.35 * (top_at(fz) - J["chest"][1]), 0.05 * Lz])
    J["neck_1"] = neck_base
    J["neck_2"] = neck_base + 0.5 * (J["head"] - neck_base)
    J["nose"] = np.array([hx, nose[1], nose[2]])
    # the mouth: a notch in the muzzle's front edge (an open mouth) or, closed, a line below the nose
    muzzle = front_part & (V[:, 2] > hz + 0.4 * (nose[2] - hz))
    ys = np.linspace(V[muzzle, 1].min(), V[muzzle, 1].max(), 12)
    edge = np.array([V[muzzle & (np.abs(V[:, 1] - y) < (ys[1] - ys[0]))][:, 2].max(initial=np.nan) for y in ys])
    open_ = False
    mouth_y = V[muzzle, 1].min() + 0.4 * (nose[1] - V[muzzle, 1].min())
    if np.isfinite(edge).sum() >= 6:
        i = int(np.nanargmin(edge[2:-2])) + 2
        if np.nanmax(edge[:i]) - edge[i] > 0.15 * (nose[2] - hz) and np.nanmax(edge[i:]) - edge[i] > 0.15 * (nose[2] - hz):
            open_, mouth_y = True, float(ys[i])
    head_low = float(V[front_part & (V[:, 2] > hz), 1].min())
    hinge = np.array([hx, hy - 0.25 * (hy - head_low), hz + 0.1 * (nose[2] - hz)])
    J["jaw"] = hinge
    below = lambda: front_part & (V[:, 2] > hinge[2]) & (V[:, 1] < np.interp(V[:, 2], [hinge[2], nose[2]], [hinge[1], mouth_y]))
    chin = below() & (V[:, 2] > hinge[2] + 0.5 * (nose[2] - hinge[2]))
    J["chin"] = np.array([hx, V[chin, 1].mean() if chin.any() else mouth_y, V[chin, 2].max() if chin.any() else nose[2]])
    for side, (p, base, tip, how) in ears.items():
        # the ear turns about a point a little inside the skull, not on its skin
        J[f"ear_{side}"] = pull_in(m, base + 0.25 * (J["head"] - base), J["head"])
        J[f"ear_{side}_tip"] = tip

    # ---- tail: from its tip (the point behind the hips farthest from them), rings of equal distance over the surface
    # (legs left out, so a tail lying against them is not reached through them); the tail ends at the first ring
    # much wider than the tail before it, where the rump begins
    parts = {}
    fused_tail = False
    behind = (V[:, 2] < bz) & ~taken
    tip = int(np.argmax(np.where(behind, np.linalg.norm(V - J["hips"], axis=1), -np.inf)))
    d = m.geodesic(tip, mask=~taken)
    reach = d[np.isfinite(d)].max()
    n = 40
    rings, radii = [], []
    for k in range(n):
        r = np.where((d >= k * reach / n) & (d < (k + 1) * reach / n))[0]
        if not len(r):
            continue
        rad = float(np.linalg.norm(V[r] - V[r].mean(0), axis=1).mean())
        if len(radii) >= 4 and rad > 2.0 * max(np.median(radii), 0.01 * Lz):
            break
        rings.append(r)
        radii.append(rad)
    tail_len = float(np.linalg.norm(V[rings[-1]].mean(0) - V[tip])) if len(rings) >= 4 else 0.0
    if len(rings) >= 4 and len(rings) < n and tail_len > 0.08 * Lz:
        tp = np.concatenate(rings)
        cs = [V[r].mean(0) for r in rings]
        root = cs[-1]
        pts = [root] + [cs[int(round(len(cs) - 1 - k * (len(cs) - 1) / 4))] for k in range(1, 4)] + [V[tip]]
        for k, pt in enumerate(pts[:-1]):
            J[f"tail_{k + 1}"] = np.array([cx(bz) if k == 0 else pt[0], pt[1], pt[2]])
        J["tail_tip"] = np.array(pts[-1])
        parts["tail"] = np.isin(np.arange(len(V)), tp)
        # only what lies round the tail's own line: the last rings may take in the buttocks beside its root
        segs = [(J[f"tail_{k + 1}"], J[f"tail_{k + 2}"] if k < 3 else J["tail_tip"]) for k in range(4)]
        dl = np.min([np.linalg.norm(V - (a + np.clip(((V - a) @ (b_ - a)) / max((b_ - a) @ (b_ - a), 1e-12), 0, 1)[:, None] * (b_ - a)), axis=1)
                     for a, b_ in segs], 0)
        parts["tail"] &= dl <= 1.6 * float(np.median(dl[parts["tail"]]))
        if V[tp, 1].min() < 0.5 * np.mean([legs[k].top for k in ("back_l", "back_r")]):
            notes.append("the tail hangs down against the hind legs: it is kept off them in the skin, and its swing is small")
    else:
        # a tail hanging down behind the hind legs and grown onto them (a horse's): the surface behind the hind legs'
        # rearmost edge and under the hips, in one piece with the farthest point; its joints down its middle
        back_z = min(float(V[legs[k].spots, 2].min()) for k in ("back_l", "back_r"))
        hang = ~taken & (V[:, 2] < back_z - 0.005 * Lz) & (V[:, 1] < J["hips"][1])
        piece = np.zeros(len(V), bool)
        if hang[tip]:
            dd = m.geodesic(tip, mask=hang)
            piece = np.isfinite(dd)
        if piece.sum() >= 8 and np.ptp(V[piece, 1]) > 0.15 * H:
            ys = np.linspace(V[piece, 1].max(), V[piece, 1].min(), 5)
            band = 0.6 * (ys[0] - ys[1])
            pts = []
            for y in ys:
                sel = piece & (np.abs(V[:, 1] - y) <= band)
                pts.append(V[sel].mean(0) if sel.any() else np.array([cx(bz), y, back_z]))
            pts[0] = np.array([cx(bz), pts[0][1], pts[0][2]])
            pts[-1] = V[piece][np.argmin(V[piece, 1])].copy()
            pts[-1][0] = pts[-2][0]
            for k, pt in enumerate(pts[:-1]):
                J[f"tail_{k + 1}"] = np.array(pt)
            J["tail_tip"] = np.array(pts[-1])
            parts["tail"] = piece
            notes.append("the tail hangs down against the hind legs: it is kept off them in the skin, and its swing is small")
            notes.append("the tail is grown onto the hind legs in the model: the surface is cut between them")
            fused_tail = True
        else:
            notes.append("no tail found that stands clear of the rump")
    # every joint inside the body: a leg's towards the middle of the leg at its height, the rest towards the trunk
    for leg, L in legs.items():
        for k in ("root", "knee", "ankle", "toe"):
            p = L.joints[k]
            sl = L.spots[np.abs(V[L.spots, 1] - p[1]) <= 0.03 * H]
            if k == "knee" and L.limb:
                to = L.limb[0]
            else:
                to = V[sl].mean(0) if len(sl) else (J["chest"] if leg.startswith("front") else J["hips"])
            if k != "root":
                # a knee or an ankle a little off the leg's middle leaves the skin as the leg bends: half way in
                p = p + 0.5 * (to - p) * [1, 0, 1]
            L.joints[k] = pull_in(m, p, to if k != "root" else (J["chest"] if leg.startswith("front") else J["hips"]), 0.6)
    for k in [k for k in J if k not in ("root", "nose", "chin", "tail_tip") and not k.endswith("_tip") and not k.startswith("ear_")]:
        to = J["head"] if k in ("jaw",) else (J["hips"] if k.startswith("tail") else J["chest"] if k.startswith(("neck", "front")) else J["hips"])
        if k.startswith("tail"):
            J[k] = nudge_in(m, J[k], 0.03 * Lz)
            continue
        if k in ("hips", "chest", "head"):
            continue
        J[k] = pull_in(m, J[k], to)
    upper_joints(m, legs, J, plan)
    for leg, L in legs.items():
        parts[leg] = np.isin(np.arange(len(V)), L.spots)
    for side, (p, *_rest) in ears.items():
        parts[f"ear_{side}"] = np.isin(np.arange(len(V)), p)
    # the head: in front of the skull's turning point, and the back of the skull above it
    # (never the chest or throat below it, which may reach as far forward as the back of the skull)
    above_neck = V[:, 1] > J["chest"][1] + 0.3 * (J["head"][1] - J["chest"][1])
    parts["head"] = front_part & above_neck & ((V[:, 2] > hz - 0.02 * Lz) | ((V[:, 2] > hz - 0.08 * Lz) & (V[:, 1] > J["head"][1])))
    parts["jaw"] = below() & parts["head"]
    if not open_:
        notes.append("the mouth is closed in the model: the jaw opens the skin around it, with no inside to show")
    return Body(plan=plan, height=H, length=Lz, legs=legs, joints=J, parts=parts, notes=notes, mouth_open=open_,
                fused_tail=fused_tail, mouth_y=float(mouth_y), front_z=float(fz))
