"""The picture as the drawer sees it (the picture is a reference, never a view).

The first hen draw (2026-12-13) showed why this exists: the hen photo is a cut-out on a flat magenta key, and
Qwen-Image-Edit-2511 carried the key into the drawing: a pink ground and a pink hen in every view. So before the
drawer sees the picture:
  - it is turned upright (EXIF) and any transparency is laid on the sheet's own grey; a cut-out with a soft
    edge is first given a hard edge, its edge band takes the colour from just inside, and the colour of its faint
    edge (a key fringe: the hen's soft edge is magenta) is leaned out of it, so no fringe ring reaches the drawer;
  - a flat coloured ground (a chroma key: a uniform border far from grey) is replaced by the sheet's grey where it
    touches the border, and the key's colour lean is taken out of the subject (the fringe and spill).
A photo with a real, busy background is left as it is.

The despill is ported by reading and re-writing pipeline-legacy:scripts/key_spill.py (despill). generate-stage
ports the same function into stages/generate/clean.py for the cut views; this copy works on the reference only.
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage

from split import ground_key

KEY_FLAT_TOL = 60  # the border's spread (ground_key tol) at most this: a flat painted ground, not a photo
KEY_CHROMA = 40  # the ground's max-min channel at least this: a colour key, not a grey or white ground
KEY_REACH = 1.5  # pixels within this many tolerances of the key count as ground (soft key edges)

COS_LO, COS_HI = 0.92, 0.98  # the lean removed fades in between these cosines to the key's chroma direction
MIN_CHROMA = 12.0  # chroma below this is grey already
MAX_SHARE = 0.5  # more of the subject than this leaning to the key: the subject is key-coloured, leave it


def despill(rgba: np.ndarray, key) -> tuple[np.ndarray, dict]:
    """rgba (H, W, 4) uint8 -> (copy with the key's chroma lean removed from solid pixels, info)."""
    out = rgba.copy()
    solid = rgba[..., 3] >= 128
    k = np.asarray(key, dtype=np.float64)
    kc = k - k.mean()
    norm = float(np.linalg.norm(kc))
    if norm < 1e-6 or not solid.any():
        return out, {"pixels": 0, "share": 0.0, "skipped": "no key hue" if norm < 1e-6 else "empty"}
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


EDGE_BAND, EDGE_INSIDE = 3, 4  # px: the edge band takes the colour of the nearest pixel at least EDGE_INSIDE in
FAINT_MIN = 64  # faint edge pixels needed to name a fringe colour
KEY_COS, KEY_MAG = 0.95, 40.0  # a solid pixel this close to the fringe's hue, and this colourful, is the key itself


def harden(rgba: np.ndarray) -> tuple[np.ndarray, dict]:
    """A soft-edged cut-out -> hard alpha, edge band recoloured from inside, the faint edge's colour leaned out."""
    a = rgba[..., 3]
    faint = (a > 0) & (a < 128)
    key = None
    if faint.sum() >= FAINT_MIN:
        k = np.median(rgba[faint][:, :3], 0).astype(int)
        if int(k.max() - k.min()) >= KEY_CHROMA:
            key = [int(v) for v in k]
    out = rgba.copy()
    on = a >= 128
    keyed = 0
    if key is not None:  # pixels that are the key itself (gaps between the comb's points) are ground, not subject
        kc = np.asarray(key, np.float64) - np.mean(key)
        kc /= max(float(np.linalg.norm(kc)), 1e-6)
        c = rgba[..., :3].astype(np.float64)
        c -= c.mean(-1, keepdims=True)
        mag = np.linalg.norm(c, axis=-1)
        cos = (c * kc).sum(-1) / np.maximum(mag, 1e-6)
        is_key = on & (cos >= KEY_COS) & (mag >= KEY_MAG)
        if is_key.sum() <= MAX_SHARE * on.sum():
            on &= ~is_key
            keyed = int(is_key.sum())
    out[..., 3] = np.where(on, 255, 0).astype(np.uint8)
    out[~on, :3] = 0
    dist = ndimage.distance_transform_edt(on)
    band, src = on & (dist <= EDGE_BAND), on & (dist >= EDGE_INSIDE)
    if band.any() and src.any():
        _, idx = ndimage.distance_transform_edt(~src, return_indices=True)
        out[band, :3] = rgba[idx[0][band], idx[1][band], :3]
    info = {"edge_fixed": int(band.sum()), "fringe": key, "keyed_out": keyed, "despill": None}
    if key is not None:
        out, info["despill"] = despill(out, key)
    return out, info


def prepare(src, dst, background: tuple[int, int, int]) -> dict:
    """Write the drawer's copy of the picture to dst (RGB PNG). Returns what was done, for concept.json."""
    im = ImageOps.exif_transpose(Image.open(src))
    info: dict = {"alpha": False, "key": None}
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        rgba = np.asarray(im.convert("RGBA")).copy()
        if (rgba[..., 3] < 255).mean() > 0.01:
            rgba, info["edge"] = harden(rgba)
        im = Image.alpha_composite(Image.new("RGBA", im.size, (*background, 255)), Image.fromarray(rgba))
        info["alpha"] = True
    rgb = np.asarray(im.convert("RGB")).copy()
    key = ground_key(Image.fromarray(rgb))
    k = np.asarray(key["rgb"], dtype=np.int32)
    if key["tol"] <= KEY_FLAT_TOL and int(k.max() - k.min()) >= KEY_CHROMA:
        near = np.abs(rgb.astype(np.int32) - k).sum(-1) <= key["tol"] * KEY_REACH
        labels, _ = ndimage.label(near)
        edge = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
        ground = np.isin(labels, edge[edge > 0])
        rgba = np.dstack([rgb, np.where(ground, 0, 255).astype(np.uint8)])
        rgba, spill = despill(rgba, key["rgb"])
        rgb = rgba[..., :3]
        rgb[ground] = background
        info["key"] = {"rgb": key["rgb"], "ground_share": round(float(ground.mean()), 4), "despill": spill}
    Image.fromarray(rgb).save(dst, format="PNG")
    return info
