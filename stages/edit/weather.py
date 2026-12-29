"""Wear on a part (the `weather` command, D66): rust, chips, grime or dust, painted into the base colour and roughness
texels a selection shows. It works from the finished model alone: the low-poly surface, its normal map (which holds the
dense mesh's edges and grooves) and its occlusion map. No dense mesh, no model, CPU only.

For every texel: where the surface bends (EDGE: an edge stands out, HOLLOW: a groove or a corner), how far it faces up,
and noise read at its own point in space, so a pattern runs on over a texture seam. One score a texel; `amount` says how
much of the places that kind can take is worn, the highest scores first. The worn texels fall into two or three flat
bands from the rim inwards, tidied into patches (a lone texel joins what lies round it), and each band is mixed over the
paint, so the drawn planks and grain still show through."""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

import paint as PT
from model import Model, Refused

# bands, from the rim inwards: (the share of the worn texels from here in, colour, how far the paint goes to it 0..1).
# A chip's bands have no colour: (lightness step, share of the colour kept) of the paint that is there.
# far: the most the lightness (OKLab, 0..1) may move, so dust on dark iron stays darker than the pale wood beside it.
# rough: the worn texels' roughness 0..1. most: the share of the places it can take that amount 1 wears.
KINDS = {
    "rust": {"bands": [(1.0, (78, 56, 44), 0.75), (0.70, (106, 68, 46), 0.85), (0.26, (140, 90, 56), 0.85)],
             "rough": 0.95, "most": 0.95},
    "chips": {"bands": [(1.0, None, (-0.06, 1.0)), (0.65, None, (0.18, 0.6))], "rough": 0.5, "most": 0.8},
    "grime": {"bands": [(1.0, (96, 82, 58), 0.26), (0.66, (80, 68, 48), 0.45), (0.30, (60, 50, 36), 0.65)],
              "far": 0.18, "rough": 0.9, "most": 0.9},
    "dust": {"bands": [(1.0, (172, 162, 140), 0.30), (0.6, (184, 173, 150), 0.52)], "far": 0.10, "rough": 1.0, "most": 0.8},
}
NONE = {"rust": "no texel of the selection can rust there",
        "chips": "the selection has no edge that stands out for paint to chip from",
        "grime": "the selection has no groove, corner or drawn gap for grime to gather in",
        "dust": "nothing of the selection faces up, so no dust lies on it"}
NEAR = 28            # neighbours looked at round a texel, at most
REACH = 3.2          # texels: how far they may lie
SPECK = 1.6          # texels: the ring of neighbours a patch is tidied by


# ---- the surface, one point a texel ----------------------------------------------------------------------------------
class Skin:
    """Every texel the model shows, once: idx (flat texel), P its point, n its face's normal, D the normal the map
    draws there; step (a texel's width in metres) and its neighbours on the surface, over texture seams too."""

    def __init__(self, m: Model):
        tri, idx, pts, centred = PT.texel_pairs(m, np.ones(len(m.F), bool))
        order = np.lexsort((tri, ~centred, idx))        # a texel several triangles read: the one its centre lies in
        self.idx, first = np.unique(idx[order], return_index=True)
        tri, self.P = tri[order][first], pts[order][first]
        Q = m.P[m.F]
        N = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])
        a = np.linalg.norm(N, axis=1)
        self.n = (N / np.maximum(a, 1e-20)[:, None])[tri]
        self.step = max(float(np.sqrt(a.sum() / 2 / max(1, len(self.idx)))), 1e-9)
        self.D = self.n
        px = _map(m, "normal", self.idx)
        if px is not None and "TANGENT" in m.A:
            v = px[:, :3] / 255 * 2 - 1
            T = m.A["TANGENT"][m.F[tri, 0]]
            B = np.cross(self.n, T[:, :3]) * T[:, 3:]
            D = v[:, :1] * T[:, :3] + v[:, 1:2] * B + v[:, 2:3] * self.n
            self.D = D / np.maximum(np.linalg.norm(D, axis=1, keepdims=True), 1e-12)
        d, j = cKDTree(self.P).query(self.P, k=min(NEAR, max(2, len(self.P))), distance_upper_bound=REACH * self.step)
        ok = np.isfinite(d)
        self.j = np.where(ok, j, 0).astype(np.int32)
        self.d = np.where(ok, d / self.step, np.inf).astype(np.float32)
        # the other side of a thin board is not a neighbour
        for s in self._parts():
            self.d[s][np.einsum("kid,kd->ki", self.n[self.j[s]], self.n[s]) <= -0.2] = np.inf

    def _parts(self, n=60000):
        return [slice(a, a + n) for a in range(0, len(self.idx), n)]

    def bend(self) -> np.ndarray:
        """How the surface turns round each texel: above 0 where it stands out (an edge), below 0 in a hollow. The mean
        over the neighbours of (their drawn normal - this one) along the way to them."""
        out = np.zeros(len(self.idx))
        for s in self._parts():
            j, d = self.j[s], self.d[s]
            ok = np.isfinite(d) & (d > 1e-6)
            v = self.P[j] - self.P[s][:, None]
            t = np.einsum("kid,kid->ki", self.D[j] - self.D[s][:, None], v) / np.where(ok, d * self.step, 1)
            out[s] = np.where(ok, t, 0).sum(1) / ok.sum(1).clip(1)
        return out

    def mean(self, x: np.ndarray, r: float) -> np.ndarray:
        """x averaged with the neighbours within r texels."""
        if x.ndim == 2:
            return np.stack([self.mean(c, r) for c in x.T], 1)
        ok = self.d <= r
        ok[:, 0] |= ~ok.any(1)
        return np.where(ok, x[self.j], 0).sum(1) / ok.sum(1)

    def spread(self, x: np.ndarray, keep: float, steps: int) -> np.ndarray:
        """x carried outwards over the surface, falling to `keep` of itself at each texel."""
        ok = self.d <= SPECK
        for _ in range(steps):
            x = np.maximum(x, keep * np.where(ok, x[self.j], 0).max(1))
        return x


def _map(m: Model, name: str, idx: np.ndarray):
    """A map's texels (k, 4), or None without that map or when it is not the base colour's size."""
    px = m.tex.get(name)
    if px is None or px.shape[:2] != m.tex["baseColor"].shape[:2]:
        return None
    return px.reshape(-1, px.shape[2])[idx].astype(float)


def _hash(i: np.ndarray, seed: int) -> np.ndarray:
    """Whole-number places (k, 3) to 0..1, mixed as splitmix64 mixes."""
    u = np.uint64
    i = i.astype(np.int64).astype(u)
    x = i[:, 0] * u(0x9E3779B97F4A7C15) ^ i[:, 1] * u(0xC2B2AE3D27D4EB4F) ^ i[:, 2] * u(0x165667B19E3779F9)
    x = x ^ u((seed * 0x27D4EB2F165667C5 + 1) % 2 ** 64)
    x = (x ^ x >> u(30)) * u(0xBF58476D1CE4E5B9)
    x = (x ^ x >> u(27)) * u(0x94D049BB133111EB)
    return (x ^ x >> u(31)).astype(float) / 2.0 ** 64


def noise(P: np.ndarray, size: float, seed: int) -> np.ndarray:
    """Smooth noise 0..1 at points in space, lumps about `size` across, three layers each half the size of the last."""
    out = np.zeros(len(P))
    for o, amp in enumerate((4 / 7, 2 / 7, 1 / 7)):
        p = P / (size / 2 ** o) + 17.31 * o
        i = np.floor(p)
        f = p - i
        f = f * f * (3 - 2 * f)
        for c in range(8):
            b = np.array([c & 1, c >> 1 & 1, c >> 2 & 1])
            out += amp * _hash(i + b, seed + o) * np.prod(np.where(b, f, 1 - f), 1)
    return out


def _rank(x: np.ndarray) -> np.ndarray:
    r = np.empty(len(x))
    r[np.argsort(x, kind="stable")] = (np.arange(len(x)) + 0.5) / max(1, len(x))
    return r


def _step(x, lo, hi):
    return np.clip((x - lo) / (hi - lo), 0, 1)


# ---- where each kind goes --------------------------------------------------------------------------------------------
def scores(kind: str, S: Skin, m: Model, lab: np.ndarray, mean: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """(score, can) a texel: the higher the sooner it wears, and whether this kind can lie there at all."""
    bend = S.bend()
    edge = _step(bend, 0.06, 0.22)
    occ = _map(m, "occlusion", S.idx)
    shade = np.zeros(len(bend)) if occ is None else _step(1 - occ[:, 0] / 255, 0.45, 1)
    hollow = np.maximum(_step(-bend, 0.03, 0.16), 0.30 * shade)
    q = S.P / S.step
    lumps = lambda size, k, p=q: _rank(noise(p, size, seed * 1000 + k))
    can = np.ones(len(bend), bool)
    if kind == "rust":              # out from edges and grooves
        s = 0.45 * S.spread(np.maximum(edge, hollow), 0.80, 6) + 0.55 * lumps(9, 0)
    elif kind == "chips":           # on the edges themselves
        can = edge > 0.15
        s = 0.50 * edge + 0.50 * lumps(6, 50)
    elif kind == "grime":           # out from the hollows and the dark gaps the paint draws, longer down than across
        gap = _step(mean[:, 0] - lab[:, 0], 0.03, 0.10)
        f = np.maximum(S.spread(hollow, 0.82, 8), S.spread(0.8 * gap, 0.55, 2))
        can = f > 0.22
        s = 0.72 * f + 0.28 * lumps(7, 90, q * [1, 0.35, 1])
    else:                           # dust: on what faces up
        up = _step(S.D[:, 1], 0.30, 0.95)
        can = up > 0
        s = 0.7 * up + 0.3 * lumps(10, 130) + 0.1 * edge
    return S.mean(s, SPECK), can


def _surface(m: Model, texels: np.ndarray, kind: str) -> bool:
    """What the worn texels are made of, besides their colour: roughness (green), and metal (blue): rust, grime and dust
    lie over metal and hide it (blue 0, D65); a chip leaves what is there."""
    px = m.tex.get("metallicRoughness")
    if px is None or px.shape[:2] != m.tex["baseColor"].shape[:2]:
        return False
    px = px.copy()
    flat = px.reshape(-1, px.shape[2])
    flat[texels, 1] = round(KINDS[kind]["rough"] * 255)
    if kind != "chips":
        flat[texels, 2] = 0
    m.set_map("metallicRoughness", px)
    return True


def weather(m: Model, mask: np.ndarray, kind: str, amount: float, seed: int = 0, clip=None, on=None) -> dict:
    """Wear on the selection. clip: places in space, texel by texel (D51). on: {metal: true}: only the texels
    that are metal (D65); {colour, within}: only the texels whose
    paint, averaged with the texels round them, is within `within` (sum of R, G and B differences) of the colour."""
    if kind not in KINDS:
        raise Refused(f"kind {kind!r} is not one of {', '.join(KINDS)}", KINDS)
    amount, seed = float(amount), int(seed)
    if not 0 < amount <= 1:
        raise Refused("amount is above 0 and at most 1: nothing to do at 0" if amount == 0 else "amount is from 0 to 1")
    if on is not None and (not isinstance(on, dict) or (np.shape(on.get("colour")) != (3,) and on.get("metal") is not True)):
        raise Refused("on takes {metal: true} or {colour: [r, g, b], within}", ["metal", "colour", "within"])
    if not mask.any():
        raise Refused("the selection holds no triangle")
    picked = int(mask.sum())
    change = None
    if clip is not None:
        mask, change = PT._clip_tris(m, mask, clip)
    r = PT.own(m, mask, change=change)
    targets, refs = (r["targets"], r["ref"]) if clip is None else PT._clip_targets(m, mask, r, clip)
    S = Skin(m)
    base = m.tex["baseColor"].copy()
    flat = base.reshape(-1, base.shape[2])
    lab = PT.oklab(flat[S.idx, :3].astype(float))
    mean = S.mean(lab, REACH)
    may = np.isin(S.idx, refs)
    if on is not None and on.get("metal"):
        if PT.metal_share(m) == 0:
            raise Refused("nothing on the model is metal: say what is with metal, or give a colour as on")
        may &= m.tex["metallicRoughness"].reshape(-1, m.tex["metallicRoughness"].shape[2])[S.idx, 2] > 0
        if not may.any():
            raise Refused("no texel of the selection is metal")
    if on is not None and on.get("colour") is not None:
        off = np.abs(PT.from_oklab(mean) - np.asarray(on["colour"], float)).sum(1) <= float(on.get("within", 90))
        may &= S.mean(off.astype(float), SPECK) > 0.5       # whole patches of that paint, not flecks of it
        if not may.any():
            raise Refused("no texel of the selection has paint near that colour: read it with paint_at, or widen within")
    score, can = scores(kind, S, m, lab, mean, seed)
    can &= may
    if not can.any():
        raise Refused(NONE[kind])
    K = KINDS[kind]
    cover = amount * K["most"]
    depth = np.full(len(can), -1.0)             # 0 at the rim of the wear, 1 where it is oldest
    depth[can] = (_rank(score[can]) - (1 - cover)) / cover
    level = np.zeros(len(can), int)
    for i, (share, _, _) in enumerate(K["bands"]):
        level[depth > 1 - share] = i + 1
    # patches, not specks: each texel takes the level most round it have (an edge is a texel or two wide: twice would rub
    # its chips out)
    for _ in range(1 if kind == "chips" else 2):
        level = np.stack([S.mean((level == i).astype(float), SPECK) for i in range(len(K["bands"]) + 1)], 1).argmax(1)
        level[~can] = 0
    worn = level > 0
    if not worn.any():
        raise Refused("so little wear leaves no patch at this texture size: raise amount")
    new = lab.copy()
    for i, (_, colour, how) in enumerate(K["bands"]):
        k = level == i + 1
        if colour is None:
            new[k] = (mean[k] * [1, how[1], how[1]] + [how[0], 0, 0]) + 0.35 * (lab[k] - mean[k])
        else:
            go = how * (PT.oklab(np.asarray(colour, float)) - lab[k])
            new[k] += go * np.minimum(1, K.get("far", 1) / np.maximum(np.abs(go[:, :1]), 1e-9))
    flat[S.idx[worn], :3] = PT.snap(PT.from_oklab(new[worn]), PT.color_bits(m))
    all_worn = _pad(base, targets, S.idx, worn)
    m.set_map("baseColor", base)
    rough = _surface(m, all_worn, kind)
    out = {"kind": kind, "amount": amount, "seed": seed, "triangles": picked, "texels_worn": int(worn.sum()),
           "worn": round(float(worn.sum() / max(1, may.sum())), 3), "could": round(float(can.sum() / max(1, may.sum())), 3),
           "roughness": K["rough"] if rough else None,
           "moved": {"triangles": r["movers"], "texels": r["moved_texels"], "turned": r["turned"]},
           "in_place": {"triangles": r["inplace"]}, "free_after": round(PT.free_share(m), 3)}
    if clip is not None:
        out["clip"] = {"triangles_touched": int(mask.sum())}
    return out


def _pad(base: np.ndarray, targets: np.ndarray, idx: np.ndarray, worn: np.ndarray) -> np.ndarray:
    """The padding texels among targets (none a triangle shows) take the colour of the nearest texel shown, in place.
    Answers every worn texel, padding too."""
    from scipy import ndimage
    H, W = base.shape[:2]
    shown, w = np.zeros(H * W, bool), np.zeros(H * W, bool)
    shown[idx], w[idx[worn]] = True, True
    pad = targets[~shown[targets]]
    if len(pad):
        _, (ny, nx) = ndimage.distance_transform_edt(~shown.reshape(H, W), return_indices=True)
        near = (ny * W + nx).ravel()[pad]
        f = base.reshape(-1, base.shape[2])
        near_w = w[near]
        f[pad[near_w], :3] = f[near[near_w], :3]
        w[pad[near_w]] = True
    return np.where(w)[0]
