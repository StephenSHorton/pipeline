"""with_inside.glb (docs/decisions.md D61): the master's skin, skeleton and clips with the inside parts, each region and
material a mesh of its own. Read and checked here for check_master.py and the engine exporters; written by
stages/edit/pack.py. Where a limb can be cut off (D64) the skin's pieces and the cut faces are among its meshes, `kind`
skin_piece and cap; a piece of skin has the skin's own material and the material word `skin`. The file is there only when the version was saved with its inside parts kept (asset.json `inside`).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

import rig
from glb import GLB


@dataclass
class Part:
    name: str
    region: str
    material: str
    metallic: float
    roughness: float
    P: np.ndarray
    N: np.ndarray
    UV: np.ndarray
    joints0: np.ndarray
    weights0: np.ndarray
    kind: str = "inside"
    piece: str = ""
    T: np.ndarray | None = None     # tangents, a piece of skin's only

    @property
    def is_skin(self) -> bool:
        return self.kind == "skin_piece"

    def mesh(self, R: np.ndarray, k: float) -> dict:
        """Turned and scaled as the skin is, in rig.skinned_doc's form."""
        n = self.N @ R.T
        if self.T is not None:
            return {"POSITION": self.P @ R.T * k, "NORMAL": n, "TANGENT": np.c_[self.T[:, :3] @ R.T, self.T[:, 3:]],
                    "TEXCOORD_0": self.UV, "indices": np.arange(len(self.P))}
        e = np.where(np.abs(n[:, :1]) < 0.9, [[1.0, 0, 0]], [[0, 1.0, 0]])      # no normal map: any direction along the face
        t = np.cross(n, e)
        t /= np.linalg.norm(t, axis=1, keepdims=True)
        return {"POSITION": self.P @ R.T * k, "NORMAL": n, "TANGENT": np.c_[t, np.ones(len(t))], "TEXCOORD_0": self.UV,
                "indices": np.arange(len(self.P))}


def read(folder: Path, asset: dict) -> tuple[GLB, list[Part]] | None:
    """The file asset.json names and its inside meshes, or None when the version has none. ValueError when it is not the
    file asset.json describes."""
    said = asset.get("inside")
    if not said:
        return None
    f = Path(folder) / said["file"]
    if not f.is_file():
        raise ValueError(f"asset.json says the inside parts are in {f.name}, and it is not there")
    data = f.read_bytes()
    if hashlib.sha256(data).hexdigest() != said["sha256"]:
        raise ValueError(f"{f.name} does not match the sha256 in asset.json")
    g = GLB.read(data)
    return g, parts(g)


def parts(g: GLB) -> list[Part]:
    out = []
    for x in g.J["meshes"][1:]:
        p = x["primitives"][0]
        a, e = p["attributes"], x["extras"]
        m = g.J["materials"][p["material"]].get("pbrMetallicRoughness", {}) if "material" in p else {}
        ix = g.accessor(p["indices"]).ravel().astype(int)
        v = lambda k: g.accessor(a[k])[ix]
        out.append(Part(x["name"], e["region"], e["material"], float(m.get("metallicFactor", 1.0)), float(m.get("roughnessFactor", 1.0)),
                        v("POSITION").astype(float), v("NORMAL").astype(float), v("TEXCOORD_0").astype(float),
                        v("JOINTS_0").astype(np.int64), v("WEIGHTS_0").astype(float),
                        e.get("kind", "inside"), e.get("piece", ""), v("TANGENT").astype(float) if "TANGENT" in a else None))
    return out


def picture(g: GLB) -> np.ndarray:
    """The inside parts' one picture, (h, w, 3)."""
    m = g.J["materials"][g.J["meshes"][1]["primitives"][0]["material"]]
    return g.texture_pixels(m["pbrMetallicRoughness"]["baseColorTexture"]["index"])[..., :3]


def cuts(asset: dict, how: str) -> dict:
    """For an engine's manifest (D64): where a limb comes off, by mesh names, and how this engine does it. Empty without."""
    c = asset["inside"].get("cuts")
    if not c or not c["places"]:
        return {}
    return {"cuts": {"places": [{k: p[k] for k in ("name", "limb", "bone", "loose", "caps")} for p in c["places"]], "left_out": c["left_out"],
                     "how": how}}


def baked(skin: "rig.Rig", ps: list[Part], R, k: float, root_at_origin: bool = False) -> tuple["rig.Rig", list["rig.Rig"]]:
    """The skin's rig and each part's, turned and scaled together, so a bone only an inside part hangs on counts as one that
    moves vertices (Roblox's root rule)."""
    at = np.cumsum([0, len(skin.joints0)] + [len(p.P) for p in ps])
    every = replace(skin, joints0=np.concatenate([skin.joints0] + [p.joints0 for p in ps]),
                    weights0=np.concatenate([skin.weights0] + [p.weights0 for p in ps]))
    b, _ = rig.bake(every, R, k, root_at_origin)
    each = [replace(b, joints0=b.joints0[i:j], weights0=b.weights0[i:j]) for i, j in zip(at[:-1], at[1:])]
    return each[0], each[1:]


def add_mesh(b: "rig.Builder", doc: dict, r: "rig.Rig", mesh: dict, name: str, material: int, extras: dict) -> None:
    """One more skinned mesh, on the skeleton the document has."""
    att = {k: b.accessor(mesh[k], rig.FLOAT, kind, rig.ARRAY, bounds=k == "POSITION")
           for k, kind in (("POSITION", "VEC3"), ("NORMAL", "VEC3"), ("TANGENT", "VEC4"), ("TEXCOORD_0", "VEC2"))}
    att["JOINTS_0"] = b.accessor(r.joints0, rig.U16, "VEC4", rig.ARRAY)
    att["WEIGHTS_0"] = b.accessor(r.weights0, rig.FLOAT, "VEC4", rig.ARRAY)
    n = len(mesh["indices"])
    ix = b.accessor(mesh["indices"], rig.U16 if n < 65536 else rig.U32, "SCALAR", rig.ELEMENTS)
    doc["meshes"].append({"name": name, "extras": extras, "primitives": [{"attributes": att, "indices": ix, "material": material}]})
    doc["nodes"].append({"name": name, "mesh": len(doc["meshes"]) - 1, "skin": 0})
    doc["scenes"][doc["scene"]]["nodes"].append(len(doc["nodes"]) - 1)


# ---- checking ---------------------------------------------------------------------------------------------------------
def _read_all(g: GLB) -> dict:
    """What of the file is the skin's, its skeleton's and its clips', as bytes, whatever the accessors' numbers."""
    J = g.J
    acc = lambda i: ({k: v for k, v in J["accessors"][i].items() if k not in ("bufferView", "byteOffset")}, g.accessor(i).tobytes())
    p = J["meshes"][0]["primitives"][0]
    s = J["skins"][0]
    joints = s["joints"]
    return {"skin": ({k: acc(i) for k, i in p["attributes"].items()}, acc(p["indices"])),
            "material": J["materials"][p["material"]] if "material" in p else None,      # none named is not the first of an inside part's
            "pictures": [g.view_bytes(i["bufferView"]) for i in J.get("images", [])],
            "skeleton": (joints, [J["nodes"][j] for j in joints], acc(s["inverseBindMatrices"])),
            "clips": [(a["name"], a.get("extras"), [c["target"] for c in a["channels"]],
                       [(acc(x["input"]), acc(x["output"]), x.get("interpolation")) for x in a["samplers"]])
                      for a in J.get("animations", [])]}


def open_places(ps: list[Part], cuts: list[dict]) -> list[str]:
    """The cut places whose caps are missing or would open: a cap has a corner that is not one of the skin's piece beside it, in
    the same place with the same weights."""
    by = {p.name: p for p in ps}

    def corners(p):
        order = np.argsort(p.joints0, 1)
        j, w = np.take_along_axis(p.joints0, order, 1), np.take_along_axis(p.weights0, order, 1)
        return {tuple(x) for x in np.round(np.c_[p.P, np.where(w > 0, j, 0), w], 6).tolist()}

    out = []
    for c in cuts:
        for name in c["caps"].values():
            cap = by.get(name)
            skin = by.get(f"skin_{cap.piece}") if cap else None
            if cap is None or skin is None or corners(cap) - corners(skin):
                out.append(name)
    return out


def check(master: GLB, folder: Path, asset: dict) -> list[dict]:
    """Rows for check_master: {id: inside, status, text}."""
    rows = []

    def add(ok, text):
        rows.append({"id": "inside", "status": "ok" if ok else "FAIL", "text": text})

    try:
        got = read(folder, asset)
    except (ValueError, KeyError, IndexError, TypeError) as e:
        add(False, f"{e}" if type(e) is ValueError else f"the file with the inside parts cannot be read: {type(e).__name__}: {e}")
        return rows
    if got is None:
        return rows
    g, ps = got
    J = g.J
    if not master.J.get("skins"):
        add(False, "inside parts hang on a skeleton, and the master has none")
        return rows
    a, b = _read_all(master), _read_all(g)
    b["pictures"] = b["pictures"][:len(a["pictures"])]
    differ = [k for k in a if a[k] != b[k]]
    add(not differ, "the file with the inside parts holds the master's " + (f"skin, pictures, skeleton and {len(a['clips'])} clip(s) exactly"
                    if not differ else f"{', '.join(differ)} CHANGED: the skin would not move as it does alone"))
    names = [p.name for p in ps]
    nodes = [n for n in J["nodes"] if "mesh" in n]
    ok = (len(set(names)) == len(names) == len(nodes) - 1 and all(n.get("skin") == 0 for n in nodes)
          and [n["mesh"] for n in nodes] == list(range(len(J["meshes"]))) and len(J["skins"]) == 1
          and all(len(x["primitives"]) == 1 and "targets" not in x["primitives"][0] for x in J["meshes"]))
    add(ok, f"{len(ps)} inside meshes of one primitive each, no two of one name, all on the skin's one skeleton, no morph targets")
    said = [(x["name"], x["region"], x["material"], x["triangles"]) for x in asset["inside"]["meshes"]]
    add(said == [(p.name, p.region, p.material, len(p.P) // 3) for p in ps],
        f"asset.json lists them: {len({p.region for p in ps})} region(s), materials {sorted({p.material for p in ps})}, "
        f"{sum(len(p.P) // 3 for p in ps)} triangles")
    nj = len(J["skins"][0]["joints"])
    bad = [p.name for p in ps if not (np.isfinite(p.P).all() and np.isfinite(p.UV).all() and p.joints0.max() < nj
                                      and p.weights0.min() >= 0 and np.abs(p.weights0.sum(1) - 1).max() < 1e-3
                                      and np.abs(np.linalg.norm(p.N, axis=1) - 1).max() < 1e-3)]
    add(not bad, "their numbers are finite, normals unit, weights sum to 1 over bones that exist" + (f"; not: {bad}" if bad else ""))
    cuts = (asset["inside"].get("cuts") or {}).get("places")
    if cuts:
        apart = open_places(ps, cuts)
        add(not apart, f"{len(cuts)} place(s) where a limb comes off: every corner round both cut faces is a corner of the skin beside it, "
            "on the same bones by the same weights" + (f"; not at {apart}" if apart else ""))
    scaled = [x["name"] for x in J.get("animations", []) if any(c["target"]["path"] not in ("rotation", "translation") for c in x["channels"])]
    add(not scaled, "bones only turn and move" + (f"; not in {scaled}" if scaled else ""))
    return rows
