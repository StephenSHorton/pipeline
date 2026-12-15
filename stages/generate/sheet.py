"""The thin sheet through the middle of a generated model (docs/generator.md section 7.6).

The fault, seen once in a real trellis.cpp output (a hen built from a soft-edged cut-out): an upright double-sided
sheet on the model's middle plane. It runs through the body and sticks out past it, over the back and under the belly.

A large flat face is no sign of it: a block-built chair, table or house has 10 to 35% of its surface in one thin
slab. So a slab over the surface limit is only a place to look, and two things are measured there, looking along the
slab's normal:

  through  the share of the slab's own outline that has body on both sides of it (a chair's back, a sign: little)
  out      how far the slab sticks out past the rest of the model, over the body's outline (a box's face: nothing,
           the rest of the box is behind it)

Only the sheet has both: 0.47 and 0.73 on that hen; the block props have at most one of them (tests). A real part can
look like it too (a saw blade in its table), so where drawn views exist they decide: what sticks out must also lie
outside every drawn outline.

A very large sheet hides from `through`: there is far more of it outside the body than in it. So one that sticks out by
more than the whole body's outline is also the fault when the drawings plainly show the body without it (`left_out`).

Only upright slabs are judged. A level plate through a lantern or a lid wider than its pot measures the same as a level
sheet, no drawn view looks down on it, and the fault has not been seen lying level.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

import facing

SLABS = 200
EDGE = 0.05  # of the extent at each end: a model's own outer faces
NORMAL_DEG = 18.0
GROUP = 10  # slabs; the hen's sheet steps between four planes inside 6% of its width
UPRIGHT = 0.3  # an axis leaning more than this out of the level is not an upright slab's normal
THROUGH = 0.2
OUT = 0.1
DRAWN_DEG = 20.0  # a slab turned further than this from the quarter views cannot be laid over them
FAR = 1.0  # `out` from here on: more sheet outside the body than there is body
BARE = 0.2  # and the body alone must match the drawn views by this much more than the body with the sheet does
CLEAR = 0.5  # of 2: a way round this much worse at matching the body is ruled out (chair and tree: 1.0 and 1.6 worse)
GROW = 0.02  # of the height: the drawn outline is widened by this before anything counts as outside it


def normals(T: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Unit normals and doubled areas of the triangles (F, 3, 3)."""
    cr = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    size = np.linalg.norm(cr, axis=1)
    return cr / np.maximum(size, 1e-30)[:, None], size


def slabs(T: np.ndarray, nrm: np.ndarray, size: np.ndarray, axis: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(slab of each face, whether it lies flat in its slab, share of the surface lying flat in each slab)."""
    along = T @ axis
    lo, hi = along.min(), along.max()
    at = ((along.mean(1) - lo) / max(hi - lo, 1e-30) * SLABS).astype(int).clip(0, SLABS - 1)
    flat = np.abs(nrm @ axis) >= np.cos(np.radians(NORMAL_DEG))
    return at, flat, np.bincount(at[flat], size[flat], SLABS) / max(size.sum(), 1e-30)


def inner(share: np.ndarray) -> np.ndarray:
    """The shares with the outer slabs at both ends set to 0."""
    e = int(round(EDGE * SLABS))
    out = np.zeros_like(share)
    out[e:SLABS - e] = share[e:SLABS - e]
    return out


def upright_axes(principal: np.ndarray) -> list[np.ndarray]:
    """World X and Z, and the principal axes that lie near level and are not one of those two again."""
    out = [np.array([1.0, 0, 0]), np.array([0, 0, 1.0])]
    for a in principal:
        if abs(a[1]) < UPRIGHT and all(abs(a @ b) < np.cos(np.radians(10)) for b in out):
            out.append(a)
    return out


def drawn_masks(views: dict, w: int, h: int) -> list[np.ndarray]:
    """Every drawn outline, and its mirror image, laid over a w x h picture: stretched onto it, and at its own width."""
    out = []
    for p in views.values():
        m = facing.drawn_outline(p)
        if m is None:
            continue
        m = ndimage.binary_fill_holes(m)  # glass or a gap the cut took out is still inside the subject
        for width in (w, max(1, round(m.shape[1] * h / m.shape[0]))):
            r = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((width, h), Image.BILINEAR)) >= 128
            c = np.zeros((h, w), bool)
            a, b = max(0, (w - width) // 2), max(0, (width - w) // 2)
            n = min(w, width)
            c[:, a:a + n] = r[:, b:b + n]
            c = ndimage.binary_dilation(c, iterations=max(1, round(GROW * h)))
            out += [c, c[:, ::-1]]
    return out


def left_out(body: np.ndarray, T: np.ndarray, axis: np.ndarray, views: dict) -> dict | None:
    """Whether the drawings show the body (triangles) without the slab: {"body", "whole"}, the mean match (IoU, either
    way round) of the drawn views that look at the slab's face with the body alone and with everything. None when the
    drawings cannot tell: it takes views from two neighbouring sides.

    Which drawn views those are is not known yet (the mesh may have come out turned), so the body's own two outlines say:
    a post with a board looks bare in the view that sees the board edge-on, and that view must not be the one asked.
    Unless one way round is plainly worse, the way that speaks least for the fault counts."""
    sides = {line: [m for az, p in views.items() if az % 180 == line and (m := facing.drawn_outline(p)) is not None] for line in (0, 90)}
    if not (sides[0] and sides[90] and len(body)):
        return None
    az = 90 if abs(axis[0]) > abs(axis[2]) else 0
    face, edge, whole = facing.mesh_outline(body, az), facing.mesh_outline(body, 90 - az), facing.mesh_outline(T, az)
    if face is None or edge is None or whole is None:
        return None

    def fit(o: np.ndarray, line: int) -> float:
        return float(np.mean([max(facing.overlap(o, m), facing.overlap(o[:, ::-1], m)) for m in sides[line]]))
    ways = [(fit(face, n) + fit(edge, 90 - n), fit(face, n), fit(whole, n)) for n in (0, 90)]
    best = max(w[0] for w in ways)
    _, bare, full = min((w for w in ways if w[0] >= best - CLEAR), key=lambda w: w[1] - w[2])
    return {"body": round(bare, 4), "whole": round(full, 4)}


def look(T: np.ndarray, principal: np.ndarray, limit: float, views: dict | None = None) -> dict | None:
    """The slab most like the fault, or None when no upright slab holds `limit` of the surface:
    {"share", "axis", "through", "out", "undrawn": out, counted outside every drawn outline too, or None,
    "left_out": left_out() of a slab that sticks out by FAR or more, or None}."""
    nrm, size = normals(T)
    found = []
    for axis in upright_axes(principal):
        at, flat, share = slabs(T, nrm, size, axis)
        groups: list[list[int]] = []
        for i in np.nonzero(inner(share) >= limit)[0]:
            if groups and i - groups[-1][-1] <= GROUP:
                groups[-1].append(int(i))
            else:
                groups.append([int(i)])
        if not groups:
            continue
        right = np.cross([0, 1.0, 0], axis)
        right /= np.linalg.norm(right)
        up = np.cross(axis, right)
        x, y = T @ right, T @ up
        k = (facing.HIGH - 1) / max(np.ptp(x), np.ptp(y), 1e-30)
        flat_on = np.dstack([(x - x.min()) * k, (y.max() - y) * k]).reshape(-1, 6)
        w, h = int(np.ptp(x) * k) + 1, int(np.ptp(y) * k) + 1
        masks = drawn_masks(views, w, h) if views and max(abs(axis[0]), abs(axis[2])) >= np.cos(np.radians(DRAWN_DEG)) else []

        def outline(of: np.ndarray) -> np.ndarray:
            im = Image.new("1", (w, h))
            d = ImageDraw.Draw(im)
            for t in flat_on[of].tolist():
                d.polygon(t, fill=1)
            return np.asarray(im)

        for g in groups:
            lo, hi = g[0] - 1, g[-1] + 1
            sheet = outline(flat & (at >= lo) & (at <= hi))
            near, far = outline(at > hi), outline(at < lo)
            body = near | far
            sticks = sheet & ~body
            over = max(int(body.sum()), 1)
            out = round(float(sticks.sum() / over), 4)
            found.append({"share": float(share[g].sum()), "axis": [round(float(v), 4) for v in axis],
                          "through": round(float((sheet & near & far).sum() / max(int(sheet.sum()), 1)), 4),
                          "out": out,
                          "undrawn": round(min(float((sticks & ~m).sum() / over) for m in masks), 4) if masks else None,
                          "left_out": left_out(T[(at > hi) | (at < lo)], T, axis, views) if masks and out >= FAR else None})
    # how much each is like the fault: its weaker sign against that sign's limit, then how far it sticks out
    return max(found, key=lambda f: (min(f["through"] / THROUGH, f["out"] / OUT), f["out"])) if found else None


def verdict(f: dict | None) -> tuple[str, str]:
    """("ok" | "warn" | "FAIL", words). FAIL only when all the signs agree: a source is a long build to throw away."""
    if f is None:
        return "ok", "no upright flat part large enough to be one"
    seen = f"{f['share']:.1%} of the surface lies in one upright slab"
    past = f"and sticks out past the rest of the model by {f['out']:.0%} of its outline"
    if f["through"] >= THROUGH and f["out"] >= OUT:
        if f["undrawn"] is None:
            return "warn", f"{seen}; it runs through the body {past}, and there are no drawn views to check it against"
        if f["undrawn"] >= OUT:
            return "FAIL", f"{seen}; it runs through the body {past}, where none of the drawn views has anything"
        return "ok", f"{seen} and sticks out of the body, as it does in the drawn views"
    if f["undrawn"] is not None and f["undrawn"] >= OUT:
        d = f["left_out"]
        if d and d["body"] >= facing.MATCH and d["body"] >= d["whole"] + BARE:
            return "FAIL", f"{seen} {past}, and the drawn views show the model without it (they match {d['body']:.2f} without, {d['whole']:.2f} with)"
        return "warn", f"{seen} {past}, where none of the drawn views has anything"
    return "ok", f"{seen}, a flat part of the model"
