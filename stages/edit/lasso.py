"""Selecting by what a picture shows (D50): `lasso` (the triangles inside a polygon drawn on a named view, as `look`
draws it), `pick` (the triangle under one pixel) and `linked` (grow from triangles across shared edges while the paint
stays near theirs: Blender's "select linked" with a paint limit). One camera for `look`, `lasso` and `pick`, so a
polygon drawn on a `look` picture is read with exactly the camera that drew it. At rest only. No model, CPU only.

Pictures: (0, 0) is the top-left corner, x to the right, y down, in pixels of a `size` picture. On a `look` sheet the
k-th view starts at x = k * size: subtract that. `select`'s own zoomed pictures are not a view's camera.
"""
from __future__ import annotations

import numpy as np

import raster as RA
from model import Model, Refused

SEEN_DEPTH = 0.005    # our pick (D50): a triangle smaller than a pixel is seen when its middle is within 0.5% of the
                      # view's depth span of the nearest surface there


def frame(m: Model, X=None):
    """The frame `look` draws in: the frame when opened joined with the current (posed) bounds."""
    lo, hi = np.array(m.meta["frame"]["min"]), np.array(m.meta["frame"]["max"])
    if X is not None:
        used = X[np.unique(m.F)]
        lo, hi = np.minimum(lo, used.min(0)), np.maximum(hi, used.max(0))
    return lo, hi


def camera(m: Model, v, lo, hi):
    """(name, Camera) for a named view (turned to the model's front) or {from, at}."""
    if isinstance(v, str):
        if v not in RA.VIEWS:
            raise Refused(f"no view named {v!r}", tuple(RA.VIEWS))
        return v, RA.named(v, lo, hi, m.front())
    if isinstance(v, dict) and set(v) == {"from", "at"}:
        try:
            return "camera", RA.custom(v["from"], v["at"])
        except ValueError as e:
            raise Refused(str(e)) from e
    raise Refused("a view is a name or {from, at}", [*RA.VIEWS, "{from, at}"])


def rest_camera(m: Model, v):
    lo, hi = frame(m, m.P)
    return camera(m, v, lo, hi)


def inside(px: np.ndarray, py: np.ndarray, poly: np.ndarray) -> np.ndarray:
    """Even-odd rule: are the points (px, py) inside the polygon (k, 2)?"""
    px, py = np.asarray(px, float), np.asarray(py, float)
    out = np.zeros(px.shape, bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if y1 == y2:
            continue
        cross = (y1 > py) != (y2 > py)
        xs = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
        out ^= cross & (px < xs)
    return out


def _size(a) -> int:
    s = int(a.get("size") or 512)
    if not 64 <= s <= 2048:
        raise Refused("size is the picture's size in pixels, 64 to 2048 (look's default 512)")
    return s


def lasso(m: Model, a: dict) -> np.ndarray:
    """The triangles whose middles project inside the polygon; with through false (default) only those seen there."""
    pts = np.asarray(a.get("points") or [], float)
    if pts.ndim != 2 or pts.shape[1] != 2 or len(pts) < 3 or not np.isfinite(pts).all():
        raise Refused("a lasso's points are at least 3 [x, y] picture pixels, (0, 0) the top-left corner")
    size = _size(a)
    name, cam = rest_camera(m, a.get("view"))
    X = m.P
    sx, sy, _ = cam.project(m.centroids(), size)
    mid_in = inside(sx, sy, pts)
    if a.get("through"):
        mask = mid_in
    else:
        tid, _, zb = RA.rasterise(X, m.F, cam, size, depth=True)
        ys, xs = np.mgrid[0:size, 0:size]
        pix_in = inside(xs + 0.5, ys + 0.5, pts)
        owns = np.zeros(len(m.F), bool)
        t = tid[pix_in & (tid >= 0)]
        owns[t] = True
        covers = np.zeros(len(m.F), bool)
        covers[tid[tid >= 0]] = True
        _, _, z_all = cam.project(X[np.unique(m.F)], size)
        span = max(float(z_all.max() - z_all.min()), 1e-9)
        _, _, zc = cam.project(m.centroids(), size)
        ix = np.clip(np.floor(sx).astype(int), 0, size - 1)
        iy = np.clip(np.floor(sy).astype(int), 0, size - 1)
        zpix = zb[iy, ix]
        small_seen = ~covers & ((zpix == -np.inf) | (zc >= zpix - SEEN_DEPTH * span))
        mask = mid_in & (owns | small_seen)
    if not mask.any():
        raise Refused(f"nothing seen inside that lasso on {name}; try through: true, or check the points against a "
                      f"look of size {size}")
    return mask


def pick_at(m: Model, a: dict) -> dict:
    """What lies under one pixel of a view: {triangle, point, normal, colour, piece, selections, depth_m}."""
    at = np.asarray(a.get("at") or [], float)
    if at.shape != (2,) or not np.isfinite(at).all():
        raise Refused("at is one [x, y] picture pixel, (0, 0) the top-left corner")
    size = _size(a)
    name, cam = rest_camera(m, a.get("view"))
    x, y = int(np.floor(at[0])), int(np.floor(at[1]))
    if not (0 <= x < size and 0 <= y < size):
        raise Refused(f"[{at[0]:g}, {at[1]:g}] is outside a {size} px picture")
    tid, bary, zb = RA.rasterise(m.P, m.F, cam, size, depth=True)
    t = int(tid[y, x])
    if t < 0:
        return {"triangle": None, "view": name, "at": [x, y]}
    b = bary[y, x]
    Q = m.P[m.F[t]]
    p = b @ Q
    n = np.cross(Q[1] - Q[0], Q[2] - Q[0])
    n = n / max(np.linalg.norm(n), 1e-12)
    out = {"triangle": t, "view": name, "at": [x, y], "point": [round(float(v), 4) for v in p],
           "normal": [round(float(v), 4) for v in n], "piece": int(m.topo()["piece_of"][t]),
           "selections": [k for k, s in m.sel.items() if s["tris"][t]]}
    if "baseColor" in m.tex:
        uv = b @ m.A["TEXCOORD_0"][m.F[t]]
        out["colour"] = [int(v) for v in (RA.texel(m.tex["baseColor"], uv) * 255).round()]
    _, _, z_all = cam.project(m.P[np.unique(m.F)], size)
    out["depth_m"] = round(float(z_all.max() - zb[y, x]), 4)
    return out


def pick(m: Model, a: dict) -> np.ndarray:
    if "through" in a:
        raise Refused("pick takes the one triangle seen under the pixel; through is not taken (use lasso)")
    r = pick_at(m, a)
    if r["triangle"] is None:
        raise Refused(f"no triangle under [{r['at'][0]}, {r['at'][1]}] on {r['view']}: that pixel is background")
    mask = np.zeros(len(m.F), bool)
    mask[r["triangle"]] = True
    return mask


def tri_paint(m: Model) -> np.ndarray:
    """Each triangle's paint (m, 3): the mean of 28 points spread over its texture, pulled halfway to its middle."""
    if "baseColor" not in m.tex or "TEXCOORD_0" not in m.A:
        raise Refused("the model has no base colour texture to select by paint")
    tex = m.tex["baseColor"]
    H, W = tex.shape[:2]
    k = np.arange(7)
    a, b = np.meshgrid(k, k, indexing="ij")
    keep = a + b <= 6
    bary = np.c_[a[keep], b[keep], 6 - a[keep] - b[keep]] / 6.0
    bary = (bary + 1 / 3) / 2
    uv = np.einsum("pk,tkc->tpc", bary, m.A["TEXCOORD_0"][m.F])
    i = np.clip((uv[..., 1] * H).astype(int), 0, H - 1)
    j = np.clip((uv[..., 0] * W).astype(int), 0, W - 1)
    return tex[i, j, :3].astype(float).mean(1)


def linked(m: Model, start: np.ndarray, within: float = 90) -> np.ndarray:
    """Grow from `start` across shared edges (welded spots, never across a cut) to each neighbour whose paint is within
    `within` (sum of R, G, B differences) of the start triangles' mean paint."""
    if not start.any():
        raise Refused("linked's from holds no triangle")
    T = m.topo()["T"]
    paint = tri_paint(m)
    ref = paint[start].mean(0)
    near = np.abs(paint - ref).sum(1) <= within
    key = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
    tri = np.tile(np.arange(len(T)), 3)
    ok = key[:, 0] != key[:, 1]
    _, inv = np.unique(key[ok], axis=0, return_inverse=True)
    inv, tri = inv.ravel(), tri[ok]
    order = np.argsort(inv, kind="stable")
    e, t = inv[order], tri[order]
    nb: dict[int, list[int]] = {}
    for i in range(len(e) - 1):
        j = i + 1
        while j < len(e) and e[j] == e[i]:
            nb.setdefault(int(t[i]), []).append(int(t[j]))
            nb.setdefault(int(t[j]), []).append(int(t[i]))
            j += 1
    out = start.copy()
    stack = list(np.where(start)[0])
    while stack:
        k = stack.pop()
        for n in nb.get(int(k), ()):
            if not out[n] and near[n]:
                out[n] = True
                stack.append(n)
    return out
