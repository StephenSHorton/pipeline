"""Synthetic meshes and pictures for the generate-stage tests (and tests/test_flow.py's fake trellis-cli)."""
from __future__ import annotations

import io
import json
import struct

import numpy as np
from PIL import Image


def glb(V: np.ndarray, F: np.ndarray, metallic: float = 1.0) -> bytes:
    """A one-node, one-primitive GLB (positions and indices; a base colour so it looks like a source)."""
    V = np.asarray(V, np.float32)
    I = np.asarray(F, np.uint32).ravel()
    binary = V.tobytes() + I.tobytes()
    J = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(binary)}],
         "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": V.nbytes}, {"buffer": 0, "byteOffset": V.nbytes, "byteLength": I.nbytes}],
         "accessors": [{"bufferView": 0, "count": len(V), "type": "VEC3", "componentType": 5126, "min": V.min(0).tolist(), "max": V.max(0).tolist()},
                       {"bufferView": 1, "count": len(I), "type": "SCALAR", "componentType": 5125}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
         "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.7, 0.6, 1], "metallicFactor": metallic}}],
         "nodes": [{"mesh": 0}], "scenes": [{"nodes": [0]}], "scene": 0}
    text = json.dumps(J, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    binary += b"\0" * (-len(binary) % 4)
    body = struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(binary), 0x004E4942) + binary
    return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body


def box(size=(0.4, 0.5, 0.6), at=(0.0, 0.0, 0.0), n: int = 8) -> tuple[np.ndarray, np.ndarray]:
    """A closed box, each side split n x n so no single face dominates."""
    sx, sy, sz = size
    Vs, Fs = [], []
    for axis in range(3):
        for sign in (-1, 1):
            u, v = [k for k in range(3) if k != axis]
            g = np.linspace(-0.5, 0.5, n + 1)
            uu, vv = np.meshgrid(g, g, indexing="ij")
            P = np.zeros((n + 1, n + 1, 3))
            P[..., axis] = 0.5 * sign
            P[..., u], P[..., v] = uu, vv
            base = sum(len(x) for x in Vs)
            Vs.append(P.reshape(-1, 3))
            for i in range(n):
                for j in range(n):
                    a, b, c, d = (base + i * (n + 1) + j, base + (i + 1) * (n + 1) + j, base + (i + 1) * (n + 1) + j + 1, base + i * (n + 1) + j + 1)
                    Fs += [[a, b, c], [a, c, d]] if sign > 0 else [[a, c, b], [a, d, c]]
    V = np.concatenate(Vs) * np.array(size) + np.array(at)
    return V, np.array(Fs)


def join(*parts) -> tuple[np.ndarray, np.ndarray]:
    Vs, Fs, off = [], [], 0
    for V, F in parts:
        Vs.append(V)
        Fs.append(F + off)
        off += len(V)
    return np.concatenate(Vs), np.concatenate(Fs)


def card(size=(0.5, 0.6), thick=0.001):
    return box((size[0], size[1], thick), n=8)


def plane(size=(0.38, 0.48), z=0.0, n: int = 8):
    """A double-sided square in the XY plane at z (the sheet through the middle)."""
    g = np.linspace(-0.5, 0.5, n + 1)
    uu, vv = np.meshgrid(g, g, indexing="ij")
    V = np.c_[uu.ravel() * size[0], vv.ravel() * size[1], np.full(uu.size, z)]
    F = []
    for i in range(n):
        for j in range(n):
            a, b, c, d = i * (n + 1) + j, (i + 1) * (n + 1) + j, (i + 1) * (n + 1) + j + 1, i * (n + 1) + j + 1
            F += [[a, b, c], [a, c, d], [a, c, b], [a, d, c]]
    return V, np.array(F)


def sphere(r=0.3, n=24):
    th = np.linspace(0, np.pi, n + 1)
    ph = np.linspace(0, 2 * np.pi, 2 * n, endpoint=False)
    V = [[r * np.sin(t) * np.cos(p), r * np.cos(t), r * np.sin(t) * np.sin(p)] for t in th for p in ph]
    F = []
    m = 2 * n
    for i in range(n):
        for j in range(m):
            a, b, c, d = i * m + j, (i + 1) * m + j, (i + 1) * m + (j + 1) % m, i * m + (j + 1) % m
            F += [[a, b, c], [a, c, d]]
    return np.array(V), np.array(F)


def crate(size=(0.6, 0.6, 0.6), wall=0.02):
    """An outer box plus an inner box 'wall' inside it: every big flat face is near the outside."""
    inner = tuple(s - 2 * wall for s in size)
    Vi, Fi = box(inner)
    return join(box(size), (Vi, Fi[:, ::-1]))


def png(px: np.ndarray) -> bytes:
    b = io.BytesIO()
    Image.fromarray(px).save(b, "PNG")
    return b.getvalue()


def fringed_square(size=96, inner=48, soft=6, key=(255, 0, 255), colour=(30, 60, 200), premultiplied=False) -> np.ndarray:
    """A blue square with a soft alpha edge whose colour leans to the key (a keyed cut-out's fringe)."""
    yy, xx = np.mgrid[0:size, 0:size]
    c = size / 2
    d = np.maximum(abs(xx + 0.5 - c), abs(yy + 0.5 - c)) - inner / 2  # <0 inside
    a = np.clip(1 - d / soft, 0, 1)
    a[d < 0] = 1
    t = np.clip(d / soft, 0, 1)[..., None]  # 0 inside the square, toward 1 at the outer fringe
    t = np.where((d > 0)[..., None], np.maximum(t, 0.5), t)  # the soft edge leans to the key from its first pixel
    rgb = np.array(colour) * (1 - t) + np.array(key) * t
    out = np.dstack([rgb, a * 255]).round().clip(0, 255).astype(np.uint8)
    if premultiplied:
        out[..., :3] = (out[..., :3] * (out[..., 3:] / 255)).round().astype(np.uint8)
    return out
