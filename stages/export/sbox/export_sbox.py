#!/usr/bin/env python3
"""s&box exporter (roadmap M10): one master GLB + asset.json in, a folder an s&box project can drop into Assets/ out.

    python -B export_sbox.py EXPORT_DIR [--settings settings.json] [--set key=value ...] [--out DIR] [--height METRES]

EXPORT_DIR is an asset's export folder (asset.json + master.glb, as master.py writes it). The exporter reads only
those two files and writes EXPORT_DIR/sbox/ (or --out):

    models/<folder>/<stem>/<stem>.obj, <stem>.mtl, <stem>.vmdl     static prop mesh + ModelDoc file
    models/<folder>/<stem>/<stem>.fbx, <stem>.vmdl                 instead, for a rigged master: mesh, skeleton, every clip
    materials/<folder>/<stem>/<stem>.vmat                          complex.shader material
    textures/<folder>/<stem>/<stem>_color|_normal|_rough|_ao[|_metal].png
    manifest.json                                                  what each file is, how it was converted, hashes

--height: how tall the asset stands in the real world, lowest point to highest. The mesh is written at that size (the
master is not changed); without it, at the size the master has.

It prints the list of files it wrote (JSON) and never edits asset.json. Output is a pure function of the two input
files and the settings: no timestamps, no absolute paths, fixed number formats and PNG settings, so a re-run is
byte for byte the same.

Why these choices (sources in manifest.json "engine_facts"):
- Mesh as OBJ: ModelDoc imports FBX, OBJ, VOX, DMX, SMD; glTF is not listed and sbox-public has no glTF importer.
  OBJ keeps glTF axes (Y up, +Z front) and is written in inches, import_scale 1.0 (the pattern in Stephen's
  mlg-farming s&box project, where it imports upright). OBJ carries no tangents: s&box makes its own.
- A rigged master as one FBX (../fbx.py, D67): in centimetres, and the .vmdl's ModelModifier_ScaleAndMirror makes them
  inches. Never import_scale: it scales the mesh and leaves the clips, so every bone is stretched. The clips are AnimFile
  nodes on that one file, told apart by `take`. Inside parts (D61) are left out, and the manifest says so.
- Material: shaders/complex.shader with TextureColor / TextureNormal / TextureRoughness / TextureAmbientOcclusion,
  and TextureMetalness (F_METALNESS_TEXTURE) only when the metal channel varies; a uniform metal value goes in
  g_flMetalness. glTF factors are baked into the texels (complex's g_flRoughnessScaleFactor is an exponent).
- Nearest: complex/standard samples colour and normal with an anisotropic sampler and AO/metal with a trilinear one;
  neither a .vmat nor the texture compile settings can ask for point sampling. So every map is nearest-upscaled.
Nothing here is specific to one asset.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "master"), str(HERE.parent)]
import fbx  # noqa: E402
import rig as rigs  # noqa: E402
from engines import factor, height_arg  # noqa: E402
from glb import GLB, material_maps, world_matrices  # noqa: E402  (a3's own GLB reader)

EXPORTER = "pipeline s&box exporter"
VERSION = 1
FMT_V = "{:.5f}"  # inches: 0.00001 in = 0.25 micrometre
FMT_N = "{:.6f}"
FMT_T = "{:.7f}"  # uv: 1e-7 against a texel of 1/4096 = 2.4e-4


class ExportError(ValueError):
    pass


# settings ---------------------------------------------------------------------------------------------------------
def load_settings(path: Path, overrides: list[str]) -> dict:
    s = {k: v for k, v in json.loads(path.read_text()).items() if not k.startswith("_")}
    for o in overrides:
        k, _, v = o.partition("=")
        if k not in s:
            raise ExportError(f"unknown setting {k!r} (settings: {', '.join(sorted(s))})")
        try:
            s[k] = json.loads(v)
        except ValueError:
            s[k] = v
    if s["turn"] not in ("as_is", "to_front"):
        raise ExportError("turn must be as_is or to_front")
    if s["normal_green"] not in ("opengl", "directx"):
        raise ExportError("normal_green must be opengl or directx")
    if s["roughness_input"] not in ("roughness", "gloss"):
        raise ExportError("roughness_input must be roughness or gloss")
    if s["collision"] not in ("hull_from_render", "none"):
        raise ExportError("collision must be hull_from_render or none")
    if not (s["upscale"] == 1 or (isinstance(s["upscale"], int) and s["upscale"] > 0 and s["upscale"] % 4 == 0)):
        raise ExportError("upscale must be 1 or a positive multiple of 4")
    if not re.fullmatch(r"[a-z0-9_]+", s["folder"]):
        raise ExportError("folder must be lower-case letters, digits and _")
    return s


# reading the master ---------------------------------------------------------------------------------------------------
def read_master(export_dir: Path) -> tuple[dict, GLB, bytes]:
    asset = json.loads((export_dir / "asset.json").read_text())
    if asset.get("format") != "pipeline-asset":
        raise ExportError("asset.json is not a pipeline-asset manifest")
    name = (asset.get("master") or {}).get("file", "master.glb")
    data = (export_dir / name).read_bytes()
    want = (asset.get("master") or {}).get("sha256")
    if want and hashlib.sha256(data).hexdigest() != want:
        raise ExportError(f"{name} does not match the sha256 in asset.json; re-run the master step")
    return asset, GLB.read(data), data


def check_supported(asset: dict, g: GLB) -> bool:
    """This exporter does one mesh with one material, rigged (True) or not. Say plainly what it refuses."""
    J = g.J
    rigged = bool(asset.get("rig") or J.get("skins") or J.get("animations"))
    if rigged and not J.get("skins"):
        raise ExportError("asset.json or the clips say the master is rigged, but it has no skin")
    mesh_nodes = [n for n in J.get("nodes", []) if "mesh" in n]
    if len(J.get("meshes", [])) != 1 or len(mesh_nodes) != 1 or len(J["meshes"][0]["primitives"]) != 1:
        raise ExportError("expected one mesh with one primitive on one node")
    prim = J["meshes"][0]["primitives"][0]
    if prim.get("mode", 4) != 4:
        raise ExportError("only triangle lists are supported")
    for a in ("POSITION", "NORMAL", "TEXCOORD_0"):
        if a not in prim["attributes"]:
            raise ExportError(f"primitive has no {a}")
    if len(J.get("materials", [])) != 1 or prim.get("material", 0) != 0:
        raise ExportError("expected exactly one material")
    m = J["materials"][0]
    if m.get("alphaMode", "OPAQUE") != "OPAQUE":
        raise ExportError("only opaque materials are supported")
    maps = material_maps(m)
    for k in ("baseColor", "metallicRoughness", "normal", "occlusion"):
        if k not in maps:
            raise ExportError(f"material has no {k} texture (the master contract requires it)")
        if maps[k].get("texCoord", 0) != 0 or "extensions" in maps[k]:
            raise ExportError(f"{k}: only texCoord 0 with no texture transform is supported")
    return rigged


def mesh_arrays(g: GLB) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    prim = g.J["meshes"][0]["primitives"][0]
    a = prim["attributes"]
    P = g.accessor(a["POSITION"]).astype(np.float64)
    N = g.accessor(a["NORMAL"]).astype(np.float64)
    UV = g.accessor(a["TEXCOORD_0"]).astype(np.float64)
    F = g.accessor(prim["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in prim else np.arange(len(P)).reshape(-1, 3)
    node = next(i for i, n in enumerate(g.J["nodes"]) if "mesh" in n)
    M = world_matrices(g.J)[node]
    if not np.allclose(M, np.eye(4)):
        P = P @ M[:3, :3].T + M[:3, 3]
        N = N @ np.linalg.inv(M[:3, :3])  # inverse transpose
        N /= np.linalg.norm(N, axis=1, keepdims=True)
        if np.linalg.det(M[:3, :3]) < 0:
            F = F[:, ::-1]
    return P, N, UV, F


def turn_matrix(front: str, mode: str) -> tuple[np.ndarray, int]:
    """Rotation about +Y that takes the declared front to +Z (to_front), or identity (as_is)."""
    vec = {"+z": (0, 1), "-z": (0, -1), "+x": (1, 0), "-x": (-1, 0)}
    if mode == "as_is" or front not in vec:
        return np.eye(3), 0
    fx, fz = vec[front]
    th = -math.atan2(fx, fz)
    c, s = round(math.cos(th)), round(math.sin(th))  # quarter turns only: exact
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], float), round(math.degrees(th)) % 360


# textures -----------------------------------------------------------------------------------------------------------
def png(arr: np.ndarray) -> bytes:
    mode = "L" if arr.ndim == 2 else "RGB"
    f = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(arr), mode).save(f, "PNG", compress_level=9, optimize=False)
    return f.getvalue()


def nearest_up(arr: np.ndarray, k: int) -> np.ndarray:
    return arr if k == 1 else np.repeat(np.repeat(arr, k, axis=0), k, axis=1)


def upscale_for(size: int, s: dict) -> int:
    k = s["upscale"]
    # then powers of two that are multiples of 4 (BC blocks; the first log2(k) mips stay exact copies of the texels)
    for c in [k] + [2 ** i for i in range(12, 1, -1) if 2 ** i < k] + [1]:
        if c == 1 or size * c <= s["max_texture"]:
            return c
    return 1


def srgb_encode(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055


def build_maps(g: GLB, s: dict) -> tuple[dict, dict, dict]:
    """name -> 2-D/3-D uint8 array at master size; per-map notes; values for the .vmat."""
    m = g.J["materials"][0]
    pbr = m.get("pbrMetallicRoughness", {})
    maps = material_maps(m)
    px = {k: g.texture_pixels(v["index"]) for k, v in maps.items()}
    out, notes, vm = {}, {}, {}

    alpha = px["baseColor"][..., 3]
    out["color"] = px["baseColor"][..., :3]
    f = pbr.get("baseColorFactor", [1, 1, 1, 1])
    vm["tint"] = [srgb_encode(c) for c in f[:3]]
    notes["color"] = {"from": "baseColorTexture RGB (sRGB)", "conversion": "copied" + (
        "" if f[:3] == [1, 1, 1] else "; baseColorFactor (linear) goes in g_vColorTint, sRGB-encoded"),
        "alpha_dropped": bool((alpha < 255).any())}

    n = px["normal"][..., :3].copy()
    scale = maps["normal"].get("scale", 1.0)
    conv = ["copied"]
    if scale != 1.0:
        v = n.astype(np.float64) / 255 * 2 - 1
        v[..., :2] *= scale
        v /= np.linalg.norm(v, axis=-1, keepdims=True)
        n = np.round((v + 1) / 2 * 255).clip(0, 255).astype(np.uint8)
        conv = [f"normalTexture.scale {scale} baked in (xy scaled, renormalised)"]
    if s["normal_green"] == "directx":
        n[..., 1] = 255 - n[..., 1]
        conv.append("green flipped (DirectX)")
    out["normal"] = n
    notes["normal"] = {"from": "normalTexture RGB (tangent space, OpenGL +Y)", "conversion": "; ".join(conv),
                       "green": s["normal_green"]}

    rf = pbr.get("roughnessFactor", 1.0)
    G = px["metallicRoughness"][..., 1]
    out["rough"] = G.copy() if rf == 1.0 else np.round(G * rf).clip(0, 255).astype(np.uint8)
    conv = "copied" if rf == 1.0 else f"times roughnessFactor {rf}"
    if s["roughness_input"] == "gloss":
        out["rough"] = 255 - out["rough"]
        conv += "; inverted to gloss (roughness_input = gloss)"
    notes["rough"] = {"from": "metallicRoughnessTexture G (linear, white = rough)", "conversion": conv,
                      "written_as": s["roughness_input"]}

    st = maps["occlusion"].get("strength", 1.0)
    R = px["occlusion"][..., 0]
    out["ao"] = R.copy() if st == 1.0 else np.round(255 - st * (255 - R.astype(np.float64))).clip(0, 255).astype(np.uint8)
    notes["ao"] = {"from": "occlusionTexture R (linear)", "conversion": "copied" if st == 1.0 else f"1 + {st} * (r - 1)"}

    mf = pbr.get("metallicFactor", 1.0)
    B = px["metallicRoughness"][..., 2]
    metal = B.copy() if mf == 1.0 else np.round(B * mf).clip(0, 255).astype(np.uint8)
    if len(np.unique(metal)) == 1:
        vm["metalness"] = float(metal.flat[0]) / 255
        notes["metal"] = {"from": "metallicRoughnessTexture B x metallicFactor",
                          "conversion": f"uniform ({int(metal.flat[0])}/255 in every texel): no texture, g_flMetalness"}
    else:
        out["metal"] = metal
        vm["metalness"] = None
        notes["metal"] = {"from": "metallicRoughnessTexture B (linear)",
                          "conversion": "copied" if mf == 1.0 else f"times metallicFactor {mf}"}
    samplers = {k: g.sampler_of(v["index"]) for k, v in maps.items()}
    return out, notes, {**vm, "samplers": samplers}


# text files ---------------------------------------------------------------------------------------------------------
def write_obj(name: str, P: np.ndarray, N: np.ndarray, UV: np.ndarray, F: np.ndarray, head: list[str]) -> bytes:
    L = [f"# {h}" for h in head] + [f"mtllib {name}.mtl", f"o {name}", f"usemtl {name}"]
    L += ["v " + " ".join(FMT_V.format(c + 0.0) for c in p) for p in P]
    L += ["vt " + FMT_T.format(u + 0.0) + " " + FMT_T.format(1.0 - v + 0.0) for u, v in UV]  # OBJ: v up from the bottom
    L += ["vn " + " ".join(FMT_N.format(c + 0.0) for c in n) for n in N]
    L += ["f " + " ".join(f"{i + 1}/{i + 1}/{i + 1}" for i in tri) for tri in F]
    return ("\n".join(L) + "\n").encode()


CLIP_NODE = """
					{{
						_class = "AnimFile"
						name = "{name}"
						activity_name = ""
						activity_weight = 1
						weight_list_name = ""
						fade_in_time = 0.2
						fade_out_time = 0.2
						looping = {loop}
						delta = false
						worldSpace = false
						hidden = false
						anim_markup_ordered = false
						disable_compression = false
						disable_interpolation = false
						enable_scale = {scaled}
						source_filename = "{file}"
						start_frame = -1
						end_frame = -1
						framerate = -1.0
						take = {take}
						reverse = false
					}},"""


def modifier_scale(s: dict) -> float:
    """Centimetres to the engine's units."""
    return round(s["units_per_metre"] / 100, 9)


def kv3_vmdl(obj_path: str, vmat_path: str, s: dict, made: fbx.Written | None = None) -> bytes:
    """The ModelDoc file. `made`: the mesh file is this FBX, with a skeleton and clips."""
    physics = scale = clips = ""
    kv = lambda t: t.replace("\\", "\\\\").replace('"', '\\"')  # noqa: E731
    if made:
        scale = f"""
			{{
				_class = "ModelModifierList"
				children =
				[
					{{
						_class = "ModelModifier_ScaleAndMirror"
						note = "The FBX is in centimetres. This scales the mesh, the bones and the clips; import_scale would leave the clips."
						scale = {modifier_scale(s)}
						mirror_x = false
						mirror_y = false
						mirror_z = false
						flip_bone_forward = false
						swap_left_and_right_bones = false
					}},
				]
			}},"""
        if made.clips:
            nodes = "".join(CLIP_NODE.format(name=kv(c["name"]), loop=str(c["loop"]).lower(), scaled=str(made.scaled).lower(),
                                             file=obj_path, take=c["take"]) for c in made.clips)
            clips = f"""
			{{
				_class = "AnimationList"
				children =
				[{nodes}
				]
				default_root_bone_name = ""
			}},"""
    if s["collision"] == "hull_from_render":
        physics = f"""
			{{
				_class = "PhysicsShapeList"
				children =
				[
					{{
						_class = "PhysicsHullFromRender"
						parent_bone = ""
						surface_prop = "{s['surface_prop']}"
						collision_tags = "solid"
						faceMergeAngle = 20.0
						maxHullVertices = {int(s['max_hull_vertices'])}
					}},
				]
			}},"""
    text = f"""<!-- kv3 encoding:text:version{{e21c7f3c-8a33-41c5-9977-a76d3a32aa0d}} format:modeldoc30:version{{8c2d7a91-9c42-4bf0-883a-5a3b1762d4f1}} -->
{{
	rootNode =
	{{
		_class = "RootNode"
		children =
		[{scale}
			{{
				_class = "MaterialGroupList"
				children =
				[
					{{
						_class = "DefaultMaterialGroup"
						remaps = [  ]
						use_global_default = true
						global_default_material = "{vmat_path}"
					}},
				]
			}},
			{{
				_class = "RenderMeshList"
				children =
				[
					{{
						_class = "RenderMeshFile"
						filename = "{obj_path}"
						import_translation = [ 0.0, 0.0, 0.0 ]
						import_rotation = [ 0.0, 0.0, 0.0 ]
						import_scale = 1.0
						align_origin_x_type = "None"
						align_origin_y_type = "None"
						align_origin_z_type = "None"
						parent_bone = ""
						import_filter =
						{{
							exclude_by_default = false
							exception_list = [  ]
						}}
					}},
				]
			}},{clips}{physics}
		]
		model_archetype = ""
		primary_associated_entity = ""
		anim_graph_name = ""
		base_model_name = ""
	}}
}}
"""
    return text.encode()


def vmat(paths: dict, vm: dict, s: dict, sha: str) -> bytes:
    t = vm["tint"]
    L = [f"// {EXPORTER} v{VERSION}, from master.glb sha256 {sha[:16]}. Re-run the exporter rather than editing.", "",
         "Layer0", "{", f'\tshader "{s["shader"]}"', ""]
    if vm["metalness"] is None:
        L += ['\tF_METALNESS_TEXTURE "1"', ""]
    L += ["\t//---- Ambient Occlusion ----",
          f'\tTextureAmbientOcclusion "{paths["ao"]}"',
          f'\tg_flAmbientOcclusionDirectDiffuse "{s["ao_direct_diffuse"]:.3f}"',
          f'\tg_flAmbientOcclusionDirectSpecular "{s["ao_direct_specular"]:.3f}"', "",
          "\t//---- Color ----",
          f'\tTextureColor "{paths["color"]}"',
          f'\tg_vColorTint "[{t[0]:.6f} {t[1]:.6f} {t[2]:.6f} 0.000000]"',
          '\tg_flModelTintAmount "1.000"', "",
          "\t//---- Metalness ----"]
    L += [f'\tTextureMetalness "{paths["metal"]}"'] if vm["metalness"] is None else [f'\tg_flMetalness "{vm["metalness"]:.3f}"']
    L += ["", "\t//---- Normal ----", f'\tTextureNormal "{paths["normal"]}"', "",
          "\t//---- Roughness ----", f'\tTextureRoughness "{paths["rough"]}"', '\tg_flRoughnessScaleFactor "1.000"', "",
          "\t//---- Texture Coordinates ----", '\tg_vTexCoordOffset "[0.000 0.000]"', '\tg_vTexCoordScale "[1.000 1.000]"',
          "}", ""]
    return "\n".join(L).encode()


ENGINE_FACTS = {
    "model_formats": {"fact": "ModelDoc imports DMX, SMD, FBX, OBJ, VOX; glTF is not listed. sbox-public's mesh import/export utilities accept .obj/.fbx/.dmx only.",
                      "sources": ["https://sbox.game/dev/doc/editor/model-editor",
                                  "https://github.com/Facepunch/sbox-public/blob/master/engine/Sandbox.Tools/Utility/Utility.ImportPolygonMesh.cs"]},
    "units": {"fact": "1 unit = 1 inch. No official sbox.game page found that states it. Evidence: Stephen's mlg-farming CLAUDE.md says 1 unit = 1 inch and its inch OBJs import at import_scale 1.0; ModelDoc's own spawnpoint.vmdl uses import_scale 0.3937 on an FBX (0.3937 = cm to inches; that the FBX is in cm is an inference); a community Lab page says the engine uses inches.",
              "sources": ["https://github.com/Facepunch/sbox-public/blob/master/game/core/models/editor/spawnpoint.vmdl",
                          "https://sbox.game/thelab/inchconverter"]},
    "obj_axes": {"fact": "OBJ written Y up, +Z front (glTF axes); s&box's OBJ import converts to its Z-up frame itself. From pipeline-legacy:scripts/psx_lowpoly.py and the mlg-farming OBJs (Y up, feet on 0, import_rotation 0), not from an official doc.",
                 "sources": ["ai-asset-pipeline:scripts/psx_lowpoly.py (docstring)", "mlg-farming:Assets/models/psx/*.obj"]},
    "roughness_input": {"fact": "TextureRoughness is declared Linear with processor \"Inverse\" and is then packed with the normal (HemiOctIsoRoughness_RG_B); standard.shader reads the packed channel as roughness. Whether the input should be roughness (white = rough, the slot's name and _rough suffix) or gloss could not be settled from source. Written as roughness by default.",
                        "sources": ["https://github.com/Facepunch/sbox-public/blob/master/game/core/shaders/sbox/standard_material_inputs.slangh",
                                    "https://github.com/Facepunch/sbox-public/blob/master/game/core/shaders/standard.shader"]},
    "material": {"fact": "complex.shader is aliased to standard.shader with packing 0. Inputs TextureColor (sRGB), TextureNormal (linear, NormalizeNormals), TextureRoughness (linear), TextureAmbientOcclusion (linear, red), TextureMetalness under F_METALNESS_TEXTURE (packed into colour alpha). Normal + roughness are packed into one hemi-octahedral texture by the compiler.",
                 "sources": ["https://github.com/Facepunch/sbox-public/blob/master/engine/Borealis.Source2/Shaders/ShaderAliases.cs",
                             "https://github.com/Facepunch/sbox-public/blob/master/game/core/shaders/standard.shader",
                             "https://github.com/Facepunch/sbox-public/blob/master/engine/Tests/Sandbox.Test.Integration/Data/MaterialDescriptions/complex.txt",
                             "https://github.com/Facepunch/sbox-public/blob/master/engine/Borealis.Slang/Surfaces/ShaderCompatibility.cs"]},
    "filtering": {"fact": "standard.shader (what complex.shader resolves to) samples colour and normal with the surface's default sampler (not named in the source; Generic materials use an anisotropic one) and AO/metal with a declared trilinear wrap sampler; neither is point. A custom shader can declare SamplerState < Filter( Point ); > (mlg-farming's psx.shader does), but nothing in a .vmat changes a stock shader's sampler, and the texture compile settings have no filter (nocompress, nolod, nomip, clamp, brightness only).",
                  "sources": ["https://github.com/Facepunch/sbox-public/blob/master/game/core/shaders/standard.shader",
                              "https://sbox.game/dev/doc/rendering/shaders/sampler-states",
                              "https://github.com/Facepunch/sbox-public/blob/master/game/addons/tools/Code/Inspectors/TextureCompileSettings.cs"]},
    "normal_green": {"fact": "Source 2 reads OpenGL (+Y) normal maps, per a web-search summary of the Valve wiki pages below; the pages themselves returned HTTP 403 and were not read, and nothing found states it for s&box. Unconfirmed.",
                     "sources": ["https://developer.valvesoftware.com/wiki/Normal_map",
                                 "https://developer.valvesoftware.com/wiki/VR_Standard_(Source_2_Shader)"]},
}

ENGINE_CHECKS = [
    "FIRST: roughness polarity. parts with low roughness in asset.json should look shiny and high-roughness parts matte; the reverse means s&box wants gloss: re-export with roughness_input=gloss.",
    "The model imports and stands upright at the right size (1 unit = 1 inch, OBJ Y-up converted by s&box).",
    "Which way it faces: OBJ +Z should become s&box forward (+X). With turn=as_is a master that faces -z would face backwards; the default to_front turns it.",
    "Pixels stay crisp under complex.shader's anisotropic/trilinear sampling with the nearest-upscaled maps (and how far away mips blur them).",
    "Normal map green: lit bumps read raised, not sunken (OpenGL assumed).",
    "The roughness and AO maps are greyscale (L) PNGs; s&box should read them as one channel.",
    "s&box's own tangents (the OBJ has none) agree with the MikkTSpace tangents the normal map was baked against.",
    "BC compression (DXT1 colour, packed normal+roughness) keeps texel colours close; uniform 4x4 blocks should be near exact.",
    "AO darkens only indirect light (g_flAmbientOcclusionDirectDiffuse/Specular 0).",
    "PhysicsHullFromRender builds a sensible hull.",
]

RIG_FACTS = {
    "fbx_rigs": {"fact": "Multiple animations per FBX file (ModelDoc's page); an AnimFile node names its FBX (source_filename) and picks a clip by its number (take, from 0). Models without a Skeleton node get their bones from the first mesh; the ScaleAndMirror modifier rescales the whole rig after import (ModelDocAnimationExport.cs). Facepunch's own tool_engine_spring_1m.vmdl scales an animated centimetre FBX by 0.3937 with that modifier, and 0.3937 is ModelDoc's preset for centimetres. Measured on models that were opened in s&box: mlg-farming's rigged pig.fbx (Y up, +Z front, unit 1 cm) is 86.46 tall in the file and came in at 86.46 units, right after the modifier's 0.3937; its import_scale stretched every bone instead (that project's CLAUDE.md). Facepunch's hatch.fbx is 48 wide in the file and its hand-set physics box is 48 units. So ModelDoc takes the file's numbers as units.",
                 "sources": ["https://sbox.game/dev/doc/editor/model-editor",
                             "https://github.com/Facepunch/sbox-public/blob/master/engine/Sandbox.Tools/ModelDoc/Editing/ModelDocAnimationExport.cs",
                             "https://github.com/Facepunch/sbox-public/blob/master/game/addons/tools/Code/Editor/ModelDoc/ModelDocPresenter.cs",
                             "https://github.com/Facepunch/sbox-public/blob/master/game/addons/sandbox/Assets/hydraulics/tool_engine_spring_1m.vmdl",
                             "https://github.com/Facepunch/sbox-mazing-scene/blob/main/Assets/models/hatch.vmdl",
                             "mlg-farming:Assets/models/psx/pig_anim.vmdl"]},
}

RIG_CHECKS = [
    "NOT TRIED IN S&BOX: this FBX was read back and posed with other readers only. First see that the model opens in ModelDoc with its bones and every clip listed.",
    "Each clip's name plays that clip: `take` numbers follow the order in the file, which is also the order of the names.",
    "It stands at its real height (the FBX is centimetres; ScaleAndMirror makes them inches) and its feet meet the ground in every clip.",
    "It faces s&box's forward (+X): FBX +Z front, Y up, the axes mlg-farming's rigs came in right with.",
    "A looping clip runs on without a stop: its last frame is its first again.",
    "Bones that move no vertex may be dropped by ModelDoc's bone culling (Aggressive unless a BoneMarkupList says None); the skin does not need them.",
    "The hull is one for the whole standing model and does not follow the bones.",
]


# the export ---------------------------------------------------------------------------------------------------------
def build(export_dir: Path, s: dict, height: float | None = None) -> tuple[dict[str, bytes], dict]:
    asset, g, data = read_master(export_dir)
    rigged = check_supported(asset, g)
    sha = hashlib.sha256(data).hexdigest()
    stem = asset.get("stem") or export_dir.name
    name = re.sub(r"[^a-z0-9_]", "_", stem.lower())  # ModelDoc drops everything after a period in a material name

    P, N, UV, F = mesh_arrays(g)
    front = (asset.get("axes") or {}).get("front", "+z")
    R, turned = turn_matrix(front, s["turn"])
    grow = factor(height, P)
    made = None
    if rigged:
        cm = 100 * grow
        try:
            baked, _ = rigs.bake(rigs.read(g).grown(grow), R, cm)
            made = fbx.skinned_fbx(baked, {"POSITION": P @ R.T * cm, "NORMAL": N @ R.T, "TEXCOORD_0": UV, "indices": F}, name,
                                   texture=f"../../../textures/{s['folder']}/{name}/{name}_color.png",
                                   creator=f"{EXPORTER} v{VERSION}")
        except (rigs.RigError, fbx.FbxError) as e:
            raise ExportError(f"rig: {e}") from e
    P = P @ R.T * (s["units_per_metre"] * grow)
    N = N @ R.T

    maps, notes, vm = build_maps(g, s)
    size = maps["color"].shape[0]
    if any(a.shape[:2] != maps["color"].shape[:2] for a in maps.values()):
        raise ExportError("maps differ in size")
    k = upscale_for(max(maps["color"].shape[:2]), s)

    f = s["folder"]
    rel = {"models": f"models/{f}/{name}", "materials": f"materials/{f}/{name}", "textures": f"textures/{f}/{name}"}
    tex_paths = {m: f"{rel['textures']}/{name}_{m}.png" for m in maps}
    obj_path, vmat_path = f"{rel['models']}/{name}.{'fbx' if made else 'obj'}", f"{rel['materials']}/{name}.vmat"

    files: dict[str, bytes] = {}
    for m, a in maps.items():
        files[tex_paths[m]] = png(nearest_up(a, k))
    if made:
        files[obj_path] = made.data
    else:
        head = [f"{name}: {EXPORTER} v{VERSION} from master.glb sha256 {sha}",
                f"units: inches ({s['units_per_metre']} per metre); axes: Y up, glTF frame; turned {turned} degrees about Y"]
        if height is not None:
            head.append(f"real height: {height} m (the master times {grow:.6f})")
        files[obj_path] = write_obj(name, P, N, UV, F, head)
        depth = "../" * rel["models"].count("/") + "../"
        files[f"{rel['models']}/{name}.mtl"] = (f"# {EXPORTER}: for other tools; the .vmdl names the .vmat\nnewmtl {name}\n"
                                               f"Kd 1 1 1\nKs 0 0 0\nillum 1\nmap_Kd {depth}{tex_paths['color']}\n").encode()
    files[f"{rel['models']}/{name}.vmdl"] = kv3_vmdl(obj_path, vmat_path, s, made)
    files[vmat_path] = vmat(tex_paths, vm, s, sha)

    lo, hi = P.min(0), P.max(0)
    manifest = {
        "format": "pipeline-engine-export", "version": 1, "engine": "s&box", "exporter": f"{EXPORTER} v{VERSION}",
        "stem": stem,
        **({} if height is None else {"height_m": height, "scale": grow}),
        "drop_in": "copy models/, materials/ and textures/ into an s&box project's Assets/ folder; open the .vmdl in ModelDoc or use it on a ModelRenderer",
        "read": {"master.glb": sha, "asset.json": ["stem", "axes.front", "rig", "master.sha256"]},
        "settings": s,
        "mesh": {"file": obj_path, "format": "OBJ (v/vt/vn per corner, triangles)", "triangles": int(len(F)),
                 "vertices": int(len(P)), "units": "inches", "units_per_metre": s["units_per_metre"],
                 "axes": "Y up, glTF frame; s&box's OBJ import converts to Z up",
                 "front_declared": front, "turn": s["turn"], "turned_degrees_about_y": turned,
                 "front_written": front if turned == 0 else "+z",
                 "bounds_units": {"min": [round(float(x), 3) for x in lo], "max": [round(float(x), 3) for x in hi]},
                 "uv": "OBJ vt = (u, 1 - v) of glTF TEXCOORD_0", "tangents": "not written (OBJ has none); s&box makes its own",
                 "normals": "the master's per-corner normals, turned with the mesh"},
        "material": {"file": vmat_path, "shader": s["shader"], "metalness": vm["metalness"],
                     "metalness_texture": vm["metalness"] is None, "color_tint": [round(x, 6) for x in vm["tint"]],
                     "master_samplers": vm["samplers"]},
        "textures": {m: {"file": tex_paths[m], **notes[m], "master_size": [int(size), int(size)],
                         "size": [int(maps[m].shape[1] * k), int(maps[m].shape[0] * k)], "upscale": k,
                         "texel_rule": f"out[y*{k}+i, x*{k}+j] = converted master[y, x] for 0 <= i, j < {k}"}
                     for m in maps},
        "metal_note": notes["metal"],
        "nearest": {"engine_point_samples": False,
                    "why": "complex/standard uses anisotropic (colour, normal) and trilinear (AO, metal) samplers; no material or texture setting selects point sampling",
                    "workaround": f"every map nearest-upscaled {k}x (multiple of 4, so texels fill whole 4x4 BC blocks)",
                    "alternative_not_written": "a custom shader with SamplerState < Filter( Point ); > (as mlg-farming's psx.shader does) would point-sample the 256 px maps; untested for PBR here"},
        "collision": s["collision"],
        "engine_facts": ENGINE_FACTS,
        "verify_in_engine": ENGINE_CHECKS,
    }
    if made:
        manifest["tried_in_sbox"] = False
        manifest["engine_facts"] = {**ENGINE_FACTS, **RIG_FACTS}
        manifest["mesh"].update({
            "format": "FBX 7.4 binary: one skinned mesh, its skeleton in its bind pose, one animation stack a clip",
            "units": "centimetres in the FBX; the .vmdl's ModelModifier_ScaleAndMirror makes them inches", "modifier_scale": modifier_scale(s),
            "axes": "Y up, +Z front, X right (the FBX says so); s&box's import converts to Z up", "vertices": made.points,
            "uv": "FBX UV = (u, 1 - v) of glTF TEXCOORD_0", "tangents": "not written; s&box makes its own",
            "bones": made.bones, "max_weights": fbx.MAX_WEIGHTS, "fps": made.fps, "bind_pose_is_rest_pose": made.bind_is_rest,
            "clips": [{**c, **rigs.said(next(x.extras for x in baked.clips if x.name == c["name"]))} for c in made.clips]})
        manifest["verify_in_engine"] = RIG_CHECKS + [c for c in ENGINE_CHECKS if "OBJ Y-up" not in c and "OBJ +Z" not in c]
        if asset.get("inside"):
            manifest["inside"] = {"written": False, "file": asset["inside"]["file"],
                                  "why": "s&box gets the skin only: the inside parts stay in this master's file and in the Unreal and Roblox files"}
    manifest["files"] = {p: {"bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()} for p, b in sorted(files.items())}
    files["manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=False) + "\n").encode()
    return files, manifest


def write(out: Path, files: dict[str, bytes]) -> list[Path]:
    old = out / "manifest.json"
    if old.exists():  # remove what the last run wrote and this one does not (e.g. a metal map that went away)
        for p in json.loads(old.read_text()).get("files", {}):
            if p not in files and (out / p).is_file():
                (out / p).unlink()
    written = []
    for p, b in sorted(files.items()):
        f = out / p
        f.parent.mkdir(parents=True, exist_ok=True)
        if not f.exists() or f.read_bytes() != b:
            f.write_bytes(b)
        written.append(f)
    return written


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("export_dir", type=Path)
    ap.add_argument("--settings", type=Path, default=HERE / "settings.json")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--out", type=Path, help="default: EXPORT_DIR/sbox")
    ap.add_argument("--height", type=height_arg, help="the asset's real height in metres")
    a = ap.parse_args(argv)
    try:
        s = load_settings(a.settings, a.set)
        files, _ = build(a.export_dir, s, a.height)
    except (ExportError, OSError) as e:
        print(f"export_sbox: {e}", file=sys.stderr)
        return 1
    out = a.out or a.export_dir / "sbox"
    written = write(out, files)
    print(json.dumps({"engine": "s&box", "out": str(out.resolve()), "files": [str(p.resolve()) for p in written]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
