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
not mirror images, or they face the same way).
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


def shadow_share(rgb: np.ndarray, key: dict, mask: np.ndarray) -> float:
    """Share of the sheet that is subject but coloured like the ground in shade: the key's own hue at 50 to 85% of
    its brightness. A drawn cast shadow lands in the mask (it is not the ground), so it is looked for inside it."""
    k = np.asarray(key["rgb"], dtype=float)
    px = rgb.astype(float)
    t = np.clip((px @ k) / max(float(k @ k), 1.0), 0.0, 1.0)
    shade = (np.abs(px - t[..., None] * k).sum(-1) <= 24) & (t >= 0.5) & (t < 0.85)
    return float((shade & mask).mean())


def check_sheet(image: Image.Image) -> dict:
    """Split and check one sheet. Returns {key, split, flaws, view_flaws, notes, checks, views, masks}: views is a
    list in PANELS order of {id, cell, bbox, fill, area, height}; view_flaws maps each view to its own flaws
    (colour and side are given to the view they point at: the view farthest from the median colour, and the left
    view for side)."""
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

    def panel(p):
        x0, y0, x1, y1 = cells[p]
        return rgb[y0:y1, x0:x1]
    face_same, face_mirrored = side_facing(panel("right"), masks["right"], panel("left"), masks["left"])
    same_way = same > iou + SIDE_SAME or face_same < SIDE_FACE * face_mirrored
    side_same_way = False
    if iou < SIDE_IOU or same_way:
        flaws.append("side")
        view_flaws["left"].append("side")
        # both sides drawn, one facing the wrong way, but the same subject: the right view mirrored can stand in
        side_same_way = same_way and max(iou, same) >= SIDE_IOU
    spread = round(max(heights.values()) - min(heights.values()), 4)
    if spread > HEIGHT_SPREAD:
        notes.append("height")
    if key["tol"] > CLOUDY_TOL:
        notes.append("cloudy")
    shadow = shadow_share(rgb, key, fg)
    if shadow > SHADOW_SHARE:
        notes.append("shadow")
    checks = {"colour_de": de, "side_iou": iou, "side_iou_same_way": same,
              "side_facing": {"as_drawn": round(face_same, 2), "mirrored": round(face_mirrored, 2)}, "height_spread": spread, "shadow_share": round(shadow, 4),
              "areas": {v["id"]: v["area"] for v in views}, "fills": {v["id"]: v["fill"] for v in views}}
    return {"key": key, "split": split, "flaws": flaws, "view_flaws": view_flaws, "notes": notes, "checks": checks,
            "views": views, "masks": masks, "side_same_way": side_same_way}


def score(result: dict) -> tuple:
    """Lower is better: front usable first, then fewer flaws, then a flatter sheet."""
    c = result["checks"]
    return (bool(result["view_flaws"]["front"]), len(result["flaws"]),
            c["height_spread"] + c["colour_de"] / 100.0 - c["side_iou"])
