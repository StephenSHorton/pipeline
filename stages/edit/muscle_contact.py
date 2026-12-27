"""Where a skin has gone into the body: which places on it are buried, and where the nearest way out is."""
from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix
from scipy.spatial import cKDTree

import muscle_geom as G

# places looked at on each triangle, as shares of its corners
AT = np.array([[1 / 3, 1 / 3, 1 / 3], [.7, .15, .15], [.15, .7, .15], [.15, .15, .7], [.08, .46, .46], [.46, .08, .46],
               [.46, .46, .08]])


class Finder:
    """For one mesh: remembers what lies next to what at rest and what is buried there already."""

    def __init__(self, V, T, region, height, near: float = 0.055, reach: float = 0.09):
        """region: triangles to look at. near: how close at rest (share of the height) two triangles count as one piece
        of skin when they share a corner's neighbour. reach: how deep a way out is looked for."""
        self.V, self.T, self.h = V, T, height
        self.look = np.where(region)[0]
        t = np.repeat(np.arange(len(T)), 3)
        A = csr_matrix((np.ones(len(t), np.int32), (t, T.ravel())), shape=(len(T), len(V)))
        ring = (A @ A.T).tocsr()                                       # triangles sharing a corner
        two = (ring @ ring).tocoo()                                    # and their neighbours, when close at rest too
        c = V[T].mean(1)
        k = np.linalg.norm(c[two.row] - c[two.col], axis=1) < near * height
        ring = ring.tocoo()
        self.own = np.unique(np.r_[ring.row.astype(np.int64) * len(T) + ring.col, two.row[k].astype(np.int64) * len(T) + two.col[k]])
        self.reach = reach * height
        n0 = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
        self.area = np.linalg.norm(n0, axis=1) / 2
        s, _ = self._places(V)
        self.rest = G.winding(s.reshape(-1, 3), V[T]).reshape(-1, len(AT)) > 0.5

    def _places(self, x):
        P = x[self.T]
        n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        return np.einsum("kc,tci->tki", AT, P[self.look]) + 1.5e-3 * self.h * n[self.look, None], n

    def find(self, X, sure=True):
        """X: (F, spots, 3). For every buried place: pose, triangle, shares of its corners, the triangle whose outside is
        the nearest way out, shares of the point there, that triangle's normal, and how deep. sure:
        count only what the winding number says is inside (exact and slower)."""
        parts = [p for p in G.shared(lambda k: self._find(X, k, sure), len(X), 12) if p is not None]
        if not parts:
            z = np.zeros(0, int)
            return z, z, np.zeros((0, 3)), z, np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0)
        return tuple(np.concatenate(l) for l in zip(*parts))

    def _find(self, X, poses, sure):
        out = [[] for _ in range(7)]
        T, K = self.T, 14
        most = min(80, len(T))
        for f in range(poses.start, poses.stop):
            x = X[f]
            s, n = self._places(x)
            tri = x[T]
            c = tri.mean(1)
            r = np.sqrt(((tri - c[:, None]) ** 2).sum(2).max(1))
            # the 14 triangles nearest each looked at one, by their edges, that are not its own piece of skin
            d, k = cKDTree(c).query(c[self.look], most)
            d = d - r[k] - r[self.look, None]
            d[_among(self.look[:, None].astype(np.int64) * len(T) + k, self.own)] = np.inf
            if most > K:
                o = np.argpartition(d, K, 1)[:, :K]
                d, k = np.take_along_axis(d, o, 1), np.take_along_axis(k, o, 1)
            a, b = np.where(d < 0.02 * self.h)
            if not len(a):
                continue
            t2 = k[a, b]
            p = s[a].reshape(-1, 3)
            tt = np.repeat(t2, len(AT))
            who = (a[:, None] * len(AT) + np.arange(len(AT))).ravel()
            under = np.einsum("ij,ij->i", p - tri[tt, 0], n[tt])         # below the triangle's plane, and not too deep
            i = np.where((under < 0) & (under > -self.reach))[0]
            if not len(i):
                continue
            p, tt, who = p[i], tt[i], who[i]
            q, bary = closest(p, tri[tt])
            dist = np.linalg.norm(p - q, axis=1)
            score = np.where(dist < self.reach, dist, np.inf)
            o = np.lexsort((score, who))
            first = o[np.unique(who[o], return_index=True)[1]]
            first = first[np.isfinite(score[first]) & ~self.rest.ravel()[who[first]]]
            if not len(first):
                continue
            # from skin that is really buried the way out leads away from its own body, not back through it
            a_ = who[first] // len(AT)
            first = first[((q[first] - p[first]) * n[self.look[a_]]).sum(1) > -0.35 * dist[first]]
            if not len(first):
                continue
            if sure:
                first = first[G.winding(p[first], tri) > 0.5]
            w = who[first]
            for l, v in zip(out, (np.full(len(first), f), self.look[w // len(AT)], AT[w % len(AT)], tt[first], bary[first],
                                  n[tt[first]], dist[first])):
                l.append(v)
        return tuple(np.concatenate(l) for l in out) if out[0] else None

    def apart(self, X, gap, share=0.6):
        """(F, spots, 3) how far to move each spot so that buried skin and the skin it is under come apart: half each."""
        f, t, at, t2, at2, n, d = self.find(X, sure=False)
        out, top = np.zeros(X.shape), np.zeros(X.shape[:2])
        step = share * (d + gap)[:, None] * n / 2
        for k in range(3):
            for tri, w, s in ((t, at, 1), (t2, at2, -1)):
                np.add.at(out, (f, self.T[tri, k]), s * w[:, k, None] ** 2 * step)
                np.add.at(top, (f, self.T[tri, k]), w[:, k] ** 2)
        return out / np.maximum(top, 0.3)[:, :, None]

    def buried(self, found, F):
        """(F,) how much skin is buried in each pose, in the model's square units."""
        return np.bincount(found[0], self.area[found[1]] / len(AT), F)


def _among(keys, those):
    """Which keys are in the sorted list."""
    i = np.minimum(np.searchsorted(those, keys), len(those) - 1)
    return those[i] == keys


def closest(p, tri):
    """The point of each triangle nearest each point, and its shares of the corners (Ericson, "Real-Time Collision
    Detection", 2005, 5.1.5, done for all at once)."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    dot = lambda u, v: np.einsum("ij,ij->i", u, v)
    ab, ac, ap = b - a, c - a, p - a
    d00, d01, d11, d20, d21 = dot(ab, ab), dot(ab, ac), dot(ac, ac), dot(ap, ab), dot(ap, ac)
    den = np.maximum(d00 * d11 - d01 * d01, 1e-18)
    v, w = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
    best = np.stack([1 - v - w, v, w], 1)
    inside = (best >= 0).all(1)
    far = np.full(len(p), np.inf)
    edge = np.zeros_like(best)
    for i, j in ((0, 1), (1, 2), (2, 0)):
        e = tri[:, j] - tri[:, i]
        t = np.clip(dot(p - tri[:, i], e) / np.maximum(dot(e, e), 1e-18), 0, 1)
        d = np.linalg.norm(p - tri[:, i] - t[:, None] * e, axis=1)
        m = d < far
        far[m] = d[m]
        edge[m] = 0
        edge[m, i], edge[m, j] = 1 - t[m], t[m]
    best = np.where(inside[:, None], best, edge)
    return np.einsum("ic,icj->ij", best, tri), best
