"""The picture an agent gets of what the person sees (docs/decisions.md D79): before and now side by side from one camera at one moment,
with the heat, the painted marks and their numbers, drawn by raster.py under the viewer's rules (explain_rules.py).
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFont

import raster as R
from explain_marks import _open, direction, whole
from explain_play import NotMeasured, Play, in_words
from explain_rules import BAYER, COLOURS, change_strength, cover, paint_at, read_heat, row_of, strength
from glb import GLBError

DOT = 2                 # pixels of the picture to one of the dither's: a finer one is lost when the picture is made smaller
FOV = 35                # the viewer's camera (camera.ts), degrees
GLOW, SHAPE, GROUND = 0.3, 0.18, 0.4  # as patch.ts: what paint, and the grey skin, keep of their colour in no light; what is left of the skin between a mark's dots
COLOUR = {k: [np.array(ImageColor.getrgb(c)) / 255 for c in (v if isinstance(v, list) else [v])] for k, v in COLOURS.items()}


def draw(job: dict) -> dict:
    """Writes job["out"]; what the answer holds."""
    it, clip, at = job["item"], job.get("clip"), float(job.get("at") or 0)
    size = int(np.clip(job.get("size") or 512, 128, 1024))
    sides = [s for s in ("before", "now") if s in (job.get("sides") or ["before", "now"]) and it.get(s)]
    if not sides:
        raise NotMeasured("There is no such side to look at")
    play, broken = {}, {}
    for s in sides:
        try:
            play[s] = Play(it[s])
        except (NotMeasured, GLBError, OSError, KeyError, IndexError, TypeError, ValueError) as e:
            broken[s] = in_words(e)
    if not play:
        raise NotMeasured(next(iter(broken.values())))
    if clip and not any(clip in p.clips for p in play.values()):
        raise NotMeasured(f"There is no clip {clip}")
    X = {s: p.places(clip, [at * (p.seconds(clip) or 0.0)])[0] for s, p in play.items()}
    marks = [m for m in job.get("marks") or [] if m.get("spots") and not m.get("done") and m.get("clip") in (None, clip)]
    first = next((m for m in job.get("marks") or [] if m.get("spots")), None)
    cam, view = _camera(job.get("view"), it.get("front"), play, X, first)
    head = max(20, size // 18)
    im = Image.new("RGB", (size * len(sides) + 2 * (len(sides) - 1), size + head), (18, 18, 20))
    heat = job.get("heat")
    for i, s in enumerate(sides):
        left, said = i * (size + 2), s.capitalize()
        if s in play:
            tile, note = _tile(play[s], X[s], cam, size, s, heat, at, marks, opened=first if view["zoom"] > 1 else None)
            im.paste(tile, (left, head))
            said += note
        else:
            ImageDraw.Draw(im).multiline_text((left + 12, head + 12), "\n".join(_lines(broken[s], size // 9)), fill=(200, 200, 200), font=_font(size))
        ImageDraw.Draw(im).text((left + 8, head / 2), said, fill=(235, 235, 235), font=_font(size), anchor="lm")
    out = Path(job["out"])
    new = out.with_name(out.name + ".new")
    im.save(new, "PNG")
    os.replace(new, out)
    return {"width": im.width, "height": im.height, "clip": clip, "at": at if clip else None, "view": view}


def _font(size):
    return ImageFont.load_default(max(11, size // 36))


def _lines(words: str, width: int) -> list[str]:
    out = [""]
    for w in words.split():
        out = out + [w] if len(out[-1]) + len(w) > width else out[:-1] + [f"{out[-1]} {w}".strip()]
    return out


def _camera(view, front, play, X, mark):
    """The one camera, and it as {az, el, zoom}. Zoom 1 shows both models whole."""
    if isinstance(view, str):
        if view not in R.VIEWS:
            raise NotMeasured(f"There is no view {view}; there is {', '.join(R.VIEWS)}")
        d = R.turn_to(front) @ np.asarray(R.VIEWS[view][0], float)
        view = {"az": float(np.degrees(np.arctan2(d[0], d[2]))) if abs(d[0]) + abs(d[2]) > 1e-9 else {"-z": 180.0, "+x": 90.0, "-x": -90.0}.get(front, 0.0),
                "el": float(np.degrees(np.arcsin(d[1] / np.linalg.norm(d)))), "zoom": 1.0}
    view = {"az": 30.0, "el": 15.0, "zoom": 1.0} | {k: float(v) for k, v in (view or {}).items() if v is not None and k != "target"} | {k: v for k, v in (view or {}).items() if k == "target" and v}
    view["zoom"] = float(np.clip(view["zoom"], 0.25, 20))
    d = direction(view["az"], view["el"])
    a = np.radians(view["az"])
    up = np.cross(d, [np.cos(a), 0, -np.sin(a)])
    P = np.concatenate([X[s][p.F.ravel()] for s, p in play.items()])
    lo, hi = P.min(0), P.max(0)
    cam = R.Camera(d, up, (lo + hi) / 2, 1.0)
    cam.r, cam.u = np.array([np.cos(a), 0, -np.sin(a)]), up      # also from right above, where Camera picks its own way up
    # as the viewer frames it: whole from any side, so turning never changes its size
    cam.half = whole(P) * 1.08 / 2 / view["zoom"]
    if view.get("target"):              # what the person looked at: an offset in shares of how far off the whole is seen from
        cam.c = cam.c + np.asarray(view["target"], float) * whole(P) * 1.08 / 2 / np.tan(np.radians(FOV / 2))
    elif mark and view["zoom"] > 1:
        s = "before" if mark.get("side") == "before" and "before" in play else "now" if "now" in play else next(iter(play))
        cam.c = np.mean([_posed(play[s], X[s], np.asarray(q["at"], float))[0] for q in mark["spots"]], 0)
    return cam, view


def _posed(p: Play, X, at) -> tuple[np.ndarray, np.ndarray]:
    """Where the skin nearest a place at rest is now, and the way it faces."""
    from muscle_contact import closest

    q, share = closest(np.repeat(at[None], len(p.F), 0), p.V[p.F])
    t = int(np.argmin(np.linalg.norm(q - at, axis=1)))
    T = X[p.F[t]]
    n = np.cross(T[1] - T[0], T[2] - T[0])
    return share[t] @ T, n / max(np.linalg.norm(n), 1e-30)


def _tile(p: Play, X, cam, size, side, heat, at, marks, opened):
    tid, bary = R.rasterise(X, p.F, cam, size)
    hit = tid >= 0
    t, b = tid[hit], bary[hit]
    lit = R.shade(X, p.F, cam)[t][:, None]
    yy, xx = np.nonzero(hit)
    yy, xx = yy // DOT, xx // DOT
    grain = BAYER[yy & 3, xx & 3]
    note, plane, kind, diff = "", None, None, False
    if heat:
        kind = heat["kind"]
        diff = bool(heat.get("compare"))          # better or worse: one plane, of both sides, in the now's file
        if heat.get("now" if diff else side):
            T, M, planes = read_heat(Path(heat["now" if diff else side]).read_bytes(), diff)
            if T == p.triangles and kind in planes:
                plane = planes[kind][row_of(at, M, bool(heat.get("worst")))]
        said = " better (blue) or worse (red)" if diff else ""
        note = f", {kind}{said}{' (worst in the clip)' if heat.get('worst') and not diff else ''}" if plane is not None else f", {kind} is not measured"
    if heat:
        col = np.tile(COLOUR["grey"][0], (len(t), 1))
    else:
        col = _paint(p, t, b)
    glow = np.full((len(t), 1), SHAPE if heat else 0.0)
    if plane is not None:
        s = (change_strength(plane) if diff else strength(kind, plane))[t]
        on = grain < cover(s)
        for tone, sign in (("warm", 1), ("cold", -1)):
            for strong in (0, 1):
                k = on & (s * sign > 0) & ((np.abs(s) >= 0.5) == bool(strong))
                col[k] = COLOUR[tone][strong]
                glow[k] = GLOW
    rest = np.einsum("pk,pkj->pj", b, p.V[p.F[t]])
    here = [m for m in marks if m.get("side", "both") in ("both", side)]
    for m in sorted(here, key=lambda m: m is opened):
        d = np.full(len(t), np.inf)
        for s in m["spots"]:
            on = np.isin(t, p.reach(s["at"], s["r"]))
            d[on] = np.minimum(d[on], np.linalg.norm(rest[on] - s["at"], axis=1) / s["r"])
        e = paint_at(d)
        if plane is not None:               # over heat a rim, dotted or drawn through: what it points at stays to be seen
            step = 2 * cam.half / size * DOT / (0.4 * min(s["r"] for s in m["spots"]))
            e = ((e > 0) & (e <= max(0.5, 3 * step))).astype(float)
        e = e * (1 if opened is None or m is opened else 0.5)
        who = "person" if m.get("who") == "person" else "agent"
        ground, on = grain < e, (grain < e) & ((plane is not None) | ((xx + yy) % 6 < 3)) if who == "person" else grain < 0.6 * e
        col[ground] *= GROUND
        glow[ground] *= GROUND
        col[on], glow[on] = COLOUR[who][0], GLOW
    img = np.broadcast_to(R.BG, (size, size, 3)).copy()
    img[hit] = np.clip(col * (lit + glow), 0, 1)
    im = Image.fromarray((img * 255).astype(np.uint8))
    dr = ImageDraw.Draw(im)
    for m in here[::-1]:
        x, n = _posed(p, X, np.asarray(m["spots"][0]["at"], float))
        sx, sy, _ = cam.project(x[None], size)
        behind = n @ cam.d <= 0 or not _open((x + 1e-3 * p.size[0] * n)[None], cam.d, X[p.F])[0]
        _tag(dr, float(sx[0]), float(sy[0]), str(m["n"]), COLOUR["person" if m.get("who") == "person" else "agent"][0], behind, size, m.get("who") != "person")
    return im, note


def _tag(dr, x, y, words, colour, behind, size, square):
    """A mark's number, beside its place as on the screen: square for an agent's, round for the person's; an outline alone when it is behind the model."""
    f = _font(size)
    r = 0.8 * f.size
    w = max(r, f.getlength(words) / 2 + 4)
    c = tuple(int(255 * v) for v in colour)
    dr.line([x, y, x + 0.6 * r, y - 0.6 * r], fill=c, width=2)
    x, y = x + 0.6 * r + w, y - 1.6 * r
    shape = dr.rectangle if square else lambda box, **k: dr.rounded_rectangle(box, r, **k)
    shape([x - w, y - r, x + w, y + r], fill=(18, 18, 20) if behind else c, outline=c if behind else (18, 18, 20))
    dr.text((x, y), words, fill=c if behind else (18, 18, 20), font=f, anchor="mm")


def _paint(p: Play, t, b) -> np.ndarray:
    """The models' own paint at the picture's points: base colour, nearest texel, darkened by its occlusion."""
    J, col = p.g.J, np.full((len(t), 3), 0.8)
    uv = np.einsum("pk,pkj->pj", b, p.UV[p.corners[t]])
    of = np.array([i for i, (_, _, n) in enumerate(p.prims) for _ in range(n)])[t]
    for i, (node, k, _) in enumerate(p.prims):
        on = of == i
        prim = J["meshes"][J["nodes"][node]["mesh"]]["primitives"][k]
        if not on.any() or "material" not in prim:
            continue
        m = J["materials"][prim["material"]]
        pbr = m.get("pbrMetallicRoughness", {})
        # factors are linear light, texels are not
        c = np.tile(np.asarray(pbr.get("baseColorFactor", [1, 1, 1, 1])[:3], float) ** (1 / 2.2), (on.sum(), 1))
        for slot, use in ((pbr.get("baseColorTexture"), lambda x: x), (m.get("occlusionTexture"), lambda x: 0.55 + 0.45 * x[:, :1])):
            if slot and np.isfinite(uv[on]).all():
                try:
                    c = c * use(R.texel(p.g.texture_pixels(slot["index"]), np.where((uv[on] < 0) | (uv[on] > 1), uv[on] % 1, uv[on])))
                except (GLBError, KeyError, OSError):
                    pass                # a texture that cannot be read is left out: the shape is what is looked at
        col[on] = c
    return col
