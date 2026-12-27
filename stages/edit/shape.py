"""Shape edits that keep the paint (Slice 3 of the editing plan, D33): transform, smooth, thicken, extrude, inset, delete, add,
subdivide, weld, symmetrize, fill and reduce, on the session's low-poly mesh in place. No model, CPU only, numpy.

Every command here keeps the material and all four maps byte for byte (it never writes a texel) and gives every new
corner a texture point:
  - a corner made inside or along an old triangle takes the texture point there (barycentric, from that triangle's
    own corners), so a split, a subdivided or an inset face shows the paint it showed before;
  - a new side face (the walls of an extrude, the rim of a thicken, a fill) takes, by default, the strip of paint of
    the face it grows from, next to the edge it grows from ("neighbours"); or one texel: the darkest under the part,
    or the texel nearest a colour ([r, g, b], refused when none is within 90, as `cut` refuses it);
  - an added shape takes one texel: the paint of the model's surface nearest it ("surface"), the darkest, or the texel
    nearest a colour. With `join` it is made one surface with the model by the sculta fork's union (join.py, D45),
    the one command here that calls sculta.
Faces stay flat (a master's normals are its faces' own); tangents are made again for the corners a command touched.
On a skinned model every new corner takes the weights of the old surface where it was made (a copy of a spot keeps
that spot's weights; a corner made elsewhere takes the weights of the nearest point of the old surface), and every
spot's corners end with one set of weights, so nothing tears where it bends.

The triangle count is information, never a limit (the owner, 2026-12-18: "there should be no budget limits");
`reduce` is a tool an AI may choose, never forced.
"""
from __future__ import annotations

import json

import heapq
from collections import defaultdict

import numpy as np

import paint as PT
import tangents as TG
from mesh import weld
from model import Model, Refused, good_name

PAINTS = ("neighbours", "darkest", "[r, g, b]")
SHAPES = ("box", "cyl", "cone", "sphere", "tube")
CURVES = ("smooth", "sharp", "linear")
SEAM_JOIN = 3e-5   # metres: on a mirror plane, closer than this is on it, and new points this close are one (a cut's
#                    two sides are 5e-5 apart, so they stay apart)


# ---- the soup: one corner per triangle corner ---------------------------------------------------------------------

def unshare(m: Model) -> None:
    """Give every triangle corner a corner of its own (as a saved master has them), so a command can move or repaint
    one triangle's corner without touching its neighbours'."""
    F = m.F
    if len(np.unique(F)) == F.size and F.size == len(m.P) and (F.ravel() == np.arange(F.size)).all():
        return
    m.P = m.P[F].reshape(-1, 3)
    m.A = {k: v[F].reshape(-1, v.shape[1]) for k, v in m.A.items()}
    m.src = m.src[F].ravel()
    if m.W is not None:
        m.W = m.W[F].reshape(-1, m.W.shape[1])
    m.F = np.arange(F.size).reshape(-1, 3)
    m.touched()


def spots(m: Model):
    """(V spot positions, corner_of (n,)) for the soup."""
    V, _, corner_of = weld(m.P, m.F)
    return V, corner_of


def face_normals(Q: np.ndarray) -> np.ndarray:
    n = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])
    L = np.linalg.norm(n, axis=1, keepdims=True)
    return n / np.where(L < 1e-20, 1.0, L)


def area(Q: np.ndarray) -> np.ndarray:
    return 0.5 * np.linalg.norm(np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]), axis=1)


class New:
    """Triangles a command adds: positions (k, 3, 3), texture points (k, 3, 2), weights (k, 3, B) and the opened
    file's corner each copies other attributes from (k, 3)."""

    def __init__(self, m: Model):
        self.B = None if m.W is None else m.W.shape[1]
        self.P, self.UV, self.W, self.src, self.tag = [], [], [], [], []

    def add(self, P, UV, W=None, src=None, tag: str = ""):
        P = np.asarray(P, float).reshape(3, 3)
        self.P.append(P)
        self.UV.append(np.asarray(UV, float).reshape(3, 2))
        if self.B is not None:
            self.W.append(np.zeros((3, self.B)) if W is None else np.asarray(W, float).reshape(3, self.B))
        self.src.append(np.zeros(3, int) if src is None else np.asarray(src, int).reshape(3))
        self.tag.append(tag)

    def __len__(self):
        return len(self.P)

    def tags(self, tag: str) -> np.ndarray:
        return np.array([t == tag for t in self.tag], bool)


def rebuild(m: Model, keep: np.ndarray, changed: np.ndarray, new: New | None = None,
            new_into: dict[str, np.ndarray] | None = None) -> np.ndarray:
    """Make the model again from the soup: the old triangles in `keep` (with whatever their corners now hold), then
    `new`. Faces of `changed` (over the old triangles) and every new face get flat normals and new tangents; the rest
    keep theirs byte for byte. Selections follow their triangles; `new_into` adds new triangles (a mask over `new`) to
    named selections, made when not there. Returns the mask of new triangles over the result."""
    unshare(m)
    n_old = len(m.F)
    k = np.where(keep)[0]
    corners = m.F[k].ravel()
    P = [m.P[corners]]
    A = {key: [v[corners]] for key, v in m.A.items()}
    src = [m.src[corners]]
    W = None if m.W is None else [m.W[corners]]
    nn = len(new) if new is not None else 0
    if nn:
        P.append(np.array(new.P).reshape(-1, 3))
        uv = np.array(new.UV).reshape(-1, 2)
        A["TEXCOORD_0"].append(uv)
        A["NORMAL"].append(np.zeros((nn * 3, 3)))
        if "TANGENT" in A:
            A["TANGENT"].append(np.zeros((nn * 3, 4)))
        for key in A:
            if key not in ("TEXCOORD_0", "NORMAL", "TANGENT"):
                A[key].append(np.zeros((nn * 3, A[key][0].shape[1])))
        src.append(np.array(new.src).reshape(-1))
        if W is not None:
            W.append(np.array(new.W).reshape(-1, m.W.shape[1]))
    m.P = np.vstack(P)
    m.A = {key: np.vstack(v) for key, v in A.items()}
    m.src = np.concatenate(src).astype(np.int64)
    if W is not None:
        m.W = np.vstack(W)
    total = len(k) + nn
    m.F = np.arange(total * 3).reshape(-1, 3)
    redo = np.r_[changed[k], np.ones(nn, bool)]
    if redo.any():
        one_texel_faces(m, redo)
        Q = m.P[m.F[redo]]
        fn = face_normals(Q)
        m.A["NORMAL"][m.F[redo]] = fn[:, None, :]
        if "TANGENT" in m.A:
            c = m.F[redo].ravel()
            m.A["TANGENT"][c] = TG.tangents(m.P, m.F, m.A["NORMAL"], m.A["TEXCOORD_0"], c)[c]
    parent = np.r_[k, -np.ones(nn, int)]
    m.carry(parent)
    is_new = np.zeros(total, bool)
    is_new[len(k):] = True
    for name, mask in (new_into or {}).items():
        full = np.zeros(total, bool)
        full[len(k):] = mask
        if name in m.sel:
            m.sel[name]["tris"] |= full
        else:
            m.sel[name] = {"tris": full, "where": None}
    # a where no longer says which triangles a selection holds once its triangles moved, split or were added
    touched = np.r_[changed[k], np.ones(nn, bool)]
    for s in m.sel.values():
        if s["where"] is not None and (s["tris"] & touched).any():
            s["where"] = None
    m.touched()
    even_weights(m)
    return is_new


def one_texel_faces(m: Model, which: np.ndarray) -> None:
    """A face painted inside one texel (a cap, an added part, or a split piece of one) shows that texel whatever its
    texture points are, under nearest filtering. When splitting leaves it a texture triangle too small to have a
    direction (MikkTSpace gives such a face no tangent), it gets the full small triangle inside that texel again: the
    same paint, a texture direction for its tangent."""
    if "baseColor" not in m.tex:
        return
    H, W = m.tex["baseColor"].shape[:2]
    k = np.where(which)[0]
    U = m.A["TEXCOORD_0"][m.F[k]]                       # (k, 3, 2)
    px = np.floor(U * [W, H]).astype(int)
    same = (px == px[:, :1]).all((1, 2))
    d1, d2 = U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]
    a = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0])
    small = same & (a < 0.05 / (W * H))
    for t, p in zip(k[small], px[small]):
        m.A["TEXCOORD_0"][m.F[t]] = PT.cap_uv([p[0, 1], p[0, 0]], (H, W), 1)[0]


def even_weights(m: Model) -> None:
    """Every spot's corners get one set of weights (their mean, made to sum to 1), so a spot never tears."""
    if m.W is None:
        return
    _, corner_of = spots(m)
    n = corner_of.max() + 1
    S = np.zeros((n, m.W.shape[1]))
    np.add.at(S, corner_of, m.W)
    S /= np.maximum(S.sum(1, keepdims=True), 1e-12)
    m.W = S[corner_of]


def drop_empty_selections(m: Model) -> list[str]:
    gone = [k for k, v in m.sel.items() if not v["tris"].any()]
    for k in gone:
        del m.sel[k]
    return gone


# ---- points on the old surface --------------------------------------------------------------------------------------

def closest(Q: np.ndarray, p: np.ndarray):
    """The closest point to p on each triangle of Q (k, 3, 3): (distance (k,), barycentric (k, 3)). Ericson's regions."""
    a, b, c = Q[:, 0], Q[:, 1], Q[:, 2]
    ab, ac, ap = b - a, c - a, p - a
    d1, d2 = (ab * ap).sum(1), (ac * ap).sum(1)
    bp = p - b
    d3, d4 = (ab * bp).sum(1), (ac * bp).sum(1)
    cp = p - c
    d5, d6 = (ab * cp).sum(1), (ac * cp).sum(1)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2
    k = len(Q)
    bary = np.zeros((k, 3))
    done = np.zeros(k, bool)

    def put(mask, w):
        nonlocal done
        mask = mask & ~done
        bary[mask] = w[mask] if np.ndim(w) == 2 else w
        done |= mask

    one = np.ones(k)
    zero = np.zeros(k)
    put((d1 <= 0) & (d2 <= 0), np.stack([one, zero, zero], 1))
    put((d3 >= 0) & (d4 <= d3), np.stack([zero, one, zero], 1))
    put((d6 >= 0) & (d5 <= d6), np.stack([zero, zero, one], 1))
    with np.errstate(divide="ignore", invalid="ignore"):
        v = np.where(np.abs(d1 - d3) > 1e-30, d1 / (d1 - d3), 0)
        put((vc <= 0) & (d1 >= 0) & (d3 <= 0), np.stack([1 - v, v, zero], 1))
        w = np.where(np.abs(d2 - d6) > 1e-30, d2 / (d2 - d6), 0)
        put((vb <= 0) & (d2 >= 0) & (d6 <= 0), np.stack([1 - w, zero, w], 1))
        den = (d4 - d3) + (d5 - d6)
        w2 = np.where(np.abs(den) > 1e-30, (d4 - d3) / den, 0)
        put((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0), np.stack([zero, 1 - w2, w2], 1))
        s = va + vb + vc
        s = np.where(np.abs(s) < 1e-30, 1e-30, s)
        put(np.ones(k, bool), np.stack([va / s, vb / s, vc / s], 1))
    pt = (bary[:, :, None] * Q).sum(1)
    return np.linalg.norm(pt - p, axis=1), bary


class Surface:
    """The old surface, kept before a command changes the model: the nearest point to a new corner, with the weights
    and the texture point there."""

    def __init__(self, m: Model, mask: np.ndarray | None = None):
        self.F = m.F if mask is None else m.F[mask]
        self.Q = m.P[self.F]
        self.UV = m.A["TEXCOORD_0"][self.F]
        self.W = None if m.W is None else m.W[self.F]

    def at(self, p):
        d, bary = closest(self.Q, np.asarray(p, float))
        i = int(np.argmin(d))
        return i, bary[i], float(d[i])

    def weights(self, p):
        if self.W is None:
            return None
        i, b, _ = self.at(p)
        w = b @ self.W[i]
        return w / max(w.sum(), 1e-12)


def bary_in(Q: np.ndarray, p) -> np.ndarray:
    """Barycentric coordinates of p's projection on the plane of the triangle Q (3, 3), not clamped."""
    a, b, c = Q
    e1, e2, d = b - a, c - a, np.asarray(p, float) - a
    G = np.array([[e1 @ e1, e1 @ e2], [e1 @ e2, e2 @ e2]])
    r = np.array([d @ e1, d @ e2])
    try:
        s, t = np.linalg.solve(G, r)
    except np.linalg.LinAlgError:
        return np.array([1.0, 0, 0])
    return np.array([1 - s - t, s, t])


# ---- paint for new faces --------------------------------------------------------------------------------------------

def texel_paint(m: Model, paint, near_mask: np.ndarray | None = None, near_point=None) -> dict:
    """One texel for new faces: {ij, rgb, how}. paint: "darkest" (under near_mask, else the whole model), "surface"
    (the model's paint nearest near_point), or [r, g, b] (the nearest texel; refused when none is within 90)."""
    if "baseColor" not in m.tex:
        raise Refused("the model has no base colour texture to paint new faces from")
    if paint == "darkest":
        mask = near_mask if near_mask is not None and near_mask.any() else np.ones(len(m.F), bool)
        dk = PT.darkest(m, mask)
        return {"ij": dk["ij"], "rgb": dk["rgb"], "how": f"the darkest texel there (brightness {dk['lum']:.2f})"}
    if paint == "surface":
        T = PT.texels(m)
        i = int(np.argmin(np.linalg.norm(T["point"] - np.asarray(near_point, float), axis=1)))
        return {"ij": T["ij"][i], "rgb": T["rgb"][i], "how": "the paint of the surface nearest it"}
    if isinstance(paint, list) and len(paint) == 3:
        nc = PT.nearest_colour(m, paint)
        if nc["off"] > 90:
            raise Refused(f"no texel near {paint} in the texture (nearest {nc['rgb'].tolist()}, {nc['off']} off); "
                          "painting new texels comes with the paint commands: use a colour the model has "
                          "(paint_at finds them), \"darkest\" or \"neighbours\"", ["neighbours", "darkest", "surface"])
        return {"ij": nc["ij"], "rgb": nc["rgb"], "how": f"the texel nearest {list(paint)}"}
    raise Refused(f"paint {paint!r} is not one of neighbours, darkest, surface or [r, g, b]",
                  ["neighbours", "darkest", "surface", "[r, g, b]"])


def texel_uv(m: Model, ij) -> np.ndarray:
    return PT.cap_uv(ij, PT.texels(m)["size"], 1)[0]


def strip_uv(uv3: np.ndarray, i: int, f: float = 0.35):
    """For a new face grown from edge i -> i+1 of a triangle with texture points uv3 (3, 2): the edge's own points and
    the same points moved f of the way towards the third corner (the strip of paint beside the edge)."""
    a, b, c = uv3[i], uv3[(i + 1) % 3], uv3[(i + 2) % 3]
    return a, b, a + f * (c - a), b + f * (c - b)


# ---- selection helpers ------------------------------------------------------------------------------------------------

def region(m: Model, name: str) -> np.ndarray:
    mask = m.selection(name).copy()
    if not mask.any():
        raise Refused(f"{name} holds no triangles", list(m.sel))
    return mask


def edge_use(T: np.ndarray, mask: np.ndarray | None = None) -> dict:
    """Undirected spot edge -> how many triangles (of mask) use it."""
    cnt = defaultdict(int)
    idx = range(len(T)) if mask is None else np.where(mask)[0]
    for k in idx:
        t = T[k]
        for i in range(3):
            a, b = int(t[i]), int(t[(i + 1) % 3])
            cnt[(min(a, b), max(a, b))] += 1
    return cnt


def spot_normals(V, T, mask, Q) -> np.ndarray:
    """Each spot's normal from the masked triangles around it (area weighted), (len(V), 3), zero where none."""
    fn = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])     # length = 2 * area
    N = np.zeros((len(V), 3))
    for i in range(3):
        np.add.at(N, T[mask, i], fn[mask])
    L = np.linalg.norm(N, axis=1, keepdims=True)
    return N / np.where(L < 1e-20, 1.0, L)


def offsets(V, T, mask, Q, depth: float, direction=None) -> np.ndarray:
    """(len(V), 3): how far each spot of the masked triangles moves for a push of `depth` metres, along `direction`
    (one way for all) or along each spot's own normal, lengthened at a fold so flat faces keep their distance."""
    out = np.zeros((len(V), 3))
    used = np.unique(T[mask])
    if direction is not None:
        d = np.asarray(direction, float)
        out[used] = d / max(np.linalg.norm(d), 1e-12) * depth
        return out
    N = spot_normals(V, T, mask, Q)
    fn = face_normals(Q)
    worst = np.ones(len(V))
    for i in range(3):
        c = (N[T[mask, i]] * fn[mask]).sum(1)
        np.minimum.at(worst, T[mask, i], c)
    scale = 1 / np.clip(worst, 0.5, 1.0)
    out[used] = N[used] * (depth * scale[used])[:, None]
    return out


# ---- transform --------------------------------------------------------------------------------------------------------

def rotation(deg) -> np.ndarray:
    """Turned about x, then y, then z (degrees), as `keys` turns a bone."""
    rx, ry, rz = np.radians(np.asarray(deg, float))
    cx, sx, cy, sy, cz, sz = np.cos(rx), np.sin(rx), np.cos(ry), np.sin(ry), np.cos(rz), np.sin(rz)
    X = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Z @ Y @ X


def _stretch(m: Model, before: np.ndarray, which: np.ndarray):
    Q0, Q1 = before[m.F[which]], m.P[m.F[which]]
    if not which.any():
        return 1.0, 1.0, 0
    L0 = np.linalg.norm(Q0 - np.roll(Q0, -1, 1), axis=2)
    L1 = np.linalg.norm(Q1 - np.roll(Q1, -1, 1), axis=2)
    ok = L0 > 1e-9
    r = L1[ok] / L0[ok]
    flip = (face_normals(Q0) * face_normals(Q1)).sum(1) < 0
    return float(r.max()) if r.size else 1.0, float(r.min()) if r.size else 1.0, int(flip.sum())


def transform(m: Model, a: dict) -> tuple[dict, str]:
    mask = region(m, a["select"])
    move = np.asarray(a.get("move") or [0, 0, 0], float)
    rot = np.asarray(a.get("rotate") or [0, 0, 0], float)
    sc = a.get("scale", 1)
    sc = np.asarray([sc] * 3 if isinstance(sc, (int, float)) else sc, float)
    if not (np.any(move) or np.any(rot) or np.any(sc != 1)):
        raise Refused("transform needs move, rotate or scale (or more than one)", ["move", "rotate", "scale"])
    if (np.abs(sc) < 1e-6).any():
        raise Refused("a scale of 0 flattens the part to nothing; use delete to remove it")
    unshare(m)
    V, corner_of = spots(m)
    T = corner_of[m.F]
    sel_spots = np.unique(T[mask])
    pivot = a.get("pivot")
    if pivot is None:
        lo, hi = V[sel_spots].min(0), V[sel_spots].max(0)
        pivot = (lo + hi) / 2
    pivot = np.asarray(pivot, float)
    fo = a.get("falloff")
    curve = (fo or {}).get("curve", "smooth")
    if curve not in CURVES:
        raise Refused(f"falloff.curve {curve!r} is not one of {', '.join(CURVES)}", CURVES)
    graph = []

    def weights_for(radius: float) -> np.ndarray:
        w = np.zeros(len(V))
        w[sel_spots] = 1
        if radius > 0:
            from scipy import sparse
            from scipy.sparse import csgraph
            if not graph:
                e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
                e = np.unique(np.sort(e[e[:, 0] != e[:, 1]], 1), axis=0)
                L = np.linalg.norm(V[e[:, 0]] - V[e[:, 1]], axis=1) + 1e-12
                graph.append(sparse.coo_matrix((np.r_[L, L], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])),
                                               shape=(len(V),) * 2).tocsr())
            d = np.asarray(csgraph.dijkstra(graph[0], indices=sel_spots, min_only=True, limit=radius * 1.0001))
            t = np.clip(1 - d / radius, 0, 1)
            t = {"linear": t, "smooth": t * t * (3 - 2 * t), "sharp": t * t}[curve]
            w = np.maximum(w, np.where(np.isfinite(d), t, 0))
        return w

    w = weights_for(float(fo["radius"]) if fo else 0.0)
    R = rotation(rot)
    M = R @ np.diag(sc)
    target = (V - pivot) @ M.T + pivot + move

    def folds_with(radius: float) -> int:
        """How many faces between moved and still spots would turn over with this falloff radius (no mirror)."""
        wr = weights_for(radius)
        nv = V + wr[:, None] * (target - V)
        part = (wr[T] > 1e-12).any(1) & ~(wr[T] >= 1 - 1e-12).all(1)
        return int(((face_normals(V[T[part]]) * face_normals(nv[T[part]])).sum(1) < 0).sum())
    newV = V + w[:, None] * (target - V)
    before = m.P.copy()
    moved_spot = np.linalg.norm(newV - V, axis=1) > 1e-12
    m.P = newV[corner_of]
    changed = moved_spot[T].any(1)
    # a mirror (a negative scale) turns the faces that moved whole inside out: turn them back
    flipped = 0
    if np.linalg.det(M) < 0:
        whole = (w[T] >= 1 - 1e-12).all(1)
        for k in np.where(whole)[0]:
            c = m.F[k].copy()
            m.P[[c[1], c[2]]] = m.P[[c[2], c[1]]]
            before[[c[1], c[2]]] = before[[c[2], c[1]]]
            for key in m.A:
                m.A[key][[c[1], c[2]]] = m.A[key][[c[2], c[1]]]
            if m.W is not None:
                m.W[[c[1], c[2]]] = m.W[[c[2], c[1]]]
            m.src[[c[1], c[2]]] = m.src[[c[2], c[1]]]
            flipped += 1
    # a face moved whole cannot fold; only the faces stretched between moved and still spots can turn over
    smax, smin, _ = _stretch(m, before, changed)
    _, _, turned = _stretch(m, before, changed & ~(w[T] >= 1 - 1e-12).all(1))
    if turned:
        # name a falloff radius that would not fold (measured, not guessed), so the next call can work
        r0 = float(fo["radius"]) if fo else 0.0
        found = None
        if np.linalg.det(M) > 0:
            span = float(np.linalg.norm(V[sel_spots].max(0) - V[sel_spots].min(0)))
            for r in sorted({round(x, 3) for x in (0.01, 0.02, 0.03, 0.05, 0.08, 0.12, 0.2, 0.3, 0.5, span, 2 * span)
                             if x > r0 + 1e-9}):
                if folds_with(r) == 0:
                    found = r
                    break
        hint = (f"; a falloff of radius {found:g} m ({curve}) folds nothing here: falloff {{\"radius\": {found:g}}}"
                if found is not None else "; no falloff radius up to twice the part's size stops it: turn or move less")
        raise Refused(f"{turned} triangles between the moved part and the rest would turn inside out (a fold, which the "
                      "saved master's tangent check refuses): turn or move less, put the pivot at the joint, or give a "
                      "falloff so the faces between bend instead of folding" + hint,
                      [json.dumps({"falloff": {"radius": found, "curve": curve}})] if found is not None else [])
    rebuild(m, np.ones(len(m.F), bool), changed)
    n_sp = int(moved_spot.sum())
    res = {"spots_moved": n_sp, "spots_whole": int((w[moved_spot] >= 1 - 1e-12).sum()),
           "spots_partly": int(((w > 0) & (w < 1 - 1e-12) & moved_spot).sum()), "corners_moved": int(moved_spot[corner_of].sum()),
           "pivot": [round(float(x), 4) for x in pivot], "largest_stretch": round(smax, 3), "most_squash": round(smin, 3),
           "turned_over": turned}
    words = []
    if np.any(move):
        words.append(f"moved {np.linalg.norm(move) * 100:.1f} cm")
    if np.any(rot):
        words.append(f"turned {', '.join(f'{x:g}' for x in rot)} degrees")
    if np.any(sc != 1):
        words.append(f"scaled {', '.join(f'{x:g}' for x in sc)}")
    line = f"{a['select']}: {' and '.join(words)}; {n_sp} spots moved" + (
        f" ({res['spots_partly']} partly, falloff {float(fo['radius']) * 100:.1f} cm)" if fo else "") + (
        f"; edges stretch up to {smax:.2f}x" if smax > 1.5 else "") + (f"; {turned} triangles turned inside out" if turned else "")
    return res, line


# ---- smooth ---------------------------------------------------------------------------------------------------------

SMOOTH_PASSES = 8     # by the eighth the farm dog's chest moves under 0.03 mm more


def smooth(m: Model, a: dict) -> tuple[dict, str]:
    """Even out a selection: the spots inside it settle on the smoothest surface that meets its surroundings (the
    bi-Laplacian over the edges is zero at each), and `amount` goes that share of the way. The spots on the selection's
    border, and on an open edge, stay, so nothing outside changes. The texture goes with the surface."""
    mask = region(m, a["select"])
    amount = float(a.get("amount", 1))
    if not 0 < amount <= 1:
        raise Refused("amount is a share of the way, above 0 and at most 1")
    unshare(m)
    V, corner_of = spots(m)
    T = corner_of[m.F]
    n = len(V)
    e = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
    e, uses = np.unique(e[e[:, 0] != e[:, 1]], axis=0, return_counts=True)
    free = np.zeros(n, bool)
    free[T[mask]] = True
    free[T[~mask]] = False
    free[e[uses == 1]] = False
    if not free.any():
        raise Refused("no spot lies inside the selection (every one is on its border, which stays): select a wider part, "
                      "or subdivide it first")
    from scipy import sparse
    from scipy.sparse import csgraph
    from scipy.sparse.linalg import spsolve

    def graph(w):
        return sparse.coo_matrix((np.r_[w, w], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(n, n)).tocsr()

    _, piece = csgraph.connected_components(graph(np.ones(len(e))), directed=False)
    if np.setdiff1d(piece[free], piece[~free]).size:
        raise Refused("the selection holds a whole piece of the model, so nothing holds it in place: leave part of the "
                      "piece out of the selection")
    f, k = np.where(free)[0], np.where(~free)[0]
    # first with every edge alike, which opens a fold out; then with each edge weighed by how short it now is, so a few
    # spots close together (a ledge's lip) lie on the surface between their neighbours and leave no step
    X, w = V.copy(), np.ones(len(e))
    for _ in range(SMOOTH_PASSES):
        G = graph(w)
        L = sparse.diags(np.asarray(G.sum(1)).ravel()) - G
        B = (L @ L).tocsr()[f]
        X[f] = np.asarray(spsolve(B[:, f].tocsc(), -(B[:, k] @ V[k]))).reshape(len(f), 3)
        ln = np.linalg.norm(X[e[:, 0]] - X[e[:, 1]], axis=1)
        w = 1 / np.sqrt(np.maximum(ln / np.median(ln), 0.1))    # the root settles; the plain length does not
    goal = X[f]
    newV = V.copy()
    newV[f] += amount * (goal - V[f])
    changed = free[T].any(1)
    before = m.P.copy()
    n0, n1 = face_normals(V[T[changed]]), face_normals(newV[T[changed]])
    folds = int(((n0 * n1).sum(1) < 0).sum())
    m.P = newV[corner_of]
    smax, smin, _ = _stretch(m, before, changed)
    rebuild(m, np.ones(len(m.F), bool), changed)
    far = np.linalg.norm(newV - V, axis=1)
    res = {"spots_moved": int(free.sum()), "largest_move": round(float(far.max()), 4), "faces_turned_past_90": folds,
           "largest_stretch": round(smax, 3), "most_squash": round(smin, 3)}
    return res, (f"{a['select']}: smoothed{f' {amount:g} of the way' if amount < 1 else ''}; {res['spots_moved']} spots "
                 f"moved, at most {far.max() * 100:.1f} cm; its border stayed")


# ---- extrude, thicken, inset: a region lifted, with walls at its border -----------------------------------------------

def _lift(m: Model, mask: np.ndarray, front: np.ndarray, back: np.ndarray | None, paint, wall_name: str,
          uv_of=None) -> dict:
    """The core of extrude, thicken and inset. mask: the region (over m.F, a soup). front: (len(V), 3) the new place
    of each spot of the region's triangles. back: None (the region's border edges get walls down to where the
    neighbours still are), or (len(V), 3): a sheet made solid (a turned copy of the region at `back`, walls between
    the two along every border edge). uv_of: None (corners keep their texture points), or a function (triangle k,
    corner i, new position) -> texture point (inset: the paint stays where it was on the surface)."""
    V, corner_of = spots(m)
    T = corner_of[m.F]
    Q0 = m.P[m.F].copy()
    UV0 = m.A["TEXCOORD_0"][m.F].copy()
    W0 = None if m.W is None else m.W[m.F].copy()
    src0 = m.src[m.F].copy()
    use = edge_use(T, mask)
    border = []      # (triangle k, corner i): its edge i -> i+1 is on the region's border
    for k in np.where(mask)[0]:
        for i in range(3):
            a_, b_ = int(T[k, i]), int(T[k, (i + 1) % 3])
            if a_ != b_ and use[(min(a_, b_), max(a_, b_))] == 1:
                border.append((k, i))
    if not border and back is not None:
        raise Refused("that part has no rim: it is already closed all round")
    tex = None if paint == "neighbours" else texel_paint(m, paint, near_mask=mask)
    tuv = None if tex is None else texel_uv(m, tex["ij"])
    nw = New(m)
    base = V if back is None else back
    for (k, i) in border:
        j = (i + 1) % 3
        a_, b_ = T[k, i], T[k, j]
        pa, pb, qa, qb = base[a_], base[b_], front[a_], front[b_]
        if np.linalg.norm(qa - pa) < 1e-9 and np.linalg.norm(qb - pb) < 1e-9:
            continue
        if tuv is not None:
            ua = ub = va = vb = None
            uv1, uv2 = tuv, tuv
        else:
            ua, ub, va, vb = strip_uv(UV0[k], i)
            if uv_of is not None:
                qa_uv, qb_uv = uv_of(k, i, qa), uv_of(k, j, qb)
                ua, ub = UV0[k, i], UV0[k, j]
                va, vb = qa_uv, qb_uv
                # inset: the ring lies in the surface, so the old edge keeps its paint and the new edge takes the
                # paint where it now is
                uv1 = np.array([ua, ub, vb])
                uv2 = np.array([ua, vb, va])
            else:
                # the wall's foot shows the strip beside the edge, its top the edge itself
                uv1 = np.array([va, vb, ub])
                uv2 = np.array([va, ub, ua])
        Wa = None if W0 is None else W0[k, i]
        Wb = None if W0 is None else W0[k, j]
        Wt = None if W0 is None else np.array([Wa, Wb, Wb])
        Wt2 = None if W0 is None else np.array([Wa, Wb, Wa])
        s3 = [src0[k, i], src0[k, j], src0[k, j]]
        nw.add([pa, pb, qb], uv1, Wt, s3, "wall")
        nw.add([pa, qb, qa], uv2, Wt2, [src0[k, i], src0[k, j], src0[k, i]], "wall")
    if back is not None:
        for k in np.where(mask)[0]:
            c = [0, 2, 1]
            nw.add(back[T[k, c]], UV0[k, c], None if W0 is None else W0[k, c], src0[k, c], "back")
    # the region's own corners go to their new places
    for k in np.where(mask)[0]:
        for i in range(3):
            c = m.F[k, i]
            p = front[T[k, i]]
            if uv_of is not None:
                m.A["TEXCOORD_0"][c] = uv_of(k, i, p)
            m.P[c] = p
    changed = mask.copy()
    into = {wall_name: nw.tags("wall")} if len(nw) else {}
    is_new = rebuild(m, np.ones(len(m.F), bool), changed, nw, into)
    if back is not None and nw.tags("back").any():
        name = wall_name.rsplit("_", 1)[0]
        bk = np.zeros(len(m.F), bool)
        bk[np.where(is_new)[0][nw.tags("back")]] = True
        m.sel[f"{name}_back"] = {"tris": bk, "where": None}
        if name in m.sel:
            m.sel[name]["tris"] |= bk
    t = m.topo()
    return {"walls": int(nw.tags("wall").sum()), "back": int(nw.tags("back").sum()), "border_edges": len(border),
            "paint": "neighbours" if tex is None else {"rgb": [int(x) for x in tex["rgb"]], "how": tex["how"]},
            "open_edges": t["open_edges"], "pieces": int(t["pieces"])}


def _region_geometry(m: Model, mask):
    unshare(m)
    V, corner_of = spots(m)
    T = corner_of[m.F]
    Q = m.P[m.F]
    return V, T, Q


def extrude(m: Model, a: dict) -> tuple[dict, str]:
    name = a["select"]
    mask = region(m, name)
    if (a.get("distance") is None) == (a.get("along") is None):
        raise Refused("extrude takes one of distance (metres, along each spot's normal; negative goes in) or along "
                      "([x, y, z] metres, one way for all)", ["distance", "along"])
    n0 = len(m.F)
    V, T, Q = _region_geometry(m, mask)
    if a.get("along") is not None:
        al = np.asarray(a["along"], float)
        if np.linalg.norm(al) < 1e-9:
            raise Refused("along must not be zero")
        off = offsets(V, T, mask, Q, float(np.linalg.norm(al)), al)
        how = f"{np.linalg.norm(al) * 100:.1f} cm along [{', '.join(f'{x:g}' for x in al)}]"
    else:
        d = float(a["distance"])
        if abs(d) < 1e-9:
            raise Refused("distance must not be zero")
        off = offsets(V, T, mask, Q, d)
        how = f"{d * 100:.1f} cm along its normals"
    res = _lift(m, mask, V + off, None, a.get("paint") or "neighbours", f"{name}_sides")
    res["triangles_added"] = int(len(m.F) - n0)
    res["sides"] = f"{name}_sides" if res["walls"] else None
    return res, (f"extruded {name} {how}: {res['walls']} side faces ({res['sides']}), {res['triangles_added']} "
                 f"triangles added; {res['open_edges']} open edges")


def thicken(m: Model, a: dict) -> tuple[dict, str]:
    name = a["select"]
    mask = region(m, name)
    depth = float(a["depth"])
    if depth <= 0:
        raise Refused("depth is how thick to make it, in metres, above 0")
    side = a.get("side") or "out"
    if side not in ("out", "in", "both"):
        raise Refused(f"side {side!r} is not one of out, in, both", ["out", "in", "both"])
    n0 = len(m.F)
    V, T, Q = _region_geometry(m, mask)
    use_sel = edge_use(T, mask)
    use_all = edge_use(T)
    rim = [e for e, c in use_sel.items() if c == 1 and e[0] != e[1]]
    open_rim = [e for e in rim if use_all[e] == 1]
    sheet = bool(rim) and len(open_rim) == len(rim)
    direction = a.get("direction")
    if direction is not None and np.linalg.norm(direction) < 1e-9:
        raise Refused("direction must not be zero")
    off = offsets(V, T, mask, Q, depth, direction)
    if sheet:
        f = {"out": (1.0, 0.0), "in": (0.0, -1.0), "both": (0.5, -0.5)}[side]
        res = _lift(m, mask, V + f[0] * off, V + f[1] * off, a.get("paint") or "neighbours", f"{name}_rim")
        how = f"a sheet made solid, {depth * 100:.1f} cm deep ({side}); its rim closed ({name}_rim), its back {name}_back"
    else:
        if side != "out":
            raise Refused(f"{name} is part of a closed surface: it can only grow out (side \"out\"); its border with the "
                          "rest gets side faces. Pushing it in would dent the model: use extrude with a negative distance "
                          "for that", ["out"])
        res = _lift(m, mask, V + off, None, a.get("paint") or "neighbours", f"{name}_rim")
        how = (f"grown {depth * 100:.1f} cm " + ("along its normals" if direction is None else
               f"along [{', '.join(f'{x:g}' for x in direction)}]") +
               (f"; side faces where it meets the rest ({name}_rim)" if res["walls"] else " (closed all round: no side faces)"))
    res["triangles_added"] = int(len(m.F) - n0)
    res["sheet"] = sheet
    res["rim"] = f"{name}_rim" if res["walls"] else None
    if sheet:
        res["back_selection"] = f"{name}_back"
    return res, f"thickened {name}: {how}; {res['triangles_added']} triangles added; {res['open_edges']} open edges"


def inset(m: Model, a: dict) -> tuple[dict, str]:
    name = a["select"]
    mask = region(m, name)
    by = float(a["by"])
    depth = float(a.get("depth") or 0)
    if by <= 0:
        raise Refused("by is how far in to set the border, in metres, above 0")
    n0 = len(m.F)
    V, T, Q = _region_geometry(m, mask)
    use = edge_use(T, mask)
    fn = face_normals(Q)
    inward = np.zeros((len(V), 3))
    count = np.zeros(len(V))
    for k in np.where(mask)[0]:
        for i in range(3):
            a_, b_ = int(T[k, i]), int(T[k, (i + 1) % 3])
            if a_ != b_ and use[(min(a_, b_), max(a_, b_))] == 1:
                e = V[b_] - V[a_]
                d = np.cross(fn[k], e)
                d /= max(np.linalg.norm(d), 1e-12)
                for s_ in (a_, b_):
                    inward[s_] += d
                    count[s_] += 1
    bspots = np.where(count > 0)[0]
    if not len(bspots):
        raise Refused(f"{name} has no border to set in: it is closed all round")
    front = V.copy()
    for s_ in bspots:
        d = inward[s_]
        L = np.linalg.norm(d)
        if L < 1e-9:
            continue
        d /= L
        # at a corner of the border the two edges' inward ways meet at an angle: go further so each edge moves `by`
        c = max(min(L / count[s_], 1.0), 0.5)
        front[s_] = V[s_] + d * by / c
    if depth:
        front = front + offsets(V, T, mask, Q, depth)
    # the corners of the region take the paint where they now are on their own triangle's surface
    UV0 = m.A["TEXCOORD_0"][m.F].copy()

    def uv_of(k, i, p):
        b = bary_in(Q[k], p)
        return b @ UV0[k]

    res = _lift(m, mask, front, None, "neighbours", f"{name}_ring", uv_of=uv_of)
    res["triangles_added"] = int(len(m.F) - n0)
    res["ring"] = f"{name}_ring"
    return res, (f"inset {name} by {by * 100:.1f} cm" + (f", {depth * 100:.1f} cm deep" if depth else "") +
                 f": a ring of {res['walls']} faces ({name}_ring); {res['triangles_added']} triangles added")


# ---- delete -------------------------------------------------------------------------------------------------------------

def delete(m: Model, a: dict) -> tuple[dict, str]:
    name = a["select"]
    mask = region(m, name)
    if mask.all():
        raise Refused(f"{name} is the whole model; deleting it leaves nothing")
    n0 = len(m.F)
    open0 = m.topo()["open_edges"]
    unshare(m)
    rebuild(m, ~mask, np.zeros(n0, bool))
    gone = drop_empty_selections(m)
    t = m.topo()
    from model import holes
    hs = holes(m)
    res = {"triangles_removed": int(n0 - len(m.F)), "open_edges": t["open_edges"], "open_edges_before": open0,
           "holes": hs, "selections_gone": gone, "pieces": int(t["pieces"])}
    return res, (f"deleted {name}: {res['triangles_removed']} triangles removed; {t['open_edges']} open edges"
                 + (f" in {len(hs)} holes (fill closes them)" if hs else ""))


# ---- add a shape --------------------------------------------------------------------------------------------------------

def primitive(shape: str, seg: int, inner: float = 0.6):
    """A closed unit shape centred on the origin (extent 1 on every axis, y up), triangles facing out: (P (n,3), F)."""
    P, F = [], []

    def ring(y, r, n, phase=0.0):
        i0 = len(P)
        for j in range(n):
            t = 2 * np.pi * (j + phase) / n
            P.append([r * np.cos(t), y, r * np.sin(t)])
        return i0

    def fan(centre_y, i0, n, up: bool):
        c = len(P)
        P.append([0, centre_y, 0])
        for j in range(n):
            a_, b_ = i0 + j, i0 + (j + 1) % n
            F.append([c, b_, a_] if up else [c, a_, b_])

    def band(i0, i1, n, out: bool = True):
        for j in range(n):
            a_, b_ = i0 + j, i0 + (j + 1) % n
            c_, d_ = i1 + j, i1 + (j + 1) % n
            if out:
                F.extend([[a_, c_, b_], [b_, c_, d_]])
            else:
                F.extend([[a_, b_, c_], [b_, d_, c_]])

    if shape == "box":
        P = [[x, y, z] for x in (-.5, .5) for y in (-.5, .5) for z in (-.5, .5)]
        idx = lambda x, y, z: x * 4 + y * 2 + z
        quads = [((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)), ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)),
                 ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)), ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)),
                 ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)), ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))]
        for q in quads:
            a_, b_, c_, d_ = (idx(*v) for v in q)
            F.extend([[a_, b_, c_], [a_, c_, d_]])
    elif shape == "cyl":
        lo, hi = ring(-.5, .5, seg), ring(.5, .5, seg)
        band(lo, hi, seg)
        fan(-.5, lo, seg, up=False)
        fan(.5, hi, seg, up=True)
    elif shape == "cone":
        lo = ring(-.5, .5, seg)
        fan(-.5, lo, seg, up=False)
        fan(.5, lo, seg, up=True)          # the apex: a fan from the top point to the base ring
    elif shape == "sphere":
        rings = max(2, seg // 2)
        P.append([0, -.5, 0])
        ids = []
        for r in range(1, rings):
            phi = np.pi * r / rings
            ids.append(ring(-.5 * np.cos(phi), .5 * np.sin(phi), seg))
        P.append([0, .5, 0])
        bottom, top = 0, len(P) - 1
        for j in range(seg):
            a_, b_ = ids[0] + j, ids[0] + (j + 1) % seg
            F.append([bottom, a_, b_])
        for r in range(len(ids) - 1):
            band(ids[r], ids[r + 1], seg)
        for j in range(seg):
            a_, b_ = ids[-1] + j, ids[-1] + (j + 1) % seg
            F.append([top, b_, a_])
    elif shape == "tube":
        r_in = .5 * inner
        ol, oh = ring(-.5, .5, seg), ring(.5, .5, seg)
        il, ih = ring(-.5, r_in, seg), ring(.5, r_in, seg)
        band(ol, oh, seg, out=True)
        band(il, ih, seg, out=False)
        # the top and bottom rings between the walls
        for j in range(seg):
            a_, b_ = oh + j, oh + (j + 1) % seg
            c_, d_ = ih + j, ih + (j + 1) % seg
            F.extend([[a_, c_, b_], [b_, c_, d_]])
            a_, b_ = ol + j, ol + (j + 1) % seg
            c_, d_ = il + j, il + (j + 1) % seg
            F.extend([[a_, b_, c_], [b_, d_, c_]])
    P = np.array(P, float)
    F = np.array(F, int)
    # every face out: the centre is inside a closed convex shape (a tube's faces are checked against the axis)
    Q = P[F]
    n = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])
    c = Q.mean(1)
    radial = c.copy()
    if shape == "tube":
        radial[:, 1] = 0
        top = np.abs(np.abs(c[:, 1]) - .5) < 1e-9
        radial[top] = np.c_[np.zeros(top.sum()), np.sign(c[top, 1]), np.zeros(top.sum())]
        inner_wall = (np.linalg.norm(c[:, [0, 2]], axis=1) < .5 * (inner + 1) / 2) & ~top
        radial[inner_wall] *= -1
    wrong = (n * radial).sum(1) < 0
    F[wrong] = F[wrong][:, [0, 2, 1]]
    return P, F


def add(m: Model, a: dict) -> tuple[dict, str]:
    shape = a["shape"]
    if shape not in SHAPES:
        raise Refused(f"no shape {shape!r}", SHAPES)
    name = a.get("name") or shape
    if not good_name(name):
        raise Refused(f"{name!r} is not a name: use letters, digits, _ and -")
    if name == "rest":
        raise Refused("\"rest\" means everything outside a selection; pick another name")
    if name in m.sel and a.get("name"):
        raise Refused(f"a selection named {name} is already there; give the new part its own name", list(m.sel))
    k = 2
    base = name
    while name in m.sel:
        name = f"{base}_{k}"
        k += 1
    size = a["size"]
    size = np.asarray([size] * 3 if isinstance(size, (int, float)) else size, float)
    if (size <= 0).any():
        raise Refused("size is the part's width, height and depth in metres, each above 0")
    seg = int(a.get("segments") or 8)
    inner = float(a.get("inner") or 0.6)
    if shape == "tube" and not 0 < inner < 1:
        raise Refused("inner is the hole's share of the tube's width, between 0 and 1")
    at = np.asarray(a["at"], float)
    R = rotation(a.get("rot") or [0, 0, 0])
    P, F = primitive(shape, seg, inner)
    X = (P * size) @ R.T + at
    paint = a.get("paint") or "surface"
    tex = texel_paint(m, paint, near_point=at)
    uv = texel_uv(m, tex["ij"])
    surf = Surface(m)
    unshare(m)
    if a.get("join"):
        return _add_joined(m, a, shape, name, X, F, tex, uv, surf)
    nw = New(m)
    Wc = None
    if m.W is not None:
        Wc = np.array([surf.weights(p) for p in X])
    src0 = int(m.src[m.F[surf.at(at)[0]][0]]) if len(m.F) else 0
    for f in F:
        nw.add(X[f], uv, None if Wc is None else Wc[f], [src0] * 3, "part")
    n0 = len(m.F)
    rebuild(m, np.ones(n0, bool), np.zeros(n0, bool), nw, {name: nw.tags("part")})
    t = m.topo()
    lo, hi = X.min(0), X.max(0)
    res = {"name": name, "triangles_added": int(len(F)), "bounds": {"min": [round(float(x), 4) for x in lo], "max": [round(float(x), 4) for x in hi]},
           "paint": {"rgb": [int(x) for x in tex["rgb"]], "how": tex["how"]}, "pieces": int(t["pieces"]),
           "weights": None if Wc is None else "from the nearest point of the model's surface"}
    return res, (f"added a {shape} {name} ({len(F)} triangles) at [{', '.join(f'{x:.3g}' for x in at)}], painted "
                 f"{tex['how']}; {int(t['pieces'])} pieces")


def _add_joined(m: Model, a: dict, shape: str, name: str, X, G, tex: dict, uv, surf: "Surface") -> tuple[dict, str]:
    """`add` with `join`: the part and the model made one surface by the sculta fork's union (join.py). Untouched
    triangles stay as they were; triangles the part's edge split keep their paint and weights where they lie; the
    part's outside takes the texel picked, the weights of the nearest old surface, and the part's name."""
    import join as JN
    t0 = m.topo()
    pieces0 = int(t0["pieces"])
    # only the pieces the part reaches go to sculta (it refuses shells that overlap, such as a cut jaw lying in its
    # mouth); every other piece stays exactly as it is
    Q = m.P[m.F]
    lo, hi = X.min(0) - 1e-4, X.max(0) + 1e-4
    near = (Q.max(1) >= lo).all(1) & (Q.min(1) <= hi).all(1)
    reached = np.unique(t0["piece_of"][near])
    if not len(reached):        # no surface near it: a part wholly inside a piece (refused below), else touching nothing
        c = X.mean(0)
        reached = np.array([p for p in range(pieces0) if ((Q[t0["piece_of"] == p].min((0, 1)) <= c)
                                                         & (Q[t0["piece_of"] == p].max((0, 1)) >= c)).all()], int)
    if not len(reached):
        raise Refused(f"the {shape} at [{', '.join(f'{x:.3g}' for x in a['at'])}] touches no part of the model, so there "
                      "is nothing to join it to: move it into the surface, or add it without join")
    sent = np.isin(t0["piece_of"], reached)
    U = JN.union(m.P, m.F[sent], X, G)
    same, on = JN.classify(m, U)
    part = np.array([same[k] < 0 and k not in on for k in range(len(U))], bool)
    if not part.any():
        raise Refused(f"the {shape} lies wholly inside the model: joined, nothing of it would show (move it out, make it "
                      "bigger, or add it without join)")
    keep = ~sent
    keep[same[same >= 0]] = True
    nw = New(m)
    parents, seams = [], 0
    for k in sorted(on):
        main, tri, bary, uvk, seam = on[k]
        W = None if m.W is None else np.array([bary[c] @ m.W[m.F[tri[c]]] for c in range(3)])
        src = np.array([m.src[m.F[tri[c]]][np.argmax(bary[c])] for c in range(3)])
        nw.add(U[k], uvk, W, src, "split")
        parents.append(main)
        seams += bool(seam)
    split = len(parents)
    src0 = int(m.src[m.F[surf.at(np.asarray(a["at"], float))[0]][0]]) if len(m.F) else 0
    for k in np.where(part)[0]:
        Wc = None if m.W is None else np.array([surf.weights(p) for p in U[k]])
        nw.add(U[k], uv, Wc, [src0] * 3, "part")
    # a split piece stays in every selection its old triangle was in; the part's outside is the new selection
    parent_new = np.r_[np.asarray(parents, int), -np.ones(int(part.sum()), int)]
    into = {}
    for sname, s in m.sel.items():
        mask = np.zeros(len(nw), bool)
        ok = parent_new >= 0
        mask[ok] = s["tris"][parent_new[ok]]
        if mask.any():
            into[sname] = mask
    into[name] = nw.tags("part")
    removed = int(len(m.F) - keep.sum())
    rebuild(m, keep, np.zeros(len(m.F), bool), nw, into)
    drop_empty_selections(m)
    t = m.topo()
    P = U[part].reshape(-1, 3)
    lo, hi = P.min(0), P.max(0)
    res = {"name": name, "joined": True, "triangles_added": int(part.sum()), "split": split,
           "triangles_removed": removed,
           "bounds": {"min": [round(float(x), 4) for x in lo], "max": [round(float(x), 4) for x in hi]},
           "paint": {"rgb": [int(x) for x in tex["rgb"]], "how": tex["how"]}, "pieces": int(t["pieces"]),
           "pieces_before": pieces0, "open_edges": int(t["open_edges"]), "across_seams": seams,
           "weights": None if m.W is None else "from the nearest point of the model's surface"}
    return res, (f"joined a {shape} {name} to the model ({int(part.sum())} triangles of it show; {split} pieces of "
                 f"split triangles keep their paint; {removed} old triangles replaced), painted {tex['how']}; "
                 f"{int(t['pieces'])} pieces (was {pieces0})")


# ---- subdivide ----------------------------------------------------------------------------------------------------------

def subdivide(m: Model, a: dict) -> tuple[dict, str]:
    name = a["select"]
    mask = region(m, name)
    cuts = int(a.get("cuts") or 1)
    if not 1 <= cuts <= 8:
        raise Refused("cuts is from 1 to 8 (each edge split into cuts + 1)")
    n = cuts + 1
    n0 = len(m.F)
    V, T, Q = _region_geometry(m, mask)
    UV = m.A["TEXCOORD_0"][m.F]
    W = None if m.W is None else m.W[m.F]
    src = m.src[m.F]
    # the points along each split edge, from its lower spot to its higher (both sides of an edge get the same places)
    split = set()
    for k in np.where(mask)[0]:
        for i in range(3):
            a_, b_ = int(T[k, i]), int(T[k, (i + 1) % 3])
            split.add((min(a_, b_), max(a_, b_)))

    def edge_pt(a_, b_, j):
        """The j-th of n-1 points on edge a_ -> b_ (j from 1), placed from the lower spot so both sides agree."""
        lo, hi = (a_, b_) if a_ < b_ else (b_, a_)
        jj = j if a_ < b_ else n - j
        return V[lo] + (V[hi] - V[lo]) * (jj / n)

    nw = New(m)
    for k in np.where(mask)[0]:
        pts, bar = {}, {}
        for i in range(n + 1):
            for j in range(n + 1 - i):
                b = np.array([n - i - j, i, j], float) / n
                bar[(i, j)] = b
                # exact places on the edges, so the neighbours' points match
                if i == 0 and 0 < j < n:
                    p = edge_pt(T[k, 0], T[k, 2], j)
                elif j == 0 and 0 < i < n:
                    p = edge_pt(T[k, 0], T[k, 1], i)
                elif i + j == n and 0 < i < n:
                    p = edge_pt(T[k, 1], T[k, 2], j)
                else:
                    p = b @ Q[k]
                pts[(i, j)] = p

        def tri(p1, p2, p3):
            bs = np.array([bar[p1], bar[p2], bar[p3]])
            nw.add([pts[p1], pts[p2], pts[p3]], bs @ UV[k], None if W is None else bs @ W[k],
                   [src[k, int(np.argmax(b))] for b in bs], "sub")

        for i in range(n):
            for j in range(n - i):
                tri((i, j), (i + 1, j), (i, j + 1))
                if i + j < n - 1:
                    tri((i + 1, j), (i + 1, j + 1), (i, j + 1))
    # neighbours across a split edge: split to match, so no crack opens
    touched = np.zeros(n0, bool)
    for k in np.where(~mask)[0]:
        hit = []
        for i in range(3):
            a_, b_ = int(T[k, i]), int(T[k, (i + 1) % 3])
            if (min(a_, b_), max(a_, b_)) in split:
                hit.append(i)
        if not hit:
            continue
        touched[k] = True
        ring = []        # the polygon's points with their barycentric places in k
        for i in range(3):
            ring.append((Q[k, i], np.eye(3)[i]))
            if i in hit:
                a_, b_ = int(T[k, i]), int(T[k, (i + 1) % 3])
                for j in range(1, n):
                    f = j / n
                    b = np.zeros(3)
                    b[i], b[(i + 1) % 3] = 1 - f, f
                    ring.append((edge_pt(a_, b_, j), b))
        if len(hit) == 1:
            # a fan from the corner across from the split edge
            i = hit[0]
            o = (i + 2) % 3
            start = [r for r in range(len(ring)) if np.allclose(ring[r][1], np.eye(3)[o])][0]
            order = ring[start:] + ring[:start]
        else:
            # a fan from the middle
            mid = (Q[k].mean(0), np.ones(3) / 3)
            order = None
        if order is not None:
            hub = order[0]
            for r in range(1, len(order) - 1):
                p1, p2 = order[r], order[r + 1]
                bs = np.array([hub[1], p1[1], p2[1]])
                nw.add([hub[0], p1[0], p2[0]], bs @ UV[k], None if W is None else bs @ W[k],
                       [src[k, int(np.argmax(b))] for b in bs], "nb")
        else:
            for r in range(len(ring)):
                p1, p2 = ring[r], ring[(r + 1) % len(ring)]
                bs = np.array([mid[1], p1[1], p2[1]])
                nw.add([mid[0], p1[0], p2[0]], bs @ UV[k], None if W is None else bs @ W[k],
                       [src[k, int(np.argmax(b))] for b in bs], "nb")
    keep = ~mask & ~touched
    # the split triangles stay in the selections their old triangle was in
    old_sel = {nm: s["tris"].copy() for nm, s in m.sel.items()}
    parents = []
    for k in np.where(mask)[0]:
        parents += [k] * (n * n)
    nb_parent = []
    for k in np.where(touched)[0]:
        cnt = sum(1 for i in range(3) if (min(int(T[k, i]), int(T[k, (i + 1) % 3])), max(int(T[k, i]), int(T[k, (i + 1) % 3]))) in split)
        sides = 3 + cnt * (n - 1)
        nb_parent += [k] * (sides - 2 if cnt == 1 else sides)
    par = np.array(parents + nb_parent, int)
    into = {}
    for nm, old in old_sel.items():
        hit = old[par]
        if hit.any():
            into[nm] = hit
    rebuild(m, keep, np.zeros(n0, bool), nw, into)
    t = m.topo()
    res = {"triangles_added": int(len(m.F) - n0), "split": int(mask.sum()), "neighbours_split": int(touched.sum()),
           "open_edges": t["open_edges"]}
    return res, (f"subdivided {name} ({int(mask.sum())} triangles, {cuts} cut{'s' if cuts > 1 else ''} an edge): "
                 f"{res['triangles_added']} triangles added, {int(touched.sum())} neighbours split to match")


# ---- weld ---------------------------------------------------------------------------------------------------------------

def weld_cmd(m: Model, a: dict) -> tuple[dict, str]:
    tol = float(a["tol"])
    if tol <= 0:
        raise Refused("tol is a distance in metres, above 0")
    from scipy.spatial import cKDTree
    unshare(m)
    n0 = len(m.F)
    open0 = m.topo()["open_edges"]
    V, corner_of = spots(m)
    within = np.ones(len(V), bool)
    if a.get("select"):
        within[:] = False
        within[np.unique(corner_of[m.F[region(m, a["select"])]])] = True
    idx = np.where(within)[0]
    root = np.arange(len(V))

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    pairs = cKDTree(V[idx]).query_pairs(tol, output_type="ndarray")
    widest = 0.0
    for i, j in pairs:
        a_, b_ = find(idx[i]), find(idx[j])
        if a_ != b_:
            root[max(a_, b_)] = min(a_, b_)
        widest = max(widest, float(np.linalg.norm(V[idx[i]] - V[idx[j]])))
    roots = np.array([find(x) for x in range(len(V))])
    groups = defaultdict(list)
    for s_, r in enumerate(roots):
        groups[r].append(s_)
    merged = sum(len(g) - 1 for g in groups.values())
    if not merged:
        raise Refused(f"no two spots are within {tol} m of each other" + (" in " + a["select"] if a.get("select") else ""))
    newV = V.copy()
    for r, g in groups.items():
        if len(g) > 1:
            newV[g] = V[g].mean(0)
    T = roots[corner_of[m.F]]
    m.P = newV[corner_of]
    flat = (T[:, 0] == T[:, 1]) | (T[:, 1] == T[:, 2]) | (T[:, 0] == T[:, 2])
    moved = (np.linalg.norm(newV - V, axis=1) > 0)[corner_of[m.F]].any(1)
    rebuild(m, ~flat, moved)
    gone = drop_empty_selections(m)
    t = m.topo()
    res = {"spots_merged": int(merged), "triangles_dropped": int(flat.sum()), "widest_gap_closed": round(widest, 6),
           "open_edges": t["open_edges"], "open_edges_before": open0, "pieces": int(t["pieces"]), "selections_gone": gone}
    return res, (f"welded spots within {tol:g} m: {merged} merged, {int(flat.sum())} triangles dropped; open edges "
                 f"{open0} -> {t['open_edges']}" + ("; a cut's two sides are 0.05 mm apart, so this may have closed one"
                                                     if tol >= 5e-5 and widest >= 4e-5 else ""))


# ---- symmetrize ---------------------------------------------------------------------------------------------------------

def split_plane(m: Model, n: np.ndarray, d: float):
    """Split every triangle the plane n.x = d crosses, exactly (corners on the plane stay where they are); the new
    corners take texture points and weights along their edge. Returns (keep mask over old, New, parent of each new,
    the points made where the plane crosses an edge)."""
    unshare(m)
    V, corner_of = spots(m)
    T = corner_of[m.F]
    s = V @ n - d
    s[np.abs(s) < 1e-7] = 0
    UV = m.A["TEXCOORD_0"][m.F]
    W = None if m.W is None else m.W[m.F]
    src = m.src[m.F]
    Q = m.P[m.F]
    nw = New(m)
    parent = []
    made = []
    keep = np.ones(len(m.F), bool)

    def cross_pt(k, i, j):
        a_, b_ = T[k, i], T[k, j]
        lo, hi = (a_, b_) if a_ < b_ else (b_, a_)
        f = s[lo] / (s[lo] - s[hi])
        p = V[lo] + f * (V[hi] - V[lo])
        p = p - n * (p @ n - d)      # on the plane exactly
        made.append(p)
        fk = s[a_] / (s[a_] - s[b_])
        b = np.zeros(3)
        b[i], b[j] = 1 - fk, fk
        return p, b

    def put(k, items):
        P3 = np.array([x[0] for x in items])
        bs = np.array([x[1] for x in items])
        nw.add(P3, bs @ UV[k], None if W is None else bs @ W[k], [src[k, int(np.argmax(b))] for b in bs])
        parent.append(k)

    for k in range(len(m.F)):
        sg = np.sign(s[T[k]])
        if not ((sg > 0).any() and (sg < 0).any()):
            continue
        keep[k] = False
        corner = [(Q[k, i], np.eye(3)[i]) for i in range(3)]
        zeros = [i for i in range(3) if sg[i] == 0]
        if zeros:
            z = zeros[0]
            i, j = (z + 1) % 3, (z + 2) % 3
            x = cross_pt(k, i, j)
            put(k, [corner[z], corner[i], x])
            put(k, [corner[z], x, corner[j]])
        else:
            lone = [i for i in range(3) if sg[i] != sg[(i + 1) % 3] and sg[i] != sg[(i + 2) % 3]][0]
            i, j = (lone + 1) % 3, (lone + 2) % 3
            x1, x2 = cross_pt(k, lone, i), cross_pt(k, lone, j)
            put(k, [corner[lone], x1, x2])
            put(k, [x1, corner[i], corner[j]])
            put(k, [x1, corner[j], x2])
    return keep, nw, np.array(parent, int), np.array(made).reshape(-1, 3)


MIRROR_ENDS = (("_l", "_r"), ("_L", "_R"), (".l", ".r"), (".L", ".R"))
MIRROR_WORDS = (("left", "right"), ("Left", "Right"))


def mirror_bones(names: list[str]) -> np.ndarray:
    """Each bone's mirror by its name: an ending _l and _r (or .l and .r), or the word left and right; else itself.
    Only the ending is matched (front_lower_l is front_lower_r's mirror, never "front_rower_r"); a pairing that is not
    both ways is dropped, so the answer is always a swap of pairs."""
    pos = {n: i for i, n in enumerate(names)}
    out = np.arange(len(names))
    for i, nm in enumerate(names):
        other = None
        for a_, b_ in MIRROR_ENDS:
            if nm.endswith(a_):
                other = nm[:-len(a_)] + b_
            elif nm.endswith(b_):
                other = nm[:-len(b_)] + a_
            if other:
                break
        if other is None:
            for a_, b_ in MIRROR_WORDS:
                if a_ in nm:
                    other = nm.replace(a_, b_)
                elif b_ in nm:
                    other = nm.replace(b_, a_)
                if other:
                    break
        if other in pos:
            out[i] = pos[other]
    for i, j in enumerate(out):
        if out[j] != i:
            out[i] = i
    return out


def symmetrize(m: Model, a: dict) -> tuple[dict, str]:
    axis = a.get("axis") or "x"
    if axis not in "xyz" or len(axis) != 1:
        raise Refused(f"axis {axis!r} is not x, y or z", ["x", "y", "z"])
    frm = a.get("from") or "+"
    if frm not in ("+", "-"):
        raise Refused(f"from {frm!r} is not + or - (the side that is kept and copied)", ["+", "-"])
    at = float(a.get("at") or 0)
    ax = "xyz".index(axis)
    n = np.zeros(3)
    n[ax] = 1 if frm == "+" else -1
    d = at * n[ax]
    n0 = len(m.F)
    lo, hi = m.bounds()
    if not lo[ax] < at < hi[ax]:
        raise Refused(f"the plane {axis} = {at:g} does not cross the model ({axis} from {lo[ax]:.3f} to {hi[ax]:.3f})")
    keep, nw, par, made = split_plane(m, n, d)
    rebuild_into = {}
    sel_old = {nm: s["tris"].copy() for nm, s in m.sel.items()}
    for nm, old in sel_old.items():
        if len(par) and old[par].any():
            rebuild_into[nm] = old[par]
    rebuild(m, keep, np.zeros(n0, bool), nw, rebuild_into)
    # keep the from side
    C = m.centroids()
    side = C @ n - d
    kept = side >= -1e-9
    removed = int((~kept).sum())
    rebuild(m, kept, np.zeros(len(m.F), bool))
    # snap the corners on the plane onto it exactly, then copy everything across, faces turned
    on = np.abs(m.P @ n - d) < 1e-5
    m.P[on, ax] = at
    # a point made where the plane crossed an edge, a hair from another corner of its own triangle on the plane (a
    # cut's own spot, or another crossing point), joins it, and the sliver between them goes: it would have no
    # texture direction (MikkTSpace gives it no tangent). Only the corners of one triangle are joined: a cut's two
    # sides share no triangle, so they stay apart
    idx = np.where(on)[0]
    if len(idx) > 1 and len(made):
        from scipy.spatial import cKDTree
        is_made = np.zeros(len(m.P), bool)
        is_made[idx] = cKDTree(made).query(m.P[idx])[0] < 1e-9
        for f in m.F:
            for i in range(3):
                c1, c2 = f[i], f[(i + 1) % 3]
                if on[c1] and on[c2] and (is_made[c1] or is_made[c2]):
                    L = np.linalg.norm(m.P[c1] - m.P[c2])
                    if 0 < L < SEAM_JOIN:
                        mv, to = (c1, c2) if is_made[c1] else (c2, c1)
                        same = np.all(np.isclose(m.P, m.P[mv], atol=1e-9, rtol=0), axis=1)
                        m.P[same] = m.P[to]
        V2, co2 = spots(m)
        T2 = co2[m.F]
        sliver = (T2[:, 0] == T2[:, 1]) | (T2[:, 1] == T2[:, 2]) | (T2[:, 0] == T2[:, 2])
        if sliver.any():
            rebuild(m, ~sliver, np.zeros(len(m.F), bool))
            on = np.abs(m.P @ n - d) < 1e-5
    Q = m.P[m.F]
    flat = (np.abs(Q[:, :, ax] - at) < 1e-9).all(1)
    src_tris = np.where(~flat)[0]
    nw2 = New(m)
    mb = None if m.W is None else mirror_bones(m.bone_names())
    for k in src_tris:
        c = m.F[k][[0, 2, 1]]
        P3 = m.P[c].copy()
        P3[:, ax] = 2 * at - P3[:, ax]
        Wk = None
        if m.W is not None:
            Wk = np.zeros((3, m.W.shape[1]))
            Wk[:, mb] = m.W[c]
        nw2.add(P3, m.A["TEXCOORD_0"][c], Wk, m.src[c], "mirror")
    sel_now = {nm: s["tris"].copy() for nm, s in m.sel.items()}
    into = {nm: mask[src_tris] for nm, mask in sel_now.items() if mask[src_tris].any()}
    on_spots = int(on.sum())
    rebuild(m, np.ones(len(m.F), bool), on[m.F].any(1), nw2, into)
    t = m.topo()
    res = {"kept_side": f"{frm}{axis}", "plane": {axis: at}, "triangles_before": n0, "triangles_removed": removed,
           "triangles_mirrored": int(len(src_tris)), "corners_on_plane": on_spots, "open_edges": t["open_edges"],
           "pieces": int(t["pieces"]), "bones_mirrored": None if mb is None else
           {m.bone_names()[i]: m.bone_names()[j] for i, j in enumerate(mb) if i != j}}
    return res, (f"made the {('-' if frm == '+' else '+')}{axis} side a mirror of the {frm}{axis} side: {removed} triangles "
                 f"removed, {len(src_tris)} copied across; {t['open_edges']} open edges")


# ---- fill ---------------------------------------------------------------------------------------------------------------

def fill(m: Model, a: dict) -> tuple[dict, str]:
    from model import holes, hole_loops
    given = [k for k in ("hole", "near", "all") if a.get(k) is not None and a.get(k) is not False]
    if len(given) != 1:
        raise Refused("fill takes one of hole (its number in the summary's holes), near ([x, y, z]: the hole nearest "
                      "it) or all: true", ["hole", "near", "all"])
    unshare(m)
    loops = hole_loops(m)
    if not loops:
        raise Refused("the model has no holes: open_edges is 0")
    hs = holes(m)
    if given[0] == "hole":
        h = int(a["hole"])
        if not 0 <= h < len(loops):
            raise Refused(f"no hole {h}; the model has {len(loops)} (the summary's holes)", list(range(len(loops))))
        pick = [h]
    elif given[0] == "near":
        p = np.asarray(a["near"], float)
        pick = [int(np.argmin([np.linalg.norm(np.asarray(x["centre"]) - p) for x in hs]))]
    else:
        pick = list(range(len(loops)))
    paint = a.get("paint") or "neighbours"
    V, corner_of = spots(m)
    T = corner_of[m.F]
    UV = m.A["TEXCOORD_0"][m.F]
    W = None if m.W is None else m.W[m.F]
    src = m.src[m.F]
    owner = {}
    for k in range(len(T)):
        for i in range(3):
            owner[(int(T[k, i]), int(T[k, (i + 1) % 3]))] = (k, i)
    tex = None
    if paint != "neighbours":
        border_tris = np.zeros(len(m.F), bool)
        for h in pick:
            for (a_, b_) in loops[h]:
                border_tris[owner[(a_, b_)][0]] = True
        tex = texel_paint(m, paint, near_mask=border_tris)
        tuv = texel_uv(m, tex["ij"])
    nw = New(m)
    for h in pick:
        edges = loops[h]
        ring = np.unique(np.array(edges).ravel())
        centre = V[ring].mean(0)
        wc = None
        if W is not None:
            wc = np.zeros(W.shape[2])
            for (a_, b_) in edges:
                k, i = owner[(a_, b_)]
                wc += W[k, i]
            wc /= max(wc.sum(), 1e-12)
        for (a_, b_) in edges:
            k, i = owner[(a_, b_)]
            j = (i + 1) % 3
            if tex is None:
                ua, ub, va, vb = strip_uv(UV[k], i)
                uv = [ub, ua, (va + vb) / 2]
            else:
                uv = tuv
            Wt = None if W is None else np.array([W[k, j], W[k, i], wc])
            nw.add([V[b_], V[a_], centre], uv, Wt, [src[k, j], src[k, i], src[k, i]], "fill")
    n0 = len(m.F)
    name = a.get("name") or "fill"
    if not good_name(name):
        raise Refused(f"{name!r} is not a name: use letters, digits, _ and -")
    rebuild(m, np.ones(n0, bool), np.zeros(n0, bool), nw, {name: nw.tags("fill")})
    t = m.topo()
    res = {"holes_filled": len(pick), "triangles_added": int(len(nw)), "open_edges": t["open_edges"], "selection": name,
           "paint": "neighbours" if tex is None else {"rgb": [int(x) for x in tex["rgb"]], "how": tex["how"]}}
    return res, (f"filled {len(pick)} hole{'s' if len(pick) > 1 else ''} with {len(nw)} triangles ({name}); "
                 f"{t['open_edges']} open edges left")


# ---- reduce -------------------------------------------------------------------------------------------------------------

def _quadric(n, p):
    d = -n @ p
    v = np.r_[n, d]
    return np.outer(v, v)


def reduce(m: Model, a: dict) -> tuple[dict, str]:
    """Half-edge collapses on spots, cheapest first by the quadric error (Garland and Heckbert), until `to` triangles.
    A spot is only folded into a neighbour where every face that keeps it can take its new texture point from a face
    across the folded edge with the same paint at that spot (so no paint smears across a seam), no face turns over, the
    open edges stay, and the surface stays a surface (the link condition)."""
    to = int(a["to"])
    n0 = len(m.F)
    if to >= n0:
        raise Refused(f"the model has {n0} triangles; to is a smaller count")
    if to < 4:
        raise Refused("to is at least 4")
    within = None
    if a.get("select"):
        within = region(m, a["select"])
    unshare(m)
    V, corner_of = spots(m)
    T = corner_of[m.F].copy()
    old_V, old_F = V.copy(), T.copy()
    UV = m.A["TEXCOORD_0"][m.F].copy()      # (m, 3, 2), changes with collapses
    W = None if m.W is None else m.W[m.F].copy()
    alive = np.ones(len(T), bool)
    Vp = V.copy()
    nV = len(V)
    tris_of = [set() for _ in range(nV)]
    for k in range(len(T)):
        for i in range(3):
            tris_of[T[k, i]].add(k)
    allowed = np.ones(nV, bool)
    if within is not None:
        allowed[:] = False
        allowed[np.unique(T[within])] = True
        # spots on the selection's border stay, so the rest is untouched
        for k in np.where(~within)[0]:
            allowed[T[k]] = False
    # open edges stay: their spots are never folded
    cnt = edge_use(T)
    boundary = np.zeros(nV, bool)
    for (a_, b_), c in cnt.items():
        if c != 2:
            boundary[[a_, b_]] = True
    Qs = np.zeros((nV, 4, 4))
    Qf = m.P[m.F]
    fn = face_normals(Qf)
    ar = area(Qf)
    for k in range(len(T)):
        q = _quadric(fn[k], Qf[k, 0]) * max(ar[k], 1e-12)
        for i in range(3):
            Qs[T[k, i]] += q

    def neighbours(s_):
        out = set()
        for k in tris_of[s_]:
            out.update(T[k].tolist())
        out.discard(s_)
        return out

    def cost(u, v):
        q = Qs[u] + Qs[v]
        p = np.r_[Vp[v], 1]
        return float(p @ q @ p)

    def corner_index(k, s_):
        return int(np.where(T[k] == s_)[0][0])

    def uv_turn(k):
        U3 = UV[k]
        return np.sign((U3[1, 0] - U3[0, 0]) * (U3[2, 1] - U3[0, 1]) - (U3[1, 1] - U3[0, 1]) * (U3[2, 0] - U3[0, 0]))

    def plan(u, v):
        """None if folding u into v is not allowed, else {k: new texture point for u's corner in k}."""
        if not allowed[u] or boundary[u]:
            return None
        both = [k for k in tris_of[u] if v in T[k]]
        if len(both) != 2:
            return None
        # link condition: the spots next to both are exactly the two faces' third corners
        common = neighbours(u) & neighbours(v)
        thirds = set()
        for k in both:
            thirds.update(x for x in T[k].tolist() if x not in (u, v))
        if common != thirds:
            return None
        new_uv = {}
        for k in tris_of[u]:
            if k in both:
                continue
            iu = corner_index(k, u)
            # a face that keeps u: its paint at u must match one of the two folded faces' paint at u, to take theirs
            # at v
            src_k = None
            for kb in both:
                # the same paint at u, and the texture the same way round (a mirror's two halves share their texture
                # points at the seam, turned over)
                if np.abs(UV[kb, corner_index(kb, u)] - UV[k, iu]).max() < 1e-6 and uv_turn(kb) == uv_turn(k):
                    src_k = kb
                    break
            if src_k is None:
                return None
            new_uv[k] = UV[src_k, corner_index(src_k, v)]
            # no face turns over or goes flat, on the surface or in the texture (a fold across a mirror's seam would
            # give a face half of each side's paint, the wrong way round)
            P3 = Vp[T[k]].copy()
            n_old = np.cross(P3[1] - P3[0], P3[2] - P3[0])
            P3[iu] = Vp[v]
            n_new = np.cross(P3[1] - P3[0], P3[2] - P3[0])
            ln, lo_ = np.linalg.norm(n_new), np.linalg.norm(n_old)
            if ln < 1e-12 or n_new @ n_old < 0.2 * ln * lo_:
                return None
            U3 = UV[k].copy()
            a_old = (U3[1, 0] - U3[0, 0]) * (U3[2, 1] - U3[0, 1]) - (U3[1, 1] - U3[0, 1]) * (U3[2, 0] - U3[0, 0])
            U3[iu] = new_uv[k]
            a_new = (U3[1, 0] - U3[0, 0]) * (U3[2, 1] - U3[0, 1]) - (U3[1, 1] - U3[0, 1]) * (U3[2, 0] - U3[0, 0])
            if a_old * a_new <= 0 or abs(a_new) < 1e-12:
                return None
        return new_uv

    heap = []
    stamp = np.zeros(nV, int)

    def push(u):
        for v in neighbours(u):
            heapq.heappush(heap, (cost(u, v), u, v, stamp[u], stamp[v]))

    for u in range(nV):
        if allowed[u] and not boundary[u]:
            push(u)
    count = n0
    folds = 0
    while count > to and heap:
        c, u, v, su, sv = heapq.heappop(heap)
        if su != stamp[u] or sv != stamp[v] or not len(tris_of[u]):
            continue
        p = plan(u, v)
        if p is None:
            continue
        both = [k for k in tris_of[u] if v in T[k]]
        for k in both:
            alive[k] = False
            for s_ in T[k]:
                tris_of[s_].discard(k)
        for k, uv in p.items():
            iu = corner_index(k, u)
            UV[k, iu] = uv
            if W is not None:
                kv = next(iter(tris_of[v]))
                W[k, iu] = W[kv, corner_index(kv, v)]
            T[k, iu] = v
            tris_of[v].add(k)
        tris_of[u] = set()
        Qs[v] += Qs[u]
        count -= 2
        folds += 1
        stamp[v] += 1
        stamp[u] += 1
        for s_ in neighbours(v) | {v}:
            stamp[s_] += 1
        for s_ in neighbours(v) | {v}:
            if allowed[s_] and not boundary[s_]:
                push(s_)
    if not folds:
        raise Refused("no spot can be folded without smearing paint across a texture seam, turning a face over or moving "
                      "an open edge" + (" inside the selection" if within is not None else "") +
                      "; nothing was reduced (a model whose every face has its own piece of texture cannot be)")
    # write it back into the soup
    keep = alive
    m.P = Vp[T].reshape(-1, 3)
    m.A["TEXCOORD_0"] = UV.reshape(-1, 2)
    if W is not None:
        m.W = W.reshape(-1, W.shape[2])
    moved = (T != old_F).any(1)
    rebuild(m, keep, moved)
    gone = drop_empty_selections(m)
    # how far the outline moved: each old spot's distance to the new surface
    Qn = m.P[m.F]
    probe = old_V if len(old_V) <= 4000 else old_V[np.linspace(0, len(old_V) - 1, 4000).astype(int)]
    dist = np.array([closest(Qn, p)[0].min() for p in probe])
    t = m.topo()
    reached = len(m.F) <= to
    res = {"triangles_before": n0, "triangles": int(len(m.F)), "to": to, "reached": bool(reached), "folds": folds,
           "outline_change_m": {"largest": round(float(dist.max()), 4), "mean": round(float(dist.mean()), 5),
                                "spots_measured": int(len(probe))},
           "open_edges": t["open_edges"], "pieces": int(t["pieces"]), "selections_gone": gone}
    if not reached:
        res["stopped"] = ("no more folds keep the paint, the open edges and the faces' facing" +
                          (" inside the selection" if within is not None else ""))
    return res, (f"reduced {n0} to {len(m.F)} triangles" + ("" if reached else f" (asked {to}: {res['stopped']})") +
                 f"; the surface moved up to {dist.max() * 100:.1f} cm")
