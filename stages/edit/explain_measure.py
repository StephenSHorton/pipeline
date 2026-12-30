"""What explain.py measures of one skin or of two (docs/decisions.md D79): stretch, moved, twitch and folded of every triangle at
every moment, their curves, and the worst places, set apart from each other, in words. Lengths are % of the now's size.
"""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

import muscle_geom as G
from explain_play import FLAT, NotMeasured, Play
from explain_rules import CHANGE, KIND, LIMITS, change, far, with_worst
from muscle_contact import AT, Finder, closest

LEAST, MOST = 0.03, 0.2         # of the size: how far a spot of paint reaches
PLACE = 5e-4                    # of the size squared: less skin than this is no place to point at (a disc 1.3% of the size)
SEEN = 2.8e-3                   # as much skin as the smallest spot covers: a smaller place gives way to a larger one
BURIED = 2                      # of the places looked at on a triangle: one alone is a corner that pokes into a crease beside it
FOLDED = 6e8                    # triangles squared times poses: what is looked through for buried skin (about half a minute)
FEWEST = 12                     # poses: with fewer than this nothing is said of folds


def moments_of(seconds: list, triangles: int) -> int:
    """How many rows a clip's heat file has, for its two sides' lengths (None: that side stands) and the larger triangle count."""
    long = max((s for s in seconds if s is not None), default=None)
    if long is None:
        return 1
    return max(1, min(LIMITS["moments"], max(8, int(np.floor(60 * long + 0.5))), LIMITS["cells"] // triangles - 1))


def moment(row: int, moments: int) -> float:
    """A row's share of the clip with 4 decimals, rounded up: rounded down it would name the row before."""
    return float(max(0, np.ceil(1e4 * row / moments - 1e-6)) / 1e4)


def same_mesh(a: Play, b: Play) -> bool:
    """Whether a corner of one is the same corner on the other: corners, triangles and texture places are the same. With no texture to
    tell by, they must also stand nearly alike."""
    if len(a.UV) != len(b.UV) or a.corners.shape != b.corners.shape or (a.corners != b.corners).any():
        return False
    ua, ub = a.UV, b.UV
    if (np.isnan(ua) != np.isnan(ub)).any() or not np.allclose(ua, ub, atol=1e-4, equal_nan=True):
        return False
    if np.isfinite(ua).any():
        return True
    return np.linalg.norm(a.V[a.spot_of] - b.V[b.spot_of], axis=1).mean() < 0.05 * b.size[0]


# ---- values of every triangle at every moment ----

def stretch(p: Play, X: np.ndarray) -> np.ndarray:
    """(M, t) each triangle's largest or smallest stretch against rest, the one further from 1."""
    h = p.size[0]
    s = G.stretches(p.V / h, p.F, X / h)
    big, small = s[..., 0], s[..., 1]
    out = np.where(far("stretch", big) >= far("stretch", small), big, small)
    out[:, p.wide < FLAT] = np.nan
    return out


def twitch(p: Play, clip, moments: int, size: float) -> np.ndarray | None:
    """(M, t) the second difference of each middle over steps of 1/60 s; row k is the most from its moment to the next row's."""
    long = p.seconds(clip)
    n = int(np.floor(60 * long + 0.5))
    if n < 3:
        return None
    loop = p.loops(clip)
    out = np.zeros((moments, p.triangles))
    first = np.floor(np.arange(moments) * n / moments + 1e-6).astype(int)
    last = np.maximum(first + 1, np.ceil(np.arange(1, moments + 1) * n / moments - 1e-6).astype(int))
    step = max(16, 6_000_000 // p.triangles)         # samples at once
    for a in range(0, n, step):
        k = np.arange(a - 1, min(a + step, n) + 1)
        at = k % n if loop else np.clip(k, 0, n)
        x = p.middles(clip, at * long / n)
        d = np.linalg.norm(x[2:] + x[:-2] - 2 * x[1:-1], axis=2) * 100 / size
        if not loop and a == 0:
            d[0] = 0            # nothing comes before the first pose
        for row in range(moments):
            i, j = max(first[row], a) - a, min(last[row], a + len(d)) - a
            if i < j:
                np.maximum(out[row], d[i:j].max(0), out=out[row])
    return out


def moved(a: Play, Xa, b: Play, Xb, size: float, same: bool) -> tuple[np.ndarray, np.ndarray]:
    """(M, t) for each side: how far its triangles are from the other's surface at the same moment."""
    if same:
        d = np.linalg.norm(Xa[:, a.spot_of] - Xb[:, b.spot_of], axis=2)
        d = d[:, b.corners].mean(2) * 100 / size
        return d, d
    if len(Xa) > 1 and not np.ptp(Xa, 0).any() and not np.ptp(Xb, 0).any():     # both stand
        return tuple(np.repeat(x, len(Xa), 0) for x in moved(a, Xa[:1], b, Xb[:1], size, same))
    return _nearest(a, Xa, b, Xb) * 100 / size, _nearest(b, Xb, a, Xa) * 100 / size


def _nearest(a: Play, Xa, b: Play, Xb) -> np.ndarray:
    """(M, t of a) the way from a's corners and middles to the nearest place on b's surface, their mean."""
    # places spread over b's triangles, so that a large one is found from anywhere over it
    n = np.clip(np.ceil(4 * b.triangles * b.area / max(b.area.sum(), 1e-30)), 1, 64).astype(int)
    tri = np.repeat(np.arange(len(n)), n)
    i = np.arange(len(tri)) - np.repeat(np.cumsum(n) - n, n)
    u, v = (i + 0.5) / n[tri], (i * 0.6180339887498949 + 0.5) % 1
    r = np.sqrt(u)
    share = np.where((n[tri] == 1)[:, None], 1 / 3, np.stack([1 - r, r * (1 - v), r * v], 1))
    K = min(4, len(tri))

    def work(rows):
        out = []
        for k in range(rows.start, rows.stop):
            T = Xb[k][b.F]
            tree = cKDTree(np.einsum("ij,ijk->ik", share, T[tri]))
            q = np.r_[Xa[k], Xa[k][a.F].mean(1)]
            _, hit = tree.query(q, K)
            t = np.sort(tri[hit.reshape(len(q), K)], 1)
            who, col = np.where(np.c_[np.ones(len(q), bool), t[:, 1:] != t[:, :-1]])
            near, _ = closest(q[who], T[t[who, col]])
            d = np.full(len(q), np.inf)
            np.minimum.at(d, who, np.linalg.norm(near - q[who], axis=1))
            u = len(Xa[k])
            out.append((d[:u][a.F].sum(1) + d[u:]) / 4)
        return out
    return np.array([x for part in G.shared(work, len(Xa), 8) for x in part])


def folded(p: Play, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(M, t) how deep each triangle's deepest buried place is, and how much of the triangle is buried, beyond rest."""
    M, t = len(X), p.triangles
    poses = min(M, int(FOLDED // t ** 2))
    if poses < min(M, FEWEST):
        raise NotMeasured(f"It has {t:,} triangles; folds are looked for in up to {int((FOLDED / FEWEST) ** 0.5):,}")
    V, T, first = p.welded
    if not hasattr(p, "finder"):
        p.finder = Finder(V, T, np.ones(t, bool), 1.0)
    at = np.arange(M) if poses == M else np.floor(np.arange(poses) * M / poses).astype(int)
    f, tri, _, _, _, _, d = p.finder.find(X[at][:, first] / p.size[0])
    deep, much = np.zeros((poses, t)), np.zeros((poses, t))
    np.maximum.at(deep, (f, tri), d * 100 * p.size[0])
    np.add.at(much, (f, tri), 1 / len(AT))
    deep[much < (BURIED - 0.5) / len(AT)] = 0
    row = np.searchsorted(at, np.arange(M), "right") - 1        # between looks, the look before
    return deep[row], much[row]


# ---- what is said of them ----

def summary(kind: str, p: Play, x: np.ndarray, size: float, much=None) -> dict:
    """A MeasuredKind of (M, t) values. much: (M, t) the share of each triangle that is so, where that is not all of it."""
    ok = np.isfinite(x)
    f = np.where(ok, far(kind, np.where(ok, x, 1)), 0)
    a = p.area * ok[0]
    whole = max(a.sum(), 1e-30)
    share = 1 if much is None else much
    past = f >= far(kind, KIND[kind]["start"]) - 1e-9
    seen = np.where(p.thin, 0, f) if (~p.thin & ok.any(0)).any() else f
    curve = (f @ a) / whole if kind == "moved" else 100 * ((past * share) @ a) / whole
    k = int(np.argmax(curve))
    m = np.unravel_index(np.argmax(seen), f.shape)
    return {"curve": curve, "mean": curve.mean(), "peak": curve[k], "peak_at": moment(k, len(x)),
            "most": x[m] if ok[m] else (1.0 if KIND[kind]["signed"] else 0.0), "worst": worst(kind, p, x, f, past, size, much)}


def worst(kind: str, p: Play, x, f, past, size: float, much=None) -> list[dict]:
    """The worst places of a kind (see `places`), each with its value and moment."""
    out = places(p, f, past, size, far(kind, KIND[kind]["start"]), much)
    out = [{"value": x[k, seed], "at": moment(k, len(x)), **w} for k, seed, w in out]
    return sorted(out, key=lambda w: -far(kind, w["value"]))


def changed(kind: str, p: Play, before, now, size: float) -> list[dict]:
    """Where the kind changed the most on one mesh, better or worse, each triangle's worst over the clip against its worst before. `at` is the
    moment the worse of the two is at its worst."""
    b, n = with_worst(kind, before), with_worst(kind, now)
    x = change(kind, b[-1], n[-1])[None]
    out = []
    for sign in (1, -1):
        f = np.maximum(sign * x, 0)
        for _, seed, w in places(p, f, f >= CHANGE["start"], size, CHANGE["start"]):
            side = now if sign > 0 else before
            k = int(np.argmax(far(kind, np.nan_to_num(side[:, seed], nan=1.0 if KIND[kind]["signed"] else 0.0))))
            out.append((-f[0, seed], {"better": sign < 0, "before": b[-1, seed], "now": n[-1, seed], "at": moment(k, len(side)), **w}))
    return [w for _, w in sorted(out, key=lambda o: o[0])[:LIMITS["worst"]]]


def places(p: Play, f, past, size: float, level: float, much=None) -> list[tuple]:
    """The worst places: from the worst triangle at its worst moment, the skin that hangs together with it and is at least half as
    bad then is one place; then the worst triangle that is no part of a place, nor within one's reach. Of these the
    worst that are large enough to see."""
    most, when = f.max(0), f.argmax(0)
    t = np.arange(p.triangles)
    free = past.any(0) & ~p.thin
    out, rank, C, h = [], [], p.C, size
    for _ in range(400):
        if len(out) == 3 * LIMITS["worst"] or not free.any():
            break
        seed = int(np.argmax(np.where(free, most, -1)))
        k = when[seed]
        near = np.linalg.norm(C - C[seed], axis=1) < 1.5 * MOST * h
        here = p.patch((f[k] >= max(level, level + 0.35 * (f[k, seed] - level)) - 1e-9) & near, seed)
        a = p.area[here] * (1 if much is None else much[k, here])
        if a.sum() < PLACE * h * h:
            free[seed] = False
            continue
        # the middle of its skin that faces as the worst does: a patch that goes round a leg is marked where it is worst
        same = (p.N[here] @ p.N[seed]) > 0.2 * np.linalg.norm(p.N[here], axis=1) * np.linalg.norm(p.N[seed])
        w = np.maximum(a * f[k, here] * same, 1e-30 * (here == seed))
        mid = (w[:, None] * C[here]).sum(0) / w.sum()
        q, _ = closest(np.repeat(mid[None], same.sum(), 0), p.V[p.F[here[same]]])
        at = q[np.argmin(np.linalg.norm(q - mid, axis=1))]
        d = np.linalg.norm(C[here] - at, axis=1)
        o = np.argsort(d)
        r = d[o][np.searchsorted(np.cumsum(a[o]), 0.85 * a.sum()).clip(max=len(o) - 1)] + 0.5 * np.sqrt(np.median(p.area[here]))
        r = float(np.clip(max(r, 1.1 * np.linalg.norm(C[seed] - at)), LEAST * h, MOST * h))
        free[here] = False
        if any(np.linalg.norm(at - q["spot"]["at"]) < max(r, q["spot"]["r"]) for _, _, q in out):
            continue
        free &= np.linalg.norm(C - at, axis=1) > 1.15 * r
        spot = {"at": at, "r": r}
        bones, place = where(p, t[np.isin(t, here) & (np.linalg.norm(C - at, axis=1) <= r)] if len(here) else here, at)
        rank.append(f[k, seed] * min(1, a.sum() / (SEEN * h * h)) ** 0.5)
        out.append((k, seed, {"spot": spot, "bones": bones, "place": place}))
    return [out[i] for i in np.argsort(-np.array(rank), kind="stable")[:LIMITS["worst"]]]


# ---- where a place is, in words ----

LEG = {"front": {"shoulder": "shoulder", "upper": "front leg top", "lower": "lower front leg", "foot": "front foot", "toe": "front toes"},
       "back": {"thigh": "back leg top", "shin": "lower back leg", "foot": "back foot", "toe": "back toes"}}
LIMB = {"thigh": "leg top", "shin": "lower leg", "foot": "foot", "upper_arm": "upper arm", "forearm": "forearm", "hand": "hand", "ear": "ear"}
BODY = {"root": "body", "hips": "hips", "spine_1": "rear of the trunk", "spine_2": "middle of the trunk", "chest": "chest", "torso": "trunk", "neck_1": "neck base",
        "neck_2": "neck", "neck": "neck", "head": "head", "jaw": "jaw", "tail_1": "tail", "tail_2": "tail", "tail_3": "tail", "tail_4": "tail tip"}


def name_of(bone: str) -> tuple[str, str] | None:
    """(plain words, its side: l, r or nothing) for the names the edit tools give; None for any other."""
    if bone in BODY:
        return BODY[bone], ""
    base, _, s = bone.rpartition("_")
    if s not in ("l", "r") or not base:
        return None
    end, _, part = base.partition("_")
    words = LEG.get(end, {}).get(part) or LIMB.get(base)
    return (f"{'left' if s == 'l' else 'right'} {words}", s) if words else None


def ahead(p: Play) -> tuple[np.ndarray, np.ndarray]:
    """The model's own left, and the way it faces, both level: from where its left and right bones stand, else +x and +z."""
    if not hasattr(p, "_ahead"):
        J = joints(p)
        d = np.sum([J[n] - J[n[:-1] + "r"] for n in J if n.endswith("_l") and n[:-1] + "r" in J] or [[0, 0, 0]], 0) * [1, 0, 1]
        left = d / np.linalg.norm(d) if np.linalg.norm(d) > 1e-6 * p.size[0] else np.array([1.0, 0, 0])
        p._ahead = left, np.cross(left, [0, 1.0, 0])
    return p._ahead


def joints(p: Play) -> dict[str, np.ndarray]:
    """Where each bone that holds skin starts, at rest."""
    if not hasattr(p, "_joints"):
        M = p.worlds(None, [0.0])[0] @ np.linalg.inv(p.ibm)
        p._joints = {}
        for n, m in zip(p.bank_names, M):
            p._joints.setdefault(n, m[:3, 3])
    return p._joints


def where(p: Play, tri: np.ndarray, at: np.ndarray) -> tuple[list[str], str]:
    """(the bones that hold these triangles, the strongest first; the place in words)."""
    if not len(tri):
        tri = np.array([np.argmin(np.linalg.norm(p.C - at, axis=1))])
    a = np.maximum(p.area[tri], 1e-30)
    held = np.asarray((p.mid[tri] @ p.hold).T @ a).ravel() / a.sum()
    by: dict[str, float] = {}
    for n, s in zip(p.bank_names, held):
        if n:
            by[n] = by.get(n, 0) + s
    tops = sorted(by, key=lambda n: -by[n])
    bones = [n for n in tops[:4] if by[n] >= max(0.12, 0.25 * by[tops[0]])]
    if not p.skinned and len(by) < 2:
        return [], _part(p, at)
    if not bones:
        return [], _part(p, at)
    said = name_of(bones[0])
    if not said:
        return bones, bones[0]
    words, limb = said
    n = p.N[tri].sum(0)
    if np.linalg.norm(n) < 0.45 * np.linalg.norm(p.N[tri], axis=1).sum():
        return bones, words             # all the way round
    left, front = ahead(p)
    n = n / np.linalg.norm(n)
    side, up, fore = n @ left, n[1], n @ front
    k = int(np.argmax(np.abs([side, up, fore])))
    if k == 0:
        face = ("outer side" if (side > 0) == (limb == "l") else "inner side") if limb else ("left side" if side > 0 else "right side")
    elif k == 1:
        face = "top" if up > 0 else "under"
    else:
        face = "front" if fore > 0 else "back"
    return bones, f"{words}, {face}"


def _part(p: Play, at) -> str:
    """Where on a model with no bones: "top, front left"."""
    lo, hi = p.span
    s = (np.asarray(at) - lo) / np.maximum(hi - lo, 1e-12)
    flat = [w for v, low, high in ((s[2], "back", "front"), (s[0], "right", "left")) for w in ([low] if v < 1 / 3 else [high] if v > 2 / 3 else [])]
    tall = "bottom" if s[1] < 1 / 3 else "top" if s[1] > 2 / 3 else "middle"
    return f"{tall}, {' '.join(flat)}" if flat else tall
