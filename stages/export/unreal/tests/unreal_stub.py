"""A strict stand-in for Unreal's `unreal` Python module, enough to run ue_import.apply() outside the engine.

Strict: every class, property, enum member and function it offers is one that was read on the Unreal Python API 5.8
pages (CONFIRMED below), or one listed as unconfirmed (UNCONFIRMED_USED records each use). Anything else raises
AttributeError, so a typo in ue_import.py fails here instead of in the editor. It fakes the engine's results (imports
create objects; bounds come from the GLB with the assumed axis mapping), so it proves the plumbing, not the engine.
"""
from __future__ import annotations

import json
import struct
import types

# ---------------------------------------------------------------------- what the 5.8 API pages listed (fetched) ---
PROPS = {
    "AssetImportTask": {"async_", "automated", "destination_name", "destination_path", "factory", "filename",
                        "imported_object_paths", "options", "replace_existing", "replace_existing_settings", "save"},
    "Texture2D": {"srgb", "filter", "mip_gen_settings", "lod_group", "compression_settings", "never_stream",
                  "compression_no_alpha", "compression_quality", "flip_green_channel", "max_texture_size",
                  "lossy_compression_amount", "power_of_two_mode", "defer_compression", "address_x", "address_y"},
    "InterchangeGenericAssetsPipeline": {"animation_pipeline", "asset_name", "asset_type_sub_folders",
                                         "common_meshes_properties", "common_skeletal_meshes_and_animations_properties",
                                         "groom_pipeline", "import_offset_rotation", "import_offset_translation",
                                         "import_offset_uniform_scale", "material_pipeline", "mesh_pipeline",
                                         "pipeline_display_name", "reimport_strategy", "scene_name_sub_folder",
                                         "use_source_name_for_asset"},
    "InterchangeGenericCommonMeshesProperties": {"auto_detect_mesh_type", "bake_meshes", "bake_pivot_meshes",
                                                 "compute_weighted_normals", "force_all_mesh_as_type", "import_lods",
                                                 "import_sockets", "keep_sections_separate", "recompute_normals",
                                                 "recompute_tangents", "remove_degenerates", "use_full_precision_u_vs",
                                                 "use_high_precision_tangent_basis", "use_mikk_t_space",
                                                 "vertex_color_import_option", "vertex_override_color"},
    "InterchangeGenericMeshPipeline": {"import_static_meshes", "import_skeletal_meshes", "combine_static_meshes_behavior",
                                       "build_nanite", "nanite_triangle_threshold", "generate_lightmap_u_vs",
                                       "collision", "fallback_collision_type", "import_collision_according_to_mesh_name",
                                       "one_convex_hull_per_ucx", "force_collision_primitive_generation"},
    "InterchangeGenericMaterialPipeline": {"asset_name", "create_material_instance_for_parent", "create_new_materials",
                                           "identify_duplicate_materials", "import_materials", "material_import",
                                           "parent_material", "reuse_existing_materials", "search_location",
                                           "texture_pipeline"},
    "InterchangeGenericTexturePipeline": {"allow_non_power_of_two", "asset_name", "detect_long_lat_cubemap",
                                          "detect_normal_map_texture", "flip_normal_map_green_channel",
                                          "import_textures", "import_udi_ms", "prefer_compressed_source_data"},
    "ImportAssetParameters": {"destination_name", "follow_redirectors", "force_show_dialog", "import_level",
                              "is_automated", "override_pipelines", "reimport_asset", "reimport_source_index",
                              "replace_existing"},
    "MeshBuildSettings": {"build_reversed_index_buffer", "build_scale3d", "compute_weighted_normals",
                          "generate_lightmap_u_vs", "recompute_normals", "recompute_tangents", "remove_degenerates",
                          "use_full_precision_u_vs", "use_high_precision_tangent_basis", "use_mikk_t_space",
                          "src_lightmap_index", "dst_lightmap_index", "min_lightmap_resolution", "max_lumen_mesh_cards"},
    "MeshNaniteSettings": {"enabled", "explicit_tangents", "position_precision", "normal_precision"},
    "MaterialExpressionTextureSampleParameter2D": {"parameter_name", "texture", "sampler_type", "sampler_source",
                                                   "group", "desc"},
    "MaterialExpressionMultiply": {"const_a", "const_b", "desc"},
    "StaticMesh": {"nanite_settings", "static_materials"},
}
# not on the fetched pages; allowed but recorded
UNCONFIRMED_PROPS = {"MaterialExpressionAdd": {"const_a", "const_b"}, "MaterialExpressionConstant": {"r"},
                     # the rigged route (D52): Epic's Interchange option names, not read on the 5.8 Python pages
                     "InterchangeGenericMeshPipeline": {"create_physics_asset"},
                     "InterchangeGenericAnimationPipeline": {"import_animations", "import_bone_tracks"},
                     "SkeletalMesh": {"materials"}, "SkeletalMaterial": {"material_interface"}}
ENUMS = {
    "TextureCompressionSettings": {"TC_ALPHA", "TC_BC7", "TC_DEFAULT", "TC_DISPLACEMENTMAP", "TC_DISTANCE_FIELD_FONT",
                                   "TC_EDITOR_ICON", "TC_GRAYSCALE", "TC_HALF_FLOAT", "TC_HDR", "TC_HDR_COMPRESSED",
                                   "TC_HDR_F32", "TC_MASKS", "TC_NORMALMAP", "TC_SINGLE_FLOAT",
                                   "TC_VECTOR_DISPLACEMENTMAP"},
    "TextureFilter": {"TF_NEAREST", "TF_BILINEAR", "TF_TRILINEAR", "TF_DEFAULT"},
    "TextureMipGenSettings": {"TMGS_NO_MIPMAPS", "TMGS_FROM_TEXTURE_GROUP", "TMGS_SIMPLE_AVERAGE", "TMGS_UNFILTERED",
                              "TMGS_LEAVE_EXISTING_MIPS"},
    "TextureGroup": {"TEXTUREGROUP_WORLD", "TEXTUREGROUP_WORLD_NORMAL_MAP", "TEXTUREGROUP_WORLD_SPECULAR",
                     "TEXTUREGROUP_UI", "TEXTUREGROUP_PIXELS2D", "TEXTUREGROUP_EFFECTS_NOT_FILTERED"},
    "TextureAddress": {"TA_CLAMP", "TA_MIRROR", "TA_WRAP"},
    "MaterialSamplerType": {"SAMPLERTYPE_ALPHA", "SAMPLERTYPE_COLOR", "SAMPLERTYPE_DATA", "SAMPLERTYPE_GRAYSCALE",
                            "SAMPLERTYPE_LINEAR_COLOR", "SAMPLERTYPE_LINEAR_GRAYSCALE", "SAMPLERTYPE_MASKS",
                            "SAMPLERTYPE_NORMAL"},
    "SamplerSourceMode": {"SSM_FROM_TEXTURE_ASSET", "SSM_WRAP_WORLD_GROUP_SETTINGS", "SSM_CLAMP_WORLD_GROUP_SETTINGS"},
    "MaterialProperty": {"MP_BASE_COLOR", "MP_METALLIC", "MP_SPECULAR", "MP_ROUGHNESS", "MP_NORMAL",
                         "MP_AMBIENT_OCCLUSION"},
    "ScriptCollisionShapeType": {"BOX", "SPHERE", "CAPSULE", "NDOP10_X", "NDOP10_Y", "NDOP10_Z", "NDOP18", "NDOP26"},
}
GLTF_TO_UE = [[1, 0, 0], [0, 0, 1], [0, 1, 0]]  # the stub's stand-in for the engine (the same assumption)


class EnumValue:
    def __init__(self, enum, member):
        self.enum, self.member = enum, member

    def __eq__(self, o):
        return isinstance(o, EnumValue) and (o.enum, o.member) == (self.enum, self.member)

    def __hash__(self):
        return hash((self.enum, self.member))

    def __repr__(self):
        return f"{self.enum}.{self.member}"


class Name:
    """unreal.Name stand-in: reads back unequal to the str that was set, but str() gives it back."""
    def __init__(self, s):
        self.s = s

    def __eq__(self, o):
        return isinstance(o, Name) and o.s == self.s

    def __hash__(self):
        return hash(self.s)

    def __str__(self):
        return self.s


class Enum:
    def __init__(self, name):
        self._name = name

    def __getattr__(self, m):
        if m.startswith("_") or m not in ENUMS[self._name]:
            raise AttributeError(f"unreal.{self._name} has no member {m}")
        return EnumValue(self._name, m)


class UObject:
    KIND = "Object"
    _counter = 0

    def __init__(self, path=None):
        object.__setattr__(self, "_p", {})
        UObject._counter += 1
        object.__setattr__(self, "_path", path or f"/Engine/Transient.{self.KIND}_{UObject._counter}")

    def _allowed(self, k):
        if k in PROPS.get(self.KIND, set()):
            return True
        if k in UNCONFIRMED_PROPS.get(self.KIND, set()):
            STATE["unconfirmed"].add(f"{self.KIND}.{k}")
            return True
        raise AttributeError(f"unreal.{self.KIND} has no editor property {k!r}")

    def set_editor_property(self, k, v):
        self._allowed(k)
        self._p[k] = v

    def get_editor_property(self, k):
        self._allowed(k)
        if k not in self._p:
            self._p[k] = self._default(k)
        v = self._p[k]
        if STATE.get("names_wrapped") and k in ("parameter_name", "asset_name") and isinstance(v, str):
            return Name(v)
        return v

    def _default(self, k):
        return None

    def get_path_name(self):
        STATE["unconfirmed"].add("Object.get_path_name")
        return self._path


def kind(name, base=UObject, **extra):
    return type(name, (base,), {"KIND": name, **extra})


AssetImportTask = kind("AssetImportTask")
Texture2D = kind("Texture2D")
InterchangeGenericMeshPipeline = kind("InterchangeGenericMeshPipeline")
InterchangeGenericCommonMeshesProperties = kind("InterchangeGenericCommonMeshesProperties")
InterchangeGenericTexturePipeline = kind("InterchangeGenericTexturePipeline")
ImportAssetParameters = kind("ImportAssetParameters")
MeshBuildSettings = kind("MeshBuildSettings")
MeshNaniteSettings = kind("MeshNaniteSettings")
MaterialExpressionTextureSampleParameter2D = kind("MaterialExpressionTextureSampleParameter2D")
MaterialExpressionMultiply = kind("MaterialExpressionMultiply")
MaterialExpressionAdd = kind("MaterialExpressionAdd")
MaterialExpressionConstant = kind("MaterialExpressionConstant")
Material = kind("Material")
MaterialInstanceConstant = kind("MaterialInstanceConstant")


InterchangeGenericAnimationPipeline = kind("InterchangeGenericAnimationPipeline")
SkeletalMaterial = kind("SkeletalMaterial")


class InterchangeGenericMaterialPipeline(UObject):
    KIND = "InterchangeGenericMaterialPipeline"

    def _default(self, k):
        return InterchangeGenericTexturePipeline() if k == "texture_pipeline" else None


class InterchangeGenericAssetsPipeline(UObject):
    KIND = "InterchangeGenericAssetsPipeline"

    def _default(self, k):
        return {"mesh_pipeline": InterchangeGenericMeshPipeline, "common_meshes_properties":
                InterchangeGenericCommonMeshesProperties, "material_pipeline": InterchangeGenericMaterialPipeline,
                "animation_pipeline": InterchangeGenericAnimationPipeline}.get(k, lambda: None)()


class Vec:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z


class Box:
    def __init__(self, lo, hi):
        self.min, self.max = Vec(*lo), Vec(*hi)


class StaticMesh(UObject):
    KIND = "StaticMesh"

    def __init__(self, path, glb_file, scale=100.0):
        super().__init__(path)
        J, P, tris = read_glb(glb_file)
        ue = [[sum(GLTF_TO_UE[r][c] * p[c] for c in range(3)) * scale for r in range(3)] for p in P]
        object.__setattr__(self, "_box", Box([min(v[i] for v in ue) for i in range(3)],
                                             [max(v[i] for v in ue) for i in range(3)]))
        object.__setattr__(self, "_tris", tris)
        object.__setattr__(self, "materials", {})
        object.__setattr__(self, "build", MeshBuildSettings())
        object.__setattr__(self, "collisions", [])

    def set_material(self, i, m):
        self.materials[i] = m

    def get_bounding_box(self):
        return self._box

    def get_num_triangles(self, lod):
        return self._tris


class Bounds:
    def __init__(self, lo, hi):
        self.origin = Vec(*[(a + b) / 2 for a, b in zip(lo, hi)])
        self.box_extent = Vec(*[(b - a) / 2 for a, b in zip(lo, hi)])


class SkeletalMesh(UObject):
    """What Interchange is expected to make from a skinned glb: its bind-pose bounds, one material slot."""
    KIND = "SkeletalMesh"

    def __init__(self, path, glb_file, scale=100.0):
        super().__init__(path)
        J, P, _ = read_glb(glb_file)
        ue = [[sum(GLTF_TO_UE[r][c] * p[c] for c in range(3)) * scale for r in range(3)] for p in P]
        object.__setattr__(self, "_lo", [min(v[i] for v in ue) for i in range(3)])
        object.__setattr__(self, "_hi", [max(v[i] for v in ue) for i in range(3)])
        self._p["materials"] = [SkeletalMaterial()]

    def get_bounds(self):
        STATE["unconfirmed"].add("SkeletalMesh.get_bounds")
        return Bounds(self._lo, self._hi)


class Skeleton(UObject):
    KIND = "Skeleton"


class AnimSequence(UObject):
    KIND = "AnimSequence"

    def get_name(self):
        STATE["unconfirmed"].add("Object.get_name")
        return self._path.rsplit("/", 1)[-1]


def read_glb(path):
    data = open(path, "rb").read()
    n = struct.unpack_from("<I", data, 12)[0]
    J = json.loads(data[20:20 + n])
    binary = data[20 + n + 8:]
    pr = J["meshes"][0]["primitives"][0]
    a = J["accessors"][pr["attributes"]["POSITION"]]
    v = J["bufferViews"][a["bufferView"]]
    o = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    P = [struct.unpack_from("<3f", binary, o + 12 * i) for i in range(a["count"])]
    return J, P, J["accessors"][pr["indices"]]["count"] // 3


# ------------------------------------------------------------------------------------------ libraries and state ---
STATE = {"assets": {}, "unconfirmed": set(), "log": [], "interchange_gives_mesh": True, "scale": 100.0,
         "compile_errors": [], "clips_kept": None}


def reset(**kw):
    STATE.update({"assets": {}, "unconfirmed": set(), "log": [], "interchange_gives_mesh": True, "scale": 100.0,
                  "compile_errors": [], "clips_kept": None})
    STATE.update(kw)


def _import_file(filename, dest, name):
    path = f"{dest}/{name}"
    if filename.lower().endswith(".png"):
        STATE["assets"][path] = Texture2D(path)
    elif filename.lower().endswith(".glb"):
        STATE["assets"][path] = StaticMesh(path, filename, STATE["scale"])
    else:
        raise ValueError(filename)
    return STATE["assets"][path]


class AssetTools:
    def import_asset_tasks(self, tasks):
        for t in tasks:
            _import_file(t._p["filename"], t._p["destination_path"], t._p["destination_name"])

    def create_asset(self, asset_name, package_path, asset_class, factory, calling_context="None",
                     overwrite_existing=False):
        path = f"{package_path}/{asset_name}"
        obj = asset_class(path)
        obj.__dict__["expressions"] = []
        obj.__dict__["links"] = []
        STATE["assets"][path] = obj
        return obj


class AssetToolsHelpers:
    @classmethod
    def get_asset_tools(cls):
        STATE["unconfirmed"].add("AssetToolsHelpers.get_asset_tools")
        return AssetTools()


class EditorAssetLibrary:
    @classmethod
    def make_directory(cls, directory_path):
        return True

    @classmethod
    def load_asset(cls, asset_path):
        return STATE["assets"].get(asset_path)

    @classmethod
    def does_asset_exist(cls, asset_path):
        return asset_path in STATE["assets"]

    @classmethod
    def save_loaded_asset(cls, asset_to_save, only_if_is_dirty=True):
        asset_to_save.__dict__["saved"] = True
        return True


class InterchangeManager:
    @classmethod
    def get_interchange_manager_scripted(cls):
        return cls()

    @classmethod
    def create_source_data(cls, file_name):
        return {"file": file_name}

    def import_asset(self, content_path, source_data, import_asset_parameters):
        params = import_asset_parameters._p
        assert params.get("is_automated") is True
        pipes = params["override_pipelines"]
        assert pipes and all(isinstance(p, SoftObjectPath) for p in pipes)
        if not STATE["interchange_gives_mesh"]:
            return None
        pipe = STATE["last_pipeline"]
        name = str(pipe._p.get("asset_name"))
        mp = pipe._p.get("mesh_pipeline")
        if mp is not None and mp._p.get("import_skeletal_meshes"):
            assert mp._p.get("import_static_meshes") is False
            path = f"{content_path}/{name}"
            mesh = STATE["assets"][path] = SkeletalMesh(path, source_data["file"], STATE["scale"])
            out = [mesh, Skeleton(f"{path}_Skeleton")]
            ap = pipe._p.get("animation_pipeline")
            if ap is not None and ap._p.get("import_animations"):
                J = read_glb(source_data["file"])[0]
                out += [AnimSequence(f"{path}_Anim_{a['name']}") for a in J.get("animations", [])[:STATE["clips_kept"]]]
            return out
        return [_import_file(source_data["file"], content_path, name)]


class SoftObjectPath:
    def __init__(self, path):
        STATE["unconfirmed"].add("SoftObjectPath")
        self.path = path


_orig_pipe_init = InterchangeGenericAssetsPipeline.__init__


def _pipe_init(self, *a, **k):
    _orig_pipe_init(self, *a, **k)
    STATE["last_pipeline"] = self


InterchangeGenericAssetsPipeline.__init__ = _pipe_init


class MaterialEditingLibrary:
    @classmethod
    def create_material_expression(cls, material, expression_class, node_pos_x=0, node_pos_y=0):
        e = expression_class()
        material.expressions.append(e)
        return e

    @classmethod
    def connect_material_expressions(cls, from_expression, from_output_name, to_expression, to_input_name):
        STATE["unconfirmed"].add("MaterialExpression input names A/B and TextureSample outputs RGB/R/G/B")
        _owner(from_expression).links.append((from_expression, from_output_name, to_expression, to_input_name))
        return True

    @classmethod
    def connect_material_property(cls, from_expression, from_output_name, property):
        assert isinstance(property, EnumValue) and property.enum == "MaterialProperty"
        _owner(from_expression).links.append((from_expression, from_output_name, property))
        return True

    @classmethod
    def recompile_material(cls, material):
        return list(STATE["compile_errors"])

    @classmethod
    def set_material_instance_parent(cls, instance, new_parent):
        instance.__dict__["parent"] = new_parent

    @classmethod
    def set_material_instance_texture_parameter_value(cls, instance, parameter_name, value, association=None):
        instance.__dict__.setdefault("textures", {})[parameter_name] = value
        return True

    @classmethod
    def update_material_instance(cls, instance):
        pass


def _owner(expr):
    for a in STATE["assets"].values():
        if expr in getattr(a, "expressions", []):
            return a
    raise AssertionError("expression not in any material")


class StaticMeshEditorSubsystem:
    def get_lod_build_settings(self, static_mesh, lod_index):
        return static_mesh.build

    def set_lod_build_settings(self, static_mesh, lod_index, build_options):
        static_mesh.__dict__["build"] = build_options

    def get_nanite_settings(self, static_mesh):
        return static_mesh.get_editor_property("nanite_settings") or MeshNaniteSettings()

    def set_nanite_settings(self, static_mesh, nanite_settings, apply_changes=True):
        static_mesh.set_editor_property("nanite_settings", nanite_settings)

    def remove_collisions(self, static_mesh):
        static_mesh.collisions.clear()
        return True

    def add_simple_collisions(self, static_mesh, shape_type):
        assert isinstance(shape_type, EnumValue) and shape_type.enum == "ScriptCollisionShapeType"
        static_mesh.collisions.append(shape_type.member)
        return len(static_mesh.collisions) - 1


def get_editor_subsystem(cls):
    STATE["unconfirmed"].add("get_editor_subsystem")
    return cls()


def _logger(level):
    def f(msg):
        STATE["unconfirmed"].add(level)
        STATE["log"].append((level, msg))
    return f


def make_module():
    """A fresh strict module: only the names below exist."""
    m = types.ModuleType("unreal")
    for e in ENUMS:
        setattr(m, e, Enum(e))
    for name in ("AssetImportTask", "Texture2D", "InterchangeGenericAssetsPipeline", "ImportAssetParameters",
                 "MeshBuildSettings", "MeshNaniteSettings", "MaterialExpressionTextureSampleParameter2D",
                 "MaterialExpressionMultiply", "MaterialExpressionAdd", "MaterialExpressionConstant", "Material",
                 "MaterialInstanceConstant", "StaticMesh", "SkeletalMesh", "Skeleton", "AnimSequence",
                 "AssetToolsHelpers", "EditorAssetLibrary",
                 "InterchangeManager", "SoftObjectPath", "MaterialEditingLibrary", "StaticMeshEditorSubsystem",
                 "get_editor_subsystem"):
        setattr(m, name, globals()[name])
    m.MaterialFactoryNew = lambda: STATE["unconfirmed"].add("MaterialFactoryNew")
    m.MaterialInstanceConstantFactoryNew = lambda: STATE["unconfirmed"].add("MaterialInstanceConstantFactoryNew")
    m.log, m.log_warning, m.log_error = _logger("log"), _logger("log_warning"), _logger("log_error")
    return m
