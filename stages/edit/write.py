"""Write the skinned, animated GLB: the master's own mesh, material and textures kept byte for byte, plus JOINTS_0 and
WEIGHTS_0 on its corners (where the step cut the surface, cut.py, the mesh's corners are written again: the file's
own corners as they were, then the added ones, each a copy of a file corner with its own position, and normal and
texture point where the cut gave one; material and textures stay byte for byte), one node per bone (translation only: every rest turn is zero), a skin, and one animation
per clip (a rotation track per bone, the hips' translation, linear keys, each clip's extras in its own "extras")."""
from __future__ import annotations

import json

import numpy as np

from glb import GLB
from motion import Clip
from skeleton import Skeleton


def write(g: GLB, sk: Skeleton, corner_weights: np.ndarray, clips: list[Clip], path, extras: dict | None = None,
          mesh=None) -> bytes:
    J = json.loads(json.dumps(g.J))
    blob = bytearray(g.bin)

    def add(arr: np.ndarray, ctype: int, typ: str, target: int | None = None, minmax: bool = False) -> int:
        nonlocal blob
        blob += b"\0" * (-len(blob) % 4)
        data = np.ascontiguousarray(arr).tobytes()
        view = {"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)}
        if target:
            view["target"] = target
        blob += data
        J.setdefault("bufferViews", []).append(view)
        acc = {"bufferView": len(J["bufferViews"]) - 1, "componentType": ctype, "count": int(len(arr)), "type": typ}
        if minmax:
            flat = np.asarray(arr, float).reshape(len(arr), -1)
            acc["min"], acc["max"] = flat.min(0).tolist(), flat.max(0).tolist()
        J.setdefault("accessors", []).append(acc)
        return len(J["accessors"]) - 1

    W = corner_weights
    order = np.argsort(-W, 1)[:, :4]
    ww = np.take_along_axis(W, order, 1)
    ww = ww / ww.sum(1, keepdims=True)
    jj = np.where(ww > 0, order, 0).astype(np.uint16)
    # the skin's joint list is every bone but root; JOINTS_0 counts in that list
    bones = [j for j in range(len(sk.names)) if sk.deform[j]]
    slot = {j: k for k, j in enumerate(bones)}
    jj = np.vectorize(lambda j: slot.get(int(j), 0))(jj).astype(np.uint16)
    mesh_node = next(i for i, n in enumerate(J["nodes"]) if "mesh" in n)
    prim = J["meshes"][J["nodes"][mesh_node]["mesh"]]["primitives"][0]
    if mesh is not None and mesh.src is not None:
        # the cut mesh: every attribute again, over the file's corners then the added ones
        for att, ai in list(prim["attributes"].items()):
            old = g.accessor(ai)
            acc = g.J["accessors"][ai]
            data = np.asarray(old)[mesh.src].astype(old.dtype)
            if att == "POSITION":
                data = mesh.P.astype(np.float32)
            elif att == "NORMAL":
                o = ~np.isnan(mesh.nrm[:, 0])
                data[o] = mesh.nrm[o]
            elif att == "TEXCOORD_0":
                o = ~np.isnan(mesh.uv[:, 0])
                data[o] = mesh.uv[o]
            ctype = acc["componentType"]
            prim["attributes"][att] = add(data, ctype, acc["type"], 34962, minmax=att == "POSITION")
            if acc.get("normalized"):
                J["accessors"][-1]["normalized"] = True
        idx = mesh.F.astype(np.uint32).ravel()
        prim["indices"] = add(idx, 5125, "SCALAR", 34963)
    prim["attributes"]["JOINTS_0"] = add(jj, 5123, "VEC4", 34962)
    prim["attributes"]["WEIGHTS_0"] = add(ww.astype(np.float32), 5126, "VEC4", 34962)
    base = len(J["nodes"])
    off = sk.local_offsets()
    for j, n in enumerate(sk.names):
        node = {"name": n, "translation": [float(x) for x in off[j]]}
        kids = [base + c for c, p in enumerate(sk.parent) if p == j]
        if kids:
            node["children"] = kids
        J["nodes"].append(node)
    ibm = np.zeros((len(bones), 16), np.float32)
    for k, j in enumerate(bones):
        M = np.eye(4)
        M[:3, 3] = -sk.pos[j]
        ibm[k] = M.T.ravel()
    J["skins"] = [{"name": "skeleton", "joints": [base + j for j in bones], "skeleton": base,
                   "inverseBindMatrices": add(ibm, 5126, "MAT4")}]
    J["nodes"][mesh_node]["skin"] = 0
    scene = J["scenes"][J.get("scene", 0)]
    scene["nodes"] = [r for r in scene["nodes"] if r == mesh_node or r < base] + [base]
    hj = sk.ix("hips")
    anims = []
    for c in clips:
        times = add((np.arange(len(c.local)) / c.fps).astype(np.float32), 5126, "SCALAR", minmax=True)
        samplers, channels = [], []
        for j in bones:
            q = c.local[:, j].astype(np.float32)
            if np.allclose(q, [0, 0, 0, 1], atol=1e-7) and j != hj:
                continue
            samplers.append({"input": times, "output": add(q, 5126, "VEC4"), "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": base + j, "path": "rotation"}})
        samplers.append({"input": times, "output": add(c.hips_t.astype(np.float32), 5126, "VEC3"), "interpolation": "LINEAR"})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": base + hj, "path": "translation"}})
        anims.append({"name": c.name, "samplers": samplers, "channels": channels, "extras": c.extras})
    J["animations"] = anims
    if extras:
        J.setdefault("extras", {})["pipeline_animate"] = extras
    J["buffers"][0]["byteLength"] = len(blob)
    out = GLB(json.dumps(J, separators=(",", ":")).encode(), bytes(blob), J).to_bytes()
    with open(path, "wb") as f:
        f.write(out)
    return out
