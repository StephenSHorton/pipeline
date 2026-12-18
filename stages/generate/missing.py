"""A part that is in the drawings but not in the model (docs/generator.md section 7.6).

The fault: a pickup truck came out of trellis.cpp with both rear wheels gone, and every other check passed it. A wheel,
a leg or a tail lost this way leaves the model's outline, seen from the side, without it where both drawn side views
have it.

The model is seen from the four quarter turns as an outline (no colours), each drawn cut-out laid over the outline it was
drawn from: scaled and stretched a little and moved until the two overlap best (shared area over joined area), its
lowest point kept on the model's (both stand on the ground). A drawing a little longer, wider or off-centre is no fault.

Then, from each of the four sides of the picture (bottom, top, right, left), how far the drawing reaches and how
far the model reaches, line by line. Where the drawing reaches further, by more than EDGE of the height, the model lacks
something there. Legs are the trap: a model's legs are rarely where the drawing has them (another stride, or the near and
far legs on one line from the side), and the model is not short of a leg. So the model's reach on each line is the
furthest it reaches on any line within SLIDE of the height either way: a leg moved along the body still reaches the
ground near where the drawing's does; a lost wheel leaves nothing near. The largest stretch of lines where the drawing
reaches further, as area, over the drawing's area, is the measure for that view and side.

A drawing can be wrong by itself, so a view counts only with its opposite (front with back, left with right), seen
mirrored: the measure is the smaller of the two, on the same side of the subject, and at the bottom or the top, at about
the same place along it (within SLIDE). At the ends (left and right) the place along is not asked: the two side drawings often
put a tail at another height. A view that fits the model under FIT (a thin thing's side drawn at an angle) has no say. A model much longer or shorter
than drawn (facing.py's proportions) is laid as well as it goes, and what the drawings have past it can read as missing.

Two measures, by where the part is. Underneath (the bottom of the picture: wheels, legs, feet), which source.py FAILs:
measured 2026-12-17 on labelled sources (docs/generator.md 7.6), the truck without its rear wheels 0.0137, every good one
0.0007 or less. On top and at the ends and sides, which source.py only warns of: a dog with no back end 0.0228, but a hen
whose tail plume stands lower than drawn 0.0373 and a good dog 0.0042, so it cannot tell a lost part there from one built
otherwise. What it does not see: a part lost behind another one in every view (one rear wheel of two:
the other still fills the outline), a part much thinner than the outline's pixels (a pig's curly tail: under 0.001),
a part moved by more than SLIDE, anything inside the outline (a hole), and anything extra.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.signal import fftconvolve

import facing

HIGH = 160  # pixels: the model's outline is this tall
PAD = 0.3  # of HIGH: room round it for a drawing that sticks out
SCALES = np.linspace(0.94, 1.06, 7)  # the drawing's height against the model's
STRETCH = np.linspace(0.85, 1.15, 11)  # its width against its height, beyond that
BULK = 0.12  # of HIGH: parts thinner than this do not steer where a drawing is laid
SLIP = 0.02  # of HIGH: how far the drawing's lowest point may sit off the model's
EDGE = 0.025  # of HIGH: a drawing that reaches further by this much or less is as far
SLIDE = 0.3  # of HIGH: a part this far along from where it was drawn is moved, not missing
FIT = 0.6  # a view whose drawing overlaps the model less than this (shared over joined) has no say
LIMIT = 0.009  # the default limit for the measure (setting missing_share)
SIDES = ("bottom", "top", "right", "left")  # of the picture
MIRROR = {"bottom": "bottom", "top": "top", "right": "left", "left": "right"}


def outline(T: np.ndarray, az: int) -> np.ndarray | None:
    """The model's triangles (F, 3, 3) seen from azimuth az: an outline HIGH tall with PAD round it."""
    right = facing.yaw(az) @ np.array([1.0, 0, 0])
    x, y = T @ right, T[..., 1]
    tall = float(y.max() - y.min())
    if tall <= 0 or np.ptp(x) > tall * 40:
        return None
    k = (HIGH - 1) / tall
    pad = int(HIGH * PAD)
    px, py = (x - x.min()) * k + pad, (y.max() - y) * k + pad
    im = Image.new("1", (int(np.ceil(px.max())) + pad + 1, HIGH + 2 * pad))
    d = ImageDraw.Draw(im)
    for t in np.dstack([px, py]).reshape(-1, 6).tolist():
        d.polygon(t, fill=1)
    return np.asarray(im)


def drawn(path) -> np.ndarray | None:
    """A cleaned cut-out's outline, cropped to it."""
    return facing.crop(np.asarray(Image.open(path).convert("RGBA"))[..., 3] >= 128)


def resized(m: np.ndarray, h: int, w: int) -> np.ndarray:
    return np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((max(1, w), max(1, h)), Image.BILINEAR)) >= 128


def bulk(m: np.ndarray) -> np.ndarray:
    """The outline without its thin parts (legs, a tail, a pole): what is left of it after a disc BULK wide rolled
    inside it."""
    r = max(1, int(round(BULK * HIGH / 2)))
    y, x = np.mgrid[-r:r + 1, -r:r + 1]
    return ndimage.binary_opening(m, structure=x * x + y * y <= r * r)


def lay(D: np.ndarray, M: np.ndarray) -> tuple[np.ndarray, float]:
    """The drawing D laid over the model's outline M where their bulks overlap best (so legs drawn in another stride do
    not pull it), its lowest row within SLIP of the model's: (the drawing on M's canvas, shared area over joined area of
    the whole outlines)."""
    ys = np.nonzero(M.any(1))[0]
    top, low = int(ys.min()), int(ys.max())
    B = bulk(M)
    if B.sum() < 0.3 * M.sum():  # a thin thing (a lamp post, a gate): all of it is the bulk
        B = M
    m = B.astype(np.float32)
    slip = max(1, int(round(SLIP * HIGH)))
    best = (-1.0, None, 0, 0)
    for s in SCALES:
        h = int(round((low - top + 1) * s))
        for r in STRETCH:
            w = int(round(D.shape[1] * h / D.shape[0] * r))
            if h >= M.shape[0] or w >= M.shape[1] + h:
                continue
            d = resized(D, h, w)
            b = bulk(d) if B is not M else d
            if not b.any():
                b = d
            c = fftconvolve(m, b[::-1, ::-1].astype(np.float32), mode="full")  # the overlap at every shift
            band = c[low - slip:low + slip + 1]  # row i of c: the drawing's lowest row at i
            i, j = np.unravel_index(int(band.argmax()), band.shape)
            inter = float(band[i, j])
            iou = inter / (float(m.sum()) + float(b.sum()) - inter)
            if iou > best[0]:
                best = (iou, d, low - slip + i - h + 1, j - w + 1)
    _, d, y0, x0 = best
    out = np.zeros_like(M)
    h, w = d.shape
    ya, xa, yb, xb = max(0, y0), max(0, x0), min(M.shape[0], y0 + h), min(M.shape[1], x0 + w)
    out[ya:yb, xa:xb] = d[ya - y0:yb - y0, xa - x0:xb - x0]
    return out, float((out & M).sum() / max(1, (out | M).sum()))


def turned(m: np.ndarray, side: str) -> np.ndarray:
    """The picture turned so that `side` is down: rows are then the reach, columns the lines."""
    return {"bottom": m, "top": m[::-1], "right": m.T, "left": m.T[::-1]}[side]


def reach(a: np.ndarray) -> np.ndarray:
    """For each column, the lowest row with something in it; -1 where there is nothing."""
    return np.where(a.any(0), a.shape[0] - 1 - np.argmax(a[::-1], 0), -1)


def gap(L: np.ndarray, M: np.ndarray, side: str) -> tuple[float, float]:
    """(pixels of the largest stretch of lines where the drawing L reaches further toward `side` than the model M
    reaches on any line within SLIDE; the middle of that stretch, as a share along the drawing's lines)."""
    a, b = turned(L, side), turned(M, side)
    dl, ml = reach(a), reach(b)
    r = int(round(SLIDE * HIGH))
    near = ndimage.maximum_filter1d(ml, 2 * r + 1, mode="constant", cval=-1)
    # no model near: the drawing is missing from its own far edge on that line
    far = a.shape[0] - 1 - reach(a[::-1])
    near = np.where(near < 0, far - 1, near)
    g = np.where(dl >= 0, np.clip(dl - near - EDGE * HIGH, 0, None), 0.0)
    cols = np.nonzero(dl >= 0)[0]
    if not len(cols):
        return 0.0, 0.5
    best, at, run, start = 0.0, 0.5, 0.0, 0
    for i, v in enumerate(g):
        if v <= 0:
            run = 0.0
            continue
        if run == 0.0:
            start = i
        run += float(v)
        if run > best:
            best, at = run, ((start + i) / 2 - cols.min()) / max(1, np.ptp(cols))
    return best, float(at)


def where(az: int, side: str, at: float) -> str:
    """Plain words for a place on the subject, from the drawn view az, the side of the picture and the share along it
    (0: the picture's left, or its top)."""
    if side in ("right", "left"):  # these lines run down the picture: at says how high
        height = "high up" if at < 0.4 else "low down" if at > 0.6 else "halfway up"
        if az in (90, 270):  # az 90: the drawn front on the picture's left; az 270: on its right
            return f"at the {'back' if (side == 'right') == (az == 90) else 'front'}, {height}"
        # az 0: the subject's own left on the picture's right; az 180: on its left
        return f"on its {'left' if (side == 'right') == (az == 0) else 'right'}, {height}"
    level = "underneath" if side == "bottom" else "on top"
    if abs(at - 0.5) <= 0.15:
        return f"{level}, in the middle"
    if az in (90, 270):
        return f"{level}, at the " + ("front" if (at < 0.5) == (az == 90) else "back")
    return f"{level}, on its " + ("left" if (at > 0.5) == (az == 0) else "right")


def look(T: np.ndarray, views: dict[int, object]) -> dict:
    """views: {drawn azimuth: cleaned cut-out}. Returns {"share": the measure underneath (wheels, legs, feet; 0.0 when
    nothing is missing, None when not checked), "where", "view", "other": the measure on top and at the ends and sides,
    "other_where", "other_view", "turn", "fit": {az: overlap}, "why": why it was not checked}."""
    out = {"share": None, "where": None, "view": None, "other": None, "other_where": None, "other_view": None, "turn": None,
           "fit": {}, "why": None}
    D = {az: m for az, p in views.items() if (m := drawn(p)) is not None}
    if not any(az in D and az + 180 in D for az in (0, 90)):
        return {**out, "why": "it needs two opposite drawn views"}
    seen = {az: outline(T, az) for az in facing.TURNS}
    if any(v is None for v in seen.values()):
        return {**out, "why": "the model has no usable outline"}
    best = None
    for t in facing.TURNS:  # one quarter turn for every view: the one they fit best together
        laid = {az: (*lay(D[az], seen[(az - t) % 360]), seen[(az - t) % 360]) for az in D}
        fit = float(np.mean([v[1] for v in laid.values()]))
        if best is None or fit > best[0]:
            best = (fit, t, laid)
    _, t, laid = best
    out["turn"], out["fit"] = t, {str(az): round(v[1], 3) for az, v in laid.items()}
    pairs = [(a, a + 180) for a in (0, 90) if a in laid and a + 180 in laid and min(laid[a][1], laid[a + 180][1]) >= FIT]
    if not pairs:
        return {**out, "why": f"no two opposite drawn views fit the model well enough (overlap under {FIT})"}
    found = {"underneath": (0.0, None, None), "elsewhere": (0.0, None, None)}
    for a, b in pairs:
        for side in SIDES:
            ga, at_a = gap(laid[a][0], laid[a][2], side)
            gb, at_b = gap(laid[b][0], laid[b][2], MIRROR[side])
            if not ga or not gb:
                continue
            if side in ("bottom", "top"):
                cols = np.nonzero(laid[a][0].any(0))[0]
                if abs(at_a - (1 - at_b)) * max(1, np.ptp(cols)) > SLIDE * HIGH:
                    continue  # not the same place on the subject
            v = min(ga / float(laid[a][0].sum()), gb / float(laid[b][0].sum()))
            k = "underneath" if side == "bottom" else "elsewhere"
            if v > found[k][0]:
                found[k] = (v, where(a, side, at_a), a)
    (share, out["where"], out["view"]), other = found["underneath"], found["elsewhere"]
    out["share"] = round(share, 4)
    out.update(other=round(other[0], 4), other_where=other[1], other_view=other[2])
    return out
