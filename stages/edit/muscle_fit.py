"""Skin weights on the bones there are, at most four a spot, whose plain engine blend comes as near a wanted skin as it
can in every pose at once.

Three wishes are weighed together, all of them on the skin the weights really give, so nothing is lost in a later bake:
stay on the wanted surface (sliding along it is cheap), keep the skin's own shape (an as-rigid-as-possible sheet;
Sorkine and Alexa, "As-Rigid-As-Possible Surface Modeling", 2007), and do not go into the body. A plain blend is a
straight sum of the weights, so spot by spot this is a small least-squares problem with weights that are never negative
and sum to 1; spots that do not touch are solved together, sweep after sweep.
"""
from __future__ import annotations

import numpy as np

import muscle_geom as G


def blend(V, W, pos, Pw, R):
    """The engine's skin: (F, spots, 3)."""
    X = np.zeros((len(Pw), len(V), 3))
    for j in np.where(W.max(0) > 0)[0]:
        k = np.where(W[:, j] > 0)[0]
        X[:, k] += W[k, j][None, :, None] * (np.einsum("fab,vb->fva", R[:, j], V[k] - pos[j]) + Pw[:, None, j])
    return X


def simplex(w, mask):
    """Each row moved the least it can be to be >= 0, 0 outside mask, and sum to 1."""
    v = np.where(mask, w, -np.inf)
    s = -np.sort(-v, 1)
    s = np.where(np.isfinite(s), s, -1e9)
    c = np.cumsum(s, 1) - 1
    k = np.arange(1, w.shape[1] + 1)
    n = (s - c / k > 0).sum(1)
    n = np.maximum(n, 1)
    th = c[np.arange(len(w)), n - 1] / n
    return np.where(mask, np.maximum(w - th[:, None], 0), 0)


def descend(A, g, w, mask, steps):
    """min w.A.w/2 - g.w on the simplex for many small problems at once (accelerated projected gradient)."""
    L = np.maximum(np.abs(A).sum(2).max(1), 1e-12)[:, None]
    y, t, x = w, 1.0, w
    for _ in range(steps):
        new = simplex(y - (np.einsum("vab,vb->va", A, y) - g) / L, mask)
        t2 = (1 + np.sqrt(1 + 4 * t * t)) / 2
        back = ((y - new) * (new - x)).sum(1, keepdims=True) > 0            # start again where it overshoots
        y = np.where(back, new, new + (t - 1) / t2 * (new - x))
        x, t = new, t2
    return x


def choose(A, g, w, may, most, steps):
    """The best `most` bones of those each small problem may take, and their weights: the bone whose loss costs the least
    goes first, the others making up for it, and at the end any one of those left is changed for a better one outside."""
    n, K = w.shape
    who = np.arange(n)
    mask = may.copy()

    def tried(masks):
        """(C, n) the cost of each of C choices, and its weights."""
        C = len(masks)
        m = masks.reshape(-1, K)
        x = simplex(np.where(m, np.tile(w, (C, 1)), 0), m)
        x = descend(np.tile(A, (C, 1, 1)), np.tile(g, (C, 1)), x, m, 3 * steps).reshape(C, n, K)
        return 0.5 * np.einsum("cna,nab,cnb->cn", x, A, x) - np.einsum("na,cna->cn", g, x), x

    w = descend(A, g, w, mask, 3 * steps)
    while (mask.sum(1) > most).any():
        less = np.repeat(mask[None], K, 0)
        less[np.arange(K), :, np.arange(K)] = False
        cost, x = tried(less)
        cost[~mask.T] = np.inf
        k = cost.argmin(0)
        over = mask.sum(1) > most
        mask[over] = less[k[over], over]
        w[over] = x[k[over], over]
    for _ in range(2):
        now = 0.5 * np.einsum("na,nab,nb->n", w, A, w) - (g * w).sum(1)
        swap, ok = [], []
        for a in range(K):
            for b in range(K):
                if a != b:
                    m = mask.copy()
                    m[:, a], m[:, b] = False, True
                    swap.append(m), ok.append(mask[:, a] & ~mask[:, b] & may[:, b])
        cost, x = tried(np.array(swap))
        cost[~np.array(ok)] = np.inf
        k = cost.argmin(0)
        better = cost[k, who] < now - 1e-9 * np.abs(now)
        mask[better] = np.array(swap)[k[better], better]
        w[better] = x[k[better], better]
        if not better.any():
            break
    return w, mask


def colours(n, E, free):
    """Free spots in groups that share no edge."""
    nb = [[] for _ in range(n)]
    for a, b in E:
        nb[a].append(b), nb[b].append(a)
    col = np.full(n, -1)
    for v in np.where(free)[0]:
        used = {col[u] for u in nb[v]}
        col[v] = next(c for c in range(n) if c not in used)
    return [np.where(col == c)[0] for c in range(col.max() + 1)]


class Fit:
    sharp, turned = 2.0, 6.0
    limit = 0.0          # how hard an edge is pulled back once it is shorter or longer than `within` of its rest length
    within = (0.75, 1.3)

    def __init__(self, V, T, L, area, pos, Pw, R, W0, free, allow, weight, keep=1.0):
        """L, area: the mesh's cotangent stiffness and area a spot. W0: weights to start from and to keep where not free.
        allow: (spots, J) the bones each spot may take. weight: (F,) how much each pose counts.
        keep: how much harder than the rest each spot is pulled to the weights it starts from, one number or one a spot."""
        self.V, self.T, self.pos, self.Pw, self.R, self.free = V, T, pos, Pw, R, free
        self.om = weight / weight.sum()
        C = L.tocoo()
        m = C.row != C.col                               # an edge between two flat triangles asks nothing of the sheet, but may
        self.I, self.J, self.c = C.row[m], C.col[m], np.clip(-C.data[m], 0.0, 3.0)      # not be stretched either (limit)
        by = {}
        for t, (a, b, c) in enumerate(T):
            for e in ((a, b), (b, c), (c, a)):
                by.setdefault((min(e), max(e)), []).append(t)
        self.beside = np.array([(k * 2)[:2] for k in (by[min(a, b), max(a, b)] for a, b in zip(self.I, self.J))])
        self.area = area / area[free].mean()
        self.unit = float(np.mean(np.linalg.norm(V[self.I] - V[self.J], axis=1) ** 2))
        self.deg = np.bincount(self.I, self.c, len(V))
        self.K = int(allow[free].sum(1).max())
        self.idx = np.zeros((len(V), self.K), int)
        self.mask = np.zeros((len(V), self.K), bool)
        for v in np.where(free)[0]:
            k = np.where(allow[v])[0]
            self.idx[v, :len(k)], self.mask[v, :len(k)] = k, True
        self.may = self.mask.copy()
        self.w = np.take_along_axis(W0, self.idx, 1) * self.mask
        s = self.w.sum(1, keepdims=True)
        self.w = np.where(s > 1e-6, self.w / np.maximum(s, 1e-9), self.mask / np.maximum(self.mask.sum(1, keepdims=True), 1))
        self.prior = self.w.copy()
        self.keep = np.broadcast_to(np.asarray(keep, float), (len(V),))
        self.W0 = W0
        self.X = blend(V, W0, pos, Pw, R)
        self.F = len(Pw)
        # where each bone alone would carry each free spot
        self.at = np.full(len(V), -1)
        fv = np.where(free)[0]
        self.at[fv] = np.arange(len(fv))
        ix = self.idx[fv]
        self.B = (np.einsum("fvkab,vkb->fvka", R[:, ix], V[fv][:, None] - pos[ix]) + Pw[:, ix]).transpose(1, 0, 2, 3)   # v,F,K,3
        self.groups = colours(len(V), np.c_[self.I, self.J], free)
        self.nb = [[np.where(self.I == v)[0] for v in g] for g in self.groups]
        self.hits = None
        self._place(fv)

    def _place(self, v):
        self.X[:, v] = np.einsum("vfka,vk->fva", self.B[self.at[v]], self.w[v])

    def turns(self):
        """The turn nearest what each spot's edges did, in every pose."""
        e0, e = self.V[self.I] - self.V[self.J], self.X[:, self.I] - self.X[:, self.J]
        S = np.zeros((len(self.V), self.F, 3, 3))
        np.add.at(S, self.I, (self.c[None, :, None, None] * e[..., :, None] * e0[None, :, None, :]).transpose(1, 0, 2, 3))
        self.q, Rv = G.nearest_turn(S.transpose(1, 0, 2, 3) / self.unit, getattr(self, "q", None), 12 if not hasattr(self, "q") else 3)
        self.Rv = Rv
        self.want = 0.5 * np.einsum("feab,eb->fea", Rv[:, self.I] + Rv[:, self.J], e0)

    def strain(self):
        """How much more each edge counts in each pose the further it is from its own length: a few very long or very short
        edges are what the eye sees, many slightly changed ones are not."""
        e0 = np.linalg.norm(self.V[self.I] - self.V[self.J], axis=1)
        k = np.linalg.norm(self.X[:, self.I] - self.X[:, self.J], axis=2) / np.maximum(e0, 1e-9)
        k = np.maximum(k, 1 / np.maximum(k, 0.2))
        out = 1 + self.sharp * np.clip((k - 1.15) / 0.35, 0, 3) ** 2
        # and every edge of a triangle about to turn over against the skin round it
        n0 = G.cross(self.V[self.T[:, 1]] - self.V[self.T[:, 0]], self.V[self.T[:, 2]] - self.V[self.T[:, 0]])
        n = G.cross(self.X[:, self.T[:, 1]] - self.X[:, self.T[:, 0]], self.X[:, self.T[:, 2]] - self.X[:, self.T[:, 0]])
        r = np.einsum("ftab,tb->fta", self.Rv[:, self.T].mean(2), n0)
        c = (n * r).sum(2) / np.maximum(np.linalg.norm(n, axis=2) * np.linalg.norm(r, axis=2), 1e-15)
        turned = self.turned * np.clip(0.4 - c, 0, 1.4)
        return out + turned[:, self.beside[:, 0]] + turned[:, self.beside[:, 1]]

    def limited(self, ce):
        """The edges' pull with one more: an edge outside `within` is pulled back to the nearest length inside it, whichever
        way it points now. It counts by the share of its own length, so a short edge's stretch weighs as much as a long one's."""
        e = self.X[:, self.I] - self.X[:, self.J]
        l0 = np.linalg.norm(self.V[self.I] - self.V[self.J], axis=1)
        l = np.maximum(np.linalg.norm(e, axis=2), 1e-9)
        to = np.clip(l, self.within[0] * l0, self.within[1] * l0)
        k = self.limit * np.minimum(self.unit / np.maximum(l0, 1e-9) ** 2, 6.0) * (to != l)
        self.want = (ce[..., None] * self.want + (k * to / l)[..., None] * e) / np.maximum(ce + k, 1e-12)[..., None]
        return ce + k

    def sweep(self, goal, normal, on, slide, hold, sweeps, steps=12, most=None):
        """goal: (F, spots, 3) the wanted skin, normal: its outside there, on: (F, spots) how much each spot is held to it,
        slide: the share of that left along the surface, one number or one a spot, hold: how much the first weights are kept.
        steps: of each small problem. most: bring each spot down to that many bones on the way, by what each costs."""
        om = self.om[None, :, None]
        slide = np.broadcast_to(slide, (len(self.V),))
        for _ in range(sweeps):
            self.turns()
            hit = self._active()
            ce = self.c[None] * self.strain()
            if self.limit:
                ce = self.limited(ce)
            deg = np.zeros((len(self.V), self.F))
            np.add.at(deg, self.I, ce.T)
            for g, nb in zip(self.groups, self.nb):
                B = self.B[self.at[g]]                                # v,F,K,3
                x0 = self.X[:, g].transpose(1, 0, 2)
                B = B - x0[:, :, None]                                # about where the spot is now: well scaled
                n = np.concatenate(nb)
                who = np.repeat(np.arange(len(g)), [len(k) for k in nb])
                r = np.zeros((len(g), self.F, 3))
                np.add.at(r, who, (ce[:, n, None] * (self.X[:, self.J[n]] + self.want[:, n] - self.X[:, self.I[n]])).transpose(1, 0, 2))
                a = (on[:, g] * self.area[g]).T[:, :, None]
                s = slide[g][:, None, None]
                d = goal[:, g].transpose(1, 0, 2) - x0
                N = normal[:, g].transpose(1, 0, 2)
                Bn = np.einsum("vfka,vfa->vfk", B, N)
                dn = np.einsum("vfa,vfa->vf", d, N)
                r = (r + a * s * d) * om
                t = (deg[g][:, :, None] + a * s) * om
                A = np.einsum("vfka,vfla->vkl", B * t[..., None], B, optimize=True)
                A += np.einsum("vfk,vfl->vkl", Bn * (a * (1 - s) * om), Bn, optimize=True)
                b = np.einsum("vfka,vfa->vk", B, r, optimize=True) + np.einsum("vfk,vf->vk", Bn * (a * (1 - s) * om), dn, optimize=True)
                if hit is not None:
                    self._press(g, hit, B, A, b)
                e = (hold * self.unit * self.keep[g])[:, None]
                A += e[:, :, None] * np.eye(self.K)
                b += e * self.prior[g]
                if most:
                    self.w[g], self.mask[g] = choose(A, b, self.w[g], self.may[g], most, steps)
                else:
                    self.w[g] = descend(A, b, self.w[g], self.mask[g], steps)
                self._place(g)

    def contacts(self, found, stiff, gap):
        """Places found inside the body (contact.Finder.find) stay remembered: from now on each is kept outside."""
        f, t, at, t2, at2, n, _ = found
        new = (f, np.c_[self.T[t], self.T[t2]], np.c_[at, -at2], n, np.full(len(f), gap))
        self.hits = new if self.hits is None else tuple(np.concatenate([a, b]) for a, b in zip(self.hits, new))
        if len(self.hits[0]):          # one place found again and again counts once, newest way out first
            key = np.c_[self.hits[0], self.hits[1][:, :3], (self.hits[2][:, :3] * 100).round().astype(int)][::-1]
            k = len(key) - 1 - np.unique(key, axis=0, return_index=True)[1]
            self.hits = tuple(a[np.sort(k)] for a in self.hits)
        self.stiff = stiff

    def _active(self):
        if self.hits is None or not len(self.hits[0]):
            return None
        f, v, at, n, gap = self.hits
        d = np.einsum("hc,hci,hi->h", at, self.X[f[:, None], v], n)
        k = np.where(d < gap)[0]
        return (f[k], v[k], at[k], n[k], gap[k]) if len(k) else None

    def _press(self, g, hit, B, A, b):
        f, v, at, n, gap = hit
        row = np.full(len(self.V), -1)
        row[g] = np.arange(len(g))
        h, c = np.where(row[v] >= 0)
        if not len(h):
            return
        r = row[v[h, c]]
        now = np.einsum("hc,hci,hi->h", at, self.X[f[:, None], v], n)[h]
        k = at[h, c][:, None] * np.einsum("hka,ha->hk", B[r, f[h]], n[h])
        s = self.stiff * self.om[f[h]]
        np.add.at(A, r, s[:, None, None] * k[:, :, None] * k[:, None, :])
        np.add.at(b, r, (s * (gap[h] - now))[:, None] * k)

    def weights(self):
        W = self.W0.copy()
        fv = np.where(self.free)[0]
        W[fv] = 0
        w = np.where(self.w[fv] < 0.004, 0, self.w[fv]).round(5)
        np.add.at(W, (fv[:, None], self.idx[fv]), w / w.sum(1, keepdims=True))
        return W
