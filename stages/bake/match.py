#!/usr/bin/env python3
"""Step match: bring the paint's hues, and its lightness where the light removal went too far, back to the approved drawing's
(docs/generator.md 7.10). No model.

    match.py --in paint.glb --views generate.json --out out.glb [--raw painted.glb] [--front=+z] [--strength 1] [--report r.json]

TRELLIS.2 does not paint the hues of the views it was shown (mostly greener and duller, once pinker). This step measures that and takes it out:
1. The paint is drawn square-on from each quarter view (the source step has already turned the mesh to its front) and
   stretched to the drawn view's outline. A view whose outline does not fit has no say: it fits when its outline shares
   FIT of its area with the mesh's, or, for thin, open or slatted things, when the gap between the two outlines (the area
   between them over their length, about half how far a solid outline is moved) is at most NEAR pixels and CLOSE of
   both lies within 2 pixels of the other. Stretching to the outline takes out a shift or a change of size, so only a
   turn shows: a bench turned 15 degrees (one 30) still fits, a quarter turn does not, and a front against its own back
   cannot be told apart.
2. Both pictures are blurred a little, and each pixel inside both gives a pair: this paint colour, that drawn colour, this
   place on the model. An ear or a mane is seldom built just where it was drawn, so each patch of paint is first laid on the
   patch of the drawing, at most NUDGE pixels away, that is most like it.
3. For every place on the model (AREA wide) and every colour of a Lab grid, the drawn hue that the pixels of about that
   paint colour (REACH) near that place most agree on. "Most agree" is a weighted median, so a part that still does not line
   up is outvoted, and a pixel drawn far darker or lighter than the paint (DEEP) hardly counts. A colour no drawn view
   shows there takes the shift most agreed on over the whole model.
4. That shift is cut back wherever it would leave the colour there further from the drawing than the paint was. (Judging a
   place by all its colours together as well kept a bench's iron blue: beside it is wood, which had less to move.)
5. Every texel is moved by the shift of its own colour at its own place.

The place matters because the generator paints two areas alike that were drawn differently: a horse's cream mane and its
pink body came out one cream, and one shift for that colour turned the mane as pink as the body (decisions.md D69). Only a
hue shared by a whole place moves, so the drawing's lines and outline are not copied. The light end goes up to the drawing's,
never down, and takes nothing dark with it (one gain for the whole paint turned a hen's dark tail paler).

--raw is the paint before the light removal (delight). That step cannot tell a dark material from shade: it lifted a dog's
red-brown coat to a pale, blotchy tan and a lamp's dark iron to grey. So before the hues, each colour in each part of the model
gives back the share of its lift that took it past the drawing's own lit lightness for it (GIVE, LIT, WIDE), and the raw paint's hue with it.
Where that step darkened a colour below what is drawn, it is undone the same way. A share, so the paint only ever lies between
the two paints: what was lifted never ends darker than the generator painted it, which a rule that moved lightness by itself did (decisions.md D47, D76). Without --raw lightness stays as it is.

--views is generate.json: the cut-out drawn views, never the person's own picture (make-asset skips the step when there
is no drawing). When no drawn view fits the mesh the paint is copied as it is, with a warn line.

Three numbers for the whole model (a white balance) were tried instead: as good on the hen's feathers, but they turned a
cart's cream planks lilac, because its wheels and its planks are off by different amounts."""
import argparse, json, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / "delight"))
import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation, binary_erosion, distance_transform_edt, gaussian_filter, label, map_coordinates
from scipy.spatial import cKDTree
from scipy.spatial.distance import cdist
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
SCRAP = .02    # a loose piece of a cut-out smaller than this share of its largest piece is not part of the thing
REACH = 4.     # Lab distance over which paint colours count as about the same
BLUR = 3.      # pixels of 160
OTHER = 25.    # a hue this far off is another part, not the same one shifted
DEEP = 15.     # and so is a lightness this far off, or it is a hole or deep shade: black has no hue to give (a cart's planks,
               # drawn as an open barrel's dark, turned blue), and a dark red-brown's hue on pale paint is salmon (a dog's back)
AREA = .05     # of the model's diagonal: how wide a place is (a horse's mane is about .1 wide)
NUDGE, PATCH, STAY = 8, 4., 1.  # how far a patch of the drawing may be moved to lie on its own part, how wide a patch is (pixels of 160), and what a pixel of it costs in Lab
OUT = .05      # how far out along its normal a place is taken
ENOUGH = 8.    # pairs of one colour in one place that count as much as the whole model's
FEW = 10       # a place with fewer pairs than this is not judged
GIVE = .7      # the drawing's lit lightness for a colour is this quantile of what is drawn there: above its shade and lines, below its shine
LIT = -.15     # ... taken where the surface does not face down (the up part of its normal), so an underside's drawn shade is not read as its colour
WIDE = .2      # ... from places this near (of the diagonal; four times AREA): a horse's tail apart from its body, a flank not apart from its belly
SAME = 6.      # ... and from paint this near in colour (Lab, lightness counted SC times)
EVEN = 8       # texels over which the share given back is evened out: wider than a painted hair, narrower than a patch of coat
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


def spots(m):
    """where each corner of the mesh is, in shares of the model's diagonal, moved out along its normal: the two sides of an
    ear, or a mane and the neck under it, are then two places"""
    return (m.V - m.mid) / m.diag + OUT * m.N


def texel_spots(m):
    """spots() for every texel; one outside every triangle is where its nearest neighbour is, so seams take no other colour"""
    m.texels()
    at = np.zeros((m.S, m.S, 3), np.float32)
    at[m.use] = np.einsum("ij,ijk->ik", m.bar, spots(m)[m.F[m.own[m.use]]])
    i, j = distance_transform_edt(~m.use, return_distances=False, return_indices=True)
    return at[i, j]


def render(m, az, R=700, raw=None):
    """the paint seen square-on: colour, inside, place (spots). With raw, another picture for the same mesh, also its colour and how far up each pixel faces"""
    a = np.radians(az)
    r, f = np.array([np.cos(a), 0, -np.sin(a)]), np.array([np.sin(a), 0, np.cos(a)])
    V = m.V - m.mid
    k = R * .96 / m.diag
    q = np.stack([V @ r, -V[:, 1]], -1) * k + R / 2
    at = np.zeros((R, R, 3))
    own, bar, zb = np.full((R, R), -1), np.zeros((R, R, 3)), np.zeros((R, R))
    fill(q[m.F], own, bar, R, (V @ f / m.diag + 1e3)[m.F], zb)
    h = own >= 0
    uv = np.einsum("ij,ijk->ik", bar[h], m.UV[m.F[own[h]]])
    ij = np.clip((uv * m.S).astype(int), 0, m.S - 1)
    c = np.zeros((R, R, 3))
    c[h] = m.img[ij[:, 1], ij[:, 0]] / 255.
    at[h] = np.einsum("ij,ijk->ik", bar[h], spots(m)[m.F[own[h]]])
    if raw is None:
        return c, h, at
    b, up = np.zeros((R, R, 3)), np.zeros((R, R))
    b[h] = raw[ij[:, 1], ij[:, 0]] / 255.
    up[h] = np.einsum("ij,ij->i", bar[h], m.N[m.F[own[h]]][..., 1])
    return c, h, at, b, up


def places(at, m, S):
    """where on the model each pixel of box() lies"""
    y, x = np.nonzero(m)
    s = np.s_[y.min():y.max() + 1, x.min():x.max() + 1]
    k = np.dstack([at[s], m[s] * 1.])
    k = np.dstack([np.asarray(Image.fromarray(k[..., i].astype("f4")).resize((S, S), Image.BOX)) for i in range(4)])
    return k[..., :3] / np.maximum(k[..., 3:], 1e-6)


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


def wmedian(v, w, q=.5):
    """weighted median (or quantile q) along axis 1 of v (n) for weights w (g, n)"""
    o = np.argsort(v)
    c = np.cumsum(w[:, o], 1)
    return v[o][(c >= q * c[:, -1:]).argmax(1)]


def no_scraps(shown):
    """a cut-out's outline without loose pieces under SCRAP of its largest: the tip of the next panel's tail beside a dog made its
    front twice as wide, so that it fitted nothing. Against the largest, so a thing drawn as many small pieces keeps them"""
    piece, n = label(shown, np.ones((3, 3)))
    size = np.bincount(piece.ravel(), minlength=n + 1)
    size[0] = 0
    return (size >= SCRAP * size.max())[piece] & shown


def pairs(m, doc, folder, front):
    """every drawn view against the paint seen from the same side: (paint colours, drawn colours, where on the model, what each view said)"""
    views, used = seen(m, doc, folder, front)
    return (*settle(views), used) if views else (None, None, None, used)


def seen(m, doc, folder, front, raw=None):
    """the drawn views that fit, each as [paint, inside, drawing, inside, places] (160 x 160, Lab), and what every view said. With raw,
    the picture the paint had before its light was taken out, also [raw paint, how far up it faces]"""
    views, used = [], {}
    for v in doc["views"]:
        a = np.asarray(Image.open(folder / v["file"]).convert("RGBA")) / 255.
        c, h, at, *more = render(m, v["azimuth"] + FRONT_AZ[front], raw=raw)
        shown = no_scraps(a[..., 3] > .5)
        if not shown.any() or not h.any():
            continue
        asp = [(np.ptp(np.nonzero(x)[1]) + 1) / (np.ptp(np.nonzero(x)[0]) + 1) for x in (shown, h)]
        (dl, dm), (pl, pm) = box(a[..., :3], shown, 160, BLUR), box(c, h, 160, BLUR)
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
            views.append([pl, pm, dl, dm, places(at, h, 160)])
            if more:
                views[-1] += [box(more[0], h, 160, BLUR)[0], places(more[1][..., None].repeat(3, 2), h, 160)[..., 0]]
    return views, used


def cells(X):
    """the AREA-wide cells of the model that hold a pair, and which of them each pair is in"""
    c, i = np.unique(np.floor(X / AREA).astype(int), axis=0, return_inverse=True)
    return c, i.ravel()


def by_area(P, Q, X, moved):
    """how far the paint's hue is from the drawing's, area by area (a cell AREA wide with FEW pairs or more), before and after"""
    _, i = cells(X)
    n = np.bincount(i)
    mean = lambda v: np.stack([np.bincount(i, v[:, k]) for k in (1, 2)], -1) / n[:, None]
    was, now = (np.linalg.norm(mean(v) - mean(Q), axis=1)[n >= FEW] for v in (P, moved))
    if not len(was):
        return None
    return dict(areas=len(was), off_before=round(float(was.mean()), 2), off_after=round(float(now.mean()), 2),
                further=int((now > was + 1).sum()), worst=round(float((now - was).max()), 2))


def settle(views):
    """the pairs of the views that fit, (paint colours, drawn colours, where on the model, and whatever else seen() gave each view),
    each patch of paint paired with the patch of the drawing that is the same part"""
    P, Q = (np.concatenate([v[i][v[1] & v[3]] for v in views]) for i in (0, 2))
    to = reader(overall(P, Q).reshape(*N, 2))
    out = []
    for pl, pm, dl, dm, *more in views:
        want = pl.copy()
        want[..., 1:] += to(pl.reshape(-1, 3)).reshape(*pm.shape, 2)
        dl, dm = nudged(want, pm, dl, dm)
        s = dm & pm
        out.append([v[s] for v in (pl, dl, *more)])
    return tuple(np.concatenate(v) for v in zip(*out))


def nudged(want, pm, dl, dm):
    """the drawing with every patch moved by at most NUDGE pixels to where it is most like the paint: an ear or a mane is
    seldom built just where it was drawn"""
    S, r = len(pm), NUDGE
    best, bl, bm = np.full((S, S), np.inf), dl.copy(), dm.copy()
    pad = lambda a: np.pad(a, [(r, r), (r, r)] + [(0, 0)] * (a.ndim - 2))
    DL, DM = pad(dl), pad(dm)
    for y in range(-r, r + 1, 2):
        for x in range(-r, r + 1, 2):
            c, i = DL[r + y:r + y + S, r + x:r + x + S], DM[r + y:r + y + S, r + x:r + x + S]
            e = np.where(i, np.minimum(np.linalg.norm((c - want) * SC, axis=-1), OTHER), OTHER) * pm
            e = gaussian_filter(e, PATCH) / np.maximum(gaussian_filter(pm * 1., PATCH), 1e-3) + STAY * np.hypot(y, x)
            b = e < best
            best[b], bl[b], bm[b] = e[b], c[b], i[b]
    return bl, bm


LO, HI, N = np.array([0, -64, -64.]), np.array([100, 64, 64.]), np.array([11, 17, 17])  # the Lab grid
STEP = (HI - LO) / (N - 1)
SC = np.array([.6, 1, 1])     # lightness tells parts apart less well than hue does: light changes it


def alike(d):
    """how much a pair with this difference (Lab) counts as one part of the thing: little when it is another part or a hole"""
    return 1 / (1 + (np.hypot(d[:, 1], d[:, 2]) / OTHER) ** 4) / (1 + (d[:, 0] / DEEP) ** 6)


def agreed(P, Q, w=None):
    """the hue shift (a, b) most of the pairs near each colour of the Lab grid ask for, and how many they are"""
    if len(P) > 9000:     # more pairs say nothing new
        k = few(len(P), 9000); P, Q, w = P[k], Q[k], None if w is None else w[k]
    g = np.stack(np.meshgrid(*[np.linspace(LO[i], HI[i], N[i]) for i in range(3)], indexing="ij"), -1).reshape(-1, 3)
    d = Q - P
    same = alike(d) * (1 if w is None else w)
    sh, sup = np.zeros((len(g), 2)), np.zeros(len(g))
    on = np.nonzero((np.abs(g - np.clip(g, P.min(0), P.max(0))) * SC).max(1) < 2 * REACH)[0]   # the rest have nobody near
    k = np.exp(-.5 * (((g[on, None] - P[None]) * SC) ** 2).sum(-1) / REACH ** 2) * same
    sup[on] = k.sum(1)
    sh[on] = np.stack([wmedian(d[:, j], k + 1e-30) for j in (1, 2)], -1)
    return sh, sup, k, on


def overall(P, Q):
    """the shift of every colour of the grid, wherever it is; none where the paint has no such colour"""
    sh, sup, _, _ = agreed(P, Q)
    c = (sup / (sup + .002 * min(len(P), 9000))).reshape(*N, 1)
    soft = lambda v: gaussian_filter(v, (.5, .5, .5, 0))
    return (soft(sh.reshape(*N, 2) * c) / (soft(c) + .05)).reshape(-1, 2)     # a colour at the edge of the paint's is not pulled to no shift


def reader(field):
    """a shift for each Lab colour, read off a grid of them"""
    return lambda L: np.stack([map_coordinates(field[..., k], ((L - LO) / STEP).T, order=1, mode="nearest") for k in (0, 1)], -1)


def few(n, most):
    return np.random.default_rng(0).choice(n, most, replace=False) if n > most else np.arange(n)


def shifts(P, Q, X):
    """the hue shift (a, b) of a colour at a place: read(L, x) -> (n, 2)"""
    k = few(len(P), 40000)     # more pairs say nothing new
    P, Q, X = P[k], Q[k], X[k]
    whole = overall(P, Q)
    # places: one per AREA-wide cell of the model that a drawn view sees
    cell, _ = cells(X)
    at = (cell + .5) * AREA
    fields = np.empty((len(at), len(whole), 2))
    tree = cKDTree(X)
    for i, near in enumerate(tree.query_ball_point(at, 2.5 * AREA)):
        near = np.array(near, int)
        near, many = near[few(len(near), 500)], max(1., len(near) / 500)
        f = whole.copy()
        if len(near):
            p, q = P[near], Q[near]
            sh, sup, k, on = agreed(p, q, np.exp(-.5 * ((X[near] - at[i]) ** 2).sum(1) / AREA ** 2))
            f += (sh - whole) * (sup * many / (sup * many + ENOUGH))[:, None]
            # never further from what is drawn here than the paint already is
            d = (q - p)[:, 1:]
            t = np.linspace(1, 0, 6)
            dd, df, ff = (d ** 2).sum(1), f[on] @ d.T, (f[on] ** 2).sum(1)[:, None]
            cost = np.stack([(k * np.sqrt(np.maximum(dd - 2 * u * df + u * u * ff, 0))).sum(1) for u in t])
            f[on] *= t[cost.argmin(0)][:, None]
        fields[i] = f
    fields = fields.reshape(len(at), *N, 2)
    near = cKDTree(at)

    def read(L, x):
        # neighbours of about one colour share an answer: a sixth of a place, a quarter of a grid step
        key = np.hstack([np.floor(x / (AREA / 6)), np.floor((L - LO) / STEP * 4)]).astype(np.int64)
        key -= key.min(0)
        one = np.ravel_multi_index(key.T, key.max(0) + 1)
        _, first, back = np.unique(one, return_index=True, return_inverse=True)
        d, i = near.query(x[first], k=min(8, len(at)))
        d, i = d.reshape(len(first), -1), i.reshape(len(first), -1)
        w = np.exp(-.5 * (d ** 2 - d[:, :1] ** 2) / (.6 * AREA) ** 2)
        w /= w.sum(1, keepdims=True)
        c = ((L[first] - LO) / STEP).T
        out = np.zeros((len(first), 2))
        for j in range(w.shape[1]):
            for b in (0, 1):
                out[:, b] += w[:, j] * map_coordinates(fields[..., b], np.vstack([i[:, j], c]), order=1, mode="nearest")
        return out[back.ravel()]

    return read


def mix(L, B, t):
    """Lab colours L taken the share t of the way back to B, in log light"""
    a, b = (np.log(linear(v).clip(1e-4)) for v in (L, B))
    return lab(srgb(np.exp(a + (b - a) * t[..., None])))


def traits(L, B, X):
    """what tells one material at one part of the model from another, in units of SAME: lightness now the light is out, the hue
    the raw paint B would have at that lightness (shade takes hue down with it), and the place"""
    grow = (L[:, 0] + 16) / (np.maximum(B[:, 0], 2) + 16)
    return np.c_[L[:, 0] * SC[0], B[:, 1:] * grow[:, None]] / SAME, X / WIDE


def given_back(L, Q, X, B, up):
    """how much of the light removal each colour at each place gives back: read(L, B, x) -> share, 0 to 1. L paint without its light,
    Q drawn, X places, B the raw paint, up how far up each faces. Only ever towards the drawing: a colour lifted past what is drawn, or
    darkened below it, goes back; one the raw paint would take further off keeps what it has"""
    c, x = traits(L, B, X)
    at = few(len(L), 2500)
    lit = np.nonzero(up > LIT)[0]
    lit = lit if len(lit) >= FEW else np.arange(len(L))
    lit = lit[few(len(lit), 9000)]
    share = []
    for i in np.array_split(at, 10):
        hue = cdist(c[i], c[lit], "sqeuclidean")
        # where nothing like it is seen near, the same colour anywhere on the model speaks
        w = np.exp(-.5 * (hue + cdist(x[i], x[lit], "sqeuclidean"))) + 1e-9 * np.exp(-hue / 8) + 1e-30
        now, was = (w @ v[lit, 0] / w.sum(1) for v in (L, B))
        over, lift = now - wmedian(Q[lit, 0], w, GIVE), now - was      # both can be under 0
        share.append(np.clip(over * lift / np.maximum(lift ** 2, 1), 0, 1))
    share, tree = np.concatenate(share), cKDTree(np.c_[c, x][at])

    def read(L, B, x):
        k = np.hstack(traits(L, B, x))
        key = np.floor(k * SAME).astype(np.int64)      # neighbours of one colour share an answer
        key -= key.min(0)
        _, first, back = np.unique(np.ravel_multi_index(key.T, key.max(0) + 1), return_index=True, return_inverse=True)
        d, i = tree.query(k[first], k=min(24, len(at)))
        d, i = d.reshape(len(first), -1), i.reshape(len(first), -1)
        w = np.exp(-.5 * (d ** 2 - d[:, :1] ** 2) / .67 ** 2)
        return ((share[i] * w).sum(1) / w.sum(1))[back.ravel()]

    return read


def light_gain(P, Q):
    """how much brighter (linear) the drawing's light end is than the paint's; never under 1: a drawing darker than the
    paint is mostly its shade"""
    y = lambda L: ((np.percentile(L[:, 0], 85) + 16) / 116) ** 3
    return max(1., float(y(Q) / y(P)))


def apply(img, shift, gain, strength, at):
    """a (S, S, 3) byte picture with the shift and the light end's gain; at (S, S, 3): where on the model each texel is"""
    N = lab(img.reshape(-1, 3) / 255.)
    N[:, 1:] += shift(N, at.reshape(-1, 3)) * strength
    t = np.clip((N[:, 0] - DARK) / (LIGHT - DARK), 0, 1)
    new = linear(N).clip(0) * (gain ** (strength * t * t * (3 - 2 * t)))[:, None]
    z, knee, ceil = new.max(1), .8, .97     # what goes over the top is bent back under it, its hue kept
    b = z > knee
    new[b] *= ((knee + (ceil - knee) * np.tanh((z[b] - knee) / (ceil - knee))) / z[b])[:, None]
    return np.rint(srgb(new) * 255).clip(0, 255).astype(np.uint8).reshape(img.shape)


def evened(t, at):
    """the shares t (S, S) averaged over EVEN texels, with those neighbours in the picture that also lie beside each other on the
    model (at): strand by strand, the light hairs of a coat kept their lift, the dark ones lost it, and the coat came out in flecks"""
    apart = 3 * np.median(np.linalg.norm(np.diff(at[::8], axis=1), axis=-1)) + 1e-9
    for ax in (0, 1):
        total, n = t.copy(), np.ones_like(t)
        for d in range(EVEN // 4, 2 * EVEN + 1, max(EVEN // 4, 1)):
            a, b = ((np.s_[:, d:], np.s_[:, :-d]), (np.s_[d:], np.s_[:-d]))[ax == 0]
            w = np.exp(-.5 * (d / EVEN) ** 2) * (((at[a] - at[b]) ** 2).sum(-1) < (apart * d) ** 2)
            total[a] += w * t[b]; n[a] += w
            total[b] += w * t[a]; n[b] += w
        t = total / n
    return t


def give_back(img, raw, at, back, strength):
    """a (S, S, 3) byte picture with each texel's share of the light removal undone, and those shares (S, S)"""
    out, t = img.copy(), np.zeros(img.shape[:2], np.float32)
    strips = [np.s_[y:y + 256] for y in range(0, len(img), 256)]     # a strip at a time: the logs of a 4096 px picture are large
    both = lambda s: (lab(v[s].reshape(-1, 3) / 255.) for v in (img, raw))
    for s in strips:
        t[s] = (back(*both(s), at[s].reshape(-1, 3)) * strength).reshape(t[s].shape)
    t = evened(t, at)
    for s in strips:
        L, B = both(s)
        k = t[s] > 0
        out[s][k] = np.rint(srgb(linear(mix(L, B, t[s].ravel())).clip(0, 1)) * 255).astype(np.uint8).reshape(out[s].shape)[k]
    return out, t


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--views", type=Path, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--raw", help="the paint before its light was taken out (the same mesh)")
    ap.add_argument("--front", choices=FRONT_AZ, default="+z")
    ap.add_argument("--strength", type=float, default=1.)
    ap.add_argument("--report", type=Path)
    o = ap.parse_args()
    t0 = time.time()
    m = Mesh(o.src)
    raw = Mesh(o.raw) if o.raw else None
    if raw and (raw.img.shape != m.img.shape or raw.UV.shape != m.UV.shape or raw.F.shape != m.F.shape or (raw.F != m.F).any() or not np.allclose(raw.UV, m.UV)):
        raise SystemExit("--raw is not the same mesh and picture size as --in")
    views, used = seen(m, json.loads(o.views.read_text()), o.views.parent, o.front, raw.img if raw else None)
    said = ", ".join(f"{k} {v['fit']:.2f} (gap {v['gap']:.1f} px)" + (" mirrored" if v["mirrored"] else "") for k, v in used.items())
    rep = dict(matched=bool(views), views=used, strength=o.strength)
    if not views:
        shutil.copyfile(o.src, o.out)
        print(f"  warn  [match] no drawn view fits the mesh ({said or 'no views'}; {FIT} needed, or a gap of {NEAR:g} px): the paint's colours stay as they are", flush=True)
    else:
        at, img, light = texel_spots(m), m.img, ""
        P, Q, X, *more = settle(views)
        if raw:
            back = given_back(P, Q, X, *more)
            of = lambda L, B, x: mix(L, B, back(L, B, x) * o.strength)
            for v in views:
                v[0] = of(v[0].reshape(-1, 3), v[5].reshape(-1, 3), v[4].reshape(-1, 3)).reshape(v[0].shape)
            img, share = give_back(m.img, raw.img, at, back, o.strength)
            mid = [round(float(np.median(v[:, 0])), 1) for v in (more[0], P, Q)]
            P, Q, X, *_ = settle(views)
            mid.insert(2, round(float(np.median(P[:, 0])), 1))
            rep["light"] = dict(zip(("raw", "unlit", "now", "drawn"), mid), given_back=round(float(share[m.use].mean()), 3))
            light = f"; lightness {mid[1]:.0f} to {mid[2]:.0f}, drawn {mid[3]:.0f} with its shade"
        shift, gain = shifts(P, Q, X), light_gain(P, Q)
        m.write(o.out, apply(img, shift, gain, o.strength, at))
        before = np.median(np.abs(Q - P)[:, 1:], 0)
        new = P.copy(); new[:, 1:] += shift(P, X) * o.strength
        after = np.median(np.abs(Q - new)[:, 1:], 0)
        rep.update(pairs=len(P), off_before=[round(float(x), 2) for x in before], off_after=[round(float(x), 2) for x in after], light_gain=round(gain, 3),
                   areas=by_area(P, Q, X, new))
        left = [k for k, v in used.items() if not v["used"]]
        print(f"  ok    [match] hues matched to the drawing: off by {np.hypot(*before):.1f} before, {np.hypot(*after):.1f} after{light} (fit: {said}"
              + (f"; {' and '.join(left)} did not fit and had no say" if left else "") + ")", flush=True)
    rep["seconds"] = round(time.time() - t0, 1)
    if o.report:
        o.report.write_text(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
