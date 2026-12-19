"""Which triangles a `where` names (the `select` command): a box, a sphere, a plane's side, a piece, a named selection,
a paint colour, or `and`, `or` and `not` of those. A triangle is in when its middle (the mean of its corners) is.

A paint {colour: [r, g, b], within} takes the triangles whose paint (the mean of 28 points spread over each triangle's
texture: a pixel texture is speckled) is within `within` (the sum of the R, G and B differences, default 90, as
a colour asked for new faces) of the colour; paint_at on a part gives its mean colour to ask for: "the red triangles" is
{"and": [{"paint": {"colour": [156, 56, 64]}}, {"box": ...}]}.

next_to: a selection's name; the triangles with a corner on a spot of that selection's triangles (theirs included).
A cut's two sides are apart (their spots 5e-5 m from each other), so next_to a cut jaw's cap is the jaw's rim along
the cut: {"and": [{"selection": "jaw_skin"}, {"not": {"next_to": "lower_jaw_cap"}}]} is the jaw without that rim.

A plane {point, normal, side} keeps the side the normal points to (`above`, the default) or the other (`below`).
lasso {view, points, size, through}, pick {view, at, size} and linked {from, within} select by what a picture shows
(lasso.py, D50): the triangles drawn inside a polygon on a named view as `look` draws it (only those seen there unless
through), the one triangle under a pixel, and the triangles grown from a where across shared edges while the paint stays
within `within` of theirs.

Pieces are numbered by size, the largest first (0), as the summary counts them. Unknown keys and names are refused
with the valid ones, never ignored. No model, CPU only.
"""
from __future__ import annotations

import numpy as np

from model import Model, Refused

KEYS = ("box", "sphere", "plane", "piece", "selection", "next_to", "paint", "lasso", "pick", "linked", "and", "or", "not")


def _vec(v, what):
    a = np.asarray(v, float)
    if a.shape != (3,) or not np.isfinite(a).all():
        raise Refused(f"{what} must be three numbers [x, y, z] in metres")
    return a


def evaluate(m: Model, w, C: np.ndarray | None = None, planes: dict | None = None) -> np.ndarray:
    """Mask over m.F. C: the triangles' middles (worked out when not given). planes: id(plane dict) -> the plane's
    offset moved by a cut (cut.py moves a plane a hair off any corner lying on it)."""
    if C is None:
        C = m.centroids()
    if not isinstance(w, dict) or len(w) != 1:
        raise Refused("a where is one object with exactly one of: " + ", ".join(KEYS), KEYS)
    (k, v), = w.items()
    if k == "box":
        lo, hi = _vec(v.get("min"), "box.min"), _vec(v.get("max"), "box.max")
        if (hi < lo).any():
            raise Refused("box.max must be at least box.min on every axis")
        return ((C >= lo) & (C <= hi)).all(1)
    if k == "sphere":
        c = _vec(v.get("centre"), "sphere.centre")
        return np.linalg.norm(C - c, axis=1) <= float(v.get("radius", 0))
    if k == "plane":
        n = _vec(v.get("normal"), "plane.normal")
        if np.linalg.norm(n) < 1e-9:
            raise Refused("plane.normal must not be zero")
        n = n / np.linalg.norm(n)
        p = _vec(v.get("point"), "plane.point")
        d = float(n @ p) + (planes or {}).get(id(v), 0.0)
        side = v.get("side", "above")
        if side not in ("above", "below"):
            raise Refused(f"plane.side {side!r} is not one of above, below", ["above", "below"])
        s = C @ n - d
        return s > 0 if side == "above" else s < 0
    if k == "piece":
        t = m.topo()
        if not isinstance(v, int) or not 0 <= v < t["pieces"]:
            raise Refused(f"no piece {v}; the model has {t['pieces']} (0 is the largest)", list(range(t["pieces"])))
        return t["piece_of"] == v
    if k == "selection":
        return m.selection(v).copy()
    if k == "next_to":
        from mesh import weld
        sel = m.selection(v)
        _, _, corner_of = weld(m.P, m.F)
        T = corner_of[m.F]
        on = np.zeros(int(corner_of.max()) + 1, bool)
        on[T[sel].ravel()] = True
        return on[T].any(1)
    if k == "paint":
        if not isinstance(v, dict) or "colour" not in v:
            raise Refused("paint takes {colour: [r, g, b], within}", ["colour", "within"])
        col = np.asarray(v["colour"], float)
        if col.shape != (3,):
            raise Refused("paint.colour must be three numbers [r, g, b], 0 to 255")
        import lasso as LS
        off = np.abs(LS.tri_paint(m) - col).sum(-1)
        return off <= float(v.get("within", 90))
    if k in ("lasso", "pick", "linked"):
        import lasso as LS
        if not isinstance(v, dict):
            raise Refused(f"{k} takes an object")
        if k == "lasso":
            return LS.lasso(m, v)
        if k == "pick":
            return LS.pick(m, v)
        if "from" not in v:
            raise Refused("linked takes {from: <a where>, within}", ["from", "within"])
        return LS.linked(m, evaluate(m, v["from"], C, planes), float(v.get("within", 90)))
    if k in ("and", "or"):
        if not isinstance(v, list) or not v:
            raise Refused(f"{k} takes a list of wheres")
        parts = [evaluate(m, x, C, planes) for x in v]
        return np.logical_and.reduce(parts) if k == "and" else np.logical_or.reduce(parts)
    if k == "not":
        return ~evaluate(m, v, C, planes)
    raise Refused(f"{k!r} is not a where; use one of " + ", ".join(KEYS), KEYS)


def planes_in(w) -> list[dict]:
    """The planes a where keeps a side of at its top (alone, or as a term of a top-level `and`): a cut along such a
    selection's border splits the triangles those planes cross, so that border follows the plane exactly."""
    if not isinstance(w, dict) or len(w) != 1:
        return []
    (k, v), = w.items()
    if k == "plane":
        return [v]
    if k == "and":
        return [x["plane"] for x in v if isinstance(x, dict) and set(x) == {"plane"}]
    return []


def without_planes(w):
    """The where with its top-level planes left out (everything, for a plane alone)."""
    (k, v), = w.items()
    if k == "plane":
        return None
    if k == "and":
        rest = [x for x in v if not (isinstance(x, dict) and set(x) == {"plane"})]
        return {"and": rest} if rest else None
    return w


def drawn_on(w):
    """The first lasso or pick in a where (searched through and, or, not and linked's from), as (key, its object)."""
    if not isinstance(w, dict) or len(w) != 1:
        return None
    (k, v), = w.items()
    if k in ("lasso", "pick") and isinstance(v, dict):
        return k, v
    kids = v if k in ("and", "or") and isinstance(v, list) else [v] if k == "not" else \
        [v.get("from")] if k == "linked" and isinstance(v, dict) else []
    for x in kids:
        r = drawn_on(x)
        if r:
            return r
    return None
