"""The model to animate: one mesh read from a GLB, its corners welded into one surface, and the surface maths the
body reader and the skinner share (neighbours, graph distance, a cotangent Laplacian). No model, CPU only.

Ships carry no shared corners (every triangle has its own three, for flat shading and UV seams), so a skinned mesh
must give every copy of a spot the same weights, or it cracks open where it bends: everything here works on the
welded surface and maps back with `corner_of`.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.sparse import csgraph
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "export" / "master"))
from glb import GLB, GLBError, world_matrices  # noqa: E402

WELD = 1e-5  # metres: corners closer than this are one spot


@dataclass
class Mesh:
    P: np.ndarray        # (n, 3) corners as in the file
    F: np.ndarray        # (m, 3) triangles over corners
    V: np.ndarray        # (u, 3) welded spots
    T: np.ndarray        # (m, 3) triangles over spots
    corner_of: np.ndarray  # (n,) spot of each corner
    # corners added by a cut (cut.py): the file corner each one copies its attributes from, and a texture point or
    # normal of its own where given (nan where not). None: the corners are the file's own.
    src: np.ndarray | None = None
    uv: np.ndarray | None = None
    nrm: np.ndarray | None = None

    @property
    def height(self) -> float:
        return float(self.V[:, 1].max() - self.V[:, 1].min())

    def edges(self) -> np.ndarray:
        e = np.concatenate([self.T[:, [0, 1]], self.T[:, [1, 2]], self.T[:, [2, 0]]])
        e = np.sort(e, 1)
        e = e[e[:, 0] != e[:, 1]]
        return np.unique(e, axis=0)

    def graph(self, mask: np.ndarray | None = None) -> sparse.csr_matrix:
        """Edge lengths as a sparse graph; with mask, only edges between spots in it."""
        e = self.edges()
        if mask is not None:
            e = e[mask[e[:, 0]] & mask[e[:, 1]]]
        w = np.linalg.norm(self.V[e[:, 0]] - self.V[e[:, 1]], axis=1) + 1e-9
        n = len(self.V)
        g = sparse.coo_matrix((np.r_[w, w], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n))
        return g.tocsr()

    def geodesic(self, sources, mask: np.ndarray | None = None) -> np.ndarray:
        """Shortest distance over the surface from any of sources (spot indices), inf where none reaches."""
        d = csgraph.dijkstra(self.graph(mask), indices=np.atleast_1d(sources), min_only=True)
        return np.asarray(d)

    def laplacian(self) -> tuple[sparse.csr_matrix, np.ndarray]:
        """(L, area): L the cotangent stiffness (positive semi-definite, each weight floored at a small positive
        share so thin PSX triangles never give a negative spring), area each spot's third of its triangles' area."""
        V, T = self.V, self.T
        n = len(V)
        rows, cols, vals = [], [], []
        area = np.zeros(n)
        for k in range(3):
            i, j, o = T[:, k], T[:, (k + 1) % 3], T[:, (k + 2) % 3]
            a, b = V[i] - V[o], V[j] - V[o]
            cr = np.linalg.norm(np.cross(a, b), axis=1)
            cot = np.einsum("ij,ij->i", a, b) / np.maximum(cr, 1e-12)
            w = np.maximum(0.5 * cot, 0.01)
            rows += [i, j]
            cols += [j, i]
            vals += [w, w]
            np.add.at(area, o, cr / 6)
        W = sparse.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n)).tocsr()
        L = sparse.diags(np.asarray(W.sum(1)).ravel()) - W
        return L.tocsr(), np.maximum(area, 1e-12)


def inside(V: np.ndarray, F: np.ndarray, pts) -> np.ndarray:
    """Ray parity, majority of five directions: is each point inside the closed surface (V, F)?"""
    tri = V[F]
    A = tri[:, 0]
    E1, E2 = tri[:, 1] - A, tri[:, 2] - A
    res = []
    for p in np.atleast_2d(pts):
        votes = 0
        for d in ([1, 0.013, 0.007], [0.011, 1, 0.017], [0.019, 0.003, 1], [-1, 0.021, 0.009], [0.006, -1, 0.004]):
            d = np.array(d) / np.linalg.norm(d)
            h = np.cross(d, E2)
            a = np.einsum("ij,ij->i", E1, h)
            ok = np.abs(a) > 1e-12
            fi = np.where(ok, 1 / np.where(ok, a, 1), 0)
            s = p - A
            u = fi * np.einsum("ij,ij->i", s, h)
            q = np.cross(s, E1)
            v = fi * (q @ d)
            t = fi * np.einsum("ij,ij->i", E2, q)
            hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-7)
            votes += len(np.unique(np.round(t[hit], 6))) % 2
        res.append(votes >= 3)
    return np.array(res)


def weld(P: np.ndarray, F: np.ndarray, tol: float = WELD) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    tree = cKDTree(P)
    root = np.arange(len(P))
    for i, j in sorted(tree.query_pairs(tol)):
        a, b = root[i], root[j]
        while root[a] != a:
            a = root[a]
        while root[b] != b:
            b = root[b]
        if a != b:
            root[max(a, b)] = min(a, b)
    for k in range(len(root)):
        r = k
        while root[r] != r:
            r = root[r]
        root[k] = r
    uniq, corner_of = np.unique(root, return_inverse=True)
    return P[uniq], corner_of[F], corner_of


def from_arrays(P, F) -> Mesh:
    P = np.asarray(P, float)
    F = np.asarray(F, np.int64)
    V, T, c = weld(P, F)
    keep = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 2] != T[:, 0])
    return Mesh(P=P, F=F, V=V, T=T[keep], corner_of=c)


def load(path) -> tuple[Mesh, GLB]:
    """The one mesh node of a master-style GLB (one primitive, no node transform), welded."""
    g = GLB.load(path)
    nodes = [i for i, n in enumerate(g.J.get("nodes", [])) if "mesh" in n]
    if len(nodes) != 1:
        raise GLBError(f"{Path(path).name}: {len(nodes)} mesh nodes; animate takes one")
    node = g.J["nodes"][nodes[0]]
    prims = g.J["meshes"][node["mesh"]]["primitives"]
    if len(prims) != 1:
        raise GLBError(f"{Path(path).name}: {len(prims)} primitives; animate takes one")
    if not np.allclose(world_matrices(g.J)[nodes[0]], np.eye(4)):
        raise GLBError(f"{Path(path).name}: the mesh node is moved; animate takes it where it stands")
    if node.get("skin") is not None:
        raise GLBError(f"{Path(path).name}: already skinned")
    p = prims[0]
    P = g.accessor(p["attributes"]["POSITION"]).astype(float)
    F = g.accessor(p["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in p else np.arange(len(P)).reshape(-1, 3)
    return from_arrays(P, F), g
