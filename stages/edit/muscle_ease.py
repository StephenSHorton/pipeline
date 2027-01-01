"""The last stage of the skin: every triangle's own width, looked after in every clip at once.

The fit (muscle_fit.py) pulls the skin towards a surface and holds edges, and the mends (muscle_mend.py) put single triangles right one after
another, both at a few moments of the big moves. But where a thigh swings far back, a whole field of skin between belly and shin has to give way
together, and no mend of one triangle finds that. Here all weights move at once, downhill on what is measured in the end: each triangle's two
stretches, over the walk, the trot and moments of every move, the worst moments of each clip above all.

Few crushed triangles can be won by skin that does not follow its bone: a hoof that stays straight while its bones fold crushes nothing. So the
skin is free only for a little way from where it was, the lower legs' less than the rest, and each further step costs more. What moves, moves
with its neighbours, or it costs a dent. In the walk, the trot and the fixed poses no triangle may go past what it was, or past what does not show.
No bones, no triangles and no keys are added (docs/decisions.md D87). No chance and no clock in it: the same input gives the same weights.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import minimize
from scipy.sparse import csr_matrix

import muscle_geom as G

RUIN = (0.45, 1.7)       # a triangle stretched past these in some moment is pulled back: a little inside what counts as ruined (muscle_geom.RUINED)
PAST = (0.42, 1.8)       # and past these it costs at once, and not only by the square: many triangles a little narrow are better than one that is ruined
AT_ONCE = 2.0            # this much of it,
SOON = 0.05              # and that begins gently, over this much further stretch: a cost with corners in it is not gone down to its bottom
SEEN = (0.72, 1.4)       # and skin past these costs by its area: a little inside what counts as badly stretched (.67 and 1.5)
AREA = 400.0             # how much that counts beside the ruined triangles
CALM = (0.6, 1.55)       # in the walk and the trot no triangle may go past these, or past what it was,
STILL = (0.36, 1.95)     # and in the fixed poses past these
WALL = (8.0, 0.3)        # what a step past that costs, squared and at once
TURNED = (0.3, 0.1)      # how much a triangle costs that is turned over, or about to be (its share still facing out)
NORM = 2                 # a triangle's moments in a clip count by the root of the sum of this power: the worst most, but not alone
GAITS = 8.0              # how much more a triangle counts in the walk and the trot than in a move
STAY = (30.0, 2.0)       # how much it costs skin to leave its place in the walk and the trot, and in the moves (shares of the height, squared)
ROOM = (0.005, 0.025, 0.05)     # how far it may go for that little: in the walk and the trot; in the moves, a lower leg's skin; and the rest
FAR = 60.0               # how many times more each step past that costs
TIED = 20.0              # and how many times more all of it the outer skin of a fore leg, which goes with the leg (docs/decisions.md D62)
THICK = (0.9, 3000.0)    # what it costs skin of a leg to lie nearer its own bone than this share of what it does at rest, and nearer than it was: a leg
                         # is not to be had narrower for a wider triangle, and its bones need the room (docs/decisions.md D61)
DENT = 45.0              # and how much more where the skin beside it does not come along
EVERY = (2, 3)           # every second key of the walk and the trot is looked at, every third of a move
STEPS = (300, 40, 50)    # rough steps with every bone a spot may take, then between one bone less and the next, and with just those it keeps;
FINE = 300               # and then so many fine ones, to the bottom
RATE = 0.02              # how far one rough step goes at first; next to nothing at the end
TINY = 0.004             # a bone with less weight than this is let go


def around(T, has, rings):
    """(spots, bones) what each spot has, and what the skin `rings` spots round it has."""
    for _ in range(rings):
        more, any_ = has.copy(), has[T].any(1)
        for a in range(3):
            np.logical_or.at(more, T[:, a], any_)
        has = more
    return has


class Ease:
    def __init__(self, V, T, height, pos, gaits, moves, fixed, W, free, allow, lower=None, tied=None, core=None, most=4):
        """gaits, moves, fixed: lists of (joint places, turns as matrices): clips that are held, clips that are eased, and poses in which only
        what gets worse counts. W: the weights to begin from, kept where not free. allow: (spots, bones) which each may take besides its own.
        lower: (spots,) the lower legs' skin. tied: (spots,) how much each is the outer skin of a fore leg.
        core: (spots,) the bone each lies round, -1 for none, and (spots, 3) which way is out from it."""
        self.T, self.W, self.free, self.most = T, W, free, most
        V = V / height
        sets = [(P[::k], r[::k]) for c, k in ((gaits, EVERY[0]), (moves, EVERY[1]), (fixed, 1)) for P, r in c]
        kind = np.repeat([0, 1, 2], [len(gaits), len(moves), len(fixed)])
        n, F = len(V), [len(P) for P, _ in sets]
        Pw, R = np.concatenate([P for P, _ in sets]) / height, np.concatenate([r for _, r in sets])
        of = np.repeat(np.arange(len(sets)), F)
        self.ends = np.r_[0, np.cumsum(F)]
        gait, still = kind[of] == 0, kind[of] == 2
        # each spot's own few bones, and where each of them alone carries it
        allow = np.where(free[:, None], allow | (W > 0), W > 0)
        K = int(allow.sum(1).max())
        self.idx = np.argsort(~allow, 1, kind="stable")[:, :K]
        self.may = np.take_along_axis(allow, self.idx, 1)
        self.at = (np.einsum("fvkab,vkb->vkfa", R[:, self.idx], V[:, None] - pos[self.idx] / height, optimize=True)
                   + Pw[:, self.idx].transpose(1, 2, 0, 3)).reshape(n, K, -1)
        self.w0 = np.take_along_axis(W, self.idx, 1)
        self.X0 = self.blend(self.w0)
        a, b = V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]
        N = G.cross(a, b)
        self.rest = (a * a).sum(1), (a * b).sum(1), (b * b).sum(1), np.maximum((N * N).sum(1), 1e-18)
        self.N, self.R = N, R
        size = np.sqrt(self.rest[3])
        each = 1 / np.bincount(of)[of] / len(sets)                           # every clip counts the same, however long
        self.seen = AREA * (size / size.sum())[:, None] * each * np.where(gait, GAITS, ~still)
        self.more, self.own = np.where(kind == 0, GAITS, 1.0), ~still
        big, small = self._widths(self.X0)[:2]
        self.hi = np.where(gait, np.maximum(big, np.log(CALM[1])), np.where(still, np.maximum(big, np.log(STILL[1])), np.inf))
        self.lo = np.where(gait, np.minimum(small, np.log(CALM[0])), np.where(still, np.minimum(small, np.log(STILL[0])), -np.inf))
        lower, tied = np.zeros(n, bool) if lower is None else lower, np.zeros(n) if tied is None else tied
        self.stay = np.where(gait, *STAY) / len(of) * (1 + (TIED - 1) * tied[:, None])
        self.room = np.where(gait, ROOM[0], np.where(lower, ROOM[1], ROOM[2])[:, None])
        self.over, self.out, self.deep = np.zeros(0, int), None, None
        if core is not None and (core[0] >= 0).any():                        # how far out from its bone each may not come in past
            self.over = v = np.where(core[0] >= 0)[0]
            b, out = core[0][v], core[1][v]
            self.out = np.einsum("fvab,vb->vfa", R[:, b], out)
            self.joint = Pw[:, b].transpose(1, 0, 2)
            self.deep = np.minimum(THICK[0] * ((V[v] - pos[b] / height) * out).sum(1)[:, None], self._height(self.X0))
        self.gather = csr_matrix((np.ones(3 * len(T)), (T.T.ravel(), np.arange(3 * len(T)))), shape=(n, 3 * len(T)))
        E = np.unique(np.sort(np.concatenate([T[:, :2], T[:, 1:], T[:, [0, 2]]]), 1), axis=0)
        A = csr_matrix((np.r_[np.ones(len(E)), -np.ones(len(E))], (np.tile(np.arange(len(E)), 2), E.T.ravel())), shape=(len(E), n))
        self.beside, self.dent = (A.T @ A).tocsr(), np.repeat(DENT * each, 3)

    def blend(self, w):
        """(spots, 3 x poses)"""
        return np.einsum("vkx,vk->vx", self.at, w)

    def _height(self, X):
        """(spots round a bone, poses) how far out from it each is, the way it was at rest."""
        return ((X[self.over].reshape(len(self.over), -1, 3) - self.joint) * self.out).sum(-1)

    def _widths(self, X):
        """(triangles, poses) the logarithms of each one's largest stretch and its smallest, and what their slopes are made of."""
        P = X.reshape(len(X), -1, 3)[self.T]
        a, b = P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]
        x, y, z = (a * a).sum(-1), (a * b).sum(-1), (b * b).sum(-1)
        A, B, C, D = (q[:, None] for q in self.rest)
        m = (x * C - 2 * y * B + z * A) / D / 2
        q = np.maximum(x * z - y * y, 0) / D + 1e-10
        r = np.sqrt(np.maximum(m * m - q, 1e-12))
        p = m + r                                                            # the larger stretch squared; the smaller squared is q / p
        return np.log(p) / 2, np.log(q / p) / 2, a, b, (x, y, z), (m, p, q, r)

    def slope(self, w):
        """(what the skin of these weights costs, its slope for each weight)."""
        X = self.blend(w)
        big, small, a, b, (x, y, z), (m, p, q, r) = self._widths(X)
        A, B, C, D = (v[:, None] for v in self.rest)
        out = np.einsum("tj,fjab,tb->tfa", self._full(w)[self.T].mean(1), self.R, self.N, optimize=True) / D[..., None]
        flat = np.maximum(TURNED[1] - (G.cross(a, b) * out).sum(-1), 0)      # its outside as its bones turn it
        # each limit: what is past it on the wide and the narrow side, what that costs squared, and at once
        e = TURNED[0] * flat ** 2
        gb, gs = np.zeros_like(e), np.zeros_like(e)
        for hi, lo, square, once in ((np.log(RUIN[1]), np.log(RUIN[0]), self.own, 0.0), (np.log(PAST[1]), np.log(PAST[0]), 0.0, AT_ONCE * self.own),
                                     (self.hi, self.lo, *WALL)):
            wide, thin = np.maximum(big - hi, 0), np.maximum(lo - small, 0)
            for past, g, side in ((wide, gb, 1), (thin, gs, -1)):
                e += square * past ** 2 + once * np.where(past < SOON, past ** 2 / (2 * SOON), past - SOON / 2)
                g += side * (2 * square * past + once * np.minimum(past / SOON, 1))
        # over each clip, the moments in which a triangle is worst above all
        top, cost = np.zeros_like(e), 0.0
        for more, k, l in zip(self.more, self.ends, self.ends[1:]):
            each = e[:, k:l] + 1e-12
            worst = each.max(1, keepdims=True)
            all_ = worst * ((each / worst) ** NORM).sum(1, keepdims=True) ** (1 / NORM)
            top[:, k:l] = more * (each / all_) ** (NORM - 1)
            cost += more * float(all_.sum())
        over, under = big - np.log(SEEN[1]), np.log(SEEN[0]) - small
        cost += float((self.seen * (np.maximum(over, 0) + np.maximum(under, 0))).sum())
        gb, gs = top * gb + self.seen * (over > 0), top * gs - self.seen * (under > 0)
        gf = -top * 2 * TURNED[0] * flat
        # back through p and q to the two sides
        gp, gq = (gb - gs) / (2 * p), gs / (2 * q)
        gm, gq = gp * (1 + m / r), gq - gp / (2 * r)
        gx, gy, gz = ((gm * C / 2 + gq * z) / D, (-gm * B - 2 * gq * y) / D, (gm * A / 2 + gq * x) / D)
        ga = (2 * gx)[..., None] * a + gy[..., None] * b + gf[..., None] * G.cross(b, out)
        gb = (2 * gz)[..., None] * b + gy[..., None] * a + gf[..., None] * G.cross(out, a)
        g = self.gather @ np.concatenate([-(ga + gb), ga, gb]).reshape(3 * len(self.T), -1)
        # and how far the skin is from where it was, and from its neighbours
        d = X - self.X0
        far = np.sqrt((d.reshape(len(d), -1, 3) ** 2).sum(-1)) + 1e-12
        past = np.maximum(far - self.room, 0)
        cost += float((self.stay * (far ** 2 + FAR * past ** 2)).sum())
        s, h = d * np.repeat(self.stay * (1 + FAR * past / far), 3, 1), (self.beside @ d) * self.dent
        g += 2 * (s + h)
        if len(self.over):
            thin = np.maximum(self.deep - self._height(X), 0)
            share = THICK[1] / len(self.R)
            cost += share * float((thin ** 2).sum())
            g[self.over] -= 2 * share * (thin[..., None] * self.out).reshape(len(self.over), -1)
        return cost + float((d * h).sum()), np.einsum("vkx,vx->vk", self.at, g)

    def _full(self, w):
        W = np.zeros((len(w), self.W.shape[1]))
        np.put_along_axis(W, self.idx, w, 1)
        return W

    def _spare(self, w):
        """(spots, bones) how far a spot would move without each of its bones, the others making up for it."""
        X = self.blend(w)
        gone = np.stack([((X - self.at[:, k]) ** 2).mean(1) for k in range(w.shape[1])], 1)
        return gone * (w / np.maximum(1 - w, 1e-6)) ** 2

    def run(self, rate=None, start=None) -> tuple[np.ndarray, dict]:
        """The weights, and what they cost before and after. rate: how far the first steps go, RATE when not given. start: the weights to set out
        from, with every bone to choose from again; left out, the ones it was made with."""
        rate, v = rate or RATE, self.free
        may = self.may & v[:, None]
        begin = lambda w: np.sqrt(w + 1e-3) * may                            # a weight is a square over the sum of its spot's: never below 0
        shares = lambda x: np.where(v[:, None], x * x / np.maximum((x * x).sum(1, keepdims=True), 1e-12), self.w0)

        def slope(x):
            w = shares(x)
            cost, g = self.slope(w)
            return cost, 2 * x / np.maximum((x * x).sum(1, keepdims=True), 1e-12) * (g - (g * w).sum(1, keepdims=True)) * may

        x = begin(self.w0 if start is None else np.take_along_axis(start, self.idx, 1))
        m1, m2 = np.zeros_like(x), np.zeros_like(x)                          # Adam (Kingma and Ba, 2015)
        rounds = max(int(may.sum(1).max()) - self.most, 0)
        drops = (STEPS[0] + STEPS[1] * np.arange(rounds)).tolist()
        steps = STEPS[0] + STEPS[1] * rounds + STEPS[2]
        for k in range(steps):
            if k in drops:                                                   # one bone less at every spot that has more than it may keep
                cost = np.where(may, self._spare(shares(x)), np.inf)
                many = np.where(may.sum(1) > self.most + rounds - drops.index(k) - 1)[0]
                may[many, cost[many].argmin(1)] = False
                x, m1, m2 = x * may, m1 * may, m2 * may
            g = slope(x)[1]
            m1, m2 = 0.9 * m1 + 0.1 * g, 0.999 * m2 + 0.001 * g * g
            x = x - rate * (1 - 0.97 * k / steps) * (m1 / (1 - 0.9 ** (k + 1))) / (np.sqrt(m2 / (1 - 0.999 ** (k + 1))) + 1e-8)
        # rough steps jump about near the bottom, and what they leave there are ruined triangles

        def flat(z):
            x = np.zeros(may.shape)
            x[may] = z
            cost, g = slope(x)
            return cost, g[may]

        x = np.zeros(may.shape) if not may.any() else begin(shares(x))
        x[may] = minimize(flat, x[may], jac=True, method="L-BFGS-B", options=dict(maxiter=FINE, maxfun=2 * FINE, maxcor=30)).x
        w = shares(x)
        w = np.where((w < TINY) & v[:, None], 0, w)
        w = np.where(v[:, None], (w / w.sum(1, keepdims=True)).round(5), w)
        w = np.where(v[:, None], w / w.sum(1, keepdims=True), w)
        return self._full(w), dict(cost_before=round(float(self.slope(self.w0)[0]), 2), cost=round(float(self.slope(w)[0]), 2),
                                   poses=len(self.R), spots=int(v.sum()))
