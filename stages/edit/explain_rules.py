"""The rules of a presentation that explains itself (docs/decisions.md D79) that explain.py and the viewer share: which triangles
are the skin and in what order, a heat file's bytes, how strongly a value is drawn, how paint fades. The numbers (scales, colours,
limits) are app/explain.json's. app/src/kit/presentation/explain/rules.ts and order.ts have the same functions by the same names;
tests/explain_rules.json holds both to one answer.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

import paths  # noqa: F401
from glb import GLBError  # noqa: E402

TABLE = json.loads((Path(__file__).resolve().parents[2] / "app/explain.json").read_text())
KIND, COLOURS, LIMITS = TABLE["kinds"], TABLE["colours"], TABLE["limits"]


def skin_primitives(J: dict) -> list[tuple[int, int, int]]:
    """(node, primitive, triangles) of the skin, in the order a heat file numbers its triangles (`skinOf` in order.ts): the
    scene's nodes, parents before children, a mesh's primitives in the file's order, left out where the mesh says a `region` (inside
    parts, a skin's pieces, cut faces: D61, D64) unless every one does."""
    nodes, all_ = J.get("nodes", []), []
    scenes = J.get("scenes") or [{"nodes": []}]
    stack = list(reversed(scenes[J.get("scene", 0)].get("nodes", [])))
    while stack:
        i = stack.pop()
        n = nodes[i]
        if "mesh" in n:
            mesh = J["meshes"][n["mesh"]]
            prims = mesh["primitives"]
            region = "region" in mesh.get("extras", {}) or (len(prims) == 1 and "region" in n.get("extras", {}))
            for k, p in enumerate(prims):
                mode = p.get("mode", 4)
                if mode < 4:            # points and lines are no surface
                    continue
                if mode > 4:
                    raise GLBError("its triangles are in strips or fans; save it as plain triangles")
                a = J["accessors"][p["indices"] if "indices" in p else p["attributes"]["POSITION"]]
                all_.append((region, (i, k, a["count"] // 3)))
        stack += reversed(n.get("children", []))
    return [x for region, x in all_ if not region] or [x for _, x in all_]


def encode(kind: str, x) -> np.ndarray:
    """Values in the kind's unit as a heat file's bytes. nan (nothing measured there) is nothing to show."""
    k = KIND[kind]
    x = np.asarray(x, float)
    if k["signed"]:
        v = np.log(np.maximum(np.nan_to_num(x, nan=1.0), 1e-9)) / np.log(k["full"])
        return (128 + np.floor(127 * np.clip(v, -1, 1) + 0.5)).astype(np.uint8)
    return np.floor(255 * np.clip(np.nan_to_num(x, nan=0.0) / k["full"], 0, 1) + 0.5).astype(np.uint8)


def far(kind: str, x) -> np.ndarray:
    """How far values are from nothing to show: what `worst` is the most of."""
    x = np.asarray(x, float)
    return np.abs(np.log(np.maximum(x, 1e-9))) if KIND[kind]["signed"] else x


def heat_bytes(values: dict[str, np.ndarray]) -> bytes:
    """A heat file (the format is in rules.ts, `HeatFile`) of kind -> (moments, triangles) values; its last rows are made here."""
    moments, triangles = next(iter(values.values())).shape
    names = [k for k in KIND if k in values]
    out = [struct.pack("<4s4I", b"PHEA", 1, triangles, moments, len(names)), bytes(KIND[k]["code"] for k in names).ljust(12, b"\0")]
    for k in names:
        x = np.nan_to_num(values[k], nan=1.0 if KIND[k]["signed"] else 0.0)
        worst = np.take_along_axis(x, far(k, x).argmax(0)[None], 0)
        out.append(encode(k, np.r_[x, worst]).tobytes())
    return b"".join(out)


def past_full(values: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """What the bytes of `heat_bytes` leave out: `<kind>_i`, where in the plane a value is at an end of its scale, and `<kind>_v`, the value."""
    out = {}
    for k, x in values.items():
        x = np.nan_to_num(x, nan=1.0 if KIND[k]["signed"] else 0.0)
        x = np.r_[x, np.take_along_axis(x, far(k, x).argmax(0)[None], 0)].ravel()
        i = np.flatnonzero(far(k, x) >= far(k, KIND[k]["full"]))
        out |= {f"{k}_i": i.astype(np.uint32), f"{k}_v": x[i].astype(np.float32)}
    return out


def read_heat(data: bytes) -> tuple[int, int, dict[str, np.ndarray]]:
    """(triangles, moments, kind -> (moments + 1, triangles) bytes)."""
    magic, version, triangles, moments, count = struct.unpack_from("<4s4I", data)
    if magic != b"PHEA" or version != 1:
        raise ValueError("this is not a heat file")
    size = triangles * (moments + 1)
    if len(data) != 32 + size * count:
        raise ValueError("the heat file is cut short")
    name = {k["code"]: n for n, k in KIND.items()}
    return triangles, moments, {name[data[20 + i]]: np.frombuffer(data, np.uint8, size, 32 + size * i).reshape(moments + 1, triangles)
                                for i in range(count) if data[20 + i] in name}


def value_of(kind: str, byte) -> np.ndarray:
    """The value bytes stand for, in the kind's unit; the last step is "this or more"."""
    k = KIND[kind]
    b = np.asarray(byte, float)
    return k["full"] ** (np.maximum(-127, b - 128) / 127) if k["signed"] else b / 255 * k["full"]


def row_of(at: float, moments: int, worst: bool = False) -> int:
    return moments if worst else min(moments - 1, max(0, int(np.floor(at * moments + 1e-6))))


def strength(kind: str, byte) -> np.ndarray:
    """How strongly bytes are drawn: 0 not at all, 1 full, under 0 squashed."""
    k = KIND[kind]
    b = np.asarray(byte, float)
    x = (b - 128) / 127 if k["signed"] else b / 255
    start = np.log(k["start"]) / np.log(k["full"]) if k["signed"] else k["start"] / k["full"]
    s = np.minimum(1, (np.abs(x) - start) / (1 - start))
    return np.where(np.abs(x) < start, 0.0, np.sign(x) * np.maximum(s, 1 / 16))


def cover(s) -> np.ndarray:
    s = np.asarray(s, float)
    return np.where(s == 0, 0.0, np.minimum(1, 0.25 + 0.75 * np.abs(s)))


BAYER = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16


def paint_at(d) -> np.ndarray:
    return np.clip((1 - np.asarray(d, float)) / 0.4, 0, 1)
