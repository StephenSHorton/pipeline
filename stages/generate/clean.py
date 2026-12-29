#!/usr/bin/env python3
"""Clean one cut-out view before trellis.cpp builds from it (docs/generator.md section 7.5, step 2).

    clean.py IN.png OUT.png [--ground '#C8C8C8' | --ground-from PICTURE] [--premultiplied]

In order:
  1. hard alpha: alpha >= 128 becomes 255, else 0; colour set to 0 where alpha is 0. (A soft edge fed to trellis.cpp
     gave a flat card or a sheet through the middle of the hen.) --premultiplied first divides the colour by alpha:
     trellis.cpp's own cut-outs are premultiplied.
  2. edge decontamination: every opaque pixel within 3 px of a transparent one takes the colour of the nearest opaque
     pixel at least 4 px inside.
  3. key lean: the ground colour's hue is taken out of pixels that lean toward it (ported from
     pipeline-legacy:scripts/key_spill.py). It does nothing on a grey ground, also one with a trace of a tint, and
     removes magenta lean on a keyed photo (the comb speck).
  4. check: no opaque pixel within 3 px of the edge may be within Lab distance 12 of the ground colour, unless that
     colour covers at least 5% of the inside (then it is the subject's own colour).

The ground colour: the drawn sheet's background, or for a picture fed straight in, the picture's border median. A
picture with real alpha has a transparent border, so its ground is taken from its faint edge instead: the median
colour of the pixels with alpha from 1 to 127, where the old key shows through (a choice beyond the spec: the border
median of a transparent border is black, which has no hue to take out).

Prints one JSON line: {"ground", "ground_from", "opaque", "edge_fixed", "lean": {...}, "fringe_left", "warn"}.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

BAND = 3  # px: the edge band that is decontaminated and checked
INSIDE = 4  # px: colours are taken from at least this far inside
FRINGE_LAB = 12.0
OWN_COLOUR_SHARE = 0.05
FAINT_MIN = 50  # pixels: fewer faint-edge pixels than this and the ground is unknown

# key lean, from pipeline-legacy:scripts/key_spill.py (the same numbers)
COS_LO, COS_HI = 0.92, 0.98
MIN_CHROMA = 12.0
MAX_SHARE = 0.5


def parse_colour(text: str) -> tuple[int, int, int]:
    t = text.strip().lstrip("#")
    if len(t) == 6:
        return tuple(int(t[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    parts = [int(v) for v in t.replace(" ", "").split(",")]
    if len(parts) != 3:
        raise ValueError(f"not a colour: {text!r} (want #RRGGBB or R,G,B)")
    return parts[0], parts[1], parts[2]


def hex_colour(c) -> str:
    return "#" + "".join(f"{int(round(v)):02X}" for v in c[:3])


def ground_of(picture: np.ndarray) -> tuple[tuple[int, int, int] | None, str]:
    """A picture's ground colour: its border median when the border is opaque, else its faint edge's median."""
    rgba = picture if picture.shape[-1] == 4 else np.dstack([picture, np.full(picture.shape[:2], 255, np.uint8)])
    border = np.concatenate([rgba[0], rgba[-1], rgba[:, 0], rgba[:, -1]])
    solid = border[border[:, 3] >= 128]
    if len(solid) >= len(border) // 2:
        return tuple(int(v) for v in np.median(solid[:, :3], 0)), "border median"
    a = rgba[..., 3]
    faint = (a > 0) & (a < 128)
    if faint.sum() >= FAINT_MIN:
        return tuple(int(v) for v in np.median(rgba[faint][:, :3], 0)), "faint edge median (transparent border)"
    return None, "unknown (transparent border, no faint edge)"


def to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB 0-255 (..., 3) -> CIE Lab (D65)."""
    c = rgb.astype(np.float64) / 255
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    M = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
    xyz = c @ M.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def hard_alpha(rgba: np.ndarray, premultiplied: bool = False) -> np.ndarray:
    out = rgba.copy()
    a = rgba[..., 3].astype(np.float64)
    if premultiplied:
        rgb = rgba[..., :3].astype(np.float64) * 255 / np.maximum(a, 1)[..., None]
        out[..., :3] = np.where(a[..., None] > 0, np.clip(np.rint(rgb), 0, 255), 0).astype(np.uint8)
    on = rgba[..., 3] >= 128
    out[..., 3] = np.where(on, 255, 0).astype(np.uint8)
    out[~on, :3] = 0
    return out


def decontaminate(rgba: np.ndarray) -> tuple[np.ndarray, int, np.ndarray]:
    """Edge band takes the nearest inside colour. Returns (image, pixels changed, distance to the nearest hole)."""
    on = rgba[..., 3] == 255
    dist = ndimage.distance_transform_edt(on)
    band = on & (dist <= BAND)
    src = on & (dist >= INSIDE)
    out = rgba.copy()
    if not band.any() or not src.any():
        return out, 0, dist
    _, idx = ndimage.distance_transform_edt(~src, return_indices=True)
    yy, xx = idx[0][band], idx[1][band]
    out[band, :3] = rgba[yy, xx, :3]
    return out, int(band.sum()), dist


def key_lean(rgba: np.ndarray, key) -> tuple[np.ndarray, dict]:
    """pipeline-legacy:scripts/key_spill.py despill(): take the key's chroma direction out of pixels leaning to it."""
    out = rgba.copy()
    solid = rgba[..., 3] >= 128
    k = np.asarray(key, dtype=np.float64)
    kc = k - k.mean()
    norm = float(np.linalg.norm(kc))
    # a ground is grey by the same measure as a pixel: a trace of green in a studio grey took all the moss and leaves (D75)
    if norm < MIN_CHROMA or not solid.any():
        return out, {"pixels": 0, "share": 0.0, "skipped": "no key hue" if norm < MIN_CHROMA else "empty"}
    kc /= norm
    px = rgba[..., :3].astype(np.float64)
    c = px - px.mean(-1, keepdims=True)
    mag = np.linalg.norm(c, axis=-1)
    along = (c * kc).sum(-1)
    cos = np.where(mag > 1e-6, along / np.maximum(mag, 1e-6), 0.0)
    weight = np.clip((cos - COS_LO) / (COS_HI - COS_LO), 0.0, 1.0) * (mag >= MIN_CHROMA) * solid
    hit = weight > 0
    share = float(hit.sum()) / float(solid.sum())
    info = {"pixels": int(hit.sum()), "share": round(share, 4), "skipped": ""}
    if share > MAX_SHARE:
        info["skipped"] = "subject is key-coloured"
        return out, info
    fixed = px - (weight * np.clip(along, 0, None))[..., None] * kc
    out[..., :3] = np.clip(np.rint(fixed), 0, 255).astype(np.uint8)
    return out, info


def fringe_left(rgba: np.ndarray, key, dist: np.ndarray) -> int:
    """Opaque pixels in the edge band within Lab 12 of the ground, unless that colour is the subject's own."""
    if key is None:
        return 0
    on = rgba[..., 3] == 255
    band, inside = on & (dist <= BAND), on & (dist > BAND)
    k = to_lab(np.asarray(key, np.float64)[None])[0]
    near = np.linalg.norm(to_lab(rgba[..., :3]) - k, axis=-1) < FRINGE_LAB
    if inside.any() and (near & inside).sum() >= OWN_COLOUR_SHARE * inside.sum():
        return 0
    return int((near & band).sum())


def clean(rgba: np.ndarray, ground, premultiplied: bool = False) -> tuple[np.ndarray, dict]:
    img = hard_alpha(rgba, premultiplied)
    img, fixed, dist = decontaminate(img)
    if ground is not None:
        img, lean = key_lean(img, ground)
    else:
        lean = {"pixels": 0, "share": 0.0, "skipped": "no ground colour"}
    left = fringe_left(img, ground, dist)
    info = {"ground": hex_colour(ground) if ground is not None else None, "opaque": int((img[..., 3] == 255).sum()),
            "edge_fixed": fixed, "lean": lean, "fringe_left": left, "warn": None}
    if not info["opaque"]:
        info["warn"] = "nothing left after the cut"
    elif left:
        info["warn"] = f"fringe colour left: {left} edge pixels within Lab {FRINGE_LAB:g} of the ground {info['ground']}"
    return img, info


def load_rgba(path: Path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGBA"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--ground", help="#RRGGBB or R,G,B")
    g.add_argument("--ground-from", type=Path, help="take the ground from this picture (border or faint edge median)")
    ap.add_argument("--premultiplied", action="store_true")
    a = ap.parse_args(argv)
    if a.ground:
        ground, src = parse_colour(a.ground), "given"
    elif a.ground_from:
        ground, src = ground_of(load_rgba(a.ground_from))
    else:
        ground, src = None, "none given"
    out, info = clean(load_rgba(a.src), ground, a.premultiplied)
    a.dst.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, "RGBA").save(a.dst)
    print(json.dumps({**info, "ground_from": src}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
