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


# ==== Slice 4: new colours (D49) ====================================================================================
# A triangle's FOOTPRINT is every texel square its texture triangle overlaps by more than EPS of a texel: what nearest
# sampling can show on it (raster.texel floors uv * size). Ownership, room and padding all use it.

EPS = 1e-6
PAD = 1          # texels of padding round a moved triangle (our pick, D49: nearest sampling needs none; one keeps an
                 # island's own colours beside it if an engine makes mipmaps anyway)


def _tri_footprint(u: np.ndarray, H: int, W: int) -> np.ndarray:
    """Flat texel indices (y * W + x) whose squares the texel-space triangle u (3, 2) overlaps (separating axes)."""
    x0, x1 = max(int(np.floor(u[:, 0].min())), 0), min(int(np.ceil(u[:, 0].max())) - 1, W - 1)
    y0, y1 = max(int(np.floor(u[:, 1].min())), 0), min(int(np.ceil(u[:, 1].max())) - 1, H - 1)
    area = (u[1, 0] - u[0, 0]) * (u[2, 1] - u[0, 1]) - (u[2, 0] - u[0, 0]) * (u[1, 1] - u[0, 1])
    if x1 < x0 or y1 < y0 or abs(area) < 1e-12:
        c = u.mean(0)
        return np.array([min(max(int(c[1]), 0), H - 1) * W + min(max(int(c[0]), 0), W - 1)])
    xs, ys = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
    xs, ys = xs.ravel(), ys.ravel()
    ok = (np.minimum(xs + 1, u[:, 0].max()) - np.maximum(xs, u[:, 0].min()) > EPS) & \
         (np.minimum(ys + 1, u[:, 1].max()) - np.maximum(ys, u[:, 1].min()) > EPS)
    for i in range(3):
        e = u[(i + 1) % 3] - u[i]
        n = np.array([-e[1], e[0]])
        ln = np.linalg.norm(n)
        if ln < 1e-12:
            continue
        n = n / ln
        p = u @ n
        c = (xs + 0.5) * n[0] + (ys + 0.5) * n[1]
        r = 0.5 * (abs(n[0]) + abs(n[1]))
        ok &= np.minimum(p.max(), c + r) - np.maximum(p.min(), c - r) > EPS
    if not ok.any():
        c = u.mean(0)
        return np.array([min(max(int(c[1]), 0), H - 1) * W + min(max(int(c[0]), 0), W - 1)])
    return ys[ok] * W + xs[ok]


def footprints(m: Model) -> dict:
    """{tri (k,), idx (k,) flat texel, per: [array per triangle], size (H, W)}, worked out once per change."""
    t = m.topo()
    if "footprints" in t:
        return t["footprints"]
    if "baseColor" not in m.tex:
        raise Refused("the model has no base colour map to paint")
    H, W = m.tex["baseColor"].shape[:2]
    UV = m.A["TEXCOORD_0"][m.F] * [W, H]
    per = [_tri_footprint(UV[k], H, W) for k in range(len(m.F))]
    tri = np.repeat(np.arange(len(per)), [len(p) for p in per]) if per else np.zeros(0, int)
    out = {"tri": tri, "idx": np.concatenate(per) if per else np.zeros(0, int), "per": per, "size": (H, W)}
    t["footprints"] = out
    return out


def touched_mask(m: Model) -> np.ndarray:
    fp = footprints(m)
    H, W = fp["size"]
    on = np.zeros(H * W, bool)
    on[fp["idx"]] = True
    return on.reshape(H, W)


def free_share(m: Model) -> float:
    """The share of the texture no triangle's footprint touches."""
    return float(1 - touched_mask(m).mean())


# ---- colours -------------------------------------------------------------------------------------------------------
def color_bits(m: Model) -> int | None:
    """The bake's colour depth per channel (asset.json bake.sculta_bake.color_bits), or None."""
    import json
    from pathlib import Path
    aj = m.meta.get("asset_json")
    try:
        d = json.loads(Path(aj).read_text()) if aj else {}
        b = ((d.get("bake") or {}).get("sculta_bake") or {}).get("color_bits")
        return int(b) if isinstance(b, (int, float)) and 1 <= int(b) <= 8 else None
    except (OSError, ValueError):
        return None


def snap(v: np.ndarray, bits: int | None) -> np.ndarray:
    """Values 0..255 onto the texture's grid: steps of 2^(8 - bits), at most 256 - step (a 6-bit 252 stays 252)."""
    v = np.asarray(v, float)
    if not bits or bits >= 8:
        return np.clip(np.round(v), 0, 255).astype(np.uint8)
    step = 2 ** (8 - bits)
    return np.clip(np.round(v / step) * step, 0, 256 - step).astype(np.uint8)


def _lin(c):
    c = np.asarray(c, float) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _srgb(l):
    l = np.clip(l, 0, 1)
    return 255 * np.where(l <= 0.0031308, 12.92 * l, 1.055 * l ** (1 / 2.4) - 0.055)


_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]])
_M2i = np.array([[1, 0.3963377774, 0.2158037573], [1, -0.1055613458, -0.0638541728], [1, -0.0894841775, -1.2914855480]])
_M1i = np.array([[4.0767416621, -3.3077115913, 0.2309699292], [-1.2684380046, 2.6097574011, -0.3413193965],
                 [-0.0041960863, -0.7034186147, 1.7076147010]])


def oklab(rgb) -> np.ndarray:
    """sRGB 0..255 (..., 3) to OKLab (Björn Ottosson's)."""
    return np.cbrt(_lin(rgb) @ _M1.T) @ _M2.T


def _oklab_lin(lab) -> np.ndarray:
    return ((np.asarray(lab, float) @ _M2i.T) ** 3) @ _M1i.T


def from_oklab(lab) -> np.ndarray:
    """OKLab to sRGB 0..255 floats; out of gamut, the chroma is cut toward (L, 0, 0) until it fits (L kept)."""
    lab = np.array(lab, float)
    lab[..., 0] = np.clip(lab[..., 0], 0, 1)
    lin = _oklab_lin(lab)
    out = ((lin < -1e-7) | (lin > 1 + 1e-7)).any(-1)
    if out.any():
        L, ab = lab[out, :1], lab[out, 1:]
        lo, hi = np.zeros((len(L), 1)), np.ones((len(L), 1))
        for _ in range(30):
            mid = (lo + hi) / 2
            bad = ((l := _oklab_lin(np.concatenate([L, ab * mid], 1))) < -1e-7).any(1, keepdims=True) | (l > 1 + 1e-7).any(1, keepdims=True)
            hi = np.where(bad, mid, hi)
            lo = np.where(bad, lo, mid)
        lab[out, 1:] = ab * lo
        lin = _oklab_lin(lab)
    return _srgb(lin)


def beyond(lab) -> np.ndarray:
    """Which OKLab colours a screen cannot show as asked (lighter than white, darker than black, or a stronger colour
    than sRGB has): from_oklab brings these back."""
    lab = np.asarray(lab, float)
    L = lab[..., 0]
    lin = _oklab_lin(np.concatenate([np.clip(L, 0, 1)[..., None], lab[..., 1:]], -1))
    return (L < -1e-6) | (L > 1 + 1e-6) | ((lin < -1e-7) | (lin > 1 + 1e-7)).any(-1)


# ---- moving border triangles ---------------------------------------------------------------------------------------
def _turn_cont(k: int, h: int, w: int, y, x):
    """Local continuous (y, x) in an h x w box turned k quarter turns as np.rot90 turns an array."""
    for _ in range(k):
        y, x, h, w = w - x, y, w, h
    return y, x


def _turn_disc(k: int, h: int, w: int, r, c):
    for _ in range(k):
        r, c, h, w = w - 1 - c, r, w, h
    return r, c


def _normal_turn(k: int) -> np.ndarray:
    """The 2 x 2 matrix taking a tangent-space normal's (x, y) to the turned triangle's. Worked out from the turn of
    the texture points: the tangent runs along +u and the bitangent up the image (-v, tangents.py), so the normal's
    part along the surface is (x, -y) in (u, v); turning the texture turns it with the same matrix."""
    y0, x0 = _turn_cont(k, 4, 4, 0.0, 0.0)
    yu, xu = _turn_cont(k, 4, 4, 0.0, 1.0)
    yv, xv = _turn_cont(k, 4, 4, 1.0, 0.0)
    R = np.array([[xu - x0, xv - x0], [yu - y0, yv - y0]])     # (du, dv) -> (du', dv')
    S = np.diag([1.0, -1.0])
    return np.round(S @ R @ S).astype(int)


def _fit(occ: np.ndarray, mask: np.ndarray):
    """The first (row order) top-left where mask lands only on free texels of occ, or None."""
    from scipy.signal import fftconvolve
    h, w = mask.shape
    H, W = occ.shape
    if h > H or w > W:
        return None
    res = fftconvolve(occ.astype(np.float32), mask[::-1, ::-1].astype(np.float32), mode="valid")
    free = res < 0.5
    if not free.any():
        return None
    i = int(np.argmax(free.ravel()))
    return divmod(i, free.shape[1])


def own(m: Model, mask: np.ndarray, pad: int = PAD, change: np.ndarray | None = None, paints: tuple = ("baseColor",)) -> dict:
    """Give the selected triangles texels of their own: every selected triangle whose footprint shares a texel with an
    unselected one (a MOVER) gets a copy of what it reads (all four maps) somewhere free, with `pad` texels of padding,
    and its texture points moved there (turned a quarter turn only when it fits no other way). Changes m (a clone).
    Answers {inplace: tris, targets: flat texels to colour, ref: flat footprint texels, moved, texels, turned}.
    Refused, changing nothing it was given, when a mover has no room. With `change` (flat texels, D51) a triangle
    moves only when a texel it shares with an unselected one is among them. `paints`: the maps the caller goes on to write."""
    from scipy import ndimage
    fp = footprints(m)
    H, W = fp["size"]
    sel = np.asarray(mask, bool)
    other = np.zeros(H * W, bool)
    other[fp["idx"][~sel[fp["tri"]]]] = True
    hit = other[fp["idx"]] & sel[fp["tri"]]
    if change is not None:      # with a clip only texels that will change can clash (D51)
        hit &= change[fp["idx"]]
    movers = np.unique(fp["tri"][hit])
    inplace = np.setdiff1d(np.where(sel)[0], movers)
    # units: one triangle; movers whose footprints lie within one and the same texel move together
    units, single = [], {}
    for t in movers:
        f = fp["per"][t]
        if len(f) == 1:
            single.setdefault(int(f[0]), []).append(int(t))
        else:
            units.append([int(t)])
    units += list(single.values())
    if len(movers):
        odd = [k for k, v in m.tex.items() if v.shape[:2] != (H, W)]
        if odd:     # a moved triangle reads the same texel of every map: maps of another size have no such texel
            raise Refused(f"the {', '.join(odd)} map{'s are' if len(odd) > 1 else ' is'} not the base colour's size "
                          f"({W} x {H}), so a border triangle cannot be given its own texels in every map. Nothing was "
                          "changed. Paint a whole part (one with no shared texels), or make the maps one size")
    occ = touched_mask(m).copy()
    sq = np.ones((3, 3), bool)
    plans, failed, need = [], 0, 0
    for u in units:
        idx = np.unique(np.concatenate([fp["per"][t] for t in u]))
        ys, xs = idx // W, idx % W
        y0, x0 = ys.min() - pad, xs.min() - pad
        h, w = ys.max() - ys.min() + 1 + 2 * pad, xs.max() - xs.min() + 1 + 2 * pad
        foot = np.zeros((h, w), bool)
        foot[ys - y0, xs - x0] = True
        padded = ndimage.binary_dilation(foot, sq, iterations=pad) if pad else foot
        plans.append({"u": u, "y0": y0, "x0": x0, "h": h, "w": w, "foot": foot, "padded": padded})
    plans.sort(key=lambda p: -int(p["padded"].sum()))
    for p in plans:
        for k in range(4):
            at = _fit(occ, np.rot90(p["padded"], k))
            if at is not None:
                mk = np.rot90(p["padded"], k)
                occ[at[0]:at[0] + mk.shape[0], at[1]:at[1] + mk.shape[1]] |= mk
                p["k"], p["at"] = k, at
                break
        else:
            failed += len(p["u"])
            need += int(p["padded"].sum())
    if failed:
        raise Refused(f"no room in the texture for {failed} of the selection's border triangles: they need {need:,} "
                      f"texels with their padding, and {free_share(m):.0%} of the texture is free but not in places "
                      "they fit. Nothing was changed. Paint a smaller part at a time, or ask the owner: growing the "
                      "texture is not built (D49)")
    tex = {k: v.copy() for k, v in m.tex.items()}
    src = m.tex
    targets, ref = [], []
    moved_texels, turned = 0, 0
    # corners a moved triangle shares with any triangle outside its unit get copies of their own
    F = m.F.copy()
    extra = []
    uses = np.bincount(F.ravel(), minlength=len(m.P))
    for p in plans:
        u = np.array(p["u"])
        cs = np.unique(F[u])
        inside = np.bincount(F[u].ravel(), minlength=len(m.P))[cs]
        shared = cs[uses[cs] > inside]
        if len(shared):
            new = len(m.P) + sum(len(e) for e in extra) + np.arange(len(shared))
            remap = dict(zip(shared.tolist(), new.tolist()))
            F[u] = np.vectorize(lambda c: remap.get(int(c), int(c)))(F[u])
            uses[shared] -= inside[np.isin(cs, shared)]
            extra.append(shared)
    if extra:
        dup = np.concatenate(extra)
        m.P = np.concatenate([m.P, m.P[dup]])
        m.A = {k: np.concatenate([v, v[dup]]) for k, v in m.A.items()}
        m.src = np.concatenate([m.src, m.src[dup]])
        if m.W is not None:
            m.W = np.concatenate([m.W, m.W[dup]])
    m.F = F
    UV = m.A["TEXCOORD_0"].copy()
    for p in plans:
        k, (oy, ox), h, w = p["k"], p["at"], p["h"], p["w"]
        turned += k != 0
        # texels: footprint copied, padding from its nearest footprint texel
        rr, cc = np.nonzero(p["padded"])
        _, (ny, nx) = ndimage.distance_transform_edt(~p["foot"], return_indices=True)
        sr, sc = ny[rr, cc], nx[rr, cc]
        sy, sx = p["y0"] + sr, p["x0"] + sc
        dr, dc = _turn_disc(k, h, w, rr, cc)
        dy, dx = oy + dr, ox + dc
        for name in tex:
            v = src[name][sy, sx].copy()
            if name == "normal" and k:
                A = _normal_turn(k)
                f = v[:, :2].astype(float) / 255 * 2 - 1
                g = f @ A.T
                v[:, :2] = np.clip(np.round((g + 1) / 2 * 255), 0, 255).astype(np.uint8)
            tex[name][dy, dx] = v
        isf = p["foot"][rr, cc]
        targets.append(dy * W + dx)
        ref.append((dy * W + dx)[isf])
        moved_texels += int(isf.sum())
        # texture points
        cs = np.unique(F[np.array(p["u"])])
        ty, tx = UV[cs, 1] * H - p["y0"], UV[cs, 0] * W - p["x0"]
        ny_, nx_ = _turn_cont(k, h, w, ty, tx)
        UV[cs, 0] = (ox + nx_) / W
        UV[cs, 1] = (oy + ny_) / H
    m.A["TEXCOORD_0"] = UV
    if "TANGENT" in m.A:     # the moved triangles' own tangents (the save writes the library's when it is there)
        from tangents import tangents
        moved_c = np.unique(F[np.concatenate([np.array(p["u"]) for p in plans])]) if plans else np.zeros(0, int)
        if len(moved_c):
            T = tangents(m.P, F, m.A["NORMAL"], UV, moved_c)
            m.A["TANGENT"][moved_c] = T[moved_c]
    # in place: the footprint, and padding texels no triangle touches
    if len(inplace):
        fi = np.unique(np.concatenate([fp["per"][t] for t in inplace]))
        on = np.zeros(H * W, bool)
        on[fi] = True
        grown = ndimage.binary_dilation(on.reshape(H, W), sq, iterations=pad).ravel() if pad else on
        padn = np.where(grown & ~on & ~occ.ravel())[0]
        if len(padn):   # padding takes the colour of its nearest footprint texel, then is coloured with it
            _, (ny, nx) = ndimage.distance_transform_edt(~on.reshape(H, W), return_indices=True)
            py, px_ = padn // W, padn % W
            for name in paints:
                tex[name][py, px_] = tex[name][ny[py, px_], nx[py, px_]]
        targets += [fi, padn]
        ref.append(fi)
    for name, px in tex.items():
        if plans or name in paints:
            m.set_map(name, px)
    m.touched()
    cat = lambda a: np.unique(np.concatenate(a)) if a else np.zeros(0, int)
    return {"inplace": int(len(inplace)), "movers": int(len(movers)), "targets": cat(targets), "ref": cat(ref),
            "moved_texels": moved_texels, "turned": turned}


# ---- clip: paint by place in space, texel by texel (D51) -------------------------------------------------------------
CLIP_KEYS = ("box", "sphere", "plane", "and", "or", "not")


def check_clip(w) -> None:
    """A clip is a where made only of places in space (box, sphere, plane and their and, or, not): it is tested on each
    texel's own point on the surface, so keys that take whole triangles (selection, piece, paint, lasso...) are refused."""
    if not isinstance(w, dict) or len(w) != 1:
        raise Refused("clip is one object with exactly one of: " + ", ".join(CLIP_KEYS), CLIP_KEYS)
    (k, v), = w.items()
    if k not in CLIP_KEYS:
        raise Refused(f"clip takes places in space, tested texel by texel: {', '.join(CLIP_KEYS)}; {k!r} takes whole "
                      "triangles, so put it in the selection instead", CLIP_KEYS)
    if k in ("and", "or"):
        if not isinstance(v, list) or not v:
            raise Refused(f"clip's {k} takes a list of places")
        for x in v:
            check_clip(x)
    elif k == "not":
        check_clip(v)


def texel_pairs(m: Model, mask: np.ndarray):
    """(tri (k,), flat texel (k,), point on the surface (k, 3), centred (k,)) for every (selected triangle, footprint
    texel) pair: the texel centre's point in that triangle, barycentrics clamped to it when the centre lies outside (an
    edge texel), and whether the centre lies inside it. A texel two triangles read (mirrored halves, a reused island)
    has one point in each."""
    fp = footprints(m)
    H, W = fp["size"]
    keep = np.asarray(mask, bool)[fp["tri"]]
    tri, idx = fp["tri"][keep], fp["idx"][keep]
    if not len(tri):
        return tri, idx, np.zeros((0, 3)), np.zeros(0, bool)
    U = m.A["TEXCOORD_0"][m.F[tri]] * [W, H]                      # (k, 3, 2)
    px = np.stack([idx % W + 0.5, idx // W + 0.5], 1)
    a, b, c = U[:, 0], U[:, 1], U[:, 2]
    den = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    den = np.where(np.abs(den) < 1e-12, 1e-12, den)
    w0 = ((b[:, 1] - c[:, 1]) * (px[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (px[:, 1] - c[:, 1])) / den
    w1 = ((c[:, 1] - a[:, 1]) * (px[:, 0] - c[:, 0]) + (a[:, 0] - c[:, 0]) * (px[:, 1] - c[:, 1])) / den
    B = np.stack([w0, w1, 1 - w0 - w1], 1)
    centred = B.min(1) >= -1e-9
    B = np.clip(B, 0, None)
    B = B / np.maximum(B.sum(1, keepdims=True), 1e-12)
    return tri, idx, np.einsum("kc,kcd->kd", B, m.P[m.F[tri]]), centred


def _votes(m: Model, mask: np.ndarray, clip):
    import where as WH
    tri, idx, pts, centred = texel_pairs(m, mask)
    if not len(tri):
        return tri, idx, np.zeros(0, bool)
    # a texel whose centre lies inside one of the triangles reading it is judged only by those triangles' points; an
    # edge texel no centre falls in, by every triangle's nearest point
    has = np.zeros(int(idx.max()) + 1, bool)
    has[idx[centred]] = True
    return tri, idx, WH.evaluate(m, clip, C=pts) & (centred | ~has[idx])


def _clip_tris(m: Model, mask: np.ndarray, clip):
    """(the selected triangles with at least one texel inside the clip, the flat texels that will change). Each
    (triangle, texel) pair is judged at that triangle's own point, so a texel a mirrored half shares counts inside only
    for the half that is. Refused when the clip holds none of the selection."""
    check_clip(clip)
    tri, idx, inside = _votes(m, mask, clip)
    if not inside.any():
        raise Refused("no texel of the selection lies inside clip: check the clip against the selection's bounds")
    touched = np.zeros(len(m.F), bool)
    touched[tri[inside]] = True
    H, W = footprints(m)["size"]
    change = np.zeros(H * W, bool)
    change[idx[inside]] = True
    return touched & np.asarray(mask, bool), change


def _clip_targets(m: Model, touched: np.ndarray, r: dict, clip) -> tuple[np.ndarray, np.ndarray]:
    """After own(): the targets and footprint texels a touched triangle reads inside the clip. A padding texel follows
    its nearest footprint texel."""
    from scipy import ndimage
    H, W = footprints(m)["size"]
    tri, idx, inside = _votes(m, touched, clip)
    grid = np.full(H * W, -1, np.int8)
    grid[idx] = 0
    grid[idx[inside]] = 1
    g2 = grid.reshape(H, W)
    _, (ny, nx) = ndimage.distance_transform_edt(g2 < 0, return_indices=True)
    t = r["targets"]
    near = g2[ny.ravel()[t], nx.ravel()[t]]
    return t[near == 1], r["ref"][grid[r["ref"]] == 1]


def paint(m: Model, mask: np.ndarray, colour, clip=None) -> dict:
    """One new colour on the selection (snapped to the texture's grid); the other maps move only with the texels."""
    if not mask.any():
        raise Refused("the selection holds no triangle")
    asked = [int(x) for x in colour]
    bits = color_bits(m)
    col = snap(np.asarray(asked, float), bits)
    free0 = free_share(m)
    picked = int(mask.sum())
    change = None
    if clip is not None:
        mask, change = _clip_tris(m, mask, clip)
    r = own(m, mask, change=change)
    targets = r["targets"] if clip is None else _clip_targets(m, mask, r, clip)[0]
    base = m.tex["baseColor"].copy()
    flat = base.reshape(-1, base.shape[2])
    flat[targets, :3] = col
    m.set_map("baseColor", flat.reshape(base.shape))
    out = {"triangles": picked, "texels_painted": int(len(targets)), "colour": col.tolist(),
           "colour_asked": asked, "moved": {"triangles": r["movers"], "texels": r["moved_texels"], "turned": r["turned"]},
           "in_place": {"triangles": r["inplace"]}, "free_before": round(free0, 3), "free_after": round(free_share(m), 3),
           "grid_bits": bits}
    if clip is not None:
        out["clip"] = {"triangles_touched": int(mask.sum())}
    return out


def recolour(m: Model, mask: np.ndarray, colour, strength: float = 1.0, clip=None) -> dict:
    """Move the selection's paint toward a colour in OKLab, keeping each texel's difference from the mean (the drawn
    shading, grain and speckle): L' = L + s (t_L - r_L), (a', b') = (a, b) + s (t_ab - r_ab)."""
    s = float(strength)
    if not 0 < s <= 1:
        raise Refused("strength is above 0 and at most 1: nothing to do at 0" if s == 0 else "strength is from 0 to 1")
    if not mask.any():
        raise Refused("the selection holds no triangle")
    bits = color_bits(m)
    picked = int(mask.sum())
    change = None
    if clip is not None:
        mask, change = _clip_tris(m, mask, clip)
    r = own(m, mask, change=change)
    targets, refs = (r["targets"], r["ref"]) if clip is None else _clip_targets(m, mask, r, clip)
    base = m.tex["baseColor"].copy()
    flat = base.reshape(-1, base.shape[2])
    before = flat[targets, :3].astype(float)
    lab = oklab(before)
    refl = oklab(flat[refs, :3].astype(float))
    mean = refl.mean(0)
    t = oklab(np.asarray(colour, float))
    goal = mean + s * (t - mean)
    pos = np.searchsorted(targets, refs)
    # lightness moves by the step (shading kept, D49); the colour (a, b) step is made again until the part's mean lands
    # on the goal's colour when texels out of gamut lose chroma (D51)
    off = s * (t - mean)
    best = None
    for _ in range(12):
        got = from_oklab(lab + off)
        err = goal[1:] - oklab(got[pos]).mean(0)[1:]
        if best is None or np.abs(err).max() < best[0]:
            best = (np.abs(err).max(), got, off.copy())
        if np.abs(err).max() < 1e-3:
            break
        off[1:] += err
    got, off = best[1], best[2]
    out = snap(got, bits)
    flat[targets, :3] = out
    m.set_map("baseColor", flat.reshape(base.shape))
    # what was kept, over the footprint texels
    La, Lb = refl[:, 0], oklab(out[pos].astype(float))[:, 0]
    corr = float(np.corrcoef(La, Lb)[0, 1]) if len(La) > 1 and La.std() > 1e-9 and Lb.std() > 1e-9 else None
    spread = float(Lb.std() / La.std()) if La.std() > 1e-9 else None
    clipped = float(beyond(lab[pos] + off).mean())
    mb = before[pos].mean(0)
    ma = out[pos].astype(float).mean(0)
    return {"triangles": picked, "texels": int(len(targets)),
            "mean_before": [int(round(x)) for x in mb], "mean_after": [int(round(x)) for x in ma],
            "colour": [int(x) for x in colour], "strength": s,
            "detail_kept": {"lightness_corr": None if corr is None else round(corr, 3),
                            "lightness_spread_ratio": None if spread is None else round(spread, 3)},
            "clipped": round(clipped, 4),
            "moved": {"triangles": r["movers"], "texels": r["moved_texels"], "turned": r["turned"]},
            "in_place": {"triangles": r["inplace"]}, "grid_bits": bits,
            **({"clip": {"triangles_touched": int(mask.sum())}} if clip is not None else {})}


# ---- metal (D65) -----------------------------------------------------------------------------------------------------
ROUGH = 0.4      # our pick: worn iron or tin that still shows what is round it, as shapes and not as a mirror


def declared(m: Model) -> dict:
    """{part's name: {roughness}}: what has been said to be metal, in this session or in the opened version's asset.json."""
    import json
    from pathlib import Path
    if "metal" in m.meta:
        return m.meta["metal"]
    try:
        d = json.loads(Path(m.meta["asset_json"]).read_text()) if m.meta.get("asset_json") else {}
        return {k: {"roughness": v.get("roughness")} for k, v in ((d.get("parts") or {}).get("parts") or {}).items() if v.get("metal")}
    except (OSError, ValueError, AttributeError):
        return {}


def metal_share(m: Model) -> float:
    """The share of the texels triangles show that is metal."""
    if "metallicRoughness" not in m.tex or m.tex["metallicRoughness"].shape != m.tex["baseColor"].shape:
        return 0.0
    on = touched_mask(m)
    return float((m.tex["metallicRoughness"][..., 2][on] > 0).mean() * (m.factors()[0] > 0)) if on.any() else 0.0


def metal(m: Model, name: str, on: bool = True, roughness: float | None = None, clip=None, bare: dict | None = None,
          colour=None) -> dict:
    """Say the selection `name` is metal (or, on False, that it is not): its texels' metal is 255 or 0, never between. clip:
    only at those places. bare {colour, within}: only the texels painted within `within` of that colour, so chipped paint
    is metal in the chips. Metal's mean roughness becomes `roughness`, the map's texels rougher and
    smoother in the same proportion. colour: move those texels' paint toward it, as recolour does; left out, no colour changes."""
    mask = m.selection(name).copy()
    if not mask.any():
        raise Refused("the selection holds no triangle")
    if "metallicRoughness" not in m.tex:
        raise Refused("the model has no metal-roughness map to write metal in")
    if m.tex["metallicRoughness"].shape != m.tex["baseColor"].shape:
        raise Refused("the metal-roughness map is not the base colour's size, so a painted texel has no one texel in it")
    picked, was = int(mask.sum()), declared(m)
    # the factors go into the map, so 255 is metal and a texel's roughness is what it says
    mf, rf = m.factors()
    px = m.tex["metallicRoughness"].astype(float)
    px[..., 1] *= rf
    px[..., 2] *= mf
    m.set_map("metallicRoughness", np.clip(np.round(px), 0, 255).astype(np.uint8))

    def shows(t):       # which flat texels are bare: asked of the paint, so it holds for a moved triangle's copy too
        if bare is None:
            return np.ones(len(t), bool)
        c = m.tex["baseColor"].reshape(-1, m.tex["baseColor"].shape[2])[t, :3].astype(int)
        return np.abs(c - np.asarray(bare["colour"], int)).sum(1) <= float(bare.get("within", 90))

    change = None
    if clip is not None:
        mask, change = _clip_tris(m, mask, clip)
    if bare is not None:
        fp = footprints(m)
        H, W = fp["size"]
        change = (np.ones(H * W, bool) if change is None else change) & shows(np.arange(H * W))
        hit = change[fp["idx"]] & mask[fp["tri"]]
        if not hit.any():
            raise Refused("no texel of the selection is painted within `within` of bare.colour: paint_at says what is there")
        mask = np.zeros(len(m.F), bool)
        mask[fp["tri"][hit]] = True
    r = own(m, mask, change=change, paints=("metallicRoughness",) + (("baseColor",) if colour is not None else ()))
    targets, refs = (r["targets"], r["ref"]) if clip is None else _clip_targets(m, mask, r, clip)
    targets, refs = targets[shows(targets)], refs[shows(refs)]
    px = m.tex["metallicRoughness"].copy()
    flat = px.reshape(-1, px.shape[2])
    want = ROUGH if roughness is None and on else roughness
    if want is not None:
        flat[targets, 1] = np.clip(np.round(flat[targets, 1] * (float(want) * 255 / max(flat[refs, 1].mean(), 1))), 0, 255)
    flat[targets, 2] = 255 if on else 0
    if colour is not None:
        base = m.tex["baseColor"].copy()
        b = base.reshape(-1, base.shape[2])
        step = oklab(np.asarray(colour, float)) - oklab(b[refs, :3].astype(float)).mean(0)
        b[targets, :3] = snap(from_oklab(oklab(b[targets, :3].astype(float)) + step), color_bits(m))
        m.set_map("baseColor", base)
    seen = touched_mask(m)
    if not (px[..., 2][seen] > 0).any():     # copies no triangle shows any more are not metal either
        px[..., 2] = 0
    m.set_map("metallicRoughness", px)
    left = {k: v for k, v in was.items() if k != name}
    if on:
        left[name] = {"roughness": round(float(flat[refs, 1].mean()) / 255, 3)}
    elif px[..., 2].any() and not left:      # metal is left (a selection made smaller since): it stays declared
        left = was
    m.meta["metal"] = left if px[..., 2].any() else {}
    return {"triangles": picked, "texels": int(len(refs)), "metal": bool(on), "roughness": round(float(flat[refs, 1].mean()) / 255, 3),
            "metal_parts": list(m.meta["metal"]), "metal_share": round(metal_share(m), 4),
            "moved": {"triangles": r["movers"], "texels": r["moved_texels"], "turned": r["turned"]},
            "in_place": {"triangles": r["inplace"]}}
