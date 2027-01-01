"""Moves for any four-legged skeleton, carried over from ready-made ones: Run, Jump, Attack, Attack_2, Hurt and Death.

The motion is Quaternius's (Ultimate Animated Animal Pack, CC0: NOTICE), kept as curves in moves_data/ (tools/moves_extract.py): how the
body turns, how each leg leans and draws up, and when each foot is down. What is carried over is turns and never foot places, so legs of
any length can follow them:

  - in the air a leg takes the source's lean and how far it is drawn up, seen from the hips or the chest it hangs from. It cannot leave its
    hip, and its knee keeps to its own side
  - on the ground the foot is locked: it stands still in a standing move, and goes back at exactly the clip's speed in the gallop and the
    jump, over no more ground than the leg can sweep (SWEEP), close to under its hip or shoulder (PULL). Between two spells on the ground the
    difference from the source's path is spread over the time in the air
  - then the body is brought down as far as the locked legs need (`sunk`). A leg is never stretched
  - nothing goes under the ground: feet, body and tail are lifted by their own lowest skin
  - the gallop is worked out as a ring; the jump grows out of it and back into it over a few keys (JOIN), so one runs into the other at its own speed
  - standing moves start and end exactly as the animal stands, which is how motion.idle starts
  - a fallen body is laid on the ground by its skin: the trunk first, then neck, legs and tail are raised off the floor they would sink in
  - the tail follows on springs, each bone within TAIL of how it stands, or within RAISED where it has to be lifted off the ground

Where the source does what a real skeleton cannot wear, or what does not read, it is changed: the dog's jump and gallop (DOWN, CROUCH, TUCK), the dive
of an animal that carries its head low (DIP), the kick's rump (RUMP) and the lunge's rolled head (ROLL). Folds in the air are held softly (WRIST, HOCK, TOES).

Lengths are shares of the hip height h. What a move is worth on an animal is told in its info (`notes`).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator

import motion as MO
import quat as Q
import tail_clear as TC
from check import folds_allowed
from motion import X, Y, Z

FPS = MO.GAIT_FPS
DATA = Path(__file__).resolve().parent / "moves_data"
MOVES = {"digitigrade": ("Run", "Jump", "Attack", "Hurt", "Death"), "unguligrade": ("Run", "Jump", "Attack", "Attack_2", "Hurt", "Death")}
# names say what a game asks for, the same for every animal (D86); what the animal does is its own: Run is a gallop, Attack a lunge with paws and a
# headbutt with hooves, Attack_2 a kick, Hurt a flinch
OWN = ("Idle", "Eat")          # made by motion.py from its own keys, offered beside them
SOURCE = {"digitigrade": "shibainu", "unguligrade": "horse"}
BODY = ("hips", "spine_1", "spine_2", "chest", "neck_1", "neck_2", "head")
# the gallop: how far one cycle goes in hip heights, and its seconds for hips 1 m high, which go with the hip height's POWER (picks: a
# horse's comes to .60 s, a 25 kg dog's to .45; between the source's own time, the same for all, and the square root of dynamic similarity)
STRIDE, SECONDS, POWER = 2.2, {"digitigrade": 0.62, "unguligrade": 0.546}, 0.36
JUMP = {"digitigrade": 1.2, "unguligrade": 1.0}    # the jump's time over the source's, beside the gallop's: a dog is in the air as long as its height asks
SWEEP = 0.62                   # how far a foot goes back while it is down, at the most
LEAST = 20                     # keys: the shortest gallop
PULL = {"front": 0.22, "back": 0.16}   # how far from under its joint the middle of that may be
GIVE = 0.05                    # how far the body may come down for a leg before its foot lets go instead
FIRM = 0.985                   # a locked leg is no straighter than this share of its length
FREE = (0.94, 0.985)           # one in the air eases from the first to the second
EVEN = 1.3                     # keys: the feet's own turns are evened out over this many in the gallop and the jump
FOLDED = 0.45                  # and folds no shorter than this share of how it stands
HEEL = (-6.0, 50.0)            # degrees: how far a foot that is down tips from how it stands, leaning back from its toe and forward over it
REACH = -38.0                  # and back while the animal moves on: a leg that reaches far out lands straight, not folded over an upright foot
TUCK = {"digitigrade": (-36.0, -95.0, 0.86)}  # a paw's fore leg in the jump, tucked under the chest: its lean back at the most, its foot's, in degrees, and how long it
                               # may be then; the source's lies flat back along the belly, and there it sinks into a real chest
CROUCH = {"digitigrade": 0.5, "unguligrade": 0.68}     # the share kept of how deep the source crouches before it jumps
# ms of the source: feet that are down at other times than its own. Its dog gathers in mid-air before the jump and lands to push off, and in the gallop
# its hind feet land while a fore foot still stands, so that nothing ever gathers
DOWN = {("digitigrade", "Jump"): {"back_l": (270, 445), "back_r": (270, 445)},
        ("digitigrade", "Run"): {"front_r": (92, 235), "back_l": (250, 415), "back_r": (300, 471)}}
PUSH_SWEEP = 0.85              # and how far they go back meanwhile, in hip heights: a crouched leg reaches further
DIP = (0.62, 0.82, 0.5)         # an animal whose head hangs this low (hip heights) keeps the last share of a jump's nose-down pitch; from the second on all of it
OUT = {"digitigrade": 1.0, "unguligrade": 0.8}      # of how far the source's fore legs reach out in the jump: flatter, a hooved one lands on its chest
LIFTS = 0.6                    # and lifts its head against the rest by this share of what was taken off
CLEAR = 0.04                   # a foot that is not down is at least this high in the middle of its swing
LIFT = 0.018                   # and this high from its first key in the air to its last, so that it does not brush the ground at another speed
RISE = {"digitigrade": 0.6, "unguligrade": 0.8}    # the share of the source's up and down the hips keep in the gallop
BLADE = (0.4, -0.3, 0.15)      # a shoulder blade's turn: share of the leg's lean, the most back and forward (motion.BLADE)
DEEP, JERK = 0.14, 60.0        # past these, dip in hip heights and degrees from key to key, the notes say so
TAIL = (25.0, 22.0, 18.0, 15.0)    # degrees each tail bone may swing from how it stands
RAISED = (45.0, 32.0, 20.0, 16.0)  # and may be turned in all, where the tail has to be lifted off the ground: most of it near the root, or its tip hooks up
WRIST, HOCK, TOES = (95.0, 122.0), (80.0, 96.0), (60.0, 90.0)     # degrees: a fore foot in the air folds softly from the first to the second, at the most; a hind one; and any toes
JOIN = (8, 5)                  # keys over which a jump grows out of the gallop's own, the first two being just those, and those over which it goes back into it
TAILS = (18, 18)               # the same for its tail, which is slow: in so few keys it would flick
DRAG = 0.35                    # the share of the body's travel that a tail or an ear trails behind
STREAM = {True: 16.0, False: 6.0}  # degrees a tail's root is lifted at a gallop: one that hangs down, any other
JAW = {"digitigrade": {"Attack": [(0, 0), (0.14, 2), (0.27, 8), (0.33, 9), (0.385, 1), (0.60, 0), (1, 0)]},     # share of the move, degrees open. No more: the mouth of most
       None: {"Hurt": [(0, 0), (0.2, 9), (0.45, 6), (0.8, 0), (1, 0)]}}                     # models is one closed skin, and stretches
ROLL = 0.3                     # of the source's roll of neck and head in the lunge: with a shut mouth the rest reads as a curious look
SNAP = (0.07, [(0, 0), (0.25, -0.3), (0.30, 0), (0.345, 1), (0.40, 0.9), (0.52, 0), (1, 0)])      # hip heights the body is thrown forward, and when
THROWN = 1.12                  # the kick's hind legs swing back this much further than the source's, whose own height real legs do not come to
RUMP = [(0, 0), (0.25, 0.25), (0.45, 0.45), (0.55, 0.54), (0.72, 0.595), (0.87, 0.80), (1, 1)]     # share of the kick: of the source's. The rump stays up until the hind legs are stretched
FALLS = (0.30, 0.55)           # of Death: from the first the body is let down on its side, and by the second it lies
SINKS = {"leg": 14.0, "tail": 60.0}    # degrees: how far a limb that lies in the air above the ground sinks towards it, at the knee and along the tail


def offered(plan: str) -> tuple:
    return MOVES[plan] + OWN


@lru_cache
def source(animal: str) -> dict:
    d = json.loads((DATA / f"{animal}.json").read_text())
    for m in d["moves"].values():
        m["hips"] = np.array(m["hips"]) / 1e4
        m["turn"] = {k: Q.continuous(Q.norm(np.array(v) / 1e4)) for k, v in m["turn"].items()}
        for leg, rows in m["legs"].items():
            r = np.array(rows, float)
            r[[0, 1, 3, 4, 5, 6]] = np.radians(r[[0, 1, 3, 4, 5, 6]] / 100)
            r[2] /= 1e4
            m["legs"][leg] = r
    return d


# ------------------------------------------------------------------------------------------------ what the skin tells

class Skin:
    """The skin's corners and their weights, to see how low each part of the animal comes. Without one the bones stand for it."""

    def __init__(self, sk, V=None, W=None, T=None):
        """T: the triangles; with them the tail is kept clear of the hind legs."""
        self.sk = sk
        self.tail = TC.Tail(sk, V, T, W) if T is not None else None
        if V is None:                              # a corner at the end of each bone and at its joint
            n = [j for j in range(len(sk.names)) if sk.deform[j]]
            V = np.concatenate([sk.pos[n], sk.tip[n]])
            W = np.tile(np.eye(len(sk.names))[n], (2, 1))
        V, k = np.unique(np.asarray(V), axis=0, return_index=True)
        self.V, self.W = V, np.asarray(W)[k]
        top = np.array(sk.names)[self.W.argmax(1)]
        self.part = {leg: np.isin(top, [sk.names[j] for j in ch]) for leg, ch in sk.legs.items()}
        self.foot = {leg: np.isin(top, [sk.names[j] for j in ch[2:]]) for leg, ch in sk.legs.items()}
        self.part["tail"] = np.isin(top, [sk.names[j] for j in sk.chains.get("tail", [])])
        self.part["head"] = np.isin(top, ["neck_1", "neck_2", "head", "jaw", "ear_l", "ear_r"])
        self.part["trunk"] = ~np.any(list(self.part.values()), 0)

    def low(self, P, Qw, who) -> np.ndarray:
        """(F,) the lowest height of those corners at each key."""
        if not who.any():
            return np.full(len(P), np.inf)
        y = np.zeros((len(P), int(who.sum())))
        V, W = self.V[who], self.W[who]
        for j in np.flatnonzero(W.max(0) > 0):
            y += W[:, j] * (np.einsum("fb,vb->fv", Q.mat(Qw[:, j])[:, 1], V - self.sk.pos[j]) + P[:, j, 1:2])
        return y.min(1)


# ------------------------------------------------------------------------------------------------ small tools

def lean(v):
    """How far a hanging stretch leans forward and to the left (radians)."""
    return np.arctan2(v[..., 2], -v[..., 1]), np.arcsin(np.clip(v[..., 0] / np.maximum(np.linalg.norm(v, axis=-1), 1e-9), -1, 1))


def along(a, b):
    """The direction with that lean."""
    return np.stack([np.sin(b), -np.cos(b) * np.cos(a), np.cos(b) * np.sin(a)], -1)


def soft(d, a, b):
    """d, easing towards b from a on."""
    return np.where(d < a, d, b - (b - a) * np.exp(-np.maximum(d - a, 0) / (b - a)))


def evened(x, width, ring, hold=0):
    """x evened out over about `width` keys, each value first held `hold` keys before and after."""
    n = int(3 * width + hold + 1)
    y = np.r_[np.tile(x[:-1], 3)[-n:], x, np.tile(x[1:], 3)[:n]] if ring else np.pad(x, n, mode="edge")
    if hold:
        y = np.max([np.roll(y, i) for i in range(-hold, hold + 1)], 0)
    k = np.exp(-0.5 * (np.arange(-int(3 * width), int(3 * width) + 1) / width) ** 2)
    y = np.convolve(y, k / k.sum(), "same")[n:-n]
    if ring:
        y[-1] = y[0]
    return y


def filled(v, on, ring):
    """v where `on`, and a smooth way between over the other keys: (F, ...) as v."""
    if not on.any():
        return np.zeros_like(v)
    x, y = np.flatnonzero(on), v[on]
    F = len(v) - 1
    if ring:
        k = x < F
        x, y = x[k], y[k]
        x, y = np.r_[x - F, x, x + F], np.concatenate([y, y, y])
    t = np.arange(F + 1)
    return PchipInterpolator(x, y, axis=0)(np.clip(t, x[0], x[-1])) if len(x) > 1 else np.broadcast_to(y[0], v.shape).copy()


def window(F, ramp):
    """0 at both ends, 1 from `ramp` keys inside."""
    k = np.arange(F + 1)
    return MO.smooth(np.minimum(k, F - k) / ramp)


# ------------------------------------------------------------------------------------------------ one move

class Move:
    """One move being fitted to one animal, over F + 1 keys."""

    def __init__(self, rig: MO.Rig, skin: Skin, plan: str, name: str, seconds: float, speed: float = 0.0, joins: "Move | None" = None):
        self.rig, self.skin, self.sk, self.plan, self.name = rig, skin, rig.sk, plan, name
        self.d = d = source(SOURCE[plan])["moves"][name]
        self.F = F = max(12, int(round(seconds * FPS)))
        self.v, self.ring, self.joins = speed, name == "Run", joins
        self.t, self.h = np.arange(F + 1) / FPS, rig.hip_h
        self.per_ms = F / d["seconds"]
        u = np.linspace(0, d["keys"] - 1, F + 1)
        stands = name in ("Attack", "Attack_2", "Hurt")
        home = MO.smooth((np.linspace(0, 1, F + 1) - 0.7) / 0.3) if stands else np.zeros(F + 1)      # a source that ends off its start is eased back to it

        def at(y):
            y = np.asarray(y, float)
            if self.ring:
                y = y.copy()
                y[-1] = y[0]
            return CubicSpline(np.arange(len(y)), y, axis=0, bc_type="periodic" if self.ring else "natural")(u)

        ends = lambda y: y - home.reshape((-1,) + (1,) * (y.ndim - 1)) * y[-1]
        self.turns = {}
        for k, q in d["turn"].items():
            q = Q.continuous(Q.norm(at(np.r_[q[:-1], q[:1] * np.sign(q[-1] @ q[0])] if self.ring else q)))
            self.turns[k] = Q.mul(q, Q.slerp(np.tile(Q.I, (F + 1, 1)), np.tile(Q.inv(q[-1]), (F + 1, 1)), home)) if stands else q
        self.path = ends(at(d["hips"])) * self.h
        self.shaped(u)
        if speed:                                  # the jump goes as high as the source's, and joins the gallop at its ends
            a = self.path[:, 1]
            self.path[:, 1] = RISE[plan] * a if self.ring else a - (1 - RISE[plan]) * a[0]
            if name == "Jump":
                a = self.path[:, 1]
                before = np.arange(F + 1) < a.argmax()
                self.path[:, 1] = np.where(before & (a < a[0]), a[0] + CROUCH[plan] * (a - a[0]), a)
        self.leg = {}
        for leg, r in d["legs"].items():
            r = at(r.T)
            r[:, 2] -= 1
            r = ends(r)
            r[:, 2] += 1
            if speed:                              # a quick small animal's feet turn less from key to key
                r[:, 3:] = np.stack([evened(r[:, k], EVEN, self.ring) for k in range(3, 7)], 1)
            if not d["legs"][leg][5:].any():       # a source without toes: they go with the foot
                r[:, 5:] = r[:, 3:5]
            if name == "Attack_2" and leg.startswith("back"):
                r[:, 0] = np.where(r[:, 0] < 0, THROWN * r[:, 0], r[:, 0])
            if name == "Jump" and leg.startswith("front"):
                r[:, 0] = np.where(r[:, 0] > 0, r[:, 0] * self.dips * OUT[plan], r[:, 0])              # and they reach down rather than out where the head hangs in front
                if plan in TUCK:
                    a, b, far = TUCK[plan]
                    back = MO.smooth(np.degrees(-r[:, 0]) / -a)
                    r[:, 0], r[:, 3] = (-soft(-r[:, k], -0.6 * np.radians(x), -np.radians(x)) for k, x in ((0, a), (3, b)))
                    r[:, 5] = r[:, 3]
                    r[:, 2] = np.minimum(r[:, 2], 1 - (1 - far) * back)
            self.leg[leg] = r
        self.drop = {"front": np.zeros(F + 1), "back": np.zeros(F + 1)}
        self.need = {"front": np.zeros(F + 1), "back": np.zeros(F + 1)}
        self.long = abs(self.sk.pos[self.sk.ix("chest")][2] - self.sk.pos[self.sk.ix("hips")][2])
        self.body()

    # ---- the body

    def shaped(self, u):
        """What of the source's body does not suit every animal: a jump's dive, a lunge's rolled head, a kick whose rump sinks too soon."""
        sk, F = self.sk, self.F
        self.dips = 1.0
        s = np.linspace(0, 1, F + 1)
        after = lambda k, q: Q.norm(Q.mul(q, self.turns[k]))
        if self.name == "Jump":
            low = self.skin.V[self.skin.part["head"], 1].min() / self.h if self.skin.part["head"].any() else DIP[1]
            self.dips = float(np.interp(low, DIP[:2], (DIP[2], 1.0)))
            z = Q.rot(self.turns["hips"], Z)
            cut = (1 - self.dips) * np.maximum(np.arctan2(-z[:, 1], z[:, 2]), 0)
            for k in BODY:
                if k in self.turns:
                    self.turns[k] = after(k, Q.axis(X, -cut * (1 + LIFTS * k.startswith(("neck", "head")))))
        elif self.name == "Attack" and self.plan == "digitigrade":
            for k in ("neck_1", "neck_2", "head"):
                x = Q.rot(self.turns[k], X)
                self.turns[k] = after(k, Q.axis(Z, -(1 - ROLL) * np.arctan2(x[:, 1], x[:, 0])))
            self.path[:, 2] += SNAP[0] * self.h * MO.keys(s, SNAP[1])
        elif self.name == "Attack_2":
            y = np.interp(PchipInterpolator(*np.array(RUMP).T)(s), s, self.path[:, 1])
            long = self.sk.pos[sk.ix("chest")][2] - self.sk.pos[sk.ix("hips")][2]
            tip = np.arcsin(np.clip((y - self.path[:, 1]) / abs(long), -0.35, 0.35))       # only the rump: tipped over the chest, whose legs come down when the source's do
            self.path[:, 1] = y
            for k in BODY:
                if k in self.turns and not k.startswith(("neck", "head")):
                    self.turns[k] = after(k, Q.axis(X, tip))

    def body(self):
        sk = self.sk
        self.local, self.hips = self.rig.blank(self.F + 1)
        self.hips = self.hips + self.path
        up = {}
        for j in MO.parents_first(sk.parent):
            p, n = sk.parent[j], sk.names[j]
            above = up[p] if p >= 0 else np.tile(Q.I, (self.F + 1, 1))
            up[j] = self.turns.get(n, above)
            self.local[:, j] = Q.norm(Q.mul(Q.inv(above), up[j]))
        for leg, r in self.leg.items():
            if leg.startswith("front"):
                share, back, fwd = BLADE
                MO.turn(self.local, sk, f"front_shoulder_{leg[-1]}", Q.axis(X, -np.clip(share * r[:, 0], back, fwd)))
        jaw = {**JAW[None], **JAW.get(self.plan, {})}.get(self.name)
        if jaw:
            MO.turn(self.local, sk, "jaw", Q.axis(X, np.radians(MO.keys(np.linspace(0, 1, self.F + 1), jaw))))
        if self.joins is not None:                             # the first and last keys are the gallop's own, so that its speed goes on too
            for k, g, w in self.beside():
                self.local[k] = Q.slerp(self.local[k], self.joins.local[g], w)
                self.hips[k] += w * (self.joins.hips[g] - self.hips[k])

    def beside(self, join=JOIN):
        """Near a jump's ends: (its key, the gallop's key that would play then, how much it is still the gallop's)."""
        G = self.joins.F
        for k in range(join[0] + 1):
            yield k, k % G, float(1 - MO.smooth((k - 2) / (join[0] - 2)))
        for k in range(join[1] + 1):
            yield self.F - k, (G - k) % G, float(1 - MO.smooth((k - 1) / (join[1] - 1)))

    def lowered(self):
        """(turns, the hips' path) with the body brought down by self.drop."""
        return MO.lowered(self.rig, self.local, self.hips, self.drop, self.long)[::-1]

    # ---- the legs as the source's turns put them

    def free(self, leg, P, Qw):
        """The joints of a leg that follows the source's turns alone: hip, knee, ankle, toe, tip."""
        L, r = self.rig.legs[leg], self.leg[leg]
        B = Qw[:, self.sk.ix("chest" if L["front"] else "hips")]
        hip = P[:, L["chain"][0]]
        w = L["A"] - L["R"]
        a, b = lean(w)
        size, full = np.linalg.norm(w), L["l1"] + L["l2"]
        far = soft(np.maximum(r[:, 2], FOLDED) * size, FREE[0] * full, FREE[1] * full)
        far = np.where(r[:, 2] <= 1 + 1e-9, np.minimum(np.maximum(r[:, 2], FOLDED) * size, np.maximum(far, size * np.minimum(r[:, 2], 1))), far)
        ankle = hip + Q.rot(B, along(a + r[:, 0], b + r[:, 1]) * far[:, None])
        bend = Q.rot(B, Q.rot(Q.axis(X, -r[:, 0]), -Z if L["front"] else Z))         # the knee keeps its side as the leg leans
        knee, _ = MO.two_bone(hip, ankle, L["l1"], L["l2"], bend)
        out = [hip, knee, ankle]
        for i, w in ((3, L["T"] - L["A"]), (5, L["E"] - L["T"])):
            a, b = lean(w)
            out.append(out[-1] + Q.rot(B, along(a + r[:, i], b + r[:, i + 1]) * np.linalg.norm(w)))
        return out

    # ---- when and where each foot is down

    def spells(self):
        """Per leg [[first key, how many]] on the ground, no longer than the leg can sweep at this speed."""
        F, out = self.F, {}
        goes = lambda sweep: max(4, int(np.floor(sweep * self.h / self.v * FPS)) + 1) if self.v else F + 1
        for leg, spells in self.d["down"].items():
            r, most = [], goes(SWEEP)
            if leg in DOWN.get((self.plan, self.name), {}):
                spells = [DOWN[self.plan, self.name][leg]]
                if self.name == "Jump":
                    most = goes(PUSH_SWEEP)
            for a, b in spells:
                a, b = a * self.per_ms, b * self.per_ms
                first, last = int(np.ceil(a - 0.25)), int(np.floor(b + 0.25))
                if self.name == "Death":
                    if a > 0.05 * F:
                        continue
                    last = min(last, int(FALLS[0] * F * (0.75 if leg.startswith("front") else 1.0)))
                n = last - first + 1
                if n < 4 and first > 0 and last < F:
                    continue
                if self.v and n > most:
                    # the landing keeps its start, a push-off its end, the gallop its middle
                    first += (n - most) // 2 if self.ring else (n - most if leg.startswith("back") and a < 0.5 * F else 0)
                    n = most
                r.append([first, n])
            out[leg] = r
        if self.joins is not None:
            # the gallop's own spell runs into the jump's start and out of its end
            for leg, ((g, n),) in self.joins.down.items():
                G, r = self.joins.F, out[leg]
                r = [x for x in r if x[0] > 0 and x[0] + x[1] - 1 < F]
                on = [k for k in range(n) if (g + k) % G == 0]
                if on:
                    k = on[0]
                    r = [x for x in r if x[0] > n - k + 3 and x[0] + x[1] < F - k - 3]
                    r = [[0, n - k]] + r + [[F - k, k + 1]]
                else:                                              # a foot that comes down as the gallop's does is the same footfall
                    r = [[g, min(n, x[0] + x[1] - g)] if abs(x[0] - g) <= 3 and g <= JOIN[0] else x for x in r]
                out[leg] = r
        return out

    def lock(self):
        """Where each locked foot's toe joint goes, from the free legs: self.down (spells) and self.at (their places)."""
        l, H = self.lowered()
        P, Qw = MO.fk(self.sk, l, H)
        self.down, self.at = self.spells(), {}
        for leg, L in self.rig.legs.items():
            toe = self.free(leg, P, Qw)[3]
            for m, (a, n) in enumerate(self.down[leg]):
                i = (a + np.arange(n)) % self.F if self.ring else a + np.arange(n)
                t = np.arange(n) / FPS
                stuck = self.joins is not None and (a == 0 or a + n - 1 == self.F or a == self.joins.down[leg][0][0] <= JOIN[0])
                if not stuck and self.name != "Death":
                    a, n = self._held(leg, a, n, P, toe)
                    self.down[leg][m] = [a % self.F if self.ring else a, n]
                    i, t = (a + np.arange(n)) % self.F if self.ring else a + np.arange(n), np.arange(n) / FPS
                if not self.v:
                    first, last = a == 0, a + n - 1 >= self.F
                    self.at[leg, m] = L["down"].copy() if first or last or self.name == "Death" else np.array([np.median(toe[i, 0]), L["down"][1], np.median(toe[i, 2])])
                    continue
                j = self.joins
                if j is not None and a and a == j.down[leg][0][0] and a <= JOIN[0]:
                    self.at[leg, m] = j.at[leg, 0].copy()
                    continue
                if stuck:
                    self.at[leg, m] = np.array([L["down"][0], L["down"][1], j.toe[leg][0, 2] + self.v * (0 if a == 0 else (n - 1) / FPS)])
                    continue
                self.at[leg, m] = np.array([L["down"][0], L["down"][1], self._start(leg, i, P, toe)])

    def _start(self, leg, i, P, toe):
        """Where along the body the toe joint lands for a spell over the keys i: where the free leg has it, but no further than PULL from under the joint."""
        L, end, t = self.rig.legs[leg], leg.split("_")[0], np.arange(len(i)) / FPS
        under = np.median(P[i, L["chain"][0], 2]) + 0.5 * (L["T"] - L["A"])[2]
        mid = np.median(toe[i, 2] + self.v * t) - self.v * t[-1] / 2
        return under + np.clip(mid - under, -PULL[end] * self.h, PULL[end] * self.h) + self.v * t[-1] / 2

    def _held(self, leg, a, n, P, toe):
        """The part of a spell over which the leg can hold the foot with the body GIVE lower and the heel well up: the foot comes
        down later or leaves earlier than the source's, whose legs stretch."""
        L, F = self.rig.legs[leg], self.F
        i = (a + np.arange(n)) % F if self.ring else a + np.arange(n)
        t = np.arange(n) / FPS
        z = self._start(leg, i, P, toe) - self.v * t if self.v else np.full(n, L["down"][2] if a == 0 or a + n - 1 >= F else np.median(toe[i, 2]))
        hip = P[i, L["chain"][0]]
        far = np.hypot(hip[:, 1] - GIVE * self.h - L["down"][1], hip[:, 2] - z)
        ok = far < FIRM * (L["l1"] + L["l2"]) + 0.94 * np.linalg.norm(L["A"] - L["T"])
        lo, hi = 0, n
        while hi - lo > 4 and not ok[hi - 1] and a + hi - 1 != F:
            hi -= 1
        while hi - lo > 4 and not ok[lo] and a + lo != 0:
            lo += 1
        return a + lo, hi - lo

    # ---- the feet's way over all keys

    def feet(self):
        """Every leg's targets from the body as it is now lowered: self.toe, self.pitch, self.roll, self.tip..., and which keys are locked."""
        l, H = self.lowered()
        P, Qw = MO.fk(self.sk, l, H)
        self.toe, self.foot, self.end, self.on, self.knee = {}, {}, {}, {}, {}
        for leg, L in self.rig.legs.items():
            hip, knee, ankle, toe, tip = self.free(leg, P, Qw)
            off, on = np.zeros((self.F + 1, 3)), np.zeros(self.F + 1, bool)
            for m, (a, n) in enumerate(self.down[leg]):
                i = (a + np.arange(n)) % self.F if self.ring else a + np.arange(n)
                off[i] = self.at[leg, m] - np.outer(np.arange(n) / FPS, [0, 0, self.v]) - toe[i]
                on[i] = True
            if self.ring:
                off[-1], on[-1] = off[0], on[0]
            hold = on.copy()
            if self.joins is not None:
                hold[[0, -1]] = True
                off[[0, -1]] = self.joins.toe[leg][0] - toe[[0, -1]]
            off = filled(off, hold, self.ring)
            off[:, 1] *= self.near(on)                             # only the stride is carried through the air, so that the foot comes up as the source's
            self.toe[leg] = toe + off
            # the foot's lean and the toe's: on the ground flat, or as far tipped as the reach asks (`tipped`)
            self.foot[leg] = self._eased(ankle - toe, L["A"] - L["T"], on, (REACH if self.v else HEEL[0], HEEL[1]))
            self.end[leg] = self._eased(tip - toe, L["E"] - L["T"], on, (0.0, 0.0))
            self.on[leg], self.knee[leg] = on, (knee - hip, ankle - hip)
        self.P, self.Qw = P, Qw
        self.tipped()
        self.kept_up()
        if self.joins is not None:
            for leg in self.rig.legs:
                for mine, theirs in ((self.toe, self.joins.toe), (self.foot, self.joins.foot), (self.end, self.joins.end)):
                    for k, g, w in self.beside():
                        mine[leg][k] += w * (theirs[leg][g] - mine[leg][k])

    def near(self, on):
        """1 while a foot is down, 0 in the middle of its time in the air."""
        w = np.ones(self.F + 1)
        if self.name != "Death":
            for a, b in self.gaps(on):
                k = np.arange(a, b)
                w[k % self.F if self.ring else k] = 1 - np.sin(np.pi * (k - a + 1) / (b - a + 1)) ** 2
            if self.ring:
                w[-1] = w[0]
        return w

    def _eased(self, v, v0, on, room):
        """The world lean (forward, side) of a stretch that is `v`, its rest being v0, held within room (degrees) of rest while on the ground."""
        ang = lambda u: np.arctan2(u[..., 2], u[..., 1])
        a = np.unwrap(ang(v))
        a -= 2 * np.pi * np.round((a[0] - ang(v0)) / (2 * np.pi))
        a -= ang(v0)
        size = np.linalg.norm(v0)
        b = np.arcsin(np.clip(v[:, 0] / size, -1, 1)) - np.arcsin(np.clip(v0[0] / size, -1, 1))
        want = np.clip(a, *np.radians(room))
        return np.stack([a + filled(want - a, on, self.ring), b + filled(-b, on, self.ring)], 1)

    @staticmethod
    def _dir(v0, ab):
        """A stretch v0 leaned (forward, side) by those angles in the world."""
        size = np.linalg.norm(v0)
        a, b = np.arctan2(v0[2], v0[1]) + ab[:, 0], np.arcsin(np.clip(v0[0] / size, -1, 1)) + ab[:, 1]
        return size * np.stack([np.sin(b), np.cos(b) * np.cos(a), np.cos(b) * np.sin(a)], 1)

    def tipped(self):
        """The heel comes up where a locked leg would else not reach, and as smoothly as the rest goes."""
        tries = np.radians(np.arange(REACH if self.v else HEEL[0], HEEL[1] + 25, 1.0))
        for leg, L in self.rig.legs.items():
            on = self.on[leg]
            if not on.any():
                continue
            own = self.foot[leg][:, 0]
            A = self.toe[leg][:, None] + Q.rot(Q.axis(X, tries), L["A"] - L["T"])[None]
            far = np.linalg.norm(A - self.P[:, L["chain"][0]][:, None], axis=2)
            full = L["l1"] + L["l2"]
            cost = (np.degrees(tries - own[:, None]) / 14) ** 2 + (np.maximum(far - MO.leg_limit(self.rig, L), 0) / (0.006 * self.h)) ** 2 \
                + (np.maximum(0.55 * full - far, 0) / (0.02 * self.h)) ** 2
            k = np.clip(np.argmin(cost, 1), 1, len(tries) - 2)
            r = np.arange(len(k))
            a, b, c = (cost[r, k + i] for i in (-1, 0, 1))
            best = tries[k] + np.clip((a - c) / np.maximum(2 * (a - 2 * b + c), 1e-9), -0.5, 0.5) * np.radians(1.0)
            if not self.v:                                       # a standing foot stays as it stands unless its leg needs it
                best = np.where(far[r, np.argmin(np.abs(tries))] <= MO.leg_limit(self.rig, L) + 1e-6, own, best)
            more = filled(best - own, on, self.ring)
            if self.joins is not None:
                hold = on.copy()
                hold[[0, -1]] = True
                more = best - own
                more[[0, -1]] = self.joins.foot[leg][0, 0] - own[[0, -1]]
                more = filled(more, hold, False)
            self.foot[leg][:, 0] = own + evened(more, 1.6, self.ring)
        if self.joins is not None:
            for leg in self.rig.legs:                           # the rest of the pose at both ends is the gallop's too
                for mine, theirs in ((self.foot, self.joins.foot), (self.end, self.joins.end)):
                    x = mine[leg]
                    near = 1 - window(self.F, 7)
                    first = np.arange(self.F + 1) < self.F / 2
                    gap = np.where(first[:, None], theirs[leg][0] - x[0], theirs[leg][0] - x[-1])
                    x += near[:, None] * gap

    def kept_up(self):
        """No foot under the ground, by its lowest skin; and one in the air clears it."""
        for leg, L in self.rig.legs.items():
            on = self.on[leg]
            clear = np.zeros(self.F + 1)
            if self.name != "Death":
                for a, b in self.gaps(on):
                    k = np.arange(a, b)
                    clear[k % self.F if self.ring else k] = self.h * (LIFT + CLEAR * min(1, (b - a) / 10) * np.sin(np.pi * (k - a + 1) / (b - a + 1)))
                if self.ring:
                    clear[-1] = clear[0]
            for _ in range(3):
                l, H, _ = self.solved([leg])
                P, Qw = MO.fk(self.sk, l, H)
                low = self.skin.low(P, Qw, self.skin.foot[leg])
                need = np.maximum(clear - low, 0) if not on.all() else np.maximum(-low, 0)
                if self.joins is not None:
                    need[[0, -1]] = 0
                if need.max() < 1e-4 * self.h:
                    break
                self.toe[leg][:, 1] += np.where(on, need, evened(need, 1.0, self.ring, 1))

    def gaps(self, on):
        """The spells a foot is in the air: [first key, key after the last)."""
        F = self.F
        if on.all() or not on.any():
            return [] if on.all() else [(0, F + 1)]
        d = np.r_[on[:-1], on[:-1]] if self.ring else on
        e = np.flatnonzero(np.diff(np.r_[1, d.astype(int), 1]))
        r = [(a, b) for a, b in zip(e[::2], e[1::2])]
        if self.ring:
            r = [(a, b) for a, b in r if a < F and b < 2 * F and not (a == 0 and not on[F - 1])]
        return r

    # ---- how far the body comes down for the locked legs

    def sunk(self):
        """One round: more drop where a locked leg is asked past FIRM; the most that was still asked."""
        worst = 0.0
        for end in ("front", "back"):
            over = np.zeros(self.F + 1)
            for leg, L in self.rig.legs.items():
                if L["front"] == (end == "front"):
                    A = self.toe[leg] + self._dir(L["A"] - L["T"], self.foot[leg])
                    d = np.linalg.norm(A - self.P[:, L["chain"][0]], axis=1)
                    limit = max(FIRM * (L["l1"] + L["l2"]), float(np.linalg.norm(L["A"] - L["R"])) + 1e-3 * self.h)
                    over = np.maximum(over, np.where(self.on[leg], d - limit, 0))
            worst = max(worst, float(over.max()))
            self.need[end] = self.need[end] + 1.2 * over
            self.drop[end] = evened(self.need[end], 2.5, self.ring, 2)        # evened out afresh each round: over and over, it would spread to the whole clip
            if self.joins is not None:
                for k, g, w in self.beside():
                    self.drop[end][k] += w * (self.joins.drop[end][g] - self.drop[end][k])
            elif not self.v and self.name != "Death":
                self.drop[end] = self.drop[end] * window(self.F, 6)
        return worst

    def under(self):
        """One round: the body up where an elbow, a knee or the belly is in the ground; the most that was."""
        l, H, _ = self.solved()
        feet = np.any(list(self.skin.foot.values()), 0) | self.skin.part["tail"]
        left = np.maximum(-self.skin.low(*MO.fk(self.sk, l, H), ~feet), 0)
        if left.max() > 0:
            self.hips[:, 1] += evened(left, 1.5, self.ring, 2) * (window(self.F, 6) if self.joins is not None else 1)
        return float(left.max())

    # ---- the pose

    def solved(self, legs=None):
        """(turns, the hips' path, how far each locked leg is asked to reach, of its length)."""
        l, H = self.lowered()
        P, Qw, asked = self.P, self.Qw, {}
        for leg in legs or self.rig.legs:
            L = self.rig.legs[leg]
            ch, full = L["chain"], L["l1"] + L["l2"]
            B = Qw[:, self.sk.ix("chest" if L["front"] else "hips")]
            side = Q.rot(B, X)
            hip = P[:, ch[0]]
            fv = self._dir(L["A"] - L["T"], self.foot[leg])
            u = self.toe[leg] + fv - hip
            d = np.linalg.norm(u, axis=1)
            asked[leg] = float((d / full)[self.on[leg]].max()) if self.on[leg].any() else 0.0
            stood = float(np.linalg.norm(L["A"] - L["R"]))
            most = max(0.998 * full, min(stood, 0.9995 * full))
            free = np.where(d <= stood, np.minimum(d, most), soft(d, max(FREE[0] * full, min(stood, 0.98 * full)), max(FREE[1] * full, min(stood, 0.98 * full) + 0.004 * full)))
            A = hip + u * (np.where(self.on[leg], np.minimum(d, most), free) / d)[:, None]
            bend, line = self.knee[leg]                          # the knee goes along with the leg, on the side it had
            K, _ = MO.two_bone(hip, A, L["l1"], L["l2"], Q.rot(Q.between(line, A - hip), bend))
            T = A - fv
            E = self._dir(L["E"] - L["T"], self.end[leg])
            up = Qw[:, self.sk.parent[ch[0]]]
            for j, a, b in ((ch[0], L["K"] - L["R"], K - hip), (ch[1], L["A"] - L["K"], A - K), (ch[2], L["T"] - L["A"], T - A), (ch[3], L["E"] - L["T"], E)):
                q = Q.aim(a, X, b, side)
                own = Q.norm(Q.mul(Q.inv(up), q))
                if j in ch[2:] and self.name != "Death":       # short legs fold the wrist nearly in half to take the source's turns
                    own = np.where(own[:, 3:] < 0, -own, own)
                    turn = Q.angle(own)
                    k = np.where(self.on[leg], 1.0, soft(turn, *np.radians(TOES if j == ch[3] else WRIST if L["front"] else HOCK)) / np.maximum(turn, 1e-9))
                    own = Q.slerp(np.tile(Q.I, (self.F + 1, 1)), own, k)
                    q = Q.norm(Q.mul(up, own))
                l[:, j] = own
                up = q
        return l, H, asked

    def fit(self) -> "Move":
        self.lock()
        for k in range(14):
            self.feet()
            if self.name == "Death":
                break
            up = self.under()
            if max(self.sunk(), up) < 5e-4 * self.h:
                break
        for _ in range(4):
            self.feet()
            self.turned, self.hips_t, self.asked = self.solved()
            if self.name == "Death":
                self.laid()
            self.tail()
            left = np.maximum(-self.skin.low(*MO.fk(self.sk, self.turned, self.hips_t), self.skin.part["tail"]), 0)
            if self.name == "Death" or left.max() < 4e-3 * self.h:
                break
            self.hips[:, 1] += evened(left, 2.0, self.ring, 2) * (window(self.F, 6) if not self.ring else 1)      # what the tail may not be turned, the body stays up
        if self.name == "Death":                                       # an ear, or the ribs between two keys of the fall
            left = np.maximum(-self.skin.low(*MO.fk(self.sk, self.turned, self.hips_t), np.ones(len(self.skin.V), bool)), 0)
            self.hips_t[:, 1] += evened(left, 1.0, False, 2)
        self.cleared()
        if self.ring:
            self.turned[-1], self.hips_t[-1] = self.turned[0], self.hips_t[0]
        elif self.joins is not None:
            self.turned[[0, -1]], self.hips_t[[0, -1]] = self.joins.turned[0], self.joins.hips_t[0]
        else:
            self.met()
        self.turned = Q.continuous(self.turned)
        return self

    def met(self):
        """A standing move starts, and but for a death ends, exactly as Idle starts, whatever the legs' lengths."""
        first = standing(self.rig)
        k = np.arange(self.F + 1)
        for e, near in ((0, 1 - MO.smooth(k / 6)), (-1, 1 - MO.smooth((self.F - k) / 6))):
            if e and self.name == "Death":
                break
            gap = Q.norm(Q.mul(Q.inv(self.turned[e]), first[0]))
            gap = np.where(gap[:, 3:] < 0, -gap, gap)
            for i in np.flatnonzero(near):
                self.turned[i] = Q.norm(Q.mul(self.turned[i], Q.slerp(np.tile(Q.I, (len(gap), 1)), gap, float(near[i]))))
            self.hips_t += near[:, None] * (first[1] - self.hips_t[e])
            self.turned[e], self.hips_t[e] = first

    def told(self) -> list:
        """What does not fit this animal well, in words."""
        out, h = [], self.h
        far = {k: v for k, v in self.asked.items() if v > 1.0 and self.name != "Death"}
        if far:
            out.append(f"{', '.join(far)} would have to be longer than it is to hold the foot still ({max(far.values()):.1%} of its length): the foot may slip")
        dip = max(float(d.max()) for d in self.drop.values()) / h
        if dip > DEEP:
            out.append(f"the body comes down {dip:.0%} of its hip height for the feet to reach the ground: the legs are short for this move")
        turn = np.degrees(Q.angle(Q.mul(Q.inv(self.turned[:-1]), self.turned[1:])))
        if turn.max() > JERK:
            k, j = np.unravel_index(turn.argmax(), turn.shape)
            out.append(f"{self.sk.names[j]} turns {turn.max():.0f} degrees from one key to the next at {k / FPS:.2f} s")
        fore, other = folds_allowed(self.name.lower(), self.plan)
        folds = np.degrees(Q.angle(self.turned)).max(0)
        far = [f"{n} by {a:.0f}" for n, a in zip(self.sk.names, folds) if a > (fore if n.startswith("front_foot_") else other)]
        if far:
            out.append(f"{', '.join(far)} degrees: folded further than a leg should in this move, which this animal's build does not suit (short legs, a long body, a joint out of line)")
        return out

    # ---- a fallen body

    def laid(self):
        """The fallen body laid on the ground by its skin: the trunk tipped level and brought to rest on its lowest skin, then the
        neck and head, the legs and the tail raised off the floor by turning them at their roots."""
        sk, F = self.sk, self.F
        l, H, skin = self.turned, self.hips_t, self.skin
        lying = MO.smooth((np.arange(F + 1) / F - FALLS[0]) / (FALLS[1] - FALLS[0]))
        # it lies on its ribs and shoulder, its belly and thigh
        fore, hind = (np.isin(np.array(sk.names)[skin.W.argmax(1)], names) for names in (
            ["chest", "spine_2", "front_shoulder_l", "front_shoulder_r", "front_upper_l", "front_upper_r"], ["hips", "spine_1", "back_thigh_l", "back_thigh_r"]))
        last = lambda q: MO.fk(sk, q[None], H[-1:])
        best = None
        for deg in np.arange(-20.0, 20.5, 1.0):
            q = l[-1].copy()
            q[sk.ix("hips")] = Q.mul(Q.axis(X, np.radians(deg)), q[sk.ix("hips")])
            P, Qw = last(q)
            gap = abs(skin.low(P, Qw, fore)[0] - skin.low(P, Qw, hind)[0]) + 2e-4 * self.h * abs(deg)
            if best is None or gap < best[0]:
                best = (gap, deg)
        j = sk.ix("hips")
        l[:, j] = Q.norm(Q.mul(Q.axis(X, np.radians(best[1]) * lying), l[:, j]))
        P, Qw = MO.fk(sk, l, H)
        low = skin.low(P, Qw, fore | hind)
        # up where it is in the ground, and at the end down as well onto it
        need = np.maximum(-low, 0) * (1 - lying) - low * lying
        up = evened(need, 2.0, False)
        H[:, 1] += up + np.maximum(evened(np.maximum(need - up, 0), 1.0, False, 2), 0)
        self.raised(["neck_1", "neck_2", "head"], (0.45, 0.3, 0.25), skin.part["head"])
        for leg, ch in sk.legs.items():
            self.raised([sk.names[ch[0]]], (1.0,), skin.part[leg])
            self.raised([sk.names[ch[1]]], (1.0,), skin.foot[leg], fall=SINKS["leg"] * lying)

    def raised(self, bones, share, who, about=None, ease=1.5, fall=None, most=None):
        """Turns a limb up at its joints until its lowest skin is on the ground, where it would be under it. about: the axis (F, 3) it turns
        about; left out, the level one that lifts it straight up. fall: (F,) degrees it may also sink, where it hangs above the ground.
        most: how far, in degrees, each of the bones may be turned from how it stands."""
        if not who.any():
            return
        sk, l, H = self.sk, self.turned, self.hips_t
        js = [sk.ix(b) for b in bones]
        up = np.zeros(self.F + 1)
        base = l.copy()

        def turned(a):
            q = base.copy()
            for i, (j, k) in enumerate(zip(js, share)):
                _, Qw = MO.fk(sk, q, H)
                inner = Q.rot(Q.inv(Qw[:, sk.parent[j]]), axis)
                q[:, j] = Q.norm(Q.mul(_about(inner, k * a), q[:, j]))
                if most is not None:
                    x = np.where(q[:, j, 3:] < 0, -q[:, j], q[:, j])
                    far, m = Q.angle(x), np.radians(most[i])
                    q[:, j] = Q.slerp(np.tile(Q.I, (self.F + 1, 1)), x, np.minimum(far, m) / np.maximum(far, 1e-9))
            return q

        P, Qw = MO.fk(sk, base, H)
        if about is None:
            end = P[:, js[-1]] + Q.rot(Qw[:, js[-1]], sk.tip[js[-1]] - sk.pos[js[-1]])
            if len(js) == 1 and js[0] in sum(sk.legs.values(), []):
                ch = next(c for c in sk.legs.values() if js[0] in c)
                end = P[:, ch[3]] + Q.rot(Qw[:, ch[3]], sk.tip[ch[3]] - sk.pos[ch[3]])
            d = end - P[:, js[0]]
            flat = np.stack([d[:, 2], 0 * d[:, 0], -d[:, 0]], 1)            # d x up
            flat = -flat
            n = np.linalg.norm(flat, axis=1, keepdims=True)
            axis = np.where(n > 0.15 * self.h, flat / np.maximum(n, 1e-9), X)
            axis = np.stack([evened(axis[:, k], 2.0, False) for k in range(3)], 1)
            axis /= np.maximum(np.linalg.norm(axis, axis=1, keepdims=True), 1e-9)
        else:
            axis = about
        if fall is not None:                                   # down as far as it may, or to the ground
            steps = np.linspace(0, 1, 9)
            low = np.stack([self.skin.low(*MO.fk(sk, turned(-k * np.radians(fall)), H), who) for k in steps])
            free = np.cumprod(low > 0, 0).sum(0) - 1
            up = -evened(steps[np.maximum(free, 0)] * np.radians(fall), ease, self.ring)
        for _ in range(3):                                     # again after it is evened out
            more = np.zeros(self.F + 1)
            for _ in range(14):
                low = self.skin.low(*MO.fk(sk, turned(up + more), H), who)
                if low.min() > -1e-3 * self.h:
                    break
                more = np.minimum(more + np.where(low < -1e-3 * self.h, np.maximum(-low / (0.7 * self.h), 0.01), 0), np.radians(75))
            if more.max() == 0:
                break
            up = up + evened(more, ease, self.ring, int(ease) + 1)
        self.turned[:] = turned(up)

    # ---- the tail and the ears

    def tail(self):
        """The tail and the ears follow on springs, held near how they stand; then the tail is raised where its skin is in the ground."""
        sk = self.sk
        tails = sk.chains.get("tail", [])
        hangs = bool(tails) and sk.tip[tails[-1]][1] < 0.5 * self.h
        for name, chain in sk.chains.items():
            if not chain or not name.startswith(("tail", "ear")):
                continue
            limits = TAIL if name == "tail" else (18.0,)
            if name == "tail" and (self.v or self.name == "Attack_2"):
                on = np.ones(self.F + 1) if self.v else MO.keys(self.t / self.t[-1], [(0, 0), (0.4, 0), (0.6, 1.4), (0.75, 1.2), (0.95, 0), (1, 0)])
                for j, k in zip(chain, (0.7, 0.3)):
                    MO.turn(self.turned, sk, sk.names[j], Q.axis(X, np.radians(STREAM[hangs] * k) * on))
            self.sprung(chain, (1.4 if hangs else 2.2) if name == "tail" else 4.0, limits)
        if not tails or not self.skin.part["tail"].any():
            return
        names, share = [sk.names[j] for j in tails], (0.5, 0.3, 0.12, 0.08)
        if self.name == "Death":
            lying = MO.smooth((np.arange(self.F + 1) / self.F - FALLS[0]) / (1 - FALLS[0]))
            self.raised(names, share, self.skin.part["tail"], ease=3.0, fall=SINKS["tail"] * lying, most=RAISED)
            self.starts(tails)
            return
        if self.joins is not None:                                     # still the gallop's at both ends
            for k, g, w in self.beside(TAILS):
                self.turned[k, tails] = Q.slerp(self.turned[k, tails], self.joins.turned[g, tails], w)
        elif not self.ring:
            w = window(self.F, 6)
            for j in tails:
                self.turned[:, j] = Q.slerp(np.tile(Q.I, (self.F + 1, 1)), self.turned[:, j], w)
        side = Q.rot(MO.fk(sk, self.turned, self.hips_t)[1][:, sk.ix("hips")], X)
        self.raised(names, share, self.skin.part["tail"], side, 3.0, most=RAISED)
        self.starts(tails)

    def cleared(self):
        """The tail out of the way of the hind legs, and nothing of it lower for that."""
        if self.skin.tail is not None:
            self.turned = self.skin.tail.clear(self.turned, self.hips_t, getattr(self, "fps", FPS), self.ring, (True, self.name != "Death"))

    def starts(self, tails):
        """A one-shot's tail begins, and but for a dead one's ends, as it stands: raising it off the ground is spread over the keys near by."""
        k = np.arange(self.F + 1)
        w = MO.smooth(np.minimum(k if self.name == "Death" else np.minimum(k, self.F - k), 6) / 6)
        if not self.ring and self.joins is None:
            for j in tails:
                self.turned[:, j] = Q.slerp(np.tile(Q.I, (self.F + 1, 1)), self.turned[:, j], w)

    def sprung(self, chain, hz, limits):
        """A chain's bones follow their rigid places through damped springs (motion.springs), each held within its limit of how it stands."""
        sk, l = self.sk, self.turned
        P, Qw = MO.fk(sk, l, self.hips_t)
        # a short bone swings as slowly as a long one: its point is taken further out
        arm = [(sk.tip[j] - sk.pos[j]) * max(1, 0.2 * self.h / max(sk.length(j), 1e-6)) for j in chain]
        with_it = (1 - DRAG) * P[:, chain[0]][:, None]                 # most of the body's own travel does not swing it
        rigid = np.stack([P[:, j] + Q.rot(Qw[:, j], a) for j, a in zip(chain, arm)], 1) - with_it
        dt, w = 1.0 / getattr(self, "fps", FPS) / 4, 2 * np.pi * hz
        way = np.concatenate([rigid[:-1]] * 3 + [rigid]) if self.ring else rigid
        if self.joins is not None:
            way = np.concatenate([self.joins.rigid[chain[0]][:-1]] * 3 + [rigid])
        self.rigid = getattr(self, "rigid", {})
        self.rigid[chain[0]] = rigid
        x, vel, out = way[0].copy(), np.zeros_like(way[0]), np.zeros_like(way)
        for f, goal in enumerate(way):
            for _ in range(4):
                vel += (w * w * (goal - x) - 0.9 * w * vel) * dt
                x = x + vel * dt
            out[f] = x
        out = out[-(self.F + 1):]
        if self.ring:
            out[-1] = out[0]
        elif self.joins is None and self.name != "Death":
            out = rigid + (out - rigid) * window(self.F, 8)[:, None, None]
        out = out + with_it
        for i, j in enumerate(chain):
            P, Qw = MO.fk(sk, l, self.hips_t)
            q = Q.mul(Q.between(Q.rot(Qw[:, j], sk.tip[j] - sk.pos[j]), out[:, i] - P[:, j]), Qw[:, j])
            q = Q.norm(Q.mul(Q.inv(Qw[:, sk.parent[j]]), q))
            q = np.where(q[:, 3:] < 0, -q, q)
            a = Q.angle(q)
            m = np.radians(limits[min(i, len(limits) - 1)])
            l[:, j] = Q.slerp(np.tile(Q.I, (self.F + 1, 1)), q, soft(a, 0.6 * m, m) / np.maximum(a, 1e-9))


def _about(axis, a):
    """Turns by a (F,) about unit axes (F, 3)."""
    return np.concatenate([axis * np.sin(a / 2)[:, None], np.cos(a / 2)[:, None]], 1)


def standing(rig):
    """(turns, the hips' place) Idle starts with."""
    c = MO.idle(rig)
    return c.local[0], c.hips_t[0]


# ------------------------------------------------------------------------------------------------ what the rest of the code asks for

def gallop_of(rig, skin, plan) -> Move:
    real = rig.hip_h * rig.scale
    F = max(LEAST, int(round(SECONDS[plan] * real ** POWER * FPS)))
    return Move(rig, skin, plan, "Run", F / FPS, STRIDE * rig.hip_h * FPS / F).fit()


def made(rig, skin, plan, name, gallop: Move | None = None) -> Move:
    """One move on this skeleton. The jump needs the gallop it runs out of and into (made here when it is not given)."""
    if name not in MOVES[plan]:
        raise ValueError(f"no move {name} for this animal: it has {', '.join(offered(plan))}")
    if name == "Run":
        return gallop or gallop_of(rig, skin, plan)
    seconds = source(SOURCE[plan])["moves"][name]["seconds"] / 1000
    if name != "Jump":
        return Move(rig, skin, plan, name, seconds).fit()
    g = gallop or gallop_of(rig, skin, plan)
    return Move(rig, skin, plan, name, JUMP[plan] * seconds * g.F / FPS / (g.d["seconds"] / 1000), g.v, g).fit()


def own(rig, skin, name, nose) -> MO.Clip:
    """motion.py's own Idle or Eat, its tail and ears on the springs used here."""
    clip = MO.idle(rig) if name == "Idle" else MO.eat(rig, nose)
    k = Move.__new__(Move)
    k.rig, k.skin, k.sk, k.name, k.h, k.v, k.ring, k.joins = rig, skin, rig.sk, name, rig.hip_h, 0.0, True, None
    k.F, k.fps, k.turned, k.hips_t = len(clip.local) - 1, clip.fps, clip.local, clip.hips_t
    k.tail()
    k.cleared()
    k.raised(["neck_1"], (1.0,), skin.part["head"], np.tile(-X, (k.F + 1, 1)), 3.0)        # a broad muzzle goes no deeper than the grass
    k.turned[-1] = k.turned[0]
    clip.local = Q.continuous(k.turned)
    return clip


NOTE = {"Run": "A loop in place: move the model forward at speed_m_per_s (file metres) while it plays.",
        "Jump": "Starts and ends on the first moment of Run, and goes forward at the same speed_m_per_s: play it once in the gallop's place.",
        "Death": "Plays once; hold its last moment.",
        None: "Plays once, standing; starts and ends as the animal stands."}


def clip_of(move: Move, plan: str, name: str | None = None) -> MO.Clip:
    """The move as a clip of motion.py, with what a game needs in its extras."""
    v, scale, h = move.v, move.rig.scale, move.h
    extras = dict(loop=move.ring, fps=FPS, frames=move.F, locomotion="in_place" if v else "stationary", speed_m_per_s=round(float(v), 4),
                  move=move.name.lower(), note=NOTE.get(move.name, NOTE[None]))
    info = dict(hip_height_m=round(float(h), 4), seconds=round(move.F / FPS, 3), moves=list(offered(plan)),
                dip_share_of_hip=round(float(max(d.max() for d in move.drop.values()) / h), 4))
    if v:
        extras.update(speed_at_real_height_m_per_s=round(float(v * scale), 4), gait="gallop" if move.ring else move.name.lower())
        info.update(stride_over_hip=STRIDE, froude=round(float((v * scale) ** 2 / (MO.G * h * scale)), 3))
    if move.ring:
        extras.update(MO.change_speeds(move.rig, plan, "gallop"), left_hind_lands_s=round(move.down["back_l"][0][0] / FPS, 4))
    info["notes"] = move.told()
    return MO.Clip(name or move.name, FPS, move.turned, move.hips_t, extras, move.on, info)


def on_model(m, move: str, name: str | None = None):
    """A move for an edit session's model (rigged by rig_auto and skinned), or motion.py's own Idle or Eat: (clip in clips.py's form, info)."""
    import clips as CL
    import walk as WK
    sk, scale, sole, plan = WK._measured(m)
    rig, skin = MO.Rig(sk, scale, sole, 1.0), Skin(sk, m.P, m.W, m.F)
    if move in OWN:
        c = own(rig, skin, move, sk.tip[sk.ix("head")])
        c.name = name or move
        c.extras["move"] = move.lower()
        c.info.update(notes=[], moves=list(offered(plan)))
    else:
        c = clip_of(made(rig, skin, plan, move), plan, name)
    return CL.keyed(sk, c), dict(c.info, plan=plan, real_height_m=m.meta.get("height_m"))


def poses(m, gallop: Move | None = None) -> dict:
    """Every move this model's skeleton makes, as {name: (joint places, turns)}: what a skin may be fitted to. With the Eat,
    which bends the neck further than any of them, and without the Idle."""
    import walk as WK
    sk, scale, sole, plan = WK._measured(m)
    rig, skin = MO.Rig(sk, scale, sole, 1.0), Skin(sk, m.P, m.W, m.F)
    g = gallop or gallop_of(rig, skin, plan)
    out = {n: MO.fk(sk, k.turned, k.hips_t) for n in MOVES[plan] for k in [made(rig, skin, plan, n, g)]}
    e = own(rig, skin, "Eat", sk.tip[sk.ix("head")])
    return {**out, "Eat": MO.fk(sk, e.local, e.hips_t)}
