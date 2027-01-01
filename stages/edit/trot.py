"""The trot, made for any four-legged skeleton from its own leg lengths and real size. No clip is read.

Two beats a cycle: a hind foot and the fore foot across from it come down together, push off together, and for a moment
no foot is down at all. The left and right sides do the same thing half a cycle apart. As in walk.py, lengths are shares
of the hip height h, times are shares of the cycle or of the swing, and the paws' paths come first:

  - the stride and its time go with the size alone (STRIDE, PERIOD), so animals of all sizes trot alike (but see LEAST). A foot is down for
    a little over a third of the time: over the ground it covers then the legs reach no further than in the walk, and the
    rest of the long stride goes by while the foot is in the air
  - the body's rise and fall is not picked but follows from that (`bounce`): the legs push it up as a spring does, a
    half sine of force while a pair is down, and it falls freely while none is. Lowest in mid stance, highest in the air
  - a paw is over its landing spot just as it lands and not before: held out early it would have to reach further than it
    ever does on the ground, and the stride would have to be cut for it
  - the hind legs are led by the thigh and the fore legs by the upper arm, on a wrist that is straight from before the paw
    lands until its heel comes up (motion.led, the "Trot" rows of its tables)
  - the trunk stays level and nearly stiff, the head is carried quietly, and the tail rides a little behind the bounce

What is published: dogs' stance share .39 to .47 (Fischer and others 2018, doi 10.1038/s41598-018-34310-0), horses' .39 to .49 in
hand (doi 10.3390/ani12213053) and .35 to .42 collected (doi 10.3390/ani9100763); a horse's cycle .63 to .78 s and its withers'
rise 47 to 92 mm (the first of those two). The moment in the air is longer than a real horse's (2 to 9% of the cycle each
time), on purpose: that would hardly be seen in a game. The other numbers are picks, set by eye on a dog, a horse and a pig.
"""
from __future__ import annotations

import numpy as np

import motion as MO
import quat as Q
import tail_clear as TC
import walk as WK
from motion import X, Y

STRIDE = {"digitigrade": 1.8, "unguligrade": 1.65}     # of hip height: how far one cycle goes
PERIOD = {"digitigrade": 2.35, "unguligrade": 2.1}      # one cycle's time, in units of the square root of h / g
LEAST = 18         # keys: a very small animal's cycle would be over in so few that its paws jump from one to the next. Held at this many,
                   # an animal under about 0.3 m trots slower for its size (at 0.2 m a Froude number of about 0.4)
DUTY = {"front": 0.38, "back": 0.38}                   # share of the cycle a paw is down
# how each body plan carries itself, in shares of hip height, as walk.CARRY: how high a paw swings (front, back), how much
# lower than standing the body is carried as a pair lands, and how much further back than the model stands them the hind
# (behind) and the fore feet (before) are set down
CARRY = {"digitigrade": dict(front=0.10, back=0.085, sink=0.05, behind=0.05, before=0.06),
         "unguligrade": dict(front=0.10, back=0.085, sink=0.03, behind=0.0, before=0.05)}
LIFT = (0.85, 1.5) # the paw's height over the swing: highest a little before half way (below 1), and how flat the top is. A flat one gets
                   # the paws well off the ground while no foot is down, without folding elbow and stifle further
CROUCH = 0.04      # of hip height: the most the body may dip below that before the stride is cut
SHUFFLE = 0.7      # a stride cut below this share of STRIDE is no trot
WRIST = 105.0      # degrees: the most a fore foot folds from rest
# the hind foot's and every toe's turn over the swing, degrees, as in walk.py (a fore foot's comes from motion.led)
HEEL = {"front": 22.0, "back": 24.0}
FOOT = {"front": [(0.22, 34), (0.42, 26), (0.6, 5), (0.76, -8), (1, 0)], "back": [(0.2, 24), (0.4, 10), (0.6, -6), (0.78, -10), (1, 0)]}
TOE = WK.TOE
CURL = (40.0, 6.0) # degrees: a hind toe curls about this far under its own foot at the most, and how softly it stops there. The foot is
                   # led by the thigh and tips further than FOOT says; a toe that kept TOE all the same folded 47 to 68 degrees, and
                   # pinched the skin over its joint to a quarter of its width
# what moves twice a cycle, in degrees from the middle:
BEND = {"digitigrade": 2.5, "unguligrade": 1.0}        # the back, in all: most bent in the air, straightest under the load
NOD = {"neck_1": 0.9, "head": -0.9}                    # the head rises a little less than the withers, and stays level
TAIL = [(3.0, 0.45), (3.0, 0.6), (4.0, 0.75), (4.0, 0.9)]           # each bone, and when: 0 in mid stance, 1 in the middle of the flight
RAISE = {"digitigrade": 3.0, "unguligrade": 0.0}       # how much higher than standing the tail's root is held
LOW = 0.5          # a tail that hangs near the ground keeps this share of its room above it
YAW = 1.5          # once a cycle: the hips turn towards the hind paw that lands, and the back turns it off again
SWAY = 0.006       # of hip height, towards the hind paw that is down


def bounce(ph, duty, period, g):
    """The body's height through the cycle (ph: shares of it), 0 as a pair lands. Each half cycle a pair is down for `duty`
    of the period and pushes with a half sine of force that just carries the body's weight over the whole half, then nothing
    does: the same laws for any size, from gravity (g, in the same lengths) and time alone."""
    step, down = period / 2, duty * period
    t = np.mod(ph, 0.5) * period
    s, f = np.minimum(t, down), np.maximum(t - down, 0)
    return (g * down / 2 * s - g * s * s / 2 - g * step * down / (2 * np.pi) * np.sin(np.pi * s / down)
            + g * (step - down) / 2 * f - g * f * f / 2)


def _feet(rig, stride, F, carry):
    """Per leg over F + 1 keys: the toe joint's place, the foot's and the toe's turn, down or not, reaching or not."""
    h = rig.hip_h
    out = {k: {} for k in ("toe_at", "foot", "toe", "planted", "reaching")}
    for leg, L in rig.legs.items():
        end = "front" if L["front"] else "back"
        pair = [rig.legs[f"{end}_{s}"] for s in "lr"]
        d = DUTY[end]
        u, st, sw = MO.cycle("Trot", leg, F, d)
        S = stride * d                                       # how far the body goes by while the paw is down
        z0 = float(np.mean([WK.stand(p) for p in pair])) - carry["before" if L["front"] else "behind"] * h
        z = np.where(st, z0 + S / 2 - u / d * S, z0 - S / 2 + (MO.smooth(sw) - sw * (1 - d)) / d * S)
        y = L["down"][1] + np.where(st, 0.0, carry[end] * h * (1 - (1 - np.sin(np.pi * sw ** LIFT[0])) ** LIFT[1]))
        foot = np.radians(np.where(st, HEEL[end] * MO.smooth((u / d - 0.5) / 0.5), MO.keys(sw, [(0, HEEL[end])] + FOOT[end])))
        toe = np.radians(np.where(st, 0.0, MO.keys(sw, TOE[end])))
        tip = L["E"] - L["T"]                                # a curled toe turns about its tip (walk.py)
        out["toe_at"][leg] = np.stack([np.full(F + 1, L["T"][0]), y, z], 1) + tip - Q.rot(Q.axis(X, np.maximum(toe, 0)), tip)
        out["foot"][leg] = foot + np.mean([WK._angle(q["A"] - q["T"]) for q in pair]) - WK._angle(L["A"] - L["T"])
        out["toe"][leg] = toe
        out["planted"][leg] = st
        out["reaching"][leg] = ~st & (sw > 0.5)
    return out


def _toes_eased(rig, ft):
    """A hind toe folded too far under its led foot gives some of it up, only while the paw is in the air."""
    for leg, L in rig.legs.items():
        if not L["front"]:
            most, soft = np.radians(CURL)
            over = (ft["toe"][leg] - ft["foot"][leg] - most) / soft
            ft["toe"][leg] = ft["toe"][leg] - np.where(ft["planted"][leg], 0.0, soft * np.logaddexp(0, over))


def _body(rig, F, period, plan, tail):
    """The trunk's, head's and tail's turns and the hips' path, over F + 1 keys."""
    sk, h = rig.sk, rig.hip_h
    ph = np.arange(F + 1) / F
    duty = float(np.mean(list(DUTY.values())))
    twice = lambda at: np.cos(4 * np.pi * (ph - duty / 2 - at / 4))      # at 0: most in mid stance, 1: in mid flight
    local, hips_t = rig.blank(F + 1)
    hips_t[:, 0] += SWAY * h * np.cos(2 * np.pi * (ph - duty / 2))
    hips_t[:, 1] += bounce(ph, duty, period, MO.G / rig.scale) - CARRY[plan]["sink"] * h
    yaw = -np.radians(YAW) * np.cos(2 * np.pi * ph)
    MO.turn(local, sk, "hips", Q.axis(Y, yaw))
    for name in ("spine_1", "spine_2", "chest"):
        MO.turn(local, sk, name, Q.axis(Y, -yaw / 3))
    for name, k in WK.BACK.items():
        MO.turn(local, sk, name, Q.axis(X, k * np.radians(BEND[plan]) / 2 * twice(1)))
    for name, amp in NOD.items():
        MO.turn(local, sk, name, Q.axis(X, np.radians(amp) * twice(1)))
    for i, j in enumerate(sk.chains.get("tail", [])[:len(TAIL)]):
        amp, at = TAIL[i]
        MO.turn(local, sk, sk.names[j], Q.axis(X, np.radians(tail * amp * twice(at) + (RAISE[plan] if i == 0 else 0.0))))
    return local, hips_t


def _tail_up(rig, local, hips_t):
    """A tail that hangs near the ground would go into it as the body comes down: its root is raised, for the whole loop alike,
    until the ends of its bones keep LOW of the height they stand at."""
    sk = rig.sk
    chain = sk.chains.get("tail", [])
    if not chain:
        return local
    least = LOW * min(min(sk.tip[j][1] for j in chain), 0.1 * rig.hip_h)
    for up in np.radians(np.arange(0.0, 31.0, 1.0)):
        out = local.copy()
        MO.turn(out, sk, sk.names[chain[0]], Q.axis(X, up))
        Pw, Qw = MO.fk(sk, out, hips_t)
        if min((Pw[:, j] + Q.rot(Qw[:, j], sk.tip[j] - sk.pos[j]))[:, 1].min() for j in chain) >= least:
            break
    return out


def trot(rig: MO.Rig, plan: str = "digitigrade", tail: float = 1.0, name: str = "Jog") -> MO.Clip:
    """plan: how it carries itself (CARRY and the other tables). tail: how much of its swing the tail makes."""
    sk, h, carry = rig.sk, rig.hip_h, CARRY[plan]
    body_len = abs(sk.pos[sk.ix("chest")][2] - sk.pos[sk.ix("hips")][2])
    k = 1.0
    for attempt in range(48):
        # a stride too long for these legs is cut, and the step quickens with its square root (as in walk.py)
        period = PERIOD[plan] * np.sqrt(k * h * rig.scale / MO.G)
        F = max(LEAST, 2 * int(round(period * MO.GAIT_FPS / 2)))   # even, so both pairs land on a key
        stride = STRIDE[plan] * h * k
        ft = _feet(rig, stride, F, carry)
        local, hips_t = _body(rig, F, period, plan, tail)
        for leg, L in rig.legs.items():
            if L["front"]:
                sc = sk.ix("front_shoulder_" + leg[-1])
                dz = ft["toe_at"][leg][:, 2] - L["T"][2]
                MO.turn(local, sk, sk.names[sc], Q.axis(X, -MO.blade_turn("Trot", plan, dz, float(np.linalg.norm(L["R"] - sk.pos[sc])))))
        asked = ft["foot"]
        ft["foot"], drop = MO.led(rig, local, hips_t, ft["toe_at"], ft["foot"], ft["planted"], ft["reaching"], body_len,
                                  "Trot", DUTY["back"], plan, DUTY["front"])
        WK.toes_kept(rig, ft, asked, "Trot", DUTY["front"])
        _toes_eased(rig, ft)
        short = drop.pop("short")
        dip = float(max(d.max() for d in drop.values()))
        if (dip <= CROUCH * h and short <= 0.002 * h) or attempt == 47:
            break
        k *= 0.98
    hips_t, local = MO.lowered(rig, local, hips_t, drop, body_len)
    local, reach = WK.wrists_eased(rig, local, hips_t, ft, WRIST)
    local = _tail_up(rig, local, hips_t)
    speed = stride * MO.GAIT_FPS / F
    extras = dict(loop=True, fps=MO.GAIT_FPS, frames=F, locomotion="in_place", speed_m_per_s=round(float(speed), 4),
                  speed_at_real_height_m_per_s=round(float(speed * rig.scale), 4), gait="trot", **MO.change_speeds(rig, plan, "trot"), note=WK.LOCKED)
    info = dict(hip_height_m=round(float(h), 4), period_s=round(F / MO.GAIT_FPS, 3), stride_m=round(float(stride), 4), stride_over_hip=round(float(stride / h), 3),
                stride_cut=round(k, 3), froude=round(float((speed * rig.scale) ** 2 / (MO.G * h * rig.scale)), 3), back_bend_degrees=BEND[plan], duty=DUTY,
                rise_share_of_hip=round(float(np.ptp(hips_t[:, 1]) / h), 4),
                crouch_share_of_hip=round(carry["sink"] + dip / h, 4), short_share_of_hip=round(float(short / h), 4),
                max_reach={q: round(float(r.max()), 3) for q, r in reach.items()})
    return MO.close(MO.Clip(name, MO.GAIT_FPS, local, hips_t, extras, ft["planted"], info))


def fitted(sk, scale: float, sole: dict, tail: float = 1.0, name: str = "Jog", plan: str = "digitigrade") -> MO.Clip:
    """The trot with a stride worth the name, each paw set down on the ground where its leg can reach it (walk.settled)."""
    return WK.settled(lambda s: trot(MO.Rig(sk, scale, s, 1.0), plan, tail, name), sole, SHUFFLE)


def on_model(m, name="Jog"):
    """The trot for an edit session's model (rigged by rig_auto): (clip in clips.py's form, info)."""
    import clips as CL
    sk, scale, sole, plan = WK._measured(m)
    clip = fitted(sk, scale, sole, WK._hanging(m), name, plan)
    clip = TC.cleared(clip, sk, m.P, m.F, m.W)
    ears = {k: (c, 4.0) for k, c in sk.chains.items() if k.startswith("ear")}
    clip = MO.close(MO.springs(sk, clip, ears))
    return CL.keyed(sk, clip), dict(clip.info, plan=plan, real_height_m=m.meta.get("height_m"))
