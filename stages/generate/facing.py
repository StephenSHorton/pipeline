"""Which way a generated mesh faces, and whether it kept the drawn proportions (docs/generator.md section 7.6).

trellis.cpp does not keep the drawn front at +Z: one hen came out right, the next (same picture, another seed) a quarter
turn off. The drawn views say which way is front, so the mesh, seen from the four quarter turns (trellis.cpp's formula:
az 0 at +Z, az 90 at +X), is compared with them. No model. Two questions, in order:

  1. Which line does the front lie on, Z or X? Outlines scaled to one height, so proportions count (a side view is
     long, a front view narrow), shared area over joined area (IoU), averaged over every drawn view and the two turns
     of each line. Colours are not asked: too close between the lines on the real hens.
  2. Which end is the front? Two witnesses, because the drawings can be wrong:
       front and back   the colours of the drawn front and back views (the outlines are mirror twins and say nothing).
       side             the drawn side views: their outlines (a head and a tail) and their colours. One witness, not
                        two: both come from the same drawings, and the drawer often turns a side view the wrong way
                        (two of three real hen sheets). When both side views are reversed, outline and colour agree
                        with each other and are both wrong.
     Where the two disagree the front and back decide, and the answer is marked unsure. Where only the side views speak
     (a subject alike front and back) they decide, unsure too. Where only front and back speak (a fridge: its two
     side outlines have no head or tail) that is a sure answer.

Colours are compared as differences: (drawn front - drawn back) against (mesh at one end - mesh at the other), as a
correlation from -1 to 1, in Lab, each outline stretched onto a small square grid. A tint or a brightness that all of one
side's pictures share drops out.

When no turn fits all the views (under MATCH), the front and back are asked alone: a gate's side views came out
three-quarter on. The side views then have no say, and the answer is marked unsure.

Neither witness clear, or the line too close to call: no turn, and the mesh is left as it is.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.append(str(Path(__file__).resolve().parents[1] / "concept"))
from split import to_lab  # noqa: E402

HIGH = 192  # pixels; every outline is scaled to this height, its width by the same factor
TURNS = (0, 90, 180, 270)
MATCH = 0.6  # a best turn under this is no match at all
LEAD = 0.05  # and each outline answer must win by this much (two hens: 0.45 and 0.43 for the line, 0.17 and 0.10 for the end)
GRID = 32  # cells across a view's colours
AGREE = 0.2  # a colour correlation under this says nothing (three real hens: 0.37 to 0.53 at the right end, at most
#              0.18 either way on the wrong line)
APART = 4.0  # mean Lab distance between two ends under which they look alike, in the drawing or on the mesh (hens: 8 to 25)
PROPORTION = 0.2  # a mesh this much longer, wider, shorter or narrower than drawn is warned of (hens: 0.10 right, 0.36 wrong)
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


def seen_colours(T: np.ndarray, C: np.ndarray, az: int) -> Image.Image | None:
    """The mesh painted from azimuth az, HIGH pixels tall: one colour a triangle, far ones first."""
    R = yaw(az)
    x, y = T @ (R @ np.array([1.0, 0, 0])), T[..., 1]
    tall = y.max() - y.min()
    if tall <= 0 or np.ptp(x) > tall * 40:
        return None
    k = (HIGH - 1) / tall
    P = np.dstack([(x - x.min()) * k, (y.max() - y) * k]).reshape(-1, 6).tolist()
    fill = [(int(r), int(g), int(b), 255) for r, g, b in C]
    im = Image.new("RGBA", (int(np.ptp(x) * k) + 1, HIGH))
    d = ImageDraw.Draw(im)
    for i in np.argsort((T @ (R @ np.array([0, 0, 1.0]))).mean(1), kind="stable"):
        d.polygon(P[i], fill=fill[i])
    return im


def colours(im: Image.Image) -> tuple[np.ndarray, np.ndarray] | None:
    """A cut-out picture cropped to its subject and scaled to GRID x GRID: (mean Lab a cell, whether it is subject)."""
    px = np.asarray(im.convert("RGBA"))
    mask = px[..., 3] >= 128
    ys, xs = np.nonzero(mask)
    if not len(ys):
        return None
    cut = np.s_[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    m, lab = mask[cut].astype(np.float32), to_lab(px[cut][..., :3]).astype(np.float32)

    def small(a):
        return np.asarray(Image.fromarray(a).resize((GRID, GRID), Image.BOX))
    w = small(m)
    return np.stack([small(lab[..., i] * m) for i in range(3)], -1) / np.maximum(w, 1e-6)[..., None], w > 0.5


def agreement(drawn: dict, mesh: dict, pair: tuple[int, int], t: int) -> float | None:
    """How well the colours of the drawn views in `pair` (opposite azimuths) fit the mesh turned by t rather than by
    t + 180: 1 all for t, -1 all against, None when either the drawing or the mesh looks alike both ways."""
    az = [a for a in pair if drawn.get(a) is not None]
    if not az or any(m is None for m in mesh.values()):
        return None
    at = [(drawn[a], mesh[(a - t) % 360], mesh[(a - t + 180) % 360]) for a in az]
    both = np.logical_and.reduce([m for views in at for _, m in views])
    if both.sum() < GRID:  # cells: next to nothing to compare
        return None
    y = (at[0][1][0] - at[0][2][0])[both]
    if len(at) == 2:
        x = (at[0][0][0] - at[1][0][0])[both]
    else:  # one view: what it has beside its own mean colour
        x = at[0][0][0][both]
        x = x - x.mean(0)
    if min(np.linalg.norm(x, axis=1).mean(), np.linalg.norm(y, axis=1).mean()) < APART:
        return None
    return float((x * y).sum() / np.sqrt((x * x).sum() * (y * y).sum()))


def proportions(drawn: dict, seen: dict, turn: int) -> dict:
    """Width (front and back views) and length (side views) over height, as drawn and on the mesh turned by `turn`."""
    out = {}
    for name, pair in (("width", (0, 180)), ("length", (90, 270))):
        d = [drawn[a].shape[1] / drawn[a].shape[0] for a in pair if a in drawn]
        if d:
            m = seen[(pair[0] - turn) % 360]
            out[name] = {"drawn": round(float(np.mean(d)), 3), "mesh": round(m.shape[1] / m.shape[0], 3)}
    return out


def off(p: dict) -> list[str]:
    """Which of the proportions miss the drawing by more than PROPORTION, either way."""
    return [k for k, v in p.items() if not 1 / (1 + PROPORTION) <= v["mesh"] / v["drawn"] <= 1 + PROPORTION]


def match(T: np.ndarray, views: dict[int, object], paint: tuple[np.ndarray, np.ndarray] | None = None) -> dict:
    """views: {azimuth: picture path}; paint: (triangles, their colours) of the painted mesh. Returns
    {"turn": how far to turn the mesh (yaw) so that its front looks like the drawn one from +Z, or None to leave it,
     "why": what is unsure about that, or None when the witnesses are clear and agree,
     "line": {turn: IoU}, "end": {turn: IoU}, "colour": {"front_back", "side"} for the turn named "at",
     "proportions": {...} or None}."""
    out = {"turn": None, "line": {}, "end": {}, "colour": None, "proportions": None, "why": None}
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
    askew = False
    if max(along_z, along_x) < MATCH:
        # a thin thing's side is often drawn three-quarter on, and then fits no side of the mesh: ask the front and back alone
        ends = [az for az in (0, 180) if az in drawn]
        front = {t: sum(overlap(drawn[az], seen[(az - t) % 360]) for az in ends) / len(ends) for t in TURNS}
        z, x = (front[0] + front[180]) / 2, (front[90] + front[270]) / 2
        if max(z, x) >= MATCH and abs(z - x) >= LEAD:
            askew, along_z, along_x = True, z, x
            out["line"] = {str(t): round(v, 4) for t, v in front.items()}
    if max(along_z, along_x) < MATCH:
        return {**out, "why": f"the mesh matches the drawn outlines at no turn ({max(along_z, along_x):.2f}, needs {MATCH})"}
    if abs(along_z - along_x) < LEAD:
        return {**out, "why": f"it looks alike from the front and the side ({along_z:.2f} and {along_x:.2f})"}
    a = 0 if along_z > along_x else 90
    out["proportions"] = proportions(drawn, seen, a)  # the same at both ends of the line

    front_back = side = None
    if paint is not None:
        dc = {az: colours(Image.open(views[az])) for az in drawn}
        mc = {az: None if (im := seen_colours(*paint, az)) is None else colours(im) for az in TURNS}
        front_back, side = agreement(dc, mc, (0, 180), a), agreement(dc, mc, (90, 270), a)
    out["colour"] = {"at": a, **{k: None if v is None else round(v, 3) for k, v in (("front_back", front_back), ("side", side))}}

    def vote(v: float | None, least: float) -> int:
        return 0 if v is None or abs(v) < least else (1 if v > 0 else -1)
    by_front = vote(front_back, AGREE)
    if askew and not by_front:  # front and back outlines are mirror twins: one that is lopsided (a brace, a hinge) tells the end
        by_front = vote(front[a] - front[a + 180], LEAD)
    by_outline, by_colour = vote(end[a] - end[a + 180], LEAD), vote(side, AGREE)
    quarrel = by_outline * by_colour < 0
    by_side = 0 if quarrel or askew else by_outline or by_colour
    out["turn"] = None if not (by_front or by_side) else a if (by_front or by_side) > 0 else a + 180
    if askew:
        why = "the drawn side views fit no side of the mesh (drawn at an angle?); " + (
            "went by the front and back views" if by_front else "its front and back look alike or match the drawn ones poorly")
        # which line the front lies on is known even when the end is not: better a gate seen from the back than edge-on
        out["turn"] = a if out["turn"] is None else out["turn"]
    elif by_front and by_side and by_front != by_side:
        why = "the drawn side views say the opposite end is the front; went by the front and back views"
    elif not by_front and by_side:
        why = "its front and back " + ("have no colours to tell them apart" if paint is None else "look alike or match the drawn ones poorly") \
            + "; went by the side views alone, which are often drawn facing the wrong way"
    elif quarrel:
        why = "the side views' outlines and colours disagree" + ("; went by the front and back views" if by_front else "")
    elif not by_front:
        why = f"its two ends look alike, from the side ({end[a]:.2f} and {end[a + 180]:.2f}) and from the front and back"
    else:
        why = None
    return {**out, "why": why}
