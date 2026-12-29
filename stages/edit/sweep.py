"""How far each joint of a stiff model turns (docs/decisions.md D70): the `joint_sweep` command, and the row check_motion adds for
the parts that run into each other in a clip.

Every joint is turned alone about each of the model's axes, both ways, STEP degrees at a time, and at each step the parts that
turn with it are held against all the parts that stay:

  - hit: how deep one part goes into another (metres), read at points all over both. What lies inside the joint's own ball does not count:
    there the two parts are meant to share the room.
  - open: how wide the crack between the two ends grows, from the body's end to the nearest thing on the turning side.

It answers three angles a way: `clear`, the last before anything touches; `usable`, the last before the joint's own ends sink in by more than SINK of
the joint's width or any other part is touched; and what stops it. It works on any model whose corners each hang on one
bone. No model, CPU only."""
from __future__ import annotations

import numpy as np

import clips as CL
import quat as Q
from model import Model, Refused
from muscle_geom import winding

STEP = 5.0             # degrees
FAR = 120.0            # degrees: no further, whatever is asked
TOUCH = 0.004          # of the model's height: less than this is no hit (the points are this far apart or so)
SINK = 0.25            # of the joint's width: how far its two ends may go into each other. Our pick, by eye on one golem: there an
                       # elbow, a shoulder and a neck still look like stone on stone; at one and a half times the angle a face is buried in the chest
POINTS = 110           # points along the model's height, on every part
AXES = ("rx", "ry", "rz")


class Part:
    def __init__(self, bone: str, tri: np.ndarray, gap: float):
        self.bone, self.T = bone, tri
        self.X = np.unique(np.round(np.concatenate([tri.reshape(-1, 3), _spread(tri, gap)]), 7), axis=0)
        self.lo, self.hi = tri.reshape(-1, 3).min(0), tri.reshape(-1, 3).max(0)
        from scipy.spatial import cKDTree
        self.tree = cKDTree(self.X)
        # the places held against other parts: every corner, and one place to each cube of the gap (long thin triangles hold far more points than that)
        cube = np.unique(np.floor(self.X / gap).astype(np.int64), axis=0, return_index=True)[1]
        self.Q = np.unique(np.round(np.concatenate([tri.reshape(-1, 3), self.X[cube]]), 7), axis=0)


def _spread(tri, gap):
    """Points about `gap` apart over the triangles."""
    out = []
    for t in tri:
        n = int(np.ceil(max(np.linalg.norm(t[1] - t[0]), np.linalg.norm(t[2] - t[1]), np.linalg.norm(t[0] - t[2])) / gap))
        n = min(max(n, 1), 60)
        i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
        k = i + j <= n
        a, b = i[k] / n, j[k] / n
        out.append(t[0] + a[:, None] * (t[1] - t[0]) + b[:, None] * (t[2] - t[0]))
    return np.concatenate(out) if out else np.zeros((0, 3))


def parts_of(m: Model) -> dict[str, Part]:
    """bone -> its part, or a refusal when some corner hangs on more than one bone."""
    if m.W is None or not m.bones:
        raise Refused("the model has no parts on bones: stiff makes them")
    used = np.unique(m.F)
    if (m.W[used].max(1) < 0.999).any():
        raise Refused("this skin bends: joint_sweep is for a model whose parts each hang on one bone (stiff makes them)")
    who = m.W.argmax(1)[m.F]
    if (who != who[:, :1]).any():
        raise Refused("some triangles hang between two bones: joint_sweep is for stiff parts (stiff makes them)")
    names = m.bone_names()
    tall = float(np.ptp(m.P[used, 1]))
    return {names[j]: Part(names[j], m.P[m.F[who[:, 0] == j]], tall / POINTS) for j in np.unique(who[:, 0])}


class Poses:
    """Where each bone takes the standing model's places: x -> R (x - head) + at."""

    def __init__(self, m: Model, rot, trans):
        self.heads = np.array([b["head"] for b in m.bones], float)
        self.names = m.bone_names()
        P, q = CL.world(m, rot, trans)
        self.P, self.R = P, np.stack([Q.rot(q, e) for e in np.eye(3)], -1)

    def into(self, f: int, a: str, b: str, X):
        """Places of a's part, as b's part sees them."""
        i, j = self.names.index(a), self.names.index(b)
        w = (X - self.heads[i]) @ self.R[f, i].T + self.P[f, i]
        return (w - self.P[f, j]) @ self.R[f, j] + self.heads[j]


def depth(a: Part, b: Part, X, skip, least: float, over: float = 0.0) -> float:
    """How deep a's points X (where b's part sees them) go into b. skip: balls [(place, radius)] that do not count; over: see hit."""
    k = ((X > b.lo + least) & (X < b.hi - least)).all(1)
    X = X[k]
    for c, r in skip:
        X = X[((X - c) ** 2).sum(1) > r * r]
    if not len(X):
        return 0.0
    d = b.tree.query(X)[0]
    k = d > max(least, over)
    if not k.any():
        return 0.0
    X, d = X[k], d[k]
    k = np.argsort(-d)                       # the deepest first: the first that is inside is the answer
    for i in range(0, len(k), 256):
        ins = winding(X[k[i:i + 256]], b.T) > 0.5
        if ins.any():
            return float(d[k[i:i + 256]][ins].max())
    return 0.0


def hit(poses: Poses, f: int, a: Part, b: Part, skip, least: float, over: float = 0.0) -> float:
    """How deep the parts a and b go into each other, whichever way is deeper; skip's places are where the model stands. over: 0 is answered for
    anything less deep than this, which is quicker."""
    one = depth(a, b, poses.into(f, a.bone, b.bone, a.Q), skip, least, over)
    return max(one, depth(b, a, poses.into(f, b.bone, a.bone, b.Q), skip, least, max(over, one)))


def record(m: Model) -> dict[str, dict]:
    return {j["bone"]: j for j in (m.rig.get("stiff") or {}).get("joints", [])}


def _balls(rec: dict, a: str, b: str) -> list:
    """The ball two neighbours share, as `depth`'s skip."""
    j = rec.get(a) if a in rec and rec[a]["above"] == b else rec.get(b) if b in rec and rec[b]["above"] == a else None
    return [(np.array(j["at"]), 1.03 * j["ball"])] if j else []


def _rim(part: Part, j: dict):
    """The points of the body's end at a joint: near its plane, outside the ball and within the joint's width."""
    v = part.T.reshape(-1, 3) - j["at"]
    u, r = -(v @ np.array(j["along"])), np.linalg.norm(v, axis=1)
    side = np.linalg.norm(v + u[:, None] * np.array(j["along"]), axis=1)
    k = (np.abs(u - j["up"]) < 0.02 * j["half_width"] + 1e-5) & (r > j["ball"]) & (side < 1.3 * j["half_width"])
    return np.unique(np.round(v[k] + j["at"], 7), axis=0)


def sweep(m: Model, a: dict) -> dict:
    parts = parts_of(m)
    names = m.bone_names()
    par = {b["name"]: b["parent"] for b in m.bones}
    rec = record(m)
    can = [n for n in names if n in parts and par[n] is not None]
    asked = a.get("joints") or [n for n in can if n in rec] or can
    bad = [n for n in asked if n not in can]
    if bad:
        raise Refused(f"no part turns at {', '.join(bad)}", can)
    most = float(a.get("most", FAR))
    if not STEP <= most <= FAR:
        raise Refused(f"most is a number of degrees from {STEP:g} to {FAR:g}")
    tall = float(np.ptp(m.P[np.unique(m.F), 1]))
    least = TOUCH * tall
    from stiff import under
    angles = np.arange(STEP, most + 1e-6, STEP)
    out = []
    for bone in asked:
        moving = [n for n in under(m, bone) if n in parts]
        still = [n for n in parts if n not in moving]
        j = rec.get(bone)
        width = 2 * j["half_width"] if j else None
        rim = _rim(parts[j["above"]], j) if j and j["above"] in parts else np.zeros((0, 3))
        row = {"joint": bone, "width": None if width is None else round(width, 4)}
        b = names.index(bone)
        from scipy.spatial import cKDTree
        end = np.concatenate([parts[n].X for n in moving])
        end = cKDTree(end[np.linalg.norm(end - m.bones[b]["head"], axis=1) < 3 * (width or tall)]) if len(rim) else None
        # what touches as the model stands (a fist drawn against the hip) is no news when it turns
        poses0 = _turned(m, b, 0, np.zeros(1))
        rest = {(x, y): hit(poses0, 0, parts[x], parts[y], _balls(rec, x, y), least) for x in moving for y in still}
        crack0 = float(end.query(rim)[0].max()) if len(rim) else 0.0
        row["crack_at_rest"] = round(crack0, 4)
        for ax, name in enumerate(AXES):
            for way, sign in (("up", 1), ("down", -1)):
                poses = _turned(m, b, ax, sign * angles)
                clear = usable = most
                stop, deepest, crack = None, 0.0, 0.0
                for f, ang in enumerate(angles):
                    worst = 0.0
                    for (x, y), d0 in rest.items():
                        d = hit(poses, f, parts[x], parts[y], _balls(rec, x, y), least, max(d0 * 1.1, least))
                        if d <= max(d0 * 1.1, least):
                            continue
                        clear = min(clear, ang - STEP)
                        own = j is not None and x == bone and y == j["above"]
                        if d > (SINK * width if own else least):
                            usable = min(usable, ang - STEP)
                            if stop is None or d > worst:
                                stop = f"{x} {'sinks into' if own else 'hits'} {y}"
                        worst = max(worst, d)
                    if usable < ang:
                        break
                    deepest = max(deepest, worst)
                    if len(rim):
                        R = poses.R[f, b]
                        crack = max(crack, float(end.query((rim - poses.P[f, b]) @ R + poses.heads[b])[0].max()) - crack0)
                row[f"{name}{'+' if sign > 0 else '-'}"] = {"clear": clear, "usable": usable, "stops": stop, "sinks": round(deepest, 4),
                                                            "opens": round(max(crack, 0.0), 4)}
        out.append(row)
    return {"joints": out, "step": STEP, "most": most, "touch_m": round(least, 4),
            "note": "degrees about the model's own axes, one axis at a time from standing. clear: nothing touches; usable: the joint's two ends sink into each other by "
                    f"at most {SINK:.0%} of its width and no other part is touched; sinks and opens (metres): the most within usable. Two axes at once, or two "
                    "joints, are not swept: check_motion looks at the parts in a whole clip"}


def _turned(m: Model, b: int, ax: int, degrees) -> Poses:
    rot = np.tile(Q.I, (len(degrees), len(m.bones), 1))
    rot[:, b] = Q.axis(np.eye(3)[ax], np.radians(degrees))
    return Poses(m, rot, np.tile(CL.rest_offsets(m), (len(degrees), 1, 1)))


def in_clip(m: Model, c: dict) -> list[dict]:
    """The pairs of parts that go into each other in a clip further than they stand: [{parts, depth, share of the joint's width or None, time, own}], the deepest first."""
    parts, rec = parts_of(m), record(m)
    least = TOUCH * float(np.ptp(m.P[np.unique(m.F), 1]))
    times, rot, trans = CL.sample(m, c)
    keep = np.unique(np.linspace(0, len(times) - 1, min(len(times), 40)).round().astype(int))
    poses = Poses(m, rot[keep], trans[keep])
    rest = _turned(m, 0, 0, np.zeros(1))
    names, out = list(parts), []
    for i, x in enumerate(names):
        for y in names[i + 1:]:
            skip = _balls(rec, x, y)
            d0 = hit(rest, 0, parts[x], parts[y], skip, least)
            deep, f = max(1.1 * d0, least), None
            for i_ in range(len(keep)):
                d = hit(poses, i_, parts[x], parts[y], skip, least, deep)
                if d > deep:
                    deep, f = d, i_
            if f is None:
                continue
            j = rec.get(x) if skip and rec.get(x, {}).get("above") == y else rec.get(y) if skip else None
            out.append({"parts": [x, y], "depth": float(deep), "share": float(deep / (2 * j["half_width"])) if j else None, "time": round(float(times[keep[f]]), 3)})
    return sorted(out, key=lambda r: -r["depth"])
