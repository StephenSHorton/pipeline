#!/usr/bin/env python3
"""Bring the paint's hues back to the approved drawing's (prototype).

    match.py --in paint.glb --views generate.json --out out.glb [--strength 1 --reach 4 --white 1] [--report r.json]

TRELLIS.2 paints every asset greener and duller than the views it was shown. This step measures that and takes it out:
1. The paint is drawn square-on from each quarter view (the source step has already turned the mesh to its front) and
   stretched to the drawn view's outline. A view whose outline does not fit (--fit) has no say.
2. Both pictures are blurred a little, and each pixel inside both gives a pair: this paint colour, that drawn colour.
3. For every colour of a Lab grid, the drawn hue that pixels of about that paint colour (--reach) most agree on.
   "Most agree" is a weighted median, so parts that do not line up are outvoted.
4. Every texel is moved by its own colour's shift, read from that grid.

It is one rule from colour to colour. It never knows where on the model a texel is, so nothing of the drawing's light,
lines or outline can be copied, and where a part sits slightly off in the mesh does not matter. Lightness is left as it
is, but for --white: how far the paint's light end goes up to the drawing's, by one gain for the whole model, never down.

Three numbers for the whole model (a white balance) were tried instead: as good on the hen's feathers, but they turned a
cart's cream planks lilac, because its wheels and its planks are off by different amounts."""
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "delight"))
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates
from lane import Mesh, fill, lin, srgb

M = np.array([[.4124564, .3575761, .1804375], [.2126729, .7151522, .0721750], [.0193339, .1191920, .9503041]])
WP = np.array([.95047, 1, 1.08883])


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


def wmedian(v, w):
    """weighted median along axis 1 of v (n) for weights w (g, n)"""
    o = np.argsort(v)
    c = np.cumsum(w[:, o], 1)
    return v[o][(c >= .5 * c[:, -1:]).argmax(1)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="src", required=True); ap.add_argument("--views", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--report"); ap.add_argument("--strength", type=float, default=1.); ap.add_argument("--reach", type=float, default=4.)
    ap.add_argument("--fit", type=float, default=.75); ap.add_argument("--white", type=float, default=1.); ap.add_argument("--measure", help="measure the shift on this paint instead of --in")
    ap.add_argument("--blur", type=float, default=3.); ap.add_argument("--other", type=float, default=25.)
    o = ap.parse_args(); t0 = time.time()
    m = Mesh(o.src); p = Mesh(o.measure) if o.measure else m
    P, Q, used = [], [], {}
    for v in json.loads(Path(o.views).read_text())["views"]:
        a = np.asarray(Image.open(Path(o.views).parent / v["file"]).convert("RGBA")) / 255.
        c, h = render(p, v["azimuth"])
        asp = [(np.ptp(np.nonzero(x)[1]) + 1) / (np.ptp(np.nonzero(x)[0]) + 1) for x in (a[..., 3] > .5, h)]
        (dl, dm), (pl, pm) = box(a[..., :3], a[..., 3] > .5, 160, o.blur), box(c, h, 160, o.blur)
        # a side view drawn facing the wrong way lines up mirrored: take the way round whose colours are nearer
        far = [float(np.linalg.norm((x - pl)[y & pm], axis=1).mean()) for x, y in ((dl, dm), (dl[:, ::-1], dm[:, ::-1]))]
        turned = far[1] < .9 * far[0]
        if turned:
            dl, dm = dl[:, ::-1], dm[:, ::-1]
        iou = float((dm & pm).sum() / (dm | pm).sum()); ok = bool(iou >= o.fit and .6 < asp[0] / asp[1] < 1.67)
        used[v["id"]] = dict(fit=round(iou, 3), shape=[round(float(x), 2) for x in asp], used=ok, mirrored=turned)
        if ok:
            s = dm & pm; P.append(pl[s]); Q.append(dl[s])
    if not P:
        raise SystemExit("no drawn view fits the mesh: the colours cannot be compared")
    P, Q = np.concatenate(P), np.concatenate(Q); n = len(P)
    if n > 9000:     # more pairs say nothing new
        k = np.random.default_rng(0).choice(n, 9000, replace=False); P, Q = P[k], Q[k]
    d = Q - P
    # the colour grid, only where the paint has colours
    n, lo, hi = np.array([11, 17, 17]), np.array([0, -64, -64.]), np.array([100, 64, 64.]); st = (hi - lo) / (n - 1)
    g = np.stack(np.meshgrid(*[np.linspace(lo[i], hi[i], n[i]) for i in range(3)], indexing="ij"), -1).reshape(-1, 3)
    sc = np.array([.6, 1, 1])     # lightness tells parts apart less well than hue does: light changes it
    same = 1 / (1 + (np.hypot(d[:, 1], d[:, 2]) / o.other) ** 4)     # a hue this far off is another part, not the same one shifted
    w = np.exp(-.5 * (((g[:, None] - P[None]) * sc) ** 2).sum(-1) / o.reach ** 2) * same; sup = w.sum(1)
    sh = np.stack([wmedian(d[:, k], w + 1e-30) for k in (1, 2)], -1)
    trust = sup / (sup + .002 * len(P)); field = (sh * trust[:, None]).reshape(*n, 2)
    tr = trust.reshape(n); field = np.stack([gaussian_filter(field[..., k] * 1., .5) for k in (0, 1)], -1)
    # the light end
    y = lambda L: np.percentile(L[:, 0], 85); lw = lambda L: ((L + 16) / 116) ** 3
    gain = max(1., float((lw(y(Q)) / lw(y(P))) ** o.white)) if o.white else 1.     # never down: a drawing darker than the paint is mostly its shade
    C, inv = np.unique(m.img.reshape(-1, 3), axis=0, return_inverse=True); L = lab(C / 255.); u = ((L - lo) / st).T
    s = np.stack([map_coordinates(field[..., k], u, order=1, mode="nearest") for k in (0, 1)], -1) * o.strength
    N = L.copy(); N[:, 1:] += s; new = linear(N); Y = new @ M[1]; top = new.max(1); new = new.clip(0) * gain
    z = new.max(1); knee, ceil = .8, .97; b = z > knee; new[b] *= ((knee + (ceil - knee) * np.tanh((z[b] - knee) / (ceil - knee))) / z[b])[:, None]
    m.write(o.out, np.rint(srgb(new) * 255).clip(0, 255).astype(np.uint8)[inv.ravel()].reshape(m.img.shape))
    rep = dict(views=used, pairs=len(P), shift_before=[round(float(x), 2) for x in np.median(d, 0)], white_gain=round(gain, 3), seconds=round(time.time() - t0, 1),
               settings=dict(strength=o.strength, reach=o.reach, fit=o.fit, white=o.white, blur=o.blur, other=o.other))
    print(json.dumps(rep))
    if o.report:
        Path(o.report).write_text(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
