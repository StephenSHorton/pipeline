"""Which way a generated mesh faces, read from outlines alone (docs/generator.md section 7.6).

trellis.cpp does not keep the drawn front at +Z: one hen came out right, the next (same picture, another seed) a quarter
turn off. The drawn views say which way is front, so the mesh's outline is compared with theirs at the four quarter
turns. No model: the outline from azimuth `az` is the mesh flattened onto the plane a camera there sees (trellis.cpp's
formula: az 0 at +Z, az 90 at +X), cut to its box, and a match is the shared area over the joined area (IoU). Two
questions, in order:

  1. Which line does the front lie on, Z or X? Outlines scaled to one height, so proportions count (a side view is
     long, a front view narrow), averaged over every drawn view and the two turns of each line.
  2. Which end is the front? Front and back outlines are mirror twins, so only a side view with two different ends (a
     hen's head and tail) can tell. Here the boxes are stretched onto each other, because a mesh built a quarter turn
     off also comes out with the wrong proportions (the second hen is 1.3 times too long for its height).

Either answer too close to call (a barrel, a crate, a loaf), or no side view: "unclear", and the mesh is left as it is.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

HIGH = 192  # pixels; every outline is scaled to this height, its width by the same factor
TURNS = (0, 90, 180, 270)
MATCH = 0.6  # a best turn under this is no match at all
LEAD = 0.05  # and each answer must win by this much (two hens: 0.45 and 0.43 for the line, 0.17 and 0.10 for the end)
FRONT_AZ = {"+z": 0, "+x": 90, "-z": 180, "-x": 270}


def yaw(deg: int) -> np.ndarray:
    """Turn about +Y by a quarter turn or more: +Z goes to azimuth `deg` (90: +X). Exact integers."""
    c, s = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[deg % 360]
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], float)


def crop(mask: np.ndarray) -> np.ndarray | None:
    ys, xs = np.nonzero(mask)
    return mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1] if len(ys) else None


def drawn_outline(path) -> np.ndarray | None:
    """A cleaned view (RGBA, hard alpha) as an outline HIGH pixels tall."""
    m = crop(np.asarray(Image.open(path).convert("RGBA"))[..., 3] >= 128)
    if m is None:
        return None
    w = max(1, round(m.shape[1] * HIGH / m.shape[0]))
    return np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((w, HIGH), Image.BILINEAR)) >= 128


def mesh_outline(T: np.ndarray, az: int) -> np.ndarray | None:
    """The outline of the triangles (F, 3, 3) from azimuth az, HIGH pixels tall."""
    right = yaw(az) @ np.array([1.0, 0, 0])
    x, y = T @ right, T[..., 1]
    tall = y.max() - y.min()
    if tall <= 0:
        return None
    k = (HIGH - 1) / tall
    px, py = (x - x.min()) * k, (y.max() - y) * k
    w = int(np.ceil(px.max())) + 1
    if w > HIGH * 40:  # a plank lying down: the outline would be a sliver
        return None
    im = Image.new("1", (w, HIGH))
    d = ImageDraw.Draw(im)
    for t in np.dstack([px, py]).reshape(-1, 6).tolist():
        d.polygon(t, fill=1)
    return crop(np.asarray(im))


def overlap(a: np.ndarray, b: np.ndarray) -> float:
    """IoU of two outlines, the middles of their boxes on each other."""
    h, w = max(a.shape[0], b.shape[0]), max(a.shape[1], b.shape[1])

    def on(m):
        out = np.zeros((h, w), bool)
        y, x = h - m.shape[0], (w - m.shape[1]) // 2
        out[y:y + m.shape[0], x:x + m.shape[1]] = m
        return out
    A, B = on(a), on(b)
    return float((A & B).sum() / (A | B).sum())


def boxed(m: np.ndarray) -> np.ndarray:
    """An outline stretched to a square box."""
    return np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((HIGH, HIGH), Image.BILINEAR)) >= 128


def match(T: np.ndarray, views: dict[int, object]) -> dict:
    """views: {azimuth: picture path}. Returns {"turn": degrees or None, "line": {turn: IoU}, "end": {turn: IoU},
    "why": text or None}; turn is how far to turn the mesh (yaw) so that its front looks like the drawn one from +Z."""
    out = {"turn": None, "line": {}, "end": {}, "why": None}
    drawn = {az: m for az, p in views.items() if (m := drawn_outline(p)) is not None}
    sides = [az for az in (90, 270) if az in drawn]
    if 0 not in drawn or not sides:
        return {**out, "why": "it needs a drawn front and a drawn side view"}
    seen = {az: mesh_outline(T, az) for az in TURNS}
    if any(m is None for m in seen.values()):
        return {**out, "why": "the mesh has no usable outline"}
    # after a turn by t, the camera at az sees what the camera at az - t saw before
    line = {t: sum(overlap(m, seen[(az - t) % 360]) for az, m in drawn.items()) / len(drawn) for t in TURNS}
    box = {az: boxed(m) for az, m in seen.items()}
    end = {t: sum(overlap(boxed(drawn[az]), box[(az - t) % 360]) for az in sides) / len(sides) for t in TURNS}
    out["line"], out["end"] = ({str(t): round(v, 4) for t, v in d.items()} for d in (line, end))
    along_z, along_x = (line[0] + line[180]) / 2, (line[90] + line[270]) / 2
    if max(along_z, along_x) < MATCH:
        return {**out, "why": f"the mesh matches the drawn outlines at no turn ({max(along_z, along_x):.2f}, needs {MATCH})"}
    if abs(along_z - along_x) < LEAD:
        return {**out, "why": f"it looks alike from the front and the side ({along_z:.2f} and {along_x:.2f})"}
    a, b = (0, 180) if along_z > along_x else (90, 270)
    if abs(end[a] - end[b]) < LEAD:
        return {**out, "why": f"its two ends look alike from the side ({end[a]:.2f} and {end[b]:.2f})"}
    return {**out, "turn": a if end[a] > end[b] else b}
