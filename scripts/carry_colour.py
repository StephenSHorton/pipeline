#!/usr/bin/env python3
"""Carry a photo bake's colour correction onto the texels no photo reached (horton#1159).

retexture.py bakes the reference over the texels its fitted camera sees; the rest keep the paint model's guess. When
paint's palette is off (Hunyuan Paint gave the Forma shanty's tin a blue cast), the baked front is right and the sides,
back and roof stay wrong. Both atlases share one UV layout, so every texel the bake wrote is a pair: paint's colour
there and the reference's. This pass learns paint -> reference from those pairs and applies it where the bake did not
write:

- in CIELAB, an affine map from paint's (L*, a*, b*) to the baked a*, b* (colour only by default: the bake was
  delit, so its brightness is not the paint's lighting and is left alone; --lightness also moves L*), fitted by
  least squares on the texels the bake covered fully, refitted once without the worst 5% (the door, window and
  barrel edges where the camera fit is a few texels off);
- applied to every texel below --keep coverage, faded in across the coverage ramp so the seam to the baked front is
  as soft as retexture made it; texels at or above --keep are left exactly as the bake wrote them;
- each texel's move is capped at the largest move the fit makes on the texels it was fitted on, so a paint colour
  the front never showed (a far-off hue) is not pushed further than any seen one.

The mesh is untouched: only the base-colour texture changes. No camera or render is used.

    carry_colour.py painted.glb baked.glb -o carried.glb [--cover baked.cover.png] [--keep 0.18] [--strength 1]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
WHITE = np.array([0.95047, 1.0, 1.08883])


def to_lab(rgb: np.ndarray) -> np.ndarray:
    c = rgb / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ M.T / WHITE
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def to_rgb(lab: np.ndarray) -> np.ndarray:
    fy = (lab[..., 0] + 16) / 116
    f = np.stack([fy + lab[..., 1] / 500, fy, fy - lab[..., 2] / 200], -1)
    xyz = np.where(f > 0.206893, f ** 3, (f - 16 / 116) / 7.787) * WHITE
    c = xyz @ np.linalg.inv(M).T
    c = np.clip(c, 0.0, 1.0)
    c = np.where(c > 0.0031308, 1.055 * c ** (1 / 2.4) - 0.055, 12.92 * c)
    return c * 255.0


def texture(path: str) -> tuple[trimesh.Trimesh, np.ndarray]:
    mesh = trimesh.load(path, force="mesh")
    mat = mesh.visual.material
    image = getattr(mat, "baseColorTexture", None) or getattr(mat, "image", None)
    if image is None:
        raise SystemExit(f"carry_colour: {path} has no base-colour texture")
    if not isinstance(image, Image.Image):
        image = Image.fromarray(np.asarray(image))
    return mesh, np.asarray(image.convert("RGB"), dtype=np.float64)


def fit(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Least-squares affine x (n,3) -> y (n,k), refitted once without the worst 5% of residuals."""
    X = np.concatenate([x, np.ones((len(x), 1))], 1)
    W = np.linalg.lstsq(X, y, rcond=None)[0]
    r = np.linalg.norm(X @ W - y, axis=1)
    ok = r <= np.quantile(r, 0.95)
    return np.linalg.lstsq(X[ok], y[ok], rcond=None)[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("painted", help="the GLB before the bake (paint's atlas)")
    ap.add_argument("baked", help="retexture.py's output, same mesh and UVs")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--cover", help="retexture's <baked>.cover.png (default: beside the baked GLB)")
    ap.add_argument("--keep", type=float, default=0.18, help="retexture's --keep: coverage at or above it is baked")
    ap.add_argument("--strength", type=float, default=1.0, help="how much of the fitted move to apply (0..1)")
    ap.add_argument("--mode", choices=("shift", "affine"), default="shift",
                    help="shift: the mean paint -> bake move, the same for every colour (default); affine: a "
                         "colour-dependent map, which also pulls chroma toward the bake's (softer, duller)")
    ap.add_argument("--lightness", action="store_true", help="also move L* (off: colour only)")
    args = ap.parse_args()

    _, paint = texture(args.painted)
    mesh, baked = texture(args.baked)
    if paint.shape != baked.shape:
        print(f"carry_colour: atlases differ {paint.shape} vs {baked.shape}", file=sys.stderr)
        return 1
    cover_path = Path(args.cover) if args.cover else Path(args.baked).with_suffix(".cover.png")
    cover = np.asarray(Image.open(cover_path).convert("L"), dtype=np.float64) / 255.0
    if cover.shape != paint.shape[:2]:
        cover = np.asarray(Image.open(cover_path).convert("L").resize(paint.shape[1::-1], Image.BILINEAR),
                           dtype=np.float64) / 255.0

    lp, lb = to_lab(paint), to_lab(baked)
    # Pairs: texels the bake wrote at full confidence (the ramp below it is a mix of both, not a pair).
    pairs = cover >= min(1.0, 2.0 * args.keep)
    if pairs.sum() < 500:
        print(f"carry_colour: only {int(pairs.sum())} baked texels, too few to fit", file=sys.stderr)
        return 1
    chans = [0, 1, 2] if args.lightness else [1, 2]
    if args.mode == "affine":
        W = fit(lp[pairs], lb[pairs][:, chans])
    else:
        # The mean move alone (an affine row with no slope): every colour shifts the same, chroma kept.
        d = lb[pairs][:, chans] - lp[pairs][:, chans]
        r = np.linalg.norm(d - np.median(d, 0), axis=1)
        W = np.zeros((4, len(chans)))
        W[chans, range(len(chans))] = 1.0
        W[3] = d[r <= np.quantile(r, 0.95)].mean(0)

    X = np.concatenate([lp, np.ones(lp.shape[:2] + (1,))], -1)
    move = X @ W - lp[..., chans]
    cap = np.quantile(np.linalg.norm(move[pairs], axis=1), 0.99)
    n = np.linalg.norm(move, axis=-1, keepdims=True)
    move *= np.minimum(1.0, cap / np.maximum(n, 1e-9))
    # Full move where no photo reached, none at or above keep, a linear fade across the ramp between.
    t = np.clip(1.0 - cover / args.keep, 0.0, 1.0) * args.strength
    out_lab = lb.copy()
    out_lab[..., chans] += move * t[..., None]
    out = np.where((t > 0)[..., None], to_rgb(out_lab), baked)

    unseen = cover < args.keep
    before = lb[unseen].mean(0)
    after = to_lab(out)[unseen].mean(0)
    report = {
        "pairs": int(pairs.sum()), "texels_moved": int((t > 0).sum()), "cap_dE": round(float(cap), 2),
        "fit_rows": {("L", "a", "b")[c]: [round(float(v), 4) for v in W[:, i]] for i, c in enumerate(chans)},
        "unseen_mean_Lab_before": [round(float(v), 2) for v in before],
        "unseen_mean_Lab_after": [round(float(v), 2) for v in after],
        "front_paint_mean_Lab": [round(float(v), 2) for v in lp[pairs].mean(0)],
        "front_baked_mean_Lab": [round(float(v), 2) for v in lb[pairs].mean(0)],
    }
    print("carry_colour:", json.dumps(report))

    img = Image.fromarray(np.clip(np.rint(out), 0, 255).astype(np.uint8), "RGB")
    mesh.visual.material.baseColorTexture = img
    mesh.visual.material.image = img
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    img.save(Path(args.out).with_suffix(".albedo.png"))
    Path(args.out).with_suffix(".carry.json").write_text(json.dumps(report, indent=2) + "\n")
    tmp = Path(args.out).with_name(f".{Path(args.out).name}.tmp")
    mesh.export(tmp, file_type="glb")
    os.replace(tmp, args.out)
    print(f"carry_colour: wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
