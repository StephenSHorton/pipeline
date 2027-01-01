"""The walk, made for any four-legged skeleton from its own leg lengths and real size. No clip is read.

It is an even four-beat walk (hind, fore on the same side, a quarter cycle apart). The left and right sides do the
same thing half a cycle apart, also where the model stands its feet unevenly: a pair shares one place to stand and one
resting foot angle. Lengths are shares of the hip height, times are shares of the cycle or of the swing:

  - over the ground a swinging paw starts and ends still, and its height is one arc with flat ends, so it neither
    drags nor drops onto its spot
  - the heel comes up over the planted toe through the last half of the stance, so the leg never locks straight
  - the back bends and straightens once a step (twice a cycle): `bend` degrees from least to most. A hooved animal's
    back is stiffer than a dog's (BEND)
  - the hips swing towards the hind paw that is down and turn with it, the back turning it off again along its length so the
    shoulders face ahead
  - the hind legs are led by the thigh, which swings as a published walk's does (motion.THIGH); the foot turns to fit, the paw
    stays on its path. So are the fore legs by the upper arm (motion.ARM), on a wrist straight while the paw is down.
    The shoulder blade turns about as far as a real one (motion.BLADE)
  - the body is carried a little low, which leaves the legs reach to spare; what they still lack comes from
    motion.body_drop, and only then is the stride cut

The other angles and timings are picks, set by eye on one dog and read on a horse and a pig (docs/decisions.md D55, D60).
"""
from __future__ import annotations

import numpy as np

import motion as MO
import quat as Q
import tail_clear as TC
from motion import X, Y

BEND = {"digitigrade": 7.0, "unguligrade": 3.0}   # degrees, least to most, by body plan
MOST_BEND = 15.0
LOCKED = ("Feet are locked to the ground at this forward speed: move the model forward at speed_m_per_s "
          "(file metres) while it plays.")
NEEDS = ("root", "hips", "spine_1", "spine_2", "chest", "neck_1", "neck_2", "head", "front_shoulder_l", "front_shoulder_r")
DUTY = {"front": 0.60, "back": 0.58}              # share of the cycle a paw is down
STRIDE = 0.8       # the longest stride tried, as a share of Alexander's for this size (motion.stride)
# how each body plan carries itself, in shares of hip height: how high a paw swings (front, back), how much lower than
# standing the body is carried, and how much further back than the model stands its hind feet they are set down. lag: above 1
# a swinging hind foot trails the hip a little longer, then comes through (more of it brings a dog's shin too near level). A hooved
# animal walks on straighter legs: a dog's crouch keeps its knees forward, pushed into the belly
CARRY = {"digitigrade": dict(front=0.12, back=0.09, sink=0.046, behind=0.06, lag=1.1),
         "unguligrade": dict(front=0.10, back=0.08, sink=0.02, behind=0.03, lag=1.2)}
FRONT_BACK = 0.077  # of hip height: the fore paws' stance is centred this much further back
CROUCH = 0.05      # of hip height: the most the body may dip below that before the stride is cut
SHUFFLE = 0.6      # a stride cut below this share of STRIDE is no walk
TOO_FAR = 1.01     # of its length: a leg asked to reach further is told in the notes, as its bones are likely in the wrong place
DOWN = 0.94        # of the swing: the paw is over its spot by then, and comes straight down
WRIST = 80.0       # degrees: the most a fore foot folds from rest
# the foot's and the toe's turn over the swing, degrees (+ : heel up, toe curled under), from lift-off (0) to landing
# (1): they fold early, then tip up a little to land. The foot starts from HEEL, where the stance leaves it
HEEL = {"front": 24.0, "back": 22.0}
FOOT = {"front": [(0.22, 30), (0.42, 22), (0.6, 4), (0.76, -9), (1, 0)], "back": [(0.2, 21), (0.4, 6), (0.6, -9), (0.78, -12), (1, 0)]}
TOE = {"front": [(0, 0), (0.25, 18), (0.45, 24), (0.62, 4), (0.76, -8), (1, 0)], "back": [(0, 0), (0.3, 20), (0.5, 30), (0.7, 12), (0.82, -2), (1, 0)]}
# the back's bend, shared over the chain so that it adds up to nothing at the head
BACK = {"hips": -0.5, "spine_1": 0.3, "spine_2": 0.4, "chest": 0.3, "neck_1": -0.5}
BEND_AT = 0.025    # phase of the most bent back after a hind landing
# the head's nod and the tail's sway, twice a cycle: (degrees, phase of the most after a hind landing)
NOD = {"neck_1": (3.2, 0.33), "neck_2": (2.4, 0.28), "head": (-2.0, 0.30)}
TAIL = [(5.0, 0.15), (1.4, 0.13), (5.0, 0.40), (4.6, 0.20)]
HANGING = 0.3            # a tail that hangs against the hind legs sways this much of TAIL
SWAY = (0.024, 0.537)    # the hips' side move: of hip height, phase of the most to the left
YAW = (4.2, 0.538)       # the hips' turn about the up axis: degrees, phase


def back_bend(Pw, ix):
    """The side-plane angle (radians) between the back's fore half and its hind half, from bone heads (F, J, 3)."""
    a, b, c = (Pw[:, ix(n)] for n in ("hips", "spine_2", "chest"))
    s = lambda v: np.arctan2(v[:, 2], v[:, 1])
    return s(c - b) - s(b - a)


def _measured(m):
    """What the gaits need of an edit session's model: (skeleton, real metres per file metre, how high each paw stands,
    body plan)."""
    import body as B
    import rigging as RG
    sk = RG._skeleton(m)
    dom = np.asarray(m.W).argmax(1)
    low = {leg: np.isin(dom, ch[2:]) for leg, ch in sk.legs.items()}      # the corners each paw is made of
    sole = {leg: float(m.P[x, 1].min()) if x.any() else 0.0 for leg, x in low.items()}
    height = float(np.ptp(m.P[np.unique(m.F), 1]))
    real = m.meta.get("height_m")
    plan = m.rig.get("plan") or B.plan_for(m.meta.get("stem")).name      # a rig made before the plan was kept
    return sk, real / height if real else 1.0, sole, plan


def _hanging(m) -> float:
    return HANGING if any("hangs down" in n for n in m.rig.get("notes", [])) else 1.0


def on_model(m, name="Walk", bend=None):
    """The walk for an edit session's model (rigged by rig_auto): (clip in clips.py's form, info)."""
    import clips as CL
    sk, scale, sole, plan = _measured(m)
    bend = BEND[plan] if bend is None else float(bend)
    clip = fitted(sk, scale, sole, bend, _hanging(m), name, plan)
    clip = TC.cleared(clip, sk, m.P, m.F, m.W)
    ears = {k: (c, 4.0) for k, c in sk.chains.items() if k.startswith("ear")}
    clip = MO.close(MO.springs(sk, clip, ears))
    return CL.keyed(sk, clip), dict(clip.info, plan=plan, real_height_m=m.meta.get("height_m"))


def poses(m) -> list:
    """The walk and the trot this model's skeleton makes, as (joint places, turns) over one cycle: what its skin is made
    for (muscle.py). Needs weights only to tell how high each paw stands."""
    import trot as TR
    sk, scale, sole, plan = _measured(m)
    out = []
    for clip in (fitted(sk, scale, sole, BEND[plan], _hanging(m), plan=plan), TR.fitted(sk, scale, sole, _hanging(m), plan=plan)):
        clip = TC.cleared(clip, sk, m.P, m.F, m.W)
        Pw, Qw = MO.fk(sk, clip.local, clip.hips_t)
        out.append((Pw[:-1], Qw[:-1]))
    return out


def fitted(sk, scale: float, sole: dict, bend: float, tail: float, name: str = "Walk",
           plan: str = "digitigrade") -> MO.Clip:
    """The walk with a stride worth the name. sole: how high each paw stands at rest."""
    return settled(lambda s: walk(MO.Rig(sk, scale, s, 1.0), bend, tail, name, plan), sole, SHUFFLE)


def settled(make, sole: dict, shuffle: float) -> MO.Clip:
    """A gait made by `make` from how high each paw stands. Every paw is set down on the ground, but one that stands high on a
    short leg cannot get there and stride too: then each paw is set down only part of the way, and the clip's info says in
    `notes` which paw stays up and by how much. shuffle: the share of its stride a gait must keep."""
    for share in (1.0, 0.75, 0.5, 0.25, 0.0):
        clip = make({k: v * share for k, v in sole.items()})
        if clip.info["stride_cut"] >= shuffle:
            break
    notes = []
    if share < 1:
        up = {k: v * (1 - share) for k, v in sole.items() if v * (1 - share) > 0.002 * clip.info["hip_height_m"]}
        notes += [f"{k} stands high in the model and its leg is too short to reach the ground in a stride: it stays "
                  f"{v * 1000:.0f} mm up when it is down" for k, v in up.items()]
    if clip.info["stride_cut"] < shuffle:
        notes.append(f"the legs do not reach a normal stride: it was cut to {clip.info['stride_cut']:.0%}, a shuffle. "
                     "Look at the leg bones (look colour_by bone) and move one that is out of place with bone_set")
    far = {k: v for k, v in clip.info["max_reach"].items() if v > TOO_FAR}
    if far:
        notes.append(f"{', '.join(far)} would have to be longer than it is to follow its path ({max(far.values()):.1%} of its length): "
                     "its foot may miss the ground or go into it. Look at the leg bones (look colour_by bone) and move one that is out of place with bone_set")
    clip.info["notes"] = notes
    return clip


def unfit(m) -> str | None:
    """Why a skeleton with a hand-made bone in the wrong place cannot be walked, or None."""
    parent = {b["name"]: b["parent"] for b in m.bones}
    if parent["hips"] != "root":
        return "walk needs hips to hang from root: set its parent back with bone_set"
    for leg, chain in m.rig["legs"].items():
        for a, b in zip(chain, chain[1:]):
            if parent.get(b) != a:
                return f"walk needs {b} to hang from {a} (leg {leg}): set its parent back with bone_set"
    return None


def _angle(v):
    return float(np.arctan2(v[2], v[1]))


def _wave(ph, k, amp, peak):
    return amp * np.cos(2 * np.pi * k * (ph - peak))


def stand(L) -> float:
    """Where along the body a leg's stance is centred: mostly under its hip or shoulder joint, partly where the model stands it."""
    return 0.3 * L["T"][2] + 0.7 * (L["R"][2] + L["T"][2] - L["A"][2])


def _feet(rig, stride, F, carry):
    """Per leg over F + 1 keys: the toe joint's place, the foot's and the toe's turn, down or not, reaching or not."""
    h = rig.hip_h
    out = {k: {} for k in ("toe_at", "foot", "toe", "planted", "reaching")}
    for leg, L in rig.legs.items():
        end = "front" if L["front"] else "back"
        pair = [rig.legs[f"{end}_{s}"] for s in "lr"]
        d = DUTY[end]
        u, st, sw = MO.cycle("Walk", leg, F, d)
        S = stride * d                                       # how far the body goes by while the paw is down
        z0 = float(np.mean([stand(p) for p in pair])) - (FRONT_BACK if L["front"] else carry["behind"]) * h
        # in place: the smooth step over the ground, less the ground going by
        g = (MO.smooth((sw / DOWN) ** (1.0 if L["front"] else carry["lag"])) - sw * (1 - d)) / d
        z = np.where(st, z0 + S / 2 - u / d * S, z0 - S / 2 + g * S)
        y = L["down"][1] + np.where(st, 0.0, carry[end] * h * np.sin(np.pi * sw ** 0.85) ** 1.6)
        foot = np.radians(np.where(st, HEEL[end] * MO.smooth((u / d - 0.5) / 0.5), MO.keys(sw, [(0, HEEL[end])] + FOOT[end])))
        toe = np.radians(np.where(st, 0.0, MO.keys(sw, TOE[end])))
        # a curled toe turns about its tip (the heel rises); one tipped up turns about its joint (the tip rises)
        tip = L["E"] - L["T"]
        p = np.stack([np.full(F + 1, L["T"][0]), y, z], 1) + tip - Q.rot(Q.axis(X, np.maximum(toe, 0)), tip)
        own = _angle(L["A"] - L["T"])
        out["toe_at"][leg] = p
        out["foot"][leg] = foot + np.mean([_angle(q["A"] - q["T"]) for q in pair]) - own
        out["toe"][leg] = toe
        out["planted"][leg] = st
        out["reaching"][leg] = ~st & (sw > 0.5)
    return out


def _body(rig, F, bend, tail, carry):
    """The trunk's, head's and tail's turns and the hips' path, over F + 1 keys."""
    sk = rig.sk
    ph = np.arange(F + 1) / F
    local, hips_t = rig.blank(F + 1)
    hips_t[:, 0] += _wave(ph, 1, SWAY[0] * rig.hip_h, SWAY[1])
    hips_t[:, 1] -= carry["sink"] * rig.hip_h
    yaw = np.radians(_wave(ph, 1, YAW[0], YAW[1]))
    MO.turn(local, sk, "hips", Q.axis(Y, yaw))
    for name in ("spine_1", "spine_2", "chest"):             # shared, so the back curves and has no kink
        MO.turn(local, sk, name, Q.axis(Y, -yaw / 3))
    if bend > 0:
        still = local
        b = _wave(ph, 2, 1.0, BEND_AT) + _wave(ph, 4, 0.15, BEND_AT + 0.05)
        b *= np.radians(bend) / np.ptp(b)
        for _ in range(4):                                   # the measured bend brought to what was asked
            local = still.copy()
            for name, k in BACK.items():
                MO.turn(local, sk, name, Q.axis(X, k * b))
            b = b * np.radians(bend) / max(np.ptp(back_bend(MO.fk(sk, local, hips_t)[0], sk.ix)), 1e-9)
    for name, (amp, at) in NOD.items():
        MO.turn(local, sk, name, Q.axis(X, np.radians(_wave(ph, 2, amp, at))))
    for j, (amp, at) in zip(sk.chains.get("tail", []), TAIL):
        MO.turn(local, sk, sk.names[j], Q.axis(X, np.radians(tail * _wave(ph, 2, amp, at))))
    return local, hips_t


def toes_kept(rig, ft, asked, gait_name, duty):
    """A fore toe that is curled keeps its place under a foot that was led (asked: the foot's turn before), and is its own again
    before the paw nears the ground."""
    for leg, L in rig.legs.items():
        if L["front"]:
            _, st, sw = MO.cycle(gait_name, leg, len(asked[leg]) - 1, duty)
            ft["toe"][leg] = ft["toe"][leg] + np.where(st, 0.0, np.sin(np.pi * np.minimum(sw / 0.75, 1))) * (ft["foot"][leg] - asked[leg])


def wrists_eased(rig, local, hips_t, ft, most):
    """The legs set on their paws' paths; a wrist folded past `most` degrees has its foot's turn eased. (turns, reach)"""
    before = local
    for _ in range(6):
        local, reach = rig.legs_ik(before.copy(), hips_t, ft["toe_at"], ft["foot"], ft["toe"])
        worst = 0.0
        for leg, L in rig.legs.items():
            if L["front"]:
                a = np.degrees(Q.angle(local[:, L["chain"][2]]))
                worst = max(worst, float(a.max()))
                s = np.where(ft["planted"][leg], 1.0, np.minimum(1.0, most / np.maximum(a, 1e-9)))
                ft["foot"][leg] = ft["foot"][leg] * s
        if worst <= most + 0.5:
            break
    return local, reach


def walk(rig: MO.Rig, bend: float = BEND["digitigrade"], tail: float = 1.0, name: str = "Walk",
         plan: str = "digitigrade") -> MO.Clip:
    """bend: the back's, in degrees. plan: how it carries itself (CARRY). tail: how much of its sway the tail makes (a tail hanging on the hind legs: little)."""
    sk, h, carry = rig.sk, rig.hip_h, CARRY[plan]
    v, period0, _ = MO.stride(rig, MO.GAITS["Walk"])
    body_len = abs(sk.pos[sk.ix("chest")][2] - sk.pos[sk.ix("hips")][2])
    k = STRIDE
    for attempt in range(96):
        # a stride too long for these legs is cut, and the step quickens with its square root (as in trot.py)
        F = max(12, 4 * int(round(period0 * np.sqrt(k) * MO.GAIT_FPS / 4)))   # every landing falls on a key
        stride = v * period0 * k
        ft = _feet(rig, stride, F, carry)
        local, hips_t = _body(rig, F, bend, tail, carry)
        for leg, L in rig.legs.items():                      # the shoulder blades swing with the fore legs (trot.py's too)
            if L["front"]:
                sc = sk.ix("front_shoulder_" + leg[-1])
                dz = ft["toe_at"][leg][:, 2] - L["T"][2]
                MO.turn(local, sk, sk.names[sc], Q.axis(X, -MO.blade_turn("Walk", plan, dz, float(np.linalg.norm(L["R"] - sk.pos[sc])))))
        asked = ft["foot"]
        ft["foot"], drop = MO.led(rig, local, hips_t, ft["toe_at"], ft["foot"], ft["planted"], ft["reaching"], body_len,
                                  "Walk", DUTY["back"], plan, DUTY["front"])
        toes_kept(rig, ft, asked, "Walk", DUTY["front"])
        short = drop.pop("short")
        dip = float(max(d.max() for d in drop.values()))
        if (dip <= CROUCH * h and short <= 0.002 * h) or attempt == 95:
            break
        k *= 0.98
    hips_t, local = MO.lowered(rig, local, hips_t, drop, body_len)
    local, reach = wrists_eased(rig, local, hips_t, ft, WRIST)
    speed = stride * MO.GAIT_FPS / F
    extras = dict(loop=True, fps=MO.GAIT_FPS, frames=F, locomotion="in_place", speed_m_per_s=round(float(speed), 4),
                  speed_at_real_height_m_per_s=round(float(speed * rig.scale), 4), gait="walk", **MO.change_speeds(rig, plan, "walk"), note=LOCKED)
    info = dict(hip_height_m=round(float(h), 4), period_s=round(F / MO.GAIT_FPS, 3), stride_m=round(float(stride), 4), stride_over_hip=round(float(stride / h), 3),
                stride_cut=round(k / STRIDE, 3), back_bend_degrees=round(float(bend), 2), duty=DUTY,
                crouch_share_of_hip=round(carry["sink"] + dip / h, 4), short_share_of_hip=round(float(short / h), 4),
                max_reach={q: round(float(r.max()), 3) for q, r in reach.items()})
    return MO.close(MO.Clip(name, MO.GAIT_FPS, local, hips_t, extras, ft["planted"], info))
