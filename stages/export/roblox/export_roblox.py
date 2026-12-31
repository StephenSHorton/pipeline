"""Roblox exporter (roadmap M10). Reads ONLY an asset folder's master.glb and asset.json; writes <folder>/roblox/.

    python -B export_roblox.py EXPORT_DIR [--set key=value ...] [--out DIR] [--height METRES]

EXPORT_DIR is one asset's export folder (master.glb + asset.json, as written by ../master/master.py).
Output, all named after the asset's stem:
  <stem>.glb                  the mesh for Studio's 3D Importer (File > Import 3D): one primitive, normals,
                              MikkTSpace tangents and UVs from the master, in studs and turned to face Roblox's
                              front (both settings); colour, normal and metallic-roughness maps embedded
  <stem>_color.png            SurfaceAppearance.ColorMap      (base colour, sRGB, no alpha unless the master has it)
  <stem>_normal.png           SurfaceAppearance.NormalMap     (tangent space, OpenGL green; same as the master)
  <stem>_roughness.png        SurfaceAppearance.RoughnessMap  (grayscale: glTF green x roughnessFactor)
  <stem>_metalness.png        SurfaceAppearance.MetalnessMap  (grayscale: glTF blue x metallicFactor)
  <stem>_surface_appearance.luau   Studio command-bar snippet: SurfaceAppearance from uploaded asset ids
  manifest.json               what each file is, its sha256, the settings, the conversions, the facts and what
                              only Studio can confirm

A rigged master (docs/decisions.md D52) gives the same files, and <stem>.glb is skinned: its joints, inverse bind matrices
and every clip carry the same turn and stud scale (../master/rig.py), the root joint stands at 0, 0, 0 with no weight on
it (Roblox's rule), and Studio's 3D Importer brings it in as a custom rig (the Animation Clip Editor brings in the clips).

--height: how tall the asset stands in the real world, lowest point to highest. The mesh is written at that size (the
master is not changed); without it, at the size the master has.

Re-running gives the same bytes: no timestamps, sorted JSON, fixed PNG settings. Nothing here is asset-specific;
look choices are in settings.json. Writes nothing outside the output folder. Uploads nothing.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "master"), str(HERE.parent)]
from engines import factor, height_arg  # noqa: E402
from glb import GLB, NEAREST, material_maps  # noqa: E402  (our own M9 reader)
import rig  # noqa: E402

FORMAT = "pipeline-engine-export"
VERSION = 1
CLAMP = 33071

# Every Roblox fact the exporter relies on, with where it was read (fetched 2026-12-13 as .md from create.roblox.com).
FACTS = [
    {"fact": "Studio's 3D Importer takes .fbx, .obj and .gltf/.glb; .fbx and .gltf carry PBR textures. A glTF mesh "
             "imports as a Model inside the top-level Model with one MeshPart per primitive.",
     "url": "https://create.roblox.com/docs/art/modeling/3d-importer"},
    {"fact": "Importer settings: Scale Unit ('what units the file was modeled in', default Studs), World Forward "
             "(default Front), World Up (default Top), Anchored, Set Pivot to Scene Origin. Other option values are "
             "not listed in the docs.",
     "url": "https://create.roblox.com/docs/studio/importer"},
    {"fact": "Individual meshes can not exceed 20,000 triangles; geometry should be watertight.",
     "url": "https://create.roblox.com/docs/art/modeling/specifications"},
    {"fact": "1 stud = 28 cm (Roblox's unit table); games may choose their own interpretation.",
     "url": "https://create.roblox.com/docs/physics/units"},
    {"fact": "CFrame.LookVector is -Z (the negated Z column); Y is up.",
     "url": "https://create.roblox.com/docs/reference/engine/datatypes/CFrame"},
    {"fact": "SurfaceAppearance has five maps: ColorMap, NormalMap, RoughnessMap, MetalnessMap and an emissive mask. "
             "No ambient occlusion slot.",
     "url": "https://create.roblox.com/docs/art/modeling/surface-appearance"},
    {"fact": "'Roblox only supports OpenGL format - Tangent Space normal maps'; RGB = XYZ; [127,127,255] is flat.",
     "url": "https://create.roblox.com/docs/art/modeling/surface-appearance"},
    {"fact": "Roughness and metalness maps are single-channel grayscale (8-bit); colour RGB 24-bit; normal RGB 24-bit. "
             "Upload formats .png .jpg .tga .bmp. Resolution: 'up to 1024x1024 pixel spaces for texture maps' and, "
             "elsewhere on the same page, 'up to 4096x4096'.",
     "url": "https://create.roblox.com/docs/art/modeling/texture-specifications"},
    {"fact": "SurfaceAppearance.ResampleMode = Enum.ResamplerMode.Pixelated gives nearest-neighbour filtering "
             "(Default = bilinear). It does not apply to MeshPart.TextureID. Every map is sampled on the colour "
             "map's pixel grid, so all maps should be the colour map's size. Upload pixel art at its original size "
             "instead of upscaling. Pixelated textures are stored uncompressed and fully loaded; at a distance "
             "mipmaps still blend.",
     "url": "https://create.roblox.com/docs/parts/textures-decals"},
    {"fact": "ResamplerMode items: Default (0) 'Bilinear filtering of the four near pixels', Pixelated (1) 'Nearest "
             "neighbor filtering of the closest pixel'.",
     "url": "https://create.roblox.com/docs/reference/engine/enums/ResamplerMode"},
    {"fact": "SurfaceAppearance map properties (ColorMap/ColorMapContent, NormalMap..., RoughnessMap..., "
             "MetalnessMap...) are written with PluginSecurity, so they are set in Studio (command bar or plugin), "
             "not by game scripts. ResampleMode and AlphaMode have no security tag. AlphaMode default Overlay; Opaque "
             "is a beta.",
     "url": "https://create.roblox.com/docs/reference/engine/classes/SurfaceAppearance"},
    {"fact": "Content.fromAssetId(id) is Content.fromUri('rbxassetid://' .. id).",
     "url": "https://create.roblox.com/docs/reference/engine/datatypes/Content"},
    {"fact": "MeshPart CollisionFidelity: Box, Hull, Default (concave approximation), PreciseConvexDecomposition.",
     "url": "https://create.roblox.com/docs/parts/meshes"},
]

# What a rigged model relies on (D52). Quotes re-read 2026-12-18.
RIG_FACTS = [
    {"fact": "The 3D Importer imports 'meshes with rigging, skinning, and animation data'; .fbx and .gltf/.glb carry "
             "rigs, avatar components, animation data and vertex colours. Rig Type is R15, Custom or No Rig, detected "
             "on import; Anchored is turned off for meshes with rig data; 'Keep Zero Influence Bones' is off by default.",
     "url": "https://create.roblox.com/docs/art/modeling/3d-importer"},
    {"fact": "'A vertex can not be influenced by more than 4 bones or joints.' Bones 'must be frozen and have scale "
             "values set to 1, 1, 1' (rotation 0, 0, 0). 'The root bone or joint should always be set to 0, 0, 0.' 'Do "
             "not apply influences to the Root bone or joint.' The same page also says 'Only a single animation track "
             "can be exported with a mesh or model' (older than the Clip Editor posts below).",
     "url": "https://create.roblox.com/docs/art/modeling/specifications"},
    {"fact": "'you can now import both FBX and glTF files from the Animation Editor'; 'We also now support importing "
             "multiple animation clips in the same file at once'; imports are saved 'locally to the "
             "ServerStorage/RBX_ANIMSAVES folder', and 'a separate step is still required to upload them to Roblox'.",
     "url": "https://devforum.roblox.com/t/studio-beta-animation-clip-editor-improved-importing-and-gltf-support/4260501"},
    {"fact": "'Custom is useful for when you want to create non-humanoid characters with custom rigs.' 'You can now "
             "specify which animation track on the selected file you want'; 'which track to get the rest pose from' "
             "(Imported Rig (Zeroed Rotations) zeroes every bone's rotations first); imports go to ServerStorage's "
             "AnimSaves folder.",
     "url": "https://devforum.roblox.com/t/animation-import-improvements/4775593"},
]
RIG_UNCONFIRMED = [
    "Whether Studio keeps the root joint: it has no weight, and 'Keep Zero Influence Bones' is off by default. If the "
    "imported rig is missing it, import again with that option on.",
    "Whether every clip in the one .glb comes in (the Clip Editor posts say several clips per file; the older "
    "specifications line says one track per FBX).",
    "Whether a saved clip is a KeyframeSequence or a CurveAnimation (not stated).",
    "That the clips play facing the way the mesh faces in Studio (the turn is baked into every key).",
]

UNCONFIRMED = [
    "Whether the 3D Importer turns a glTF metallicRoughness texture (G roughness, B metal) and normalTexture into a "
    "SurfaceAppearance on its own, and with which ResampleMode (the docs only say glTF 'supports PBR textures'). If "
    "it does not, upload the four PNGs and run the Luau snippet.",
    "Whether the importer keeps glTF axes as they are (glTF and Roblox are both Y-up, right-handed), so a mesh "
    "facing -Z faces LookVector with World Forward = Front.",
    "What Scale Unit = Studs does with a glTF file, which by its spec is in metres: the docs say the default is "
    "Studs and do not list the other units. The exporter pre-scales to studs (setting mesh_units) so the default "
    "is right; check the imported MeshPart.Size.",
    "Whether Studio keeps the file's tangents or recomputes them (MikkTSpace or not). A mismatch shows as wrong "
    "shading across UV seams under a moving light.",
    "Whether Pixelated keeps all four maps point-sampled (the docs say every map follows the colour map's grid).",
    "Whether Roblox reads roughness/metalness grayscale and the normal map as linear data and the colour map as "
    "sRGB (not stated).",
    "Whether the flat-normal code 128 (ours) vs 127 (Roblox's example) makes a visible tilt (one 8-bit step, "
    "under half a degree).",
    "The largest MeshPart size in studs is not stated on the pages read.",
    "Whether the 1024 or the 4096 texture limit applies (the texture specifications page gives both).",
]


# settings ------------------------------------------------------------------------------------------------------------
def load_settings(overrides: list[str]) -> dict:
    s = {k: v for k, v in json.loads((HERE / "settings.json").read_text()).items() if not k.startswith("_")}
    for o in overrides:
        k, _, v = o.partition("=")
        if k not in s:
            raise SystemExit(f"unknown setting {k!r}; known: {', '.join(sorted(s))}")
        s[k] = json.loads(v) if v[:1] in "0123456789-[{tfn" else v
    if not (isinstance(s["upscale"], int) and s["upscale"] >= 1):
        raise SystemExit("upscale must be a whole number >= 1 (whole-pixel repeat)")
    if s["mesh_units"] not in ("studs", "metres"):
        raise SystemExit("mesh_units must be studs or metres")
    return s


# axes ----------------------------------------------------------------------------------------------------------------
AXIS = {"+z": (0, 1), "-z": (0, -1), "+x": (1, 0), "-x": (-1, 0)}  # (x, z) of the front direction


def turn_about_y(src: str, dst: str) -> tuple[np.ndarray, int]:
    """Exact rotation about +Y taking direction src to dst (both one of +x -x +z -z), and its angle in degrees."""
    if src not in AXIS or dst not in AXIS:
        raise SystemExit(f"front must be one of {sorted(AXIS)}; got {src!r} -> {dst!r}")
    a = math.atan2(*AXIS[dst]) - math.atan2(*AXIS[src])
    deg = round(math.degrees(a)) % 360
    c, s = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[deg]
    # Ry maps (x, y, z) -> (c x + s z, y, -s x + c z); (0,0,1) -> (s, 0, c)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], float), deg


# maps ----------------------------------------------------------------------------------------------------------------
def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    c = c / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb8(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0, 1)
    s = np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
    return np.round(s * 255).astype(np.uint8)


def to_u8(x: np.ndarray) -> np.ndarray:
    return np.clip(np.round(x), 0, 255).astype(np.uint8)


def repeat(a: np.ndarray, k: int) -> np.ndarray:
    return a if k == 1 else np.repeat(np.repeat(a, k, axis=0), k, axis=1)


def png_bytes(a: np.ndarray) -> bytes:
    mode = "L" if a.ndim == 2 else {3: "RGB", 4: "RGBA"}[a.shape[2]]
    b = io.BytesIO()
    Image.fromarray(a, mode).save(b, "PNG", optimize=False, compress_level=9)
    return b.getvalue()


def build_maps(g: GLB, mat: dict, s: dict) -> tuple[dict, list]:
    """The four SurfaceAppearance maps as uint8 arrays, at the master's size times upscale, plus a conversion log."""
    slots = material_maps(mat)
    for need in ("baseColor", "normal", "metallicRoughness"):
        if need not in slots:
            raise SystemExit(f"master has no {need} map")
    pbr = mat.get("pbrMetallicRoughness", {})
    log = []
    rgba = g.texture_pixels(slots["baseColor"]["index"])
    has_alpha = bool((rgba[..., 3] < 255).any())
    color = rgba if has_alpha else rgba[..., :3].copy()
    bcf = pbr.get("baseColorFactor", [1, 1, 1, 1])
    if any(abs(f - 1) > 1e-9 for f in bcf[:3]):
        color[..., :3] = linear_to_srgb8(srgb_to_linear(color[..., :3].astype(float)) * np.array(bcf[:3]))
        log.append(f"baseColorFactor {bcf[:3]} multiplied into the colour map in linear light")
    if s["ao_into_color"]:
        if "occlusion" not in slots:
            raise SystemExit("ao_into_color is on but the master has no occlusion map")
        ao = g.texture_pixels(slots["occlusion"]["index"])[..., 0] / 255.0
        k = float(s["ao_strength"]) * float(slots["occlusion"].get("strength", 1.0))
        mul = 1 - k * (1 - ao)
        color[..., :3] = linear_to_srgb8(srgb_to_linear(color[..., :3].astype(float)) * mul[..., None])
        log.append(f"occlusion (red) multiplied into the colour in linear light, strength {k}")
    else:
        log.append("occlusion map not used: SurfaceAppearance has no slot for it (setting ao_into_color is off)")

    nrm = g.texture_pixels(slots["normal"]["index"])[..., :3].copy()
    scale = float(slots["normal"].get("scale", 1.0))
    if abs(scale - 1) > 1e-9:
        v = nrm.astype(float) / 255 * 2 - 1
        v[..., :2] *= scale
        v /= np.linalg.norm(v, axis=2, keepdims=True) + 1e-12
        nrm = to_u8((v + 1) / 2 * 255)
        log.append(f"normalTexture.scale {scale} applied to x and y, renormalised")
    log.append("normal map copied as is: glTF and Roblox are both OpenGL (green up) tangent space")

    mr = g.texture_pixels(slots["metallicRoughness"]["index"])
    rf, mf = float(pbr.get("roughnessFactor", 1.0)), float(pbr.get("metallicFactor", 1.0))
    rough = mr[..., 1].copy() if rf == 1 else to_u8(mr[..., 1] * rf)
    metal = mr[..., 2].copy() if mf == 1 else to_u8(mr[..., 2] * mf)
    log.append(f"roughness = glTF green x roughnessFactor ({rf}); metalness = glTF blue x metallicFactor ({mf})")

    k = s["upscale"]
    maps = {"color": color, "normal": nrm, "roughness": rough, "metalness": metal}
    sizes = {n: a.shape[:2] for n, a in maps.items()}
    if len(set(sizes.values())) != 1:
        raise SystemExit(f"maps differ in size {sizes}; Roblox samples every map on the colour map's grid")
    maps = {n: repeat(a, k) for n, a in maps.items()}
    h, w = maps["color"].shape[:2]
    if max(h, w) > s["max_texture_px"]:
        raise SystemExit(f"maps would be {w}x{h}, over max_texture_px {s['max_texture_px']}")
    if k > 1:
        log.append(f"every map repeated {k}x{k} per texel (nearest upscale) to {w}x{h}")
    return maps, log


# mesh ----------------------------------------------------------------------------------------------------------------
def build_mesh(g: GLB, s: dict, front: str, height: float | None = None) -> tuple[dict, dict]:
    nodes = [n for n in g.J.get("nodes", []) if "mesh" in n]
    if len(nodes) != 1 or len(g.J["meshes"]) != 1 or len(g.J["meshes"][0]["primitives"]) != 1:
        raise SystemExit("expected one mesh node with one primitive (a static prop); rigs are not handled here")
    n = nodes[0]
    if any(k in n for k in ("matrix", "rotation", "scale", "translation")):
        raise SystemExit("mesh node has a transform; the M9 master contract forbids it")
    if n.get("skin") is not None and not g.J.get("skins"):
        raise SystemExit("mesh node names a skin the file does not have")
    p = g.J["meshes"][0]["primitives"][0]
    if p.get("mode", 4) != 4:
        raise SystemExit("primitive is not triangles")
    A = p["attributes"]
    for need in ("POSITION", "NORMAL", "TANGENT", "TEXCOORD_0"):
        if need not in A:
            raise SystemExit(f"master has no {need}")
    P = g.accessor(A["POSITION"]).astype(np.float64)
    N = g.accessor(A["NORMAL"]).astype(np.float64)
    T = g.accessor(A["TANGENT"]).astype(np.float64)
    UV = g.accessor(A["TEXCOORD_0"]).astype(np.float32)
    idx = g.accessor(p["indices"]).ravel().astype(np.uint32) if "indices" in p else np.arange(len(P), dtype=np.uint32)
    tris = len(idx) // 3
    if tris > s["max_triangles"]:
        raise SystemExit(f"{tris} triangles, over Roblox's {s['max_triangles']} per mesh")
    R, deg = turn_about_y(front, s["target_front"])
    k = 1.0 / float(s["metres_per_stud"]) if s["mesh_units"] == "studs" else 1.0
    grow = factor(height, P)
    k *= grow
    out = {
        "POSITION": ((P @ R.T) * k).astype(np.float32),
        "NORMAL": (N @ R.T).astype(np.float32),
        "TANGENT": np.concatenate([T[:, :3] @ R.T, T[:, 3:]], axis=1).astype(np.float32),
        "TEXCOORD_0": UV,
        "indices": idx,
    }
    info = {
        "triangles": tris, "vertices": len(P), "turned_about_y_deg": deg, "from_front": front,
        "to_front": s["target_front"], "scale": k, "units": s["mesh_units"],
        "uv": "unchanged (glTF top-left origin; the importer reads glTF UVs itself)",
        "tangent_w": "unchanged (a rotation keeps handedness)",
        "bounds": {"min": [round(float(x), 4) for x in out["POSITION"].min(0)],
                   "max": [round(float(x), 4) for x in out["POSITION"].max(0)]},
    }
    info["size"] = [round(b - a, 4) for a, b in zip(info["bounds"]["min"], info["bounds"]["max"])]
    info["_turn"], info["_k"], info["_grow"] = R, k, grow
    return out, info


def write_rigged_glb(mesh: dict, baked: "rig.Rig", maps: dict, mat_name: str, s: dict,
                     occlusion: np.ndarray | None) -> bytes:
    """The skinned mesh, its joints and every clip (all in studs, turned, root at the origin), with the maps embedded as
    write_glb does."""
    b = rig.Builder()
    doc = rig.skinned_doc(b, baked, mesh, mat_name, "pipeline export_roblox.py")
    metal_any = bool(maps["metalness"].any())
    mat = {"name": mat_name, "pbrMetallicRoughness": {"metallicFactor": 1.0 if metal_any else 0.0, "roughnessFactor": 1.0}}
    doc["materials"] = [mat]
    if s["embed_textures_in_glb"]:
        h, w = maps["roughness"].shape
        packed = np.zeros((h, w, 3), np.uint8)
        packed[..., 1] = maps["roughness"]
        packed[..., 2] = maps["metalness"]
        imgs = [("color", maps["color"]), ("normal", maps["normal"]), ("metallic_roughness", packed)]
        if s["keep_occlusion_in_glb"] and occlusion is not None:
            imgs.append(("occlusion", occlusion))
        doc["images"] = [{"bufferView": b.view(png_bytes(a)), "mimeType": "image/png", "name": n} for n, a in imgs]
        doc["samplers"] = [{"magFilter": NEAREST, "minFilter": NEAREST, "wrapS": CLAMP, "wrapT": CLAMP}]
        doc["textures"] = [{"sampler": 0, "source": i} for i in range(len(imgs))]
        mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
        mat["normalTexture"] = {"index": 1}
        mat["pbrMetallicRoughness"]["metallicRoughnessTexture"] = {"index": 2}
        if len(imgs) == 4:
            mat["occlusionTexture"] = {"index": 3}
    return b.glb(doc)


CUT_HOW = ("Set Transparency 1 on every skin_, cap_ and inside_ MeshPart after the import, and run the SurfaceAppearance snippet on the "
           "skin's MeshPart and on each skin_ one. To take a limb off at a place, on the server: Clone the model for the loose piece; on the animal set "
           "the whole skin's Transparency to 1 and show (0) the skin_ MeshPart of every piece not in the place's `loose` nor lost before, "
           "and caps.body; on the clone show only the skin_ MeshParts of `loose` and caps.limb, stop its Animator, and give it "
           "an unseen Part to fall by. If a lower place of that limb was cut before, hide its caps.body on the animal and show it on the clone, whose "
           "lost skin_ MeshParts stay hidden. inside_ MeshParts stay hidden unless the skin is taken off as well.")


def write_inside_glb(mesh: dict, g: GLB, got: tuple, R: np.ndarray, k: float, grow: float, maps: dict, mat_name: str,
                     s: dict, occlusion: np.ndarray | None, asset: dict) -> tuple[bytes, dict]:
    """<stem>_with_inside.glb (D61): the skin's file again with every inside mesh on the same bones, a MeshPart each, so one
    import brings both and a script hides or removes a limb's insides by name."""
    import with_inside as WI
    gi, ps = got
    skin, rigs = WI.baked(rig.read(g).grown(grow), ps, R, k, root_at_origin=True)
    out = GLB.read(write_rigged_glb(mesh, skin, maps, mat_name, s, occlusion))
    b = rig.Builder()
    b.blob, b.views, b.accessors = bytearray(out.bin), out.J["bufferViews"], out.J["accessors"]
    doc = {kk: v for kk, v in out.J.items() if kk not in ("buffers", "bufferViews", "accessors")}
    embed = s["embed_textures_in_glb"]
    if embed:
        doc["images"].append({"bufferView": b.view(png_bytes(WI.picture(gi))), "mimeType": "image/png", "name": "inside"})
        doc["textures"].append({"sampler": 0, "source": len(doc["images"]) - 1})
    slot = {"skin": 0}
    for p, r in zip(ps, rigs):
        if p.material not in slot:
            slot[p.material] = len(doc["materials"])
            pbr = {"metallicFactor": p.metallic, "roughnessFactor": p.roughness}
            if embed:
                pbr["baseColorTexture"] = {"index": len(doc["textures"]) - 1}
            doc["materials"].append({"name": f"inside_{p.material}", "pbrMetallicRoughness": pbr})
        if len(p.P) // 3 > s["max_triangles"]:
            raise SystemExit(f"the inside mesh {p.name} has {len(p.P) // 3} triangles; Roblox takes {s['max_triangles']} a mesh")
        WI.add_mesh(b, doc, r, p.mesh(R, k), p.name, slot[p.material], {"region": p.region, "material": p.material, "kind": p.kind, "piece": p.piece})
    return b.glb(doc), {
        "file": None, "meshes": [{"name": p.name, "region": p.region, "material": p.material, "triangles": len(p.P) // 3,
                                  "kind": p.kind, "piece": p.piece} for p in ps],
        "how": "Import this file in place of the plain one: each inside mesh is a MeshPart of its own on the same bones, named by "
               "its region and material. Hide or destroy a region's to lose that limb's insides. "
               "Run the SurfaceAppearance snippet with only the skin's MeshPart selected: its maps are the skin's.",
        **WI.cuts(asset, CUT_HOW),
        "not_tried": "a model of several skinned meshes has not been imported in Studio from here"}


def write_glb(mesh: dict, maps: dict, mat_name: str, s: dict, occlusion: np.ndarray | None) -> bytes:
    chunks: list[bytes] = []
    views: list[dict] = []

    def add(b: bytes, target: int | None = None) -> int:
        off = sum(len(c) for c in chunks)
        chunks.append(b + b"\0" * (-len(b) % 4))
        v = {"buffer": 0, "byteOffset": off, "byteLength": len(b)}
        if target:
            v["target"] = target
        views.append(v)
        return len(views) - 1

    acc = []
    attrs = {}
    for name, t in (("POSITION", "VEC3"), ("NORMAL", "VEC3"), ("TANGENT", "VEC4"), ("TEXCOORD_0", "VEC2")):
        a = np.ascontiguousarray(mesh[name], "<f4")
        x = {"bufferView": add(a.tobytes(), 34962), "componentType": 5126, "count": len(a), "type": t}
        if name == "POSITION":
            x["min"] = [float(v) for v in a.min(0)]
            x["max"] = [float(v) for v in a.max(0)]
        acc.append(x)
        attrs[name] = len(acc) - 1
    ix = mesh["indices"]
    small = ix.max() < 65536
    ib = ix.astype("<u2" if small else "<u4").tobytes()
    acc.append({"bufferView": add(ib, 34963), "componentType": 5123 if small else 5125, "count": len(ix),
                "type": "SCALAR"})
    prim = {"attributes": attrs, "indices": len(acc) - 1, "material": 0}
    metal_any = bool(maps["metalness"].any())
    mat = {"name": mat_name, "pbrMetallicRoughness": {"metallicFactor": 1.0 if metal_any else 0.0,
                                                      "roughnessFactor": 1.0}}
    doc = {"asset": {"version": "2.0", "generator": "pipeline export_roblox.py"},
           "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": mat_name}],
           "meshes": [{"name": mat_name, "primitives": [prim]}], "materials": [mat], "accessors": acc}
    if s["embed_textures_in_glb"]:
        h, w = maps["roughness"].shape
        packed = np.zeros((h, w, 3), np.uint8)
        packed[..., 1] = maps["roughness"]
        packed[..., 2] = maps["metalness"]
        imgs = [("color", maps["color"]), ("normal", maps["normal"]), ("metallic_roughness", packed)]
        if s["keep_occlusion_in_glb"] and occlusion is not None:
            imgs.append(("occlusion", occlusion))
        doc["images"] = [{"bufferView": add(png_bytes(a)), "mimeType": "image/png", "name": n} for n, a in imgs]
        doc["samplers"] = [{"magFilter": NEAREST, "minFilter": NEAREST, "wrapS": CLAMP, "wrapT": CLAMP}]
        doc["textures"] = [{"sampler": 0, "source": i} for i in range(len(imgs))]
        mat["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
        mat["normalTexture"] = {"index": 1}
        mat["pbrMetallicRoughness"]["metallicRoughnessTexture"] = {"index": 2}
        if len(imgs) == 4:
            mat["occlusionTexture"] = {"index": 3}
    binary = b"".join(chunks)
    doc["buffers"] = [{"byteLength": len(binary)}]
    doc["bufferViews"] = views
    text = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
    return GLB(text, binary, doc).to_bytes()


# luau ----------------------------------------------------------------------------------------------------------------
FIDELITY = {"hull": "Hull", "box": "Box"}


def luau(stem: str, s: dict, files: dict, fidelity: str, anchored: bool) -> str:
    return f"""--!strict
-- {stem}: SurfaceAppearance set-up for Roblox Studio. Written by export_roblox.py; regenerate rather than edit.
-- Run in Studio's command bar (the map properties are PluginSecurity, so game scripts cannot set them).
-- 1. Import {files['mesh']} with File > Import 3D (Scale Unit: {'Studs' if s['mesh_units'] == 'studs' else 'the file is in metres'}).
-- 2. Upload the four PNGs (Asset Manager > Import, or the Importer) and paste their asset ids below.
-- 3. Select the imported MeshPart, or the Model holding it, and run this.

local IDS: {{ [string]: number }} = {{
	ColorMap = 0, -- {files['color']}
	NormalMap = 0, -- {files['normal']}
	RoughnessMap = 0, -- {files['roughness']}
	MetalnessMap = 0, -- {files['metalness']}
}}

local RESAMPLE = Enum.ResamplerMode.{s['resample_mode']} -- Pixelated = nearest neighbour (pixel art stays sharp)
local ALPHA = Enum.AlphaMode.{s['alpha_mode']}
local COLLISION = Enum.CollisionFidelity.{fidelity}
local ANCHORED = {'true' if anchored else 'false'}

for name, id in IDS do
	assert(id ~= 0, "fill in the asset id for " .. name)
end

local Selection = game:GetService("Selection")
local ChangeHistoryService = game:GetService("ChangeHistoryService")

local parts: {{ MeshPart }} = {{}}
for _, picked in Selection:Get() do
	if picked:IsA("MeshPart") then
		table.insert(parts, picked)
	end
	for _, d in picked:GetDescendants() do
		if d:IsA("MeshPart") then
			table.insert(parts, d)
		end
	end
end
assert(#parts > 0, "select the imported MeshPart or its Model first")

local recording = ChangeHistoryService:TryBeginRecording("{stem} SurfaceAppearance")
for _, part in parts do
	local sa = part:FindFirstChildOfClass("SurfaceAppearance") or Instance.new("SurfaceAppearance")
	sa.ColorMapContent = Content.fromAssetId(IDS.ColorMap)
	sa.NormalMapContent = Content.fromAssetId(IDS.NormalMap)
	sa.RoughnessMapContent = Content.fromAssetId(IDS.RoughnessMap)
	sa.MetalnessMapContent = Content.fromAssetId(IDS.MetalnessMap)
	sa.ResampleMode = RESAMPLE
	sa.AlphaMode = ALPHA
	sa.Parent = part
	part.Anchored = ANCHORED
	local ok, err = pcall(function()
		part.CollisionFidelity = COLLISION
	end)
	if not ok then
		warn("CollisionFidelity not set (" .. tostring(err) .. "); set it to " .. COLLISION.Name .. " in Properties")
	end
end
if recording then
	ChangeHistoryService:FinishRecording(recording, Enum.FinishRecordingOperation.Commit)
end
print(("{stem}: SurfaceAppearance set on %d MeshPart(s)"):format(#parts))
"""


# main ----------------------------------------------------------------------------------------------------------------
def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def export(export_dir: Path, s: dict, out: Path | None = None, height: float | None = None) -> list[Path]:
    """Write the Roblox folder; return the files written (manifest last)."""
    export_dir = Path(export_dir)
    asset = json.loads((export_dir / "asset.json").read_text())
    master_file = export_dir / asset["master"]["file"]
    raw = master_file.read_bytes()
    if sha(raw) != asset["master"]["sha256"]:
        raise SystemExit("master.glb does not match the sha256 in asset.json; re-run the master step")
    stem = asset["stem"]
    g = GLB.read(raw)
    if len(g.J.get("materials", [])) != 1:
        raise SystemExit("expected one material")
    mat = g.J["materials"][0]
    front = (asset.get("axes") or {}).get("front") or "+z"
    if (asset.get("axes") or {}).get("up", "+y") != "+y":
        raise SystemExit("asset.json says up is not +y; the master contract is glTF Y-up")

    mesh, mesh_info = build_mesh(g, s, front, height)
    R, k, grow = (mesh_info.pop(x) for x in ("_turn", "_k", "_grow"))
    rigged = bool(asset.get("rig") or g.J.get("skins"))
    baked = rig_info = None
    if rigged:
        try:
            baked, rig_how = rig.bake(rig.read(g).grown(grow), R, k, root_at_origin=True)
        except rig.RigError as e:
            raise SystemExit(f"rig: {e}")
    maps, map_log = build_maps(g, mat, s)
    occl = None
    if s["keep_occlusion_in_glb"] and "occlusion" in material_maps(mat):
        occl = repeat(g.texture_pixels(material_maps(mat)["occlusion"]["index"])[..., :3], s["upscale"])

    fid = s["collision_fidelity"]
    if fid == "from_asset":
        fid = FIDELITY.get(((asset.get("collider") or {}).get("suggest") or "").lower(), "Default")
    anchored = bool(asset.get("static", True))

    out = Path(out) if out else export_dir / "roblox"
    out.mkdir(parents=True, exist_ok=True)
    names = {"mesh": f"{stem}.glb", "color": f"{stem}_color.png", "normal": f"{stem}_normal.png",
             "roughness": f"{stem}_roughness.png", "metalness": f"{stem}_metalness.png",
             "luau": f"{stem}_surface_appearance.luau"}
    if rigged:
        mesh_bytes = write_rigged_glb(mesh, baked, maps, mat.get("name", stem), s, occl)
        rows = rig.check(GLB.read(mesh_bytes), root_at_origin=True)
        bad = [f"[{r['check']}] {r['msg']}" for r in rows if r["status"] == "FAIL"]
        if bad:
            raise SystemExit("the rigged glb breaks Roblox's rules: " + "; ".join(bad))
        rig_info = {
            "rig_type": "Custom (not R15: the joints keep the model's own names)",
            "joints": [baked.nodes[j].get("name", str(j)) for j in baked.joints],
            "root": rig_how["root"], "baked": {kk: v for kk, v in rig_how.items() if kk != "root"},
            "clips": rig.clips_of(baked), "checks": rows,
            "clips_in_studio": "Studio's Animation Clip Editor imports the clips from this .glb (several per file); they are "
                               "saved in ServerStorage/RBX_ANIMSAVES (AnimSaves) under each clip's name. Uploading them is "
                               "a separate step the person does; this exporter uploads nothing.",
        }
    else:
        mesh_bytes = write_glb(mesh, maps, mat.get("name", stem), s, occl)
    inside = None
    if rigged and asset.get("inside"):
        import with_inside as WI
        try:
            both, inside = write_inside_glb(mesh, g, WI.read(export_dir, asset), R, k, grow, maps, mat.get("name", stem), s, occl, asset)
        except (rig.RigError, ValueError) as e:
            raise SystemExit(f"inside parts: {e}")
        names["with_inside"] = inside["file"] = f"{stem}_with_inside.glb"
    blobs = {
        "mesh": mesh_bytes,
        **{k: png_bytes(maps[k]) for k in ("color", "normal", "roughness", "metalness")},
        "luau": luau(stem, s, names, fid, anchored).encode(),
        **({"with_inside": both} if inside else {}),
    }
    what = {
        "mesh": "mesh for Studio's 3D Importer (File > Import 3D)" +
                ("; colour, normal and metallic-roughness maps embedded" if s["embed_textures_in_glb"] else ""),
        "color": "SurfaceAppearance.ColorMap", "normal": "SurfaceAppearance.NormalMap (OpenGL, tangent space)",
        "roughness": "SurfaceAppearance.RoughnessMap (grayscale)", "metalness": "SurfaceAppearance.MetalnessMap (grayscale)",
        "luau": "Studio command-bar snippet: SurfaceAppearance from the uploaded asset ids",
        "with_inside": "the same model with its inside parts, each region and material a mesh of its own (D61)",
    }
    written = []
    files = {}
    for k, b in blobs.items():
        p = out / names[k]
        p.write_bytes(b)
        written.append(p)
        files[names[k]] = {"what": what[k], "bytes": len(b), "sha256": sha(b)}
    h, w = maps["color"].shape[:2]
    manifest = {
        "format": FORMAT, "version": VERSION, "engine": "roblox", "stem": stem,
        **({} if height is None else {"height_m": height}),
        "master": {"file": f"../{asset['master']['file']}", "sha256": asset["master"]["sha256"]},
        "settings": s,
        "files": files,
        "mesh": mesh_info,
        "maps": {"size": [w, h], "upscale": s["upscale"], "conversions": map_log,
                 "metal_any": bool(maps["metalness"].any()), "colour_has_alpha": maps["color"].ndim == 3 and maps["color"].shape[2] == 4},
        "nearest": {
            "survives": "yes, by setting: SurfaceAppearance.ResampleMode = Pixelated (nearest neighbour); the Luau "
                        "snippet sets it. Unconfirmed in Studio.",
            "upscaled_maps": s["upscale"] > 1,
            "fallback": "set upscale to 4 (256 -> 1024 px, whole-pixel repeat) if Pixelated does not hold",
            "distance": "mipmaps still blend pixel art at a distance (docs)",
        },
        "studio_steps": [
            f"File > Import 3D > {names['mesh']}. Leave Scale Unit at Studs" if s["mesh_units"] == "studs"
            else f"File > Import 3D > {names['mesh']}. Set Scale Unit to the file's metres",
            "World Forward = Front, World Up = Top (the defaults)",
            "Upload the four PNGs and note their asset ids",
            f"Select the imported MeshPart, paste the ids into {names['luau']}, run it in the command bar",
        ],
        "collision_fidelity": fid, "anchored": anchored,
        "facts": FACTS,
        "only_in_studio": UNCONFIRMED,
    }
    if rigged:
        manifest["rig"] = rig_info
        manifest["facts"] = FACTS + RIG_FACTS
        manifest["only_in_studio"] = UNCONFIRMED + RIG_UNCONFIRMED
        manifest["studio_steps"][0] += " (Rig Type: Custom; turn on Keep Zero Influence Bones so the root joint stays)"
        manifest["studio_steps"].append(f"Animation Clip Editor: import {names['mesh']} to bring in its clips "
                                        f"({', '.join(c['name'] for c in rig_info['clips'])}); upload them yourself")
    if inside:
        manifest["inside"] = inside
    mp = out / "manifest.json"
    mp.write_bytes((json.dumps(manifest, indent=1, sort_keys=False) + "\n").encode())
    written.append(mp)
    return written


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("export_dir")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--out")
    ap.add_argument("--height", type=height_arg, help="the asset's real height in metres")
    a = ap.parse_args()
    for p in export(Path(a.export_dir), load_settings(a.set), a.out, a.height):
        print(p)


if __name__ == "__main__":
    main()
