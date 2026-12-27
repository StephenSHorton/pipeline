"""Write the session's model as a master GLB and its asset.json (docs/edit-worker.md, `save`).

Built from write.py (the animate work's writer, which kept the master's material and textures byte for byte and
appended the skin and clips after the old buffer). This one writes a new, compact file instead: only what the model
uses, so check_master's no_dense and no_extra_bytes pass. In it:

  - the mesh with one corner per triangle corner (as a master has them): POSITION (with its min and max), NORMAL,
    TEXCOORD_0, TANGENT (from the MikkTSpace library when PIPELINE_MIKK names one, so the check's comparison holds;
    else the model's own), any other attribute the opened file had, by the corner it was copied from;
  - the opened file's material, textures, samplers and images, each image's bytes exactly as they were, except the
    maps a paint wrote (D49), written again from the session's pixels as PNG in the image's own mode;
  - when skinned: one node per bone (translation only, every rest turn zero, as write.py made them), a skin over every
    bone, JOINTS_0 and WEIGHTS_0 (four bones a corner at most, summing to one), and one animation per clip, sampled
    on its frames with LINEAR keys, its extras saying loop, fps and frames.
No model, CPU only.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

import paths  # noqa: F401
from glb import GLB  # noqa: E402
import clips as CL  # noqa: E402
import tangents as TG  # noqa: E402
from model import Model, Refused  # noqa: E402

ARRAY, ELEMENT = 34962, 34963


class Writer:
    def __init__(self):
        self.blob = bytearray()
        self.views: list[dict] = []
        self.accessors: list[dict] = []

    def view(self, data: bytes, target: int | None = None) -> int:
        self.blob += b"\0" * (-len(self.blob) % 4)
        v = {"buffer": 0, "byteOffset": len(self.blob), "byteLength": len(data)}
        if target:
            v["target"] = target
        self.blob += data
        self.views.append(v)
        return len(self.views) - 1

    def accessor(self, arr: np.ndarray, ctype: int, typ: str, target: int | None = None, minmax: bool = False,
                 normalized: bool = False) -> int:
        arr = np.ascontiguousarray(arr)
        acc = {"bufferView": self.view(arr.tobytes(), target), "componentType": ctype, "count": int(len(arr)), "type": typ}
        if normalized:
            acc["normalized"] = True
        if minmax:
            flat = np.asarray(arr, float).reshape(len(arr), -1)
            acc["min"], acc["max"] = flat.min(0).tolist(), flat.max(0).tolist()
        self.accessors.append(acc)
        return len(self.accessors) - 1


def _weights4(W: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The four largest weights of each corner (zero columns added for a skeleton of fewer than four bones), summing
    to one, and their bones."""
    if W.shape[1] < 4:
        W = np.pad(W, ((0, 0), (0, 4 - W.shape[1])))
    order = np.argsort(-W, 1, kind="stable")[:, :4]
    ww = np.take_along_axis(W, order, 1)
    ww = np.where(ww > 1e-6, ww, 0.0)
    ww = ww / np.maximum(ww.sum(1, keepdims=True), 1e-12)
    jj = np.where(ww > 0, order, 0).astype(np.uint16)
    return jj, ww.astype(np.float32)


def glb_bytes(m: Model, clip_names: list[str] | None = None) -> bytes:
    """The model as a compact GLB. clip_names: only these clips (check_motion writes one at a time); None: all."""
    g = m.g
    J0 = g.J
    w = Writer()
    F = m.F
    corners = F.ravel()                              # one corner per triangle corner
    P = m.P[corners]
    N = m.A["NORMAL"][corners]
    N = N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
    UV = m.A["TEXCOORD_0"][corners]
    Fn = np.arange(len(corners)).reshape(-1, 3)
    tan = TG.mikk(P, Fn, N, UV)
    if tan is None:
        tan = m.A["TANGENT"][corners]
    node_i = next(i for i, n in enumerate(J0["nodes"]) if "mesh" in n)
    prim0 = J0["meshes"][J0["nodes"][node_i]["mesh"]]["primitives"][0]
    att = {"POSITION": w.accessor(P.astype(np.float32), 5126, "VEC3", ARRAY, minmax=True),
           "NORMAL": w.accessor(N.astype(np.float32), 5126, "VEC3", ARRAY),
           "TEXCOORD_0": w.accessor(UV.astype(np.float32), 5126, "VEC2", ARRAY),
           "TANGENT": w.accessor(tan.astype(np.float32), 5126, "VEC4", ARRAY)}
    for name, ai in prim0["attributes"].items():
        if name in att or name in ("JOINTS_0", "WEIGHTS_0"):
            continue
        acc = J0["accessors"][ai]
        old = g.accessor(ai)
        att[name] = w.accessor(old[m.src[corners]].astype(old.dtype), acc["componentType"], acc["type"], ARRAY,
                               normalized=bool(acc.get("normalized")))
    skinned = m.W is not None and bool(m.bones)
    if skinned:
        jj, ww = _weights4(m.W[corners])
        att["JOINTS_0"] = w.accessor(jj, 5123, "VEC4", ARRAY)
        att["WEIGHTS_0"] = w.accessor(ww, 5126, "VEC4", ARRAY)
    ctype = 5125 if len(corners) > 65535 else 5123
    idx = w.accessor(Fn.ravel().astype(np.uint32 if ctype == 5125 else np.uint16), ctype, "SCALAR", ELEMENT)
    prim = {"attributes": dict(sorted(att.items())), "indices": idx, "mode": 4}
    if "material" in prim0:
        prim["material"] = 0
    if prim0.get("extras"):
        prim["extras"] = prim0["extras"]

    # material, textures, samplers, images: the image bytes as they were
    J = {"asset": copy.deepcopy(J0.get("asset", {"version": "2.0"}))}
    J["asset"]["version"] = "2.0"
    for k in ("extensionsUsed", "extras"):
        if k in J0:
            J[k] = copy.deepcopy(J0[k])
    if J0.get("materials"):
        J["materials"] = [copy.deepcopy(J0["materials"][prim0.get("material", 0)])]
    if J0.get("textures"):
        J["textures"] = copy.deepcopy(J0["textures"])
        J["samplers"] = copy.deepcopy(J0.get("samplers", []))
        J["images"] = []
        painted = changed_images(m)
        for i, im in enumerate(J0.get("images", [])):
            im = copy.deepcopy(im)
            if i in painted:          # a map a paint wrote (D49): its pixels as PNG, in the opened image's own mode
                im["bufferView"] = w.view(painted[i])
                im["mimeType"] = "image/png"
            elif "bufferView" in im:
                im["bufferView"] = w.view(g.view_bytes(im["bufferView"]))
            J["images"].append(im)
        if not J["samplers"]:
            J.pop("samplers")
    mesh_node = {k: copy.deepcopy(v) for k, v in J0["nodes"][node_i].items() if k not in ("children", "skin")}
    mesh_node["mesh"] = 0
    mesh = {k: copy.deepcopy(v) for k, v in J0["meshes"][J0["nodes"][node_i]["mesh"]].items() if k != "primitives"}
    mesh["primitives"] = [prim]
    J["meshes"] = [mesh]
    J["nodes"] = [mesh_node]
    roots = [0]
    if skinned:
        names = m.bone_names()
        base = 1
        heads = np.array([b["head"] for b in m.bones], float)
        par = [names.index(b["parent"]) if b["parent"] else -1 for b in m.bones]
        for j, b in enumerate(m.bones):
            off = heads[j] - (heads[par[j]] if par[j] >= 0 else 0)
            node = {"name": b["name"], "translation": [float(x) for x in off]}
            kids = [base + c for c, p in enumerate(par) if p == j]
            if kids:
                node["children"] = kids
            J["nodes"].append(node)
        roots += [base + j for j, p in enumerate(par) if p < 0]
        ibm = np.zeros((len(m.bones), 16), np.float32)
        for j in range(len(m.bones)):
            M = np.eye(4)
            M[:3, 3] = -heads[j]
            ibm[j] = M.T.ravel()
        skin = {"name": "skeleton", "joints": [base + j for j in range(len(m.bones))],
                "inverseBindMatrices": w.accessor(ibm, 5126, "MAT4")}
        top = [base + j for j, p in enumerate(par) if p < 0]
        if len(top) == 1:
            skin["skeleton"] = top[0]
        J["skins"] = [skin]
        J["nodes"][0]["skin"] = 0
        anims = []
        for c in m.clips:
            if clip_names is not None and c["name"] not in clip_names:
                continue
            times, rot, trans = CL.sample(m, c)
            tacc = w.accessor(times.astype(np.float32)[:, None], 5126, "SCALAR", minmax=True)
            samplers, channels = [], []
            for j, b in enumerate(m.bones):
                keyed = c["channels"].get(b["name"], {})
                if any(ch in keyed for ch in ("rx", "ry", "rz")):
                    samplers.append({"input": tacc, "output": w.accessor(rot[:, j].astype(np.float32), 5126, "VEC4"),
                                     "interpolation": "LINEAR"})
                    channels.append({"sampler": len(samplers) - 1, "target": {"node": base + j, "path": "rotation"}})
                if any(ch in keyed for ch in ("x", "y", "z")):
                    samplers.append({"input": tacc, "output": w.accessor(trans[:, j].astype(np.float32), 5126, "VEC3"),
                                     "interpolation": "LINEAR"})
                    channels.append({"sampler": len(samplers) - 1, "target": {"node": base + j, "path": "translation"}})
            if not channels:
                raise Refused(f"the clip {c['name']!r} has no keys yet: key it with keys, or the file could not hold it",
                              m.clip_names())
            anims.append({"name": c["name"], "samplers": samplers, "channels": channels,
                          "extras": {"loop": bool(c["loop"]), "fps": int(c["fps"]), "frames": int(len(times) - 1),
                                     "seconds": float(c["seconds"]), "locomotion": c.get("locomotion", "stationary"),
                                     "speed_m_per_s": float(c.get("speed_m_per_s", 0.0)),
                                     "made_by": "edit session keys"}})
        if anims:
            J["animations"] = anims
    J["scene"] = 0
    J["scenes"] = [{"nodes": roots}]
    J["accessors"] = w.accessors
    J["bufferViews"] = w.views
    w.blob += b"\0" * (-len(w.blob) % 4)
    J["buffers"] = [{"byteLength": len(w.blob)}]
    text = json.dumps(J, separators=(",", ":")).encode()
    return GLB(text, bytes(w.blob), J).to_bytes()


def _unchanged(m: Model) -> str:
    kept = [k for k in m.maps if k not in m.maps_changed]
    if not m.maps_changed:
        maps = "every texture's PNG bytes"
    elif kept:
        maps = "the PNG bytes of the " + ", ".join(kept) + (" map" if len(kept) == 1 else " maps")
    else:
        maps = "the texture sizes (every map was written again by a paint: maps_changed)"
    return f"material, samplers and {maps}; the mesh, skin and clips are the edit session's"


def changed_images(m: Model) -> dict[int, bytes]:
    """image index -> PNG bytes for each image a changed map (m.maps_changed) is drawn from, in the image's own mode
    (RGB stays RGB). Every other image keeps its bytes exactly."""
    import io
    from glb import material_maps
    from PIL import Image
    if not m.maps_changed:
        return {}
    J0 = m.g.J
    mat = (J0.get("materials") or [{}])[0]
    out = {}
    for name, info in material_maps(mat).items():
        if name not in m.maps_changed:
            continue
        i = J0["textures"][info["index"]]["source"]
        mode = "RGBA"
        if "bufferView" in J0["images"][i]:
            mode = Image.open(io.BytesIO(m.g.view_bytes(J0["images"][i]["bufferView"]))).mode
        b = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(m.tex[name])).convert(mode if mode in ("RGB", "RGBA", "L", "LA") else "RGBA").save(b, "PNG")
        out[i] = b.getvalue()
    return out


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def asset_doc(m: Model, data: bytes) -> dict:
    """asset.json for the new master: the opened one (or master.py's, with none) with the fields that follow the
    file brought up to date, named as master.py names them."""
    import master as MP   # stages/export/master/master.py
    g = GLB.read(data)
    S = MP.load_settings(None)
    opened = Path(m.meta["master"])
    old = opened.read_bytes()
    aj = m.meta.get("asset_json")
    if aj and Path(aj).is_file():
        doc = json.loads(Path(aj).read_text())
    else:
        doc = {"format": MP.FORMAT, "version": MP.VERSION, "stem": m.meta.get("stem"), "made": MP.made_time(),
               "source": S.get("source"), "licence": S.get("licence"), "author": S.get("author"),
               "files": {MP.MASTER: "the engine-neutral master GLB (" + MP.CONTRACT + ")", MP.MANIFEST: "this file"},
               **MP.describe(data, S, None, {"delit": None, "note": "not stated: the opened version had no asset.json"}, S["front"]),
               "engines": {}}
    doc.setdefault("master", {})
    doc["master"].update({"file": MP.MASTER, "bytes": len(data), "sha256": sha(data),
                          "from": {"path": opened.name, "bytes": len(old), "sha256": sha(old)},
                          "changes": [], "proof": None,
                          "unchanged": _unchanged(m),
                          "maps_changed": list(m.maps_changed)})
    J = g.J
    prim = J["meshes"][0]["primitives"][0]
    P = g.accessor(prim["attributes"]["POSITION"]).astype(float)
    lo, hi = P.min(0), P.max(0)
    doc["size_m"] = dict(zip("xyz", MP.r(hi - lo)))
    doc["bounds_m"] = {"min": MP.r(lo), "max": MP.r(hi)}
    mesh = dict(doc.get("mesh") or {})
    mesh.update({"meshes": 1, "primitives": 1, "triangles": int(J["accessors"][prim["indices"]]["count"] // 3),
                 "vertices": int(len(P)), "attributes": sorted(prim["attributes"])})
    doc["mesh"] = mesh
    skins = J.get("skins", [])
    doc["rig"] = ({"skins": len(skins), "joints": sum(len(s.get("joints", [])) for s in skins),
                   "clips": [a.get("name") for a in J.get("animations", [])]} if skins else None)
    doc["static"] = not skins
    doc["collider"] = MP.collider(P, int(S["collider_hull_points"]))
    doc["engines"] = {}
    return doc


def save(m: Model, folder: Path) -> dict:
    """Write folder/master.glb and folder/asset.json. Refused (nothing written) when the model cannot be saved."""
    if m.bones and m.W is None:
        raise Refused("the model has a skeleton but no weights: skin_auto (or weights) first, or undo the bones")
    if m.W is not None and m.bones:
        bad = int((m.W[np.unique(m.F)].sum(1) < 0.5).sum())
        if bad:
            raise Refused(f"{bad} corners carry no bone weight: skin_auto weights every corner")
        if not m.clips:
            raise Refused("a rigged master needs at least one clip (check_master's rig check): add one with clip and keys")
    data = glb_bytes(m)
    doc = asset_doc(m, data)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "master.glb").write_bytes(data)
    (folder / "asset.json").write_text(json.dumps(doc, indent=2) + "\n")
    return {"files": ["master.glb", "asset.json"], "rigged": doc["rig"] is not None,
            "clips": doc["rig"]["clips"] if doc["rig"] else [], "bytes": len(data)}


def drawn(folder: Path) -> bytes:
    """A session's model folder (model/ or a snapshot) as a GLB to look at (the app's `present`, D58), also half way
    through an edit: a clip with no keys yet is left out, and a skeleton with no weights yet stays out of the file."""
    m = Model.load(folder)
    keyed = [c["name"] for c in m.clips if any(c["channels"].values())]
    return glb_bytes(m, keyed)


def main(argv: list[str]) -> int:
    """pack.py --glb <model folder> <out.glb> [<model folder> <out.glb> ...]: one JSON line per model, {"ok"} or
    {"ok": false, "error"}. Reads the folders, writes only the files named."""
    if len(argv) < 3 or argv[0] != "--glb" or len(argv) % 2 == 0:
        print(main.__doc__, file=sys.stderr)
        return 2
    for folder, out in zip(argv[1::2], argv[2::2]):
        try:
            Path(out).write_bytes(drawn(Path(folder)))
            print(json.dumps({"ok": True}), flush=True)
        except Refused as e:
            print(json.dumps({"ok": False, "error": str(e)}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
