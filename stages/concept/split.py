"""Split a drawn four-view sheet into its panels and check them (docs/generator.md section 8). No model here.

Ported by reading and re-writing pipeline-legacy:scripts/flat2d/views.py (split_sheet, check_panels without the
vision-model parts, side_iou, to_lab, blobs, drop_lines) and pipeline-legacy:scripts/flat2d/parts.py (ground_key).

The subject mask is every pixel farther than the ground tolerance from the ground key (the sheet's border median),
with thin full-width lines dropped and holes filled; on an uneven ground (a studio floor with a horizon and a shadow,
what Qwen-Image-2512 likes to put under a thing) one colour cannot do it, so the ground is grown in from the sheet's
border over smooth grey instead (smooth_ground): on a light grey ground a white subject's pale patches match
the key, and without the fill they read as holes that break it into pieces. Legacy cut panels out with Apple Vision;
Pipeline does not (Generate cuts each view with BiRefNet, generator.md 7.5).

Hard flaws (a new seed may fix them): empty:<view>, pieces:<view>, small:<view>, colour, side (the side views are
not mirror images, or they face the same way), repeat:<view> (a creature's side view that is its back or front drawn
again), angle:<view> (a four-legged creature's side view drawn from an angle, side_angle; the view is still used). For a
thing a side that looks like its back is only a note: a box is drawn right that way.
When both side views face one way, the front and back views say which way that is (which_way).
Notes only: height, quarters, cloudy, shadow.
Not checked (no vision model in the registry): facing, likeness, caption.
"""
from __future__ import annotations

import numpy as np
from PIL import Image
from scipy import ndimage

from sheet_prompt import PANELS

# The ground key (legacy parts.py): models rarely paint the exact colour asked for.
KEY_TOL, KEY_MAX_TOL, KEY_BORDER = 36, 96, 8

AREA_MIN = 0.02  # empty: under this share of the cell is subject
FILL_MIN = 0.50  # small: subject box under this share of the cell (architecture.md fill gate; it aims for 70%)
FILL_AIM = 0.70
COLOUR_DE = 18.0  # colour: a view's mean Lab colour farther than this from the views' median
SIDE_IOU = 0.6  # side: right against mirrored left silhouette IoU under this ...
SIDE_SAME = 0.05  # ... or right against the left NOT mirrored beating it by more than this: both face one way
SIDE_FACE = 0.85  # ... or, colour and shape together, the left as drawn matching the right better than this share of
#                   the mirrored left's distance: both face one way. The silhouette alone missed it on the third hen
#                   sheet (IoU 0.73 against 0.71, both hens facing left); the comb and tail colours did not (22 vs 28).
SIDE_GRID = 48  # cells across the side-view signature
REPEAT = 30.0  # a side view this near (side_distance) to the back or front view is that view again. Seed 1207's two
#               were 16 and 18; the nearest real side views (hens, carts) 46 and up
REPEAT_WIDTH = 1.15  # ... and no more than this much wider or narrower for its height
ENDS_GRID, ENDS_SHARE = 32, 0.25  # which_way: rows compared, and how much of the side view's length is an "end"
ENDS_AGREE = 0.45  # both side views together must fit the front and back this well (a correlation, -1 to 1). Ten
#                   hen sheets with both sides facing one way: 0.56 to 0.82 for the pair, every one the right way
ENDS_APART = 8.0  # mean Lab distance between the front and back views' rows under which they cannot tell the ends apart.
#                  Hens 18 to 28. A cart whose two ends are alike had 7, and one of its side views pointed the wrong way
ENDS_SIDE = 4.0  # ... and the same between the two ends of a side view (hens 12 to 21)
UNDER_SHARE = 0.03  # of a side view's box: a piece of floor in its lower half larger than this is ground, not a pale patch
FEET_BAND = 0.12  # of the subject's height: a foot ends within this of the lowest one
FEET_APART = 0.15  # ... and this much empty ground lies between the fore feet and the hind feet
FEET_SHADE = 0.6  # near the feet, smooth ground-tinted pixels this bright (against the key) are floor in shade, not leg
FEET_STEP = 22  # as SMOOTH_STEP, for a second look at a shadow with a steeper edge
FEET_HOLE = 0.002  # of the height squared: a gap in a leg smaller than this is leg
FEET_SLOPE = 0.125  # how steeply a line on the drawn floor climbs when it runs straight away from the viewer. Set by eye
#                     and by the farm models' outlines on the farm horse, dog and pig (35 to 45 degrees): slopes 0.10 to 0.16
ANGLE_MAX = 15.0  # degrees: a side view drawn further from square-on than this is an angle flaw. Square-on horse,
#                   dog and pig sides measured 9 or less; the farm horse, dog and pig 40 to 51
PIECE_SHARE = 0.15  # a second blob this big next to the largest is a second subject ...
PIECE_GAP = 0.02  # ... unless it sits within this share of the cell height of the rest (one subject's parts)
HEIGHT_SPREAD = 0.06  # note: views drawn at different heights (Generate frames each view on its own)
LINE_FILL, LINE_THIN = 0.8, 0.015  # a row this full and at most this thick is a drawn line, not the subject
LINE_ALL, LINE_CLEAR = 0.97, 0.05  # ... but a cart's shafts and axle fill a row too: unless the row is full right
#                                    across, a line has (almost) nothing on at least one side of it
CLOUDY_TOL = 45  # a ground noisier than this is cloudy
SMOOTH_STEP, SMOOTH_HUE = 10, 30  # uneven ground: levels a pixel, and how far from the key's tint, over three channels
SHADOW_SHARE = 0.005  # share of the sheet that may be shadow-coloured subject before it is a note

NOTE_TEXT = {
    "quarters": "no clear gaps between the views; cut in equal quarters",
    "height": "the views are drawn at different heights; Generate frames each one on its own",
    "cloudy": "the ground is uneven; the cut-out in Generate handles it",
    "repeat": "a side view looks the same as the back or front view: right for a box, wrong for a thing with a side of its own",
    "shadow": "there is a shadow-coloured patch in a view; it may be a drawn shadow",
}


def ground_key(im: Image.Image) -> dict:
    """{'rgb': [r, g, b], 'tol': n}: the border's median colour and a tolerance wide enough for its noise."""
    rgb = np.asarray(im.convert("RGB")).astype(np.int32)
    h, w = rgb.shape[:2]
    b = max(1, min(KEY_BORDER, w // 4, h // 4))
    pts = np.concatenate([rgb[:, :b].reshape(-1, 3), rgb[:, w - b:].reshape(-1, 3),
                          rgb[:b, b:w - b].reshape(-1, 3), rgb[h - b:, b:w - b].reshape(-1, 3)])
    med = np.sort(pts, axis=0)[len(pts) // 2]
    spread = np.sort(np.abs(pts - med).sum(-1))
    p90 = int(spread[int(len(spread) * 0.9)])
    return {"rgb": [int(v) for v in med], "tol": int(max(KEY_TOL, min(KEY_MAX_TOL, round(p90 * 1.5))))}


def ground_of(rgb: np.ndarray, key: dict) -> np.ndarray:
    k = np.asarray(key["rgb"], dtype=np.int32)
    return np.abs(rgb.astype(np.int32) - k).sum(-1) <= int(key["tol"])


def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
    """[start, end) runs of True."""
    out, i, n = [], 0, len(flags)
    while i < n:
        if flags[i]:
            j = i
            while j < n and flags[j]:
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def drop_lines(fg: np.ndarray) -> np.ndarray:
    """Clear thin rows that are almost all subject: a drawn baseline or floor line. Rows only."""
    fg = fg.copy()
    full = fg.mean(axis=1) >= LINE_FILL
    thin = max(2, int(round(fg.shape[0] * LINE_THIN)))
    share = fg.mean(axis=1)
    for a, b in _runs(full):
        beside = min(share[max(0, a - thin):a].min(initial=1.0), share[b:b + thin].min(initial=1.0))
        if b - a <= thin and (share[a:b].max() >= LINE_ALL or beside <= LINE_CLEAR):
            fg[a:b, :] = False
    return fg


def smooth_ground(rgb: np.ndarray, key: dict) -> np.ndarray:
    """The ground when it is not one colour: every pixel reached from the sheet's border without crossing an edge or
    leaving the ground's tint. A gradient, a horizon and a soft shadow are all ground this way."""
    px = ndimage.gaussian_filter(rgb.astype(np.float32), (1, 1, 0))
    step = sum(np.hypot(ndimage.sobel(px[..., c], 0), ndimage.sobel(px[..., c], 1)) for c in range(3)) / 8
    k = np.asarray(key["rgb"], np.float32)
    tint = np.abs((px - px.mean(-1, keepdims=True)) - (k - k.mean())).sum(-1) < SMOOTH_HUE
    labels, _ = ndimage.label((step < SMOOTH_STEP) & tint)
    edge = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    return ndimage.binary_dilation(np.isin(labels, edge[edge > 0]), iterations=2) & tint


def subject_mask(image: Image.Image, key: dict) -> np.ndarray:
    rgb = np.asarray(image.convert("RGB"))
    fg = drop_lines(~(smooth_ground(rgb, key) if key["tol"] > CLOUDY_TOL else ground_of(rgb, key)))
    return ndimage.binary_fill_holes(fg)


def _cut(fg: np.ndarray, axis: int, target: float, reach: float) -> int | None:
    """The middle of the empty band (columns for axis 0, rows for axis 1) nearest target, within reach."""
    occupied = fg.sum(axis=axis)
    empty = occupied <= max(1, int(fg.shape[axis] * 0.003))
    best = None
    for a, b in _runs(empty):
        if a == 0 or b == len(empty):
            continue  # the margin outside the views, not a gap between them
        mid = (a + b) / 2
        d = abs(mid - target)
        if d <= reach and (best is None or d < best[0]):
            best = (d, int(round(mid)))
    return None if best is None else best[1]


def split_sheet(fg: np.ndarray) -> dict:
    """{'how': 'gaps'|'quarters', 'boxes': {id: [x0, y0, x1, y1]}} in PANELS order, for a 2 x 2 grid: cut at the
    empty bands nearest the grid lines, else in equal quarters."""
    h, w = fg.shape
    row = _cut(fg, 1, h / 2, h / 4)
    cells = []
    for y0, y1 in ((0, row or h // 2), (row or h // 2, h)):
        cells.append((y0, y1, _cut(fg[y0:y1], 0, w / 2, w / 4)))
    found = row is not None and all(c[2] is not None for c in cells)
    if not found:
        cells = [(0, h // 2, w // 2), (h // 2, h, w // 2)]
    (a0, a1, ac), (b0, b1, bc) = cells
    boxes = [[0, a0, ac, a1], [ac, a0, w, a1], [0, b0, bc, b1], [bc, b0, w, b1]]
    return {"how": "gaps" if found else "quarters", "boxes": {p: [int(v) for v in b] for p, b in zip(PANELS, boxes)}}


def blobs(mask: np.ndarray) -> list[int]:
    """Blob sizes, largest first."""
    labels, n = ndimage.label(mask)
    if n == 0:
        return []
    return sorted((int(s) for s in np.bincount(labels.ravel())[1:]), reverse=True)


def _close_gaps(mask: np.ndarray, gap: int) -> np.ndarray:
    r = max(1, (gap + 1) // 2)
    st = ndimage.generate_binary_structure(2, 1)
    return ndimage.binary_erosion(ndimage.binary_dilation(mask, st, iterations=r), st, iterations=r, border_value=0)


def bbox(mask: np.ndarray) -> list[int]:
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return [0, 0, 0, 0]
    return [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]


def to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0-255, ...x3) to CIE Lab (D65)."""
    c = rgb.astype(np.float64) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def side_iou(right: np.ndarray, left: np.ndarray, size: int = 256) -> float:
    """IoU of the right panel's silhouette against the mirrored left one, each cropped to its box and scaled to
    the same height (keeping its aspect), centred on one canvas."""
    def crop(m: np.ndarray) -> np.ndarray:
        x0, y0, x1, y1 = bbox(m)
        return m[y0:y1, x0:x1]

    a, b = crop(right), np.fliplr(crop(left))
    if a.size == 0 or b.size == 0:
        return 0.0

    def scaled(m: np.ndarray) -> np.ndarray:
        w = max(1, int(round(m.shape[1] * size / m.shape[0])))
        return np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((w, size), Image.NEAREST)) > 127

    ra, rb = scaled(a), scaled(b)
    width = max(ra.shape[1], rb.shape[1])
    ca, cb = np.zeros((size, width), bool), np.zeros((size, width), bool)
    oa, ob = (width - ra.shape[1]) // 2, (width - rb.shape[1]) // 2
    ca[:, oa:oa + ra.shape[1]] = ra
    cb[:, ob:ob + rb.shape[1]] = rb
    union = (ca | cb).sum()
    return float((ca & cb).sum() / union) if union else 0.0


def side_signature(rgb: np.ndarray, mask: np.ndarray, n: int = SIDE_GRID) -> tuple[np.ndarray, np.ndarray]:
    """A panel's subject, cropped to its box and scaled to n x n: (mean Lab per cell, subject share per cell)."""
    x0, y0, x1, y1 = bbox(mask)
    m = mask[y0:y1, x0:x1].astype(np.float32)
    lab = to_lab(rgb[y0:y1, x0:x1]).astype(np.float32)

    def scaled(a: np.ndarray) -> np.ndarray:
        return np.asarray(Image.fromarray(a).resize((n, n), Image.BOX))

    w = scaled(m)
    mean = np.stack([scaled(lab[..., i] * m) for i in range(3)], -1) / np.maximum(w, 1e-6)[..., None]
    return mean, w


def side_distance(a: tuple, b: tuple) -> float:
    """Mean Lab distance where both panels are subject, plus 100 x the mean silhouette difference."""
    (la, wa), (lb, wb) = a, b
    both = (wa > 0.5) & (wb > 0.5)
    colour = float(np.linalg.norm(la - lb, axis=-1)[both].mean()) if both.any() else 100.0
    return colour + 100.0 * float(np.abs(wa - wb).mean())


def side_facing(right_rgb, right_mask, left_rgb, left_mask) -> tuple[float, float]:
    """(distance of the right view to the left as drawn, to the left mirrored). Opposite-facing sides: the second
    is the smaller."""
    if not right_mask.any() or not left_mask.any():
        return 100.0, 100.0
    r = side_signature(right_rgb, right_mask)
    same = side_distance(r, side_signature(left_rgb, left_mask))
    mirrored = side_distance(r, side_signature(left_rgb[:, ::-1], left_mask[:, ::-1]))
    return same, mirrored


def _rows(rgb: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A panel's subject cropped to its box on an ENDS_GRID square: (Lab times subject share, subject share) per cell."""
    x0, y0, x1, y1 = bbox(mask)
    m = mask[y0:y1, x0:x1].astype(np.float32)
    lab = to_lab(rgb[y0:y1, x0:x1]).astype(np.float32)

    def scaled(a: np.ndarray) -> np.ndarray:
        return np.asarray(Image.fromarray(a).resize((ENDS_GRID, ENDS_GRID), Image.BOX))
    return np.stack([scaled(lab[..., i] * m) for i in range(3)], -1), scaled(m)


def points_right(front: tuple, back: tuple, side: tuple) -> dict:
    """Does this side view's front end point to the right edge? Each argument is (rgb, mask).

    The front view shows what is at the front end at each height, the back view what is at the back end. So, height by
    height, the side view's right end less its left end should look like the front less the back when it points right,
    and like the opposite when it points left: a hen's red face against her grey tail, a cart's dark open mouth against
    its plank back. Only differences are compared, so a tint or a shade all four views share drops out. Nothing here
    knows heads or tails. Returns {"agree": -1 to 1, "apart": how different front and back are, "side": how different
    the side view's two ends are}; agree is 0 when there is nothing to compare."""
    none = {"agree": 0.0, "apart": 0.0, "side": 0.0}
    if not all(m.any() for _, m in (front, back, side)):
        return none
    (f, fw), (b, bw), (s, sw) = (_rows(*v) for v in (front, back, side))
    k = int(ENDS_GRID * ENDS_SHARE)

    def mean(g: np.ndarray, w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        n = w.sum(1)
        return g.sum(1) / np.maximum(n, 1e-6)[:, None], n
    (f, fn), (b, bn) = mean(f, fw), mean(b, bw)
    (r, rn), (l, ln) = mean(s[:, -k:], sw[:, -k:]), mean(s[:, :k], sw[:, :k])
    both = (fn > 1) & (bn > 1) & (rn > 0.5) & (ln > 0.5)
    if both.sum() < ENDS_GRID // 4:
        return none
    x, y = (f - b)[both], (r - l)[both]
    size = float(np.sqrt((x * x).sum() * (y * y).sum()))
    return {"agree": round(float((x * y).sum()) / size, 3) if size > 1e-6 else 0.0,
            "apart": round(float(np.linalg.norm(x, axis=1).mean()), 2), "side": round(float(np.linalg.norm(y, axis=1).mean()), 2)}


def which_way(right: dict, left: dict) -> str | None:
    """Two side views known to face one way (points_right of each): 'right', 'left', or None when the front and back
    views do not say clearly. Both must point the same way, and the ends must differ enough to mean something."""
    if min(right["apart"], left["apart"]) < ENDS_APART or min(right["side"], left["side"]) < ENDS_SIDE:
        return None
    if right["agree"] * left["agree"] <= 0 or abs(right["agree"] + left["agree"]) / 2 < ENDS_AGREE:
        return None
    return "right" if right["agree"] > 0 else "left"


def crossed(kept: str, end: dict) -> bool:
    """A side view kept on its own (the other does not match it): do the front and back views clearly say that it faces
    the other panel's way? end: points_right of it."""
    return end["apart"] >= ENDS_APART and end["side"] >= ENDS_SIDE and end["agree"] * (1 if kept == "right" else -1) <= -ENDS_AGREE


def repeated(panels: dict, creature: bool) -> dict[str, str]:
    """Side views that are another view drawn again: {'right': 'back', ...}. panels: {id: (rgb, mask)}. Empty for a thing
    whose front and back look alike themselves (a barrel, a crate): then a side that looks like them says nothing."""
    if not all(m.any() for _, m in panels.values()):
        return {}
    sig = {p: side_signature(*v) for p, v in panels.items()}
    if not creature and side_distance(sig["front"], sig["back"]) < REPEAT:
        return {}

    def width(p: str) -> float:
        x0, y0, x1, y1 = bbox(panels[p][1])
        return (x1 - x0) / max(1, y1 - y0)
    out = {}
    for p in ("right", "left"):
        d, other = min((side_distance(sig[p], sig[o]), o) for o in ("back", "front"))
        if d < REPEAT and 1 / REPEAT_WIDTH <= width(p) / width(other) <= REPEAT_WIDTH:
            out[p] = other
    return out


def _floor(rgb: np.ndarray, key: dict, limit: float = SMOOTH_STEP) -> np.ndarray:
    """Smooth pixels of the ground's tint, no darker than its shadows. A pale subject has some too."""
    px = ndimage.gaussian_filter(rgb.astype(np.float32), (1, 1, 0))
    step = sum(np.hypot(ndimage.sobel(px[..., c], 0), ndimage.sobel(px[..., c], 1)) for c in range(3)) / 8
    k = np.asarray(key["rgb"], np.float32)
    tint = np.abs((px - px.mean(-1, keepdims=True)) - (k - k.mean())).sum(-1) < SMOOTH_HUE
    return (step < limit) & tint & (px.mean(-1) > FEET_SHADE * k.mean())


def body_only(rgb: np.ndarray, mask: np.ndarray, key: dict) -> np.ndarray:
    """The mask without what a studio floor leaves in it: the ground that a drawn shadow closes in under the belly, and
    thin bits of a shadow's or the horizon's edge beside the subject. One side view has them and the other has not, and two
    sides that match were called different."""
    x0, y0, x1, y1 = bbox(mask)
    labels, n = ndimage.label(mask & _floor(rgb, key))
    under = np.zeros(n + 1, bool)
    for i in np.nonzero(np.bincount(labels.ravel(), minlength=n + 1) > UNDER_SHARE * (y1 - y0) * (x1 - x0))[0]:
        under[i] = i > 0 and np.nonzero(labels == i)[0].mean() > (y0 + y1) / 2
    m = ndimage.binary_opening(mask & ~under[labels], np.ones((max(3, (y1 - y0) // 40), 1)))
    labels, _ = ndimage.label(m)
    size = np.bincount(labels.ravel(), minlength=2)
    size[0] = 0
    return labels == size.argmax() if m.any() else mask


def feet(rgb: np.ndarray, mask: np.ndarray, key: dict, limit: float = SMOOTH_STEP) -> dict | None:
    """Where a side view's two pairs of feet stand, as shares of the subject's height: {"rise": how much lower in the
    picture the right-hand pair stands than the left-hand one, "apart": how far apart the pairs are}. None when there are
    not two pairs with ground between them."""
    if not mask.any():
        return None
    x0, y0, x1, y1 = bbox(mask)
    m = mask[y0:y1, x0:x1] & ~_floor(rgb[y0:y1, x0:x1], key, limit)  # without a drawn shadow and the ground it closes in
    h = m.shape[0]
    t = max(3, h // 40)
    m = ndimage.binary_closing(np.pad(m, t), np.ones((3, 3)), iterations=2)[t:-t, t:-t]
    holes, n = ndimage.label(~m)
    size = np.bincount(holes.ravel())
    m |= (size < FEET_HOLE * h * h)[holes]  # a pale leg reads as floor in patches; the ground between the legs is larger
    m = ndimage.binary_opening(m, np.ones((2 * t, max(2, h // 80))))  # what is left of a flat shadow is thin
    labels, n = ndimage.label(m)
    if not n:
        return None
    size = np.bincount(labels.ravel())
    size[0] = 0
    m = labels == size.argmax()
    low = np.where(m.any(0), h - 1 - np.argmax(m[::-1], 0), 0)
    at = np.nonzero(low >= low.max() - FEET_BAND * h)[0]
    gaps = np.diff(at)
    if not len(gaps) or gaps.max() < FEET_APART * h:
        return None
    k = int(gaps.argmax())
    a, b = at[:k + 1], at[k + 1:]
    return {"rise": float(low[b].max() - low[a].max()) / h,
            "apart": float((b.min() + b.max()) - (a.min() + a.max())) / 2 / h}


def side_angle(rgb: np.ndarray, mask: np.ndarray, key: dict, front_right: bool) -> int | None:
    """How many degrees a four-legged creature's side view was drawn away from square-on: above 0 its front end is turned
    to the viewer, below 0 its back end. None when the feet do not say.

    The drawer paints a photograph's floor: what stands further away stands higher in the picture. Square-on, the fore and
    the hind feet are equally far away and stand on one level line; turned, the nearer pair stands lower. How steeply the
    line between the pairs falls against how far apart they are gives the turn, whatever the animal's length. An outline
    cannot say it: a turned long animal and a square-on short one have the same."""
    f = feet(rgb, mask, key) or feet(rgb, mask, key, FEET_STEP)  # a dark shadow strip joined a pig's feet at the first limit
    if f is None:
        return None
    turn = float(np.degrees(np.arctan(f["rise"] / f["apart"] / FEET_SLOPE)))
    return round(turn if front_right else -turn)


def shadow_share(rgb: np.ndarray, key: dict, mask: np.ndarray) -> float:
    """Share of the sheet that is subject but coloured like the ground in shade: the key's own hue at 50 to 85% of
    its brightness. A drawn cast shadow lands in the mask (it is not the ground), so it is looked for inside it."""
    k = np.asarray(key["rgb"], dtype=float)
    px = rgb.astype(float)
    t = np.clip((px @ k) / max(float(k @ k), 1.0), 0.0, 1.0)
    shade = (np.abs(px - t[..., None] * k).sum(-1) <= 24) & (t >= 0.5) & (t < 0.85)
    return float((shade & mask).mean())


def check_sheet(image: Image.Image, creature: bool = False, four_legs: bool = False) -> dict:
    """Split and check one sheet. creature: the words name an animal, whose side never looks like its back. four_legs: it
    stands on four, so its feet say from which angle its sides were drawn: "angles" {'right': degrees or None, 'left': ...}
    (side_angle), empty for anything else.
    Returns {key, split, flaws, view_flaws, notes, checks, views, masks, side_same_way, faces, repeats}: views is a
    list in PANELS order of {id, cell, bbox, fill, area, height}; view_flaws maps each view to its own flaws
    (colour and side are given to the view they point at: the view farthest from the median colour, and for side the
    view that does not face the way its panel should, the left one when that cannot be told). side_same_way: both side
    views show the same subject facing one way; faces: which way that is ('right', 'left'), or None when the front and
    back views do not say; turned: the side view that is kept alone but was drawn facing the other one's way; repeats: side views that are the back or front again."""
    rgb = np.asarray(image.convert("RGB"))
    key = ground_key(image)
    fg = subject_mask(image, key)
    split = split_sheet(fg)
    nominal_h, nominal_w = image.size[1] / 2, image.size[0] / 2
    flaws: list[str] = []
    view_flaws: dict[str, list[str]] = {p: [] for p in PANELS}
    notes: list[str] = ["quarters"] if split["how"] == "quarters" else []
    views, masks, labs, heights = [], {}, {}, {}
    for pid in PANELS:
        x0, y0, x1, y1 = split["boxes"][pid]
        mask = fg[y0:y1, x0:x1]
        masks[pid] = mask
        area = float(mask.mean()) if mask.size else 0.0
        box = bbox(mask)
        hf = (box[3] - box[1]) / nominal_h
        wf = (box[2] - box[0]) / nominal_w
        # Fill is the box's larger side against the nominal cell: generator.md says height, but a wide prop drawn
        # side-on (a cart, a bench) would fail on height alone, and a failing front fails the whole step.
        fill = max(hf, wf)
        heights[pid] = hf
        flaw = None
        if area < AREA_MIN:
            flaw = f"empty:{pid}"
        else:
            sizes = blobs(_close_gaps(mask, max(2, round(PIECE_GAP * nominal_h))))
            if len([s for s in sizes if s >= PIECE_SHARE * sizes[0]]) > 1:
                flaw = f"pieces:{pid}"
            elif fill < FILL_MIN:
                flaw = f"small:{pid}"
        if flaw:
            flaws.append(flaw)
            view_flaws[pid].append(flaw)
        if mask.any():
            labs[pid] = to_lab(rgb[y0:y1, x0:x1][mask]).mean(0)
        views.append({"id": pid, "cell": [x0, y0, x1, y1], "bbox": box, "fill": round(fill, 4),
                      "area": round(area, 4), "height": round(hf, 4)})
    de, des = 0.0, {}
    if len(labs) >= 2:
        med = np.median(np.stack(list(labs.values())), axis=0)
        des = {p: float(np.linalg.norm(v - med)) for p, v in labs.items()}
        de = round(max(des.values()), 2)
    if de > COLOUR_DE:
        flaws.append("colour")
        for p, d in des.items():
            if d > COLOUR_DE:
                view_flaws[p].append("colour")
    iou = round(side_iou(masks["right"], masks["left"]), 4)
    # The second hen sheet drew both side views facing right: mirrored IoU 0.73 passed, the unmirrored one was 0.91.
    same = round(side_iou(masks["right"], np.fliplr(masks["left"])), 4)
    cells = {v["id"]: v["cell"] for v in views}
    if iou < SIDE_IOU:
        clear = {p: body_only(rgb[slice(*cells[p][1::2]), slice(*cells[p][0::2])], masks[p], key) for p in ("right", "left") if masks[p].any()}
        if len(clear) == 2 and (again := round(side_iou(clear["right"], clear["left"]), 4)) > iou:
            iou, same = again, round(side_iou(clear["right"], np.fliplr(clear["left"])), 4)

    def panel(p):
        x0, y0, x1, y1 = cells[p]
        return rgb[y0:y1, x0:x1]
    panels = {p: (panel(p), masks[p]) for p in PANELS}
    face_same, face_mirrored = side_facing(*panels["right"], *panels["left"])
    same_way = same > iou + SIDE_SAME or face_same < SIDE_FACE * face_mirrored
    side_same_way, faces, turned = False, None, None
    repeats = repeated(panels, creature)
    ends = {p: points_right(panels["front"], panels["back"], panels[p]) for p in ("right", "left")}
    if repeats and creature:
        for p in repeats:
            flaws.append(f"repeat:{p}")
            view_flaws[p].append(f"repeat:{p}")
    else:
        if repeats:
            notes.append("repeat")
        if iou < SIDE_IOU or same_way:
            flaws.append("side")
            # both sides drawn, one facing the wrong way, but the same subject: the right one mirrored can stand in
            side_same_way = same_way and max(iou, same) >= SIDE_IOU
            faces = which_way(ends["right"], ends["left"]) if side_same_way else None
            wrong = "right" if faces == "left" or (not side_same_way and set(repeats) == {"right"}) else "left"
            view_flaws[wrong].append("side")
            kept = "left" if wrong == "right" else "right"
            if not side_same_way and view_flaws[wrong] == ["side"] and not view_flaws[kept] and crossed(kept, ends[kept]):
                turned = kept  # the one good side view sits in the other one's place (run.py puts it right)
    angles = {}
    if four_legs:
        for p in ("right", "left"):
            if view_flaws[p] and not (view_flaws[p] == ["side"] and masks[p].any()):
                angles[p] = None  # no side view there to measure
                continue
            head_right = faces != "left" if side_same_way else (p == "right") != (turned == p)
            angles[p] = side_angle(*panels[p], key, head_right)
            # not in view_flaws: a side at an angle is still the best there is of that side, so it is not left out
            if angles[p] is not None and abs(angles[p]) > ANGLE_MAX and not view_flaws[p]:
                flaws.append(f"angle:{p}")
    spread = round(max(heights.values()) - min(heights.values()), 4)
    if spread > HEIGHT_SPREAD:
        notes.append("height")
    if key["tol"] > CLOUDY_TOL:
        notes.append("cloudy")
    shadow = shadow_share(rgb, key, fg)
    if shadow > SHADOW_SHARE:
        notes.append("shadow")
    checks = {"colour_de": de, "side_iou": iou, "side_iou_same_way": same,
              "side_facing": {"as_drawn": round(face_same, 2), "mirrored": round(face_mirrored, 2)}, "side_ends": ends, "height_spread": spread, "shadow_share": round(shadow, 4),
              "areas": {v["id"]: v["area"] for v in views}, "fills": {v["id"]: v["fill"] for v in views}}
    return {"key": key, "split": split, "flaws": flaws, "view_flaws": view_flaws, "notes": notes, "checks": checks,
            "views": views, "masks": masks, "side_same_way": side_same_way, "faces": faces, "turned": turned, "repeats": repeats, "angles": angles}


def score(result: dict) -> tuple:
    """Lower is better: front usable first, then fewer flaws, then no side view that repeats the back and no guess at which
    way the sides face, then a flatter sheet with squarer sides."""
    c = result["checks"]
    guess = bool(result["repeats"]) or (result["side_same_way"] and result["faces"] is None)
    return (bool(result["view_flaws"]["front"]), len(result["flaws"]), guess,
            c["height_spread"] + c["colour_de"] / 100.0 - c["side_iou"]
            + max((45 if a is None else abs(a) for a in result["angles"].values()), default=0) / 45.0)  # unread is no better than turned
