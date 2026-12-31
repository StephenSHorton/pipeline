"""Long thin triangles made better before a skin is fitted to them (docs/decisions.md D80).

A sliver's three edges can keep their lengths while its height goes to nothing or doubles, so a fit that holds edges
cannot hold it. Where two triangles share a sliver's long edge there are two ways out, and neither moves a corner:
  - turn: the edge is laid across the pair the other way. The shape and the paint move only inside the pair, and it is
    done only where they hardly do (FLAT, SLIDE);
  - split: elsewhere, and for the worst only, the edge gets a corner where the sliver's height stands on it. Shape and paint
    stay exactly as they were, for two triangles more. The height is an edge now, which the fit does hold.
No model, CPU only.
"""
from __future__ import annotations

import numpy as np

import shape as SH

THIN = 5.0           # a triangle's long side over the height on it: past this it is turned where it can be,
WORST = 8.0          # and past this split where it cannot (the usual triangle has 2.3 to 2.6)
GAIN = 0.85          # the worst of the new triangles is at most this share as thin as the worst of the old
FLAT = 0.004         # turning moves the surface at most this share of the model's height,
SLIDE = 0.0075       # and the paint along it at most this
FINE = 0.01          # a sliver lower than this share of the model's height is not split: too small to see, and its halves are slivers too
SEAM = 1e-4          # texture points further apart than this are two places: a seam of the paint, left alone
PASSES = 8


def thinness(Q):
    """A triangle's long side over the height on it; Q: (..., 3, 3)."""
    e = np.linalg.norm(Q - Q[..., [1, 2, 0], :], axis=-1).max(-1)
    return e ** 2 / np.maximum(np.linalg.norm(_normal(Q), axis=-1), 1e-15)


def _normal(Q):
    return np.cross(Q[..., 1, :] - Q[..., 0, :], Q[..., 2, :] - Q[..., 0, :])


def _twice(U):
    """Twice the area of a triangle of the texture, with its side."""
    a, b = U[1] - U[0], U[2] - U[0]
    return a[0] * b[1] - a[1] * b[0]


class _Pairs:
    """The model's triangles, each with corners of its own, and which triangles stand at each edge."""

    def __init__(self, m):
        SH.unshare(m)
        t = m.topo()
        self.V, self.T = t["V"], t["T"].copy()
        self.height = float(np.ptp(self.V[:, 1]))
        self.P, self.U, self.src = m.P[m.F].copy(), m.A["TEXCOORD_0"][m.F].copy(), m.src[m.F].copy()
        self.sel = np.array([s["tris"] for s in m.sel.values()], bool).reshape(len(m.sel), len(self.T))
        self.thin = thinness(self.V[self.T])
        self.at = {}
        for i in range(len(self.T)):
            self._note(i)

    def _edges(self, i):
        return [frozenset((int(self.T[i, k]), int(self.T[i, k - 1]))) for k in range(3)]

    def _note(self, i):
        for e in self._edges(i):
            self.at.setdefault(e, set()).add(i)

    def across(self, i):
        """The pair over triangle i's long edge: (i's corners in order a, d, o; the other triangle; its corners in order
        d, a, r), or None at an opening, at a seam of the paint and where more than two triangles meet."""
        Q = self.V[self.T[i]]
        k = int(np.linalg.norm(Q[[1, 2, 0]] - Q, axis=1).argmax())
        here = [k, (k + 1) % 3, (k + 2) % 3]
        a, d = self.T[i, here[:2]]
        other = self.at[frozenset((int(a), int(d)))] - {i}
        if len(other) != 1:
            return None
        u = next(iter(other))
        k = int(np.where(self.T[u] == d)[0][0])
        there = [k, (k + 1) % 3, (k + 2) % 3]
        if self.T[u, there[1]] != a or np.abs(self.U[i, here[:2]] - self.U[u, there[1::-1]]).max() > SEAM:
            return None
        return here, u, there

    def turned(self, i, here, u, there):
        """True when the pair's edge was laid the other way."""
        (a, d, o), r = self.T[i, here], self.T[u, there[2]]
        if frozenset((int(o), int(r))) in self.at or (self.sel[:, i] != self.sel[:, u]).any():
            return False
        four = lambda x: np.array([x[i, here[0]], x[i, here[1]], x[i, here[2]], x[u, there[2]]])     # a, d, o, r
        new = np.array([[0, 3, 2], [3, 1, 2]])
        p, U = self.V[[a, d, o, r]], four(self.U)
        n = _normal(self.V[self.T[[i, u]]]).sum(0)
        if thinness(p[new]).max() > GAIN * self.thin[[i, u]].max() or (_normal(p[new]) @ n <= 0).any():
            return False
        side = _twice(self.U[i])
        if min(_twice(U[k]) * side for k in new) <= 0:
            return False
        # the old edge and the new one cross: how far apart they pass, and how far apart the paint is there
        e, g = p[1] - p[0], p[3] - p[2]
        s, q = np.linalg.lstsq(np.c_[e, -g], p[2] - p[0], rcond=None)[0]
        apart = np.linalg.norm(p[0] + s * e - p[2] - q * g)
        slid = np.linalg.norm(U[0] + s * (U[1] - U[0]) - U[2] - q * (U[3] - U[2]))
        scale = np.sqrt((abs(side) + abs(_twice(self.U[u]))) / np.linalg.norm(_normal(self.V[self.T[[i, u]]]), axis=1).sum())
        if apart > FLAT * self.height or slid > SLIDE * self.height * scale:
            return False
        for t in (i, u):
            for x in self._edges(t):
                self.at[x].discard(t)
                if not self.at[x]:
                    del self.at[x]
        P, src = four(self.P), four(self.src)
        for t, k in zip((i, u), new):
            self.T[t], self.P[t], self.U[t], self.src[t] = np.array([a, d, o, r])[k], P[k], U[k], src[k]
            self.thin[t] = thinness(p[k])
        self._note(i), self._note(u)
        return True

    def halves(self, i, here, u, there):
        """The four triangles of the pair with a corner on its edge, as (from, places, texture points, corners copied), or
        None when they would be little better."""
        a, d, o = self.V[self.T[i, here]]
        s = float((o - a) @ (d - a) / ((d - a) @ (d - a)))
        if not 0 < s < 1:
            return None
        mid = a + s * (d - a)
        if np.linalg.norm(o - mid) < FINE * self.height:
            return None
        if thinness(np.array([[a, mid, o], [mid, d, o]])).max() > GAIN * self.thin[i]:
            return None
        out = []
        for t, c, f in ((i, here, s), (u, there, 1 - s)):
            P, U, src = self.P[t, c], self.U[t, c], self.src[t, c]
            p, q = P[0] + f * (P[1] - P[0]), U[0] + f * (U[1] - U[0])
            out += [(t, [P[0], p, P[2]], [U[0], q, U[2]], src), (t, [p, P[1], P[2]], [q, U[1], U[2]], src)]
        return out


def _pass(m, where, room):
    """(edges turned, edges split, where over the triangles there are now); room: how many triangles may be added."""
    x = _Pairs(m)
    todo = [int(i) for i in np.argsort(-x.thin, kind="stable") if x.thin[i] > THIN and where[i]]
    changed, left, turned = np.zeros(len(x.T), bool), [], 0
    while todo:
        i = todo.pop(0)
        pair = x.across(i) if x.thin[i] > THIN else None
        if pair is None:
            continue
        if x.turned(i, *pair):
            changed[[i, pair[1]]] = True
            turned += 1
            todo += [i, pair[1]]
        else:
            left.append(i)
    keep, new, parent = np.ones(len(x.T), bool), SH.New(m), []
    for i in left:
        pair = x.across(i) if keep[i] and x.thin[i] > WORST else None
        if pair is None or not keep[pair[1]] or len(parent) // 2 + 2 > room:
            continue
        for t, P, U, src in x.halves(i, *pair) or []:
            new.add(P, U, src=src)
            parent.append(t)
            keep[t] = False
    if not turned and not parent:
        return 0, 0, where
    m.P, m.A["TEXCOORD_0"], m.src = x.P.reshape(-1, 3), x.U.reshape(-1, 2), x.src.ravel()
    m.touched()
    into = {name: s["tris"][parent] for name, s in m.sel.items()} if parent else None
    SH.rebuild(m, keep, changed, new, into)
    return turned, len(parent) // 4, np.r_[where[keep], where[parent]] if parent else where


def mend(m, where, most: int) -> dict:
    """Turn and split the slivers of model m among its triangles `where` (a mask), until none is left that can be helped. Every
    corner stays where it is, and weights the model had are dropped: a skin is made after this.
    most: how many triangles the model may have in the end. A split adds two, so past that they are only turned.
    Answers how many edges were turned and how many split."""
    m.W = None
    turned = split = 0
    for _ in range(PASSES):
        t, s, where = _pass(m, where, most - len(m.F))
        turned, split = turned + t, split + s
        if not t + s:
            break
    return {"turned": turned, "split": split}
