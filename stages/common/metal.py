"""The one metal rule (docs/generator.md section 10; D4, lean PBR). inspect.py, check_master.py and maps.py all use it.

A texel is metal when metallicFactor x blue / 255 > 0. Zero is the only non-metal value: any non-zero metallic
visibly darkens a dielectric in every engine. With no metallic-roughness texture, metallicFactor (absent means 1.0,
per glTF) applies to the whole surface.

    metal_share(glb) -> {"share", "largest", "factor", "has_map", "blue_max"}
    metal_line(r)    -> "metal on 100.0% of the map (largest 0.627, factor 1.0)" or "no metal"

`glb` is a path, the file's bytes, or an object with `.J` and `.bin` (stages/export/master/glb.py's GLB).
Standard library, numpy and Pillow only.
"""
from __future__ import annotations

import io
import json
import struct
from pathlib import Path

import numpy as np


def metal_from(blue: np.ndarray | None, factor: float) -> dict:
    """The rule on one material: `blue` is the metallic-roughness texture's blue channel (None: no texture)."""
    factor = float(factor)
    if blue is None:
        return {"share": 1.0 if factor > 0 else 0.0, "largest": round(max(factor, 0.0), 3), "factor": factor,
                "has_map": False, "blue_max": None}
    m = blue.astype(np.float64) / 255 * factor
    return {"share": float((m > 0).mean()) if m.size else 0.0, "largest": round(float(m.max()) if m.size else 0.0, 3),
            "factor": factor, "has_map": True, "blue_max": int(blue.max()) if blue.size else 0}


def _read(glb) -> tuple[dict, bytes]:
    if hasattr(glb, "J") and hasattr(glb, "bin"):
        return glb.J, glb.bin
    data = glb if isinstance(glb, (bytes, bytearray)) else Path(glb).read_bytes()
    n = struct.unpack_from("<I", data, 12)[0]
    J = json.loads(data[20:20 + n])
    at = 20 + n
    B = data[at + 8:at + 8 + struct.unpack_from("<I", data, at)[0]] if at + 8 <= len(data) else b""
    return J, B


def _blue(J: dict, B: bytes, tex: int) -> np.ndarray:
    from PIL import Image

    img = J["images"][J["textures"][tex]["source"]]
    v = J["bufferViews"][img["bufferView"]]
    o = v.get("byteOffset", 0)
    return np.asarray(Image.open(io.BytesIO(B[o:o + v["byteLength"]])).convert("RGB"))[..., 2]


def metal_share(glb, mat_index: int = 0) -> dict:
    """Metal as an engine sees it, for one material of a GLB (the first by default). No material: glTF's default
    material is metallicFactor 1.0, so it counts as metal everywhere."""
    J, B = _read(glb)
    mats = J.get("materials") or [{}]
    pbr = mats[mat_index].get("pbrMetallicRoughness", {})
    slot = pbr.get("metallicRoughnessTexture")
    return metal_from(_blue(J, B, slot["index"]) if slot else None, pbr.get("metallicFactor", 1.0))


def metal_line(r: dict) -> str:
    """One sentence for every checker. Says "no metal" only when the rule finds none."""
    if r["share"] == 0:
        return "no metal"
    where = "the map" if r["has_map"] else "the surface (no metallic-roughness map)"
    return f"metal on {r['share']:.1%} of {where} (largest {r['largest']:.3f}, factor {r['factor']})"
