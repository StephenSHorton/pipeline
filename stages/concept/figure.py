"""Which way the side views of an upright figure face, and how far each was drawn from square-on (docs/generator.md
section 8, docs/decisions.md D73). No model here.

A person, a robot, a golem: from the side the outline is nearly the same both ways round and the colours of its two ends say
little, so what tells a hen's side views apart does not work. What points forward is the head (a chin, a nose, a hat's brim)
and the feet. So the two side views are compared there, and the feet give the rest:

  same_way  the heads, the bodies and the feet of the two side views laid on each other as drawn, and with one mirrored
  toes      the foot reaches further out in front of the shin than behind it
  turn      square-on, the far foot is hidden behind the near one. Turned, it stands out beside it, by the feet's distance
            in the front view times the sine of the turn, whatever the figure's depth

Every one can come out as "not known" (a robe to the ground, a round foot, a stride), and that is what is then said."""
from __future__ import annotations

import numpy as np
from PIL import Image
from scipy import ndimage

import split as S

BANDS = ((0.0, 0.17), (0.17, 0.80), (0.80, 1.0))  # head, body, feet: shares of the height, from the top
GRID = 40  # cells across a band, each stretched to its own box
SAME, OPPOSITE = 0.30, -0.05  # same_way: over the first they face one way, under the second opposite ways
TOES = 0.02  # of the height: a foot that points less than this says nothing
AGAIN = 0.70  # outlines overlapping more than this are one view twice: true sides on front or back up to 0.57, a front on its back 0.86
SHIN, FOOT = (0.78, 0.88), (0.88, 0.995)  # of the height, from the top
APART = (0.88, 0.99)  # ... where the two feet of the front view are looked for
LEVEL = 0.01  # of the height: the near foot's sole; what ends higher is the far foot, further off on the drawn floor
FAR = 0.87  # the sine of 60 degrees: feet further apart than that are taking a step, or are no feet
HOLE = 0.002  # of the height squared: a gap larger than this is ground between the legs, not a pale patch

LIGHTER = 4  # grey levels over the open floor


def body(rgb: np.ndarray, mask: np.ndarray, key: dict) -> np.ndarray:
    """The figure alone, cropped to its box: no drawn shadow, no ground between the legs. A long shadow beside the feet made two
    opposite side views read as one way."""
    x0, y0, x1, y1 = S.bbox(mask)
    if x1 <= x0:
        return np.zeros((0, 0), bool)
    m = mask[y0:y1, x0:x1].copy()
    lost = ~m.any(1)
    m[lost] = True  # rows drop_lines took for a floor line, across the shoes: the floor goes in the next line
    h = m.shape[0]
    px = rgb[y0:y1, x0:x1]
    floor = S._floor(px, key, S.FEET_STEP)
    open_ = ~mask[y0:y1, x0:x1]
    if open_.any():  # the floor is no lighter here than where it lies open at the same height: a white suit or an apron is no floor
        light = ndimage.gaussian_filter(px.astype(np.float32).mean(-1), 1)
        most = np.full(h, np.percentile(light[open_], 99))
        for y in np.nonzero(open_.sum(1) >= 5)[0]:
            most[y] = np.percentile(light[y][open_[y]], 95)
        floor &= light <= ndimage.median_filter(most, max(3, h // 40))[:, None] + LIGHTER
    labels, n = ndimage.label(floor & m)
    if n:  # nor does it lie on the chest
        rows = ndimage.mean(np.arange(h)[:, None].repeat(m.shape[1], 1), labels, np.arange(1, n + 1))
        m &= ~np.r_[False, rows > h / 2][labels]
    m[lost] &= ~floor[lost]
    t = max(2, h // 80)
    m = ndimage.binary_closing(np.pad(m, t), np.ones((3, 3)), iterations=2)[t:-t, t:-t]
    holes, _ = ndimage.label(~m)
    m |= (np.bincount(holes.ravel()) < HOLE * h * h)[holes]
    m = ndimage.binary_opening(m, np.ones((max(3, h // 25), max(3, h // 80))))  # what is left of a shadow is flat
    labels, n = ndimage.label(m)
    if not n:
        return np.zeros((0, 0), bool)
    size = np.bincount(labels.ravel())
    size[0] = 0
    m = labels == size.argmax()
    x0, y0, x1, y1 = S.bbox(m)
    return m[y0:y1, x0:x1]


def _rows(m: np.ndarray, band: tuple[float, float]) -> np.ndarray:
    return m[int(band[0] * len(m)):max(int(band[0] * len(m)) + 1, int(band[1] * len(m)))]


def same_way(right: np.ndarray, left: np.ndarray) -> float | None:
    """Do the two side views (body of each) face one way? Over the three bands, the outlines' overlap as drawn less with one
    mirrored, summed: above 0 one way, below 0 opposite ways. Each band is stretched to its own box, so a longer arm or a
    shoulder does not move the head."""
    if not right.size or not left.size:
        return None

    def boxed(m: np.ndarray) -> np.ndarray:
        x0, y0, x1, y1 = S.bbox(m)
        return np.asarray(Image.fromarray(m[y0:y1, x0:x1].astype(np.float32)).resize((GRID, GRID), Image.BOX))
    total = 0.0
    for band in BANDS:
        a, b = _rows(right, band), _rows(left, band)
        if not a.any() or not b.any():
            return None
        a, b = boxed(a), boxed(b)
        total += sum(k * float(np.minimum(a, c).sum() / np.maximum(a, c).sum()) for k, c in ((1, b), (-1, b[:, ::-1])))
    return round(total, 3)


def alike(a: np.ndarray, b: np.ndarray) -> bool:
    """Is this side view the other view again, by its outline, either way round?"""
    return a.size > 0 and b.size > 0 and max(S.side_iou(a, b), S.side_iou(a, b[:, ::-1])) >= AGAIN


def toes(m: np.ndarray) -> float:
    """How much further the feet reach out past the shins to the right than to the left, as a share of the height."""
    def edges(band):
        r = _rows(m, band)
        r = r[r.any(1)]
        return r.argmax(1), r.shape[1] - 1 - r[:, ::-1].argmax(1)
    if not m.size:
        return 0.0
    (sl, sr), (fl, fr) = edges(SHIN), edges(FOOT)
    if not len(sl) or not len(fl):
        return 0.0
    # a hand hangs beside the shin on some rows, so not its widest
    return round(float(np.median(fr) - np.percentile(sr, 25) - np.percentile(sl, 75) + np.median(fl)) / len(m), 3)


def crossed(kept: str, toes_of_it: float) -> bool:
    """A side view kept on its own (the other does not match it): do its feet say that it faces the other panel's way?"""
    return toes_of_it * (1 if kept == "right" else -1) <= -TOES


def feet_apart(m: np.ndarray, band: tuple[float, float] = APART) -> float | None:
    """The distance between the middles of the two feet, as a share of the height. None when there are not two."""
    found = []
    if m.size:
        for row in _rows(m, band):
            labels, n = ndimage.label(row)
            size = np.bincount(labels)[1:]
            if n >= 2:
                a, b = np.sort(np.argsort(-size)[:2]) + 1
                if size[[a - 1, b - 1]].min() >= 0.3 * size.max():
                    found.append(abs(np.nonzero(labels == b)[0].mean() - np.nonzero(labels == a)[0].mean()) / len(m))
    return float(np.median(found)) if len(found) >= max(3, 0.02 * len(m)) else None


def turn(m: np.ndarray, apart: float | None, faces_right: bool | None) -> int | None:
    """How many degrees a side view was drawn from square-on, above 0 with the front toward the viewer. apart: feet_apart of the front
    view (of the back view when that has none). None when the feet do not say."""
    if apart is None or not m.size or faces_right is None:
        return None
    two = feet_apart(m)
    low = np.where(m.any(0), len(m) - 1 - np.argmax(m[::-1], 0), 0)
    at = np.nonzero(low >= (1 - S.FEET_BAND) * len(m))[0]
    near = at[low[at] >= low.max() - LEVEL * len(m)]
    left, right = (near.min() - at.min()) / len(m), (at.max() - near.max()) / len(m)
    out = (two if two is not None else max(left, right)) / apart
    if out > FAR:
        return None
    deg = float(np.degrees(np.arcsin(out)))
    return round(deg if (right >= left) == faces_right else -deg)


def look(pictures: dict, masks: dict, key: dict) -> dict:
    """What check_sheet needs of a figure's sheet: {"way": "one", "opposite" or None (could not be told), "faces": "right", "left" or
    None (which way, when it is one way), "placed": for opposite ways, True when each faces its own panel's way, False when each faces the other
    one's, None when the feet do not say, "bodies", "apart", "same_way", "toes", "iou", "iou_same_way" (as split.side_iou, without
    shadows)}."""
    b = {p: body(pictures[p], masks[p], key) for p in pictures}
    # two shins to be seen from the front or from behind, or the hem of a robe is taken for toes (a wizard whose robe trailed behind
    # him "faced" backwards) and its corner for the far foot
    legs = any(feet_apart(b[p], SHIN) for p in ("front", "back"))
    d, t = same_way(b["right"], b["left"]), {p: toes(b[p]) if legs else 0.0 for p in ("right", "left")}
    clear = {p: 0 if abs(v) < TOES else (1 if v > 0 else -1) for p, v in t.items()}
    way = None if d is None else "one" if d > SAME else "opposite" if d < OPPOSITE else None
    both = clear["right"] * clear["left"]
    # the feet alone never decide: one of a white android's, half lost in the pale floor, pointed backwards
    if way == "opposite" and both > 0:
        way = None  # the feet say otherwise
    total = t["right"] + t["left"]
    faces = None if way != "one" or both < 0 or abs(total) < 2 * TOES else "right" if total > 0 else "left"
    apart = t["right"] - t["left"]  # both feet together, as for faces
    placed = None if way != "opposite" or abs(apart) < 2 * TOES else apart > 0
    return {"way": way, "faces": faces, "placed": placed, "bodies": b, "apart": (feet_apart(b["front"]) or feet_apart(b["back"])) if legs else None, "same_way": d, "toes": t,
            "iou": round(S.side_iou(b["right"], b["left"]), 4), "iou_same_way": round(S.side_iou(b["right"], b["left"][:, ::-1]), 4)}
