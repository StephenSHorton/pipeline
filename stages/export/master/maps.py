"""Looking inside a master's maps: which texels the UVs cover, the normal map's green convention, metal, roughness.
Shared by master.py and check_master.py. Nothing asset-specific."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from glb import GLB, material_maps

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))
from metal import metal_from  # noqa: E402  the one metal rule (stages/common/metal.py)


def triangle_ids(g: GLB, prim: dict, w: int, h: int, only=None) -> np.ndarray:
    """(h, w) int map: 1 + the triangle whose UV footprint covers each texel centre, 0 where none does.
    glTF UV (0, 0) is the image's top-left corner, so v runs down the rows. `only`: a mask of the triangles to draw."""
    U = g.accessor(prim["attributes"]["TEXCOORD_0"]).astype(float)
    I = g.accessor(prim["indices"]).ravel().astype(int) if "indices" in prim else np.arange(len(U))
    im = Image.new("I", (w, h), 0)
    d = ImageDraw.Draw(im)
    for t in range(len(I) // 3):
        if only is not None and not only[t]:
            continue
        d.polygon([(U[I[3 * t + k], 0] * w - 0.5, U[I[3 * t + k], 1] * h - 0.5) for k in range(3)], fill=t + 1)
    return np.asarray(im).astype(np.int64)


def green_convention(g: GLB, ratio: float = 1.5, min_signal: float = 0.002, min_cells: int = 1000) -> dict:
    """Is the normal map OpenGL (green = +V tangent, glTF's rule) or DirectX (green flipped)?

    Read the map as slopes of a height field: dh/du = -x/z and dh/dv = +-y/z. A real surface's slopes have no curl
    (d(dh/dv)/du == d(dh/du)/dv). Read with the right sign the curl is small; with the wrong sign the y slope is
    negated and the curl grows by about twice the cross derivative. Only 2x2 texel cells inside one triangle are
    used, so seams and gaps don't count. Triangles whose tangent w is -1 (mirrored UVs) flip the expected sign; texels
    shared by a triangle and its mirror (the edit worker's symmetrize, D42) are left out.

    Validated on a synthetic bump and on the hen (tests/test_master.py), and on the farm dog made symmetric
    (stages/edit/tests/test_shape.py)."""
    m = g.J["materials"][0]
    slot = material_maps(m).get("normal")
    if slot is None:
        return {"verdict": "no normal map"}
    prim = g.J["meshes"][0]["primitives"][0]
    px = g.texture_pixels(slot["index"])[..., :3].astype(float)
    h, w = px.shape[:2]
    T = triangle_ids(g, prim, w, h)
    n = px / 127.5 - 1
    nz = np.clip(n[..., 2], 0.2, None)
    sign = np.ones((h, w))
    if "TANGENT" in prim["attributes"]:
        tw = g.accessor(prim["attributes"]["TANGENT"])[:, 3]
        I = g.accessor(prim["indices"]).ravel().astype(int)
        per_tri = np.r_[1.0, np.where(tw[I[::3]] < 0, -1.0, 1.0)]
        sign = per_tri[T]
        # a texel painted on both a triangle and its mirror (a model made symmetric shares one texture between its
        # halves, with tangent w +1 on one and -1 on the other) has no one expected sign: it is left out
        mirrored = per_tri[1:] < 0
        if mirrored.any() and (~mirrored).any():
            both = (triangle_ids(g, prim, w, h, only=mirrored) > 0) & (triangle_ids(g, prim, w, h, only=~mirrored) > 0)
            T = np.where(both, 0, T)
    same = (T[:-1, :-1] > 0) & (T[:-1, :-1] == T[1:, :-1]) & (T[:-1, :-1] == T[:-1, 1:]) & (T[:-1, :-1] == T[1:, 1:])
    if not same.any():
        return {"verdict": "cannot tell", "why": "no 2x2 texel cell lies inside one triangle"}

    def curl(flip: float) -> float:
        gx = -n[..., 0] / nz
        gy = flip * sign * n[..., 1] / nz  # slope down the rows: green up the image is +y in tangent space
        c = (gy[:-1, 1:] - gy[:-1, :-1] + gy[1:, 1:] - gy[1:, :-1]) / 2 - (gx[1:, :-1] - gx[:-1, :-1] + gx[1:, 1:] - gx[:-1, 1:]) / 2
        return float(np.abs(c[same]).mean())

    gl, dx = curl(1.0), curl(-1.0)
    out = {"curl_as_opengl": round(gl, 5), "curl_as_directx": round(dx, 5), "cells": int(same.sum()), "ratio_setting": ratio}
    if same.sum() < min_cells:
        out.update(verdict="cannot tell", why=f"only {int(same.sum())} texel cells lie inside one triangle with one "
                   f"reading (fewer than {min_cells}: too few to tell)")
    elif max(gl, dx) < min_signal:
        out.update(verdict="cannot tell", why=f"the map is too flat to tell (curl {max(gl, dx):.4f} < {min_signal})")
    elif dx * ratio <= gl:
        out.update(verdict="DirectX", why=f"read as DirectX its slopes are {gl / max(dx, 1e-9):.1f}x more consistent")
    elif gl * ratio <= dx:
        out.update(verdict="OpenGL", why=f"read as OpenGL its slopes are {dx / max(gl, 1e-9):.1f}x more consistent")
    else:
        out.update(verdict="cannot tell", why=f"the two readings are within {ratio}x of each other")
    return out


def metal_and_roughness(g: GLB, mat_index: int = 0) -> dict:
    """Metal as the game sees it (stages/common/metal.py's rule: metallicFactor times blue above 0), roughness factor
    times green. "metal" is metal_from's whole answer, for metal_line()."""
    m = g.J["materials"][mat_index]
    pbr = m.get("pbrMetallicRoughness", {})
    mf, rf = pbr.get("metallicFactor", 1.0), pbr.get("roughnessFactor", 1.0)
    slot = pbr.get("metallicRoughnessTexture")
    if slot is None:
        metal = metal_from(None, mf)
        return {"has_map": False, "metallicFactor": mf, "roughnessFactor": rf, "blue_max": None,
                "metal_share": metal["share"], "metal": metal}
    px = g.texture_pixels(slot["index"])
    blue, green = px[..., 2], px[..., 1]
    metal = metal_from(blue, mf)
    return {
        "has_map": True, "metallicFactor": mf, "roughnessFactor": rf,
        "blue_max": int(blue.max()), "blue_zero_everywhere": bool(blue.max() == 0),
        "metal_share": metal["share"], "metal": metal,
        "green": green, "texture": slot["index"],
    }
