"""Motion made for this animal's own skeleton: gait cycles and actions built from timing rules and keyed curves, with
the classic principles written in as keys (anticipation before a move, overshoot past its end, a settle back),
feet locked to the ground by inverse kinematics, and springs on the tail and ears. No template clip is read.

Timing comes from the animal's real size (its height in metres, docs/decisions.md D31) by dynamic similarity
(R. McN. Alexander, "The gaits of bipedal and quadrupedal animals", 1984): animals of different sizes walk alike at
the same Froude number Fr = v^2 / (g h), h the hip height, and their stride length follows lambda / h = 2.3 Fr^0.3.
A walk is taken at Fr 0.2, a trot comes to about 0.6 (less under 0.3 m: trot.LEAST); the walk is a lateral sequence (hind, fore on the same side, a
quarter cycle apart), the trot diagonal pairs (walk.py, trot.py). Speeds are written into each clip's extras in the file's metres.

Clips play in place: the model's root never moves, a planted foot slides backwards at exactly the clip's speed, so
in the game, moved forward at extras.speed_m_per_s, the foot stays still on the ground.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.interpolate import PchipInterpolator

import quat as Q
from skeleton import Skeleton

G = 9.81
FPS = 30
GAIT_FPS = 60  # walking clips key twice as often: a planted foot stays locked between keys too
X, Y, Z = np.eye(3)


@dataclass
class Clip:
    name: str
    fps: int
    local: np.ndarray        # (F, J, 4) local turns, frame F-1 == frame 0 for a loop
    hips_t: np.ndarray       # (F, 3) hips translation under root
    extras: dict
    planted: dict = field(default_factory=dict)   # leg -> (F,) bool, the feet the clip says are on the ground
    info: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------------------------- curves and keys

def keys(t, pts, period=None):
    """A smooth curve through (time, value) keys that never swings past them (monotone cubic): anticipation and
    overshoot are keys of their own, so each shows exactly as large as it is written."""
    pts = sorted(pts, key=lambda p: p[0])
    pts = [p for i, p in enumerate(pts) if i == 0 or p[0] > pts[i - 1][0] + 1e-9]  # a key twice: the first wins
    ts, vs = np.array([p[0] for p in pts], float), np.array([p[1] for p in pts], float)
    if period is not None:
        ts = np.r_[ts[-2:] - period, ts, ts[:2] + period]
        vs = np.r_[vs[-2:], vs, vs[:2]]
        return PchipInterpolator(ts, vs)(np.mod(t, period))
    return PchipInterpolator(ts, vs, extrapolate=False)(np.clip(t, ts[0], ts[-1]))


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


# ---------------------------------------------------------------------------------------------- forward kinematics

def parents_first(parent) -> list[int]:
    """Bone numbers with every parent before its children (a bone added by hand comes last in the list, also when
    others hang from it)."""
    def depth(j):
        return 0 if parent[j] < 0 else 1 + depth(parent[j])
    return sorted(range(len(parent)), key=depth)


def fk(sk: Skeleton, local, hips_t):
    F, J = local.shape[:2]
    off = sk.local_offsets()
    Pw, Qw = np.zeros((F, J, 3)), np.zeros((F, J, 4))
    hj = sk.ix("hips")
    for j in parents_first(sk.parent):
        p = sk.parent[j]
        if p < 0:
            Pw[:, j] = sk.pos[j]
            Qw[:, j] = local[:, j]
            continue
        o = hips_t if j == hj else np.broadcast_to(off[j], (F, 3))
        Pw[:, j] = Pw[:, p] + Q.rot(Qw[:, p], o)
        Qw[:, j] = Q.norm(Q.mul(Qw[:, p], local[:, j]))
    return Pw, Qw


def turn(local, sk, name, q):
    """Add a turn to a bone's local turn (q (F,4) or (4,))."""
    j = sk.ix(name)
    local[:, j] = Q.norm(Q.mul(local[:, j], np.broadcast_to(q, local[:, j].shape)))


def two_bone(R, A, l1, l2, pole):
    """Knee position for a two-bone leg from root R to ankle A (each (F,3)), the knee bending towards pole."""
    d = A - R
    dist = np.linalg.norm(d, axis=1)
    reach = dist / (l1 + l2)
    dc = np.clip(dist, abs(l1 - l2) + 1e-6, (l1 + l2) * 0.9999)
    dh = d / np.maximum(dist, 1e-9)[:, None]
    p = pole - dh * np.sum(pole * dh, 1, keepdims=True)
    p /= np.maximum(np.linalg.norm(p, axis=1, keepdims=True), 1e-9)
    a = (l1 * l1 - l2 * l2 + dc * dc) / (2 * dc)
    h = np.sqrt(np.maximum(l1 * l1 - a * a, 0))
    return R + dh * a[:, None] + p * h[:, None], reach


# ---------------------------------------------------------------------------------------------- the animal's body

class Rig:
    """What the clips need to know about this skeleton: leg lengths, rest positions, how big the animal really is."""

    def __init__(self, sk: Skeleton, real_scale: float, sole: dict, plan_fold: float):
        """sole: each paw's lowest point above the ground at rest (0 for a paw standing on it)."""
        self.sk = sk
        self.scale = real_scale          # real metres per file metre
        self.fold = plan_fold
        self.legs = {}
        for leg, ch in sk.legs.items():
            up, lo, ft, toe = ch
            R, K, A, T, E = sk.pos[up], sk.pos[lo], sk.pos[ft], sk.pos[toe], sk.tip[toe]
            # a planted paw stands on the ground, also where the model stands it a little above (its lowest point
            # at rest is sole[leg]): `down` is where its toe joint goes whenever the paw is down
            down = T - np.array([0.0, sole.get(leg, 0.0), 0.0])
            self.legs[leg] = dict(chain=ch, l1=np.linalg.norm(K - R), l2=np.linalg.norm(A - K), R=R, K=K, A=A, T=T, E=E,
                                  down=down, front=leg.startswith("front"),
                                  side=1.0 if leg.endswith("_l") else -1.0)
        self.hip_h = float(np.mean([L["R"][1] for L in self.legs.values()]))
        self.rest_local = np.tile(Q.I, (len(sk.names), 1))
        self.hips_rest = sk.pos[sk.ix("hips")] - sk.pos[sk.ix("root")]

    def blank(self, F):
        return np.tile(Q.I, (F, len(self.sk.names), 1)), np.tile(self.hips_rest, (F, 1))

    def legs_ik(self, local, hips_t, toe_at, foot_pitch, toe_pitch):
        """Set every leg's bones so its toe joint is at toe_at[leg] (F,3), the foot bone turned from its rest
        direction by foot_pitch[leg] (radians about the side axis X; + brings the ankle forward over the toe) and the
        toe bone by toe_pitch[leg]."""
        sk = self.sk
        Pw, Qw = fk(sk, local, hips_t)
        reach = {}
        for leg, L in self.legs.items():
            up, lo, ft, toe = L["chain"]
            par = sk.parent[up]
            body = Qw[:, sk.ix("chest" if L["front"] else "hips")]
            side = Q.rot(body, X)
            R = Pw[:, up]
            T = toe_at[leg]
            fv = L["A"] - L["T"]
            # the foot and toe turn in the world's frame (the animal never turns its heading in a clip): a planted paw
            # stays flat however the body rolls or tips
            A = T + Q.rot(Q.axis(X, foot_pitch[leg]), fv)
            pole = Q.rot(body, -Z if L["front"] else Z)
            K, reach[leg] = two_bone(R, A, L["l1"], L["l2"], pole)
            q_up = Q.aim(L["K"] - L["R"], X, K - R, side)
            q_lo = Q.aim(L["A"] - L["K"], X, A - K, side)
            q_ft = Q.aim(L["T"] - L["A"], X, T - A, side)
            toe_dir = Q.rot(Q.axis(X, toe_pitch[leg]), L["E"] - L["T"])
            q_toe = Q.aim(L["E"] - L["T"], X, toe_dir, side)
            Qp = Qw[:, par]
            for j, qw in ((up, q_up), (lo, q_lo), (ft, q_ft), (toe, q_toe)):
                local[:, j] = Q.norm(Q.mul(Q.inv(Qp), qw))
                Qp = qw
        return local, reach


# ---------------------------------------------------------------------------------------------- gaits

GAITS = {
    # when each foot comes down, as a share of the cycle, and the walk's Froude number. What else a gait is made of stands
    # with its maker (walk.py, trot.py)
    "Walk": dict(fr=0.2, phase=dict(back_l=0.0, front_l=0.25, back_r=0.5, front_r=0.75)),
    "Trot": dict(phase=dict(back_l=0.0, front_r=0.0, back_r=0.5, front_l=0.5)),
}


# When a game changes gait, as Froude numbers of the real animal. Walk to trot: horses of 90 to 720 kg change near 0.35 (Griffin and others
# 2004, doi 10.1242/jeb.01277), taken for every animal. Trot to gallop: a pick, below what is published (2 to 3), as the trot would play twice as
# fast by then. An animal with paws goes over to its run sooner, just under the speed its trot is made for. Going slower it changes
# back at BACK of that speed, so that one kept at the border does not flicker between the two
CHANGE = {"trot": {"digitigrade": 0.35, "unguligrade": 0.35}, "gallop": {"digitigrade": 0.55, "unguligrade": 1.1}}
BACK = 0.9
ORDER = ("walk", "trot", "gallop")


def change_speeds(rig, plan: str, gait: str) -> dict:
    """For a gait's extras: the speed (file metres a second) from which a game plays the next faster one, and below which the next slower."""
    at = lambda g: float(np.sqrt(CHANGE[g][plan] * G * rig.hip_h * rig.scale) / rig.scale)
    k, out = ORDER.index(gait), {}
    if k + 1 < len(ORDER):
        out["change_up_m_per_s"] = round(at(ORDER[k + 1]), 4)
    if k:
        out["change_down_m_per_s"] = round(BACK * at(gait), 4)
    return out


# a shoulder blade's turn: its share of the paw's lean along the stride, and the most back and forward in radians. It comes to
# 18 to 20 degrees in all in the walk and 19 to 24 in the trot. Published: dogs 17 and 21, then 24 and 23 (skin markers,
# right and left, doi 10.17221/178/2019-VETMED); one pony by X-ray 28, then 23
# A hooved animal's walk takes 21 to 24, nearer the pony's
BLADE = {("Walk", "digitigrade"): (0.3, -0.2, 0.1), ("Walk", "unguligrade"): (0.35, -0.26, 0.11),
         ("Trot", "digitigrade"): (0.45, -0.3, 0.15), ("Trot", "unguligrade"): (0.45, -0.3, 0.15)}

# how the thigh swings through the stride, by gait and body plan: its lean in degrees (+ : knee ahead of the hip) at
# landing, a quarter, half and three quarters of the stance, and at lift-off and the same quarters of the swing.
# Paws: a Whippet, X-ray based (Fischer and others 2018, table 1, PMC6242825). Hooves: no full curve is published in the open,
# so these are keys: 27 degrees of swing at a walk (D60 has 25 to 30 as published) and 33 at a trot, a pick: no source was
# found for it. The turning points are a walking horse's: most back as the foot leaves, most forward shortly before it lands (Hodson
# and others 2001, a walk only, doi 10.2746/042516401776767485). Their leans are told from the animal's own standing thigh
THIGH = {("Walk", "digitigrade"): (44.0, 32.6, 21.4, 7.7, 2.4, 14.1, 32.0, 44.3),
         ("Trot", "digitigrade"): (43.7, 35.1, 26.2, 15.1, 1.5, 1.0, 31.6, 51.3),
         ("Walk", "unguligrade"): (15.0, 8.0, 0.0, -7.5, -12.0, -7.0, 6.0, 14.5),
         ("Trot", "unguligrade"): (15.0, 9.0, 1.0, -8.0, -15.0, -14.0, 5.0, 18.0)}
# what else a led hind leg keeps to, in degrees: how freely the thigh and the foot may leave their own curves, the least
# the stifle closes to (published at a walk: a Whippet 103, a French bulldog 93, horse 134, pig 102), and the hock's least and most
THIGH_GIVE, FOOT_GIVE = 3.0, 18.0
STIFLE_LEAST = {("Walk", "digitigrade"): 103.0, ("Walk", "unguligrade"): 112.0,
                ("Trot", "digitigrade"): 88.0, ("Trot", "unguligrade"): 100.0}      # published at a trot: a Whippet 88, a French bulldog 71
HOCK = {("Walk", "digitigrade"): (100.0, 160.0), ("Walk", "unguligrade"): (112.0, 165.0),
        ("Trot", "digitigrade"): (88.0, 160.0), ("Trot", "unguligrade"): (95.0, 165.0)}
# and its least while the foot is down, and over the last part of the swing before it: a hoof reached far ahead of a folded
# hock looks sickle-hocked (a walking horse's hock keeps between 134 and 170: this is near the middle). The thigh makes up for it
HOCK_DOWN = {("Walk", "digitigrade"): 100.0, ("Walk", "unguligrade"): 150.0,
             ("Trot", "digitigrade"): 100.0, ("Trot", "unguligrade"): 135.0}
LAND_AT = (0.5, 0.85)      # of the swing: where that begins to hold, and holds fully
# the upper fore leg: how far it leans from where it stands, in degrees (+ : elbow forward), at the same eight moments.
# On the ground a straight wrist settles most of it; the swing's half is what carries the leg's skin along. FOLD: how far the
# wrist folds from its standing bend: not at all from landing until HEEL_UP (a standing fore leg is a straight post from elbow
# to paw), a little by lift-off, then over the swing (share of it, degrees), straight again before it lands. Both
# curves are picks, read on a dog, a horse and a pig: no published curve was followed
ARM = {"Walk": (24.0, 13.0, 2.0, -13.0, -26.0, -34.0, -10.0, 24.0),
       "Trot": (20.0, 12.0, 4.0, -6.0, -14.0, -20.0, -2.0, 21.0)}
HEEL_UP = 0.6              # of the stance
FOLD = {"Walk": [(0, 22.0), (0.3, 52.0), (0.5, 48.0), (0.72, 22.0), (0.9, 2.0), (1, 0.0)],
        "Trot": [(0, 14.0), (0.32, 88.0), (0.53, 90.0), (0.78, 30.0), (0.92, 3.0), (1, 0.0)]}
ARM_GIVE, FOLD_GIVE = 8.0, (5.0, 8.0)      # how freely each may leave its curve, in degrees; the wrist on the ground, in the swing


def blade_turn(gait_name, plan, dz, length):
    """How far a shoulder blade turns with its fore paw `dz` ahead of where it stands: back freely, forward a little
    (turned forward, a blade that slopes forward lifts the shoulder joint as it brings it forward)."""
    share, back, fwd = BLADE[gait_name, plan]
    return np.clip(np.arctan2(dz, max(length, 1e-6)) * share, back, fwd)


def cycle(gait_name, leg, F, duty):
    """Where in its own cycle a leg is at each of F + 1 keys: the share since landing, down or not, the share of its swing."""
    # rounded, so a landing that falls on a key is not lost to the last bit of a float
    u = np.round(np.mod(np.arange(F + 1) / F - GAITS[gait_name]["phase"][leg], 1.0), 9) % 1.0
    return u, u < duty, np.clip((u - duty) / (1 - duty), 0, 1)


def thigh_lean(rig, leg, F, gait_name, duty, plan):
    """The led thigh's lean (radians) over F + 1 keys."""
    at = [duty * k for k in (0, 0.25, 0.5, 0.75)] + [duty + (1 - duty) * k for k in (0, 0.25, 0.5, 0.75)]
    lean = np.radians(keys(cycle(gait_name, leg, F, duty)[0], list(zip(at, THIGH[gait_name, plan])), period=1.0))
    if plan == "digitigrade":
        return lean
    pair = [rig.legs[f"back_{s}"] for s in "lr"]
    return lean + np.mean([np.arctan2(p["K"][2] - p["R"][2], p["R"][1] - p["K"][1]) for p in pair])


def lead_thighs(rig, local, hips_t, toe_at, foot, gait_name, duty, plan):
    """The feet's turns with the hind ones chosen so that the thighs swing as thigh_lean says. The paw's path is not
    touched, so a planted paw stays planted: with its toe joint held and the thigh's lean chosen, the shin and the foot
    have one way to reach, and that is the foot's turn. Where the leg cannot do it the thigh gives way, not the paw."""
    F = len(hips_t) - 1
    Pw, _ = fk(rig.sk, local, hips_t)
    tries = np.radians(np.arange(-60.0, 75.0, 1.0))
    lean_of = lambda v: np.arctan2(v[..., 2], -v[..., 1])
    corner = lambda a, b, c: np.arccos(np.clip((a * a + b * b - c * c) / (2 * a * b), -1, 1))
    out = dict(foot)
    for leg, L in rig.legs.items():
        if L["front"]:
            continue
        want, own = thigh_lean(rig, leg, F, gait_name, duty, plan)[:-1], foot[leg][:-1]
        l1, l2 = L["l1"], L["l2"]
        T = toe_at[leg][:-1, None]
        A = T + Q.rot(Q.axis(X, tries), L["A"] - L["T"])[None]                    # keys x tries
        v = A - Pw[:-1, L["chain"][0]][:, None]
        far = np.linalg.norm(v, axis=2)
        d = np.clip(far, abs(l1 - l2) + 1e-6, 0.9999 * (l1 + l2))
        lean = lean_of(v) + corner(l1, d, l2)
        stifle = np.degrees(corner(l1, l2, d))
        shin = v - l1 * np.stack([0 * lean, -np.cos(lean), np.sin(lean)], -1)
        hock = 180 - np.degrees(lean_of(T - A) - lean_of(shin))
        low, high = HOCK[gait_name, plan]
        _, down, sw = (x[:-1] for x in cycle(gait_name, leg, F, duty))
        firm = HOCK_DOWN[gait_name, plan]
        low = np.where(down, firm, low + (firm - low) * smooth((sw - LAND_AT[0]) / (LAND_AT[1] - LAND_AT[0])))[:, None]
        cost = ((np.degrees(lean - want[:, None]) / THIGH_GIVE) ** 2 + (np.degrees(tries - own[:, None]) / FOOT_GIVE) ** 2
                + (np.maximum(STIFLE_LEAST[gait_name, plan] - stifle, 0) / THIGH_GIVE) ** 2
                + ((np.maximum(low - hock, 0) + np.maximum(hock - high, 0)) / THIGH_GIVE) ** 2
                + (np.maximum(far - leg_limit(rig, L), 0) / (0.002 * rig.hip_h)) ** 2)
        out[leg] = best_try(cost, tries)
    return out


def lead_arms(rig, local, hips_t, toe_at, foot, gait_name, duty):
    """The feet's turns with the fore ones chosen so that the upper fore legs swing as ARM says and the wrists fold as FOLD
    says. As in lead_thighs the paw's path is not touched, and where the leg cannot do both, both give a little."""
    F, folded = len(hips_t) - 1, FOLD[gait_name]
    Pw, Qw = fk(rig.sk, local, hips_t)
    tries = np.radians(np.arange(-60.0, 95.0, 1.0))
    lean_of = lambda v: np.arctan2(v[..., 2], -v[..., 1])
    corner = lambda a, b, c: np.arccos(np.clip((a * a + b * b - c * c) / (2 * a * b), -1, 1))
    at = [duty * k for k in (0, 0.25, 0.5, 0.75)] + [duty + (1 - duty) * k for k in (0, 0.25, 0.5, 0.75)]
    chest = rig.sk.ix("chest")
    tip = np.arctan2(*(Q.rot(Qw[:-1, chest], Z)[:, [1, 2]].T))                    # the chest's own tip: + nose up
    fore = [rig.legs[f"front_{s}"] for s in "lr"]
    rest = np.mean([lean_of(p["K"] - p["R"]) for p in fore])
    out = dict(foot)
    for leg, L in rig.legs.items():
        if not L["front"]:
            continue
        u, down, sw = (x[:-1] for x in cycle(gait_name, leg, F, duty))
        want = rest + np.radians(keys(u, list(zip(at, ARM[gait_name])), period=1.0)) + tip
        l1, l2 = L["l1"], L["l2"]
        T = toe_at[leg][:-1, None]
        A = T + Q.rot(Q.axis(X, tries), L["A"] - L["T"])[None]
        v = A - Pw[:-1, L["chain"][0]][:, None]
        far = np.linalg.norm(v, axis=2)
        d = np.clip(far, abs(l1 - l2) + 1e-6, 0.9999 * (l1 + l2))
        lean = lean_of(v) - corner(l1, d, l2)                                     # the elbow points back
        shin = v - l1 * np.stack([0 * lean, -np.cos(lean), np.sin(lean)], -1)
        bent = np.degrees(lean_of(shin) - lean_of(L["A"] - L["K"]) - (lean_of(T - A) - lean_of(L["T"] - L["A"])))   # + folded
        fold = np.where(down, folded[0][1] * smooth((u / duty - HEEL_UP) / (1 - HEEL_UP)), keys(sw, folded))[:, None]
        firm = np.where(down, 1.0, 1 - np.clip(np.minimum(sw, 1 - sw) / 0.2, 0, 1))[:, None]         # 1 on the ground
        give = FOLD_GIVE[1] + (FOLD_GIVE[0] - FOLD_GIVE[1]) * firm
        cost = ((np.degrees(lean - want[:, None]) / ARM_GIVE) ** 2 + ((bent - fold) / give) ** 2
                + (np.maximum(far - leg_limit(rig, L), 0) / (0.002 * rig.hip_h)) ** 2)
        out[leg] = best_try(cost, tries)
    return out


def best_try(cost, tries):
    """The best try of each key, between tries too, then evened out over the loop; key F is key 0 again."""
    F = len(cost)
    k = np.clip(np.argmin(cost, 1), 1, len(tries) - 2)
    a, b, c = (cost[np.arange(F), k + i] for i in (-1, 0, 1))
    best = tries[k] + np.clip((a - c) / np.maximum(2 * (a - 2 * b + c), 1e-9), -0.5, 0.5) * (tries[1] - tries[0])
    w = np.exp(-0.5 * (((np.arange(F) + F // 2) % F - F // 2) / (0.03 * F)) ** 2)
    best = np.real(np.fft.ifft(np.fft.fft(best) * np.fft.fft(w / w.sum())))
    return np.r_[best, best[0]]


def lowered(rig, local, hips_t, drop, body_len):
    """The hips' path and the turns with the body brought down by `drop` (body_drop) at each end."""
    hips_t, local = hips_t.copy(), local.copy()
    hips_t[:, 1] -= drop["back"]
    turn(local, rig.sk, "hips", Q.axis(X, np.arctan2(drop["front"] - drop["back"], body_len)))  # + tips the nose down
    return hips_t, local


def led(rig, local, hips_t, toe_at, foot, planted, reaching, body_len, gait_name, duty, plan, fore_duty=None):
    """The feet's turns with the thighs led, and the drop of the body that goes with them: the thighs hang from hips that
    the legs' reach lowers, so the two are found in turn."""
    drop = {"front": np.zeros(len(hips_t)), "back": np.zeros(len(hips_t))}
    for _ in range(3):
        low, tipped = lowered(rig, local, hips_t, drop, body_len)
        turned = lead_thighs(rig, tipped, low, toe_at, foot, gait_name, duty, plan)
        turned = lead_arms(rig, tipped, low, toe_at, turned, gait_name, fore_duty or duty)
        drop = body_drop(rig, local, hips_t, toe_at, planted, body_len, turned, reaching)
    return turned, drop


def stride(rig: Rig, g: dict):
    h_real = rig.hip_h * rig.scale
    v_real = np.sqrt(g["fr"] * G * h_real)
    lam_real = h_real * 2.3 * g["fr"] ** 0.3
    period = lam_real / v_real
    frames = max(12, int(round(period * GAIT_FPS)))
    period = frames / GAIT_FPS
    return v_real / rig.scale, period, frames


def leg_limit(rig: Rig, L) -> float:
    """How straight a planted leg may go: 98% of its length, or as straight as the model already stands it."""
    return min(max(0.98 * (L["l1"] + L["l2"]), float(np.linalg.norm(L["A"] - L["R"])) + 0.002 * rig.hip_h),
               0.99 * (L["l1"] + L["l2"]))


def body_drop(rig: Rig, local, hips_t, toe_at, planted, body_len, fp=None, reaching=None, rounds: int = 8) -> dict:
    """Per key, how far the hips ("back") and the shoulders ("front") must come down so no planted leg straightens
    past its limit, nor a leg reaching for its landing (`reaching`, per leg) past its full length: a smooth loop
    (each need held a little before and after, then eased), never negative."""
    sk = rig.sk
    F = len(hips_t)
    drop = {"front": np.zeros(F), "back": np.zeros(F)}
    k = np.exp(-0.5 * (np.arange(-8, 9) / 3.0) ** 2)
    k /= k.sum()
    for _ in range(rounds):
        lt, ht = local.copy(), hips_t.copy()
        ht[:, 1] -= drop["back"]
        turn(lt, sk, "hips", Q.axis(X, np.arctan2(drop["front"] - drop["back"], body_len)))
        Pw, _ = fk(sk, lt, ht)
        worst = 0.0
        for end in ("front", "back"):
            over = np.zeros(F)
            for leg, L in rig.legs.items():
                if L["front"] != (end == "front"):
                    continue
                fv = L["A"] - L["T"]
                Aw = toe_at[leg] + (Q.rot(Q.axis(X, fp[leg]), fv) if fp is not None else fv)
                d = np.linalg.norm(Aw - Pw[:, L["chain"][0]], axis=1)
                over = np.maximum(over, np.where(planted[leg], d - leg_limit(rig, L), 0.0))
                if reaching is not None:
                    # a landing leg helps lower the body a little before it touches, never more than its share
                    room = np.maximum(0.04 * rig.hip_h - drop[end], 0.0)
                    want = np.where(reaching[leg], d - 0.995 * (L["l1"] + L["l2"]), 0.0)
                    over = np.maximum(over, np.minimum(want, room / 1.3))
            worst = max(worst, float(over.max()))
            need = drop[end] + 1.3 * np.maximum(over, 0)
            loop = np.r_[need[-9:-1], need, need[1:9]]          # key F is key 0 again
            held = np.max(np.stack([np.roll(loop, i) for i in range(-4, 5)]), 0)
            eased = np.convolve(held, k, "same")[8:-8]
            drop[end] = np.maximum(np.maximum(eased, need * 0.0), 0.0)
            drop[end][-1] = drop[end][0]
        if worst < 0.0005 * rig.hip_h:
            break
    # how far a landing leg still falls short of its spot (it cannot be helped by more crouch: the stride is too long)
    short = 0.0
    if reaching is not None:
        lt, ht = local.copy(), hips_t.copy()
        ht[:, 1] -= drop["back"]
        turn(lt, sk, "hips", Q.axis(X, np.arctan2(drop["front"] - drop["back"], body_len)))
        Pw, _ = fk(sk, lt, ht)
        for leg, L in rig.legs.items():
            fv = L["A"] - L["T"]
            Aw = toe_at[leg] + (Q.rot(Q.axis(X, fp[leg]), fv) if fp is not None else fv)
            d = np.linalg.norm(Aw - Pw[:, L["chain"][0]], axis=1)
            short = max(short, float(np.where(reaching[leg], d - (L["l1"] + L["l2"]), 0.0).max()))
    drop["short"] = short
    return drop


# ---------------------------------------------------------------------------------------------- standing clips

def standing(rig: Rig, F: int):
    local, hips_t = rig.blank(F)
    toe_at = {leg: np.tile(L["down"], (F, 1)) for leg, L in rig.legs.items()}
    zero = {leg: np.zeros(F) for leg in rig.legs}
    return local, hips_t, toe_at, dict(zero), dict(zero)


def idle(rig: Rig, ears: bool = True) -> Clip:
    """Breathing, a slow weight shift, a look to one side and back (each move with its anticipation, overshoot and
    settle), an ear flick."""
    sk = rig.sk
    T = 4.0
    F = int(T * FPS)
    t = np.arange(F + 1) / FPS
    local, hips_t, toe_at, fp, tp = standing(rig, F + 1)
    breath = np.sin(2 * np.pi * t / 2.0)
    turn(local, sk, "spine_2", Q.axis(X, np.radians(0.8) * breath))
    turn(local, sk, "chest", Q.axis(X, np.radians(-0.6) * breath))
    hips_t[:, 0] += 0.012 * rig.hip_h * np.sin(2 * np.pi * t / T)
    hips_t[:, 1] += 0.004 * rig.hip_h * breath
    look = np.radians(keys(t, [(0, 0), (0.55, 0), (0.8, -3), (1.25, 18), (1.4, 21), (1.65, 17), (1.8, 18), (2.5, 18),
                               (2.75, 20), (3.3, -2), (3.5, 1), (3.7, 0), (4.0, 0)]))
    tilt = np.radians(keys(t, [(0, 0), (0.8, 2), (1.3, -6), (1.7, -4), (2.6, -4), (3.3, 1), (3.7, 0), (4.0, 0)]))
    turn(local, sk, "neck_1", Q.axis(Y, look * 0.4))
    turn(local, sk, "neck_2", Q.axis(Y, look * 0.35))
    turn(local, sk, "head", Q.axis(Y, look * 0.25))
    turn(local, sk, "head", Q.axis(X, tilt))
    if ears:
        flick = np.radians(keys(t, [(0, 0), (2.0, 0), (2.06, 14), (2.12, -4), (2.25, 2), (2.4, 0), (4.0, 0)]))
        for s in ("l", "r"):
            if f"ear_{s}" in sk.names:
                turn(local, sk, f"ear_{s}", Q.axis(X, -flick if s == "l" else -0.3 * flick))
    local, reach = rig.legs_ik(local, hips_t, toe_at, fp, tp)
    extras = dict(loop=True, fps=FPS, frames=F, locomotion="stationary", speed_m_per_s=0.0,
                  note="Feet stay planted; play without moving the model.")
    return Clip("Idle", FPS, local, hips_t, extras, {leg: np.ones(F + 1, bool) for leg in rig.legs},
                dict(max_reach={k: round(float(r.max()), 3) for k, r in reach.items()}))


TUCK = 1.0       # the share of the rump's forward travel the hind paws step with as the animal sits
SIT_HOCK = 0.6   # how far down the hock is laid in the seat (1: the foot flat on the floor)
SIT_FOLD = 0.65  # a hind leg folds no tighter than this share of its length (hip to hock)


def sit(rig: Rig, rump: np.ndarray, depth: float = 1.0) -> Clip:
    """Sit down and get up again (a loop): the body tips back about the hips, the hind legs fold until the hocks lie
    on the ground, the front legs stay straight with the paws where they stood; a small dip and lean first
    (anticipation), down a little past the seat and back up (overshoot, settle), a held sit with breathing, then up.
    rump: the rump's lowest point at rest; the seat never puts it under the ground. depth: the share of the deepest
    seat to sit to (run.py lowers it when this mesh's skin cannot fold that far)."""
    sk = rig.sk
    T = 4.5
    F = int(T * FPS)
    t = np.arange(F + 1) / FPS
    s = keys(t, [(0, 0), (0.3, 0), (0.55, -0.07), (1.25, 1.06), (1.42, 0.97), (1.6, 1.0), (3.0, 1.0), (3.25, 1.04),
                 (3.95, -0.03), (4.15, 0), (4.5, 0)])
    back = [leg for leg, L in rig.legs.items() if not L["front"]]
    front = [leg for leg, L in rig.legs.items() if L["front"]]
    hips = sk.pos[sk.ix("hips")]
    # the seat: the body turns nose-up about the shoulders (the front legs stay upright under them, the rump swings
    # down), and the hind paws step forward with the rump (a dog tucks its hind feet under it as it sits: kept where
    # they stood, the hind legs would be stretched out flat behind it), as far as the rump clears the ground and the
    # hind legs fold no tighter than 45% of their length (tighter turns a low-poly thigh inside out)
    pivot = np.mean([rig.legs[leg]["R"] for leg in front], 0) * [0, 1, 1]
    best, best_step = 0.0, {leg: 0.0 for leg in back}
    for deg in np.arange(1, 61, 1.0):
        q = Q.axis(X, -np.radians(deg))
        moved = lambda p: pivot + Q.rot(q, p - pivot)
        ok = moved(rump)[1] >= 0.004
        step = {}
        for leg in back:
            L = rig.legs[leg]
            step[leg] = TUCK * float(moved(L["R"])[2] - L["R"][2])
            fv = L["A"] - L["T"]
            up = np.arctan2(fv[1], max(-fv[2], 1e-3))
            rest_ang = up * (1 - SIT_HOCK)           # the foot bone's angle up from the floor in the seat
            A = np.array([L["T"][0], L["down"][1] + np.sin(rest_ang) * np.linalg.norm(fv),
                          L["T"][2] + step[leg] - np.cos(rest_ang) * np.linalg.norm(fv)])
            d = np.linalg.norm(A - moved(L["R"]))
            ok &= SIT_FOLD * (L["l1"] + L["l2"]) <= d <= 0.97 * (L["l1"] + L["l2"])
        if ok:
            best, best_step = deg, step
    deg = best
    deg *= depth
    s = s * depth
    a = np.radians(deg / max(depth, 1e-9)) * s
    local, hips_t, toe_at, fp, tp = standing(rig, F + 1)
    qa = Q.axis(X, -a)
    hips_t += (pivot + Q.rot(qa, hips - pivot)) - hips
    turn(local, sk, "hips", qa)
    drop = float(hips[1] - (pivot + Q.rot(Q.axis(X, -np.radians(deg)), hips - pivot))[1])
    # the hind paws' step: each lifts a little and is set down further forward as the rump goes down (the left a beat
    # before the right), and back again as it stands
    share = np.clip(s / max(depth, 1e-9), 0, 1)
    for k, leg in enumerate(back):
        lag = 0.08 * k
        sh = np.interp(t - lag, t, share)
        moving = np.abs(np.gradient(sh, t))
        lift = 0.05 * rig.hip_h * np.clip(moving / max(moving.max(), 1e-9), 0, 1) ** 0.5
        toe_at[leg] = toe_at[leg] + np.stack([np.zeros_like(t), lift, best_step[leg] * depth * sh], 1)
    # chest, neck and head turn back so the head stays level and looks ahead
    turn(local, sk, "chest", Q.axis(X, a * 0.3))
    turn(local, sk, "neck_1", Q.axis(X, a * 0.35))
    turn(local, sk, "head", Q.axis(X, a * 0.3))
    tails = sk.chains.get("tail", [])
    if tails:   # the tail turns back up with the body and lies out behind along the floor
        turn(local, sk, sk.names[tails[0]], Q.axis(X, a * 1.2))
    for leg in back:
        L = rig.legs[leg]
        fv = L["A"] - L["T"]
        up = np.arctan2(fv[1], max(-fv[2], 1e-3))     # the foot bone's angle up from lying flat, heel behind the toe
        fp[leg] = -np.clip(s, -0.1, 1.0) * up * SIT_HOCK
    local, reach = rig.legs_ik(local, hips_t, toe_at, fp, tp)
    extras = dict(loop=True, fps=FPS, frames=F, locomotion="stationary", speed_m_per_s=0.0,
                  note="Sits down, holds, stands up again; the fore feet stay planted, the hind paws step forward "
                       "under the body as it sits and back as it stands.")
    planted = {leg: np.ones(F + 1, bool) for leg in rig.legs}
    for leg in back:
        planted[leg] = toe_at[leg][:, 1] <= rig.legs[leg]["down"][1] + 1e-6
    return Clip("Sit", FPS, local, hips_t, extras, planted,
                dict(body_tip_deg=round(float(deg), 1), hips_drop_m=round(float(drop), 4), depth=depth,
                     max_reach={k: round(float(r.max()), 3) for k, r in reach.items()}))


def bark(rig: Rig) -> Clip:
    """Two barks: each starts with the head drawing back and down and the chest dipping (anticipation), then the head
    thrusts up and forward as the jaw snaps open past its mark (overshoot), and settles back as the jaw closes."""
    sk = rig.sk
    T = 1.6
    F = int(T * FPS)
    t = np.arange(F + 1) / FPS
    local, hips_t, toe_at, fp, tp = standing(rig, F + 1)
    head, jaw, chest = [], [], []
    for tb in (0.35, 0.95):
        head += [(tb - 0.2, 0), (tb - 0.05, 14), (tb + 0.04, -18), (tb + 0.09, -22), (tb + 0.2, -8), (tb + 0.38, 0)]
        jaw += [(tb - 0.2, 0), (tb - 0.02, 0), (tb + 0.04, 26), (tb + 0.07, 30), (tb + 0.12, 24), (tb + 0.3, 0)]
        chest += [(tb - 0.2, 0), (tb - 0.05, -1.0), (tb + 0.05, 0.8), (tb + 0.25, -0.2), (tb + 0.4, 0)]
    head = np.radians(keys(t, [(0, 0)] + head + [(T, 0)]))
    jawv = np.radians(keys(t, [(0, 0)] + jaw + [(T, 0)]))
    ch = keys(t, [(0, 0)] + chest + [(T, 0)])
    turn(local, sk, "neck_1", Q.axis(X, head * 0.3))
    turn(local, sk, "neck_2", Q.axis(X, head * 0.2))
    turn(local, sk, "head", Q.axis(X, head * 0.5))
    turn(local, sk, "jaw", Q.axis(X, jawv))
    hips_t[:, 1] += 0.012 * rig.hip_h * ch
    turn(local, sk, "chest", Q.axis(X, np.radians(-2.5) * ch))
    for s in ("l", "r"):
        if f"ear_{s}" in sk.names:
            turn(local, sk, f"ear_{s}", Q.axis(X, -0.3 * np.clip(jawv, 0, None)))
    tails = sk.chains.get("tail", [])
    if tails:
        turn(local, sk, sk.names[tails[0]], Q.axis(Y, np.radians(18) * np.sin(2 * np.pi * t * 2.5)))
    local, reach = rig.legs_ik(local, hips_t, toe_at, fp, tp)
    extras = dict(loop=True, fps=FPS, frames=F, locomotion="stationary", speed_m_per_s=0.0,
                  note="Barks twice; feet stay planted.")
    return Clip("Bark", FPS, local, hips_t, extras, {leg: np.ones(F + 1, bool) for leg in rig.legs},
                dict(jaw_open_deg=30, max_reach={k: round(float(r.max()), 3) for k, r in reach.items()}))


def graze_pose(rig: Rig, nose_rest: np.ndarray):
    """The grazing pose, solved: the body tips forward a little over straight fore legs, the neck reaches forward and
    down and the head hangs with the muzzle pointing at the grass, so the nose rests just above the ground a little
    in front of the fore hooves. The bend is shared out over the chest, the neck's root and its middle, so that the
    throat does not fold at one joint. Returns the five angles (radians: body pitch, chest, neck root, neck middle,
    head) and where the nose ends up."""
    from scipy.optimize import minimize
    sk = rig.sk
    fronts = [L for L in rig.legs.values() if L["front"]]
    toe_z = float(np.mean([L["T"][2] for L in fronts]))
    hj = sk.ix("head")
    reach = float(nose_rest[2] - toe_z)
    target = np.array([nose_rest[0], 0.03 * rig.hip_h, toe_z + 0.35 * max(reach, 0.0)])
    want = np.array([0.0, -0.94, 0.34])                    # the muzzle points down and a little forward

    def pose(x):
        l1, h1 = rig.blank(1)
        graze_turns(l1, sk, *x)
        Pw, Qw = fk(sk, l1, h1)
        nose = Pw[0, hj] + Q.rot(Qw[0, hj], nose_rest - sk.pos[hj])
        return nose, nose - Pw[0, hj]

    def cost(x):
        nose, d = pose(x)
        d = d / max(np.linalg.norm(d), 1e-9)
        return (np.sum((nose - target) ** 2) / rig.hip_h ** 2 * 100 + 0.5 * (1 - d @ want)
                + 0.02 * float(np.sum(np.square(x))) + 1.0 * x[0] ** 2 + 0.5 * x[1] ** 2     # tip the body only as far as needed
                + 0.10 * (x[2] - 1.4 * x[3]) ** 2)

    bounds = [(0.0, np.radians(14)), (0.0, np.radians(18)), (0.0, np.radians(70)), (0.0, np.radians(60)), (np.radians(-80), np.radians(70))]
    best = None
    for x0 in ([0.05, 0.1, 0.7, 0.5, 0.3], [0.1, 0.2, 0.9, 0.7, -0.6], [0.0, 0.0, 0.5, 0.3, 0.9]):
        r = minimize(cost, x0, bounds=bounds, method="L-BFGS-B")
        if best is None or r.fun < best.fun:
            best = r
    nose, _ = pose(best.x)
    return best.x, nose, target


def graze_turns(local, sk, pitch, chest, n1, n2, hd):
    """Apply the grazing turns (scalars or (F,) arrays): the body tips nose-down at the hips and the chest, the neck
    bends down at its root and middle, the head at the poll."""
    turn(local, sk, "hips", Q.axis(X, pitch))
    turn(local, sk, "chest", Q.axis(X, chest))
    turn(local, sk, "neck_1", Q.axis(X, n1))
    turn(local, sk, "neck_2", Q.axis(X, n2))
    turn(local, sk, "head", Q.axis(X, hd))


def eat(rig: Rig, nose_rest: np.ndarray) -> Clip:
    """Lower the head to the grass (a small lift first, anticipation), graze with chewing and little tugs, raise it
    again with a small overshoot. The pose is solved (graze_pose): the nose comes down just above the ground a little
    in front of the fore hooves, the neck reaching forward rather than curling under."""
    sk = rig.sk
    T = 6.0
    F = int(T * FPS)
    t = np.arange(F + 1) / FPS
    x, nose, target = graze_pose(rig, nose_rest)
    g = keys(t, [(0, 0), (0.25, 0), (0.6, -0.06), (2.0, 1.04), (2.25, 0.98), (2.45, 1.0), (4.6, 1.0), (5.3, 0.08),
                 (5.55, -0.04), (5.8, 0), (6.0, 0)])
    local, hips_t, toe_at, fp, tp = standing(rig, F + 1)
    graze_turns(local, sk, *(np.asarray(x)[:, None] * g[None, :]))
    graze = (t > 2.45) & (t < 4.6)
    chew = np.radians(9) * np.clip(np.sin(2 * np.pi * 2.2 * (t - 2.45)), 0, None) * graze
    tug = np.radians(-4) * smooth(np.sin(2 * np.pi * 0.9 * (t - 2.45))) * graze
    turn(local, sk, "jaw", Q.axis(X, chew))
    turn(local, sk, "head", Q.axis(X, tug))
    tails = sk.chains.get("tail", [])
    if tails:   # a swish now and then
        turn(local, sk, sk.names[tails[0]], Q.axis(Y, np.radians(keys(t, [(0, 0), (3.0, 0), (3.3, 22), (3.6, -15), (3.9, 6), (4.2, 0), (6.0, 0)]))))
    local, reach = rig.legs_ik(local, hips_t, toe_at, fp, tp)
    fronts = [L for L in rig.legs.values() if L["front"]]
    toe_z = float(np.mean([L["T"][2] for L in fronts]))
    extras = dict(loop=True, fps=FPS, frames=F, locomotion="stationary", speed_m_per_s=0.0,
                  note="Lowers the head, grazes, raises it; feet stay planted.")
    return Clip("Eat", FPS, local, hips_t, extras, {leg: np.ones(F + 1, bool) for leg in rig.legs},
                dict(pose_deg=[round(float(np.degrees(v)), 1) for v in x], nose_lowest_m=round(float(nose[1]), 4),
                     nose_ahead_of_fore_toes_m=round(float(nose[2] - toe_z), 4),
                     nose_miss_m=round(float(np.linalg.norm(nose - target)), 4),
                     max_reach={k: round(float(r.max()), 3) for k, r in reach.items()}))


def _neck_bend(local, sk, a):
    """Bend the neck down by a (radians, scalar or (F,)): most in the neck's root, the head turned back a little so
    the muzzle points down at the ground rather than under the chest."""
    turn(local, sk, "chest", Q.axis(X, a * 0.1))
    turn(local, sk, "neck_1", Q.axis(X, a * 0.75))
    turn(local, sk, "neck_2", Q.axis(X, a * 0.15))
    turn(local, sk, "head", Q.axis(X, -a * 0.1))


# ---------------------------------------------------------------------------------------------- springs

def springs(sk: Skeleton, clip: Clip, chains: dict, floor: float = 0.0):
    """Secondary motion: each chain's points (tail, ears) follow where the bones would put them through a damped
    spring (stiffness from a natural frequency, damping ratio 0.45), run for three loops so the last one is the
    steady loop, then the bones are aimed at the points. A tail never goes below `floor`."""
    local = clip.local.copy()
    F = len(local) - 1
    dt = 1.0 / clip.fps
    for name, (bones, hz) in chains.items():
        if not bones:
            continue
        Pw, Qw = fk(sk, local, clip.hips_t)
        pts_rigid = []
        for j in bones:
            pts_rigid.append(Pw[:, j] + Q.rot(Qw[:, j], sk.tip[j] - sk.pos[j]))
        pts_rigid = np.stack(pts_rigid, 1)[:F]           # (F, n, 3) the end of each chain bone
        w = 2 * np.pi * hz
        k, c = w * w, 2 * 0.45 * w
        x = pts_rigid[0].copy()
        vel = np.zeros_like(x)
        out = np.zeros_like(pts_rigid)
        sub = 4
        for loop in range(3):
            for f in range(F):
                for _ in range(sub):
                    a = k * (pts_rigid[f] - x) - c * vel
                    vel += a * dt / sub
                    x += vel * dt / sub
                if name == "tail":
                    x[:, 1] = np.maximum(x[:, 1], floor)
                if loop == 2:
                    out[f] = x
        # aim each bone at its simulated end, root to tip
        for i, j in enumerate(bones):
            Pw, Qw = fk(sk, local, clip.hips_t)
            P = Pw[:F, j]
            cur = Q.rot(Qw[:F, j], sk.tip[j] - sk.pos[j])
            want = out[:, i] - P
            q = Q.mul(Q.between(cur, want), Qw[:F, j])
            par = sk.parent[j]
            loc = Q.norm(Q.mul(Q.inv(Qw[:F, par]), q))
            local[:F, j] = loc
            local[F, j] = local[0, j]
    clip.local = local
    return clip


def close(clip: Clip) -> Clip:
    """The last key is the first: the loop has no seam."""
    clip.local[-1] = clip.local[0]
    clip.hips_t[-1] = clip.hips_t[0]
    clip.local = Q.continuous(clip.local)
    return clip
