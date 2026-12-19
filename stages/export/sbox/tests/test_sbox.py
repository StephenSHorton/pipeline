"""Tests for export_sbox.py, judged by check_sbox.py (independent code) and by direct reads of the output."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parents[1]
A3 = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(A3 / "master"))
import check_sbox  # noqa: E402
import export_sbox  # noqa: E402
from glb import GLB  # noqa: E402

# The hen is not in git (its dense source is Hunyuan output, licence-restricted). It is read at run time from
# PIPELINE_ASSETS (default: a pipeline-assets folder beside the repo); without it these tests skip.
ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or Path(__file__).resolve().parents[4].parent / "pipeline-assets")
HEN = Path(os.environ.get("PIPELINE_HEN_EXPORT") or ASSETS / "a3/export/hen")
if not (HEN / "master.glb").is_file() or not (HEN / "sbox" / "manifest.json").is_file():
    pytest.skip(f"hen export not found at {HEN} (set PIPELINE_ASSETS or PIPELINE_HEN_EXPORT)", allow_module_level=True)
SETTINGS = HERE / "settings.json"


def run(export_dir: Path, out: Path, *sets: str) -> int:
    return export_sbox.main([str(export_dir), "--out", str(out), *[f"--set={s}" for s in sets]])


def failing(export_dir: Path, out: Path) -> set[str]:
    r = check_sbox.check(export_dir, out)
    return {n for n, ok, _ in r.rows if not ok}


def make_master(tmp: Path, edit=None, images: dict | None = None, asset_edit=None) -> Path:
    """A copy of the hen's export folder with the master's JSON edited and/or images replaced, asset.json re-hashed."""
    g = GLB.load(HEN / "master.glb")
    J = json.loads(json.dumps(g.J))
    binary = bytearray(g.bin)
    for img_i, arr in (images or {}).items():
        f = io.BytesIO()
        Image.fromarray(arr).save(f, "PNG")
        binary += b"\0" * (-len(binary) % 4)
        J["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(f.getvalue())})
        binary += f.getvalue()
        J["images"][img_i]["bufferView"] = len(J["bufferViews"]) - 1
    if edit:
        edit(J)
    data = GLB.from_json(J, bytes(binary)).to_bytes()
    d = tmp / "asset"
    d.mkdir(parents=True, exist_ok=True)
    (d / "master.glb").write_bytes(data)
    asset = json.loads((HEN / "asset.json").read_text())
    asset["master"]["sha256"] = hashlib.sha256(data).hexdigest()
    if asset_edit:
        asset_edit(asset)
    (d / "asset.json").write_text(json.dumps(asset))
    return d


# the shipped hen export ---------------------------------------------------------------------------------------------
def test_shipped_hen_export_passes_and_reruns_identically():
    r = check_sbox.check(HEN, HEN / "sbox", rerun=True)
    assert r.ok, [x for x in r.rows if not x[1]]
    man = json.loads((HEN / "sbox" / "manifest.json").read_text())
    assert man["mesh"]["triangles"] == 1106 and man["textures"]["color"]["size"] == [2048, 2048]
    assert "metal" not in man["textures"] and man["material"]["metalness"] == 0.0


def test_export_reads_only_master_and_asset_json(tmp_path):
    d = tmp_path / "only"
    d.mkdir()
    shutil.copy(HEN / "master.glb", d)
    shutil.copy(HEN / "asset.json", d)
    assert run(d, d / "sbox") == 0
    for f in (HEN / "sbox").rglob("*"):
        if f.is_file():
            assert (d / "sbox" / f.relative_to(HEN / "sbox")).read_bytes() == f.read_bytes(), f


# settings -----------------------------------------------------------------------------------------------------------
def test_turn_to_front_negates_x_and_z(tmp_path):
    assert run(HEN, tmp_path / "t", "turn=to_front") == 0
    assert run(HEN, tmp_path / "s", "turn=as_is") == 0
    assert not failing(HEN, tmp_path / "t")
    a, _, _, _ = check_sbox.parse_obj((tmp_path / "s/models/pipeline/hen/hen.obj").read_text())
    b, _, _, _ = check_sbox.parse_obj((tmp_path / "t/models/pipeline/hen/hen.obj").read_text())
    assert np.allclose(b, a * [-1, 1, -1], atol=2e-5)
    assert json.loads((tmp_path / "t/manifest.json").read_text())["mesh"]["front_written"] == "+z"


def test_directx_green_flips_only_green(tmp_path):
    assert run(HEN, tmp_path / "d", "normal_green=directx") == 0
    assert not failing(HEN, tmp_path / "d")
    a = np.asarray(Image.open(HEN / "sbox/textures/pipeline/hen/hen_normal.png"))
    b = np.asarray(Image.open(tmp_path / "d/textures/pipeline/hen/hen_normal.png"))
    assert (b[..., 1] == 255 - a[..., 1]).all() and (b[..., [0, 2]] == a[..., [0, 2]]).all()


@pytest.mark.parametrize("k", [1, 4, 16])
def test_upscale_settings(tmp_path, k):
    assert run(HEN, tmp_path / "u", f"upscale={k}") == 0
    assert not failing(HEN, tmp_path / "u")
    assert Image.open(tmp_path / "u/textures/pipeline/hen/hen_color.png").size == (256 * k, 256 * k)


def test_upscale_capped_by_max_texture(tmp_path):
    assert run(HEN, tmp_path / "c", "upscale=16", "max_texture=2048") == 0
    assert Image.open(tmp_path / "c/textures/pipeline/hen/hen_color.png").size == (2048, 2048)


@pytest.mark.parametrize("k,cap,want", [(16, 2048, 8), (12, 2048, 8), (16, 1024, 4), (8, 512, 1), (12, 4096, 12)])
def test_upscale_cap_lands_on_a_block_multiple(tmp_path, k, cap, want):
    assert run(HEN, tmp_path / "c", f"upscale={k}", f"max_texture={cap}") == 0
    assert Image.open(tmp_path / "c/textures/pipeline/hen/hen_color.png").size == (256 * want, 256 * want)
    assert not failing(HEN, tmp_path / "c")


def test_gloss_input_inverts_roughness(tmp_path):
    assert run(HEN, tmp_path / "g", "roughness_input=gloss") == 0
    assert not failing(HEN, tmp_path / "g")
    a = np.asarray(Image.open(HEN / "sbox/textures/pipeline/hen/hen_rough.png"))
    b = np.asarray(Image.open(tmp_path / "g/textures/pipeline/hen/hen_rough.png"))
    assert (b == 255 - a).all()


def test_odd_stem_gives_matching_clean_paths(tmp_path):
    d = make_master(tmp_path, asset_edit=lambda a: a.update(stem="Big Hen.v2"))
    out = tmp_path / "o"
    assert run(d, out) == 0
    assert not failing(d, out)
    man = json.loads((out / "manifest.json").read_text())
    assert man["mesh"]["file"] == "models/pipeline/big_hen_v2/big_hen_v2.obj"
    assert all(re.fullmatch(r"[a-z0-9_./]+", p) for p in man["files"])


@pytest.mark.parametrize("bad", ["upscale=6", "turn=sideways", "normal_green=up", "nosuch=1", "folder=Bad.Name"])
def test_bad_settings_refused(tmp_path, bad):
    assert run(HEN, tmp_path / "x", bad) == 1


def test_no_collision(tmp_path):
    assert run(HEN, tmp_path / "n", "collision=none") == 0
    assert not failing(HEN, tmp_path / "n")
    assert "Physics" not in (tmp_path / "n/models/pipeline/hen/hen.vmdl").read_text()


# other masters --------------------------------------------------------------------------------------------------------
def test_varying_metal_gets_a_metal_texture_and_a_stale_one_is_removed(tmp_path):
    g = GLB.load(HEN / "master.glb")
    mr = g.texture_pixels(3).copy()
    mr[:128, :, 2] = 255  # top half metal
    d = make_master(tmp_path, lambda J: J["materials"][0]["pbrMetallicRoughness"].update(metallicFactor=1.0), images={3: mr})
    out = tmp_path / "out"
    assert run(d, out) == 0
    assert not failing(d, out)
    vm = check_sbox.parse_vmat((out / "materials/pipeline/hen/hen.vmat").read_text())
    assert vm["F_METALNESS_TEXTURE"] == "1" and "g_flMetalness" not in vm
    metal = np.asarray(Image.open(out / vm["TextureMetalness"]))
    assert metal[: 128 * 8].min() == 255 and metal[128 * 8:].max() == 0
    # the next master has no metal again: the old metal map must go
    shutil.copy(HEN / "master.glb", d / "master.glb")
    shutil.copy(HEN / "asset.json", d / "asset.json")
    assert run(d, out) == 0
    assert not (out / "textures/pipeline/hen/hen_metal.png").exists()
    assert not failing(d, out)


def test_factors_are_baked_and_checked(tmp_path):
    def edit(J):
        m = J["materials"][0]
        m["pbrMetallicRoughness"].update(roughnessFactor=0.5, metallicFactor=0.0, baseColorFactor=[0.5, 1.0, 0.25, 1.0])
        m["normalTexture"]["scale"] = 0.5
        m["occlusionTexture"]["strength"] = 0.5
    d = make_master(tmp_path, edit)
    assert run(d, tmp_path / "o") == 0
    assert not failing(d, tmp_path / "o")
    rough = np.asarray(Image.open(tmp_path / "o/textures/pipeline/hen/hen_rough.png"))[::8, ::8]
    src = GLB.load(HEN / "master.glb").texture_pixels(3)[..., 1]
    assert np.abs(rough.astype(int) - np.round(src * 0.5)).max() == 0


def test_turned_master_with_plus_x_front(tmp_path):
    d = make_master(tmp_path, asset_edit=lambda a: a["axes"].update(front="+x"))
    assert run(d, tmp_path / "x", "turn=to_front") == 0
    assert not failing(d, tmp_path / "x")
    assert json.loads((tmp_path / "x/manifest.json").read_text())["mesh"]["turned_degrees_about_y"] == 270


@pytest.mark.parametrize("what", ["rig", "two_materials", "blend", "sha"])
def test_unsupported_masters_refused(tmp_path, what):
    edit = asset_edit = None
    if what == "rig":
        asset_edit = lambda a: a.update(rig={"bones": 3})  # noqa: E731
    elif what == "two_materials":
        edit = lambda J: J["materials"].append(dict(J["materials"][0]))  # noqa: E731
    elif what == "blend":
        edit = lambda J: J["materials"][0].update(alphaMode="BLEND")  # noqa: E731
    elif what == "sha":
        asset_edit = lambda a: a["master"].update(sha256="0" * 64)  # noqa: E731
    d = make_master(tmp_path, edit, asset_edit=asset_edit)
    # a rig is not a failure: no s&box files, by decision (D53), with the engines' "not made" code
    assert run(d, tmp_path / "o") == (3 if what == "rig" else 1)
    assert not (tmp_path / "o").exists()


# the checker catches broken output ------------------------------------------------------------------------------------
def tampered(tmp_path, change) -> set[str]:
    out = tmp_path / "b"
    shutil.copytree(HEN / "sbox", out)
    change(out)
    man = json.loads((out / "manifest.json").read_text())  # re-hash, so only the content checks can catch it
    for p in man["files"]:
        b = (out / p).read_bytes()
        man["files"][p] = {"bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()}
    (out / "manifest.json").write_text(json.dumps(man))
    return failing(HEN, out)


def edit_text(out: Path, rel: str, fn) -> None:
    (out / rel).write_text(fn((out / rel).read_text()))


def test_checker_catches_one_wrong_texel(tmp_path):
    def change(out):
        p = out / "textures/pipeline/hen/hen_color.png"
        a = np.asarray(Image.open(p)).copy()
        a[800:808, 800:808] ^= 1
        Image.fromarray(a).save(p)
    assert tampered(tmp_path, change) == {"tex_color"}


def test_checker_catches_a_blurred_block(tmp_path):
    def change(out):
        p = out / "textures/pipeline/hen/hen_ao.png"
        a = np.asarray(Image.open(p)).copy()
        a[0:8:2, 0:8] = 7
        a[1:8:2, 0:8] = 9
        Image.fromarray(a).save(p)
    assert "tex_ao" in tampered(tmp_path, change)


def test_checker_catches_unflipped_v(tmp_path):
    def change(out):
        edit_text(out, "models/pipeline/hen/hen.obj", lambda t: "\n".join(
            (f"vt {l.split()[1]} {1 - float(l.split()[2]):.7f}" if l.startswith("vt ") else l) for l in t.splitlines()) + "\n")
    assert tampered(tmp_path, change) == {"obj_uvs"}


def test_checker_catches_reversed_winding(tmp_path):
    def change(out):
        edit_text(out, "models/pipeline/hen/hen.obj", lambda t: "\n".join(
            ("f " + " ".join(l.split()[1:][::-1]) if l.startswith("f ") else l) for l in t.splitlines()) + "\n")
    assert "obj_winding" in tampered(tmp_path, change)


def test_checker_catches_centimetres(tmp_path):
    def change(out):
        edit_text(out, "models/pipeline/hen/hen.obj", lambda t: "\n".join(
            ("v " + " ".join(f"{float(x) * 2.54:.5f}" for x in l.split()[1:]) if l.startswith("v ") else l) for l in t.splitlines()) + "\n")
    assert {"obj_positions", "obj_up_y"} <= tampered(tmp_path, change)


def test_checker_catches_z_up(tmp_path):
    def change(out):
        def swap(l):
            if l.startswith(("v ", "vn ")):
                h, x, y, z = l.split()
                return f"{h} {x} {z} {y}"
            return l
        edit_text(out, "models/pipeline/hen/hen.obj", lambda t: "\n".join(swap(l) for l in t.splitlines()) + "\n")
    assert {"obj_positions", "obj_normals", "obj_up_y"} <= tampered(tmp_path, change)


def test_checker_catches_bad_material_paths(tmp_path):
    def change(out):
        edit_text(out, "materials/pipeline/hen/hen.vmat", lambda t: t.replace("hen_rough.png", "hen_roughness.png"))
    assert tampered(tmp_path, change) == {"vmat_textures"}


def test_checker_catches_metal_switched_on(tmp_path):
    def change(out):
        edit_text(out, "materials/pipeline/hen/hen.vmat", lambda t: t.replace('g_flMetalness "0.000"', 'g_flMetalness "1.000"'))
    assert tampered(tmp_path, change) == {"vmat_metal"}


def test_checker_catches_home_path_and_stray_file(tmp_path):
    def change(out):
        edit_text(out, "materials/pipeline/hen/hen.vmat", lambda t: "// /Users/someone/x\n" + t)
        (out / "stray.txt").write_text("x")
    assert tampered(tmp_path, change) == {"no_paths_or_dates", "files"}
