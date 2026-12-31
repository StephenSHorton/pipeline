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
import inside as IN  # noqa: E402
import wounds as WO  # noqa: E402
import tangents as TG  # noqa: E402
from model import Model, Refused  # noqa: E402

ARRAY, ELEMENT = 34962, 34963
WITH_INSIDE = "with_inside.glb"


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


def inside_meshes(m: Model, w: Writer, J: dict, cut: dict | None = None) -> None:
    """The inside parts (D61) added to the document: a mesh of its own on a node of its own for each region and material,
    on the skin's skeleton, all with the one picture. cut (wounds.py, D64): the parts split at the cut places, then the skin's
    pieces with the skin's own material and the caps."""
    if cut:
        ms, picture = cut["meshes"], cut["picture"]
    else:
        ms, picture = IN.meshes(m.inside), m.inside["picture"]
    import io
    from PIL import Image
    b = io.BytesIO()
    Image.fromarray(picture).convert("RGB").save(b, "PNG")
    for k in ("materials", "textures", "samplers", "images"):
        J.setdefault(k, [])
    J["images"].append({"name": "inside", "bufferView": w.view(b.getvalue()), "mimeType": "image/png"})
    J["samplers"].append({"magFilter": 9728, "minFilter": 9728, "wrapS": 33071, "wrapT": 33071})
    J["textures"].append({"sampler": len(J["samplers"]) - 1, "source": len(J["images"]) - 1})
    tex, mats = len(J["textures"]) - 1, {}
    for x in ms:
        k = x["material"]
        if x.get("kind") == WO.SKIN:
            mats[k] = J["meshes"][0]["primitives"][0].get("material")
        elif k not in mats:
            metal, rough = IN.MATERIALS.get(k, IN.OTHER)
            mats[k] = len(J["materials"])
            J["materials"].append({"name": f"inside_{k}", "pbrMetallicRoughness": {
                "baseColorTexture": {"index": tex}, "metallicFactor": metal, "roughnessFactor": rough}})
        jj, ww = _weights4(x["W"])
        n = len(x["V"])
        ctype = 5125 if n > 65535 else 5123
        att = {"POSITION": w.accessor(x["V"].astype(np.float32), 5126, "VEC3", ARRAY, minmax=True),
               "NORMAL": w.accessor(x["N"].astype(np.float32), 5126, "VEC3", ARRAY),
               "TEXCOORD_0": w.accessor(x["UV"].astype(np.float32), 5126, "VEC2", ARRAY),
               "JOINTS_0": w.accessor(jj, 5123, "VEC4", ARRAY), "WEIGHTS_0": w.accessor(ww, 5126, "VEC4", ARRAY)}
        if "TANGENT" in x:
            att["TANGENT"] = w.accessor(x["TANGENT"].astype(np.float32), 5126, "VEC4", ARRAY)
        idx = w.accessor(np.arange(n, dtype=np.uint32 if ctype == 5125 else np.uint16), ctype, "SCALAR", ELEMENT)
        about = {"region": x["region"], "material": k, "parts": x["parts"], **{y: x[y] for y in ("kind", "piece") if y in x}}
        J["meshes"].append({"name": x["name"], "extras": about,
                            "primitives": [{"attributes": att, "indices": idx, **({} if mats[k] is None else {"material": mats[k]}), "mode": 4}]})
        J["nodes"].append({"name": x["name"], "mesh": len(J["meshes"]) - 1, "skin": 0})
        J["scenes"][0]["nodes"].append(len(J["nodes"]) - 1)


def back_side(m: Model, w: Writer, J: dict) -> None:
    """The skin's back faces as a dark mesh of their own, for a skin that is cut open: a viewer leaves back faces out, and
    from the open side the far half would be nothing but its outline."""
    p = J["meshes"][0]["primitives"][0]
    corners = m.F.ravel()
    N = -m.A["NORMAL"][corners]
    N = N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
    att = {k: v for k, v in p["attributes"].items() if k in ("POSITION", "TEXCOORD_0", "JOINTS_0", "WEIGHTS_0")}
    att["NORMAL"] = w.accessor(N.astype(np.float32), 5126, "VEC3", ARRAY)
    idx = w.accessor(np.arange(len(corners)).reshape(-1, 3)[:, ::-1].ravel().astype(np.uint32), 5125, "SCALAR", ELEMENT)
    old = (J["materials"][p["material"]] if "material" in p else {}).get("pbrMetallicRoughness", {})
    pbr = {"baseColorFactor": [0.12, 0.12, 0.12, 1.0], "metallicFactor": 0.0, "roughnessFactor": 1.0}
    if "baseColorTexture" in old:
        pbr["baseColorTexture"] = old["baseColorTexture"]
    J.setdefault("materials", []).append({"name": "back_side", "pbrMetallicRoughness": pbr})
    J["meshes"].append({"name": "back_side", "primitives": [{"attributes": att, "indices": idx, "mode": 4,
                                                             "material": len(J["materials"]) - 1}]})
    J["nodes"].append({"name": "back_side", "mesh": len(J["meshes"]) - 1, **({"skin": 0} if "skins" in J else {})})
    J["scenes"][0]["nodes"].append(len(J["nodes"]) - 1)


def glb_bytes(m: Model, clip_names: list[str] | None = None, inside: bool = False, opened: bool = False,
              cut: dict | None = None) -> bytes:
    """The model as a compact GLB. clip_names: only these clips (check_motion writes one at a time); None: all. inside: the
    inside parts too, after everything of the skin's (D61); without it they are not in the file in any form. opened: for a file to
    look at only (back_side). cut: what wounds.make gave, in place of the parts whole."""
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
        if "metal" in m.meta:      # a part was said to be metal, or not (D65): the factors are in the map
            J["materials"][0]["pbrMetallicRoughness"].update(zip(("metallicFactor", "roughnessFactor"), m.factors()))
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
                                     **{k: c[k] for k in CL.SAYS if c.get(k) is not None},
                                     "made_by": "edit session keys"}})
        if anims:
            J["animations"] = anims
    J["scene"] = 0
    J["scenes"] = [{"nodes": roots}]
    if inside:
        inside_meshes(m, w, J, cut)
        if opened:
            back_side(m, w, J)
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
    return f"material{' (its metal and roughness factors are now in the map)' if 'metal' in m.meta else ''}, samplers and {maps}; the mesh, skin and clips are the edit session's"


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
    if "metal" in m.meta:          # what is declared metal, which the check holds the map against (D65)
        metal, rough = m.factors()
        doc.setdefault("material", {}).update({"metallicFactor": metal, "roughnessFactor": rough, "metal_share": MP.r(MP.metal_and_roughness(g)["metal_share"])})
        rows = {k: {**v, "metal": False} for k, v in ((doc.get("parts") or {}).get("parts") or {}).items()}
        rows.update({k: {**rows.get(k, {}), **v, "metal": True} for k, v in m.meta["metal"].items()})
        doc["parts"] = {"from": "an edit session's metal", **(doc.get("parts") or {}), "parts": rows}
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


def save(m: Model, folder: Path, inside: bool = False) -> dict:
    """Write folder/master.glb and folder/asset.json. Refused (nothing written) when the model cannot be saved. inside
    (D61): also with_inside.glb, the same skin, skeleton and clips with the inside parts and, where a limb can be cut, the skin's
    pieces and the cut faces (wounds.py, D64); the master is the same either way."""
    if inside:
        IN.ready(m, "inside")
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
    files = ["master.glb", "asset.json"]
    if inside:
        cut = WO.make(m)
        cuts = bool(cut and cut["places"])
        both = glb_bytes(m, None, inside=True, cut=cut if cuts else None)
        ms = cut["meshes"] if cuts else IN.meshes(m.inside)
        doc["inside"] = {"file": WITH_INSIDE, "bytes": len(both), "sha256": sha(both), "maker": m.inside["maker"],
                         "triangles": int(sum(len(x["V"]) // 3 for x in ms)),
                         "meshes": [{"name": x["name"], "region": x["region"], "material": x["material"],
                                     "triangles": len(x["V"]) // 3, "parts": x["parts"], **{k: x[k] for k in ("kind", "piece") if k in x}}
                                    for x in ms]}
        if cut:
            doc["inside"]["cuts"] = {"places": cut["places"], "left_out": cut["left_out"], "how": WO.HOW}
        doc.setdefault("files", {})[WITH_INSIDE] = ("the master's skin, skeleton and clips with the inside parts, each region "
                                                    "and material a mesh of its own (D61)")
        (folder / WITH_INSIDE).write_bytes(both)
        files.append(WITH_INSIDE)
    (folder / "master.glb").write_bytes(data)
    (folder / "asset.json").write_text(json.dumps(doc, indent=2) + "\n")
    out = {"files": files, "rigged": doc["rig"] is not None,
           "clips": doc["rig"]["clips"] if doc["rig"] else [], "bytes": len(data)}
    if m.inside:
        out["inside"] = "kept" if inside else "left out"
        if inside and cut:
            out["cuts"] = {"places": [p["name"] for p in cut["places"]], "left_out": cut["left_out"]}
    return out


def no_skin(data: bytes) -> bytes:
    """A file with inside parts, without the skin's own mesh, material and pictures: what `show: inside` presents."""
    g = GLB.read(data)
    J = copy.deepcopy(g.J)
    first = J["images"][-1], J["samplers"][-1]
    skin = {i for p in J["meshes"][0]["primitives"] for i in (*p["attributes"].values(), p["indices"])}
    J["meshes"] = J["meshes"][1:]
    J["nodes"][0] = {"name": "inside"}
    for n in J["nodes"]:
        if "mesh" in n:
            n["mesh"] -= 1
    used = sorted({p["material"] for x in J["meshes"] for p in x["primitives"]})
    J["materials"] = [J["materials"][i] for i in used]
    for x in J["materials"]:
        x["pbrMetallicRoughness"]["baseColorTexture"]["index"] = 0
    J["images"], J["samplers"], J["textures"] = [first[0]], [first[1]], [{"sampler": 0, "source": 0}]
    w, at = Writer(), {}
    for i, a in enumerate(J["accessors"]):
        if i not in skin:
            v = g.J["bufferViews"][a["bufferView"]]
            w.accessors.append({**a, "bufferView": w.view(g.view_bytes(a["bufferView"]), v.get("target"))})
            at[i] = len(w.accessors) - 1
    for x in J["meshes"]:
        for p in x["primitives"]:
            p.update(material=used.index(p["material"]), indices=at[p["indices"]],
                     attributes={k: at[i] for k, i in p["attributes"].items()})
    for s in J.get("skins", []):
        s["inverseBindMatrices"] = at[s["inverseBindMatrices"]]
    for s in (s for a in J.get("animations", []) for s in a["samplers"]):
        s["input"], s["output"] = at[s["input"]], at[s["output"]]
    J["images"][0]["bufferView"] = w.view(g.view_bytes(first[0]["bufferView"]))
    J["accessors"], J["bufferViews"] = w.accessors, w.views
    w.blob += b"\0" * (-len(w.blob) % 4)
    J["buffers"] = [{"byteLength": len(w.blob)}]
    return GLB(json.dumps(J, separators=(",", ":")).encode(), bytes(w.blob), J).to_bytes()


def whole_skin_out(data: bytes) -> bytes:
    """A file with the skin's pieces, without its whole skin: what `show: cut` presents."""
    g = GLB.read(data)
    J = copy.deepcopy(g.J)
    J["meshes"].pop(0)
    J["nodes"][0] = {"name": "whole_skin_hidden"}
    J["meshes"].sort(key=lambda x: x["name"] != "skin_body")        # a skin first, as in every file
    for n, x in zip([n for n in J["nodes"] if "mesh" in n], J["meshes"]):
        n.update(name=x["name"], mesh=J["meshes"].index(x))
    return GLB(json.dumps(J, separators=(",", ":")).encode(), g.bin, J).to_bytes()


def drawn(folder: Path, show: str = "skin") -> bytes:
    """A session's model folder (model/ or a snapshot) as a GLB to look at (the app's `present`, D58), also half way
    through an edit: a clip with no keys yet is left out, and a skeleton with no weights yet stays out of the file.
    show (D61): the skin (as it always was), the inside parts alone, half: the parts under the skin of one side, or cut: the
    animal taken apart where its limbs can be cut (D64)."""
    m = Model.load(folder)
    keyed = [c["name"] for c in m.clips if any(c["channels"].values())]
    if show == "skin":
        return glb_bytes(m, keyed)
    IN.ready(m, f"show {show}")
    if show == "cut":
        return whole_skin_out(glb_bytes(m, keyed, inside=True, cut=WO.apart(m, WO.places(m))))
    if show == "half":
        return glb_bytes(IN.half(m), keyed, inside=True, opened=True)
    return no_skin(glb_bytes(m, keyed, inside=True))


def main(argv: list[str]) -> int:
    """pack.py --glb <model folder> <out.glb> [<model folder> <out.glb> ...] [--show skin,half,...]: one JSON line per
    model, {"ok"} or {"ok": false, "error"}. --show: what of each model, in their order (skin, inside, half or cut; left out: the
    skin of all). Reads the folders, writes only the files named."""
    shows = argv[-1].split(",") if len(argv) > 2 and argv[-2] == "--show" else None
    pairs = argv[1:-2] if shows else argv[1:]
    shows = shows or ["skin"] * (len(pairs) // 2)
    if not pairs or argv[0] != "--glb" or len(pairs) % 2 or len(shows) != len(pairs) // 2 or set(shows) - set(IN.SHOWS):
        print(main.__doc__, file=sys.stderr)
        return 2
    for folder, out, show in zip(pairs[::2], pairs[1::2], shows):
        try:
            Path(out).write_bytes(drawn(Path(folder), show))
            print(json.dumps({"ok": True}), flush=True)
        except Refused as e:
            print(json.dumps({"ok": False, "error": str(e)}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
