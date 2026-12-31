"""Small geometry on numpy arrays for the skin solve: winding numbers, splitting, the nearest turn, closest points."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy.spatial import cKDTree

from quat import mat as quat_mat  # noqa: F401
from skin import seg_dist  # noqa: F401

THREADS = 4


def shared(work, n, pieces=THREADS):
    """work(a slice of range(n)) for equal pieces side by side, in order: numpy lets the threads run together, and the
    answer does not depend on them."""
    cuts = np.linspace(0, n, min(pieces, max(n, 1)) + 1).astype(int)
    with ThreadPoolExecutor(THREADS) as pool:
        return list(pool.map(work, [slice(a, b) for a, b in zip(cuts, cuts[1:])]))


def cross(a, b):
    out = np.empty(np.broadcast_shapes(a.shape, b.shape), np.result_type(a, b))
    out[..., 0] = a[..., 1] * b[..., 2] - a[..., 2] * b[..., 1]
    out[..., 1] = a[..., 2] * b[..., 0] - a[..., 0] * b[..., 2]
    out[..., 2] = a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]
    return out


def winding(p, tri, chunk=512, far=5.0):
    """How many times the triangles (t,3,3) go round each point: 1 inside a closed skin, 0 outside. A triangle nearer than
    `far` times its own size counts by its exact solid angle (Van Oosterom and Strackee), one further off by its area and
    direction alone, which is a matrix product."""
    p, tri = np.asarray(p, np.float64), np.asarray(tri, np.float64)
    mid = tri.mean(0).mean(0) if len(tri) else np.zeros(3)
    p, tri = p - mid, tri - mid
    c = tri.mean(1)
    n = cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]) / 2
    size2 = (far ** 2) * ((tri - c[:, None]) ** 2).sum(2).max(1)
    nc, cc = np.einsum("ij,ij->i", n, c), np.einsum("ij,ij->i", c, c)
    out = np.zeros(len(p))
    for s in range(0, len(p), chunk):
        x = p[s:s + chunk]
        d2 = np.maximum(cc + np.einsum("ij,ij->i", x, x)[:, None] - 2 * (x @ c.T), 1e-18)
        w = (nc - x @ n.T) / (d2 * np.sqrt(d2))
        i, t = np.nonzero(d2 < size2)
        w[i, t] = _solid(tri[t] - x[i, None])
        out[s:s + chunk] = w.sum(1) / (4 * np.pi)
    return out


def _solid(P):
    """The solid angle each triangle (k,3,3) covers seen from the origin."""
    a, b, c = P[:, 0], P[:, 1], P[:, 2]
    dot = lambda u, v: np.einsum("ij,ij->i", u, v)
    la, lb, lc = np.sqrt(dot(a, a)), np.sqrt(dot(b, b)), np.sqrt(dot(c, c))
    return 2 * np.arctan2(dot(a, cross(b, c)), la * lb * lc + dot(a, b) * lc + dot(b, c) * la + dot(c, a) * lb)


def split_long(V, T, keep, longest):
    """Split every kept triangle with a long edge into four, its neighbours only where they share a split edge (so points
    may lie on an edge of the next triangle: these are points for a point cloud, not a mesh to draw)."""
    e = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
    long = np.linalg.norm(V[e[:, 0]] - V[e[:, 1]], axis=1).reshape(3, -1).max(0) > longest
    cut = keep & long
    if not cut.any():
        return V, T, keep
    m = np.tile(cut, 3)
    E, ix = np.unique(e[m], axis=0, return_inverse=True)
    ab, bc, ca = len(V) + ix.ravel().reshape(3, -1)
    a, b, c = T[cut].T
    new = np.r_[np.c_[a, ab, ca], np.c_[ab, b, bc], np.c_[ca, bc, c], np.c_[ab, bc, ca]]
    return np.r_[V, V[E].mean(1)], np.r_[T[~cut], new], np.r_[keep[~cut], np.ones(len(new), bool)]


def nearest_turn(F, q=None, steps=2):
    """The turn nearest each 3x3 matrix, as (quaternion, matrix), started from q (Müller et al., "A Robust Method to
    Extract the Rotational Part of Deformations", 2016): never a mirror image, also where F is turned inside out."""
    s = F.shape[:-2]
    if q is None:
        q = np.zeros(s + (4,), F.dtype)
        q[..., 3] = 1
    for _ in range(steps):
        R = _mat(q)
        om = cross(R[..., 0], F[..., 0]) + cross(R[..., 1], F[..., 1]) + cross(R[..., 2], F[..., 2])
        om /= (np.abs(np.einsum("...ab,...ab->...", R, F))[..., None] + 1e-9)
        a = np.sqrt(np.einsum("...a,...a->...", om, om))
        h = 0.5 * a
        k = np.where(a > 1e-9, np.sin(h) / np.maximum(a, 1e-9), 0.5)
        dx, dy, dz, dw = om[..., 0] * k, om[..., 1] * k, om[..., 2] * k, np.cos(h)
        x, y, z, w = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
        q = np.stack([dw * x + dx * w + dy * z - dz * y, dw * y - dx * z + dy * w + dz * x,
                      dw * z + dx * y - dy * x + dz * w, dw * w - dx * x - dy * y - dz * z], -1)
        q /= np.sqrt(np.einsum("...a,...a->...", q, q))[..., None]
    return q, _mat(q)


def _mat(q):
    x, y, z, w = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    R = np.empty(q.shape[:-1] + (3, 3), q.dtype)
    R[..., 0, 0], R[..., 0, 1], R[..., 0, 2] = 1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)
    R[..., 1, 0], R[..., 1, 1], R[..., 1, 2] = 2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)
    R[..., 2, 0], R[..., 2, 1], R[..., 2, 2] = 2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)
    return R


def cofactor(F):
    a, b, c = F[..., 0], F[..., 1], F[..., 2]
    return np.stack([cross(b, c), cross(c, a), cross(a, b)], -1)


def to_volume(F, steps=2):
    """Each matrix moved the least it can be to have determinant 1 (Newton steps along the determinant's slope)."""
    for _ in range(steps):
        C = cofactor(F)
        det = np.einsum("...a,...a->...", F[..., 0], C[..., 0])
        F = F + (np.clip(1 - det, -0.6, 0.6) / np.maximum(np.einsum("...ab,...ab->...", C, C), 0.3))[..., None, None] * C
    return F


def stretches(V, T, X):
    """(F, t, 2) how far each triangle is stretched the most and the least from rest (1 is not at all)."""
    def two(P):
        a, b = P[..., T[:, 1], :] - P[..., T[:, 0], :], P[..., T[:, 2], :] - P[..., T[:, 0], :]
        return (a * a).sum(-1), (a * b).sum(-1), (b * b).sum(-1)
    A, B, C = two(V)
    a, b, c = two(X)
    det = np.maximum(A * C - B * B, 1e-18)
    tr = (a * C - 2 * b * B + c * A) / det                  # of the two metrics' ratio: its roots are the squares
    dt = np.maximum(a * c - b * b, 0) / det
    r = np.sqrt(np.maximum(tr * tr / 4 - dt, 0))
    return np.sqrt(np.maximum(np.stack([tr / 2 + r, tr / 2 - r], -1), 0))


RUINED = (0.35, 2.0)     # a triangle narrower or longer than these shares of itself at rest is ruined: collapsed, or badly sheared
LOW = 0.01               # a triangle lower at rest than this share of the model's height is too small to see, and any move ruins it


def ruined(V, T, X, height):
    """What a sum over skin or a look at edges cannot see: single triangles that collapse or shear, anywhere. Answers
    (the triangles ever past RUINED; every triangle's largest stretch; its smallest; where in X each is worst). A triangle too low
    to see counts as 1."""
    s = stretches(V, T, X)
    P = V[T]
    long = np.linalg.norm(P - P[:, [1, 2, 0]], axis=2).max(1)
    low = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1) < LOW * height * long
    s[:, low] = 1
    big, small = s[..., 0], s[..., 1]
    when = np.maximum(np.log(big), -np.log(np.maximum(small, 1e-9))).argmax(0)
    big, small = big.max(0), small.min(0)
    return np.where((small < RUINED[0]) | (big > RUINED[1]))[0], big, small, when


def normals(V, T):
    """(spots, 3) the skin's outside at each spot, 0 where no triangle meets it."""
    n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    N = np.zeros_like(V)
    for k in range(3):
        np.add.at(N, T[:, k], n)
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12) * (np.abs(N).sum(1, keepdims=True) > 0)


def apart(P, r):
    """Which points to keep so that none is nearer than r to a kept one, the first of the list first."""
    keep = np.ones(len(P), bool)
    near = cKDTree(P).query_ball_point(P, r, return_sorted=True)
    for i, k in enumerate(near):
        if keep[i]:
            keep[[j for j in k if j > i]] = False
    return keep
