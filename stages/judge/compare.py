#!/usr/bin/env python3
"""One picture to judge a model against its drawing (decisions.md D63): every drawn view beside the model seen from there.

    compare.py VERSION OUT.png [--model FILE.glb] [--size 420]

VERSION is a version's folder (takes/<n>, or make-asset's --out) with generate/ and concept/ in it; the model is its
export/<stem>/master.glb, or --model: another version, an edit's saved file, a rigged one (seen at rest). For each drawn view: the
drawing's cut-out; the model from the camera the drawing was taken to have; the two outlines laid over each other, the
drawing red, the model blue, both the same height. A side view that was not drawn square-on (more than split.ANGLE_MAX degrees off)
gets a second model picture and overlay from the angle it was really drawn from: judge by that one, or a good model gets
the blame for a three-quarter drawing. Under each: width over height, drawn and built. CPU only, no model."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw

ST = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ST / "concept"), str(ST / "edit"), str(ST / "export" / "master")]
import raster  # noqa: E402
import split  # noqa: E402
from glb import GLB  # noqa: E402

FRONT_AZ = {"+z": 0, "+x": 90, "-z": 180, "-x": 270}  # as stages/generate/facing.py
RED, BLUE, BOTH = (214, 64, 48), (52, 110, 214), (120, 120, 124)


def model(path: Path) -> SimpleNamespace:
    """What raster.picture needs of a finished GLB: its first mesh at rest."""
    g = GLB.load(path)
    p = g.J["meshes"][0]["primitives"][0]
    at = p["attributes"]
    mat = (g.J.get("materials") or [{}])[p.get("material", 0)]
    tex = {}
    if "baseColorTexture" in mat.get("pbrMetallicRoughness", {}):
        tex["baseColor"] = g.texture_pixels(mat["pbrMetallicRoughness"]["baseColorTexture"]["index"])
    if "occlusionTexture" in mat:
        tex["occlusion"] = g.texture_pixels(mat["occlusionTexture"]["index"])
    X = g.accessor(at["POSITION"]).astype(float)
    uv = g.accessor(at["TEXCOORD_0"]) if "TEXCOORD_0" in at else np.zeros((len(X), 2))
    F = g.accessor(p["indices"]).reshape(-1, 3).astype(int) if "indices" in p else np.arange(len(X)).reshape(-1, 3)
    return SimpleNamespace(F=F, A={"TEXCOORD_0": uv}, tex=tex, g=g, X=X)


def seen(m: SimpleNamespace, az: float, size: int, tall: float = .70) -> tuple[Image.Image, np.ndarray]:
    """The model from azimuth az (trellis.cpp's: 0 from +Z, 90 from +X), standing on the picture's 6% line, `tall` of it high."""
    a = np.radians(az)
    lo, hi = m.X.min(0), m.X.max(0)
    half = (hi[1] - lo[1]) / tall / 2
    cam = raster.Camera((np.sin(a), 0, np.cos(a)), (0, 1, 0), ((lo[0] + hi[0]) / 2, lo[1] - .06 * 2 * half + half, (lo[2] + hi[2]) / 2), half)
    im = raster.picture(m, m.X, cam, size)
    return im, raster.rasterise(m.X, m.F, cam, size)[0] >= 0


def drawn(path: Path, size: int, tall: float = .70) -> tuple[Image.Image, np.ndarray]:
    """A cut-out placed as seen() places the model."""
    im = Image.open(path).convert("RGBA")
    x0, y0, x1, y1 = split.bbox(np.asarray(im)[..., 3] >= 128)
    im = im.crop((x0, y0, x1, y1))
    h = round(size * tall)
    im = im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(im, ((size - im.width) // 2, round(size * .94) - h))
    bg = Image.new("RGBA", (size, size), tuple(int(v * 255) for v in raster.BG) + (255,))
    return Image.alpha_composite(bg, out).convert("RGB"), np.asarray(out)[..., 3] >= 128


def aspect(m: np.ndarray) -> float:
    x0, y0, x1, y1 = split.bbox(m)
    return (x1 - x0) / max(1, y1 - y0)


def over(d: np.ndarray, m: np.ndarray) -> tuple[Image.Image, float]:
    """The outlines laid over each other, the drawing moved sideways to where they share most, and that share."""
    best = max(range(-d.shape[1] // 4, d.shape[1] // 4, 2), key=lambda s: (np.roll(d, s, 1) & m).sum())
    d = np.roll(d, best, 1)
    out = np.full((*d.shape, 3), 236, np.uint8)
    out[d & m], out[d & ~m], out[m & ~d] = BOTH, RED, BLUE
    return Image.fromarray(out), float((d & m).sum() / max(1, (d | m).sum()))


def angles_of(version: Path) -> dict:
    """How far each side was drawn from square-on: from concept.json, or measured now for a drawing from before D63."""
    f = version / "concept" / "concept.json"
    if not f.is_file():
        return {}
    doc = json.loads(f.read_text())
    if "angles" not in doc and doc.get("kind") == "quadruped" and (f.parent / "sheet.png").is_file():
        return split.check_sheet(Image.open(f.parent / "sheet.png"), True, True)["angles"]
    return {v["id"]: v["angle"] for v in doc.get("views", []) if v.get("angle") is not None} or doc.get("angles") or {}


def sheet(version: Path, glb: Path, size: int = 420, front: str = "+z") -> tuple[Image.Image, list[dict]]:
    doc = json.loads((version / "generate" / "generate.json").read_text())
    m, angles, rows, said = model(glb), angles_of(version), [], []
    V = np.ptp(m.X, axis=0)
    tall = min(.70, .92 / (max(V[0], V[2]) / V[1]))  # a long animal is shown smaller, never cut off
    for v in doc["views"]:
        im, d = drawn(version / "generate" / v["file"], size, tall)
        asked = {"front": 0, "left": 90, "back": 180, "right": 270}.get(v["id"], v["azimuth"])  # not one passed by hand
        turn = angles.get(v["id"]) or 0
        turns = [0] + ([turn] if abs(turn) > split.ANGLE_MAX else [])
        cells = [(im, f"{v['id']}: the drawing, {aspect(d):.2f} wide for its height")]
        for t in turns:  # the front end toward the viewer: the camera goes toward the front, 90 down or 270 up
            pic, k = seen(m, asked + FRONT_AZ[front] + (t if v["id"] == "right" else -t), size, tall)
            lay, share = over(d, k)
            cells += [(pic, f"the model, {aspect(k):.2f}" + (f", from the angle it was drawn from ({abs(t)} deg off)" if t else ", square-on")),
                      (lay, f"overlap {share:.0%}: red only drawn, blue only built")]
            said.append({"view": v["id"], "turn": t, "drawn": round(aspect(d), 3), "built": round(aspect(k), 3), "overlap": round(share, 3)})
        rows.append(cells)
    wide = max(len(r) for r in rows)
    W = Image.new("RGB", (wide * size, len(rows) * (size + 18)), (255, 255, 255))
    pen = ImageDraw.Draw(W)
    for j, r in enumerate(rows):
        for i, (im, text) in enumerate(r):
            W.paste(im, (i * size, j * (size + 18) + 18))
            pen.text((i * size + 4, j * (size + 18) + 3), text, fill=(20, 20, 20))
    return W, said


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--model", type=Path)
    ap.add_argument("--size", type=int, default=420)
    ap.add_argument("--front", choices=tuple(FRONT_AZ), default="+z")
    a = ap.parse_args(argv)
    glb = a.model or next(iter(sorted((a.version / "export").glob("*/master.glb"))), None)
    if glb is None or not glb.is_file():
        raise SystemExit("no model: the version has no export/<stem>/master.glb; give --model")
    if not (a.version / "generate" / "generate.json").is_file():
        raise SystemExit("this version was not made from drawn views: there is nothing to compare it with")
    im, said = sheet(a.version, glb, a.size, a.front)
    im.save(a.out)
    print(json.dumps(said))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
