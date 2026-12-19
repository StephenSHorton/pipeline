"""Tests for the Unreal exporter (export_unreal.py), its checker (check_unreal.py) and the editor script (ue_import.py,
run against the strict stub in unreal_stub.py)."""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parent
UNREAL = HERE.parent
A3 = UNREAL.parent
# The hen is not in git (its dense source is Hunyuan output, licence-restricted). It is read at run time from
# PIPELINE_ASSETS (default: a pipeline-assets folder beside the repo); without it these tests skip.
ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or Path(__file__).resolve().parents[4].parent / "pipeline-assets")
ASSET = Path(os.environ.get("PIPELINE_HEN_EXPORT") or ASSETS / "a3/export/hen")
if not (ASSET / "master.glb").is_file() or not (ASSET / "unreal" / "manifest.json").is_file():
    pytest.skip(f"hen export not found at {ASSET} (set PIPELINE_ASSETS or PIPELINE_HEN_EXPORT)", allow_module_level=True)
sys.path[:0] = [str(UNREAL), str(A3 / "master"), str(HERE), str(A3 / "master" / "tests")]

import check_unreal  # noqa: E402
import export_unreal as X  # noqa: E402
import make_rig  # noqa: E402
import rig  # noqa: E402
import ue_import as U  # noqa: E402
import unreal_stub  # noqa: E402
from glb import GLB  # noqa: E402

PY = sys.executable


def settings(**over):
    s = X.load_settings(None, [])
    s.update(over)
    return s


def sha_dir(d: Path) -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.iterdir()) if p.is_file()}


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    d = tmp_path_factory.mktemp("ue") / "unreal"
    X.export(ASSET, settings(), d)
    return d


def rows_failed(folder, master=ASSET / "master.glb"):
    return sorted({r["check"] for r in check_unreal.check(folder, master).failed})


# ------------------------------------------------------------------------------------------------------ exporter ---
def test_hen_export_passes_checker(out):
    assert rows_failed(out) == []


def test_rerun_is_byte_for_byte(out, tmp_path):
    d = tmp_path / "again"
    X.export(ASSET, settings(), d)
    assert sha_dir(d) == sha_dir(out)


def test_shipped_folder_matches_a_fresh_export(out):
    # everything but the copy of the editor script, which follows ue_import.py in the repo: the shipped hen folder is shared
    # by every branch, so it keeps the script of the day it was written (the script itself is tested below)
    def made(d):
        m = json.loads((d / "manifest.json").read_text())
        m["files"].pop("import_unreal.py")
        return {k: v for k, v in sha_dir(d).items() if k not in ("import_unreal.py", "manifest.json")}, m
    assert made(ASSET / "unreal") == made(out)


def test_cli_lists_files(tmp_path):
    p = subprocess.run([PY, "-B", str(UNREAL / "export_unreal.py"), str(ASSET), "--out", str(tmp_path / "u")],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    names = sorted(Path(f).name for f in json.loads(p.stdout))
    assert names == ["SM_hen.glb", "T_hen_BaseColor.png", "T_hen_Normal.png", "T_hen_ORM.png", "import_unreal.py",
                     "manifest.json"]


def test_manifest_facts(out):
    m = json.loads((out / "manifest.json").read_text())
    assert m["mesh"]["turn"]["declared_front"] == "-z"
    assert m["mesh"]["turn"]["front_in_ue_expected"] == "+x"
    t = m["textures"]
    assert t["colour"]["srgb"] and not t["normal"]["srgb"] and not t["orm"]["srgb"]
    assert {t[k]["filter"] for k in t} == {"TF_NEAREST"} and {t[k]["mips"] for k in t} == {"TMGS_NO_MIPMAPS"}
    assert {tuple(t[k]["address"]) for k in t} == {("TA_CLAMP", "TA_CLAMP")}
    assert "\"made\"" not in json.dumps(m) and "/Users/" not in json.dumps(m)
    assert (out / "import_unreal.py").read_bytes() == (UNREAL / "ue_import.py").read_bytes()


def test_turn_none_keeps_master_mesh(tmp_path):
    d = tmp_path / "u"
    X.export(ASSET, settings(turn="none"), d)
    m = json.loads((d / "manifest.json").read_text())
    assert m["mesh"]["turn"]["matrix"] == np.eye(3, dtype=int).tolist()
    assert m["mesh"]["turn"]["front_in_ue_expected"] == "-y"  # glTF -z -> Unreal -y under the assumed mapping
    assert rows_failed(d) == []
    g, s = GLB.load(ASSET / "master.glb"), GLB.load(d / "SM_hen.glb")
    a = g.J["meshes"][0]["primitives"][0]["attributes"]
    b = s.J["meshes"][0]["primitives"][0]["attributes"]
    assert np.array_equal(g.accessor(a["POSITION"]), s.accessor(b["POSITION"]))


@pytest.mark.parametrize("front,target", [("+z", "+x"), ("-z", "+y"), ("+x", "-x"), ("-x", "+x"), ("-z", "-y")])
def test_turn_matrix(front, target):
    M = [[1, 0, 0], [0, 0, 1], [0, 1, 0]]
    R = X.turn_matrix(front, target, M)
    assert round(np.linalg.det(R)) == 1 and (R[1] == [0, 1, 0]).all()
    assert X.axis_name(np.asarray(M) @ R @ X.axis_vector(front)) == target


def test_turn_matrix_refuses_up_axis():
    with pytest.raises(X.ExportError):
        X.turn_matrix("+y", "+x", [[1, 0, 0], [0, 0, 1], [0, 1, 0]])
    with pytest.raises(X.ExportError):
        X.turn_matrix("-z", "+z", [[1, 0, 0], [0, 0, 1], [0, 1, 0]])


def test_upscale_setting(tmp_path):
    d = tmp_path / "u"
    X.export(ASSET, settings(upscale=3), d)
    assert Image.open(d / "T_hen_ORM.png").size == (768, 768)
    assert rows_failed(d) == []


def test_uncompressed_normal_setting(tmp_path):
    d = tmp_path / "u"
    X.export(ASSET, settings(maps={**settings()["maps"], "normal": {"suffix": "Normal", "srgb": False,
                                                                     "compression": "TC_VECTOR_DISPLACEMENTMAP"}}), d)
    m = json.loads((d / "manifest.json").read_text())
    mp = U.material_plan(m)
    assert mp["parent"] == "M_PipelinePSX_CLL"
    assert [n["class"] for n in mp["nodes"]][-2:] == ["MaterialExpressionMultiply", "MaterialExpressionAdd"]
    assert rows_failed(d) == []


def test_bad_settings_refused(tmp_path):
    with pytest.raises(X.ExportError):
        X.export(ASSET, settings(upscale=0), tmp_path / "a")
    with pytest.raises(X.ExportError):
        X.export(ASSET, settings(turn="sideways"), tmp_path / "b")
    bad = settings()
    bad["maps"] = copy.deepcopy(bad["maps"])
    bad["maps"]["normal"]["compression"] = "TC_BC7"
    with pytest.raises(X.ExportError):
        X.export(ASSET, bad, tmp_path / "c")


# ------------------------------------------------------------------- a synthetic master with non-trivial factors ---
def synthetic_asset(tmp_path, front="+z", rig=None, **mat):
    g = GLB.load(ASSET / "master.glb")
    J = copy.deepcopy(g.J)
    m = J["materials"][0]
    m["pbrMetallicRoughness"].update(mat.get("pbr", {}))
    if "occ" in mat:
        m["occlusionTexture"]["strength"] = mat["occ"]
    if "nscale" in mat:
        m["normalTexture"]["scale"] = mat["nscale"]
    d = tmp_path / "asset"
    d.mkdir()
    (d / "master.glb").write_bytes(GLB.from_json(J, g.bin).to_bytes())
    meta = json.loads((ASSET / "asset.json").read_text())
    meta["master"] = {"file": "master.glb"}
    meta["axes"] = {"up": "+y", "front": front}
    meta["rig"] = rig
    meta["stem"] = "thing"
    (d / "asset.json").write_text(json.dumps(meta))
    return d


def test_factors_baked_and_checked_independently(tmp_path):
    d = synthetic_asset(tmp_path, pbr={"roughnessFactor": 0.5, "metallicFactor": 0.25,
                                       "baseColorFactor": [0.8, 0.5, 1.0, 1.0]}, occ=0.5, nscale=0.7)
    X.export(d, settings())
    assert rows_failed(d / "unreal", d / "master.glb") == []
    orm = np.asarray(Image.open(d / "unreal" / "T_thing_ORM.png"))
    src = GLB.load(d / "master.glb")
    mr = src.texture_pixels(3)
    assert np.abs(orm[..., 1].astype(int) - np.rint(mr[..., 1] * 0.5)).max() == 0
    assert (orm[..., 0] >= 127).all()  # strength 0.5 lifts occlusion to at least half


def test_front_plus_z_turns_to_plus_x(tmp_path):
    d = synthetic_asset(tmp_path, front="+z")
    X.export(d, settings())
    m = json.loads((d / "unreal" / "manifest.json").read_text())
    assert m["mesh"]["turn"]["matrix"] == [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]
    assert rows_failed(d / "unreal", d / "master.glb") == []


# ------------------------------------------------------------------------------- a rigged master (D52): one SK_ glb ---
@pytest.fixture(scope="module")
def rigged(tmp_path_factory):
    d = make_rig.rigged_asset(ASSET, tmp_path_factory.mktemp("rig") / "asset")
    X.export(d, settings(), height=1.3)
    return d


def test_rigged_master_gives_one_skinned_glb_that_passes_the_checker(rigged):
    out = rigged / "unreal"
    assert sorted(p.name for p in out.iterdir()) == ["SK_thing.glb", "T_thing_BaseColor.png", "T_thing_Normal.png",
                                                     "T_thing_ORM.png", "import_unreal.py", "manifest.json"]
    rows = check_unreal.check(out, rigged / "master.glb").rows
    assert [r for r in rows if r["status"] == "FAIL"] == []
    assert {"pose", "joints", "weights", "clips", "inverse_binds"} <= {r["check"] for r in rows}


def test_rigged_manifest(rigged):
    m = json.loads((rigged / "unreal" / "manifest.json").read_text())["mesh"]
    assert (m["kind"], m["file"], m["asset_name"]) == ("skeletal", "SK_thing.glb", "SK_thing")
    assert [c["name"] for c in m["clips"]] == ["Wag", "Hop"] and m["clips"][0]["fps"] == 30 and m["clips"][0]["loop"]
    assert m["skeleton"]["joints"] == ["root", "upper"] and m["skeleton"]["root"] == "root"
    assert m["import"]["import_skeletal_meshes"] and m["import"]["import_animations"] and m["import"]["create_physics_asset"]
    # metres, turned to +x as props are, and at the height asked
    g = GLB.load(rigged / "unreal" / "SK_thing.glb")
    P = g.accessor(g.J["meshes"][0]["primitives"][0]["attributes"]["POSITION"])
    assert abs(float(np.ptp(P[:, 1])) - 1.3) < 1e-5


def test_rigged_glb_carries_no_images_and_the_maps_are_the_props_maps(rigged, out):
    g = GLB.load(rigged / "unreal" / "SK_thing.glb")
    assert not any(k in g.J for k in ("images", "textures", "samplers"))
    for f in ("T_thing_BaseColor.png", "T_thing_Normal.png", "T_thing_ORM.png"):
        assert (rigged / "unreal" / f).read_bytes() == (out / f.replace("thing", "hen")).read_bytes()


def test_checker_catches_a_clip_that_moves_wrongly(rigged, tmp_path):
    d = copy_out(rigged / "unreal", tmp_path)
    g = GLB.load(d / "SK_thing.glb")
    r = rig.read(g)
    ch = r.clips[0].channels[0]
    acc = g.J["animations"][0]["samplers"][g.J["animations"][0]["channels"][0]["sampler"]]["output"]
    v = g.J["bufferViews"][g.J["accessors"][acc]["bufferView"]]
    blob = bytearray(g.bin)
    bad = ch.values.copy()
    bad[1] = [0, 0, 0, 1]
    blob[v["byteOffset"]:v["byteOffset"] + v["byteLength"]] = bad.astype("<f4").tobytes()
    data = GLB(g.json_text, bytes(blob), g.J).to_bytes()
    (d / "SK_thing.glb").write_bytes(data)
    m = json.loads((d / "manifest.json").read_text())
    m["files"]["SK_thing.glb"] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    (d / "manifest.json").write_text(json.dumps(m))
    assert rows_failed(d, rigged / "master.glb") == ["pose"]


def test_props_manifest_has_no_rig_keys(out):
    m = json.loads((out / "manifest.json").read_text())
    assert "kind" not in m["mesh"] and "clips" not in m["mesh"] and "gltf_translator" not in m["sources"]


def test_apply_skeletal_with_stub(rigged):
    unreal_stub.reset()
    ue = unreal_stub.make_module()
    rep = U.main([str(rigged / "unreal" / "manifest.json")], ue=ue)
    assert rep["ok"], rep
    A = unreal_stub.STATE["assets"]
    mesh = A["/Game/Pipeline/thing/SK_thing"]
    assert isinstance(mesh, unreal_stub.SkeletalMesh)
    assert mesh._p["materials"][0]._p["material_interface"] is A["/Game/Pipeline/thing/MI_thing"]
    assert rep["mesh"]["clips"] == ["SK_thing_Anim_Wag", "SK_thing_Anim_Hop"]
    pipe = unreal_stub.STATE["last_pipeline"]
    assert pipe._p["mesh_pipeline"]._p["import_skeletal_meshes"] is True
    assert pipe._p["animation_pipeline"]._p["import_animations"] is True
    # no static-mesh steps: Nanite and box collision are never asked for
    assert "build_nanite" not in pipe._p["mesh_pipeline"]._p
    assert unreal_stub.STATE["unconfirmed"] <= set(U.UNCONFIRMED)


def test_apply_skeletal_reports_a_missing_clip(rigged):
    unreal_stub.reset(clips_kept=1)
    with pytest.raises(U.ImportFailed, match="Hop"):
        U.main([str(rigged / "unreal" / "manifest.json")], ue=unreal_stub.make_module())


def test_master_sha_mismatch_refused(tmp_path):
    d = synthetic_asset(tmp_path)
    meta = json.loads((d / "asset.json").read_text())
    meta["master"]["sha256"] = "0" * 64
    (d / "asset.json").write_text(json.dumps(meta))
    with pytest.raises(X.ExportError, match="sha256"):
        X.export(d, settings())


# ---------------------------------------------------------------------------------- the checker catches breakage ---
def copy_out(out, tmp_path):
    d = tmp_path / "broken"
    shutil.copytree(out, d)
    return d


def rewrite_png(d, name, fn):
    px = np.asarray(Image.open(d / name)).copy()
    px = fn(px)
    b = io.BytesIO()
    Image.fromarray(px).save(b, "PNG")
    (d / name).write_bytes(b.getvalue())
    m = json.loads((d / "manifest.json").read_text())
    m["files"][name] = {"bytes": len(b.getvalue()), "sha256": hashlib.sha256(b.getvalue()).hexdigest()}
    (d / "manifest.json").write_text(json.dumps(m))


def test_checker_catches_one_colour_texel(out, tmp_path):
    d = copy_out(out, tmp_path)

    def f(px):
        px[10, 10, 0] ^= 1
        return px
    rewrite_png(d, "T_hen_BaseColor.png", f)
    assert rows_failed(d) == ["colour"]


def test_checker_catches_unflipped_normal(out, tmp_path):
    d = copy_out(out, tmp_path)

    def f(px):
        px[..., 1] = 255 - px[..., 1]
        return px
    rewrite_png(d, "T_hen_Normal.png", f)
    assert rows_failed(d) == ["directx", "normal", "roundtrip"]  # the rebuilt master then reads as DirectX too


def test_checker_catches_swapped_orm(out, tmp_path):
    d = copy_out(out, tmp_path)
    rewrite_png(d, "T_hen_ORM.png", lambda px: px[..., ::-1].copy())
    assert "orm" in rows_failed(d)


def test_checker_catches_tampered_file(out, tmp_path):
    d = copy_out(out, tmp_path)
    (d / "SM_hen.glb").write_bytes((d / "SM_hen.glb").read_bytes()[:-4] + b"\0\0\0\1")
    assert "files" in rows_failed(d)


def test_checker_catches_wrong_turn(out, tmp_path):
    d = copy_out(out, tmp_path)
    m = json.loads((d / "manifest.json").read_text())
    m["mesh"]["turn"]["matrix"] = [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]  # the opposite quarter turn
    (d / "manifest.json").write_text(json.dumps(m))
    assert {"mesh_data", "turn"} <= set(rows_failed(d))


def test_bc4_estimate():
    flat = np.full((8, 8), 77, np.uint8)
    assert X.bc4_error(flat)["max"] == 0
    two = np.tile(np.array([0, 255], np.uint8), (8, 4))
    assert X.bc4_error(two)["max"] == 0  # two values sit on the endpoints
    ramp = np.arange(16, dtype=np.uint8).reshape(4, 4) * 10
    assert 0 < X.bc4_error(ramp)["max"] <= 11


# ------------------------------------------------------------------------------------ ue_import, pure functions ---
@pytest.fixture(scope="module")
def manifest(out):
    return json.loads((out / "manifest.json").read_text())


def test_sampler_types():
    assert U.sampler_type("TC_NORMALMAP", False) == "SAMPLERTYPE_NORMAL"
    assert U.sampler_type("TC_MASKS", False) == "SAMPLERTYPE_MASKS"
    assert U.sampler_type("TC_EDITOR_ICON", True) == "SAMPLERTYPE_COLOR"
    assert U.sampler_type("TC_BC7", False) == "SAMPLERTYPE_LINEAR_COLOR"
    assert U.sampler_type("TC_VECTOR_DISPLACEMENTMAP", False) == "SAMPLERTYPE_LINEAR_COLOR"
    for c, s in (("TC_NORMALMAP", True), ("TC_MASKS", True), ("TC_VECTOR_DISPLACEMENTMAP", True), ("TC_HDR", False)):
        with pytest.raises(ValueError):
            U.sampler_type(c, s)


def test_material_plan_default(manifest):
    mp = U.material_plan(manifest)
    assert mp["parent"] == "M_PipelinePSX_CNL" and mp["parent_path"] == "/Game/Pipeline/M_PipelinePSX_CNL"
    wired = {(a, o, p["member"]) for a, o, p in mp["to_property"]}
    assert wired == {("colour", "RGB", "MP_BASE_COLOR"), ("orm", "R", "MP_AMBIENT_OCCLUSION"),
                     ("orm", "G", "MP_ROUGHNESS"), ("orm", "B", "MP_METALLIC"), ("normal", "RGB", "MP_NORMAL")}
    for n in mp["nodes"]:
        assert ("sampler_source", U.E("SamplerSourceMode", "SSM_FROM_TEXTURE_ASSET")) in n["props"]


def test_texture_props_nearest(manifest):
    p = U.plan(manifest, "/x")
    for t in p["textures"]:
        d = dict(t["props"])
        assert d["filter"] == U.E("TextureFilter", "TF_NEAREST")
        assert d["mip_gen_settings"] == U.E("TextureMipGenSettings", "TMGS_NO_MIPMAPS")
        assert d["flip_green_channel"] is False
        assert d["srgb"] is (t["key"] == "colour")
    assert p["textures"][0]["file"] == "/x/T_hen_BaseColor.png"


def test_check_mesh(manifest):
    e = manifest["mesh"]["expected_ue_bounds_cm"]
    assert U.check_mesh(manifest, 1106, e["min"], e["max"])["ok"]
    r = U.check_mesh(manifest, 1106, [v * 100 for v in e["min"]], [v * 100 for v in e["max"]])
    assert not r["ok"] and any("applied twice" in p for p in r["problems"])
    r = U.check_mesh(manifest, 1106, [v / 100 for v in e["min"]], [v / 100 for v in e["max"]])
    assert any("did not convert" in p for p in r["problems"])
    r = U.check_mesh(manifest, 1106, [e["min"][1], e["min"][0], e["min"][2]], [e["max"][1], e["max"][0], e["max"][2]])
    assert not r["ok"] and r["facts"]["long_horizontal_axis"] == "y"  # turned the other way: caught
    assert not U.check_mesh(manifest, 1000, e["min"], e["max"])["ok"]


# ------------------------------------------------------------------------------------- ue_import against stub ---
def run_stub(out, **state):
    unreal_stub.reset(**state)
    ue = unreal_stub.make_module()
    return U.main([str(out / "manifest.json")], ue=ue), ue


def test_apply_with_stub(out):
    rep, ue = run_stub(out)
    assert rep["ok"] and rep["route"] == "interchange"
    A = unreal_stub.STATE["assets"]
    t = A["/Game/Pipeline/hen/T_hen_Normal"]
    assert t._p["filter"].member == "TF_NEAREST" and t._p["compression_settings"].member == "TC_NORMALMAP"
    assert t._p["srgb"] is False and A["/Game/Pipeline/hen/T_hen_BaseColor"]._p["srgb"] is True
    mesh = A["/Game/Pipeline/hen/SM_hen"]
    assert mesh.materials[0] is A["/Game/Pipeline/hen/MI_hen"]
    assert mesh.build._p["recompute_tangents"] is False and mesh.build._p["recompute_normals"] is False
    assert mesh._p["nanite_settings"]._p["enabled"] is False and mesh.collisions == ["BOX"]
    parent = A["/Game/Pipeline/M_PipelinePSX_CNL"]
    assert len(parent.expressions) == 3 and len(parent.links) == 5
    mi = A["/Game/Pipeline/hen/MI_hen"]
    assert mi.parent is parent and set(mi.textures) == {"BaseColor", "ORM", "Normal"}
    pipe = unreal_stub.STATE["last_pipeline"]
    assert pipe._p["material_pipeline"]._p["import_materials"] is False
    assert pipe._p["material_pipeline"]._p["texture_pipeline"]._p["import_textures"] is False


def test_names_read_back_as_name_objects(out):
    rep, _ = run_stub(out, names_wrapped=True)
    assert rep["ok"]


def test_checker_reads_factors_from_master(out, tmp_path):
    d = copy_out(out, tmp_path)
    m = json.loads((d / "manifest.json").read_text())
    m["material"]["factors_baked_into_maps"]["roughnessFactor"] = 0.5
    (d / "manifest.json").write_text(json.dumps(m))
    assert rows_failed(d) == ["factors"]


def test_unconfirmed_names_are_declared(out):
    run_stub(out)
    assert unreal_stub.STATE["unconfirmed"] <= set(U.UNCONFIRMED)


def test_apply_fallback_route(out):
    rep, _ = run_stub(out, interchange_gives_mesh=False)
    assert rep["ok"] and rep["route"] == "asset_import_task"
    assert any(l[0] == "log_warning" for l in unreal_stub.STATE["log"])


def test_apply_reports_double_scale(out):
    with pytest.raises(U.ImportFailed, match="applied twice"):
        run_stub(out, scale=10000.0)


def test_apply_reports_compile_errors(out):
    with pytest.raises(U.ImportFailed, match="compile"):
        run_stub(out, compile_errors=["sampler type mismatch"])


def test_stub_is_strict():
    unreal_stub.reset()
    ue = unreal_stub.make_module()
    with pytest.raises(AttributeError):
        ue.Texture2D("/x").set_editor_property("filter_mode", 0)
    with pytest.raises(AttributeError):
        ue.TextureFilter.TF_POINT
    with pytest.raises(AttributeError):
        ue.SomethingElse
