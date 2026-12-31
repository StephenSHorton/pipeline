"""A slow, heavy walk for a two-legged figure (docs/decisions.md D70), made from its own legs and real height. No clip is read.

For a skeleton whose legs are named thigh_, shin_ and foot_, each with _l and _r, hung in that order from one body bone. upper_arm_, forearm_ and
head are moved too when there. Lengths are shares of the leg, times shares of the cycle.

  - A foot that is down stays flat and still on the ground: the knee and hip are worked out from where it stands. It lifts nearly flat, as a
    block would, and is set down over its spot.
  - The body leans over the foot that is down, sinks as weight comes on and rises over the straight leg, twice a cycle.
  - The body turns a little with the legs, the arms swing against them, late, and the head turns back so it looks ahead.

Every number below is a pick, set by eye on one stone golem."""
from __future__ import annotations

import numpy as np

import clips as CL
import quat as Q
from model import Model, Refused

LEG = ("thigh", "shin", "foot")
DOWN = 0.64            # of the cycle a foot is down
STRIDE = 0.95          # of the leg: a whole cycle's way
SLOW = 0.8             # of the time a pendulum as long as the leg takes: a person's walk is about 0.58
LIFT = 0.13            # of the leg
REACH = 0.985          # of the straight leg: the most it stretches
SETTLE = 0.022         # of the leg: how far the body sinks and rises
SWAY = 0.36            # of half the way between the hips: how far the body goes over the foot that is down
ROLL, YAW, LEAN = 3.5, 6.0, 3.0           # degrees: the body's lean over that foot, its turn, and its lean ahead
TIP = 9.0              # degrees a swinging foot tips, toe down and then up
ARM, ELBOW, LATE = 17.0, 14.0, 0.05       # degrees the arm swings each way, the forearm's bend at the front of it, and how late both come
LEAST = 0.5            # of STRIDE: a shorter one is no walk
FPS = 30


def fits(m: Model) -> bool:
    names = {b["name"]: b["parent"] for b in m.bones}
    legs = [[f"{b}_{s}" for b in LEG] for s in "lr"]
    return all(b in names for leg in legs for b in leg) and names["thigh_l"] == names["thigh_r"] is not None \
        and all(names[b] == a for leg in legs for a, b in zip(leg, leg[1:]))


def _wave(ph, k, peak):
    return np.cos(2 * np.pi * k * (ph - peak))


def _turn(ax, degrees):
    return Q.axis(np.eye(3)["xyz".index(ax)], np.radians(degrees))


def _leg(hip, ankle, a, b):
    """The knee between hip and ankle (F, 3), thigh a and shin b long, bent ahead; and the knee's own axis."""
    d = ankle - hip
    long = np.linalg.norm(d, axis=1, keepdims=True)
    u = d / long
    side = np.cross(u, [0.0, 0, 1.0])
    side *= np.where(side[:, :1] < 0, -1, 1) / np.linalg.norm(side, axis=1, keepdims=True)
    ahead = np.cross(u, side)
    ahead *= np.where(ahead[:, 2:] < 0, -1, 1)
    c = np.clip((a * a + long ** 2 - b * b) / (2 * a * long), -1, 1)
    return hip + a * (c * u + np.sqrt(1 - c * c) * ahead), side


def walk(m: Model, name: str = "Walk") -> tuple[dict, dict]:
    """(the clip in clips.py's form, info)."""
    names = m.bone_names()
    head = {b["name"]: np.array(b["head"], float) for b in m.bones}
    par = {b["name"]: b["parent"] for b in m.bones}
    body = par["thigh_l"]
    legs = {s: [head[f"{b}_{s}"] for b in LEG] for s in "lr"}
    a, b = (np.mean([np.linalg.norm(p[i + 1] - p[i]) for p in legs.values()]) for i in (0, 1))
    long = float(a + b)
    low, high = m.bounds()
    real = m.meta.get("height_m")
    scale = real / float(high[1] - low[1]) if real else 1.0
    half = max(int(round(SLOW * 2 * np.pi * np.sqrt(long * scale / 9.81) * FPS / 2)), 8)
    n = 2 * half                                   # frames; the two sides are half a cycle apart to the frame
    ph = np.arange(n) / n
    hips = np.mean([p[0] for p in legs.values()], 0)
    # where both feet stand under the body: the same for left and right, or it limps
    under = float(np.mean([p[2][2] for p in legs.values()]))
    wide = abs(legs["l"][0][0] - legs["r"][0][0]) / 2
    left = {s: 1.0 if legs[s][0][0] > hips[0] else -1.0 for s in "lr"}
    phase = {"l": ph, "r": (ph + 0.5) % 1.0}
    mid = DOWN / 2                                 # of a foot's own cycle: the body is over it

    def path(p, stride):
        """A foot's way ahead of its place and over the ground, and how it tips, over its own cycle."""
        u = np.clip((p - DOWN) / (1 - DOWN), 0, 1)
        gone = u * u * u * (10 - 15 * u + 6 * u * u)
        z = np.where(p < DOWN, stride * (mid - p), stride * (mid - p) + stride * gone)
        y = LIFT * long * np.where(p < DOWN, 0, np.sin(np.pi * u ** 0.85) ** 2)
        tip = np.where(p < DOWN, 0, TIP * np.sin(2 * np.pi * u) * np.sin(np.pi * u))
        return z, y, tip

    # the body, over the left foot in the middle of its time down
    sway = SWAY * wide * left["l"] * _wave(ph, 1, mid)
    roll = -ROLL * left["l"] * _wave(ph, 1, mid)
    yaw = -YAW * left["l"] * _wave(ph, 1, 0.02)    # the hip of the foot that comes down is ahead
    turn = Q.mul(_turn("y", yaw), Q.mul(_turn("z", roll), np.tile(_turn("x", LEAN), (n, 1))))
    bob = SETTLE * long * _wave(ph, 2, mid + 0.02)
    centre = head[body]

    def hip(s, drop):
        at = centre + np.c_[sway, bob - drop, np.zeros(n)]
        return at + Q.rot(turn, legs[s][0] - centre)

    for cut in np.arange(1.0, LEAST - 0.01, -0.05):
        stride = STRIDE * cut * long
        ankles, tips = {}, {}
        for s in "lr":
            z, y, tips[s] = path(phase[s], stride)
            ankles[s] = np.c_[np.full(n, legs[s][2][0]), legs[s][2][1] + y, under + z]
        drop = 0.0
        for _ in range(40):                         # down until both legs reach in every frame
            over = max(float((np.linalg.norm(hip(s, drop) - ankles[s], axis=1)).max()) for s in "lr") - REACH * long
            if over <= 0:
                break
            drop += over * 1.05 + 1e-5
        if drop < 0.16 * long:
            break
    else:
        raise Refused("the legs do not reach a walk: look at the leg bones (look colour_by bone) and move one that is out of place with bone_set")

    world = {body: turn}
    for s in "lr":
        t, k, f = (f"{b_}_{s}" for b_ in LEG)
        H = hip(s, drop)
        K, side = _leg(H, ankles[s], a, b)
        for bone, d0, d1 in ((t, legs[s][1] - legs[s][0], K - H), (k, legs[s][2] - legs[s][1], ankles[s] - K)):
            world[bone] = Q.aim(np.tile(d0, (n, 1)), np.tile([1.0, 0, 0], (n, 1)), d1, side)
        world[f] = _turn("x", tips[s])
        arm = f"upper_arm_{s}"
        if arm in names:
            # against its own leg, whose foot is furthest ahead as it comes down
            swing = _wave(phase[s], 1, LATE)
            world[arm] = Q.mul(turn, _turn("x", ARM * swing))
            if par.get(f"forearm_{s}") == arm:
                world[f"forearm_{s}"] = Q.mul(world[arm], _turn("x", -ELBOW * (0.5 - 0.5 * _wave(phase[s], 1, LATE + 0.04))))
    if "head" in names:
        world["head"] = Q.mul(_turn("y", 0.25 * yaw), _turn("z", 0.25 * roll))
    channels = {}
    t = [round(i / FPS, 6) for i in range(n + 1)]
    for bone in names:
        if bone not in world:
            continue
        p = par[bone]
        while p is not None and p not in world:
            p = par[p]
        q = Q.norm(world[bone] if p is None else Q.mul(Q.inv(world[p]), world[bone]))
        q = np.concatenate([q, q[:1]])
        channels[bone] = CL.turns(q, t)
    move = np.c_[sway, bob - drop, np.zeros(n)]
    move = np.concatenate([move, move[:1]])
    for i, c in enumerate("xyz"):
        channels[body][c] = [[tt, round(float(v), 6), "linear"] for tt, v in zip(t, move[:, i])]
    speed = stride / (n / FPS)
    clip = {"name": name, "seconds": n / FPS, "fps": FPS, "loop": True, "channels": channels, "locomotion": "in_place", "speed_m_per_s": round(float(speed), 6), "gait": "walk"}
    notes = [] if cut >= 0.999 else [f"the stride was cut to {cut:.0%}: the legs reach no further"]
    return clip, {"stride_m": round(float(stride), 4), "leg_m": round(long, 4), "sinks_m": round(float(drop), 4), "real_height_m": real, "notes": notes}
