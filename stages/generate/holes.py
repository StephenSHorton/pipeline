"""A generated source with an end missing, or with a big hole into its hollow body (docs/generator.md section 7.6).

The fault: a dog came out with no tail and its whole back end open, and every other check passed. trellis.cpp's dense
meshes are thin double-walled shells, closed in the mesh sense (no open edges), so a hole into the hollow is no hole to
a check of edges. Two measures, on the mesh exactly as it was built, before any turn or move:

  length  trellis.cpp builds in a 1 m box, centred, and nearly always fills it: the longest side of 58 of 63 sources was 0.993 to
          1.004 (one more, a whole hen with loose specks, 0.975). Nothing in it scales a model to the box, though: how big it comes out is what the model learned, and two
          whole ones came out short, a stone golem (0.936) and a street lamp (0.911). So short is not enough. A short one with
          an end gone still stands where the whole one would: one end is at the box's wall and the other stops short of its
          own (a dog with no back end 0.001 past and 0.184 short, a pig with no tail 0.002 past and 0.089 short). A small whole
          one is in the middle (golem 0.033 and 0.031 short, lamp 0.067 and 0.022). Under SHORT, with one end at
          the wall (WALL) or more than UNEVEN between the two, an end is missing. World axes: it is the box that is 1 m, not the model.
  hole    a ball is rolled over the model from outside. Where it touches a piece of skin on both faces it got into the
          hollow, so the hole is wider than the ball. The share of the surface touched so is the measure.

A sword, a sign or a table top is touched on both faces too and has no hole. So skin counts only where both hold:
  thin   the opposite face is less than THIN behind it: the skin trellis.cpp puts round a hollow is 0.0039 m thick
  shut   one side of it is inside something: at least SHUT of the directions from there meet the mesh

Two balls. The large one (radius 0.050) is sure: the good sources stay at 0.011 or less (a cart of open barrels), the two
with a big hole read 0.188 and 0.535, and half that ball still calls no good one bad. The small one (0.028) also finds a
pig's torn cheek (0.765), but is too near a good hen's pocket under the tail (entered at 0.024) to stop a make: a warn.

It only finds a way into a closed hollow body. A part that is open by design, or with no hollow as wide as the ball (the
wall of a cart's barrel, the boards of a gate), is not judged: holes up to 0.30 m wide through one read as nothing, and "ok" says
nothing about it. Also not caught: a hole narrower than about 0.056 m, however long; an end lost without shortening the
longest side (all four legs of an animal), hidden by loose specks, or lost at both ends evenly (a warn under SMALL); anything extra, such as a second snout. The share is of
the whole model, so a broken body beside other parts reads lower. What it gets wrong: a real thin open thing (a bowl, a
lampshade, a house with a doorway) is the same shape as the fault and fails. The limits come from three sources with holes, all
seen before the limits were set, and the skin was only measured at --res 1024.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

SHORT = 0.95  # metres: a longest side under this has lost an end ...
WALL = 0.005  # ... when its other end is this near the box's wall: at most 0.002 off it in the two broken ones, 0.015, 0.022 and
#               0.031 in the three whole ones
UNEVEN = 0.065  # ... or, for one that was built small as well, when one end stops this much further from the wall than the other:
#                 0.091 and 0.185 in the broken ones, 0.045, 0.029 and 0.003 in the whole ones
SMALL = 0.90  # metres: shorter than any whole one seen (0.911): in the middle or not, look at it
BOX = 1.05  # metres: longer than this is not a mesh as trellis.cpp builds it, and none of these sizes mean anything
FAIL_BALL, WARN_BALL = 0.050, 0.028  # radius, metres. A dog with a big hole is lost at 0.060, the pig at 0.031
KNOWN = 0.25  # of the surface must be the thin skin, or nothing was looked at. 1024 sources: 0.51 and up; coarse ones: to 0.087

CELL = 1 / 256  # metres
FRONT, BACK = 0.0105, 0.0165  # where a piece of skin is asked about: this far off its face, this far behind it
SKIN, NEAR, THIN = 0.0044, 0.003, 0.0065  # the opposite face is looked for this deep, this near there, at most so deep
SHUT, RAYS = 0.75, 64
SAMPLES, POINTS = 6000, 500_000


def longest(T: np.ndarray) -> float:
    """The longest side of the box round the triangles (F, 3, 3), along the world's axes."""
    return float(np.ptp(T.reshape(-1, 3), axis=0).max()) if len(T) else 0.0


def stops_short(T: np.ndarray) -> tuple[float, float]:
    """How far the model's two ends stop from the walls of the generator's box (it runs from -0.5 to 0.5 m on every axis), the
    nearer one first, along its longest side, or along another that reaches as near a wall at one end and stops more than UNEVEN further off at the
    other: with a third of a long body gone, another side is the longest. A model is built in the middle of the box, so a whole one stops about as
    far from both; but along a side that comes near no wall even whole ones stand off the middle (two dogs 0.075), and that says nothing."""
    V = T.reshape(-1, 3)
    ends = np.sort(np.stack([V.min(0) + 0.5, 0.5 - V.max(0)]), axis=0)
    long = int(np.argmin(ends.sum(0)))
    apart = np.where(ends[0] <= ends[0, long] + WALL, ends[1] - ends[0], 0)
    i = int(np.argmax(apart)) if apart.max() > UNEVEN else long
    return float(ends[0, i]), float(ends[1, i])


def solid_faces(T: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The triangles that have an area, their unit normals, their (doubled) areas."""
    c = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    a = np.linalg.norm(c, axis=1)
    return T[a > 0], c[a > 0] / a[a > 0, None], a[a > 0]


def directions(n: int = RAYS) -> np.ndarray:
    i = np.arange(n) + 0.5
    y, f = 1 - 2 * i / n, np.pi * (1 + 5 ** 0.5) * i
    r = np.sqrt(1 - y * y)
    return np.stack([r * np.cos(f), y, r * np.sin(f)], 1)


def filled(T: np.ndarray, lo: np.ndarray, shape: np.ndarray, pad: int) -> np.ndarray:
    """The cells the surface passes through: points on every triangle at most half a cell apart."""
    o = np.zeros(shape, bool)
    k = np.ceil(np.linalg.norm(T - np.roll(T, 1, 1), axis=2).max(1) / (CELL / 2)).astype(int).clip(1)
    for m in np.unique(k):
        a, b = (x.ravel() for x in np.meshgrid(np.arange(m + 1), np.arange(m + 1)))
        g = a + b <= m
        a, b = a[g] / m, b[g] / m
        W, t = np.stack([1 - a - b, a, b], 1), T[k == m]
        step = max(1, 2_000_000 // len(W))
        for s in range(0, len(t), step):
            P = np.einsum("kc,tcx->tkx", W, t[s:s + step]).reshape(-1, 3)
            o[tuple(np.floor((P - lo) / CELL).astype(int).T + pad)] = True
    return o


def cloud(T: np.ndarray, a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(points spread evenly over the surface, the face each is on); the same ones every time."""
    rng, C = np.random.default_rng(0), np.cumsum(a)
    j = np.searchsorted(C, (np.arange(POINTS) + rng.random(POINTS)) / POINTS * C[-1]).clip(0, len(a) - 1)
    u, v = np.sqrt(rng.random(POINTS))[:, None], rng.random(POINTS)[:, None]
    return T[j, 0] * (1 - u) + T[j, 1] * u * (1 - v) + T[j, 2] * u * v, j


def thin(p: np.ndarray, pn: np.ndarray, P: np.ndarray, Pn: np.ndarray) -> np.ndarray:
    """Whether each point p (normal pn) has the opposite face of the same thin skin right behind it, among P (Pn)."""
    d, h = cKDTree(P).query(p - pn * SKIN, k=12, distance_upper_bound=NEAR)
    found = np.isfinite(d)
    h[~found] = 0
    deep = np.einsum("sc,skc->sk", pn, p[:, None] - P[h])
    return (found & (np.einsum("sc,skc->sk", pn, Pn[h]) < -0.8) & (deep < THIN)).any(1)


def skin_share(T: np.ndarray) -> float:
    """The share of the surface that is the thin skin open_share knows."""
    T, n, a = solid_faces(T)
    if not len(T):
        return 0.0
    P, j = cloud(T, a)
    i = np.arange(0, POINTS, POINTS // SAMPLES)[:SAMPLES]
    return float(thin(P[i], n[j[i]], P, n[j]).mean())


def open_share(T: np.ndarray, ball: float, ground: float = 0.0) -> float:
    """The share of the surface that is thin skin with a ball of this radius, come from outside, on both its faces, one
    of them inside a hollow. ground (metres): the ball does not go below this height over the model's lowest point, as
    if it stood on the ground there; a building's open bottom then lets nothing in."""
    T, n, a = solid_faces(T)
    if not len(T):
        return 0.0
    V = T.reshape(-1, 3)
    lo, pad = V.min(0), int(np.ceil((ball + BACK) / CELL)) + 3
    shape = (np.ptp(V, axis=0) / CELL).astype(int) + 2 * pad + 2
    solid = filled(T, lo, shape, pad)
    if ground > 0:  # the ground: solid from the bottom of the grid to the band's top
        solid[:, :pad + int(np.ceil(ground / CELL)), :] = True
    lab, _ = ndimage.label(ndimage.distance_transform_edt(~solid) > ball / CELL)  # where the ball's middle fits
    air = ndimage.distance_transform_edt(lab != lab[0, -1, 0]) <= ball / CELL  # all it sweeps, coming from outside (above)

    def cell(q):
        return tuple(np.floor((q - lo) / CELL).astype(int).T + pad)
    p = T.mean(1)
    sides = (p + n * FRONT, p - n * BACK)
    both = np.nonzero(air[cell(sides[0])] & air[cell(sides[1])])[0]
    if not len(both):
        return 0.0
    share, cum = float(a[both].sum() / a.sum()), np.cumsum(a[both])
    i = both[np.searchsorted(cum, (np.arange(SAMPLES) + 0.5) / SAMPLES * cum[-1]).clip(0, len(both) - 1)]
    P, j = cloud(T, a)
    skin = thin(p[i], n[i], P, n[j])
    shut = np.zeros((2, SAMPLES))
    for s, q in enumerate(sides):
        for way in directions():  # each step is one cell
            live, r = np.arange(SAMPLES), (q[i] - lo) / CELL + pad
            while len(live):
                r = r + way
                w = ((r >= 0) & (r < shape)).all(1)
                r, live = r[w], live[w]
                hit = solid[tuple(r.astype(int).T)]
                shut[s, live[hit]] += 1
                r, live = r[~hit], live[~hit]
    return share * float((skin & (shut.max(0) / RAYS >= SHUT)).mean())


def look(T: np.ndarray, limit: float, ground: float = 0.0, worst: str = "FAIL") -> tuple[dict, list[tuple[str, str]]]:
    """(the measures for the report, the check lines) of a generated source's triangles as built. By its kind
    (stages/common/kinds.py): ground, metres over the lowest point the ball does not go below (a building stands on
    the ground, open underneath); worst, the most a hole may be ("warn" for a plant, whose canopy is all gaps)."""
    size = longest(T)
    m = {"longest": round(size, 4), "stops_short": None, "open_share": None, "open_share_big": None}
    off = "setting hole_share, null turns it off"
    if size > BOX:
        return m, [("note", f"length and holes not checked: {size:.2f} m long, and a model as the generator builds it fits in 1 m")]
    near, far = stops_short(T)
    m["stops_short"] = [round(near, 4), round(far, 4)]
    if size >= SHORT:
        rows = [("ok", f"no end missing: {size:.2f} m long, a whole model fills 1 m ({off})")]
    elif near < WALL or far - near > UNEVEN:
        rows = [("FAIL", f"an end is missing: {size:.2f} m long where most models fill 1 m, and it stops {far:.2f} m short of its place at one end "
                         f"and {max(near, 0):.2f} m at the other. Make it again: a new random start often comes out whole ({off})")]
    else:
        rows = [("warn" if size < SMALL else "ok",
                 f"no end cut off that can be seen: {size:.2f} m long where most fill 1 m, but it stops short at both ends ({near:.2f} and {far:.2f} m), "
                 "so it was built small" + (". Smaller than any whole one so far: look all round it before you use it" if size < SMALL else "") + f" ({off})")]
    if limit >= 1:  # a share is never over 1. A number, as a note in the app may not turn a number setting into null
        return m, rows + [("note", "holes not checked (setting hole_share is 1)")]
    small = open_share(T, WARN_BALL, ground)
    m["open_share"] = round(small, 4)
    big = open_share(T, FAIL_BALL, ground) if small > limit else None  # it reaches no further than the small one
    m["open_share_big"] = None if big is None else round(big, 4)
    above = f" above the lowest {ground:.2f} m (open underneath is right for a building)" if ground else ""
    if big is not None and big > limit and worst == "warn":
        rows.append(("warn", f"a big hole into the hollow body{above}: a ball {2 * FAIL_BALL:.2f} m wide gets in and reaches {big:.0%} of the "
                             f"skin from inside (limit {limit:.0%}). A plant's leaves leave gaps like this, so it is only a warn: look all "
                             f"round it before you use it ({off})"))
    elif big is not None and big > limit:
        rows.append(("FAIL", f"a big hole into the hollow body{above}: a ball {2 * FAIL_BALL:.2f} m wide gets in and reaches {big:.0%} of the skin from "
                             f"inside (limit {limit:.0%}). Make it again: a new random start often comes out whole. If it is meant "
                             f"to be open (a bucket, a lampshade, a skirt, a house or a car with openings), it may be right: set hole_share "
                             f"to 1 to let it through"))
    elif small > limit:
        rows.append(("warn", f"a hole into the hollow body{above}: a ball {2 * WARN_BALL:.3f} m wide gets in and reaches {small:.0%} of the skin from "
                             f"inside (limit {limit:.0%}). Look all round it before you use it ({off})"))
    elif (known := skin_share(T)) < KNOWN:
        rows.append(("note", f"holes not checked: its walls are not the thin skin this check knows (only {known:.0%} of them are)"))
    else:
        rows.append(("ok", f"no way into a closed hollow body{above}: a ball {2 * WARN_BALL:.3f} m wide reaches {small:.1%} of the skin from inside "
                           f"(limit {limit:.0%}; {off}). Open parts and thin ones are not judged"))
    return m, rows
