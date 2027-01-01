"""The maker `anatomy` (docs/decisions.md D61): the inside of a four-legged animal as closed low-poly parts (muscle, tendon,
bone, or any other material the table names) under its own skin, moved by its own bones. `parts_of` is what inside.py calls;
`make` works on plain arrays.

How it fits any animal of a body plan. No part has a size of its own. A part is written (inside_table.py) as places round a
line of the body: a leg bone, the trunk, the neck, the head or the tail. From each place a ray goes out from that line to
the skin, and the part lies a share of that distance under the spot it hits. So a fat pig gets fat muscles, and the
silhouette of the inside is the skin's own.

How it moves. A corner just under the skin takes the weights of the very spot of skin above it, so it goes where that
spot goes. The deeper a corner lies, the more it follows the bone it is written on. Bones are stiff, but where
the skin of a leg leaves no room for that they bend with it as little as they can (`bones_that_give`). No bone is added, and
the skin is only read.

What still comes out in the given clips is moved in along its own ray, a little at a time. A part that would have to be
flattened for that is left out and named in `left_out`.

The same input gives the same output. No model, CPU only."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import nnls
from scipy.spatial import cKDTree

import body as BD
import clips as CL
import inside_look as paint
import inside_table as tables
import muscle_geom as G
import raster as RA
import walk as WK
from model import Refused
from muscle_contact import closest

LIMB = {"S": "front_shoulder", "H": "front_upper", "R": "front_lower", "C": "front_foot", "U": "front_toe",
        "F": "back_thigh", "T": "back_shin", "M": "back_foot", "V": "back_toe"}
LEG = {**dict.fromkeys("SHRCU", "front"), **dict.fromkeys("FTMV", "back")}
GAP, GAP_MIN, GAP_MAX = 0.09, 0.0045, 0.012   # skin over the parts: share of the way in, and its bounds, shares of the body's length
BEARABLE = 0.004                              # a part that no try gets nearer than this stays, and is named in `shows`
SHOWS = 0.0005                                # what comes out less than this does not count, shares of the body's length
REST, MOVING = 0.0015, 0.0006                 # least depth asked for at rest and in the clips, shares of the body's length
FLESH = 0.8                                   # a stiff barrel (the ribs) keeps at least this much of the depth it has at rest in every pose
CRUSHED = 0.35                                # a part that keeps less of its volume than this is left out
ROUNDS = 26
MOMENTS, WORK = 120, 240_000                  # the most moments of the clips the parts are fitted to; and of moments times triangles of skin
MOST = 4000                                   # triangles of skin; muscle.py's own limit
LOOKS = 135e6                                 # the most moments times places on the parts looked at, so that no clip makes it run on for ever
NEEDS = ("hips", "spine_1", "spine_2", "chest", "neck_1", "neck_2", "head", *(f"{n}_{s}" for n in LIMB.values() for s in "lr"))
ROUGH, FINE = 0.020, 0.009                    # how close together places on the parts are looked at, shares of the body's length


@dataclass
class Part:
    name: str
    region: str
    material: str
    P: np.ndarray        # (n, 3) corners at rest
    T: np.ndarray        # (t, 3) triangles, outside counter-clockwise
    UV: np.ndarray       # (t, 3, 2) places in the shared texture
    W: np.ndarray        # (n, 4) shares
    B: np.ndarray        # (n, 4) bones they belong to


@dataclass
class Inside:
    parts: list
    picture: np.ndarray           # (h, w, 3) uint8, to be drawn with nearest texels
    left_out: list                # [{name, why}]
    report: dict = field(default_factory=dict)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def volume(X, T):
    return np.einsum("...i,...i", X[..., T[:, 0], :], np.cross(X[..., T[:, 1], :], X[..., T[:, 2], :])).sum(-1) / 6


def move(P, W, heads, Pw, R):
    """(poses, n, 3): P moved by the bones as an engine does it."""
    X = np.zeros((len(Pw), len(P), 3))
    for j in np.where(W.max(0) > 0)[0]:
        k = np.where(W[:, j] > 0)[0]
        X[:, k] += W[k, j][None, :, None] * ((P[k] - heads[j]) @ np.swapaxes(R[:, j], 1, 2) + Pw[:, None, j])
    return X


def four(W):
    W = W.copy()
    np.put_along_axis(W, np.argsort(-W, 1, kind="stable")[:, 4:], 0, 1)
    W[W < 0.004] = 0
    return W / W.sum(1, keepdims=True)


# ------------------------------------------------------------------------------------------- lines and rays

class Body:
    """The skin, and the lines the parts are written on."""

    def __init__(self, V, T, W, names, heads, tails, parts):
        self.V, self.T, self.W, self.names, self.h, self.t = V, T, W, list(names), np.asarray(heads, float), np.asarray(tails, float)
        self.size = float(np.ptp(V[:, 2]))
        z = np.zeros(len(V), bool)
        self.part = {k: np.asarray(parts[k]) if k in parts else z for k in
                     ("tail", "front_l", "front_r", "back_l", "back_r", "ear_l", "ear_r", "head", "jaw")}
        n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
        self.n = unit(n)
        self.near = cKDTree(V[T].mean(1))
        self.spots = _places(V, T, .006 * self.size)
        ears = self.part["ear_l"] | self.part["ear_r"]
        legs = [self.part[k] for k in ("front_l", "front_r", "back_l", "back_r")]
        self.skins = {"B": self._keep(ears | self.part["tail"] | np.any(legs, 0)), "N": self._keep(ears | np.any(legs, 0)),
                      "K": self._keep(ears), "Q": self._keep(ears | np.any(legs, 0))}
        for leg in ("front_l", "front_r", "back_l", "back_r"):
            other = np.any([self.part[k] for k in ("front_l", "front_r", "back_l", "back_r") if k != leg], 0)
            self.skins[leg] = self._keep(ears | other | self.part["tail"])
        self.line = {}
        sh = np.mean([self.t[self.ix("front_shoulder_" + s)] for s in "lr"], 0)
        hip = np.mean([self.h[self.ix("back_thigh_" + s)] for s in "lr"], 0)
        spine = [self.ix(k) for k in ("hips", "spine_1", "spine_2", "chest")]
        mid = np.mean([self.h[self.ix("spine_1"), 0], self.h[self.ix("chest"), 0]])
        y = np.interp([hip[2], sh[2]], self.h[spine, 2], self.h[spine, 1])
        self.line["B"] = self._line("B", np.array([mid, y[0], hip[2]]), np.array([mid, y[1], sh[2]]), np.array([0., 1, 0]), -0.4, 1.2)
        self.line["B"]["bones"] = (spine, (self.h[spine[1:], 2] - hip[2]) / (sh[2] - hip[2]), 0.06)
        o = np.array([np.interp(0, self.line["B"]["ga"], self.line["B"]["O"][:, i]) for i in range(3)])
        end = self.hit(o[None], -unit(sh - hip)[None], "B")[0][0]
        self.rear = min(end, .3 * self.size) / (sh[2] - hip[2]) if np.isfinite(end) else .25   # hip joints to the rump's end
        a, b = self.h[self.ix("chest")], self.h[self.ix("head")]
        nk = [self.ix(k) for k in ("chest", "neck_1", "neck_2", "head")]
        self.line["N"] = self._line("N", a, b, np.array([0., 1, 0]), -0.6, 1.05, centre=False)
        at = [(self.h[j] - a) @ (b - a) / ((b - a) @ (b - a)) for j in nk[1:3]] + [0.97]
        self.line["N"]["bones"] = (nk, np.array(at), 0.06)
        j = self.ix("head")
        self.line["K"] = self._line("K", self.h[j], self.t[j], np.array([0., 1, 0]), -.5, 1, sound=.2)
        self.line["K"]["bones"] = ([j], np.zeros(0), 1)
        self.eye, self.eye_seen = tables.EYE, False
        self.looked = 0                           # moments times places looked at so far (LOOKS)
        self.by_bone = 0.                         # the muscles of a leg are laid round the middle of its skin (0), its bones (1), or between
        tail = [i for i, k in enumerate(self.names) if k.startswith("tail_")]
        if len(tail) >= 2 and self.part["tail"].sum() > 5:
            self.tail = np.r_[self.h[tail], self.t[tail[-1:]]]
            self.tail_bones = tail
            self.rump = np.array([np.interp(-.8 * self.rear, self.line["B"]["ga"], self.line["B"]["O"][:, k]) for k in range(3)])
            for i in range(1, len(self.tail) - 1):           # the line runs down the middle of the tail
                e = unit(self.tail[i + 1] - self.tail[i - 1])
                x = unit(np.array([1., 0, 0]) - e * e[0])
                y = np.cross(e, x)
                for _ in range(2):
                    for w in (x, y):
                        d = self.hit(np.tile(self.tail[i], (2, 1)), np.array([w, -w]), "Q")[0]
                        if np.isfinite(d).all():
                            self.tail[i] = self.tail[i] + w * (d[0] - d[1]) / 2

    def ix(self, n):
        return self.names.index(n)

    def find_eyes(self, shade):
        """Where the eyes are painted: a dark spot in lighter skin on both sides of the head, the same way along and round it.
        The table's head is written with its eyes at tables.EYE, and `place` slides its places so that they lie on these.
        shade: (triangles, shares) -> how light the skin is there, 0 to 1. With no such pair the table's own place stays."""
        L = self.line["K"]
        a, g = np.arange(-.05, .75, .02), np.arange(0, 121, 4.)
        lum = []
        for s in (1., -1.):
            O = np.repeat(np.stack([np.interp(a, L["ga"], L["O"][:, i]) for i in range(3)], 1), len(g), 0)
            D = np.tile(self._round(np.repeat([[L["up"], L["side"] * s]], len(g), 0), g), (len(a), 1))
            d, tri, b = self.hit(O, D, "K")
            lum.append(np.where(np.isfinite(d), shade(tri, np.clip(b, 0, 1)), np.nan).reshape(len(a), len(g)))
        da, dg = np.meshgrid(np.arange(-7, 8), np.arange(-7, 8), indexing="ij")
        far = np.hypot(da, dg)
        spot, ring = far <= 1.6, (far > 3.5) & (far <= 6.5)
        score = np.full((2, len(a), len(g)), -1.)
        for q in range(2):
            p = np.pad(lum[q], 7, constant_values=np.nan)
            for i in np.where((a > .08) & (a < .62))[0]:
                for j in np.where((g >= 24) & (g <= 92))[0]:
                    w = p[i:i + 15, j:j + 15]
                    if np.isfinite(w[spot]).mean() > .8 and np.isfinite(w[ring]).mean() > .55:
                        score[q, i, j] = np.nanmean(w[ring]) - np.nanmean(w[spot])
        best = (0., None)
        for i, j in zip(*np.where(score[0] > .10)):          # the two sides may be painted a little apart
            i0, j0 = max(i - 3, 0), max(j - 3, 0)
            o = score[1, i0:i + 4, j0:j + 4]
            v = min(score[0, i, j], o.max())
            if v > best[0]:
                k = np.unravel_index(o.argmax(), o.shape)
                best = (v, ((a[i] + a[i0 + k[0]]) / 2, (g[j] + g[j0 + k[1]]) / 2))
        if best[0] > .10:
            self.eye, self.eye_seen = (float(best[1][0]), float(best[1][1])), True

    def settle_bones(self, X, Pw, R):
        """Where the bones of the legs lie: not on the straight line between the joints, which can leave a thin or folding
        leg, but where a stiff bone stays deepest under the skin in every pose. X: the skin in each pose (the first at
        rest); Pw, R: the bones in each."""
        self.mid, self.give, self.bent, self.core = {}, {}, [], {}
        self.X, self.Pw, self.R = X, Pw, R
        at = np.linspace(0, 1, 6)
        self.skin = skin = [Skin(x, self.T, self.spots) for x in X]
        g = np.array([(i, k) for i in range(-6, 7) for k in range(-6, 7) if i * i + k * k <= 37]) / 6
        for end, chain in (("front", "SHRCU"), ("back", "FTMV")):
            for s in "lr":
                js = [self.ix(LIMB[f] + "_" + s) for f in chain]
                spots, who = [], []
                for n, j in enumerate(js):
                    e = self.t[j] - self.h[j]
                    x = unit(np.cross(e, [0, 0, 1.]) if abs(unit(e)[2]) < .9 else np.cross(e, [0, 1., 0]))
                    y = unit(np.cross(e, x))
                    wide = min(.45 * np.linalg.norm(e), .07 * self.size)
                    for i, a in enumerate(at if n == len(js) - 1 else at[:-1]):
                        spots.append(self.h[j] + a * e + wide * (g[:, :1] * x + g[:, 1:] * y))
                        who.append((n, i))
                P = np.concatenate(spots)
                m = len(g)
                deep = np.full(len(P), np.inf)
                for n, j in enumerate(js):               # a joint must suit both of the bones that meet in it
                    k = np.concatenate([np.arange(m) + m * q for q, (a, i) in enumerate(who) if a == n or (a == n + 1 and i == 0)])
                    for f in range(len(X)):
                        y = P[k] if f == 0 else (P[k] - self.h[j]) @ R[f - 1, j].T + Pw[f - 1, j]
                        d = np.full(len(k), .05 * self.size)
                        w, o, _ = skin[f].outside(y, .05 * self.size)
                        d[w] = -o
                        deep[k] = np.minimum(deep[k], d)
                deep = deep.reshape(-1, m)
                off = np.linalg.norm(g, axis=1)
                C = P.reshape(-1, m, 3)[np.arange(len(deep)), (np.minimum(deep, .035 * self.size) - .006 * self.size * off).argmax(1)]
                C[1:-1] = .25 * C[:-2] + .5 * C[1:-1] + .25 * C[2:]
                for n, j in enumerate(js):
                    self.mid[j] = C[5 * n:5 * n + 6].copy()
                    self.give[j] = np.zeros((6, len(self.names)))
                    self.give[j][:, j] = 1
                    self._ease(j, P.reshape(-1, m, 3)[5 * n:5 * n + 6], off)
                for a, b in zip(js, js[1:]):             # where one bone's end gave, the next bone's end goes with it
                    i, k = (self.give[a][5, a] < .999), (self.give[b][0, b] < .999)
                    if i or k:
                        frm, to = ((a, 5), (b, 0)) if i else ((b, 0), (a, 5))
                        self.mid[to[0]][to[1]], self.give[to[0]][to[1]] = self.mid[frm[0]][frm[1]], self.give[frm[0]][frm[1]]
                for f, j in zip(chain, js):
                    self.core[j] = self._middle(j, end + "_" + s) if f in "RCUTMV" else self.mid[j]

    def _middle(self, j, leg):
        """The middle of the skin round a lower leg, which its muscles are laid round. The bones may lie well to one side of it,
        and muscles measured from there would be thick on one side and thin on the other."""
        C = self.mid[j].copy()
        e = unit(self.t[j] - self.h[j])
        x = unit(np.cross(e, [1., .3, .1]))
        g = np.arange(12) * np.pi / 6
        D = np.cos(g)[:, None] * x + np.sin(g)[:, None] * np.cross(e, x)
        for _ in range(4):
            d = self.hit(np.repeat(C, 12, 0), np.tile(D, (len(C), 1)), leg)[0].reshape(-1, 12)
            pair = np.isfinite(d) & np.isfinite(np.roll(d, 6, 1))
            d = np.where(pair, d, 0)
            low = np.nanmedian(np.where(pair, d, np.nan), 1, keepdims=True) if pair.any(1).all() else self.size * .1
            C = C + .5 * (np.minimum(d, 2 * low) @ D) / 6
        C[1:-1] = .25 * C[:-2] + .5 * C[1:-1] + .25 * C[2:]
        return C

    def _ease(self, j, P, off):
        """Where no stiff piece stays under the skin of a leg (skin that slides far over the bone), the line gives: it goes
        with the skin round it as little as is needed, and `bent` says how far that takes it from the stiff bone."""
        need = .005 * self.size

        def under(P, W, most):
            """As deep, but looked for further off: from close by, a place well out of the skin and to one side of it passes for a deep one."""
            return np.minimum(self.deep(P, W, .03 * self.size), most)

        W = self.give[j]
        low = under(self.mid[j], W, need)
        ring = np.arange(8) * np.pi / 4
        e = unit(self.t[j] - self.h[j])
        x = unit(np.cross(e, [1., .3, .1]))
        y = np.cross(e, x)
        D = np.cos(ring)[:, None] * x + np.sin(ring)[:, None] * y
        leg = LEG[next(k for k, v in LIMB.items() if self.names[j].startswith(v))] + self.names[j][-2:]
        stiff = W.copy()
        for i in np.where(low < need)[0]:
            p = P[i]
            d, tri, b = self.hit(np.repeat(p, 8, 0), np.tile(D, (len(p), 1)), leg)
            w = np.einsum("nc,ncj->nj", np.clip(b, 0, 1), self.W[self.T[tri]]) / np.maximum(d, 1e-9)[:, None]
            w = w.reshape(len(p), 8, -1).sum(1)
            ok = w.sum(1) > 0
            w = four(np.where(ok[:, None], w, stiff[i]))
            away = move(p, np.broadcast_to(stiff[i], w.shape), self.h, self.Pw, self.R)
            best = low[i] - .001 * self.size
            for q in (.25, .5, .75, 1.):
                u = (1 - q) * stiff[i] + q * w
                d = under(p, u, need * 1.4) - .003 * self.size * off
                d -= .1 * np.linalg.norm(move(p, u, self.h, self.Pw, self.R) - away, axis=2).max(0)          # and near where a stiff one goes
                k = d.argmax()
                if d[k] > best + .0005 * self.size:
                    best, self.mid[j][i], W[i] = d[k], p[k], u[k]
                if best >= need * .8:
                    break
        m = self.mid[j]
        far = np.linalg.norm(move(m, W, self.h, self.Pw, self.R) - move(m, stiff, self.h, self.Pw, self.R), axis=2).max(0)
        if far.max() > .001 * self.size:
            self.bent.append((self.names[j], round(float(far.max() / self.size * 1000), 1)))

    def tail_out(self):
        """how far the line of the tail comes out of the skin at rest"""
        a = np.linspace(.1, len(self.tail) - 1.4, 24)
        i = a.astype(int)
        p = self.tail[i] + (a - i)[:, None] * (self.tail[i + 1] - self.tail[i])
        p = np.concatenate([p, self.rump + np.linspace(0, .95, 12)[:, None] * (self.tail[0] - self.rump)])         # and joins the body
        return max(self.skin[0].outside(p, 1e-6)[1].max(initial=0), 0)

    def deep(self, P, W, enough):
        """how far under the skin each place stays in the pose it comes nearest to it, moved with weights W (at most `enough`)"""
        def one(sl):
            low = np.full(len(P), enough)
            for f in range(sl.start, sl.stop):
                y = P if f == 0 else move(P, W, self.h, self.Pw[f - 1:f], self.R[f - 1:f])[0]
                w, o, _ = self.skin[f].outside(y, enough)
                low[w] = np.minimum(low[w], -o)
            return low
        return np.min(G.shared(one, len(self.X), 8), 0)

    def fit_in(self, C, off, W, group, need=0., steps=(1., .9, .8, .7, .6, .5, .42, .35, .28, .2)):
        """the largest share of each offset from its middle C that stays under the skin when moved stiffly with W; one share a group.
        need: how deep under it at least, one number or one a place"""
        share = np.ones(group.max() + 1)
        todo = np.arange(len(C))
        need = np.maximum(np.broadcast_to(need, (len(C),)), 2 * MOVING * self.size)
        for step in steps:
            share[group[todo]] = step
            d = self.deep(C[todo] + off[todo] * step, W[todo], 1.25 * need.max())
            bad = np.unique(group[todo[d < need[todo]]])
            todo = todo[np.isin(group[todo], bad)]
            if not len(todo):
                break
        return share[group]

    def follow(self, P, W, tri, b, q, Wb, on):
        """weights (at most four a corner) and places that make each corner go where the skin over it goes. A skin of few
        triangles moves as flat pieces between its corners, which the weights in the middle of a piece do not say, so they
        are fitted: least squares over the poses to the moved skin less the corner's depth."""
        F = len(self.Pw)
        V3 = self.V[self.T]
        foot = np.einsum("nc,nci->ni", b, V3[tri])
        S = np.einsum("nc,fnci->fni", b, self.X[1:][:, self.T[tri]])
        rot = np.einsum("nj,fjab->fnab", W, self.R)
        U, _, Vt = np.linalg.svd(rot)
        rot = U @ Vt
        goal = S + np.einsum("fnab,nb->fna", rot, P - foot)
        goal = (1 - q)[None, :, None] * goal + q[None, :, None] * move(P, Wb, self.h, self.Pw, self.R)
        out = four((1 - q)[:, None] * W + q[:, None] * Wb)
        P = P.copy()
        reach = np.maximum(self.W[self.T[tri]].max(1), Wb)
        t = self.Pw - np.einsum("fjab,jb->fja", self.R, self.h)
        for i in np.where(on)[0]:
            c = np.argsort(-reach[i], kind="stable")[:7]
            c = c[reach[i, c] > .02]
            for _ in range(2):
                M = np.einsum("fjab,b->fja", self.R[:, c], P[i]) + t[:, c]
                y = goal[:, i]
                o = y.mean(0)
                k = np.arange(len(c))
                while True:
                    A = np.r_[(M[:, k] - o).transpose(0, 2, 1).reshape(-1, len(k)), np.full((1, len(k)), 5.)]
                    w = nnls(A, np.r_[(y - o).ravel(), 5.])[0]
                    if (w > .004).sum() <= 4:
                        break
                    k = k[np.argsort(-w, kind="stable")[:max(4, (w > .004).sum() - 1)]]
                w = np.where(w > .004, w, 0)
                w = w / w.sum()
                Rw = np.einsum("j,fjab->fab", w, self.R[:, c[k]])
                tw = np.einsum("j,fja->fa", w, t[:, c[k]])
                hold = .5 * F
                P[i] = np.linalg.solve(np.einsum("fba,fbc->ac", Rw, Rw) + hold * np.eye(3), np.einsum("fba,fb->a", Rw, y - tw) + hold * P[i])
            out[i] = 0
            out[i, c[k]] = w
        return P, out

    def _keep(self, off, most=2):
        """triangles with fewer than `most` of their corners in `off`"""
        k = np.where(off[self.T].sum(1) < most)[0]
        A = self.V[self.T[k, 0]]
        return k, A, self.V[self.T[k, 1]] - A, self.V[self.T[k, 2]] - A

    def hit(self, O, D, skin, last=None):
        """first place each ray leaves the skin: (distance or inf, triangle, shares of its corners). last: a reach; the last
        place it leaves the skin within that instead, and also how thick the body is there (a jaw under an open mouth)."""
        k, A, E1, E2 = self.skins[skin]
        if not len(k):
            return np.full(len(O), np.inf), np.zeros(len(O), int), np.zeros((len(O), 3))
        h = np.cross(D[:, None], E2[None])
        de = (E1[None] * h).sum(-1)
        de = np.where(np.abs(de) < 1e-14, 1e-14, de)
        q = O[:, None] - A[None]
        u = (q * h).sum(-1) / de
        c = np.cross(q, E1[None])
        w = (c * D[:, None]).sum(-1) / de
        t = (c * E2[None]).sum(-1) / de
        on = (u >= -1e-6) & (w >= -1e-6) & (u + w <= 1 + 1e-6) & (t > 1e-6)
        out = D @ self.n[k].T > 0
        r = np.arange(len(O))
        if last is None:
            t = np.where(on & out, t, np.inf)
            i = t.argmin(1)
        else:
            go, into = np.where(on & out & (t <= last), t, -np.inf), np.where(on & ~out, t, -np.inf)
            i = go.argmax(1)
            end = go[r, i]
            thick = end - np.maximum(np.where(into < end[:, None], into, -np.inf).max(1), 0)
            t = np.where(np.isfinite(go), go, np.inf)
        b = np.stack([1 - u[r, i] - w[r, i], u[r, i], w[r, i]], 1)
        return (t[r, i], k[i], b) if last is None else (t[r, i], k[i], b, thick)

    def _line(self, skin, a, b, up, lo, hi, centre=True, sound=-9.):
        """a straight line through the trunk, neck or head, put in the middle of the skin round it, and how far the skin
        is at each place and angle with the holes (where a leg or an ear stands) filled from beside them. Before `sound` the
        middle is not looked for (the throat hangs under the back of a head): it runs on as it is there."""
        t = unit(b - a)
        side = unit(np.cross(up, t))
        up = np.cross(t, side)
        ga, gd = np.linspace(lo, hi, 25), np.arange(0, 360, 15.)
        O = a + ga[:, None] * (b - a)
        if centre:
            r = [self.hit(O, np.tile(s * up, (len(O), 1)), skin)[0] for s in (1, -1)]
            r = [np.where(np.isfinite(x), x, np.nan) for x in r]
            m = (r[0] - r[1]) / 2
            ok = np.isfinite(m) & (ga >= sound)
            m = np.interp(ga, ga[ok], m[ok]) if ok.any() else 0 * ga
            m = np.clip(m, *np.percentile(m[ga >= sound], [15, 85]))
            m = np.convolve(np.pad(m, 3, "edge"), np.ones(7) / 7, "valid")
            O = O + m[:, None] * up
        D = self._round(np.repeat([[up, side]], len(gd), 0).reshape(-1, 2, 3), gd)
        r = self.hit(np.repeat(O, len(gd), 0), np.tile(D, (len(O), 1)), skin)[0].reshape(len(O), len(gd))
        far = 1.6 * np.median(r[np.isfinite(r)]) if np.isfinite(r).any() else self.size * .1
        r[~(r < far)] = np.nan
        for _ in range(60):
            gap = np.isnan(r)
            if not gap.any():
                break
            p = np.pad(r, ((1, 1), (0, 0)), constant_values=np.nan)
            nb = np.stack([p[:-2], p[2:], np.roll(r, 1, 1), np.roll(r, -1, 1)])
            n = np.isfinite(nb).sum(0)
            r = np.where(gap & (n > 0), np.nansum(nb, 0) / np.maximum(n, 1), r)
        return dict(ga=ga, O=O, up=up, side=side, r=r, far=far)

    @staticmethod
    def _round(ax, deg):
        c, s = np.cos(np.radians(deg))[:, None], np.sin(np.radians(deg))[:, None]
        return ax[:, 0] * c + ax[:, 1] * s

    def _chain(self, a, bones, at, soft):
        w = np.zeros(len(self.names))
        lo = 1.
        for j, b in enumerate(bones):
            up = 1 / (1 + np.exp(-np.clip((a - at[j]) / soft, -50, 50))) if j < len(at) else 0.
            w[b] += max(lo - up, 0)
            lo = min(lo, up)
        return w / w.sum()

    def place(self, f, a, deg, side, bone=False):
        """a place on line f: (start of the ray, its direction, the bones' shares, the skin it looks for, how far at most).
        bone: from where the leg's bones lie, not from the middle of its flesh. a: along the line. deg: round it, from the top (trunk, neck, head, tail) or the front (legs), 90 outward."""
        out = 1. if side == "l" else -1.
        if f in "BNK":
            L = self.line[f]
            if f == "B" and a < 0:
                a *= self.rear
            if f == "K":                                          # the table's head, slid so that its eyes are this one's
                deg = float(np.interp(abs((deg + 180) % 360 - 180), (0, tables.EYE[1], 180), (0, self.eye[1], 180)) * np.sign((deg + 180) % 360 - 180))
                a = float(np.interp(a, (-.5, 0, tables.EYE[0], 1), (-.5, 0, self.eye[0], 1)))
            O = np.array([np.interp(a, L["ga"], L["O"][:, i]) for i in range(3)])
            D = self._round(np.array([[L["up"], L["side"] * out]]), np.array([deg]))[0]
            d = (deg * out) % 360
            i, j = np.clip(np.interp(a, L["ga"], np.arange(25)), 0, 23.999), d / 15
            i0, j0 = int(i), int(j)
            r = L["r"]
            R = sum(r[i0 + p, (j0 + q) % 24] * (abs(1 - p - (i - i0))) * abs(1 - q - (j - j0)) for p in (0, 1) for q in (0, 1))
            return O, D, self._chain(a, *L["bones"]), f, R
        if f == "Q":
            p = self.tail
            if a < 0:                                             # before its first bone: on into the rump, with the hips
                O, D, w, *_ = self.place("Q", 0, deg, side)
                w = np.zeros(len(self.names))
                u = min(1., -a / .4)
                w[self.tail_bones[0]], w[self.ix("hips")] = 1 - u, u
                return O - a * (self.rump - O), D, w, "Q", np.inf
            i = int(np.clip(a, 0, len(p) - 1.001))
            O = p[i] + (a - i) * (p[i + 1] - p[i])
            t = unit(p[min(i + 1, len(p) - 1)] - p[max(i - (a - i < .3), 0)])
            s = np.array([1., 0, 0])
            w = np.zeros(len(self.names))
            u = a - i
            w[self.tail_bones[i]] = 1
            if u < .5 and i:
                w[self.tail_bones[i - 1]], w[self.tail_bones[i]] = .5 - u, .5 + u
            return O, self._round(np.array([[np.cross(t, s) * -np.sign(np.cross(t, s)[1] + 1e-9) * -1, s * out]]), np.array([deg]))[0], w, "Q", np.inf
        leg = LEG[f] + "_" + side
        j = self.ix(LIMB[f] + "_" + side)
        o, e = self.h[j], self.t[j] - self.h[j]
        t = unit(e)
        x = np.array([out, 0, 0])
        x = unit(x - t * (x @ t))
        fr = np.cross(x, t)
        fr = fr if fr[2] > 0 or (abs(fr[2]) < .3 and fr[1] > 0) else -fr
        c = self.mid[j] if bone else self.core[j] + self.by_bone * (self.mid[j] - self.core[j])
        i = int(np.clip(a * 5, 0, 4))
        u = float(np.clip(a * 5 - i, 0, 1))
        w = (1 - u) * self.give[j][i] + u * self.give[j][i + 1]
        O = c[i] + (a * 5 - i) * (c[i + 1] - c[i])
        r90 = self.hit(O[None], x[None], leg)[0][0]
        most = (2.0 if f in "SHF" else 1.7) * (r90 if np.isfinite(r90) else np.linalg.norm(e) * .3)
        return O, self._round(np.array([[fr, x]]), np.array([deg]))[0], w, leg, most

    def reach(self, O, D, skin, most):
        """(distance to the skin, that spot's weights, is it skin, its triangle, its shares): where no skin is within `most`,
        that far and no skin"""
        r = np.full(len(O), np.inf)
        tri, b = np.zeros(len(O), int), np.zeros((len(O), 3))
        for s in sorted(set(skin)):
            k = np.where(np.array(skin) == s)[0]
            r[k], tri[k], b[k] = self.hit(O[k], D[k], s)
        lim = np.where(np.isfinite(most), most, .06 * self.size)
        trunk = np.isin(skin, ["B", "N", "K"])
        ok = r <= lim * np.where(trunk, 1.35, 1)
        R = np.where(ok, r, lim)
        W = np.einsum("nc,ncj->nj", np.clip(b, 0, 1), self.W[self.T[tri]])
        for i in np.where(~ok & trunk)[0]:           # over a leg or an ear: the skin nearest to there
            p = O[i] + D[i] * R[i]
            k = self.near.query(p, 8)[1]
            q, c = closest(np.tile(p, (8, 1)), self.V[self.T[k]])
            n = np.linalg.norm(q - p, axis=1).argmin()
            tri[i], b[i] = k[n], c[n]
            W[i] = c[n] @ self.W[self.T[k[n]]]
        s = W.sum(1, keepdims=True)
        return R, np.where(s > 0, W / np.maximum(s, 1e-12), 0), ok | trunk, tri, np.clip(b, 0, 1)


# ------------------------------------------------------------------------------------------------ shapes

class Shape:
    """One part while it is being fitted: corners, each with the way it may be moved in."""

    def __init__(self, row, side):
        self.row, self.side, self.slim = row, side, False
        self.name = row["name"] + (f"_{side}" if row["side"] else "")
        end, _, half = row["region"].partition("_")                  # a limb's: front_l_upper
        self.region = f"{end}_{side}_{half}" if half else end


def _grid(n, k):
    T = []
    for i in range(n - 1):
        for j in range(k):
            a, b, c, d = i * k + j, i * k + (j + 1) % k, (i + 1) * k + j, (i + 1) * k + (j + 1) % k
            T += [(a, b, d), (a, d, c)]
    for j in range(1, k - 1):
        T += [(0, j + 1, j), ((n - 1) * k, (n - 1) * k + j, (n - 1) * k + j + 1)]
    return np.array(T)


def _finish(s, P, W, way, room, u, v, n, k, outer=None):
    s.P0, s.W, s.way, s.room, s.n, s.k = P, W, way, room, n, k
    s.T = _grid(n, k)
    outer = np.ones(n * k, bool) if outer is None else outer
    for i in range(n - 1):                   # each four-sided piece is cut along its shorter diagonal
        for j in range(k):
            a, b, c, d = i * k + j, i * k + (j + 1) % k, (i + 1) * k + j, (i + 1) * k + (j + 1) % k
            if np.linalg.norm(P[b] - P[c]) < np.linalg.norm(P[a] - P[d]):
                s.T[2 * (i * k + j):2 * (i * k + j) + 2] = [(a, b, c), (b, d, c)]
    j = s.T % k
    uu = np.asarray(u, float)[j]
    wrap = (j == k - 1).any(1) & (j == 0).any(1)
    wrap[2 * (n - 1) * k:] = False
    uu[wrap[:, None] & (j == 0)] = 1.
    s.UV = np.stack([uu, np.asarray(v, float)[s.T // k]], -1)
    nrm = np.cross(P[s.T[:, 1]] - P[s.T[:, 0]], P[s.T[:, 2]] - P[s.T[:, 0]])
    if -(nrm * way[s.T].mean(1))[outer[s.T].all(1)].sum() < 0:        # the outer face looks out
        s.T, s.UV = s.T[:, ::-1], s.UV[:, ::-1]
    s.over, s.slack = np.arange(len(P)), np.zeros(len(P))
    s.vol0 = float(volume(P, s.T))
    return s


def strap(B, row, side, calm=0.):
    """a muscle or tendon under the skin: rings from end to end, each a row of places side by side; its outer face domes up
    to just under the skin along the middle and dips at both edges, so a furrow shows between neighbours"""
    s = Shape(row, side)
    m = row["cols"]
    O, D, Wb, skin, most, dep, th = [], [], [], [], [], [], []
    for i, (e0, e1, t, d) in enumerate(row["at"]):
        if i in (0, len(row["at"]) - 1) and e0[0] == e1[0] and row["dive"]:      # both ends narrow, too
            e0, e1 = [(e[0], *(np.array(e[1:]) * .86 + np.array(o[1:]) * .14)) for e, o in ((e0, e1), (e1, e0))]
        a, b = B.place(*e0, side), B.place(*e1, side)
        for u in np.linspace(0, 1, m):
            if e0[0] == e1[0]:
                p = B.place(e0[0], e0[1] + (e1[1] - e0[1]) * u, e0[2] + (e1[2] - e0[2]) * u, side)
            else:
                p = (a[0] * (1 - u) + b[0] * u, unit(a[1] * (1 - u) + b[1] * u), a[2] * (1 - u) + b[2] * u,
                     a[3] if u < .5 else b[3], a[4] * (1 - u) + b[4] * u)
            for l, x in zip((O, D, Wb, skin, most), p):
                l.append(x)
        dep.append(d), th.append(t)
    n = len(dep)
    O, D, Wb, most = np.array(O), np.array(D), np.array(Wb), np.array(most)
    R, Ws, on, tri, b = B.reach(O, D, skin, most)
    solid = R
    if row["last"]:                          # what hangs under a mouth that may be open: from the outside, no thicker than it is
        d, tj, bj, thick = B.hit(O, D, skin[0], .7 * np.linalg.norm(B.t[B.ix("head")] - B.h[B.ix("head")]))
        k = np.isfinite(d) & (np.arange(len(O)) >= m)          # behind the corner of the mouth is the throat: the first ring stays
        R, tri, b, solid = np.where(k, d, R), np.where(k, tj, tri), np.where(k[:, None], np.clip(bj, 0, 1), b), np.where(k, thick, R)
    if not on.all():                         # no skin that way: as far as a stiff corner may go
        k = np.where(~on)[0]
        R[k] *= B.fit_in(O[k], D[k] * R[k, None], Wb[k], np.arange(len(k)))
    dep, th = np.array(dep, float), np.array(th, float)
    for i in (0, -1):                        # both ends go down and thin out
        dep[i] += row["dive"]
        th[i] *= .6 if row["dive"] else 1
    dep, th = np.repeat(dep, m), np.repeat(th, m)
    u = np.tile(np.linspace(-1, 1, m), n)
    gap = np.clip(GAP * R, GAP_MIN * B.size, GAP_MAX * B.size)
    dome = row["dome"] * th * np.abs(u) ** 1.6
    top = np.minimum(gap + (dep + dome) * R, .80 * R)
    low = np.minimum(gap + (dep + th) * R, .88 * R)
    low = np.minimum(low, np.maximum(.9 * solid, gap))
    top = np.minimum(top, .5 * solid)
    low = np.maximum(low, top + .02 * R)
    edge = np.abs(u) > .99
    idx = np.arange(n * m).reshape(n, m)
    inn = np.round(np.linspace(0, m - 1, max(1, m - 3) + 2)[1:-1]).astype(int)[::-1]   # its inner face has fewer corners
    ring = np.concatenate([idx, idx[:, inn]], 1)
    k = ring.shape[1]
    deep = np.tile(np.r_[np.zeros(m, bool), np.ones(len(inn), bool)], n)
    i = ring.ravel()
    depth = np.where(deep, low[i], np.where(edge[i], np.minimum(top[i], low[i]), top[i]))
    P = O[i] + D[i] * (R[i] - depth)[:, None]
    q = np.clip((depth - gap[i]) / np.maximum(R[i], 1e-9), 0, 1) * .4
    q = np.where(on[i], q + calm * (1 - q), 1.)
    if not row["bind"]:
        P, W = B.follow(P, Ws[i], tri[i], b[i], q, Wb[i], on[i])
    else:
        W = np.zeros_like(Wb[i])
        W[:, B.ix(row["bind"].replace("side:", "") + (f"_{side}" if row["bind"].startswith("side:") else ""))] = 1
    c = P.reshape(n, k, 3).mean(1)
    v = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    v = row["ends"][0] + (row["ends"][1] - row["ends"][0]) * v / v[-1]
    uu = np.r_[np.linspace(0, .8, m), np.linspace(.8, 1, len(inn) + 2)[1:-1]]
    s = _finish(s, P, four(W), -D[i], np.maximum(.9 * R[i] - depth, .03 * B.size), uu, v, n, k, ~deep)
    # an inner corner gives way when the outer one over it is moved in, so the part gets thinner but never inside out
    s.over = np.where(deep, (np.arange(n)[:, None] * k + np.r_[np.zeros(m, int), inn]).ravel(), np.arange(n * k))
    s.slack = np.where(deep, .55 * (low[i] - top[i]), 0)
    return s


def shell(B, row, side, calm=0.):
    """a closed barrel round a line (ribs, belly, deep muscle, tail, skull): every corner a share of the way to the skin"""
    s = Shape(row, side)
    f, degs = row["line"], row["degs"]
    k, n = len(degs), len(row["at"])
    O, D, Wb, skin, most = zip(*[B.place(f, a, d, side) for a, _ in row["at"] for d in degs])
    O, D, Wb, most = np.array(O), np.array(D), np.array(Wb), np.array(most)
    R, Ws, on, tri, b = B.reach(O, D, list(skin), most)
    share = np.concatenate([np.broadcast_to(x, k) for _, x in row["at"]])
    r = np.minimum(R * share, R - np.minimum(GAP_MIN * B.size, .4 * R))
    g = np.pad(r.reshape(n, k), ((1, 1), (0, 0)), "edge")          # a ray that slips into a brow or an ear makes no spike
    g = np.median([g[:-2], g[2:], np.roll(g, 1, 1)[1:-1], np.roll(g, -1, 1)[1:-1]], 0)
    r = np.minimum(r, 1.12 * g.ravel())
    if row["bind"]:
        W = Wb
        if row["bind"] != "line":
            W = np.zeros_like(Wb)
            W[:, B.ix(row["bind"].replace("side:", "") + (f"_{side}" if row["bind"].startswith("side:") else ""))] = 1
        lie = np.arange(len(O))
        if row["bind"] == "line":                # ribs: the flesh over them goes with the skin, they do not, and must stay under it
            r = r * B.fit_in(O, D * r[:, None], W, lie, FLESH * (R - r), np.arange(1, .5, -.03))
        else:
            r = r * B.fit_in(O, D * r[:, None], W, lie)
        P = O + D * r[:, None]
    else:
        far = np.where(~on)[0]
        if len(far):
            r[far] *= B.fit_in(O[far], D[far] * r[far, None], Wb[far], np.arange(len(far)))
        P, W = B.follow(O + D * r[:, None], Ws, tri, b, np.where(on, calm + (1 - calm) * .5 * (1 - share), 1.), Wb, on)
    c = O[::k]
    v = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    v = row["ends"][0] + (row["ends"][1] - row["ends"][0]) * v / v[-1]
    u, v = row.get("uv") or (np.arange(k) / k, v)
    return _finish(s, P, four(W), -D, .6 * r, u, v, n, k)


def rod(B, row, side, calm=0.):
    """a stiff piece (bone, strut): rings round a path, as thick as a share of the least way to the skin there"""
    s = Shape(row, side)
    C, r, Wb = [], [], []
    for (f, a, deg, out, thick) in row["at"]:
        o, d, w, skin, most = B.place(f, a, deg, side, not out)
        c = o + d * out * B.reach(o[None], d[None], [skin], np.array([most]))[0][0] if out else o
        rays = [B.place(f, a, x, side, not out) for x in range(0, 360, 45)]
        R = B.reach(np.tile(c, (8, 1)), np.array([x[1] for x in rays]), [x[3] for x in rays], np.array([x[4] for x in rays]))[0]
        C.append(c), r.append(np.broadcast_to(thick, 2) * R.min()), Wb.append(w)
    C, r, Wb = np.array(C), np.array(r), np.array(Wb)
    n, k = len(C), row["cols"]
    t = unit(np.gradient(C, axis=0))
    x = np.array([1., 0, 0])
    x = unit(x - t * (t @ x)[:, None])
    y = np.cross(t, x)
    an = np.radians(np.arange(k) * 360 / k + (45 if k == 4 else 0))
    off = (x[:, None] * np.cos(an)[None, :, None] * r[:, None, :1] + y[:, None] * np.sin(an)[None, :, None] * r[:, None, 1:])
    if row["bind"] and row["bind"] != "line":
        Wb = np.zeros_like(Wb)
        Wb[:, B.ix(row["bind"].replace("side:", "") + (f"_{side}" if row["bind"].startswith("side:") else ""))] = 1
    off = off.reshape(-1, 3)
    mid = np.repeat(C, k, 0)
    off = off * B.fit_in(mid, off, np.repeat(Wb, k, 0), np.repeat(np.arange(n), k))[:, None]
    P = mid + off
    v = np.r_[0, np.cumsum(np.linalg.norm(np.diff(C, axis=0), axis=1))]
    return _finish(s, P, four(np.repeat(Wb, k, 0)), -unit(off), np.full(len(off), .02 * B.size), np.arange(k) / k, v / v[-1], n, k)


MAKE = {"strap": strap, "shell": shell, "rod": rod}


def shape(B, row, side, least=0.):
    """The part, going with the skin over it; or, where that skin folds or stretches so much that the part would too, going
    more with the line it lies on, as little more as keeps its volume (from `least` on)."""
    best = None
    for calm in (x for x in (0., .35, .7, 1.) if x >= least):
        s = MAKE[row["kind"]](B, row, side, calm)
        v = volume(np.concatenate([s.P0[None], move(s.P0, s.W, B.h, B.Pw, B.R)]), s.T) / s.vol0
        s.wild = max(1 - v.min(), (v.max() - 1) * .8)
        if best is None or s.wild < .8 * best.wild:
            best = s
        if best.wild < .4 or row["bind"] or row["kind"] == "rod":
            break
    return best


# ------------------------------------------------------------------------------------- under the moving skin

def _places(P, T, gap):
    """(triangle, shares): places all over every triangle, about `gap` apart"""
    L = np.max([np.linalg.norm(P[T[:, i]] - P[T[:, (i + 1) % 3]], axis=1) for i in range(3)], 0)
    n = np.clip(np.ceil(L / gap).astype(int), 2, 16)
    a, b = [], []
    for k in np.unique(n):
        t = np.where(n == k)[0]
        g = np.array([(i, j, k - i - j) for i in range(k + 1) for j in range(k + 1 - i)]) / k
        a.append(np.repeat(t, len(g))), b.append(np.tile(g, (len(t), 1)))
    return np.concatenate(a), np.concatenate(b)


class Skin:
    """The skin in one pose, to ask what comes out of it."""

    def __init__(self, X, T, spots):
        self.tri, self.of = X[T], spots[0]
        n = np.cross(self.tri[:, 1] - self.tri[:, 0], self.tri[:, 2] - self.tri[:, 0])
        self.n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-15)
        self.at = np.einsum("nc,nci->ni", spots[1], self.tri[self.of])
        self.tree = cKDTree(self.at)
        self.hole = .0050 * np.ptp(X[:, 2])          # how far a spot of skin can be from the nearest place looked at

    def outside(self, x, near, far=None):
        """(which, how far, which way is in): places of x closer than `near` under the skin, or outside it. Below the skin
        is minus. far: which places may be a long way out; the others are only looked for near the skin (quicker). What
        lies in another part of the body (skin that has gone into itself) does not show and counts as inside."""
        reach = np.hypot(near, self.hole)
        if far is None:
            d, i = self.tree.query(x)
        else:
            d, i = np.full(len(x), np.inf), np.zeros(len(x), int)
            for m, most in ((np.where(far)[0], np.inf), (np.where(~far)[0], reach)):
                d[m], i[m] = self.tree.query(x[m], distance_upper_bound=most)
            i[~np.isfinite(d)] = 0
        up = np.where(np.isfinite(d), ((x - self.at[i]) * self.n[self.of[i]]).sum(1), 0)
        k = np.where((d < reach) | ((up > .2 * d) & np.isfinite(d)))[0]
        if not len(k):
            return k, np.zeros(0), np.zeros((0, 3))
        c = self.of[self.tree.query(x[k], 6)[1]]
        best, sign, away = np.full(len(k), np.inf), np.zeros(len(k)), np.zeros((len(k), 3))
        for j in range(c.shape[1]):
            m = np.where((c[:, :j] != c[:, j:j + 1]).all(1))[0]          # a triangle already looked at is not looked at again
            if not len(m):
                continue
            t = c[m, j]
            q, _ = closest(x[k[m]], self.tri[t])
            e = x[k[m]] - q
            dd = np.linalg.norm(e, axis=1)
            up = (e * self.n[t]).sum(1) / np.maximum(dd, 1e-12)
            tie = np.abs(dd - best[m]) < 1e-9                  # on an edge: both of its triangles must say it is under
            sign[m[tie]] = np.maximum(sign[m[tie]], up[tie])
            less = dd < best[m] - 1e-9
            m, dd, up, e, t = m[less], dd[less], up[less], e[less], t[less]
            best[m], sign[m] = dd, up
            away[m] = np.where((dd > 1e-3 * near)[:, None], e / np.maximum(dd, 1e-12)[:, None], -self.n[t])
        m = (best < near) | (sign > 0)
        k, best, sign, away = k[m], best[m], sign[m], away[m]
        s = np.full(len(k), -1.)
        ask = np.where(sign > 0)[0]
        if len(ask):
            s[ask] = np.where(G.winding(x[k[ask]], self.tri) > .5, -1., 1.)
        m = (s > 0) | (best < near)
        away = np.where((best > 1e-3 * near)[:, None], -s[:, None] * away, away)
        return k[m], (s * best)[m], away[m]


def look_all(P, W, tris, t, b, B, skin, Pw, R, near, poses):
    """[(pose, places, how far out, which way is in at rest)] of the places (t, b) on the triangles that are near the skin or
    out of it. A triangle too deep for any of its places to matter is passed over."""
    if not len(t):                       # every part given up
        return [np.zeros(0, int), np.zeros(0, int), np.zeros(0), np.zeros((0, 3))]
    order = np.argsort(t, kind="stable")
    t0, first = np.unique(t[order], return_index=True)
    count = np.diff(np.r_[first, len(t)])
    use = np.unique(tris[t0])
    back = np.zeros(len(P), int)
    back[use] = np.arange(len(use))
    c = back[tris[t0]]

    def one(sl):
        out = [(np.zeros(0, int), np.zeros(0, int), np.zeros(0), np.zeros((0, 3)))]
        for f in poses[sl]:
            y = P[use] if f == 0 else move(P[use], W[use], B.h, Pw[f - 1:f], R[f - 1:f])[0]
            tri = y[c]
            m = tri.mean(1)
            d, i = skin[f].tree.query(m)
            up = ((m - skin[f].at[i]) * skin[f].n[skin[f].of[i]]).sum(1)
            wide = np.sqrt(((tri - m[:, None]) ** 2).sum(2).max(1))
            go = (up > 0) | (d < wide + np.hypot(near, skin[f].hole))
            at = order[np.repeat(go, count)]
            if not len(at):
                continue
            row = np.repeat(np.where(go)[0], count[go])
            k, d, g = skin[f].outside(np.einsum("nc,nci->ni", b[at], tri[row]), near, up[row] > 0)
            k = at[k]
            if f:                                        # the way in, turned back to rest
                w = np.einsum("nc,ncj->nj", b[k], W[tris[t[k]]])
                g = np.einsum("ni,nij->nj", g, np.einsum("nj,jab->nab", w, R[f - 1]))
            out.append((np.full(len(k), f), k, d, g))
        return [np.concatenate(z) for z in zip(*out)]
    return [np.concatenate(z) for z in zip(*G.shared(one, len(poses), 12))]


def seat(shapes, B, X, Pw, R, few, log, skin=None, most=1.):
    """move corners in, away from the skin they come near, until nothing comes out at rest or in the poses: first roughly
    in `few` of them, then finely in all. A part that gets no nearer to that in some rounds is given up. Ends with how
    many places of each part are still out, and how far, by the fine look at every pose. most: the share of LOOKS that may
    be gone by the end of it."""
    heads = B.h
    if skin is None:
        skin = [None] * len(X)
        for f, x in zip(np.r_[0, few + 1], B.skin):
            skin[f] = x
        skin = [x or Skin(X[f], B.T, B.spots) for f, x in enumerate(skin)]
    P0, W = np.concatenate([s.P0 for s in shapes]), np.concatenate([s.W for s in shapes])
    way, room = np.concatenate([s.way for s in shapes]), np.concatenate([s.room for s in shapes])
    off = np.cumsum([0] + [len(s.P0) for s in shapes])
    tris = np.concatenate([s.T + o for s, o in zip(shapes, off)])
    over, slack = np.concatenate([s.over + o for s, o in zip(shapes, off)]), np.concatenate([s.slack for s in shapes])
    own = np.repeat(np.arange(len(shapes)), [len(s.T) for s in shapes])
    gone = np.zeros_like(P0)
    margin = np.r_[REST, np.full(len(Pw), MOVING)] * B.size
    dead = np.zeros(len(shapes), bool)
    for poses, gap, rounds, patience in ((np.r_[0, few + 1], ROUGH, 6, 99), (np.arange(len(X)), FINE, ROUNDS, 5)):
        t, b = _places(P0 + gone, tris, gap * B.size)
        part, watch = own[t], np.arange(len(t))
        best, since = np.full(len(shapes), np.inf), np.zeros(len(shapes), int)
        for it in range(rounds):
            look = watch[~dead[part[watch]]]
            if B.looked > LOOKS * most:                  # judge says what of it still comes out
                break
            B.looked += len(look) * len(poses)
            f, k, d, g = look_all(P0 + gone, W, tris, t[look], b[look], B, skin, Pw, R, .002 * B.size, poses)
            k = look[k]
            B.looked += 15 * len(k)                      # what lies near the skin or out of it takes about that much longer
            need = d + margin[f]
            m = need > 0
            log(f"  under the skin, round {it}: {len(poses)} poses, {len(look)} places, {int((d > 0).sum())} out, deepest "
                f"{d.max() / B.size * 1000 if len(d) else 0:.1f} thousandths, given up {dead.sum()}")
            if it and not (d > SHOWS * B.size).any():
                if len(look) + dead[part].sum() == len(t):
                    break
                watch = np.arange(len(t))                # clean among those watched: look at all once more
                continue
            watch = np.unique(k)
            now = np.zeros(len(shapes))
            np.maximum.at(now, part[k], np.where(d > SHOWS * B.size, d, 0))
            since = np.where(now < .95 * best, 0, since + (now > 0))
            best = np.minimum(best, np.where(now > 0, now, np.inf))
            dead |= (since >= patience) & (now > 0)
            k, need, g = k[m], need[m], g[m]
            # every corner takes the deepest move asked of it, and half of the one that asks most the other way
            bb = b[k]
            step = np.minimum(need[:, None] * 1.1 * bb / (bb ** 2).sum(1, keepdims=True), .02 * B.size).ravel()
            v, g = tris[t[k]].ravel(), np.repeat(g, 3, 0)
            for share in (1., .5):
                order = np.lexsort((-step, v))
                v, step, g = v[order], step[order], g[order]
                u, first = np.unique(v, return_index=True)
                top = g[first] * step[first][:, None]
                gone[u] += share * top
                now = np.zeros_like(P0)
                now[u] = top
                left = step - (now[v] * g).sum(1)
                against = ((now[v] * g).sum(1) < 0) & (step > 0)
                v, step, g = v[against], np.minimum(left, step)[against], g[against]
                if not len(v):
                    break
            thick = ((P0 + gone)[over] - (P0 + gone)) * -way           # an inner corner gives way to the outer one over it
            gone += way * np.maximum(slack - thick.sum(1), 0)[:, None]
            far = np.linalg.norm(gone, axis=1)
            gone *= np.minimum(1, room / np.maximum(far, 1e-12))[:, None]
    for i, (s, o, e) in enumerate(zip(shapes, off, off[1:])):
        s.P = P0[o:e] + gone[o:e]
    return skin


def slim(row):
    """the same row, thinner and deeper"""
    kind = row["kind"]
    if kind == "strap":
        at = [(a, b, t * .75, d + .06) for a, b, t, d in row["at"]]
    elif kind == "shell":
        at = [(a, np.multiply(x, .75)) for a, x in row["at"]]
    else:
        at = [(f, a, g, o, np.multiply(t, .6)) for f, a, g, o, t in row["at"]]
    return {**row, "at": at}


def judge(shapes, skin, Pw, R, B):
    """says of each part why it cannot stay, or nothing"""
    for s, (n, deep) in zip(shapes, check(shapes, skin, Pw, R, B)):
        now = volume(np.concatenate([s.P[None], move(s.P, s.W, B.h, Pw, R)]), s.T)
        s.kept, s.swing, s.out, s.why = float(now[0] / s.vol0), now / max(now[0], 1e-15), n, None
        if s.kept < CRUSHED:
            s.why = f"no room under the skin: it would keep {max(s.kept, 0):.0%} of its volume"
        elif s.swing.min() < CRUSHED:
            s.why = f"it folds up in the clips: down to {s.swing.min():.0%} of its volume"
        elif deep > SHOWS * B.size:
            s.why = f"it still comes {deep / B.size * 1000:.1f} thousandths of the body's length out of the skin in the clips"
        s.deep = deep / B.size
        s.near = s.why is not None and s.kept >= CRUSHED and s.swing.min() >= CRUSHED and s.deep <= BEARABLE


def make(V, T, W, names, heads, tails, parts, plan, clips, table=None, log=lambda s: None, shade=None) -> Inside:
    """V, T: the welded skin. W: (spots, bones) its weights. names, heads, tails: the bones. parts: body.read's masks.
    plan: "digitigrade" or "unguligrade", or give `table` rows of your own. clips: {name: (joint places, turns as matrices)}. shade: how light the skin
    is painted, (triangles, shares) -> 0 to 1, to find the eyes by."""
    B = Body(V, T, W, names, heads, tails, parts)
    if shade is not None:
        B.find_eyes(shade)
    rows = tables.PLANS[plan] if table is None else table
    Pw = np.concatenate([c[0] for c in clips.values()])
    R = np.concatenate([c[1] for c in clips.values()])
    few = np.unique(np.linspace(0, len(Pw), min(len(Pw), 24), endpoint=False).astype(int))
    X = np.concatenate([V[None], move(V, B.W, B.h, Pw, R)])
    log("  the skin in every pose")
    B.settle_bones(X[np.r_[0, few + 1]], Pw[few], R[few])
    log("  the bones' places")
    left, shapes = [], []
    for row in rows:
        if row["needs"] and not (row["needs"] in B.names and (row["needs"] != "tail_1" or hasattr(B, "tail"))):
            left.append(dict(name=row["name"], why=f"this body has no {row['needs']} to hang it on"))
            continue
        if row["needs"] == "tail_1" and B.tail_out() > SHOWS * B.size:
            left.append(dict(name=row["name"], why="the line of its bones runs outside the skin (a curled tail, or strands of hair)"))
            continue
        for side in ("l", "r") if row["side"] else ("l",):
            shapes.append(shape(B, row, side))
    log(f"  {len(shapes)} parts shaped")
    rows_of = [s.row for s in shapes]
    skin = seat(shapes, B, X, Pw, R, few, log, most=.6)
    judge(shapes, skin, Pw, R, B)
    # What did not fit is tried again, slimmer and deeper, and laid round the bones; of these the one with most to it stays.
    # Then, for what still does not fit, wholly round the bones, slimmer so, and slimmer still and going with them. (Where the skin of a leg
    # goes with the trunk, as over many a forearm, there is little room, and it lies near the bones.)
    again = [i for i, s in enumerate(shapes) if s.why]
    for thin, by_bone, least in ((1, 0., 0.), (0, .5, 0.), (0, 1., 0.), (1, 1., 0.), (2, 1., 1.)):
        if by_bone == 1:
            again = [i for i in again if shapes[i].why]
        if not again or B.looked > LOOKS:
            break
        log(f"  looked {B.looked / 1e6:.1f} million times; {len(again)} parts again: {thin} times slimmer" + ", round the bones" * (by_bone > 0))
        B.by_bone = by_bone
        second = []
        for i in again:
            row = rows_of[i]
            for _ in range(thin):
                row = slim(row)
            second.append(shape(B, row, shapes[i].side, least))
            second[-1].slim = thin > 0
        seat(second, B, X, Pw, R, few, log, skin)
        judge(second, skin, Pw, R, B)
        for i, s in zip(again, second):
            now = shapes[i]
            if s.why:
                better = now.why and s.near and not (now.near and now.deep <= s.deep)
            else:
                better = now.why or s.kept * s.vol0 > now.kept * now.vol0
            if better:
                shapes[i] = s
    B.by_bone = 0.
    log(f"  looked {B.looked / 1e6:.1f} million times")
    shows = []
    for s in shapes:                             # a little of it in some moment is better than a hole all the time
        if s.why and s.near:
            s.why = None
            shows.append(dict(name=s.name, of_body_length=round(float(s.deep), 4)))
    keep = [s for s in shapes if not s.why]
    left += [dict(name=s.name, why=s.why) for s in shapes if s.why]
    tex, tile = paint.atlas(sorted({s.row["tile"] for s in keep}))
    out = []
    for s in keep:
        o = np.argsort(-s.W, 1, kind="stable")[:, :4]
        x0, y0, w, h = tile[s.row["tile"]]
        H, L = tex.shape[:2]
        uv = (np.array([x0 + .5, y0 + .5]) + s.UV * [w - 1, h - 1]) / [L, H]
        out.append(Part(s.name, s.region, s.row["material"], s.P, s.T, uv, np.take_along_axis(s.W, o, 1), o))
    if not keep:
        return Inside([], tex, left, {})
    sw = np.array([s.swing for s in keep])
    rep = dict(shows=shows, eyes="found" if B.eye_seen else "not found", bones_that_give=B.bent, slimmed=[s.name for s in keep if s.slim], parts=len(out),
               triangles=int(sum(len(p.T) for p in out)), corners=int(sum(len(p.P) for p in out)), places_out=int(sum(s.out for s in keep)), poses=len(Pw),
               volume=dict(mean_change=float(np.abs(sw - 1).mean()), least=float(sw.min()), most=float(sw.max()),
                           worst=[(keep[i].name, round(float(sw[i].min()), 2), round(float(sw[i].max()), 2))
                                  for i in np.argsort(-np.abs(sw - 1).max(1))[:8]]),
               pushed=[(s.name, round(s.kept, 2)) for s in sorted(keep, key=lambda s: s.kept)[:8]])
    return Inside(out, tex, left, rep)


def check(shapes, skin, Pw, R, B):
    """a look at every pose from scratch: (places outside, deepest) for each part"""
    off = np.cumsum([0] + [len(s.P) for s in shapes])
    tris = np.concatenate([s.T + o for s, o in zip(shapes, off)])
    own = np.repeat(np.arange(len(shapes)), [len(s.T) for s in shapes])
    P, W = np.concatenate([s.P for s in shapes]), np.concatenate([s.W for s in shapes])
    t, b = _places(P, tris, FINE * B.size)
    _, k, d, _ = look_all(P, W, tris, t, b, B, skin, Pw, R, 1e-6, np.arange(len(skin)))
    n, deep = np.zeros(len(shapes), int), np.zeros(len(shapes))
    np.add.at(n, own[t[k[d > 0]]], 1)
    np.maximum.at(deep, own[t[k]], np.maximum(d, 0))
    return list(zip(n, deep))


# ------------------------------------------------------------------------------------------ an edit session's model

def _poses(m) -> tuple[dict, list]:
    """What the parts are fitted to: the session's clips, and the walk and trot this skeleton makes (a walk or a trot that is
    there stands for its own). At most MOMENTS in all, fewer
    for a large skin (WORK), spread over each clip (_far). ({name: (joint places, turns)}, the names)"""
    every = {}
    for c in m.clips:
        _, rot, trans = CL.sample(m, c)
        n = len(rot) - 1 if c.get("loop") else len(rot)              # a loop's last frame is its first
        every[c["name"]] = CL.world(m, rot[:n], trans[:n])
    there = {}
    for c in m.clips:
        if c.get("locomotion") == "in_place":
            there.setdefault(c.get("gait", "walk"), c["name"])   # a clip from before gaits were named is a walk
    for gait, own in zip(("walk", "trot"), WK.poses(m)):
        if gait not in there:
            there[gait] = f"its own {gait}"
            every[there[gait]] = own
    most, names_of = min(MOMENTS, int(WORK / len(m.F))), m.bone_names()
    names = list(every)
    if len(names) > most:                       # more clips than moments: a walk and a trot, and others evenly
        gaits = [there["walk"], there["trot"]]
        others = [n for n in names if n not in gaits]
        kept = {others[i] for i in np.linspace(0, len(others), most - 2, endpoint=False).astype(int)} | set(gaits)
        names = [n for n in names if n in kept]
    size = np.array([len(every[n][0]) for n in names])
    least = np.minimum(size, min(4, most // len(names)))
    free = most - least.sum()
    count = np.minimum(size, least + ((size - least) * min(1., free / max((size - least).sum(), 1))).astype(int))
    out = {}
    for name, n in zip(names, count):
        Pw, Qw = every[name]
        R = G.quat_mat(Qw)
        k = _far(R, [names_of.index(b["parent"]) if b["parent"] else -1 for b in m.bones], n)
        out[name] = (Pw[k], R[k])
    return out, names


def _far(R, parents, n) -> np.ndarray:
    """(n,) moments of a clip, in order: most at even steps, and one in eight the one that is then furthest from all those taken, by the joint that is turned
    most. Even steps can all fall beside what a clip does again and again: a pig chews, and its jaw was only ever seen shut (docs/decisions.md D87)."""
    parents = np.asarray(parents)
    L = np.where((parents < 0)[None, :, None, None], R, np.einsum("fjba,fjbc->fjac", R[:, parents], R))
    n = min(n, len(R))
    take = np.linspace(0, len(R), max(n - max(n // 8, 1), 1), endpoint=False).astype(int).tolist()
    turned = lambda k: np.arccos(np.clip((np.einsum("fjab,jab->fj", L, L[k]) - 1) / 2, -1, 1)).max(1).round(6)
    away = np.min([turned(k) for k in take], 0)
    while len(take) < n:
        away[take] = -1
        take.append(int(away.argmax()))
        away = np.minimum(away, turned(take[-1]))
    return np.sort(take)


def _shade(m, mesh):
    """how light the skin's picture is at places on its triangles; None without a picture"""
    if "baseColor" not in m.tex or "TEXCOORD_0" not in m.A:
        return None
    c = mesh.corner_of[m.F]
    uv = m.A["TEXCOORD_0"][m.F][(c[:, 0] != c[:, 1]) & (c[:, 1] != c[:, 2]) & (c[:, 2] != c[:, 0])]      # as mesh.T leaves them out
    return lambda tri, b: RA.texel(m.tex["baseColor"], np.einsum("nc,nci->ni", b, uv[tri]))[:, :3] @ np.array([.3, .59, .11])


def parts_of(m, args: dict):
    """(parts, picture, what to tell) for inside.py. Refused on anything but a four-legged rig from rig_auto."""
    import rigging as RG
    legs = set(m.rig.get("legs") or {})
    lost = sorted(set(NEEDS) - set(m.bone_names()))
    if not m.rig.get("auto") or legs != set(BD.LEGS) or lost:
        raise Refused("anatomy is for four-legged animals rigged by rig_auto" + (f"; missing bones: {', '.join(lost)}" if lost and legs else ""))
    if WK.unfit(m):
        raise Refused(WK.unfit(m).replace("walk needs", "anatomy needs"))
    if len(m.F) > MOST:
        raise Refused(f"anatomy is made for skins of at most {MOST} triangles, and this one has {len(m.F)}: reduce it first")
    mesh = RG.surface(m)
    try:
        body = BD.read(mesh, m.rig.get("words"))
    except (ValueError, KeyError, IndexError) as e:
        raise Refused(f"the body can no longer be read as rig_auto read it ({e})") from e
    W = np.zeros((len(mesh.V), len(m.bones)))
    W[mesh.corner_of] = np.asarray(m.W)
    clips, names = _poses(m)
    got = make(mesh.V, mesh.T, W, m.bone_names(), [b["head"] for b in m.bones], [b["tail"] for b in m.bones], body.parts,
               m.rig.get("plan") or body.plan.name, clips, shade=_shade(m, mesh))
    if not got.parts:
        raise Refused("no part had room under this skin: " + "; ".join(f"{x['name']}: {x['why']}" for x in got.left_out[:4]))
    parts = []
    for p in got.parts:
        # the store has one place in the picture a corner: a corner at the seam of the picture becomes two
        key = np.c_[p.T.ravel(), p.UV.reshape(-1, 2)]
        u, back = np.unique(key, axis=0, return_inverse=True)
        c = u[:, 0].astype(int)
        w = np.zeros((len(c), len(m.bones)))
        np.add.at(w, (np.arange(len(c))[:, None], p.B[c]), p.W[c])
        parts.append({"name": p.name, "region": p.region, "material": p.material, "V": p.P[c], "F": back.reshape(-1, 3), "UV": u[:, 1:], "W": w})
    r = got.report
    return parts, got.picture, {"left_out": got.left_out, "slimmed": r["slimmed"], "shows": r["shows"], "eyes": r["eyes"], "fitted_to": names, "moments": r["poses"],
                                "bones_that_give": [{"bone": n, "of_body_length": round(v / 1000, 4)} for n, v in r["bones_that_give"]]}
