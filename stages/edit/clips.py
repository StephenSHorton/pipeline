"""Clips as keys an AI writes (the `clip` and `keys` commands), sampled to frames, posed and skinned, and checked.

A clip is {name, seconds, fps, loop, channels: {bone: {channel: [[time, value, ease], ...]}}}. Channels are rx, ry
and rz (degrees, turns about the model's own x, y and z axes at rest: every rest turn is zero, so a bone's axes are
the model's) and x, y and z (metres, a move of the bone's head added to where it stands at rest). The turns are put
together x first, then y, then z. A channel with no keys stays at rest.

Each key's ease says how the value comes into that key from the one before:
  linear   straight
  in       starts slowly, ends fast
  out      starts fast, ends slowly
  inout    slow at both ends
  hold     keeps the previous key's value until this key's time, then jumps
  step     jumps to this key's value right after the previous key
  back     goes a little past this key's value (about 10% of the change) and settles back onto it (overshoot)
  spring   rings about this key's value like a damped spring and settles on it
Before the first key the first key's value holds; after the last, the last's.

The keys and eases replace the fixed curves of motion.bark (the animate work), which keyed the same principles
(anticipation, overshoot, a settle) as numbers in code. No model, CPU only.
"""
from __future__ import annotations

import numpy as np

import paths  # noqa: F401
import quat as Q  # noqa: E402

EASES = ("linear", "in", "out", "inout", "hold", "step", "back", "spring")
CHANNELS = ("rx", "ry", "rz", "x", "y", "z")
BACK = 1.70158
# what a clip says of itself beside its loop and speed, kept in the session and in the saved file's extras (pack.py): which gait it is, the speeds at which
# a game goes over to the next faster and the next slower one (metres of the file, as speed_m_per_s), which ready-made move (moves.py), and when in a
# gallop the left hind foot lands, which is where a walk and a trot start
SAYS = ("gait", "change_up_m_per_s", "change_down_m_per_s", "move", "left_hind_lands_s")


def ease(name: str, u):
    u = np.clip(np.asarray(u, float), 0, 1)
    if name == "linear":
        return u
    if name == "in":
        return u * u
    if name == "out":
        return 1 - (1 - u) ** 2
    if name == "inout":
        return u * u * (3 - 2 * u)
    if name == "hold":
        return np.where(u >= 1, 1.0, 0.0)
    if name == "step":
        return np.where(u > 0, 1.0, 0.0)
    if name == "back":
        v = u - 1
        return 1 + (BACK + 1) * v ** 3 + BACK * v ** 2
    if name == "spring":
        return 1 - (1 - u) * np.exp(-4 * u) * np.cos(5 * np.pi * u)
    raise ValueError(name)


def curve(keys: list, t) -> np.ndarray:
    """The channel's value at times t from its keys [[time, value, ease]]."""
    t = np.asarray(t, float)
    ks = sorted(keys, key=lambda k: k[0])
    ts = np.array([k[0] for k in ks], float)
    vs = np.array([k[1] for k in ks], float)
    out = np.full(t.shape, vs[0])
    out[t >= ts[-1]] = vs[-1]
    for i in range(1, len(ks)):
        a, b = ts[i - 1], ts[i]
        inside = (t >= a) & (t < b) if i < len(ks) - 1 else (t >= a) & (t <= b)
        if not inside.any():
            continue
        e = ks[i][2] if len(ks[i]) > 2 else "linear"
        u = (t[inside] - a) / max(b - a, 1e-9)
        out[inside] = vs[i - 1] + (vs[i] - vs[i - 1]) * ease(e, u)
    return out


def frame_times(c: dict) -> np.ndarray:
    n = max(1, int(round(c["seconds"] * c["fps"])))
    return np.arange(n + 1) / c["fps"]


def rest_offsets(m) -> np.ndarray:
    names = m.bone_names()
    heads = np.array([b["head"] for b in m.bones], float)
    par = [names.index(b["parent"]) if b["parent"] else -1 for b in m.bones]
    return np.array([heads[j] - (heads[p] if p >= 0 else 0) for j, p in enumerate(par)]).reshape(-1, 3)


def sample(m, c: dict, t=None):
    """(times, local turns (F, J, 4), local moves (F, J, 3)) of clip c at its frames (or at times t)."""
    times = frame_times(c) if t is None else np.atleast_1d(np.asarray(t, float))
    J = len(m.bones)
    rot = np.tile(Q.I, (len(times), J, 1))
    trans = np.tile(rest_offsets(m), (len(times), 1, 1))
    X, Y, Z = np.eye(3)
    for j, b in enumerate(m.bones):
        ch = c["channels"].get(b["name"], {})
        q = np.tile(Q.I, (len(times), 1))
        for name, ax in (("rx", X), ("ry", Y), ("rz", Z)):     # x first, then y, then z
            if name in ch:
                q = Q.mul(Q.axis(ax, np.radians(curve(ch[name], times))), q)
        rot[:, j] = Q.norm(q)
        for k, name in enumerate(("x", "y", "z")):
            if name in ch:
                trans[:, j, k] += curve(ch[name], times)
    return times, rot, trans


def world(m, rot, trans):
    """Bone heads (F, J, 3) and turns (F, J, 4) in the model's frame."""
    names = m.bone_names()
    par = [names.index(b["parent"]) if b["parent"] else -1 for b in m.bones]
    F, J = rot.shape[:2]
    Pw, Qw = np.zeros((F, J, 3)), np.zeros((F, J, 4))
    done = [False] * J

    def go(j):
        if done[j]:
            return
        p = par[j]
        if p < 0:
            Pw[:, j] = trans[:, j]
            Qw[:, j] = rot[:, j]
        else:
            go(p)
            Pw[:, j] = Pw[:, p] + Q.rot(Qw[:, p], trans[:, j])
            Qw[:, j] = Q.norm(Q.mul(Qw[:, p], rot[:, j]))
        done[j] = True

    for j in range(J):
        go(j)
    return Pw, Qw


def skin(m, Pw, Qw, P=None, W=None) -> np.ndarray:
    """Corners (F, n, 3) moved by the bones (linear blend skinning, as an engine does). P and W: another mesh's on the same
    bones (the inside parts, D61); left out, the skin's own."""
    P = m.P if P is None else P
    heads = np.array([b["head"] for b in m.bones], float)
    W = m.W if W is None else W
    F = Pw.shape[0]
    X = np.zeros((F,) + P.shape)
    for j in np.where(W.max(0) > 0)[0]:
        w = W[:, j][None, :, None]
        X += w * (Q.rot(Qw[:, j][:, None, :], (P - heads[j])[None]) + Pw[:, j][:, None, :])
    return X


def posed(m, clip: str | None, times) -> np.ndarray:
    """Corners (F, n, 3) at the given times of a clip (rest when clip is None or the model is not skinned)."""
    times = np.atleast_1d(np.asarray(times, float))
    if clip is None or m.W is None or not m.bones:
        return np.broadcast_to(m.P, (len(times),) + m.P.shape).copy()
    c = clip_of(m, clip)
    _, rot, trans = sample(m, c, times)
    Pw, Qw = world(m, rot, trans)
    return skin(m, Pw, Qw)


def turns(q, t) -> dict:
    """Turns over time (F, 4) as rx, ry and rz keys at the times t."""
    R = np.stack([Q.rot(q, e) for e in np.eye(3)], -1)       # columns: the turned axes; q is x, then y, then z
    a = {"rx": np.arctan2(R[:, 2, 1], R[:, 2, 2]), "ry": -np.arcsin(np.clip(R[:, 2, 0], -1, 1)),
         "rz": np.arctan2(R[:, 1, 0], R[:, 0, 0])}
    return {k: [[tt, round(float(v), 5), "linear"] for tt, v in zip(t, np.degrees(np.unwrap(x)))] for k, x in a.items()}


def keyed(sk, clip) -> dict:
    """A clip made by code (motion.Clip: local turns and the hips' path) as keys, one a frame, in this file's form."""
    F = len(clip.local) - 1
    t = [round(k / clip.fps, 6) for k in range(F + 1)]
    ch = {}
    for j, bone in enumerate(sk.names):
        q = clip.local[:, j]
        if float(np.degrees(Q.angle(q)).max()) < 1e-3:
            continue
        ch[bone] = turns(q, t)
    move = clip.hips_t - (sk.pos[sk.ix("hips")] - sk.pos[sk.ix("root")])
    for i, k in enumerate("xyz"):
        ch.setdefault("hips", {})[k] = [[tt, round(float(v), 6), "linear"] for tt, v in zip(t, move[:, i])]
    return {"name": clip.name, "seconds": F / clip.fps, "fps": clip.fps, "loop": clip.extras.get("loop", True), "channels": ch,
            **{k: clip.extras[k] for k in ("locomotion", "speed_m_per_s", *SAYS) if k in clip.extras}}


def clip_of(m, name: str) -> dict:
    for c in m.clips:
        if c["name"] == name:
            return c
    from model import Refused
    raise Refused(f"no clip named {name!r}" + ("; add one with clip" if not m.clips else ""), m.clip_names())
