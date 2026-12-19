"""A synthetic rig on any static master, for the exporters' tests (docs/decisions.md D52): two joints and two clips.

    root (off the origin, as the dog's is)  ->  upper (at the model's middle height)
    every vertex below the middle follows root, above it upper; vertices near the middle are split between both
    clip "Wag":  LINEAR rotation of upper about z, and a translation of upper (it moves, not only turns)
    clip "Hop":  CUBICSPLINE translation of root and STEP scale of upper

Nothing asset-specific; the master is not changed on disk.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from glb import GLB  # noqa: E402


def _add(J: dict, blob: bytearray, a: np.ndarray, ctype: int, kind: str, bounds=False) -> int:
    dt = {5126: "<f4", 5123: "<u2"}[ctype]
    b = np.ascontiguousarray(a, dt).tobytes()
    blob += b"\0" * (-len(blob) % 4)
    J["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(b)})
    blob += b
    x = {"bufferView": len(J["bufferViews"]) - 1, "componentType": ctype, "count": len(a), "type": kind}
    if bounds:
        x["min"] = [float(v) for v in np.asarray(a).reshape(len(a), -1).min(0)]
        x["max"] = [float(v) for v in np.asarray(a).reshape(len(a), -1).max(0)]
    J["accessors"].append(x)
    return len(J["accessors"]) - 1


def rigged_master(master: GLB) -> GLB:
    J = copy.deepcopy(master.J)
    blob = bytearray(master.bin)
    prim = J["meshes"][0]["primitives"][0]
    P = master.accessor(prim["attributes"]["POSITION"]).astype(float)
    lo, hi = P[:, 1].min(), P[:, 1].max()
    mid = (lo + hi) / 2
    root_at = np.array([0.03, 0.0, -0.05])
    upper_at = np.array([0.0, mid, 0.0]) - root_at
    u = np.clip((P[:, 1] - mid) / max(hi - lo, 1e-9) * 8 + 0.5, 0, 1)  # a soft band round the middle
    W = np.zeros((len(P), 4))
    W[:, 0], W[:, 1] = 1 - u, u
    Jn = np.zeros((len(P), 4))
    Jn[:, 1] = 1
    prim["attributes"]["JOINTS_0"] = _add(J, blob, Jn, 5123, "VEC4")
    prim["attributes"]["WEIGHTS_0"] = _add(J, blob, W, 5126, "VEC4")
    mesh_node = next(i for i, n in enumerate(J["nodes"]) if "mesh" in n)
    J["nodes"][mesh_node]["skin"] = 0
    r, up = len(J["nodes"]), len(J["nodes"]) + 1
    J["nodes"] += [{"name": "root", "translation": root_at.tolist(), "children": [up]},
                   {"name": "upper", "translation": upper_at.tolist()}]
    J["scenes"][J.get("scene", 0)]["nodes"].append(r)
    ibm = np.stack([np.eye(4), np.eye(4)])
    ibm[0][:3, 3] = -root_at
    ibm[1][:3, 3] = -(root_at + upper_at)
    J["skins"] = [{"name": "skeleton", "joints": [r, up], "skeleton": r,
                   "inverseBindMatrices": _add(J, blob, ibm.transpose(0, 2, 1).reshape(-1, 16), 5126, "MAT4")}]
    t = np.array([0.0, 0.5, 1.0])
    a = math.radians(30)
    rot = np.array([[0, 0, 0, 1], [0, 0, math.sin(a / 2), math.cos(a / 2)], [0, 0, 0, 1]])
    tr = np.array([upper_at, upper_at + [0.02, 0.01, 0.03], upper_at])
    hop = np.array([[0, 0, 0], root_at, [0, 0.1, 0],  [0, 0, 0], root_at + [0, 0.05, 0], [0, 0, 0],
                    [0, -0.1, 0], root_at, [0, 0, 0]], float)
    sc = np.array([[1, 1, 1], [1.2, 1, 0.8], [1, 1, 1]])
    ti = _add(J, blob, t, 5126, "SCALAR", bounds=True)
    J["animations"] = [
        {"name": "Wag", "extras": {"loop": True, "fps": 30},
         "samplers": [{"input": ti, "output": _add(J, blob, rot, 5126, "VEC4"), "interpolation": "LINEAR"},
                      {"input": ti, "output": _add(J, blob, tr, 5126, "VEC3"), "interpolation": "LINEAR"}],
         "channels": [{"sampler": 0, "target": {"node": up, "path": "rotation"}},
                      {"sampler": 1, "target": {"node": up, "path": "translation"}}]},
        {"name": "Hop",
         "samplers": [{"input": ti, "output": _add(J, blob, hop, 5126, "VEC3"), "interpolation": "CUBICSPLINE"},
                      {"input": ti, "output": _add(J, blob, sc, 5126, "VEC3"), "interpolation": "STEP"}],
         "channels": [{"sampler": 0, "target": {"node": r, "path": "translation"}},
                      {"sampler": 1, "target": {"node": up, "path": "scale"}}]},
    ]
    J["buffers"] = [{"byteLength": len(blob)}]
    return GLB.from_json(J, bytes(blob))


def box_master(tall: float = 0.8) -> GLB:
    """A small made-up static master (a box, 0.5 x tall x 1.0 m, its lowest point 0.1 under the origin), nothing copied."""
    import io

    from PIL import Image
    lo, hi = np.array([-0.25, -0.1, -0.5]), np.array([0.25, tall - 0.1, 0.5])
    P, N, T, UV, I = [], [], [], [], []
    for axis in range(3):
        for side in (0, 1):
            n = np.zeros(3)
            n[axis] = 2 * side - 1
            u = np.roll(np.abs(n), 1)
            v = np.cross(n, u)
            at = len(P)
            for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)):
                c = n / 2 + (a - 0.5) * u + (b - 0.5) * v
                P.append((lo + hi) / 2 + c * (hi - lo))
                N.append(n)
                T.append([*u, 1])
                UV.append([a, b])
            I += [at, at + 1, at + 2, at, at + 2, at + 3]
    chunks = [np.array(x, "<f4").tobytes() for x in (P, N, T, UV)] + [np.array(I, "<u2").tobytes()]
    for colour in ((120, 90, 60), (128, 128, 255), (255, 200, 0), (255, 255, 255)):
        b = io.BytesIO()
        Image.new("RGB", (16, 16), colour).save(b, "PNG")
        chunks.append(b.getvalue())
    views, blob = [], b""
    for c in chunks:
        blob += b"\0" * (-len(blob) % 4)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(c)})
        blob += c
    acc = lambda i, n, t, **k: {"bufferView": i, "componentType": 5126 if i < 4 else 5123, "count": n, "type": t, **k}  # noqa: E731
    J = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TANGENT": 2, "TEXCOORD_0": 3}, "indices": 4,
                                     "material": 0}]}],
         "materials": [{"name": "baked", "normalTexture": {"index": 1}, "occlusionTexture": {"index": 3},
                        "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 2},
                                                 "metallicFactor": 0.0}}],
         "accessors": [acc(0, 24, "VEC3", min=lo.tolist(), max=hi.tolist()), acc(1, 24, "VEC3"), acc(2, 24, "VEC4"),
                       acc(3, 24, "VEC2"), acc(4, 36, "SCALAR")],
         "bufferViews": views, "buffers": [{"byteLength": len(blob)}],
         "images": [{"bufferView": 5 + i, "mimeType": "image/png"} for i in range(4)],
         "samplers": [{"magFilter": 9728, "minFilter": 9728, "wrapS": 33071, "wrapT": 33071}],
         "textures": [{"sampler": 0, "source": i} for i in range(4)]}
    return GLB.from_json(J, blob)


def unweighted_root(g: GLB) -> GLB:
    """The same rig with every vertex on `upper`: its root moves nothing (as the dog's), so it can be moved to the origin."""
    J = copy.deepcopy(g.J)
    blob = bytearray(g.bin)
    prim = J["meshes"][0]["primitives"][0]
    n = J["accessors"][prim["attributes"]["WEIGHTS_0"]]["count"]
    W = np.zeros((n, 4))
    W[:, 1] = 1
    prim["attributes"]["WEIGHTS_0"] = _add(J, blob, W, 5126, "VEC4")
    J["buffers"] = [{"byteLength": len(blob)}]
    return GLB.from_json(J, bytes(blob))


def rigged_asset(src: Path, out: Path, stem: str = "thing", root_weighted: bool = True) -> Path:
    """A copy of an export folder (master.glb + asset.json) whose master is rigged with the two joints and two clips."""
    out.mkdir(parents=True, exist_ok=True)
    g = rigged_master(GLB.load(src / "master.glb"))
    data = (g if root_weighted else unweighted_root(g)).to_bytes()
    (out / "master.glb").write_bytes(data)
    meta = json.loads((src / "asset.json").read_text())
    meta["master"] = {**meta["master"], "file": "master.glb", "sha256": hashlib.sha256(data).hexdigest(),
                      "bytes": len(data)}
    meta["rig"] = {"skins": 1, "joints": 2, "clips": ["Wag", "Hop"]}
    meta["static"] = False
    meta["stem"] = stem
    (out / "asset.json").write_text(json.dumps(meta))
    return out


def turned_root(g: GLB) -> GLB:
    """The same rig with clip "Wag" also turning the root about y (as an edit that keys the root bone writes)."""
    J = copy.deepcopy(g.J)
    blob = bytearray(g.bin)
    root = J["skins"][0]["skeleton"]
    wag = next(a for a in J["animations"] if a["name"] == "Wag")
    a = math.radians(20)
    rot = np.array([[0, 0, 0, 1], [0, math.sin(a / 2), 0, math.cos(a / 2)], [0, 0, 0, 1]])
    wag["samplers"].append({"input": wag["samplers"][0]["input"], "output": _add(J, blob, rot, 5126, "VEC4"),
                            "interpolation": "LINEAR"})
    wag["channels"].append({"sampler": len(wag["samplers"]) - 1, "target": {"node": root, "path": "rotation"}})
    J["buffers"] = [{"byteLength": len(blob)}]
    return GLB.from_json(J, bytes(blob))
