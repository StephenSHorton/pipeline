"""Triangles the fit left badly squashed or stretched, mended a few spots at a time.

The fit (muscle_fit.py) holds edges, and a thin triangle can lose its height, or gain twice as much, while its three edges
hardly change. The thinnest are turned or split before the fit (slivers.py); this is for what is left. Each triangle's own two
stretches are looked at, all over the fitted skin and in every pose. From the worst one on, weight is moved from bone to bone
at its corners and the spots next to them, for as long as that helps all the triangles there together. No mend may take a triangle
beside it past WALL, or one that was past it a tenth further, nor put a new dent or kink in smooth skin (BENT). One that puts skin into the
body, past a place or two in all (ROOM), is taken back, by itself: one bad triangle never costs the rest of the skin what it gained (docs/decisions.md D80, D82).
"""
from __future__ import annotations

import copy

import numpy as np
from scipy.spatial import cKDTree

import muscle_geom as G
from muscle_contact import AT

BAD = (0.55, 1.8)        # a triangle ever stretched past these is mended
FINE = (0.7, 1.4)        # a stretch between these costs nothing
WALL = 2.0               # no mend may stretch or squash a triangle more than this many times,
SLACK = 1.1              # or, where it was past that already, this many times what it was: neighbours have to give a little
EDGE = 1.8               # nor may it pull an edge past this many times its length, or past what it was where it was longer: the
                         # fit shared those out (D78), and a triangle is quickly helped by one long edge
BENT = np.radians(12)    # nor turn the skin along any edge, in any pose, this much further from how it lies at rest than it was turned
                         # there before: a triangle can keep its width in a dent or a kink, and gain by making one
SPREAD = 1.0             # how much all of a triangle's poses together count, by its size, beside its worst ones
STAY = 100.0             # how much it costs a spot to leave its place (in shares of the height, squared),
TIED = 100.0             # and how many times that the skin of a fore leg, which goes with the leg: the trunk beside it gives way
ROOM = (2e-5, 5e-5)      # skin the mends together may bury, as shares of the height squared: in a clip, a place or two of those looked at
                         # (with none, a hock that brushes a tail could not be mended at all), and in the fixed poses
BESIDE = 0.02            # how near, in shares of the height, skin has to come to a mend to be looked at for that
MOST = 150               # mends, the worst triangles first: a bound on the time
STEPS = (0.2, 0.1, 0.05, 0.025, 0.0125)      # how much weight goes from one bone to another at once, coarse to fine
LEAST = 0.03             # a triangle flatter than this is flat; turned over it is worse than flat
TINY = 0.004             # a bone with less weight than this is let go


def _folds(T):
    """(edges, 4) each edge two triangles share: its two spots, and the third spot of either triangle."""
    side = {(int(t[k]), int(t[k - 2])): int(t[k - 1]) for t in T for k in range(3)}
    return np.array([(a, b, c, side[b, a]) for (a, b), c in side.items() if a < b and (b, a) in side], int).reshape(-1, 4)


def _angle(P):
    """The angle between the two triangles of each edge, with its side; P: (edges, 4, poses, 3)."""
    e, c, d = P[:, 1] - P[:, 0], P[:, 2] - P[:, 0], P[:, 3] - P[:, 0]
    n, o = G.cross(e, c), G.cross(d, e)
    return np.arctan2((G.cross(n, o) * e).sum(-1), (n * o).sum(-1) * np.linalg.norm(e, axis=-1))


class Mend:
    def __init__(self, V, T, height, pos, Pw, R, W, free, allow, sets, look, tied=None, most=4, first=0):
        """W: the weights to mend, where `free`, each spot from the bones it is allowed or has. sets: which poses are each clip's, as
        slices, the fixed poses last. look: the finder of buried skin (muscle_contact.py). tied: (spots,) how much each is the skin of a
        fore leg, that goes with it. most: bones a spot. first: how many of the sets, from the front, come before the others: no mend
        for the others' sake may take one of their triangles past BAD."""
        self.V, self.T, self.h, self.W, self.most = V, T, height, W.copy(), most
        self.free, self.allow, self.sets, self.look = free, allow | (W > 0), sets, look
        self.at = np.einsum("fjab,vjb->vfja", R, V[:, None] - pos[None], optimize=True) + Pw[None]     # where each bone alone carries each spot
        self.X = np.einsum("vfja,vj->vfa", self.at, W)
        self.first = self.X.copy()
        self.stay = STAY * (1 + (TIED - 1) * (np.zeros(len(V)) if tied is None else tied)) / height ** 2
        self.round = [np.where((T == v).any(1))[0] for v in range(len(V))]
        a, b = V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]
        n = G.cross(a, b)
        self.rest = (a * a).sum(1), (a * b).sum(1), (b * b).sum(1), np.maximum((n * n).sum(1), 1e-18)
        size = np.linalg.norm(n, axis=1)
        self.size = np.minimum(size / size.mean(), 3.0)
        self.out = np.einsum("tj,fjab,tb->tfa", W[T].mean(1), R, n, optimize=True)         # its outside as its bones turn it
        self.share = np.concatenate([np.full(k.stop - k.start, 1 / (k.stop - k.start)) for k in sets])
        was = self.worst(*self.stretch(np.arange(len(T))))
        self.wall = np.where(was > WALL, SLACK * was, WALL)
        self.wall[:, :first] = np.maximum(was[:, :first], BAD[1])
        self.long = np.maximum(self.edges(np.arange(len(T))), EDGE)
        self.folds = _folds(T)
        self.lies = _angle(V[self.folds][:, :, None])
        self.give = self.bent(np.arange(len(self.folds))) + BENT
        self.about = [np.where((self.folds == v).any(1))[0] for v in range(len(V))]

    def stretch(self, t, P=None):
        """(..., triangles, poses) the largest stretch of each and the smallest, below 0 when it is turned over. P: its
        corners (..., triangles, 3, poses, 3), or as they are now."""
        P = self.X[self.T[t]] if P is None else P
        a, b = P[..., 1, :, :] - P[..., 0, :, :], P[..., 2, :, :] - P[..., 0, :, :]
        x, y, z = (a * a).sum(-1), (a * b).sum(-1), (b * b).sum(-1)
        A, B, C, D = (q[t][:, None] for q in self.rest)
        m = (x * C - 2 * y * B + z * A) / D / 2
        r = np.sqrt(np.maximum(m * m - np.maximum(x * z - y * y, 0) / D, 0))
        side = np.where((G.cross(a, b) * self.out[t]).sum(-1) < 0, -1, 1)
        return np.sqrt(m + r), np.sqrt(np.maximum(m - r, 0)) * side

    def edges(self, t, P=None):
        """(..., triangles, 3) the most each of their edges is ever stretched."""
        P = self.X[self.T[t]] if P is None else P
        l = np.sqrt(((P - np.roll(P, -1, -3)) ** 2).sum(-1).max(-1))
        V = self.V[self.T[t]]
        return l / np.linalg.norm(V - np.roll(V, -1, 1), axis=2)

    def bent(self, e, P=None):
        """(edges, poses) how far the skin along each edge is turned from how it lies at rest. P: the edges' four spots
        (edges, 4, poses, 3), or as they are now."""
        d = _angle(self.X[self.folds[e]] if P is None else P) - self.lies[e]
        return np.abs((d + np.pi) % (2 * np.pi) - np.pi)

    def worst(self, big, small):
        """(..., triangles, clips) how many times each is ever stretched or squashed in each clip, whichever is more."""
        x = np.maximum(big, 1 / np.maximum(np.abs(small), LEAST))
        return np.stack([x[..., k].max(-1) for k in self.sets], -1)

    def cost(self, t, P=None):
        """(..., triangles) how far past FINE each goes, its worst poses above all; without end past its wall or with an edge past its own."""
        big, small = self.stretch(t, P)
        past = (np.maximum(np.log(np.maximum(big, 1) / FINE[1]), 0) + np.maximum(np.log(FINE[0] / np.maximum(small, LEAST)), 0)
                + np.maximum(LEAST - small, 0))
        c = np.sqrt((past ** 4).sum(-1)) + SPREAD * self.size[t] * (past @ self.share)
        over = (self.worst(big, small) > self.wall[t]).any(-1) | (self.edges(t, P) > self.long[t] + 1e-9).any(-1)
        return np.where(over, np.inf, c)

    def _stay(self, v, x):
        return self.stay[v] * ((x - self.first[v]) ** 2).sum(-1).mean(-1)

    def _best(self, v, step, cost):
        """The best single step of weight at a spot: what it gains, and the spot's new weights."""
        w, new = self.W[v], []
        have = np.where(w > 0)[0]
        for a in have:
            all_ = w[a] - step < TINY
            for b in np.where(self.allow[v])[0]:
                if a != b and (w[b] > 0 or len(have) < self.most or all_):
                    x = w.copy()
                    x[b] += w[a] if all_ else step
                    x[a] = 0 if all_ else w[a] - step
                    new.append(x)
        if not new:
            return 0.0, w
        t, x = self.round[v], np.einsum("fja,mj->mfa", self.at[v], np.array(new), optimize=True)
        P = np.repeat(self.X[self.T[t]][None], len(new), 0)
        i, k = np.where(self.T[t] == v)
        P[:, i, k] = x[:, None]
        c = self.cost(t, P).sum(1) + self._stay(v, x)
        now, e = cost[t].sum() + self._stay(v, self.X[v]), self.about[v]
        P, k = self.X[self.folds[e]], self.folds[e] == v
        for m in np.argsort(c, kind="stable"):
            if c[m] >= now:
                break
            P[k] = x[m]
            if (self.bent(e, P) <= self.give[e] + 1e-9).all():
                return now - c[m], new[m]
        return 0.0, w

    def mend(self, seed) -> bool:
        """Mends one triangle with the skin next to it; False when that would bury skin, and all is as it was."""
        near = np.isin(self.T, self.T[seed][self.free[self.T[seed]]]).any(1)
        spots = np.unique(self.T[near])
        spots = spots[self.free[spots]]                                         # those that may move
        ring = np.where(np.isin(self.T, spots).any(1))[0]
        W, X = self.W[spots].copy(), self.X[spots].copy()
        cost = np.zeros(len(self.T))
        cost[ring] = self.cost(ring)
        least = 1e-3 * cost[ring].sum()
        for step in STEPS:
            best = {v: self._best(v, step, cost) for v in spots}
            for _ in range(60):
                v = max(best, key=lambda u: best[u][0])
                if best[v][0] < least:
                    break
                self.W[v] = best[v][1]
                self.X[v] = np.einsum("fja,j->fa", self.at[v], self.W[v])
                t = self.round[v]
                cost[t] = self.cost(t)
                best.update({u: self._best(u, step, cost) for u in np.intersect1d(self.T[t], spots)})
        moved = spots[(self.W[spots] != W).any(1)]
        if not len(moved):
            return True
        k = self._beside(np.isin(self.T, moved).any(1))
        now = self.buried(k)
        more = (now - self.under[:, k]).sum(1)
        room = self.first_under + np.r_[[ROOM[0]] * (len(more) - 1), ROOM[1]] * self.h ** 2 - self.under.sum(1)
        if (more > np.maximum(room, 1e-12)).any():
            self.W[spots], self.X[spots] = W, X
            return False
        self.under[:, k] = now
        return True

    def _beside(self, those):
        """These triangles and all that ever come near them: a leg against the flank."""
        c, out = self.X[self.T].mean(1), those.copy()
        for f in range(c.shape[1]):
            out |= np.isfinite(cKDTree(c[those, f]).query(c[:, f], distance_upper_bound=BESIDE * self.h)[0])
        return np.where(out)[0]

    def buried(self, t):
        """(clips, triangles) how much of each of these is inside the body, in the clip's mean pose."""
        L, out = copy.copy(self.look), np.zeros((len(self.sets), len(self.T)))
        k = np.isin(L.look, t)
        L.look, L.rest = L.look[k], L.rest[k]
        if k.any():
            f, tri, *_ = L.find(self.X.transpose(1, 0, 2))
            clip = np.searchsorted([s.stop for s in self.sets], f, "right")
            np.add.at(out, (clip, tri), L.area[tri] * self.share[f] / len(AT))
        return out[:, t]

    def bad(self):
        """The triangles that need it, worst first."""
        t = np.where(self.free[self.T].any(1))[0]
        big, small = self.stretch(t)
        f = np.maximum(big.max(1) / BAD[1], BAD[0] / np.maximum(np.abs(small).min(1), LEAST))
        o = np.argsort(-f, kind="stable")
        return t[o[f[o] > 1]]

    def run(self) -> dict:
        """Every bad triangle once; one that another's mend has put right is passed over."""
        self.under = self.buried(np.arange(len(self.T)))
        self.first_under = self.under.sum(1)
        todo, back = self.bad(), 0
        for t in todo[:MOST]:
            if t in self.bad():
                back += not self.mend(t)
        w = self.W[self.free].round(5)
        self.W[self.free] = w / w.sum(1, keepdims=True)
        return dict(bad_triangles=len(todo), still_bad=len(self.bad()), taken_back=back)
