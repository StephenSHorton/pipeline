"""Where a mark stands (docs/decisions.md D79): a place given as a point, spots, a bone or a measured worst place, made into spots in
rest space, with the moment, a camera that sees it from outside the skin, where it is in words, and what was measured there.
"""
from __future__ import annotations

import json
from pathlib import Path
from zipfile import BadZipFile

import numpy as np

from explain_measure import LEAST, MOST, joints, where
from explain_play import NotMeasured, Play
from explain_rules import KIND, LIMITS, far, read_heat, value_of
from muscle_contact import closest

NEAR = 0.1              # of the size: a point farther than this from the skin is not on it
USUAL = 0.06            # of the size: a point's reach when none is given
WAYS = ("at", "spots", "bone", "worst", "changed")
KINDS = ", ".join(KIND)


class Unplaced(NotMeasured):
    """A mark that cannot stand anywhere, and what could be given instead."""

    def __init__(self, why: str, valid=()):
        super().__init__(why)
        self.valid = list(valid)


class Item:
    """One item's models and what was measured of them, each read when first asked for."""

    def __init__(self, it: dict):
        self.it, self._play, self._heat, self._measured = it, {}, {}, None

    def play(self, side: str) -> Play | None:
        """That side's model; None where there is none, or it cannot be read."""
        if side not in self._play:
            try:
                self._play[side] = Play(self.it[side]) if self.it.get(side) else None
            except Exception as e:      # noqa: BLE001: whatever is wrong with a file, the other one goes on
                self._play[side] = e
        p = self._play[side]
        return p if isinstance(p, Play) else None

    def model(self, side: str) -> Play:
        """The model a mark on this side stands on: the now for both."""
        for s in ("before", "now") if side == "before" else ("now", "before"):
            if self.play(s):
                return self.play(s)
        raise next((e for e in self._play.values() if e), NotMeasured("There is no model"))

    @property
    def size(self) -> float:
        return self.model("now").size[0]

    def measured(self) -> dict | None:
        if self._measured is None and self.it.get("measured") and Path(self.it["measured"]).is_file():
            self._measured = json.loads(Path(self.it["measured"]).read_text())
        return self._measured

    def clip(self, name) -> dict | None:
        """What was measured of a clip."""
        return next((c for c in (self.measured() or {}).get("clips", []) if c["clip"] == name), None)

    def values(self, name: str, triangles: int):
        """(moments, kind -> (moments + 1, triangles) values) of a heat file of a model of so many triangles; None for any other."""
        if name not in self._heat:
            self._heat[name] = None
            file = Path(self.it["measured"]).parent / name
            try:
                T, M, planes = read_heat(file.read_bytes())
                if T == triangles:
                    self._heat[name] = M, {k: value_of(k, b) for k, b in planes.items()}
                    with np.load(f"{file}.npz") as more:
                        for k, v in self._heat[name][1].items():
                            v.reshape(-1)[more[f"{k}_i"]] = more[f"{k}_v"]
            except (OSError, ValueError, KeyError, BadZipFile):
                pass                    # without what is past the scale's end, its end
        return self._heat[name]


def place(it: Item, m: dict) -> dict:
    """What a mark's answer holds (but for its key), or Unplaced."""
    given, side = m.get("place") or {}, m.get("side") or "both"
    ways = [w for w in WAYS if w in given]
    if len(ways) != 1:
        raise Unplaced("Say where in exactly one way: " + ", ".join(WAYS), WAYS)
    way, p, size = ways[0], it.model(side), it.size
    clip, at = m.get("clip") or it.it.get("clip"), m.get("at")
    if m.get("clip") and not any(q and m["clip"] in q.clips for q in (it.play("before"), it.play("now"))):
        raise Unplaced(f"There is no clip {m['clip']}", sorted({c for q in (it.play("before"), it.play("now")) if q for c in q.clips}))
    r = given.get("r")
    if r is not None and not (_number(r) and r > 0):
        raise Unplaced("r must be a length over 0, in metres")
    if way == "at":
        spots = [_point(p, given["at"], r, size)]
    elif way == "spots":
        spots = _spots(p, given["spots"], size)
    elif way == "bone":
        spots = [_bone(p, given["bone"], r, size)]
    else:
        w = _worst(it, given, clip) if way == "worst" else _changed(it, given, clip)
        spots, at = [{"at": w["spot"]["at"], "r": r or w["spot"]["r"]}], w["at"] if at is None else at
        if given.get("side") == "before" and it.play("before"):
            p = it.play("before")
    there = numbers(it, spots, clip)
    if way == "changed":                # the change it is about, not the worst of another kind beside it
        there[given["changed"]] = {"before": w["before"], "now": w["now"]}
    bones, words = (w["bones"], w["place"]) if way in ("worst", "changed") else where(p, within(p, spots), np.asarray(spots[0]["at"], float))
    return {"spots": spots, "clip": clip, "at": at, "view": m.get("view") or view_of(p, spots, clip, at or 0.0),
            "place": words, "bones": bones, "numbers": there}


def _number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and np.isfinite(x)


def _three(v) -> np.ndarray:
    if not isinstance(v, (list, tuple)) or len(v) != 3 or not all(_number(x) for x in v):
        raise Unplaced("A place is three numbers [x, y, z] in metres")
    return np.asarray(v, float)


def on_skin(p: Play, x: np.ndarray, tri=None) -> tuple[np.ndarray, float]:
    """The nearest place on the skin (or on some of its triangles), and how far it is."""
    F = p.F if tri is None else p.F[tri]
    q, _ = closest(np.repeat(x[None], len(F), 0), p.V[F])
    d = np.linalg.norm(q - x, axis=1)
    return q[np.argmin(d)], float(d.min())


def _point(p: Play, at, r, size: float) -> dict:
    at = _three(at)
    q, d = on_skin(p, at)
    if d > NEAR * size:
        raise Unplaced(f"That is {d:.3g} m from the skin; a mark stands on it. The nearest place is {[float(f'{v:.3g}') for v in q]}", [q])
    r = r or USUAL * size
    return {"at": at if d < r / 2 else q, "r": r}        # one that would hardly reach the skin is put on it


def _spots(p: Play, given, size: float) -> list[dict]:
    if not isinstance(given, list) or not 1 <= len(given) <= LIMITS["spots"]:
        raise Unplaced(f"spots is a list of 1 to {LIMITS['spots']} of {{at: [x, y, z], r}}")
    out = []
    for s in given:
        if not isinstance(s, dict) or not _number(s.get("r")) or s["r"] <= 0:
            raise Unplaced("Every spot has at: [x, y, z] and r, a length over 0, in metres")
        out.append({"at": _three(s.get("at")), "r": s["r"]})
    far_ = min(on_skin(p, s["at"])[1] - s["r"] for s in out)
    if far_ > NEAR * size:
        raise Unplaced(f"None of these spots reaches the skin; the nearest ends {far_:.3g} m from it")
    return out


def _bone(p: Play, name, r, size: float) -> dict:
    """The skin nearest the middle of a bone, of the skin it holds, rather outside than inside."""
    J = joints(p)
    node = next((i for i, n in enumerate(p.names) if n and n == name), None)
    held = np.asarray(p.hold.sum(0)).ravel()
    names = sorted({n for n, h in zip(p.bank_names, held) if n and h > 1e-6})
    if node is None:
        raise Unplaced(f"There is no bone {name}", names)
    under = lambda i: [c for k in p.nodes[i].get("children", []) for c in [k, *under(k)]]
    if name in J:
        mine = np.asarray((p.mid @ p.hold)[:, [b for b, n in enumerate(p.bank_names) if n == name]].sum(1)).ravel()
    else:                   # it holds no skin itself: what it carries
        below = {p.names[c] for c in under(node)} & set(J)
        if not below:
            raise Unplaced(f"{name} holds no skin", names)
        mine = np.asarray((p.mid @ p.hold)[:, [b for b, n in enumerate(p.bank_names) if n in below]].sum(1)).ravel()
    held = np.where(mine >= max(0.5 * mine.max(), 1e-6))[0]
    if mine.max() <= 1e-6:
        raise Unplaced(f"{name} holds no skin", names)
    kids = [k for k in p.nodes[node].get("children", []) if p.names[k] in J and p.names[k] != name]
    if name in J and kids:              # the child that goes on the longest
        head, tail = J[name], J[p.names[max(kids, key=lambda k: len(under(k)))]]
        mid, long = (head + tail) / 2, float(np.linalg.norm(tail - head))
    else:
        w = mine[held] * p.area[held]
        mid = (w[:, None] * p.C[held]).sum(0) / max(w.sum(), 1e-30)
        long = float(np.linalg.norm(np.ptp(p.V[p.F[held].ravel()], 0)))
    lo, hi = p.span
    out = (mid - (lo + hi) / 2) * [1, 0, 0]
    out = out / np.linalg.norm(out) if np.linalg.norm(out) > 0.02 * size else np.zeros(3)
    n = p.N[held] / np.maximum(np.linalg.norm(p.N[held], axis=1, keepdims=True), 1e-30)
    q, _ = closest(np.repeat(mid[None], len(held), 0), p.V[p.F[held]])
    d = np.linalg.norm(q - mid, axis=1) * (1 - 0.4 * (n @ out))
    return {"at": q[np.argmin(d)], "r": r or float(np.clip(long / 2, LEAST * size, MOST * size))}


def _worst(it: Item, given: dict, clip) -> dict:
    kind, nth, side = given["worst"], given.get("nth", 1), given.get("side") or "now"
    if kind not in KIND:
        raise Unplaced(f"{kind} is not measured; there is {KINDS}", list(KIND))
    if not isinstance(nth, int) or isinstance(nth, bool) or nth < 1:
        raise Unplaced("nth counts from 1, the worst")
    if side not in ("before", "now"):
        raise Unplaced("side is before or now", ["before", "now"])
    doc = it.measured()
    if not doc:
        raise Unplaced("Nothing is measured of it yet")
    c = it.clip(clip)
    if not c:
        if doc.get("state") == "failed":
            raise Unplaced(f"It could not be measured. {doc.get('why') or ''}".strip())
        raise Unplaced(f"{clip or 'It'} is not measured" + (" yet" if doc.get("state") != "ready" else ""), [x["clip"] for x in doc["clips"] if x["clip"]])
    s = c.get(side)
    if not s:
        raise Unplaced("There is no before", ["now"])
    if kind not in s["kinds"]:
        raise Unplaced(s["missing"].get(kind) or s.get("why") or f"{kind.capitalize()} means nothing on it", list(s["kinds"]))
    worst = s["kinds"][kind]["worst"]
    if nth > len(worst):
        many = {0: "no place is bad enough to name", 1: "there is one worst place"}.get(len(worst), f"there are {len(worst)} worst places")
        raise Unplaced(f"{kind.capitalize()}, {side}: {many}", list(range(1, len(worst) + 1)))
    return worst[nth - 1]


def _changed(it: Item, given: dict, clip) -> dict:
    """The nth place where a map changed the most."""
    kind, nth = given["changed"], given.get("nth", 1)
    can = [k for k in KIND if k != "moved"]
    if kind not in can:
        raise Unplaced(f"{kind} has no change of its own; there is {', '.join(can)}", can)
    if not isinstance(nth, int) or isinstance(nth, bool) or nth < 1:
        raise Unplaced("nth counts from 1, the largest change")
    doc = it.measured()
    if not doc:
        raise Unplaced("Nothing is measured of it yet")
    if doc.get("moved_by") != "point":
        raise Unplaced("Places are compared only when before and now are one mesh, with the same triangles; name a worst place of each side", ["worst"])
    c = it.clip(clip)
    if not c:
        raise Unplaced(f"{clip or 'It'} is not measured" + (" yet" if doc.get("state") != "ready" else ""), [x["clip"] for x in doc["clips"] if x["clip"]])
    there = (c.get("changed") or {}).get(kind)
    if there is None:
        raise Unplaced(f"{kind.capitalize()} was not measured on both sides", list(c.get("changed") or {}))
    if nth > len(there):
        many = {0: "no place changed enough to name", 1: "one place changed"}.get(len(there), f"{len(there)} places changed")
        raise Unplaced(f"{kind.capitalize()}: {many}", list(range(1, len(there) + 1)))
    return there[nth - 1]


def within(p: Play, spots: list[dict]) -> np.ndarray:
    """The triangles whose middle is in a spot that reaches them, or the one nearest the first."""
    t = np.unique(np.concatenate([k[np.linalg.norm(p.C[k] - s["at"], axis=1) <= s["r"]] for s in spots for k in [p.reach(s["at"], s["r"])]]))
    if len(t):
        return t
    q, _ = closest(np.repeat(np.asarray(spots[0]["at"], float)[None], len(p.F), 0), p.V[p.F])
    return np.array([np.argmin(np.linalg.norm(q - spots[0]["at"], axis=1))])


def numbers(it: Item, spots, clip) -> dict:
    """{kind: {before, now}}: the value furthest from nothing in the spots over the clip, as `most` is of the whole skin: two walks need not
    be at the same step at one moment. As for the worst places, slivers count only where there is nothing else."""
    out = {}
    c = it.clip(clip)
    for side in ("before", "now"):
        s, p = (c or {}).get(side), it.play(side)
        h = it.values(s["heat"], p.triangles) if s and s.get("heat") and p else None
        if not h:
            continue
        t = within(p, spots)
        t = t if p.thin[t].all() else t[~p.thin[t]]
        for kind, plane in h[1].items():
            v = plane[-1, t]
            out.setdefault(kind, {"before": None, "now": None})[side] = v[np.argmax(far(kind, v))]
    return {k: out[k] for k in KIND if k in out}


# ---- a camera for it ----

def direction(az: float, el: float) -> np.ndarray:
    """From the model to the camera: 0, 0 is +z, 90 is +x (`dirVector` in the viewer)."""
    a, e = np.radians(az), np.radians(el)
    return np.array([np.cos(e) * np.sin(a), np.sin(e), np.cos(e) * np.cos(a)])


def view_of(p: Play, spots, clip, at: float) -> dict:
    """Where the paint is best seen from at that moment, from outside the skin, nothing in front of it, about a third of the tile high."""
    X = p.places(clip, [at * (p.seconds(clip) or 0.0)])[0]
    T = X[p.F]
    t = within(p, spots)
    t = t[np.argsort(-p.area[t], kind="stable")[:24]]
    n = np.cross(T[t, 1] - T[t, 0], T[t, 2] - T[t, 0])
    x, w = T[t].mean(1), np.linalg.norm(n, axis=1)
    n = n / np.maximum(w[:, None], 1e-30)
    mean = (n * w[:, None]).sum(0)
    if np.linalg.norm(mean) < 0.3 * w.sum():            # all the way round: from the side it is on
        mean = x.mean(0) - (X.min(0) + X.max(0)) / 2
    az0 = float(np.degrees(np.arctan2(mean[0], mean[2])))
    el0 = float(np.degrees(np.arctan2(mean[1], np.hypot(mean[0], mean[2]))))
    best, view = -np.inf, None
    for el in (np.clip(el0, -20, 60), 10.0, 35.0, -15.0):
        for turn in (0, 20, -20, 40, -40, 65, -65, 100, -100, 150, -150):
            d = direction(az0 + turn, el)
            face = np.maximum(n @ d, 0)
            seen = np.zeros(len(t), bool)
            on = face > 0.05
            if on.any():
                seen[on] = _open(x[on] + 1e-4 * p.size[0] * n[on], d, T)
            good = (w * face * seen).sum() / max(w.sum(), 1e-30) - 0.0008 * abs(turn) - 0.002 * abs(el - np.clip(el0, -20, 60))
            if good > best + 1e-9:
                best, view = good, (az0 + turn, float(el))
    mid = np.mean([s["at"] for s in spots], 0)
    reach = max(np.linalg.norm(np.subtract(s["at"], mid)) + s["r"] for s in spots)
    az = (view[0] + 180) % 360 - 180
    return {"az": round(az), "el": round(view[1]), "zoom": float(np.clip(whole(X[p.F.ravel()]) * 1.08 / (3 * 2 * reach), 1.2, 4))}


def whole(X: np.ndarray) -> float:
    """How large a square shows these places whole from any side."""
    lo, hi = X.min(0), X.max(0)
    return float(max(hi[1] - lo[1], 2 * np.linalg.norm((X - (lo + hi) / 2)[:, [0, 2]], axis=1).max(), 1e-9))


def _open(x: np.ndarray, d: np.ndarray, T: np.ndarray) -> np.ndarray:
    """Which points nothing of the triangles stands in front of, looked at from far along d."""
    e = np.eye(3)[np.argmin(np.abs(d))]
    u = np.cross(d, e)
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    q, P = np.stack([x @ u, x @ v], 1), np.stack([T @ u, T @ v], -1)
    lo, hi = P.min(1), P.max(1)
    a, b, c = P[:, 0], P[:, 1], P[:, 2]
    den = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    deep, h = T @ d, x @ d
    out = np.ones(len(x), bool)
    for i in range(len(x)):
        k = np.where((lo <= q[i]).all(1) & (hi >= q[i]).all(1) & (np.abs(den) > 1e-18))[0]
        r = q[i] - c[k]
        s = ((b[k, 1] - c[k, 1]) * r[:, 0] + (c[k, 0] - b[k, 0]) * r[:, 1]) / den[k]
        t = ((c[k, 1] - a[k, 1]) * r[:, 0] + (a[k, 0] - c[k, 0]) * r[:, 1]) / den[k]
        o = 1 - s - t
        hit = (s >= 0) & (t >= 0) & (o >= 0) & (s * deep[k, 0] + t * deep[k, 1] + o * deep[k, 2] > h[i])
        out[i] = not hit.any()
    return out
