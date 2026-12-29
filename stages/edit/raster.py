"""The edit worker's eyes: pictures of the model in the PSX look, textured with nearest texels, drawn on the CPU.

Started from the proof's tools/texquad.py (a numpy rasteriser that drew base colour with nearest filtering and one
light). Here each picture is drawn in two passes: the triangles are rasterised once into a triangle-and-barycentric
buffer, then the colours come from that buffer: base colour (nearest texel) times the occlusion map, lit by two
lights from the face's own normal (flat shading), or a colour per part, bone or weight. Metal is drawn by what it
reflects (studio.py, D65). Orthographic cameras.

Named views, for a model facing +Z with +Y up (the master contract). A model whose asset.json declares another front
(axes.front: -z, +x or -x) gets every named view turned with it, so `front` always shows its face:
  front          from in front (+Z), looking back along -Z
  back           from behind (-Z)
  right, left    from the model's own right (-X) and left (+X); the right view shows it facing right, as the drawn
                 right view does
  top            from above, its front at the bottom of the picture
  three_quarter  from in front, above and to its left
A camera {from, at} looks from `from` toward `at` and shows a square of side |from - at| around `at`.
No model, CPU only.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

import studio

VIEWS = {
    "front": ((0, 0, 1), (0, 1, 0)),
    "back": ((0, 0, -1), (0, 1, 0)),
    "right": ((-1, 0, 0), (0, 1, 0)),
    "left": ((1, 0, 0), (0, 1, 0)),
    "top": ((0, 1, 0), (0, 0, -1)),
    "three_quarter": ((0.75, 0.55, 1.0), (0, 1, 0)),
}
BG = np.array([0.16, 0.16, 0.17])          # graphite
ACID = np.array([0.83, 1.0, 0.23])         # the one accent
PALETTE = np.array([[0.90, 0.33, 0.25], [0.25, 0.55, 0.95], [0.95, 0.75, 0.20], [0.35, 0.80, 0.45],
                    [0.75, 0.40, 0.90], [0.20, 0.80, 0.85], [0.95, 0.50, 0.70], [0.60, 0.60, 0.30],
                    [0.55, 0.35, 0.20], [0.85, 0.85, 0.85], [0.40, 0.40, 0.75], [0.95, 0.60, 0.35]])
L1 = np.array([0.45, 0.8, 0.55]) / np.linalg.norm([0.45, 0.8, 0.55])
L2 = np.array([-0.6, 0.2, -0.5]) / np.linalg.norm([-0.6, 0.2, -0.5])


class Camera:
    def __init__(self, d, up, centre, half):
        d = np.asarray(d, float)
        d = d / np.linalg.norm(d)
        up = np.asarray(up, float)
        if abs(np.dot(up / np.linalg.norm(up), d)) > 0.999:
            up = np.array([0.0, 0.0, -1.0]) if abs(d[1]) > 0.9 else np.array([0.0, 1.0, 0.0])
        r = np.cross(up, d)
        r /= np.linalg.norm(r)
        self.r, self.u, self.d = r, np.cross(d, r), d
        self.c = np.asarray(centre, float)
        self.half = float(half)

    def project(self, X, size):
        q = X - self.c
        sx = (q @ self.r / self.half * 0.5 + 0.5) * size
        sy = (0.5 - q @ self.u / self.half * 0.5) * size
        return sx, sy, q @ self.d

    def axis_of(self, v) -> str | None:
        """The model axis a screen direction runs along (e.g. '+z'), or None."""
        for i, n in enumerate("xyz"):
            if abs(abs(v[i]) - 1) < 1e-6:
                return ("+" if v[i] > 0 else "-") + n
        return None


FRONTS = ("+z", "-z", "+x", "-x")


def turn_to(front: str | None):
    """The turn about +y that takes the contract's front (+z) to the model's declared front (asset.json axes.front)."""
    a = {"+z": 0.0, "+x": 90.0, "-z": 180.0, "-x": -90.0}.get(front or "+z", 0.0)
    c, s = np.cos(np.radians(a)), np.sin(np.radians(a))
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def named(view: str, lo, hi, front: str | None = None) -> Camera:
    d, up = VIEWS[view]
    R = turn_to(front)
    d, up = R @ np.asarray(d, float), R @ np.asarray(up, float)
    c = (np.asarray(lo) + np.asarray(hi)) / 2
    cam = Camera(d, up, c, 1.0)
    box = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    q = box - c
    cam.half = max(np.abs(q @ cam.r).max(), np.abs(q @ cam.u).max(), 1e-3) * 1.12
    return cam


def custom(frm, at) -> Camera:
    frm, at = np.asarray(frm, float), np.asarray(at, float)
    dist = np.linalg.norm(frm - at)
    if dist < 1e-6:
        raise ValueError("the camera's from and at are the same point")
    return Camera(frm - at, (0, 1, 0), at, dist / 2)


def rasterise(X: np.ndarray, F: np.ndarray, cam: Camera, size: int, depth: bool = False):
    """(tri id (H, W) or -1, barycentrics (H, W, 3)) for the corners X (n, 3) and triangles F; with depth, also the
    depth buffer (H, W): q . d, larger is nearer the camera, -inf over the background."""
    sx, sy, sz = cam.project(X, size)
    tid = np.full((size, size), -1, np.int64)
    bary = np.zeros((size, size, 3))
    zb = np.full((size, size), -np.inf)
    TX, TY, TZ = sx[F], sy[F], sz[F]
    x0s = np.floor(TX.min(1)).clip(0, size - 1).astype(int)
    x1s = np.ceil(TX.max(1)).clip(0, size - 1).astype(int)
    y0s = np.floor(TY.min(1)).clip(0, size - 1).astype(int)
    y1s = np.ceil(TY.max(1)).clip(0, size - 1).astype(int)
    vis = (TX.max(1) >= 0) & (TX.min(1) < size) & (TY.max(1) >= 0) & (TY.min(1) < size)
    for t in np.where(vis)[0]:
        x0, x1, y0, y1 = x0s[t], x1s[t], y0s[t], y1s[t]
        (ax, bx, cx), (ay, by, cy) = TX[t], TY[t]
        den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(den) < 1e-12:
            continue
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        w0 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / den
        w1 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / den
        w2 = 1 - w0 - w1
        ins = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not ins.any():
            continue
        z = w0 * TZ[t, 0] + w1 * TZ[t, 1] + w2 * TZ[t, 2]
        sub = zb[y0:y1 + 1, x0:x1 + 1]
        mk = ins & (z > sub)
        if not mk.any():
            continue
        sub[mk] = z[mk]
        tid[y0:y1 + 1, x0:x1 + 1][mk] = t
        bary[y0:y1 + 1, x0:x1 + 1][mk] = np.stack([w0, w1, w2], -1)[mk]
    return (tid, bary, zb) if depth else (tid, bary)


def texel(tex: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """Nearest texel (0..1 floats, RGB) at texture points uv (..., 2)."""
    h, w = tex.shape[:2]
    tx = np.clip((uv[..., 0] * w).astype(int), 0, w - 1)
    ty = np.clip((uv[..., 1] * h).astype(int), 0, h - 1)
    return tex[ty, tx, :3].astype(float) / 255


def shade(X, F, cam) -> np.ndarray:
    """Flat light per triangle: two lights and some ambient, both faces lit (an opened mouth shows its inside)."""
    n = np.cross(X[F[:, 1]] - X[F[:, 0]], X[F[:, 2]] - X[F[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    facing = (n @ cam.d) < 0
    n[facing] *= -1
    return np.clip(0.38 + 0.62 * np.maximum(n @ L1, 0) + 0.22 * np.maximum(n @ L2, 0), 0, 1.15)


def picture(m, X: np.ndarray, cam: Camera, size: int, colour_by: str = "paint", highlight: np.ndarray | None = None,
            ticks: bool = False, label: str = "", parts: dict | None = None, bones_at=None,
            wire: bool = False) -> Image.Image:
    """One picture of the corners X (the model at rest or posed). parts: name -> triangle mask (colour_by part);
    bones_at: (heads, tails, names) to draw the skeleton over the picture; wire: darken the pixels where one visible
    triangle meets another (the edges a person sees, never those hidden behind the surface)."""
    F = m.F
    tid, bary = rasterise(X, F, cam, size)
    hit = tid >= 0
    img = np.broadcast_to(BG, (size, size, 3)).copy()
    t = tid[hit]
    b = bary[hit]
    sh = shade(X, F, cam)[t][:, None]
    UV = m.A["TEXCOORD_0"]
    uv = np.einsum("pk,pkj->pj", b, UV[F[t]])
    tex = m.tex
    if colour_by == "paint" or colour_by == "part":
        if "baseColor" in tex:
            col = texel(tex["baseColor"], uv)
            if "occlusion" in tex:
                col = col * (0.55 + 0.45 * texel(tex["occlusion"], uv)[:, :1])
        else:
            mat = (m.g.J.get("materials") or [{}])[0]
            col = np.broadcast_to(np.array(mat.get("pbrMetallicRoughness", {}).get("baseColorFactor", [0.8, 0.8, 0.8, 1])[:3]),
                                  (len(t), 3)).copy()
        if colour_by == "part":
            col = 0.35 * col + 0.65 * 0.55
            for k, (name, mask) in enumerate((parts or {}).items()):
                on = mask[t]
                col[on] = PALETTE[k % len(PALETTE)]
    elif colour_by == "bone":
        Wc = np.einsum("pk,pkj->pj", b, m.W[F[t]])
        col = PALETTE[np.argmax(Wc, 1) % len(PALETTE)]
    elif colour_by.startswith("weight:"):
        j = m.bone_names().index(colour_by.split(":", 1)[1])
        wv = np.clip(np.einsum("pk,pk->p", b, m.W[F[t], j]), 0, 1)[:, None]
        cold, hot = np.array([0.10, 0.12, 0.45]), np.array([1.0, 0.25, 0.10])
        col = np.where(wv > 0.999, ACID, cold + (hot - cold) * wv)
    else:
        raise ValueError(colour_by)
    out = np.clip(col * sh, 0, 1)
    if colour_by == "paint" and "baseColor" in tex and "metallicRoughness" in tex:
        mf, rf = m.factors()
        mr = texel(tex["metallicRoughness"], uv)
        on = mr[:, 2] * mf > 0
        if on.any():
            N = studio.normals(m, X, t[on], b[on], uv[on], cam.d)
            ao = texel(tex["occlusion"], uv[on])[:, 0] if "occlusion" in tex else 1.0
            shine = studio.shine(texel(tex["baseColor"], uv[on]), mr[on, 1] * rf, N, cam.d, L1, ao)
            much = mr[on, 2:3] * mf
            out[on] = out[on] * (1 - much) + shine * much
    if highlight is not None:
        on = highlight[t]
        out[on] = 0.45 * out[on] + 0.55 * ACID
    img[hit] = out
    if wire:
        edge = np.zeros((size, size), bool)
        edge[:, 1:] |= tid[:, 1:] != tid[:, :-1]
        edge[1:, :] |= tid[1:, :] != tid[:-1, :]
        edge &= hit
        img[edge] = img[edge] * 0.25 + 0.04
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
    dr = ImageDraw.Draw(im)
    if highlight is not None:   # the selection's outline: pixels where it meets anything else
        sel = np.zeros((size, size), bool)
        sel[hit] = highlight[t]
        edge = sel & ~(np.roll(sel, 1, 0) & np.roll(sel, -1, 0) & np.roll(sel, 1, 1) & np.roll(sel, -1, 1))
        arr = np.asarray(im).copy()
        arr[edge] = (ACID * 255).astype(np.uint8)
        im = Image.fromarray(arr)
        dr = ImageDraw.Draw(im)
    if bones_at is not None:
        heads, tails, names = bones_at
        hx, hy, _ = cam.project(np.asarray(heads, float), size)
        tx, ty, _ = cam.project(np.asarray(tails, float), size)
        for k in range(len(names)):
            dr.line([(hx[k], hy[k]), (tx[k], ty[k])], fill=(240, 240, 240), width=2)
            dr.ellipse([hx[k] - 3, hy[k] - 3, hx[k] + 3, hy[k] + 3], fill=tuple(int(255 * v) for v in ACID))
            if colour_by == "bone":
                dr.text((hx[k] + 4, hy[k] - 10), names[k], fill=(240, 240, 240))
    if colour_by == "part" and parts:
        for k, name in enumerate(parts):
            c = tuple(int(255 * v) for v in PALETTE[k % len(PALETTE)])
            y0 = (36 if ticks else 22) + 14 * k
            dr.rectangle([6, y0, 16, y0 + 10], fill=c)
            dr.text((20, y0 - 1), name, fill=(235, 235, 235))
    if ticks:
        ruler(dr, cam, size)
    if label:
        dr.text((6, 5), label, fill=(235, 235, 235))
    return im


def layered(layers: list[dict], cam: Camera, size: int, ticks: bool = False, label: str = "", wire: bool = False) -> Image.Image:
    """One picture of several meshes together, each in its own paint (the inside parts and what is left of the skin, D61).
    A layer: {X, F, UV, tex: {baseColor, occlusion?, metallicRoughness?}, factors?, shell?}; a shell's back faces, seen through
    its opening, are dark. factors (metallic, roughness): metal is drawn by what it reflects (D65), from its faces' own normals."""
    at = np.cumsum([0] + [len(y["X"]) for y in layers])
    X = np.concatenate([y["X"] for y in layers])
    F = np.concatenate([y["F"] + a for y, a in zip(layers, at)])
    UV = np.concatenate([y["UV"] for y in layers])
    own = np.repeat(np.arange(len(layers)), [len(y["F"]) for y in layers])
    tid, bary = rasterise(X, F, cam, size)
    hit = tid >= 0
    img = np.broadcast_to(BG, (size, size, 3)).copy()
    t = tid[hit]
    uv = np.einsum("pk,pkj->pj", bary[hit], UV[F[t]])
    col = np.full((len(t), 3), 0.7)
    away = np.cross(X[F[:, 1]] - X[F[:, 0]], X[F[:, 2]] - X[F[:, 0]]) @ cam.d < 0
    for i, y in enumerate(layers):
        on = own[t] == i
        if "baseColor" in y["tex"]:
            col[on] = texel(y["tex"]["baseColor"], uv[on])
        if "occlusion" in y["tex"]:
            col[on] *= 0.55 + 0.45 * texel(y["tex"]["occlusion"], uv[on])[:, :1]
        if y.get("shell"):
            col[on & away[t]] *= 0.3
    out = np.clip(col * shade(X, F, cam)[t][:, None], 0, 1)
    for i, y in enumerate(layers):
        metal, rough = y.get("factors") or (0.0, 1.0)
        on = (own[t] == i) & ~(away[t] & bool(y.get("shell")))
        if metal > 0 and on.any():
            mr = texel(y["tex"]["metallicRoughness"], uv[on]) if "metallicRoughness" in y["tex"] else np.ones((on.sum(), 3))
            n = np.cross(X[F[:, 1]] - X[F[:, 0]], X[F[:, 2]] - X[F[:, 0]])[t[on]]
            n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12) * np.where(away[t[on]], -1.0, 1.0)[:, None]
            much = mr[:, 2:] * metal
            out[on] = out[on] * (1 - much) + studio.shine(col[on], mr[:, 1] * rough, n, cam.d, L1) * much
    img[hit] = out
    if wire:
        edge = np.zeros((size, size), bool)
        edge[:, 1:] |= tid[:, 1:] != tid[:, :-1]
        edge[1:, :] |= tid[1:, :] != tid[:-1, :]
        img[edge & hit] = img[edge & hit] * 0.25 + 0.04
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
    dr = ImageDraw.Draw(im)
    if ticks:
        ruler(dr, cam, size)
    if label:
        dr.text((6, 5), label, fill=(235, 235, 235))
    return im


def ruler_ticks(cam: Camera, size: int):
    """The ruler's ticks: (along_x, pixel, value, major, axis name). The value is the model's own coordinate on the axis
    the screen runs along: where the screen runs along a negative axis (-z on a camera from +x, the left view, the top
    view), a step v along the screen is the coordinate -v."""
    span = 2 * cam.half
    step = next(s for s in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0) if span / s <= 14)
    minor = step / 5
    out = []
    for axis_v, along_x in ((cam.r, True), (cam.u, False)):
        name = cam.axis_of(axis_v)
        sign = -1.0 if name and name[0] == "-" else 1.0
        c = float(cam.c @ axis_v)
        lo = c - cam.half
        for k in range(int(np.ceil(lo / minor - 1e-9)), int(np.floor((c + cam.half) / minor + 1e-9)) + 1):
            v = k * minor
            frac = (v - lo) / span
            major = abs(v / step - round(v / step)) < 1e-6
            out.append((along_x, frac * size if along_x else (1 - frac) * size, sign * v + 0.0, major, name))
    return out


def ruler(dr: ImageDraw.ImageDraw, cam: Camera, size: int) -> None:
    """A metric ruler on the bottom and left edges, labelled in the model's own metres where the picture is square to
    an axis, with faint lines across at each labelled step."""
    for along_x, px, value, major, name in ruler_ticks(cam, size):
        ln = 10 if major else 4
        if along_x:
            dr.line([(px, size - 1), (px, size - 1 - ln)], fill=(235, 235, 235))
            if major:
                dr.line([(px, 0), (px, size - 12)], fill=(70, 70, 74))
                if name:
                    dr.text((px + 2, size - 22), f"{value:.2f}", fill=(235, 235, 235))
        else:
            dr.line([(0, px), (ln, px)], fill=(235, 235, 235))
            if major:
                dr.line([(12, px), (size, px)], fill=(70, 70, 74))
                if name:
                    dr.text((12, px - 11), f"{value:.2f}", fill=(235, 235, 235))
    for axis_v, along_x in ((cam.r, True), (cam.u, False)):
        name = cam.axis_of(axis_v)
        if name:
            n = name[1]
            if along_x:
                dr.text((size - 70, size - 36), f"{n} (m) ->" if name[0] == "+" else f"<- {n} (m)", fill=(212, 255, 58))
            else:
                dr.text((14, 18), f"{n} (m) up" if name[0] == "+" else f"{n} (m) down", fill=(212, 255, 58))
