#!/usr/bin/env python3
"""Unreal Engine 5 exporter (roadmap M10). Reads ONLY an asset folder's master.glb and asset.json and writes
<asset folder>/unreal/:

    SM_<stem>.glb            the mesh alone (positions, normals, MikkTSpace tangents, UVs; no images), metres, glTF axes,
                             turned about the up axis so the declared front lands on the chosen Unreal axis (setting)
    SK_<stem>.glb            instead of SM_, for a rigged master (D52): the same mesh skinned, with its joints, inverse
                             bind matrices and every clip, the turn and the height baked into all of them (../master/rig.py)
    T_<stem>_BaseColor.png   the master's base colour, texel for texel (sRGB)
    T_<stem>_Normal.png      the master's OpenGL normal map with green flipped: G' = 255 - G (DirectX, Unreal's rule)
    T_<stem>_ORM.png         R = occlusion R, G = roughness G (x roughnessFactor), B = metal B (x metallicFactor)
    import_unreal.py         a copy of ue_import.py: run it inside the Unreal Editor (Python) to import the files and set
                             what a PNG cannot carry: Filter = Nearest, no mips, sRGB, compression, the material
    manifest.json            what each file is, the conversions, the settings and what only the engine can confirm

Nothing asset-specific: names come from asset.json's stem, the facing from asset.json's axes.front, every look choice from
settings.json. Re-running gives the same bytes (no timestamps; fixed PNG encoder settings; sorted JSON).

    python -B export_unreal.py ASSET_DIR [--settings FILE] [--set key=JSON ...] [--out DIR] [--height METRES]

--height: how tall the asset stands in the real world, lowest point to highest. The mesh is written at that size (the
master is not changed); without it, at the size the master has.

Prints the list of files it wrote as JSON on stdout.
"""
from __future__ import annotations

import argparse
import copy
import dataclasses
import hashlib
import io
import json
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "master"), str(HERE.parent)]
from engines import factor, height_arg  # noqa: E402
from glb import GLB, NEAREST, material_maps  # noqa: E402
import rig  # noqa: E402

FORMAT = "pipeline-unreal"
VERSION = 1
GL_CLAMP, GL_MIRROR, GL_REPEAT = 33071, 33648, 10497
ADDRESS = {GL_CLAMP: "TA_CLAMP", GL_MIRROR: "TA_MIRROR", GL_REPEAT: "TA_WRAP"}
COLOUR_COMPRESSIONS = {"TC_DEFAULT", "TC_BC7", "TC_MASKS", "TC_EDITOR_ICON", "TC_VECTOR_DISPLACEMENTMAP"}
NORMAL_COMPRESSIONS = {"TC_NORMALMAP", "TC_VECTOR_DISPLACEMENTMAP"}
SOURCES = {
    "gltf_import": "https://dev.epicgames.com/documentation/en-us/unreal-engine/importing-gltf-files-into-unreal-engine",
    "interchange_options": "https://dev.epicgames.com/documentation/en-us/unreal-engine/interchange-import-reference-in-unreal-engine",
    "python_api": "https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/",
    "axes_and_scale_third_party": "https://bake3d.ai/guides/animated-glb-unreal",
    "gltf_spec": "https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html",
}
# a rigged master's manifest adds these (static props' manifests are byte for byte what they were)
RIG_SOURCES = {
    "gltf_translator": "https://dev.epicgames.com/documentation/unreal-engine/API/Plugins/InterchangeImport/UInterchangeGLTFTranslator",
    "interchange_import": "https://dev.epicgames.com/documentation/en-us/unreal-engine/importing-assets-using-interchange-in-unreal-engine",
}
RIG_ENGINE_ONLY = [
    "Interchange's glTF translator makes one SkeletalMesh, one Skeleton and one AnimSequence per glTF clip from this file "
    "(the translator says it supports skeletal meshes and gives animation payloads; one sequence per clip is not stated "
    "for glTF; if only one comes in, import each further clip as its own glb against the Skeleton)",
    "the clips' names as Unreal gives them (import_unreal.py looks for each clip's name in the AnimSequences' names)",
    "the skeletal mesh's bounds against expected_ue_bounds_cm (the bind pose; the axes and x100 are assumed as for props)",
    "the clips play in place and face the way the mesh faces (the turn is baked into every key)",
    "the physics asset Interchange makes from the joints is usable as it is",
]


class ExportError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------------------------------
# settings
def load_settings(path: Path | None, overrides: list[str]) -> dict:
    s = json.loads((path or HERE / "settings.json").read_text())
    for o in overrides:
        k, _, v = o.partition("=")
        if not _:
            raise ExportError(f"--set wants key=JSON, got {o!r}")
        s[k] = json.loads(v)
    return {k: v for k, v in s.items() if not k.startswith("_")}


# ---------------------------------------------------------------------------------------------------------------------
# axes
def axis_vector(name: str) -> np.ndarray:
    name = name.strip().lower()
    if len(name) != 2 or name[0] not in "+-" or name[1] not in "xyz":
        raise ExportError(f"axis must look like +x or -z, got {name!r}")
    v = np.zeros(3, int)
    v["xyz".index(name[1])] = 1 if name[0] == "+" else -1
    return v


def axis_name(v) -> str:
    v = np.asarray(v)
    i = int(np.argmax(np.abs(v)))
    return ("+" if v[i] > 0 else "-") + "xyz"[i]


def turn_matrix(front_gltf: str, front_ue: str, gltf_to_ue) -> np.ndarray:
    """The integer rotation about glTF's up (+Y) that takes the declared front to the glTF direction which becomes
    `front_ue` in Unreal. Lossless: every entry is -1, 0 or 1."""
    M = np.asarray(gltf_to_ue, int)
    if sorted(np.abs(M).sum(0).tolist()) != [1, 1, 1] or sorted(np.abs(M).sum(1).tolist()) != [1, 1, 1]:
        raise ExportError("gltf_to_ue must be a signed permutation matrix")
    f = axis_vector(front_gltf)
    t = M.T @ axis_vector(front_ue)  # M is orthogonal: its inverse is its transpose
    if f[1] or t[1]:
        raise ExportError(f"front {front_gltf} -> {front_ue} is not a turn about the up axis")
    for c, s in ((1, 0), (0, 1), (-1, 0), (0, -1)):
        R = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
        if (R @ f == t).all():
            return R
    raise ExportError("no quarter turn found")  # unreachable for horizontal axes


# ---------------------------------------------------------------------------------------------------------------------
# texture conversions (each is the exact, documented rule; identities are kept exact)
def srgb_to_linear(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(np.asarray(c, float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def to_u8(x) -> np.ndarray:
    return np.clip(np.rint(np.asarray(x, float)), 0, 255).astype(np.uint8)


def colour_map(rgba: np.ndarray, factor, keep_alpha: bool) -> np.ndarray:
    """glTF base colour = texture (sRGB) x baseColorFactor (linear). Factor 1 is passed through untouched."""
    f = np.asarray(factor, float)
    out = rgba.copy()
    if not np.allclose(f[:3], 1):
        out[..., :3] = to_u8(linear_to_srgb(srgb_to_linear(rgba[..., :3] / 255.0) * f[:3]) * 255)
    if f[3] != 1:
        out[..., 3] = to_u8(rgba[..., 3] * f[3])
    return out if keep_alpha else out[..., :3]


def normal_map_directx(rgb: np.ndarray, scale: float = 1.0) -> np.ndarray:
    """OpenGL (glTF, green = +bitangent) to DirectX (Unreal, green = -bitangent): G' = 255 - G, which is exactly the
    negated value under glTF's decode n = c/255*2-1. A normal scale other than 1 is baked first (x,y scaled, renormalised)."""
    out = rgb[..., :3].copy()
    if scale != 1:
        n = out / 255.0 * 2 - 1
        n[..., :2] *= scale
        n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-12
        out = to_u8((n + 1) / 2 * 255)
    out[..., 1] = 255 - out[..., 1]
    return out


def orm_map(occ_rgb, mr_rgb, strength: float, rough_factor: float, metal_factor: float, size) -> np.ndarray:
    """R = occlusion (glTF reads R; strength baked: 1 + s(o - 1)), G = roughness (glTF G x roughnessFactor),
    B = metallic (glTF B x metallicFactor). A missing map is the factor alone (occlusion: 1)."""
    h, w = size
    occ = occ_rgb[..., 0].astype(float) if occ_rgb is not None else np.full((h, w), 255.0)
    if strength != 1:
        occ = 255 * (1 + strength * (occ / 255 - 1))
    g = mr_rgb[..., 1].astype(float) if mr_rgb is not None else np.full((h, w), 255.0)
    b = mr_rgb[..., 2].astype(float) if mr_rgb is not None else np.full((h, w), 255.0)
    out = np.stack([occ, g if rough_factor == 1 else g * rough_factor, b if metal_factor == 1 else b * metal_factor], -1)
    return to_u8(out)


def upscale_nearest(px: np.ndarray, k: int) -> np.ndarray:
    if k == 1:
        return px
    return np.repeat(np.repeat(px, k, axis=0), k, axis=1)


def bc4_error(channel: np.ndarray) -> dict:
    """Estimate of what BC4/BC5 block compression (used by TC_NORMALMAP) does to one 8-bit channel: per 4x4 block,
    endpoints at the block's min and max with 6 levels between, each texel moved to the nearest level. Real encoders
    are about this good; the engine's own result is unconfirmed here."""
    h, w = channel.shape
    c = channel[: h - h % 4, : w - w % 4].astype(float)
    blocks = c.reshape(h // 4, 4, w // 4, 4).transpose(0, 2, 1, 3).reshape(-1, 16)
    lo, hi = blocks.min(1, keepdims=True), blocks.max(1, keepdims=True)
    levels = lo + (hi - lo) * np.arange(8)[None, :] / 7
    q = np.take_along_axis(levels, np.abs(blocks[:, :, None] - levels[:, None, :]).argmin(2), 1)
    e = np.abs(np.rint(q) - blocks)
    return {"max": int(e.max()), "mean": round(float(e.mean()), 4), "texels_changed": round(float((e > 0).mean()), 4)}


def png_bytes(px: np.ndarray) -> bytes:
    mode = {3: "RGB", 4: "RGBA"}[px.shape[-1]]
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(px), mode).save(buf, "PNG", compress_level=9, optimize=False)
    return buf.getvalue()


# ---------------------------------------------------------------------------------------------------------------------
# mesh
def mesh_glb(g: GLB, R: np.ndarray, name: str, material_name: str, factors: dict, grow: float = 1.0) -> bytes:
    """A one-mesh GLB with no images: the master primitive's data, turned by R (positions, normals, tangent xyz;
    tangent w kept because R is a proper rotation). Metres and glTF axes, as glTF requires."""
    prim = g.J["meshes"][0]["primitives"][0]
    a = prim["attributes"]
    P = g.accessor(a["POSITION"]).astype("<f4")
    N = g.accessor(a["NORMAL"]).astype("<f4")
    T = g.accessor(a["TANGENT"]).astype("<f4")
    UV = g.accessor(a["TEXCOORD_0"]).astype("<f4")
    I = g.accessor(prim["indices"]).ravel()
    Rf = R.astype("<f4")
    N2 = N @ Rf.T  # entries are 0/+-1: exact in float
    P2 = (P.astype(float) @ R.T * grow).astype("<f4")
    T2 = T.copy()
    T2[:, :3] = T[:, :3] @ Rf.T
    idx_type = 5125 if I.max() > 65535 else 5123
    I2 = I.astype("<u4" if idx_type == 5125 else "<u2")
    chunks = [P2.tobytes(), N2.tobytes(), T2.tobytes(), UV.tobytes(), I2.tobytes()]
    views, blob = [], b""
    for c in chunks:
        blob += b"\0" * (-len(blob) % 4)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(c)})
        blob += c
    views[-1]["target"] = 34963
    for v in views[:-1]:
        v["target"] = 34962
    acc = [
        {"bufferView": 0, "componentType": 5126, "count": len(P2), "type": "VEC3",
         "min": [float(x) for x in P2.min(0)], "max": [float(x) for x in P2.max(0)]},
        {"bufferView": 1, "componentType": 5126, "count": len(N2), "type": "VEC3"},
        {"bufferView": 2, "componentType": 5126, "count": len(T2), "type": "VEC4"},
        {"bufferView": 3, "componentType": 5126, "count": len(UV), "type": "VEC2"},
        {"bufferView": 4, "componentType": idx_type, "count": len(I2), "type": "SCALAR"},
    ]
    J = {
        "asset": {"version": "2.0", "generator": "pipeline-assets a3 export_unreal.py"},
        "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": name}],
        "meshes": [{"name": name, "primitives": [{
            "attributes": {"POSITION": 0, "NORMAL": 1, "TANGENT": 2, "TEXCOORD_0": 3},
            "indices": 4, "material": 0, "mode": 4}]}],
        "materials": [{"name": material_name, "pbrMetallicRoughness": factors}],
        "accessors": acc, "bufferViews": views, "buffers": [{"byteLength": len(blob)}],
    }
    doc = GLB(json.dumps(J, sort_keys=True, separators=(",", ":")).encode(), blob, J)
    return doc.to_bytes()


# ---------------------------------------------------------------------------------------------------------------------
def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def skinned_glb(g: GLB, baked: "rig.Rig", R: np.ndarray, name: str, material_name: str, factors: dict,
                grow: float) -> bytes:
    """The rigged master's one skinned mesh with its joints and every clip, turned by R and grown (all baked by rig.py);
    no images, as SM_ files have none."""
    prim = g.J["meshes"][0]["primitives"][0]
    a = prim["attributes"]
    T = g.accessor(a["TANGENT"]).astype(float)
    mesh = {"POSITION": g.accessor(a["POSITION"]).astype(float) @ R.T * grow,
            "NORMAL": g.accessor(a["NORMAL"]).astype(float) @ R.T,
            "TANGENT": np.concatenate([T[:, :3] @ R.T, T[:, 3:]], 1),
            "TEXCOORD_0": g.accessor(a["TEXCOORD_0"]), "indices": g.accessor(prim["indices"]).ravel()}
    b = rig.Builder()
    doc = rig.skinned_doc(b, baked, mesh, name, "pipeline export_unreal.py")
    doc["materials"] = [{"name": material_name, "pbrMetallicRoughness": factors}]
    return b.glb(doc)


CUT_HOW = ("Import the SK_<stem>_skin_ files (they take the skin's own material) and the SK_<stem>_cap_ files (the inside picture) as the "
           "inside ones, each a skeletal mesh component with the skin's component as its leader pose, not visible. To take a limb off at a place: "
           "hide the whole skin; show the skin_ component of every piece not in the place's `loose` nor lost before, and caps.body. For the loose "
           "piece spawn an actor with the skin_ components of `loose` and caps.limb, copy the pose (a Poseable Mesh component as their leader, "
           "Copy Pose from Skeletal Component), hold it, and let a simple collision shape carry it as it falls. If a lower place of that limb was cut before, its caps.body goes "
           "from the animal to the loose piece, which leaves out the skin_ components already lost. The inside_ components stay "
           "hidden unless the skin is taken off as well.")


def inside_files(asset_dir: Path, meta: dict, g: GLB, R: np.ndarray, grow: float, stem: str,
                 mat_name: str) -> tuple[dict, dict] | None:
    """The inside parts (D61) as files and their manifest entry: one skeletal mesh a region on the skin's own skeleton, a
    material slot a material, no clips (the skin's file has them), and one picture. None when the version has none."""
    import with_inside as WI
    try:
        got = WI.read(asset_dir, meta)
    except ValueError as e:
        raise ExportError(str(e)) from e
    if got is None:
        return None
    gi, ps = got
    skin, rigs = WI.baked(rig.read(g), ps, R, grow)
    files, regions = {}, []
    for region in sorted({p.region for p in ps}):
        mine = [(p, r) for p, r in zip(ps, rigs) if p.region == region]
        name = f"SK_{stem}_{region}" if mine[0][0].kind != "inside" else f"SK_{stem}_inside_{region}"
        b = rig.Builder()
        doc = rig.skinned_doc(b, dataclasses.replace(mine[0][1], clips=[]), mine[0][0].mesh(R, grow), name,
                              "pipeline export_unreal.py")
        doc["scenes"] = copy.deepcopy(doc["scenes"])
        for p, r in mine[1:]:
            WI.add_mesh(b, doc, r, p.mesh(R, grow), name, 0, {})
            doc["meshes"][0]["primitives"] += doc["meshes"].pop()["primitives"]
            doc["nodes"].pop()
            doc["scenes"][doc["scene"]]["nodes"].pop()
        for i, prim in enumerate(doc["meshes"][0]["primitives"]):
            prim["material"] = i
        slot = lambda p: mat_name if p.is_skin else f"inside_{p.material}"
        doc["materials"] = [{"name": slot(p), "pbrMetallicRoughness": {
            "metallicFactor": p.metallic, "roughnessFactor": p.roughness}} for p, _ in mine]
        files[f"{name}.glb"] = b.glb(doc)
        regions.append({"region": region, "file": f"{name}.glb", "asset_name": name,
                        "triangles": sum(len(p.P) // 3 for p, _ in mine),
                        "kind": mine[0][0].kind, "piece": mine[0][0].piece,
                        "slots": [{"name": slot(p), "material": p.material, "metallic": p.metallic,
                                   "roughness": p.roughness} for p, _ in mine]})
    files[f"T_{stem}_inside.png"] = png_bytes(WI.picture(gi))
    return files, {"file": meta["inside"]["file"], "sha256": meta["inside"]["sha256"], "texture": f"T_{stem}_inside.png",
                   "skeleton": f"SK_{stem}_Skeleton", "regions": regions,
                   "how": "import_unreal.py does not import these. Import each SK_ file as a skeletal mesh onto the skeleton named "
                          "here, with the picture as base colour (Nearest, sRGB), then add it to the actor as a skeletal mesh "
                          "component that follows the skin's pose (Set Leader Pose Component). Hide or remove one to lose that limb's insides.",
                   **WI.cuts(meta, CUT_HOW)}


def read_master(asset_dir: Path) -> tuple[GLB, dict, bytes]:
    meta = json.loads((asset_dir / "asset.json").read_text())
    if meta.get("format") != "pipeline-asset":
        raise ExportError("asset.json is not a pipeline-asset manifest")
    mfile = (meta.get("master") or {}).get("file", "master.glb")
    raw = (asset_dir / mfile).read_bytes()
    want = (meta.get("master") or {}).get("sha256")
    if want and sha256(raw) != want:
        raise ExportError(f"{mfile} sha256 does not match asset.json (re-run master.py)")
    g = GLB.read(raw)
    if len(g.J.get("meshes", [])) != 1 or len(g.J["meshes"][0]["primitives"]) != 1:
        raise ExportError("the Unreal exporter handles one mesh with one primitive (the M9 static-prop master)")
    rigged = bool(meta.get("rig") or g.J.get("skins"))
    for n in g.J.get("nodes", []):
        # a rig's joints carry their rest pose; the mesh node never has a transform
        if (not rigged or "mesh" in n) and any(k in n for k in ("matrix", "rotation", "scale", "translation")):
            raise ExportError("the master has node transforms; M9 says it should not")
    return g, meta, raw


def export(asset_dir: Path, settings: dict, out: Path | None = None, height: float | None = None) -> list[str]:
    asset_dir = asset_dir.resolve()
    out = (out or asset_dir / "unreal").resolve()
    g, meta, raw = read_master(asset_dir)
    stem = meta["stem"]
    m = g.J["materials"][0]
    pbr = m.get("pbrMetallicRoughness", {})
    maps = material_maps(m)
    for k, v in maps.items():
        if v.get("texCoord", 0) != 0:
            raise ExportError(f"{k} uses TEXCOORD_{v['texCoord']}; only TEXCOORD_0 is exported")
    if "baseColor" not in maps or "normal" not in maps:
        raise ExportError("the master needs a base colour and a normal map (M9)")
    px = {k: g.texture_pixels(v["index"]) for k, v in maps.items()}
    sizes = {k: p.shape[:2] for k, p in px.items()}
    if len(set(sizes.values())) != 1:
        raise ExportError(f"maps differ in size: {sizes}")
    size = next(iter(sizes.values()))
    samplers = {k: g.sampler_of(v["index"]) for k, v in maps.items()}
    nearest = all(s.get("magFilter") == NEAREST and s.get("minFilter") == NEAREST for s in samplers.values())
    wraps = {(s.get("wrapS", GL_REPEAT), s.get("wrapT", GL_REPEAT)) for s in samplers.values()}
    if len(wraps) != 1:
        raise ExportError(f"maps use different wrap modes {wraps}; one material sampler setting is assumed")
    wrap_s, wrap_t = wraps.pop()

    k = int(settings["upscale"])
    if k < 1:
        raise ExportError("upscale must be 1 or more")
    alpha_mode = m.get("alphaMode", "OPAQUE")
    if alpha_mode != "OPAQUE":
        raise ExportError(f"alphaMode {alpha_mode} is not handled yet (the material is opaque)")
    bc_factor = pbr.get("baseColorFactor", [1, 1, 1, 1])
    rough_f, metal_f = float(pbr.get("roughnessFactor", 1.0)), float(pbr.get("metallicFactor", 1.0))
    occ_s = float(maps.get("occlusion", {}).get("strength", 1.0))
    n_scale = float(maps["normal"].get("scale", 1.0))
    mapset = settings["maps"]
    if mapset["normal"]["compression"] not in NORMAL_COMPRESSIONS:
        raise ExportError(f"normal compression must be one of {sorted(NORMAL_COMPRESSIONS)}")
    for key in ("colour", "orm"):
        if mapset[key]["compression"] not in COLOUR_COMPRESSIONS:
            raise ExportError(f"{key} compression must be one of {sorted(COLOUR_COMPRESSIONS)}")

    colour = colour_map(px["baseColor"], bc_factor, keep_alpha=False)
    normal = normal_map_directx(px["normal"], n_scale)
    orm = orm_map(px["occlusion"][..., :3] if "occlusion" in px else None,
                  px["metallicRoughness"][..., :3] if "metallicRoughness" in px else None,
                  occ_s, rough_f, metal_f, size)

    # facing
    front = (meta.get("axes") or {}).get("front", "+z")
    if settings["turn"] == "declared":
        R = turn_matrix(front, settings["front_ue"], settings["gltf_to_ue"])
    elif settings["turn"] == "none":
        R = np.eye(3, dtype=int)
    else:
        raise ExportError("turn must be 'declared' or 'none'")
    M = np.asarray(settings["gltf_to_ue"], int)
    front_after_gltf = R @ axis_vector(front)
    front_ue = axis_name(M @ front_after_gltf)

    rigged = bool(meta.get("rig") or g.J.get("skins"))
    mesh_name = f"{'SK' if rigged else 'SM'}_{stem}"
    mat_name = m.get("name") or "material"
    factors = {"metallicFactor": metal_f, "roughnessFactor": rough_f}
    if not np.allclose(bc_factor, 1):
        factors["baseColorFactor"] = [float(x) for x in bc_factor]
    P = g.accessor(g.J["meshes"][0]["primitives"][0]["attributes"]["POSITION"]).astype(float)
    grow = factor(height, P)
    if rigged:
        try:
            baked, baked_how = rig.bake(rig.read(g).grown(grow), R, grow)
        except rig.RigError as e:
            raise ExportError(f"rig: {e}") from e
        mesh_bytes = skinned_glb(g, baked, R, mesh_name, mat_name, factors, grow)
    else:
        mesh_bytes = mesh_glb(g, R, mesh_name, mat_name, factors, grow)
    size_m = np.ptp(P, axis=0) * grow
    P = P @ R.T * grow
    ue = P @ M.T * float(settings["metres_to_ue"])
    tris = len(g.accessor(g.J["meshes"][0]["primitives"][0]["indices"])) // 3

    files: dict[str, bytes] = {f"{mesh_name}.glb": mesh_bytes}
    tex_entries = {}
    for key, pixels, role, conv in (
        ("colour", colour, "baseColor",
         "master baseColorTexture RGB, texel for texel" + ("" if np.allclose(bc_factor, 1) else
                                                          ", times baseColorFactor in linear light")),
        ("normal", normal, "normal",
         "master normalTexture with G' = 255 - G (OpenGL to DirectX); R and B unchanged"
         + ("" if n_scale == 1 else f"; normal scale {n_scale} baked")),
        ("orm", orm, "occlusion+roughness+metallic",
         "R = occlusionTexture R" + ("" if occ_s == 1 else f" with strength {occ_s} baked")
         + ", G = metallicRoughnessTexture G" + ("" if rough_f == 1 else f" x roughnessFactor {rough_f}")
         + ", B = metallicRoughnessTexture B" + ("" if metal_f == 1 else f" x metallicFactor {metal_f} (rounded)")),
    ):
        ms = mapset[key]
        name = f"T_{stem}_{ms['suffix']}"
        data = png_bytes(upscale_nearest(pixels, k))
        files[f"{name}.png"] = data
        tex_entries[key] = {
            "file": f"{name}.png", "asset_name": name, "role": role, "conversion": conv,
            "size": [int(size[1]) * k, int(size[0]) * k], "upscale": k,
            "srgb": bool(ms["srgb"]), "compression": ms["compression"],
            "filter": settings["filter"], "mips": settings["mips"], "lod_group": settings["lod_group"],
            "never_stream": bool(settings["never_stream"]),
            "address": [ADDRESS[wrap_s], ADDRESS[wrap_t]],
            "flip_green_channel": False,
        }
    tex_entries["normal"]["bc5_estimate"] = {"R": bc4_error(normal[..., 0]), "G": bc4_error(normal[..., 1])}

    script = (HERE / "ue_import.py").read_bytes()
    files["import_unreal.py"] = script
    try:
        inside = inside_files(asset_dir, meta, g, R, grow, stem, mat_name) if meta.get("inside") else None
    except rig.RigError as e:
        raise ExportError(f"inside parts: {e}") from e
    if inside:
        files.update(inside[0])

    manifest = {
        "format": FORMAT, "version": VERSION, "stem": stem, "engine": "Unreal Engine 5",
        **({} if height is None else {"height_m": height, "scale": grow}),
        "from": {"master": meta["master"]["file"], "master_sha256": sha256(raw),
                 "asset_json_fields": ["stem", "axes.front", "master.file", "master.sha256", "rig", "size_m"]},
        "content_dir": f"{settings['content_root'].rstrip('/')}/{stem}",
        "files": {n: {"bytes": len(b), "sha256": sha256(b)} for n, b in sorted(files.items())},
        "mesh": {
            "file": f"{mesh_name}.glb", "asset_name": mesh_name, "material_slot": mat_name,
            "triangles": tris, "vertices": int(len(P)),
            "units": "metres in the file (glTF); Interchange converts to centimetres",
            "turn": {"setting": settings["turn"], "declared_front": front, "matrix": R.tolist(),
                     "front_in_file": axis_name(front_after_gltf), "front_in_ue_expected": front_ue,
                     "how": "positions, normals and tangent xyz multiplied by the matrix; tangent w, UVs and indices "
                            "unchanged (a proper quarter turn keeps winding and handedness)"},
            "gltf_to_ue_assumed": M.tolist(), "metres_to_ue": settings["metres_to_ue"],
            "expected_ue_bounds_cm": {"min": [round(float(x), 2) for x in ue.min(0)],
                                      "max": [round(float(x), 2) for x in ue.max(0)]},
            "import": {
                "import_offset_uniform_scale": settings["import_offset_uniform_scale"],
                "recompute_normals": False, "recompute_tangents": False, "use_mikk_t_space": True,
                "use_full_precision_u_vs": True, "use_high_precision_tangent_basis": True,
                "remove_degenerates": False, "compute_weighted_normals": False,
                "build_nanite": bool(settings["build_nanite"]),
                "generate_lightmap_u_vs": bool(settings["generate_lightmap_uvs"]),
                "import_materials": False, "import_textures": False,
                "collision": settings["collision"],
            },
        },
        "textures": tex_entries,
        "nearest": {
            "master_samplers_nearest": nearest,
            "how": "Unreal point-samples when the texture's Filter is Nearest (TF_NEAREST) with no mips; a PNG cannot "
                   "carry that, so import_unreal.py sets it on each texture and the material samples 'From texture "
                   "asset' (a shared world sampler would ignore it).",
            "upscale": k,
        },
        "material": {
            "parent": settings["parent_material"], "instance": f"MI_{stem}",
            "wiring": {"BaseColor": "colour RGB", "AmbientOcclusion": "ORM R", "Roughness": "ORM G",
                       "Metallic": "ORM B", "Normal": "normal RGB" if mapset["normal"]["compression"] == "TC_NORMALMAP"
                       else "normal RGB x 2 - 1 (uncompressed, unpacked in the material)",
                       "Specular": "unconnected (engine default)" if settings["specular"] is None
                       else f"constant {settings['specular']}"},
            "specular": settings["specular"],
            "factors_baked_into_maps": {"baseColorFactor": bc_factor, "roughnessFactor": rough_f,
                                        "metallicFactor": metal_f, "occlusion_strength": occ_s,
                                        "normal_scale": n_scale},
        },
        "size_m": meta.get("size_m") if height is None else {k: round(float(v), 4) for k, v in zip("xyz", size_m)},
        "sources": SOURCES,
        "engine_only": [
            "glTF to Unreal axis mapping and the x100 scale (assumed; import_unreal.py checks bounds against expected_ue_bounds_cm and logs the long axis)",
            "which way the asset faces in the viewport (expected front_in_ue_expected; the bounds check cannot tell +x from -x)",
            "imported tangents keep the right sign after the handedness change (else set recompute_tangents)",
            "Filter = Nearest holds on screen, close and far (no mips: distant shimmer expected)",
            "compression results (BC5 normal: see bc5_estimate) and that each sampler type matches its texture",
            "the material compiles and occlusion shows as expected under Lumen",
            "the Interchange Python call path (InterchangeManager.import_asset with override_pipelines) on the installed version",
            "a freshly made InterchangeGenericAssetsPipeline behaves like the default glTF pipeline stack (else import_unreal.py falls back to AssetImportTask and re-applies the build settings)",
            "TSR/TAA does not soften or shimmer the point-sampled texels in motion",
            "projects that import textures as virtual textures: the sampler types would then need the VIRTUAL_ variants",
            "the compression-to-sampler-type table in import_unreal.py (sampler_type) is not from a fetched page",
            "mirrored facing: the bounds check cannot tell +x from -x, so look at which way the head points",
        ],
    }
    if rigged:
        manifest["mesh"]["kind"] = "skeletal"
        manifest["mesh"]["skeleton"] = {
            "asset_name": f"{mesh_name}_Skeleton", "joints": [baked.nodes[j].get("name", str(j)) for j in baked.joints],
            "root": baked.nodes[baked.root()].get("name"), "baked": baked_how}
        manifest["mesh"]["clips"] = rig.clips_of(baked)
        manifest["mesh"]["import"].update({"import_skeletal_meshes": True, "import_animations": True,
                                           "import_bone_tracks": True,
                                           "create_physics_asset": bool(settings.get("create_physics_asset", True))})
        manifest["mesh"]["import"]["build_nanite"] = False  # Nanite and box collision are static-mesh steps
        manifest["mesh"]["import"]["collision"] = "physics_asset"
        manifest["sources"] = {**SOURCES, **RIG_SOURCES}
        manifest["engine_only"] = manifest["engine_only"] + RIG_ENGINE_ONLY
    if inside:
        manifest["inside"] = inside[1]
    files["manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()

    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, data in sorted(files.items()):
        p = out / name
        if not p.exists() or p.read_bytes() != data:
            p.write_bytes(data)
        written.append(str(p))
    return written


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("asset_dir", type=Path)
    ap.add_argument("--settings", type=Path)
    ap.add_argument("--set", action="append", default=[], metavar="KEY=JSON")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--height", type=height_arg, help="the asset's real height in metres")
    a = ap.parse_args(argv)
    try:
        files = export(a.asset_dir, load_settings(a.settings, a.set), a.out, a.height)
    except ExportError as e:
        print(f"export_unreal: {e}", file=sys.stderr)
        return 1
    print(json.dumps(files, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
