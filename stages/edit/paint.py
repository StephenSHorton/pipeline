"""The paint under the model's triangles: every base-colour texel a triangle covers, with its colour, its brightness
and the point on the surface it paints (the `paint_at`, `slice` and `cut` commands use it). Brightness is
0.3 R + 0.59 G + 0.11 B on 0..1, as the animate work's darkest-paint finder measured it. No model, CPU only."""
from __future__ import annotations

import numpy as np

from model import Model, Refused

LUM = np.array([0.3, 0.59, 0.11])


def texels(m: Model) -> dict:
    """{tri (k,), ij (k, 2) texel row and column, rgb (k, 3) 0..255, lum (k,), point (k, 3)} over all triangles, worked
    out once per change (kept on the model with its other worked-out facts)."""
    t = m.topo()
    if "texels" in t:
        return t["texels"]
    if "baseColor" not in m.tex:
        raise Refused("the model has no base colour texture to read paint from")
    tex = m.tex["baseColor"]
    H, W = tex.shape[:2]
    UV = m.A["TEXCOORD_0"][m.F] * [W, H]          # (m, 3, 2) in texels
    Q = m.P[m.F]
    tris, ijs, pts = [], [], []
    for k in range(len(m.F)):
        u = UV[k]
        x0, x1 = int(np.floor(u[:, 0].min())), int(np.ceil(u[:, 0].max()))
        y0, y1 = int(np.floor(u[:, 1].min())), int(np.ceil(u[:, 1].max()))
        xs, ys = np.meshgrid(np.arange(max(x0, 0), min(x1, W - 1) + 1) + 0.5, np.arange(max(y0, 0), min(y1, H - 1) + 1) + 0.5)
        (ax, bx, cx), (ay, by, cy) = u[:, 0], u[:, 1]
        den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        found = False
        if abs(den) > 1e-12 and xs.size:
            w0 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / den
            w1 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / den
            w2 = 1 - w0 - w1
            ins = (w0 >= -1e-9) & (w1 >= -1e-9) & (w2 >= -1e-9)
            if ins.any():
                b = np.stack([w0[ins], w1[ins], w2[ins]], 1)
                ijs.append(np.stack([ys[ins] - 0.5, xs[ins] - 0.5], 1).astype(int))
                pts.append(b @ Q[k])
                tris.append(np.full(ins.sum(), k))
                found = True
        if not found:    # a triangle smaller than a texel: the texel under its middle
            c = u.mean(0)
            ijs.append(np.array([[min(max(int(c[1]), 0), H - 1), min(max(int(c[0]), 0), W - 1)]]))
            pts.append(Q[k].mean(0)[None])
            tris.append(np.array([k]))
    ij = np.concatenate(ijs)
    rgb = tex[ij[:, 0], ij[:, 1], :3].astype(int)
    out = {"tri": np.concatenate(tris), "ij": ij, "rgb": rgb, "lum": rgb @ LUM / 255, "point": np.concatenate(pts),
           "size": (H, W)}
    t["texels"] = out
    return out


def under(m: Model, mask: np.ndarray) -> dict:
    T = texels(m)
    k = mask[T["tri"]]
    return {key: (v[k] if isinstance(v, np.ndarray) else v) for key, v in T.items()}


def darkest(m: Model, mask: np.ndarray) -> dict:
    """The darkest texel under the masked triangles: {ij, rgb, lum, point, tri}."""
    T = under(m, mask)
    if not len(T["tri"]):
        raise Refused("no paint under those triangles")
    i = int(np.argmin(T["lum"]))
    return {"ij": T["ij"][i], "rgb": T["rgb"][i], "lum": float(T["lum"][i]), "point": T["point"][i], "tri": int(T["tri"][i])}


def nearest_colour(m: Model, rgb) -> dict:
    """The texel of the whole texture nearest in colour to rgb (a cap takes a texel already painted; painting new
    texels comes with the paint commands)."""
    tex = m.tex["baseColor"][..., :3].astype(int)
    d = np.abs(tex - np.asarray(rgb, int)).sum(-1)
    i, j = np.unravel_index(int(np.argmin(d)), d.shape)
    return {"ij": np.array([i, j]), "rgb": tex[i, j], "off": int(d[i, j])}


def cap_uv(ij, size, n: int) -> np.ndarray:
    """(n, 3, 2) texture points for n cap triangles: a small triangle inside one texel (so nearest filtering paints
    the whole cap that texel's colour, and the triangle still has a texture direction for its tangent)."""
    H, W = size
    c = np.array([(ij[1] + 0.5) / W, (ij[0] + 0.5) / H])
    o = np.array([0.3 / W, 0.3 / H])
    tri = np.array([c + [-o[0], o[1]], c + [o[0], o[1]], c + [0, -o[1]]])
    return np.broadcast_to(tri, (n, 3, 2)).copy()
