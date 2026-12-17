"""Synthetic meshes and pictures for the generate-stage tests (and tests/test_flow.py's fake trellis-cli)."""
from __future__ import annotations

import io
import json
import struct

import numpy as np
from PIL import Image


def glb(V: np.ndarray, F: np.ndarray, metallic: float = 1.0, paint: tuple | None = None) -> bytes:
    """A one-node, one-primitive GLB (positions and indices; a base colour so it looks like a source). paint: (which
    colour each vertex has, the colours): a palette as a real base colour texture, one texel a colour."""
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
    if paint is not None:
        which, palette = np.asarray(paint[0]), np.asarray(paint[1], np.uint8)
        uv = np.c_[(which + 0.5) / len(palette), np.full(len(V), 0.5)].astype(np.float32).tobytes()
        pic = png(palette[None])
        for data in (uv, pic):
            J["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)})
            binary += data + b"\0" * (-len(data) % 4)
        J["buffers"][0]["byteLength"] = len(binary)
        J["accessors"].append({"bufferView": 2, "count": len(V), "type": "VEC2", "componentType": 5126})
        J["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"] = 2
        J["images"], J["textures"] = [{"bufferView": 3, "mimeType": "image/png"}], [{"source": 0}]
        J["materials"][0]["pbrMetallicRoughness"].update(baseColorFactor=[1, 1, 1, 1], baseColorTexture={"index": 0})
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


def long_animal() -> tuple[np.ndarray, np.ndarray]:
    """A long four-box animal facing +Z: body, a tall neck and head at the +Z end, a low tail at the -Z end, two legs."""
    return join(box((0.3, 0.3, 0.9), (0, 0.45, 0)), box((0.14, 0.45, 0.14), (0, 0.75, 0.4)), box((0.1, 0.1, 0.25), (0, 0.95, 0.5)),
                box((0.05, 0.08, 0.3), (0, 0.5, -0.55)), box((0.08, 0.32, 0.08), (0.09, 0.16, 0)), box((0.08, 0.32, 0.08), (-0.09, 0.16, 0)))


CREAM, DARK, RED, PLAIN = (205, 190, 165), (140, 110, 90), (200, 30, 40), (120, 90, 60)


def animal_paint(V: np.ndarray) -> tuple:
    """long_animal's colours for glb(): cream, the rear half of the body and the tail dark, the head red."""
    part = np.arange(len(V)) // (len(V) // 6)
    return np.select([part == 2, part == 3, (part == 0) & (V[:, 2] < 0)], [2, 1, 1], 0), (CREAM, DARK, RED)


def animal_view(view: str, size=160, plain=False) -> np.ndarray:
    """long_animal drawn by hand from its description, not by any projection code: RGBA, the head toward the picture's
    right edge in the `right` view and toward its left edge in the `left` view (docs/generator.md section 8). plain: one
    colour all over."""
    px = np.zeros((size, size, 4), np.uint8)

    def rect(x0, x1, y0, y1, colour):  # metres; x to the picture's right from the middle, y up from the ground
        k = size / 1.6
        px[int(size - 8 - y1 * k):int(size - 8 - y0 * k), int(size / 2 + x0 * k):int(size / 2 + x1 * k)] = (*(PLAIN if plain else colour), 255)
    if view in ("front", "back"):
        rect(-0.07, 0.07, 0.5, 0.98, CREAM)
        rect(-0.13, -0.05, 0, 0.35, CREAM)
        rect(0.05, 0.13, 0, 0.35, CREAM)
        rect(-0.15, 0.15, 0.3, 0.6, CREAM if view == "front" else DARK)
        if view == "front":
            rect(-0.07, 0.07, 0.5, 0.98, CREAM)
            rect(-0.05, 0.05, 0.9, 1.0, RED)
        else:
            rect(-0.05, 0.05, 0.98, 1.0, RED)
            rect(-0.025, 0.025, 0.46, 0.54, DARK)
        return px
    for r in ((-0.45, 0, 0.3, 0.6, DARK), (0, 0.45, 0.3, 0.6, CREAM), (0.33, 0.47, 0.5, 0.98, CREAM), (0.37, 0.62, 0.9, 1.0, RED),
              (-0.7, -0.4, 0.46, 0.54, DARK), (-0.04, 0.04, 0, 0.35, CREAM)):
        rect(*r)
    return px if view == "right" else px[:, ::-1]


# block-built props: every one has a slab with far more than 3% of its surface, and none of them is broken ------------------------
def _legs(x, z, h, t):
    return [box((t, h, t), (sx * x, h / 2, sz * z)) for sx in (-1, 1) for sz in (-1, 1)]


def chair():
    return join(box((.45, .05, .45), (0, .45, 0)), box((.45, .5, .05), (0, .72, -.2)), *_legs(.2, .2, .45, .05))


def table():
    return join(box((1.2, .05, .7), (0, .75, 0)), *_legs(.55, .3, .75, .06))


def thin_table():
    return join(box((1.2, .008, .7), (0, .75, 0)), *_legs(.5, .25, .75, .06), box((1.0, .1, .008), (0, .68, 0)))


def cart():
    sides = [box((.05, .35, 1.4), (x, .7, 0)) for x in (-.4, .4)] + [box((.8, .35, .05), (0, .7, z)) for z in (-.7, .7)]
    wheels = [box((.06, .7, .7), (x, .35, 0)) for x in (-.5, .5)]
    return join(box((.8, .05, 1.4), (0, .5, 0)), *sides, *wheels, *[box((.05, .05, .9), (x, .5, 1.1)) for x in (-.3, .3)])


def house():
    return join(box((2, 1.5, 2.5), (0, .75, 0)), box((2.4, .1, 2.9), (0, 1.55, 0)), box((1.2, .6, 2.7), (0, 1.9, 0)), box((.3, .9, .3), (.5, 2.2, .6)))


def lantern():
    return join(box((.3, .05, .3), (0, .03, 0)), box((.2, .4, .2), (0, .25, 0)), box((.3, .05, .3), (0, .47, 0)), box((.06, .1, .06), (0, .55, 0)))


def shelf(board=.04):
    return join(*[box((1, board, .35), (0, y, 0)) for y in (.02, .5, 1, 1.5, 1.98)], *[box((board, 2, .35), (x, 1, 0)) for x in (-.5, .5)],
                box((1, 2, .02), (0, 1, -.17)))


def thin_shelf():
    return shelf(.008)


def sign():
    """A thin board fixed across the middle of a post with a deep foot."""
    return join(box((.08, 1.6, .08), (0, .8, 0)), box((.5, .06, .5), (0, .03, 0)), box((.9, .5, .01), (0, 1.2, 0)))


def flag():
    return join(box((.04, 2, .04), (0, 1, 0)), box((.3, .05, .3), (0, .02, 0)), box((.9, .6, .004), (.47, 1.6, 0)))


def sailboat():
    """The sail stands on the hull's middle plane and sticks far out of it."""
    return join(box((.6, .3, 1.8), (0, .15, 0)), box((.06, 2, .06), (0, 1.2, 0)), box((.004, 1.5, 1.2), (0, 1.2, -.2)))


PROPS = (chair, table, thin_table, cart, house, lantern, shelf, thin_shelf, sign, flag, sailboat)


def saw_table():
    """A real part that measures like the fault: a blade on the middle plane, through the body and out of its top."""
    return join(box((.8, .5, .8), (0, .5, 0)), box((.004, .7, .7), (0, .62, 0)), *_legs(.35, .35, .3, .06))


def prop_view(mesh, az: int, size=160) -> np.ndarray:
    """A prop drawn from azimuth az by filling its boxes' rectangles: RGBA, one colour."""
    V = mesh[0]
    x = {0: V[:, 0], 90: -V[:, 2], 180: -V[:, 0], 270: V[:, 2]}[az]
    y, k = V[:, 1], (size - 16) / max(np.ptp(V, axis=0))
    px = np.zeros((size, size, 4), np.uint8)
    n = 6 * 81  # one box
    for i in range(0, len(V), n):
        a, b, c, d = x[i:i + n].min(), x[i:i + n].max(), y[i:i + n].min(), y[i:i + n].max()
        px[int(size - 8 - (d - y.min()) * k):int(np.ceil(size - 8 - (c - y.min()) * k)),
           int(size / 2 + a * k):int(np.ceil(size / 2 + b * k))] = (*PLAIN, 255)
    return px


def one_metre(mesh, size=1.0):
    """A mesh scaled so its longest side is `size`: trellis.cpp fills a 1 m box."""
    V, F = mesh
    return V * (size / np.ptp(V, axis=0).max()), F


def shell(gone=None, size=(1.0, 1.0, 1.0), wall=0.0039, n=160) -> tuple[np.ndarray, np.ndarray]:
    """A round body as trellis.cpp builds one: hollow, an outer skin and an inner one `wall` behind it, closed along the
    edge of every hole. gone(D): which places have no skin, by their directions from the middle (M, 3), +Y up."""
    u, v = np.linspace(0, 2 * np.pi, n + 1), np.linspace(0, np.pi, n // 2 + 1)

    def way(v, u):
        v, u = np.meshgrid(v, u, indexing="ij")
        return np.stack([np.sin(v) * np.cos(u), np.cos(v), np.sin(v) * np.sin(u)], -1)
    D, half = way(v, u), np.array(size) / 2
    V = np.concatenate([(D * half).reshape(-1, 3), (D * (half - wall)).reshape(-1, 3)])
    middle = way((v[1:] + v[:-1]) / 2, (u[1:] + u[:-1]) / 2)
    there = np.ones(middle.shape[:2], bool) if gone is None else ~gone(middle.reshape(-1, 3)).reshape(middle.shape[:2])
    inner, F = D[..., 0].size, []
    for i, j in zip(*np.nonzero(there)):
        a, b, c, d = i * (n + 1) + j, i * (n + 1) + j + 1, (i + 1) * (n + 1) + j + 1, (i + 1) * (n + 1) + j
        F += [[a, b, c], [a, c, d], [inner + a, inner + c, inner + b], [inner + a, inner + d, inner + c]]
        for p, q, open_ in ((b, a, i > 0 and not there[i - 1, j]), (c, b, not there[i, (j + 1) % n]),
                            (d, c, i + 1 < len(there) and not there[i + 1, j]), (a, d, not there[i, j - 1])):
            if open_:
                F += [[p, q, inner + q], [p, inner + q, inner + p]]
    return V[np.unique(F)], np.unique(F, return_inverse=True)[1].reshape(-1, 3)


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
