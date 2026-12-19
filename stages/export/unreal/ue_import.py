"""Import a pipeline Unreal export folder into the open Unreal Editor project (UE 5.x, Python Editor Script Plugin).

Run inside the editor, with manifest.json and the files beside this script:
    Output Log > Python:   py "<folder>/import_unreal.py"
    or headless:           UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<folder>/import_unreal.py"
A different manifest can be given as the first argument or in PIPELINE_UE_MANIFEST.

What it does, all from manifest.json (nothing asset-specific in this file):
  1. imports the PNGs and sets what a PNG cannot carry: Filter = Nearest, no mips, the non-filtered texture group,
     sRGB on for colour only, compression, clamp/wrap, no streaming; then reads every value back.
  2. imports the mesh GLB through Interchange with materials and textures off, normals and tangents kept, no Nanite
     and no lightmap UVs; then sets the same build settings on the mesh again (in case the pipeline override was
     ignored) and the simple collision.
  3. makes (once, shared) a parent material wiring BaseColor, ORM (R occlusion, G roughness, B metallic) and the
     DirectX normal map, every sampler 'From texture asset' so the textures' Nearest filter is used; then a material
     instance for this asset, put on the mesh's slot 0.
  4. checks the imported mesh: triangle count, size and axes against expected_ue_bounds_cm, and logs where the long
     horizontal axis landed. Any mismatch is reported and the script exits non-zero (headless) or raises.

A rigged model (manifest mesh.kind "skeletal", docs/decisions.md D52) imports as a SkeletalMesh with its Skeleton, a
physics asset and one AnimSequence per clip: step 2 turns on Import Skeletal Meshes, Import Animations and Import Bone
Tracks and skips the static-mesh build, Nanite and collision steps; step 4 checks the bounds and that every clip came in.

Written against the Unreal Python API 5.8 pages (https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/).
It has not been run in Unreal. The planning half is pure Python and tested outside the engine with a strict stub of the
`unreal` module; the names that were NOT found on those pages are listed in UNCONFIRMED.
"""
from __future__ import annotations

import json
import os
import sys

# Names this script uses that were not confirmed on the 5.8 Python API pages (standard, but unchecked here).
UNCONFIRMED = sorted([
    "AssetToolsHelpers.get_asset_tools",
    "Material", "MaterialFactoryNew",
    "MaterialInstanceConstant", "MaterialInstanceConstantFactoryNew",
    "MaterialExpressionAdd.const_b", "MaterialExpressionConstant.r",
    "MaterialExpression input names A/B and TextureSample outputs RGB/R/G/B",
    "SoftObjectPath", "Object.get_path_name", "get_editor_subsystem",
    "StaticMesh (isinstance)", "Vector.x/.y/.z on Box.min/.max",
    "log", "log_warning", "log_error",
    # the rigged route (D52): from Epic's Interchange option names, not from the 5.8 Python pages
    "InterchangeGenericMeshPipeline.create_physics_asset",
    "InterchangeGenericAnimationPipeline.import_animations", "InterchangeGenericAnimationPipeline.import_bone_tracks",
    "SkeletalMesh (isinstance)", "Skeleton (isinstance)", "AnimSequence (isinstance)",
    "SkeletalMesh.get_bounds", "SkeletalMesh.materials", "Object.get_name", "SkeletalMaterial.material_interface",
])


def E(enum: str, member: str) -> dict:
    """An enum value in a plan: resolved to getattr(unreal.<enum>, member) only when applied."""
    return {"enum": enum, "member": member}


# ------------------------------------------------------------------------------------------------- pure planning ---
SAMPLER_LETTER = {"SAMPLERTYPE_COLOR": "C", "SAMPLERTYPE_LINEAR_COLOR": "L", "SAMPLERTYPE_NORMAL": "N",
                  "SAMPLERTYPE_MASKS": "M"}


def sampler_type(compression: str, srgb: bool) -> str:
    """The material sampler type that a texture with this compression and sRGB flag needs (a mismatch is a material
    compile error in Unreal)."""
    if compression == "TC_NORMALMAP":
        if srgb:
            raise ValueError("a TC_NORMALMAP texture must have sRGB off")
        return "SAMPLERTYPE_NORMAL"
    if compression == "TC_MASKS":
        if srgb:
            raise ValueError("a TC_MASKS texture must have sRGB off")
        return "SAMPLERTYPE_MASKS"
    if compression == "TC_VECTOR_DISPLACEMENTMAP":
        if srgb:
            raise ValueError("a TC_VECTOR_DISPLACEMENTMAP texture is linear; sRGB must be off")
        return "SAMPLERTYPE_LINEAR_COLOR"
    if compression in ("TC_DEFAULT", "TC_BC7", "TC_EDITOR_ICON"):
        return "SAMPLERTYPE_COLOR" if srgb else "SAMPLERTYPE_LINEAR_COLOR"
    raise ValueError(f"compression {compression} is not supported by this script")


def texture_props(t: dict) -> list:
    """(property, value) pairs set on one imported texture, in order."""
    return [
        ("srgb", bool(t["srgb"])),
        ("compression_settings", E("TextureCompressionSettings", t["compression"])),
        ("compression_no_alpha", True),
        ("filter", E("TextureFilter", t["filter"])),
        ("mip_gen_settings", E("TextureMipGenSettings", t["mips"])),
        ("lod_group", E("TextureGroup", t["lod_group"])),
        ("never_stream", bool(t["never_stream"])),
        ("flip_green_channel", bool(t.get("flip_green_channel", False))),
        ("address_x", E("TextureAddress", t["address"][0])),
        ("address_y", E("TextureAddress", t["address"][1])),
    ]


def material_plan(manifest: dict) -> dict:
    tex = manifest["textures"]
    st = {k: sampler_type(tex[k]["compression"], tex[k]["srgb"]) for k in ("colour", "normal", "orm")}
    if st["colour"] != "SAMPLERTYPE_COLOR":
        raise ValueError("the colour map must be sRGB (SAMPLERTYPE_COLOR)")
    raw_normal = st["normal"] != "SAMPLERTYPE_NORMAL"
    root = manifest["content_dir"].rsplit("/", 1)[0]
    parent = manifest["material"]["parent"] + "_" + "".join(SAMPLER_LETTER[st[k]] for k in ("colour", "normal", "orm"))
    nodes = [
        {"id": "colour", "class": "MaterialExpressionTextureSampleParameter2D", "pos": [-600, -200],
         "props": [("parameter_name", "BaseColor"), ("sampler_type", E("MaterialSamplerType", st["colour"])),
                   ("sampler_source", E("SamplerSourceMode", "SSM_FROM_TEXTURE_ASSET"))], "texture": "colour"},
        {"id": "orm", "class": "MaterialExpressionTextureSampleParameter2D", "pos": [-600, 100],
         "props": [("parameter_name", "ORM"), ("sampler_type", E("MaterialSamplerType", st["orm"])),
                   ("sampler_source", E("SamplerSourceMode", "SSM_FROM_TEXTURE_ASSET"))], "texture": "orm"},
        {"id": "normal", "class": "MaterialExpressionTextureSampleParameter2D", "pos": [-600, 400],
         "props": [("parameter_name", "Normal"), ("sampler_type", E("MaterialSamplerType", st["normal"])),
                   ("sampler_source", E("SamplerSourceMode", "SSM_FROM_TEXTURE_ASSET"))], "texture": "normal"},
    ]
    to_property = [
        ("colour", "RGB", "MP_BASE_COLOR"),
        ("orm", "R", "MP_AMBIENT_OCCLUSION"),
        ("orm", "G", "MP_ROUGHNESS"),
        ("orm", "B", "MP_METALLIC"),
    ]
    links = []
    if raw_normal:  # uncompressed normal: unpack c*2-1 in the material
        nodes += [
            {"id": "n2", "class": "MaterialExpressionMultiply", "pos": [-300, 400], "props": [("const_b", 2.0)]},
            {"id": "n1", "class": "MaterialExpressionAdd", "pos": [-150, 400], "props": [("const_b", -1.0)]},
        ]
        links += [("normal", "RGB", "n2", "A"), ("n2", "", "n1", "A")]
        to_property.append(("n1", "", "MP_NORMAL"))
    else:
        to_property.append(("normal", "RGB", "MP_NORMAL"))
    spec = manifest["material"].get("specular")
    if spec is not None:
        nodes.append({"id": "spec", "class": "MaterialExpressionConstant", "pos": [-300, -400],
                      "props": [("r", float(spec))]})
        to_property.append(("spec", "", "MP_SPECULAR"))
    return {
        "parent": parent, "parent_path": f"{root}/{parent}",
        "instance": manifest["material"]["instance"],
        "instance_path": f"{manifest['content_dir']}/{manifest['material']['instance']}",
        "nodes": nodes, "links": links,
        "to_property": [(a, o, E("MaterialProperty", p)) for a, o, p in to_property],
        "instance_textures": [("BaseColor", "colour"), ("ORM", "orm"), ("Normal", "normal")],
    }


def skeletal(manifest: dict) -> bool:
    return manifest["mesh"].get("kind") == "skeletal"


def mesh_pipeline_props(manifest: dict) -> dict:
    """Interchange generic assets pipeline settings, by sub-object ('' = the pipeline itself)."""
    m = manifest["mesh"]
    i = m["import"]
    if skeletal(manifest):
        return {
            "": [("asset_name", m["asset_name"]), ("import_offset_uniform_scale", float(i["import_offset_uniform_scale"])),
                 ("use_source_name_for_asset", False)],
            "mesh_pipeline": [("import_static_meshes", False), ("import_skeletal_meshes", True),
                              ("create_physics_asset", bool(i["create_physics_asset"]))],
            "animation_pipeline": [("import_animations", bool(i["import_animations"])),
                                   ("import_bone_tracks", bool(i["import_bone_tracks"]))],
            "common_meshes_properties": build_settings(manifest),
            "material_pipeline": [("import_materials", bool(i["import_materials"]))],
            "material_pipeline.texture_pipeline": [("import_textures", bool(i["import_textures"])),
                                                   ("detect_normal_map_texture", False),
                                                   ("flip_normal_map_green_channel", False)],
        }
    return {
        "": [("asset_name", m["asset_name"]), ("import_offset_uniform_scale", float(i["import_offset_uniform_scale"])),
             ("use_source_name_for_asset", False)],
        "mesh_pipeline": [("import_static_meshes", True), ("import_skeletal_meshes", False),
                          ("build_nanite", bool(i["build_nanite"])),
                          ("generate_lightmap_u_vs", bool(i["generate_lightmap_u_vs"])),
                          ("collision", False)],
        "common_meshes_properties": build_settings(manifest),
        "material_pipeline": [("import_materials", bool(i["import_materials"]))],
        "material_pipeline.texture_pipeline": [("import_textures", bool(i["import_textures"])),
                                               ("detect_normal_map_texture", False),
                                               ("flip_normal_map_green_channel", False)],
    }


def build_settings(manifest: dict) -> list:
    """Shared by the Interchange common meshes properties and the static mesh's LOD 0 MeshBuildSettings."""
    i = manifest["mesh"]["import"]
    return [(k, bool(i[k])) for k in ("recompute_normals", "recompute_tangents", "use_mikk_t_space",
                                      "use_full_precision_u_vs", "use_high_precision_tangent_basis",
                                      "remove_degenerates", "compute_weighted_normals")]


def check_mesh(manifest: dict, triangles: int, box_min, box_max, tol_cm: float = 0.5, tol_rel: float = 0.01) -> dict:
    """Compare the imported mesh with the manifest. Returns {'ok': bool, 'problems': [...], 'facts': {...}}."""
    exp = manifest["mesh"]["expected_ue_bounds_cm"]
    problems = []
    if triangles != manifest["mesh"]["triangles"]:
        problems.append(f"triangles {triangles}, expected {manifest['mesh']['triangles']}")
    size = [b - a for a, b in zip(box_min, box_max)]
    want = [b - a for a, b in zip(exp["min"], exp["max"])]
    for ax, got, w, lo, hi, elo, ehi in zip("xyz", size, want, box_min, box_max, exp["min"], exp["max"]):
        tol = tol_cm + tol_rel * max(abs(w), 1)
        if abs(lo - elo) > tol or abs(hi - ehi) > tol:
            problems.append(f"{ax}: bounds {lo:.2f}..{hi:.2f} cm, expected {elo:.2f}..{ehi:.2f} cm")
    horiz = {"x": size[0], "y": size[1]}
    facts = {"size_cm": [round(s, 2) for s in size], "expected_size_cm": [round(s, 2) for s in want],
             "up_axis_by_bounds": "z" if abs(size[2] - want[2]) <= tol_cm + tol_rel * max(want[2], 1) else "unclear",
             "long_horizontal_axis": max(horiz, key=horiz.get)}
    scale = [g / w for g, w in zip(size, want) if w > 1e-6]
    if scale and all(abs(s - 100) < 5 for s in scale):
        problems.append("the mesh is 100x too big: the x100 metres-to-centimetres was applied twice")
    if scale and all(abs(s - 0.01) < 0.0005 for s in scale):
        problems.append("the mesh is 100x too small: Interchange did not convert metres to centimetres")
    return {"ok": not problems, "problems": problems, "facts": facts}


def check_skeletal(manifest: dict, box_min, box_max, anim_names, tol_cm: float = 0.5, tol_rel: float = 0.01) -> dict:
    """A rigged import: the bind pose's bounds against the manifest, and every clip among the AnimSequences' names."""
    exp = manifest["mesh"]["expected_ue_bounds_cm"]
    problems = []
    size = [b - a for a, b in zip(box_min, box_max)]
    want = [b - a for a, b in zip(exp["min"], exp["max"])]
    for ax, got, w in zip("xyz", size, want):
        if abs(got - w) > tol_cm + tol_rel * max(abs(w), 1):
            problems.append(f"{ax}: {got:.2f} cm across, expected {w:.2f} cm")
    names = [str(n) for n in anim_names]
    missing = [c["name"] for c in manifest["mesh"].get("clips", []) if not any(c["name"] in n for n in names)]
    if missing:
        problems.append(f"clips not imported as AnimSequences: {missing} (got {names})")
    scale = [g / w for g, w in zip(size, want) if w > 1e-6]
    if scale and all(abs(s - 100) < 5 for s in scale):
        problems.append("the mesh is 100x too big: the x100 metres-to-centimetres was applied twice")
    if scale and all(abs(s - 0.01) < 0.0005 for s in scale):
        problems.append("the mesh is 100x too small: Interchange did not convert metres to centimetres")
    return {"ok": not problems, "problems": problems,
            "facts": {"size_cm": [round(s, 2) for s in size], "expected_size_cm": [round(s, 2) for s in want],
                      "clips": names}}


def plan(manifest: dict, folder: str) -> dict:
    if manifest.get("format") != "pipeline-unreal":
        raise ValueError("not a pipeline-unreal manifest")
    cd = manifest["content_dir"]
    textures = []
    for key in ("colour", "normal", "orm"):
        t = manifest["textures"][key]
        textures.append({"key": key, "file": os.path.join(folder, t["file"]), "asset_name": t["asset_name"],
                         "path": f"{cd}/{t['asset_name']}", "props": texture_props(t)})
    m = manifest["mesh"]
    return {
        "content_dir": cd,
        "textures": textures,
        "mesh": {"file": os.path.join(folder, m["file"]), "asset_name": m["asset_name"],
                 "path": f"{cd}/{m['asset_name']}", "pipeline": mesh_pipeline_props(manifest),
                 "build": build_settings(manifest), "nanite": bool(m["import"]["build_nanite"]),
                 "collision": m["import"]["collision"], "skeletal": skeletal(manifest)},
        "material": material_plan(manifest),
    }


# ------------------------------------------------------------------------------------------------- engine half ---
class ImportFailed(RuntimeError):
    pass


def resolve(ue, v):
    if isinstance(v, dict) and set(v) == {"enum", "member"}:
        return getattr(getattr(ue, v["enum"]), v["member"])
    return v


def set_and_check(ue, obj, props, what, problems):
    for k, v in props:
        val = resolve(ue, v)
        obj.set_editor_property(k, val)
        back = obj.get_editor_property(k)
        if back != val and str(back) != str(val):  # names read back as unreal.Name, not str
            problems.append(f"{what}.{k}: set {val!r}, reads back {back!r}")


def apply(p: dict, ue, manifest: dict) -> dict:
    """Run a plan in the editor. `ue` is the unreal module (or the test stub). Returns a report; raises ImportFailed
    if anything did not take."""
    problems: list = []
    tools = ue.AssetToolsHelpers.get_asset_tools()
    lib = ue.EditorAssetLibrary
    lib.make_directory(p["content_dir"])

    # 1. textures
    tasks = []
    for t in p["textures"]:
        task = ue.AssetImportTask()
        for k, v in (("filename", t["file"]), ("destination_path", p["content_dir"]),
                     ("destination_name", t["asset_name"]), ("automated", True), ("replace_existing", True),
                     ("save", False)):
            task.set_editor_property(k, v)
        tasks.append(task)
    tools.import_asset_tasks(tasks)
    tex = {}
    for t in p["textures"]:
        obj = lib.load_asset(t["path"])
        if obj is None:
            raise ImportFailed(f"texture {t['path']} was not imported from {t['file']}")
        set_and_check(ue, obj, t["props"], t["asset_name"], problems)
        lib.save_loaded_asset(obj, False)
        tex[t["key"]] = obj

    # 2. mesh
    mp = p["mesh"]
    pipe = ue.InterchangeGenericAssetsPipeline()
    for sub, props in mp["pipeline"].items():
        obj = pipe
        for part in [s for s in sub.split(".") if s]:
            obj = obj.get_editor_property(part)
        set_and_check(ue, obj, props, "pipeline" + ("." + sub if sub else ""), problems)
    params = ue.ImportAssetParameters()
    params.set_editor_property("is_automated", True)
    params.set_editor_property("replace_existing", True)
    params.set_editor_property("override_pipelines", [ue.SoftObjectPath(pipe.get_path_name())])
    manager = ue.InterchangeManager.get_interchange_manager_scripted()
    source = ue.InterchangeManager.create_source_data(mp["file"])
    imported = manager.import_asset(p["content_dir"], source, params)
    if not isinstance(imported, (list, tuple)):  # 5.8 pages say Array[Object] or None; other versions may differ
        try:
            imported = list(imported or [])
        except TypeError:
            imported = []
    if mp["skeletal"]:
        return apply_skeletal(p, ue, manifest, imported, tex, tools, lib, problems)
    mesh = next((o for o in imported if isinstance(o, ue.StaticMesh)), None) or lib.load_asset(mp["path"])
    route = "interchange"
    if mesh is None:  # the pipeline override was refused: plain import, the settings below still apply
        ue.log_warning("Interchange import with the override pipeline gave no static mesh; trying AssetImportTask")
        task = ue.AssetImportTask()
        for k, v in (("filename", mp["file"]), ("destination_path", p["content_dir"]),
                     ("destination_name", mp["asset_name"]), ("automated", True), ("replace_existing", True),
                     ("save", False)):
            task.set_editor_property(k, v)
        tools.import_asset_tasks([task])
        mesh = lib.load_asset(mp["path"])
        route = "asset_import_task"
    if mesh is None:
        raise ImportFailed(f"no static mesh at {mp['path']} after importing {mp['file']}")
    sms = ue.get_editor_subsystem(ue.StaticMeshEditorSubsystem)
    bs = sms.get_lod_build_settings(mesh, 0)
    set_and_check(ue, bs, mp["build"], "MeshBuildSettings", problems)
    sms.set_lod_build_settings(mesh, 0, bs)
    ns = sms.get_nanite_settings(mesh)
    ns.set_editor_property("enabled", mp["nanite"])
    sms.set_nanite_settings(mesh, ns, True)
    sms.remove_collisions(mesh)
    if mp["collision"] == "box":
        sms.add_simple_collisions(mesh, ue.ScriptCollisionShapeType.BOX)
    elif mp["collision"] != "none":
        problems.append(f"collision setting {mp['collision']!r} is not known")

    mi = make_material(p, ue, tex, tools, lib, problems)
    mesh.set_material(0, mi)

    # 4. checks
    box = mesh.get_bounding_box()
    check = check_mesh(manifest, mesh.get_num_triangles(0), [box.min.x, box.min.y, box.min.z],
                       [box.max.x, box.max.y, box.max.z])
    problems += check["problems"]
    lib.save_loaded_asset(mesh, False)
    report = {"ok": not problems, "problems": problems, "route": route, "mesh": check["facts"],
              "expected_front_ue": manifest["mesh"]["turn"]["front_in_ue_expected"]}
    (ue.log if report["ok"] else ue.log_error)("pipeline import: " + json.dumps(report))
    return report


def apply_skeletal(p: dict, ue, manifest: dict, imported, tex, tools, lib, problems) -> dict:
    """The rigged route: the SkeletalMesh, its Skeleton and every AnimSequence Interchange made; no static-mesh steps."""
    mp = p["mesh"]
    mesh = next((o for o in imported if isinstance(o, ue.SkeletalMesh)), None) or lib.load_asset(mp["path"])
    if mesh is None:
        raise ImportFailed(f"no skeletal mesh at {mp['path']} after importing {mp['file']}")
    skeleton = next((o for o in imported if isinstance(o, ue.Skeleton)), None)
    if skeleton is None:
        problems.append("no Skeleton came in with the skeletal mesh")
    anims = [o for o in imported if isinstance(o, ue.AnimSequence)]
    mi = make_material(p, ue, tex, tools, lib, problems)
    mats = list(mesh.get_editor_property("materials"))
    if not mats:
        problems.append("the skeletal mesh has no material slot")
    else:
        mats[0].set_editor_property("material_interface", mi)
        mesh.set_editor_property("materials", mats)
    b = mesh.get_bounds()
    lo = [b.origin.x - b.box_extent.x, b.origin.y - b.box_extent.y, b.origin.z - b.box_extent.z]
    hi = [b.origin.x + b.box_extent.x, b.origin.y + b.box_extent.y, b.origin.z + b.box_extent.z]
    check = check_skeletal(manifest, lo, hi, [a.get_name() for a in anims])
    problems += check["problems"]
    lib.save_loaded_asset(mesh, False)
    report = {"ok": not problems, "problems": problems, "route": "interchange", "mesh": check["facts"],
              "expected_front_ue": manifest["mesh"]["turn"]["front_in_ue_expected"]}
    (ue.log if report["ok"] else ue.log_error)("pipeline import: " + json.dumps(report))
    return report


def make_material(p: dict, ue, tex, tools, lib, problems):
    """3. The shared parent material (made once) and this asset's instance."""
    mat_p = p["material"]
    if lib.does_asset_exist(mat_p["parent_path"]):
        parent = lib.load_asset(mat_p["parent_path"])
    else:
        root, name = mat_p["parent_path"].rsplit("/", 1)
        parent = tools.create_asset(name, root, ue.Material, ue.MaterialFactoryNew())
        mel = ue.MaterialEditingLibrary
        made = {}
        for n in mat_p["nodes"]:
            e = mel.create_material_expression(parent, getattr(ue, n["class"]), n["pos"][0], n["pos"][1])
            set_and_check(ue, e, n["props"], f"{name}.{n['id']}", problems)
            if "texture" in n:
                e.set_editor_property("texture", tex[n["texture"]])
            made[n["id"]] = e
        for a, out, b, inp in mat_p["links"]:
            if not mel.connect_material_expressions(made[a], out, made[b], inp):
                problems.append(f"could not connect {a}.{out} -> {b}.{inp}")
        for a, out, prop in mat_p["to_property"]:
            if not mel.connect_material_property(made[a], out, resolve(ue, prop)):
                problems.append(f"could not connect {a}.{out} -> {prop['member']}")
        errors = mel.recompile_material(parent)
        if errors:
            problems.append(f"{name} compile: {list(errors)}")
        lib.save_loaded_asset(parent, False)
    if lib.does_asset_exist(mat_p["instance_path"]):
        mi = lib.load_asset(mat_p["instance_path"])
    else:
        mi = tools.create_asset(mat_p["instance"], p["content_dir"], ue.MaterialInstanceConstant,
                                ue.MaterialInstanceConstantFactoryNew())
    mel = ue.MaterialEditingLibrary
    mel.set_material_instance_parent(mi, parent)
    for param, key in mat_p["instance_textures"]:
        if not mel.set_material_instance_texture_parameter_value(mi, param, tex[key]):
            problems.append(f"{mat_p['instance']}: could not set {param}")
    mel.update_material_instance(mi)
    lib.save_loaded_asset(mi, False)
    return mi


def manifest_path(argv=None) -> str:
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        return argv[0]
    if os.environ.get("PIPELINE_UE_MANIFEST"):
        return os.environ["PIPELINE_UE_MANIFEST"]
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "manifest.json")


def main(argv=None, ue=None) -> dict:
    path = manifest_path(argv)
    with open(path, encoding="utf-8") as f:
        manifest = json.load(f)
    if ue is None:
        import unreal as ue  # only inside the editor
    report = apply(plan(manifest, os.path.dirname(os.path.abspath(path))), ue, manifest)
    if not report["ok"]:
        raise ImportFailed("; ".join(report["problems"]))
    return report


if __name__ == "__main__":
    main()
