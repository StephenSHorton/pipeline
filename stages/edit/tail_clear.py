"""The tail gives way to the hind legs (docs/decisions.md D88): in every clip a hind leg that swings back would go through a tail
hanging behind it, as nothing else knows that both take room. Here the tail's bones are turned the least that keeps its skin clear of the
legs', back or to the side, whichever is less, evenly over the keys and never into the ground.

The legs are filled with balls, the largest that fit under each place of their skin, which go with the bones as the skin does. Places all over the
tail's skin, and balls that fill it the same way, are kept out of them by least squares: every round each tail place that is in a ball asks to be moved out along the
shortest way, and all keys are solved together with what the turns cost, how fast they change and how far a tail may bend."""
from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix, diags, identity, kron
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree
from scipy.spatial.distance import cdist

import motion as MO
import muscle_geom as G

Q = MO.Q
X = np.array([1.0, 0, 0])
GAP = 0.008          # of the hip height: kept between the two; where they stand nearer than this, as near as they stand
SPACED = 0.05        # places on the skin lie at most this far apart
LEAST = 0.01         # balls smaller than this say nothing
LARGEST = 0.08       # and none is larger: where the skin bends a large one would stand out of it
COST = (1.0, 1.3, 2.0, 2.6)       # of turning each tail bone: most of it near the root, or the tail bends into a hook
SIDE = 1.0           # what a turn to the side costs against one back
MOST = (32.0, 26.0, 20.0, 16.0)   # degrees from how it stands: past these a turn costs much more
CALM = 0.08          # seconds: turns that change quicker than this cost more than they themselves do
ROUNDS = 24
GROWN = 0.01         # a place of the tail that stands deeper than this in a leg is grown onto it, and is let be
FREE = 0.85          # and so is one that follows the tail less than this
LOOKED = 12          # keys, the ones where the balls are deepest, at which the skin itself is asked
STUCK = 0.01         # hip heights: less deep than this in a leg, a tail is let be; still as deep after the first rounds, it is tried from behind the legs as well
LIFTED = (0.5, 0.3, 0.12, 0.08)               # each bone's share of a lift
LIFTS = np.radians(np.arange(0, 76, 5))     # how far the tail is tried lifted behind the legs, in all
HARD = 4e4           # how much a place inside a leg weighs against the turns


def _spread(V, T, far):
    """Places all over these triangles, no further apart than about `far`: (triangle, shares of its corners)."""
    who, at = [], []
    L = np.linalg.norm(V[T] - V[np.roll(T, -1, 1)], axis=2).max(1)
    for n in np.unique(np.clip(np.ceil(L / far).astype(int), 1, 12)):
        k = np.where(np.clip(np.ceil(L / far).astype(int), 1, 12) == n)[0]
        i, j = (x.ravel() for x in np.mgrid[:n + 1, :n + 1])
        ok = i + j <= n
        b = np.stack([i[ok], j[ok], n - i[ok] - j[ok]], 1) / n
        who.append(np.repeat(k, len(b)))
        at.append(np.tile(b, (len(k), 1)))
    return (np.concatenate(who), np.concatenate(at)) if who else (np.zeros(0, int), np.zeros((0, 3)))


def _places(V, T, W, far):
    """(places, their normals, their weights) on the triangles T, each place once; a triangle without a width has no outside."""
    T = T[np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1) > 1e-6 * far ** 2]
    t, b = _spread(V, T, far)
    p = np.einsum("nk,nkc->nc", b, V[T[t]])
    n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    n = (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12))[t]
    w = np.einsum("nk,nkj->nj", b, W[T[t]])
    _, k = np.unique(np.c_[np.round(p / far), np.round(n)], axis=0, return_index=True)          # one a side of each small cube
    return p[k], n[k], w[k]


def _balls(p, n, most, skin):
    """The largest ball that touches the skin at each place from inside and holds none of the places `skin`: (middles, radii)."""
    tree, r = cKDTree(skin), np.full(len(p), most)
    for _ in range(30):
        c = p - r[:, None] * n
        d, k = tree.query(c)
        way = p - skin[k]
        new = (way ** 2).sum(1) / np.maximum(2 * (way * n).sum(1), 1e-12)
        k = (d < r * (1 - 1e-3)) & (new > 0) & (new < r)
        if not k.any():
            break
        r = np.where(k, new, r)
    return p - r[:, None] * n, r


def cleared(clip, sk, V, T, W):
    """A looping clip of motion.py with its tail kept clear of the hind legs."""
    clip.local = Q.continuous(Tail(sk, V, T, W).clear(clip.local, clip.hips_t, clip.fps))
    return clip


class Tail:
    """One model's tail and hind legs. clear() turns the tail of a clip."""

    def __init__(self, sk, V, T, W):
        """V, T, W: the skin, its corners welded or not."""
        self.sk, self.bones = sk, [j for j in sk.chains.get("tail", [])]
        V, ix = np.unique(np.round(np.asarray(V, float), 7), axis=0, return_inverse=True)
        T = ix.reshape(-1)[np.asarray(T)]
        first = np.zeros(len(V), int)
        first[ix.reshape(-1)] = np.arange(ix.size)
        W = np.asarray(W, float)[first]
        self.h = h = float(np.mean([sk.pos[ch[0]][1] for k, ch in sk.legs.items() if k.startswith("back")] or [1.0]))
        hind = sum((list(ch) for k, ch in sk.legs.items() if k.startswith("back")), [])
        top = W.argmax(1)
        tail, leg = np.isin(top, self.bones)[T], np.isin(top, hind)[T]
        self.on = bool(self.bones and hind and tail.all(1).any() and (leg.any(1) & ~tail.any(1)).any())
        if not self.on:
            return
        # the skin itself, and places on the tail's and the legs' that are no shared skin, to ask it whether the two cross
        self.V, self.T, self.W = V, T, W
        mine = tail.all(1) & (W[:, self.bones].sum(1)[T] > FREE).all(1)
        legs = leg.all(1) & (W[:, hind].sum(1)[T] > FREE).all(1)
        self.near = [np.flatnonzero(leg.any(1)), np.flatnonzero(tail.any(1))]
        self.skin = []
        for who in (mine, legs):
            k = np.flatnonzero(who)
            t, b = _spread(V, T[k], SPACED * h)
            p = np.einsum("nk,nkc->nc", b, V[T[k[t]]])
            _, one = np.unique(np.round(p / (0.5 * SPACED * h)), axis=0, return_index=True)       # a dense skin has a great many
            self.skin.append((k[t[one]], b[one]))
        self.p, _, self.w = _places(V, T[tail.all(1)], W, SPACED * h)
        self.c, self.r, self.cw = self._filled(V, T, W, leg.any(1) & ~tail.any(1), ~tail.any(1))
        if not len(self.c):
            self.on = False
            return
        # the tail's own balls too: a thick tail can close round a leg, and then no place on its skin is in the leg
        c, r, w = self._filled(V, T, W, tail.all(1), tail.any(1))
        self.p, self.pr, self.w = np.concatenate([self.p, c]), np.r_[np.zeros(len(self.p)), r], np.concatenate([self.w, w])
        rest = self._off(self.p, self.c).min(1)
        # each bone turns about the side axis, and about the one square to that and to itself
        side = []
        for j in self.bones:
            d = sk.tip[j] - sk.pos[j]
            s = np.cross(X, d)
            side.append(s / max(np.linalg.norm(s), 1e-12) if np.linalg.norm(s) > 1e-9 else np.array([0, 0, 1.0]))
        self.axes = np.stack([np.tile(X, (len(self.bones), 1)), np.array(side)], 1)          # (bones, 2, 3)
        self.under = np.array([[self._below(a, b) for b in self.bones] for a in self.bones], float)  # (bones, bones): b goes with a
        # Lifted behind legs that stand, a tail's root rolls into the rump it grows from: as deep as that it may go
        self.share = np.array([LIFTED[min(i, len(LIFTED) - 1)] for i in range(len(self.bones))])
        stand = np.tile(Q.I, (1, len(sk.names), 1)), sk.pos[[sk.ix("hips")]] - sk.pos[[sk.ix("root")]]
        for lift in LIFTS[1:]:
            a = np.zeros((1, len(self.bones), 2))
            a[..., 0] = lift * self.share
            x = self._moved(self.p, self.w, *MO.fk(sk, self._turned(stand[0], a), stand[1]))[0]
            rest = np.minimum(rest, self._off(x, self.c).min(1))
        free = (rest > -GROWN * h) & (self.w[:, self.bones].sum(1) > FREE)
        self.p, self.pr, self.w, rest = self.p[free], self.pr[free], self.w[free], rest[free]
        self.on = len(self.p) > 0
        self.gap = np.minimum(GAP * h, rest)
        self.low = np.minimum(0.004 * h, self.p[:, 1] - self.pr) + self.pr

    def _filled(self, V, T, W, who, skin):
        """Balls that fill the part of the triangles `who`, under all the skin of `skin`: (middles, radii, weights)."""
        h = self.h
        q, n, w = _places(V, T[who], W, 0.8 * SPACED * h)
        c, r = _balls(q, n, LARGEST * h, _places(V, T[skin], W, 0.5 * SPACED * h)[0])
        k = r > LEAST * h
        c, r, w = c[k], r[k], w[k]
        if not len(c):
            return c, r, w
        keep, near, gone = [], cKDTree(c), np.zeros(len(c), bool)
        for i in np.argsort(-r):
            if not gone[i]:                            # balls that lie in a larger one near by say the same
                keep.append(i)
                j = np.array(near.query_ball_point(c[i], r[i]), int)
                gone[j[np.linalg.norm(c[j] - c[i], axis=1) + r[j] < r[i] + 0.008 * h]] = True
        return c[keep], r[keep], w[keep]

    def _off(self, x, c):
        """(places, balls) how far each of the tail's places and balls is off each of the legs' balls."""
        return cdist(x, c) - self.r - self.pr[:, None]

    def _below(self, a, b):
        while b >= 0 and b != a:
            b = self.sk.parent[b]
        return b == a

    def _moved(self, p, w, P, Qw):
        """(F, n, 3) places moved as an engine moves skin."""
        out = np.zeros((len(P), len(p), 3))
        for j in np.flatnonzero(w.max(0) > 0):
            out += w[:, j, None] * (np.einsum("fab,nb->fna", Q.mat(Qw[:, j]), p - self.sk.pos[j]) + P[:, j, None])
        return out

    def depth(self, local, hips_t) -> np.ndarray:
        """(F,) how deep the tail is in the hind legs at each key, past how it stands, in hip heights."""
        if not self.on:
            return np.zeros(len(local))
        P, Qw = MO.fk(self.sk, local, hips_t)
        x, c = self._moved(self.p, self.w, P, Qw), self._moved(self.c, self.cw, P, Qw)
        return np.array([max(0.0, float((np.minimum(self.gap, 0) - self._off(a, b).min(1)).max())) for a, b in zip(x, c)]) / self.h

    def _crossed(self, local, hips_t) -> bool:
        """Whether skin of the tail is in a hind leg, or a leg's in the tail, at any of these keys: by the winding number of the skin itself.
        The balls are only near the truth, and a tail turned for nothing changes what the skin is fitted to."""
        if not len(local):
            return False
        out = 1.5e-3 * self.h
        for x in self._moved(self.V, self.W, *MO.fk(self.sk, local, hips_t)):
            tri = x[self.T]
            n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
            for (t, b), other in zip(self.skin, self.near):
                p = np.einsum("nk,nkc->nc", b, tri[t]) + out * n[t]
                k = cKDTree(tri[other].mean(1)).query(p)[0] < 0.25 * self.h
                if k.any() and ((G.winding(p[k], tri) > 0.5) & (G.winding(p[k], tri[other]) > 0.4)).any():
                    return True
        return False

    def clear(self, local, hips_t, fps, ring=True, held=(True, True)) -> np.ndarray:
        """The same turns with the tail's own changed. ring: the last key is the first. held: whether the first and last keys of any other stay as they are."""
        if not self.on:
            return local
        deep = self.depth(local, hips_t)
        keys = np.argsort(-deep)[:LOOKED]
        if not self._crossed(local[keys[deep[keys] > STUCK]], hips_t[keys[deep[keys] > STUCK]]):
            return local
        sk, h, bones = self.sk, self.h, self.bones
        n = len(local) - 1 if ring else len(local)
        base, H, B = local[:n], hips_t[:n], len(bones)
        D = 2 * B
        P, Qw = MO.fk(sk, base, H)
        c = self._moved(self.c, self.cw, P, Qw)
        t = base[:, bones]
        t = np.where(t[..., 3:] < 0, -t, t)
        was = 2 * np.einsum("fbk,bak->fba", t[..., :3], self.axes)             # how far each is turned already, about its two axes
        cost = np.array([COST[min(i, len(COST) - 1)] for i in range(B)])[:, None] * np.array([1.0, SIDE]) ** 2
        most = np.radians([MOST[min(i, len(MOST) - 1)] for i in range(B)])[:, None]
        # how fast the turns change, and how fast that does
        one = identity(n, format="csr")
        nxt = one[np.r_[1:n, 0]]
        v = (nxt - one) * (CALM * fps)
        u = (nxt + nxt.T - 2 * one) * (CALM * fps) ** 2
        if not ring:
            v, u = v[:-1], u[1:-1]
        calm = kron(v.T @ v + u.T @ u, diags(cost.ravel()))
        own = np.tile(cost.ravel(), n)
        if not ring:
            for e, k in zip((0, n - 1), held):
                if k:
                    own[e * D:(e + 1) * D] += 1e7
        big = HARD / len(self.p)

        def price(a):
            """What these turns cost in all, as the rounds below weigh it."""
            P, Qw = MO.fk(sk, self._turned(base, a), H)
            x = self._moved(self.p, self.w, P, Qw)
            y = a.ravel()
            out = y @ (calm @ y) + own @ y ** 2 + (30.0 * cost * np.maximum(np.abs(was + a) - most, 0) ** 2).sum()
            return out + big / h ** 2 * sum((np.minimum(self._off(x[f], c[f]).min(1) - self.gap, 0) ** 2).sum() for f in range(n)) \
                + big / h ** 2 * (np.minimum(x[..., 1] - self.low, 0) ** 2).sum()

        none = np.zeros((n, B, 2))
        a = self._solved(base, H, c, none, calm, own, cost, most, was, big)
        if self.depth(self._turned(base, a), H).max() > STUCK:                # from where it hangs it may be caught between the two legs
            a = min((none, a, self._solved(base, H, c, self._behind(base, H, c, ring, held, fps), calm, own, cost, most, was, big)), key=price)
        out = local.copy()
        out[:n] = self._turned(base, a)
        if ring:
            out[-1] = out[0]
        return out

    def _behind(self, base, H, c, ring, held, fps):
        """A start with the tail lifted until it is behind the legs: the least lift at each key, held and evened over the keys near by."""
        n, B = len(base), len(self.bones)
        share = self.share
        up = np.zeros(n)
        left = np.ones(n, bool)
        deep = np.full(n, np.inf)
        for lift in LIFTS:
            a = np.zeros((n, B, 2))
            a[..., 0] = lift * share
            x = self._moved(self.p, self.w, *MO.fk(self.sk, self._turned(base, a), H))
            for f in np.flatnonzero(left):
                d = float(np.maximum(self.gap - self._off(x[f], c[f]).min(1), 0).sum())
                if d < deep[f] - 1e-9:
                    deep[f], up[f] = d, lift
                left[f] = d > 0
        k = max(1, int(round(0.08 * fps)))
        wide = np.r_[up, up, up] if ring else np.pad(up, n, mode="edge")
        wide = np.max([np.roll(wide, i) for i in range(-k, k + 1)], 0)
        g = np.exp(-0.5 * (np.arange(-3 * k, 3 * k + 1) / k) ** 2)
        up = np.convolve(wide, g / g.sum(), "same")[n:2 * n]
        if not ring:
            at = np.arange(n)
            up = up * (MO.smooth(at / (2 * k)) if held[0] else 1) * (MO.smooth((n - 1 - at) / (2 * k)) if held[1] else 1)
        a = np.zeros((n, B, 2))
        a[..., 0] = up[:, None] * share
        return a

    def _solved(self, base, H, c, a, calm, own, cost, most, was, big):
        """The rounds, from the turns `a`."""
        a = a.copy()
        sk, h, (n, B, _) = self.sk, self.h, a.shape
        D = 2 * B
        for it in range(ROUNDS):
            l = self._turned(base, a)
            P, Qw = MO.fk(sk, l, H)
            x = self._moved(self.p, self.w, P, Qw)
            J = self._slopes(P, Qw, x)                                         # (F, places, D, 3)
            M, g = np.zeros((n, D, D)), np.zeros((n, D))
            for f in range(n):
                d = self._off(x[f], c[f])
                k = d.argmin(1)
                d = d[np.arange(len(k)), k] - self.gap
                i = np.flatnonzero(d < 0)
                if len(i):
                    way = x[f, i] - c[f, k[i]]
                    way /= np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-9)
                    S = np.einsum("idk,ik->id", J[f, i], way) / h
                    M[f] += big * S.T @ S
                    g[f] -= big * S.T @ (d[i] / h)
                y = x[f, :, 1] - self.low
                i = np.flatnonzero(y < 0)
                if len(i):
                    S = J[f, i, :, 1] / h
                    M[f] += big * S.T @ S
                    g[f] -= big * S.T @ (y[i] / h)
            over = np.abs(was + a) - most
            stiff = np.where(over > 0, 30.0 * cost, 0.0).reshape(n, D)
            g -= (stiff.reshape(n, B, 2) * np.maximum(over, 0) * np.sign(was + a)).reshape(n, D)
            M[:, np.arange(D), np.arange(D)] += stiff + 0.05
            i, j = np.meshgrid(np.arange(D), np.arange(D), indexing="ij")
            at = (np.arange(n) * D)[:, None]
            A = coo_matrix((M.ravel(), ((at + i.ravel()).ravel(), (at + j.ravel()).ravel())), shape=(n * D, n * D)) + calm + diags(own)
            rhs = g.ravel() - calm @ a.ravel() - own * a.ravel()
            step = spsolve(A.tocsc(), rhs).reshape(a.shape)
            a += 0.7 * np.clip(step, -0.12, 0.12)
            if it > 5 and np.abs(step).max() < 5e-3:
                break
        return a

    def _turned(self, base, a):
        l = base.copy()
        for i, j in enumerate(self.bones):
            r = np.einsum("fk,kc->fc", a[:, i], self.axes[i])
            s = np.linalg.norm(r, axis=1)
            q = np.concatenate([r * (0.5 * np.sinc(s / (2 * np.pi)))[:, None], np.cos(s / 2)[:, None]], 1)
            l[:, j] = Q.norm(Q.mul(q, base[:, j]))
        return l

    def _slopes(self, P, Qw, x):
        """(F, places, turns, 3): how each place moves with each turn."""
        F, B = len(P), len(self.bones)
        out = np.zeros((F, x.shape[1], 2 * B, 3))
        each = [self.w[:, b, None] * (np.einsum("fac,nc->fna", Q.mat(Qw[:, b]), self.p - self.sk.pos[b]) + P[:, b, None]) for b in self.bones]
        for i, j in enumerate(self.bones):
            s = [k for k in range(B) if self.under[i, k]]
            mass = self.w[:, [self.bones[k] for k in s]].sum(1)
            arm = sum(each[k] for k in s) - mass[None, :, None] * P[:, j, None]
            R = Q.mat(Qw[:, self.sk.parent[j]])
            for z in range(2):
                out[:, :, 2 * i + z] = np.cross((R @ self.axes[i, z])[:, None], arm)
        return out
