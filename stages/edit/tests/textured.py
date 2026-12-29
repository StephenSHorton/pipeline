"""A made-up textured master for the edit worker's tests: the four-legged animal of quadruped.py with all four maps
(base colour, metallic-roughness, normal, occlusion), MikkTSpace-sane tangents, nearest samplers, made a master by
stages/export/master/master.py, so check_master passes it as it stands. Each square face of the voxels is painted one
texel: a brown coat, a pale muzzle, and the lips (the faces of the lower jaw's top edge) nearly black. No asset from
anyone, no model."""
from __future__ import annotations

import io
import json
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
EDIT = HERE.parent
sys.path.insert(0, str(EDIT))
sys.path.insert(0, str(HERE))
import paths  # noqa: E402,F401
import quadruped as QD  # noqa: E402
from tangents import tangents  # noqa: E402

SIZE = 64
COAT, MUZZLE, LIPS = (150, 95, 50), (215, 200, 180), (22, 16, 18)
LIP_Y = 22 * QD.CELL           # the top of the lower jaw block: the lip line
JAW_Z = (37 * QD.CELL - 22 * QD.CELL, 43 * QD.CELL - 22 * QD.CELL)   # the jaw block's front-to-back span, centred


def png(px: np.ndarray) -> bytes:
    b = io.BytesIO()
    Image.fromarray(px.astype(np.uint8)).save(b, "PNG")
    return b.getvalue()


def build(path: Path) -> Path:
    g = QD.blocks()
    P, F = QD.surface(g)
    P = P.astype(np.float64)
    quads = len(F) // 2
    assert quads <= SIZE * SIZE
    # every quad one texel; its four corners a small square inside that texel
    uv = np.zeros((len(P), 2))
    base = np.zeros((SIZE, SIZE, 3), np.uint8)
    base[:] = COAT
    for q in range(quads):
        i, j = divmod(q, SIZE)
        c = np.array([(j + 0.5) / SIZE, (i + 0.5) / SIZE])
        o = 0.3 / SIZE
        k = q * 4
        uv[k:k + 4] = c + np.array([[-o, o], [o, o], [o, -o], [-o, -o]])
        ctr = P[k:k + 4].mean(0)
        if ctr[2] > 0.33 and ctr[1] > 0.48:
            base[i, j] = MUZZLE
        if ctr[2] > 0.37 and abs(ctr[1] - LIP_Y) < 0.6 * QD.CELL and ctr[1] > 0.5:
            base[i, j] = LIPS
    return finish(path, P, F, uv, base)


def finish(path: Path, P, F, uv, base, name: str = "animal") -> Path:
    """The model as a GLB with all four maps, flat normals and tangents; the maps other than the colour are plain."""
    side = len(base)
    N = np.zeros_like(P)
    n = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    for k in range(3):
        N[F[:, k]] = n
    T = tangents(P, F.astype(np.int64), N, uv)
    maps = [png(base), png(np.tile([0, 200, 0], (side, side, 1))), png(np.tile([128, 128, 255], (side, side, 1))),
            png(np.full((side, side, 3), 255))]
    arrays = [P.astype(np.float32), N.astype(np.float32), uv.astype(np.float32), T.astype(np.float32), F.astype(np.uint32).ravel()]
    blob, views = b"", []
    for data in [a.tobytes() for a in arrays] + maps:
        blob += b"\0" * (-len(blob) % 4)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
        blob += data
    blob += b"\0" * (-len(blob) % 4)
    for v in views[:4]:
        v["target"] = 34962
    views[4]["target"] = 34963
    acc = [{"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3",
            "min": P.min(0).tolist(), "max": P.max(0).tolist()},
           {"bufferView": 1, "componentType": 5126, "count": len(P), "type": "VEC3"},
           {"bufferView": 2, "componentType": 5126, "count": len(P), "type": "VEC2"},
           {"bufferView": 3, "componentType": 5126, "count": len(P), "type": "VEC4"},
           {"bufferView": 4, "componentType": 5125, "count": int(F.size), "type": "SCALAR"}]
    J = {"asset": {"version": "2.0", "generator": "edit worker tests"}, "scene": 0, "scenes": [{"nodes": [0]}],
         "nodes": [{"name": name, "mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2, "TANGENT": 3},
                                     "indices": 4, "material": 0}]}],
         "materials": [{"name": "coat", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.0,
                                                                  "roughnessFactor": 1.0, "metallicRoughnessTexture": {"index": 1}},
                        "normalTexture": {"index": 2}, "occlusionTexture": {"index": 3}}],
         "samplers": [{"magFilter": 9728, "minFilter": 9728, "wrapS": 33071, "wrapT": 33071}],
         "textures": [{"sampler": 0, "source": k} for k in range(4)],
         "images": [{"bufferView": 5 + k, "mimeType": "image/png", "name": nm}
                    for k, nm in enumerate(("base_color", "metallic_roughness", "normal", "occlusion"))],
         "accessors": acc, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    text = json.dumps(J).encode()
    text += b" " * (-len(text) % 4)
    body = struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(blob), 0x004E4942) + blob
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)
    return path


def master(folder: Path, make=None, name: str = "animal") -> Path:
    """folder/animal/master.glb and asset.json, made by master.py from build()'s file (checked there). make: another maker's file."""
    folder.mkdir(parents=True, exist_ok=True)
    raw = (make or build)(folder / f"{name}_raw.glb")
    p = subprocess.run([sys.executable, "-B", str(EDIT.parent / "export/master/master.py"), str(raw), name,
                        "--out", str(folder), "--delit", "yes", "--front", "+z", "--no-check"],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    return folder / name
