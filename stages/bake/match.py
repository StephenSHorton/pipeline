#!/usr/bin/env python3
"""Step match: bring the paint's hues back to the approved drawing's (docs/generator.md 7.10). No model.

    match.py --in paint.glb --views generate.json --out out.glb [--front=+z] [--strength 1] [--report r.json]

TRELLIS.2 does not paint the hues of the views it was shown (mostly greener and duller, once pinker). This step measures that and takes it out:
1. The paint is drawn square-on from each quarter view (the source step has already turned the mesh to its front) and
   stretched to the drawn view's outline. A view whose outline does not fit has no say: it fits when its outline shares
   FIT of its area with the mesh's, or, for thin, open or slatted things, when the gap between the two outlines (the area
   between them over their length, about half how far a solid outline is moved) is at most NEAR pixels and CLOSE of
   both lies within 2 pixels of the other. Stretching to the outline takes out a shift or a change of size, so only a
   turn shows: a bench turned 15 degrees (one 30) still fits, a quarter turn does not, and a front against its own back
   cannot be told apart.
2. Both pictures are blurred a little, and each pixel inside both gives a pair: this paint colour, that drawn colour.
3. For every colour of a Lab grid, the drawn hue that pixels of about that paint colour (REACH) most agree on.
   "Most agree" is a weighted median, so parts that do not line up are outvoted.
4. Every texel is moved by its own colour's shift, read from that grid.

It is one rule from colour to colour. It never knows where on the model a texel is, so nothing of the drawing's light,
lines or outline can be copied, and where a part sits slightly off in the mesh does not matter. Lightness stays as it
is, but for the light end: that goes up to the drawing's, never down, and takes nothing dark with it (one gain for the
whole paint turned a hen's dark tail paler).

--views is generate.json: the cut-out drawn views, never the person's own picture (make-asset skips the step when there
is no drawing). When no drawn view fits the mesh the paint is copied as it is, with a warn line.

Three numbers for the whole model (a white balance) were tried instead: as good on the hen's feathers, but they turned a
cart's cream planks lilac, because its wheels and its planks are off by different amounts."""
import argparse, json, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "delight"))
import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation, binary_erosion, gaussian_filter, map_coordinates
from lane import Mesh, fill, lin, srgb

M = np.array([[.4124564, .3575761, .1804375], [.2126729, .7151522, .0721750], [.0193339, .1191920, .9503041]])
WP = np.array([.95047, 1, 1.08883])
FRONT_AZ = {"+z": 0, "+x": 90, "-z": 180, "-x": 270}  # as stages/generate/facing.py: where the asset's front lies
FIT = .75      # a drawn view sharing less than this of its outline with the mesh has no say (hens' side views: .765 to .83)
NEAR = 4.      # ... unless the gap between the outlines (area between them over their length, in pixels of 160; about half
               # the shift for a solid shape moved) is at most this. Shared area undersells thin things: a slat or leg 2 px
               # off loses half its overlap. Two drawn park benches 2.6 to 3.7 (shared .63 to .73); a drawing against
               # another town or farm thing's mesh 4.2 at the nearest, 9.4 typical, but one bench's drawing against the
               # other bench's mesh fits
CLOSE = .85    # ... and this share of both outlines lies within 2 pixels of the other (benches .88 to .94), so a thin part
               # missed by more than its own width does not count as near
REACH = 4.     # Lab distance over which paint colours count as about the same
BLUR = 3.      # pixels of 160
OTHER = 25.    # a hue this far off is another part, not the same one shifted
DARK, LIGHT = 58., 85.  # Lab lightness under which the light end's gain does nothing and over which it is whole: mid grey paint stays as dark as it was. Chosen on one asset, looked at on two more


def lab(c):
    x = lin(np.asarray(c, float)) @ M.T / WP
    f = np.where(x > .008856, np.cbrt(x), 7.787 * x + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def linear(L):
    fy = (L[..., 0] + 16) / 116
    f = np.stack([fy + L[..., 1] / 500, fy, fy - L[..., 2] / 200], -1)
    return np.where(f ** 3 > .008856, f ** 3, (f - 16 / 116) / 7.787) * WP @ np.linalg.inv(M).T


def box(c, m, S, blur):
    """a view cut to its outline, stretched to S x S, blurred inside the outline -> Lab, inside"""
    y, x = np.nonzero(m)
    s = np.s_[y.min():y.max() + 1, x.min():x.max() + 1]
    k = np.dstack([lin(c[s]) * m[s][..., None], m[s] * 1.])
    k = np.dstack([np.asarray(Image.fromarray(k[..., i].astype("f4")).resize((S, S), Image.BOX)) for i in range(4)])
    inside = k[..., 3] > .95
    k = np.dstack([gaussian_filter(k[..., i].astype(float), blur) for i in range(4)])
    return lab(srgb(k[..., :3] / np.maximum(k[..., 3:], 1e-6))), inside


def render(m, az, R=700):
    a = np.radians(az)
    r, f = np.array([np.cos(a), 0, -np.sin(a)]), np.array([np.sin(a), 0, np.cos(a)])
    V = m.V - m.mid
    k = R * .96 / m.diag
    q = np.stack([V @ r, -V[:, 1]], -1) * k + R / 2
    own, bar, zb = np.full((R, R), -1), np.zeros((R, R, 3)), np.zeros((R, R))
    fill(q[m.F], own, bar, R, (V @ f / m.diag + 1e3)[m.F], zb)
    h = own >= 0
    uv = np.einsum("ij,ijk->ik", bar[h], m.UV[m.F[own[h]]])
    ij = np.clip((uv * m.S).astype(int), 0, m.S - 1)
    c = np.zeros((R, R, 3))
    c[h] = m.img[ij[:, 1], ij[:, 0]] / 255.
    return c, h


def fit(dm, pm):
    """how well two outlines (160 x 160) agree: (shared share of their area, the gap between them in pixels, share of both
    within 2 pixels of the other). The gap is the area between them over their mean length: a solid shape moved d pixels
    gives about d/2 (a square) to 0.8 d (a tall bar), so it is not how far apart they are"""
    iou = float((dm & pm).sum() / max((dm | pm).sum(), 1))
    edge = lambda x: (x & ~binary_erosion(x)).sum()
    gap = float((dm ^ pm).sum() / max((edge(dm) + edge(pm)) / 2, 1))
    k = np.ones((5, 5), bool)
    close = float(((dm & binary_dilation(pm, k)).sum() + (pm & binary_dilation(dm, k)).sum()) / max(dm.sum() + pm.sum(), 1))
    return iou, gap, close


def fits(iou, gap, close, aspects):
    """whether a drawn view has a say: its outline fits the mesh's (shared area, or a small gap with most of both close)
    and its box has about the mesh's shape (width over height, drawn and painted)"""
    return bool((iou >= FIT or (gap <= NEAR and close >= CLOSE)) and .6 < aspects[0] / aspects[1] < 1.67)


def wmedian(v, w):
    """weighted median along axis 1 of v (n) for weights w (g, n)"""
    o = np.argsort(v)
    c = np.cumsum(w[:, o], 1)
    return v[o][(c >= .5 * c[:, -1:]).argmax(1)]


def pairs(m, doc, folder, front):
    """every drawn view against the paint seen from the same side: (paint colours, drawn colours, what each view said)"""
    P, Q, used = [], [], {}
    for v in doc["views"]:
        a = np.asarray(Image.open(folder / v["file"]).convert("RGBA")) / 255.
        c, h = render(m, v["azimuth"] + FRONT_AZ[front])
        if not (a[..., 3] > .5).any() or not h.any():
            continue
        asp = [(np.ptp(np.nonzero(x)[1]) + 1) / (np.ptp(np.nonzero(x)[0]) + 1) for x in (a[..., 3] > .5, h)]
        (dl, dm), (pl, pm) = box(a[..., :3], a[..., 3] > .5, 160, BLUR), box(c, h, 160, BLUR)
        # a side view drawn facing the wrong way lines up mirrored: take the way round whose colours are nearer
        both = [(dl, dm), (dl[:, ::-1], dm[:, ::-1])]
        far = [float(np.linalg.norm((x - pl)[y & pm], axis=1).mean()) if (y & pm).any() else 1e9 for x, y in both]
        turned = far[1] < .9 * far[0]
        dl, dm = both[turned]
        iou, gap, close = fit(dm, pm)
        ok = fits(iou, gap, close, asp)
        used[v["id"]] = dict(fit=round(iou, 3), gap=round(gap, 2), close=round(close, 3), shape=[round(float(x), 2) for x in asp], used=ok,
                             mirrored=bool(turned))
        if ok:
            s = dm & pm
            P.append(pl[s]); Q.append(dl[s])
    return (np.concatenate(P), np.concatenate(Q), used) if P else (None, None, used)


def shifts(P, Q):
    """the hue shift (a, b) of every colour of a Lab grid: read(L) -> (n, 2). None where the paint has no such colour."""
    if len(P) > 9000:     # more pairs say nothing new
        k = np.random.default_rng(0).choice(len(P), 9000, replace=False); P, Q = P[k], Q[k]
    d = Q - P
    n, lo, hi = np.array([11, 17, 17]), np.array([0, -64, -64.]), np.array([100, 64, 64.])
    st = (hi - lo) / (n - 1)
    g = np.stack(np.meshgrid(*[np.linspace(lo[i], hi[i], n[i]) for i in range(3)], indexing="ij"), -1).reshape(-1, 3)
    sc = np.array([.6, 1, 1])     # lightness tells parts apart less well than hue does: light changes it
    same = 1 / (1 + (np.hypot(d[:, 1], d[:, 2]) / OTHER) ** 4)
    w = np.exp(-.5 * (((g[:, None] - P[None]) * sc) ** 2).sum(-1) / REACH ** 2) * same
    sup = w.sum(1)
    sh = np.stack([wmedian(d[:, k], w + 1e-30) for k in (1, 2)], -1)
    field = (sh * (sup / (sup + .002 * len(P)))[:, None]).reshape(*n, 2)
    field = np.stack([gaussian_filter(field[..., k], .5) for k in (0, 1)], -1)
    return lambda L: np.stack([map_coordinates(field[..., k], ((L - lo) / st).T, order=1, mode="nearest") for k in (0, 1)], -1)


def light_gain(P, Q):
    """how much brighter (linear) the drawing's light end is than the paint's; never under 1: a drawing darker than the
    paint is mostly its shade"""
    y = lambda L: ((np.percentile(L[:, 0], 85) + 16) / 116) ** 3
    return max(1., float(y(Q) / y(P)))


def apply(img, shift, gain, strength):
    """a (S, S, 3) byte picture with the shift and the light end's gain"""
    C, inv = np.unique(img.reshape(-1, 3), axis=0, return_inverse=True)
    N = lab(C / 255.)
    N[:, 1:] += shift(N) * strength
    t = np.clip((N[:, 0] - DARK) / (LIGHT - DARK), 0, 1)
    new = linear(N).clip(0) * (gain ** (strength * t * t * (3 - 2 * t)))[:, None]
    z, knee, ceil = new.max(1), .8, .97     # what goes over the top is bent back under it, its hue kept
    b = z > knee
    new[b] *= ((knee + (ceil - knee) * np.tanh((z[b] - knee) / (ceil - knee))) / z[b])[:, None]
    return np.rint(srgb(new) * 255).clip(0, 255).astype(np.uint8)[inv.ravel()].reshape(img.shape)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--views", type=Path, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--front", choices=FRONT_AZ, default="+z")
    ap.add_argument("--strength", type=float, default=1.)
    ap.add_argument("--report", type=Path)
    o = ap.parse_args()
    t0 = time.time()
    m = Mesh(o.src)
    P, Q, used = pairs(m, json.loads(o.views.read_text()), o.views.parent, o.front)
    said = ", ".join(f"{k} {v['fit']:.2f} (gap {v['gap']:.1f} px)" + (" mirrored" if v["mirrored"] else "") for k, v in used.items())
    rep = dict(matched=P is not None, views=used, strength=o.strength)
    if P is None:
        shutil.copyfile(o.src, o.out)
        print(f"  warn  [match] no drawn view fits the mesh ({said or 'no views'}; {FIT} needed, or a gap of {NEAR:g} px): the paint's colours stay as they are", flush=True)
    else:
        shift, gain = shifts(P, Q), light_gain(P, Q)
        m.write(o.out, apply(m.img, shift, gain, o.strength))
        before = np.median(np.abs(Q - P)[:, 1:], 0)
        new = P.copy(); new[:, 1:] += shift(P) * o.strength
        after = np.median(np.abs(Q - new)[:, 1:], 0)
        rep.update(pairs=len(P), off_before=[round(float(x), 2) for x in before], off_after=[round(float(x), 2) for x in after], light_gain=round(gain, 3))
        left = [k for k, v in used.items() if not v["used"]]
        print(f"  ok    [match] hues matched to the drawing: off by {np.hypot(*before):.1f} before, {np.hypot(*after):.1f} after (fit: {said}"
              + (f"; {' and '.join(left)} did not fit and had no say" if left else "") + ")", flush=True)
    rep["seconds"] = round(time.time() - t0, 1)
    if o.report:
        o.report.write_text(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
