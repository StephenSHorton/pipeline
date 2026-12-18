"""A made-up four-legged animal for the tests: blocks of voxels (trunk, four legs set apart, neck, head with a lower
jaw, two upright ears, a tail held out behind) turned into one closed surface and written as a master-style GLB (one
mesh, +Z front, +Y up, feet on y = 0). No asset from anyone."""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

CELL = 0.025  # metres per voxel


def blocks(hock: bool = True) -> np.ndarray:
    """Occupancy (x, y, z) of a dog-like animal about 1 m long and 0.7 m tall."""
    nx, ny, nz = 12, 30, 44
    g = np.zeros((nx, ny, nz), bool)
    def box(x0, x1, y0, y1, z0, z1):
        g[x0:x1, y0:y1, z0:z1] = True
    box(2, 10, 10, 20, 6, 34)            # trunk
    for x0 in (2, 8):                    # legs: 2 cells wide, a gap of 4 between them
        box(x0, x0 + 2, 0, 10, 29, 32)   # front legs
        if hock:                         # hind legs: the lower part steps back (a hock)
            box(x0, x0 + 2, 4, 10, 8, 11)
            box(x0, x0 + 2, 0, 5, 9, 12)
        else:
            box(x0, x0 + 2, 0, 10, 8, 11)
    box(4, 8, 18, 24, 32, 37)            # neck
    box(3, 9, 22, 27, 35, 42)            # head
    box(4, 8, 20, 22, 37, 43)            # lower jaw / muzzle
    box(3, 5, 27, 30, 35, 37)            # ears
    box(7, 9, 27, 30, 35, 37)
    box(5, 7, 15, 17, 0, 6)              # tail, held out behind
    return g


def surface(g: np.ndarray):
    """The voxels' outside faces as triangles (positions shared within a face only, as a PSX master has them)."""
    P, F = [], []
    nx, ny, nz = g.shape
    pad = np.pad(g, 1)
    for axis in range(3):
        for sgn in (-1, 1):
            nb = np.roll(pad, -sgn, axis)[1:-1, 1:-1, 1:-1]
            faces = np.argwhere(g & ~nb)
            for c in faces:
                o = c.astype(float)
                if sgn > 0:
                    o[axis] += 1
                u, v = [a for a in range(3) if a != axis]
                q = [o.copy() for _ in range(4)]
                q[1][u] += 1; q[2][u] += 1; q[2][v] += 1; q[3][v] += 1
                base = len(P)
                P.extend(q)
                # outward: (u x v) points along +axis for a cyclic u, v
                cyc = (u, v) in ((0, 1), (1, 2), (2, 0))
                out = sgn > 0 if cyc else sgn < 0
                F += ([[base, base + 1, base + 2], [base, base + 2, base + 3]] if out
                      else [[base, base + 2, base + 1], [base, base + 3, base + 2]])
    P = np.array(P) * CELL
    P[:, 0] -= nx * CELL / 2
    P[:, 2] -= nz * CELL / 2
    return P.astype(np.float32), np.array(F, np.uint32)


def write_glb(path: Path, P: np.ndarray, F: np.ndarray, normals: bool = False) -> Path:
    uv = np.zeros((len(P), 2), np.float32)
    parts = [P.tobytes(), uv.tobytes(), F.tobytes()]
    if normals:   # each corner the normal of its face (corners are not shared between faces)
        N = np.zeros_like(P)
        n = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        for k in range(3):
            N[F[:, k]] = n
        parts.append(N.astype(np.float32).tobytes())
    offs, blob = [], b""
    for b in parts:
        offs.append(len(blob))
        blob += b + b"\0" * (-len(b) % 4)
    J = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"name": "mesh", "mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0}]}],
         "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.6, 0.4, 1]}}],
         "buffers": [{"byteLength": len(blob)}],
         "bufferViews": [{"buffer": 0, "byteOffset": offs[0], "byteLength": len(parts[0])},
                         {"buffer": 0, "byteOffset": offs[1], "byteLength": len(parts[1])},
                         {"buffer": 0, "byteOffset": offs[2], "byteLength": len(parts[2])}],
         "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(P), "type": "VEC3",
                        "min": P.min(0).tolist(), "max": P.max(0).tolist()},
                       {"bufferView": 1, "componentType": 5126, "count": len(P), "type": "VEC2"},
                       {"bufferView": 2, "componentType": 5125, "count": int(F.size), "type": "SCALAR"}]}
    if normals:
        J["bufferViews"].append({"buffer": 0, "byteOffset": offs[3], "byteLength": len(parts[3])})
        J["accessors"].append({"bufferView": 3, "componentType": 5126, "count": len(P), "type": "VEC3"})
        J["meshes"][0]["primitives"][0]["attributes"]["NORMAL"] = 3
    text = json.dumps(J).encode()
    text += b" " * (-len(text) % 4)
    body = struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(blob), 0x004E4942) + blob
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)
    return path


def make(path: Path, hock: bool = True, shift_x: float = 0.0, normals: bool = False, hanging_tail: bool = False) -> Path:
    """shift_x moves the whole animal sideways (a mesh need not stand centred on x = 0). normals: write a normal per
    corner (the mouth cut needs them). hanging_tail: instead of the tail held out, a wide tail hanging from the rump
    to near the ground, grown onto the backs of the hind legs (as a generator joins a horse's)."""
    g = blocks(hock)
    if hanging_tail:
        g[5:7, 15:17, 0:6] = False
        g[3:9, 2:16, 5:8] = True
    P, F = surface(g)
    P[:, 0] += shift_x
    return write_glb(path, P, F, normals)
