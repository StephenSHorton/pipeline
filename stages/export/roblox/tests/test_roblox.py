"""Checks the Roblox export with code of its own: its own GLB reader, its own map maths, PIL only to decode PNGs.

The exporter's output folder (export/<stem>/roblox) is checked as shipped; variants (upscale, AO, other fronts,
limits) are written into pytest's temporary folder. Nothing asset-specific: every expectation is derived from the
master and asset.json.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
# The hen is not in git (its dense source is Hunyuan output, licence-restricted). It is read at run time from
# PIPELINE_ASSETS (default: a pipeline-assets folder beside the repo); without it these tests skip.
ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or Path(__file__).resolve().parents[4].parent / "pipeline-assets")
EXPORT = Path(os.environ.get("EXPORT_DIR") or os.environ.get("PIPELINE_HEN_EXPORT") or ASSETS / "a3/export/hen")
if not (EXPORT / "master.glb").is_file() or not (EXPORT / "roblox" / "manifest.json").is_file():
    pytest.skip(f"hen export not found at {EXPORT} (set PIPELINE_ASSETS or PIPELINE_HEN_EXPORT)", allow_module_level=True)
OUT = EXPORT / "roblox"
PY = sys.executable
TOOL = ROOT / "export_roblox.py"


# a GLB reader independent of ../master/glb.py --------------------------------------------------------------------------
def read_glb(path: Path):
    b = Path(path).read_bytes()
    magic, ver, total = struct.unpack_from("<4sII", b)
    assert magic == b"glTF" and ver == 2 and total == len(b)
    n, k = struct.unpack_from("<I4s", b, 12)
    assert k == b"JSON"
    J = json.loads(b[20:20 + n])
    m, k2 = struct.unpack_from("<I4s", b, 20 + n)
    assert k2 == b"BIN\0"
    B = b[28 + n:28 + n + m]
    return J, B


def acc(J, B, i):
    a = J["accessors"][i]
    v = J["bufferViews"][a["bufferView"]]
    dt = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1"}[a["componentType"]]
    c = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    assert "byteStride" not in v
    o = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    return np.frombuffer(B, dt, a["count"] * c, o).reshape(a["count"], c)


def img(J, B, tex):
    v = J["bufferViews"][J["images"][J["textures"][tex]["source"]]["bufferView"]]
    return Image.open(io.BytesIO(B[v["byteOffset"]:v["byteOffset"] + v["byteLength"]]))


def png(p):
    return Image.open(p)


def master():
    asset = json.loads((EXPORT / "asset.json").read_text())
    J, B = read_glb(EXPORT / asset["master"]["file"])
    m = J["materials"][0]
    pbr = m["pbrMetallicRoughness"]
    maps = {
        "color": np.asarray(img(J, B, pbr["baseColorTexture"]["index"]).convert("RGBA")),
        "normal": np.asarray(img(J, B, m["normalTexture"]["index"]).convert("RGB")),
        "mr": np.asarray(img(J, B, pbr["metallicRoughnessTexture"]["index"]).convert("RGB")),
        "ao": np.asarray(img(J, B, m["occlusionTexture"]["index"]).convert("RGB")) if "occlusionTexture" in m else None,
    }
    prim = J["meshes"][0]["primitives"][0]
    mesh = {k: acc(J, B, i).astype(np.float64) for k, i in prim["attributes"].items()}
    mesh["indices"] = acc(J, B, prim["indices"]).ravel()
    return asset, J, m, maps, mesh


def run(*args, out: Path, export_dir: Path = EXPORT, ok=True):
    r = subprocess.run([PY, "-B", str(TOOL), str(export_dir), "--out", str(out), *args], capture_output=True, text=True)
    assert (r.returncode == 0) == ok, r.stdout + r.stderr
    return r


def expected_turn(front: str, target: str = "+z") -> np.ndarray:
    """Rotation about +Y taking front to target, built from 90-degree steps (independent of the exporter's maths)."""
    q = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], float)  # +90 about Y: +z -> +x
    vec = {"+z": [0, 0, 1], "-z": [0, 0, -1], "+x": [1, 0, 0], "-x": [-1, 0, 0]}
    for n in range(4):
        R = np.linalg.matrix_power(q, n)
        if np.allclose(R @ vec[front], vec[target]):
            return R
    raise AssertionError


def blocks_equal(big: np.ndarray, small: np.ndarray, k: int) -> bool:
    """big is small with every texel repeated k x k."""
    if big.shape[:2] != (small.shape[0] * k, small.shape[1] * k):
        return False
    for dy in range(k):
        for dx in range(k):
            if not np.array_equal(big[dy::k, dx::k], small):
                return False
    return True


def srgb2lin(c):
    c = c / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin2srgb(c):
    c = np.clip(c, 0, 1)
    return np.round(np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055) * 255)


# the shipped folder ---------------------------------------------------------------------------------------------------
def test_manifest_lists_every_file_with_its_hash():
    man = json.loads((OUT / "manifest.json").read_text())
    on_disk = {p.name for p in OUT.iterdir() if p.is_file()} - {"manifest.json"}
    assert set(man["files"]) == on_disk
    for name, f in man["files"].items():
        b = (OUT / name).read_bytes()
        assert len(b) == f["bytes"] and hashlib.sha256(b).hexdigest() == f["sha256"], name
    asset = json.loads((EXPORT / "asset.json").read_text())
    assert man["master"]["sha256"] == asset["master"]["sha256"]
    assert man["engine"] == "roblox" and man["stem"] == asset["stem"]
    assert man["facts"] and all(f["url"].startswith("https://create.roblox.com/docs/") for f in man["facts"])
    assert man["only_in_studio"]


def test_rerun_is_byte_identical(tmp_path):
    run(out=tmp_path)
    for p in OUT.iterdir():
        assert (tmp_path / p.name).read_bytes() == p.read_bytes(), p.name


def test_maps_match_master_texel_for_texel():
    asset, J, m, mm, _ = master()
    man = json.loads((OUT / "manifest.json").read_text())
    k = man["settings"]["upscale"]
    stem = asset["stem"]
    pbr = m["pbrMetallicRoughness"]
    rf, mf = pbr.get("roughnessFactor", 1.0), pbr.get("metallicFactor", 1.0)
    color, normal = png(OUT / f"{stem}_color.png"), png(OUT / f"{stem}_normal.png")
    rough, metal = png(OUT / f"{stem}_roughness.png"), png(OUT / f"{stem}_metalness.png")
    assert normal.mode == "RGB" and rough.mode == "L" and metal.mode == "L"
    has_alpha = (mm["color"][..., 3] < 255).any()
    assert color.mode == ("RGBA" if has_alpha else "RGB")
    sizes = {im.size for im in (color, normal, rough, metal)}
    assert len(sizes) == 1, "Roblox samples every map on the colour map's grid"
    assert max(sizes.pop()) <= man["settings"]["max_texture_px"]
    want_color = mm["color"] if has_alpha else mm["color"][..., :3]
    if not man["settings"]["ao_into_color"]:
        assert blocks_equal(np.asarray(color), want_color, k)
    assert blocks_equal(np.asarray(normal), mm["normal"], k)  # both OpenGL, scale 1: no change
    assert m["normalTexture"].get("scale", 1.0) == 1.0
    assert blocks_equal(np.asarray(rough), np.clip(np.round(mm["mr"][..., 1] * rf), 0, 255).astype(np.uint8), k)
    assert blocks_equal(np.asarray(metal), np.clip(np.round(mm["mr"][..., 2] * mf), 0, 255).astype(np.uint8), k)


def test_normal_map_is_unit_length_and_points_out():
    stem = json.loads((EXPORT / "asset.json").read_text())["stem"]
    n = np.asarray(png(OUT / f"{stem}_normal.png")).astype(float) / 255 * 2 - 1
    assert (n[..., 2] > 0).all()
    assert np.abs(np.linalg.norm(n, axis=2) - 1).max() < 0.02


def test_mesh_matches_master_after_turn_and_scale():
    asset, _, _, _, M = master()
    man = json.loads((OUT / "manifest.json").read_text())
    s = man["settings"]
    J, B = read_glb(OUT / f"{asset['stem']}.glb")
    assert len(J["meshes"]) == 1 and len(J["meshes"][0]["primitives"]) == 1 and len(J["nodes"]) == 1
    assert not any(k in J["nodes"][0] for k in ("matrix", "rotation", "scale", "translation"))
    prim = J["meshes"][0]["primitives"][0]
    E = {k: acc(J, B, i).astype(np.float64) for k, i in prim["attributes"].items()}
    idx = acc(J, B, prim["indices"]).ravel()
    R = expected_turn(asset["axes"]["front"], s["target_front"])
    k = 1 / s["metres_per_stud"] if s["mesh_units"] == "studs" else 1
    assert np.abs(E["POSITION"] - (M["POSITION"] @ R.T) * k).max() < 1e-5 * k
    assert np.abs(E["NORMAL"] - M["NORMAL"] @ R.T).max() < 1e-6
    assert np.abs(E["TANGENT"][:, :3] - M["TANGENT"][:, :3] @ R.T).max() < 1e-6
    assert np.array_equal(E["TANGENT"][:, 3], M["TANGENT"][:, 3])
    assert np.array_equal(E["TEXCOORD_0"], M["TEXCOORD_0"])
    assert np.array_equal(idx, M["indices"])
    assert len(idx) // 3 <= s["max_triangles"]
    pa = J["accessors"][prim["attributes"]["POSITION"]]
    assert np.allclose(pa["min"], E["POSITION"].min(0)) and np.allclose(pa["max"], E["POSITION"].max(0))
    # tangent frames still orthogonal; size in studs is the master's metres / metres_per_stud
    assert np.abs((E["NORMAL"] * E["TANGENT"][:, :3]).sum(1)).max() < 1e-3
    size_m = np.array([asset["size_m"][a] for a in "xyz"])
    size = E["POSITION"].max(0) - E["POSITION"].min(0)
    assert np.allclose(np.abs(R) @ size_m * k, size, atol=2e-3 * k)


def test_glb_textures_and_samplers():
    asset, *_ = master()
    stem = asset["stem"]
    J, B = read_glb(OUT / f"{stem}.glb")
    man = json.loads((OUT / "manifest.json").read_text())
    if not man["settings"]["embed_textures_in_glb"]:
        pytest.skip("textures not embedded")
    assert all(sp["magFilter"] == 9728 and sp["minFilter"] == 9728 for sp in J["samplers"])
    assert all("sampler" in t for t in J["textures"])
    m = J["materials"][0]
    pbr = m["pbrMetallicRoughness"]
    assert np.array_equal(np.asarray(img(J, B, pbr["baseColorTexture"]["index"])), np.asarray(png(OUT / f"{stem}_color.png")))
    assert np.array_equal(np.asarray(img(J, B, m["normalTexture"]["index"])), np.asarray(png(OUT / f"{stem}_normal.png")))
    mr = np.asarray(img(J, B, pbr["metallicRoughnessTexture"]["index"]))
    assert np.array_equal(mr[..., 1], np.asarray(png(OUT / f"{stem}_roughness.png")))
    assert np.array_equal(mr[..., 2], np.asarray(png(OUT / f"{stem}_metalness.png")))
    # an importer that ignores the map must not see metal where the map has none
    assert pbr["metallicFactor"] == (1.0 if mr[..., 2].any() else 0.0)
    assert ("occlusionTexture" in m) == man["settings"]["keep_occlusion_in_glb"]
    assert not J.get("extensionsRequired")


def test_luau_snippet():
    asset = json.loads((EXPORT / "asset.json").read_text())
    stem = asset["stem"]
    man = json.loads((OUT / "manifest.json").read_text())
    text = (OUT / f"{stem}_surface_appearance.luau").read_text()
    for need in (f"Enum.ResamplerMode.{man['settings']['resample_mode']}", "ColorMapContent", "NormalMapContent",
                 "RoughnessMapContent", "MetalnessMapContent", f"{stem}_color.png", f"{stem}_metalness.png",
                 f"Enum.CollisionFidelity.{man['collision_fidelity']}", "Content.fromAssetId"):
        assert need in text, need
    tool = shutil.which("luau-analyze")
    if tool:
        r = subprocess.run([tool, str(OUT / f"{stem}_surface_appearance.luau")], capture_output=True, text=True)
        # without Roblox's type definitions only unknown-global errors are allowed; any syntax error fails
        bad = [l for l in (r.stdout + r.stderr).splitlines()
               if l.strip() and "Unknown global" not in l and "Unknown type 'MeshPart'" not in l]
        assert not bad, bad


# variants -------------------------------------------------------------------------------------------------------------
def test_upscale_is_whole_pixel_repeat(tmp_path):
    run("--set", "upscale=4", out=tmp_path)
    stem = json.loads((EXPORT / "asset.json").read_text())["stem"]
    for name in ("color", "normal", "roughness", "metalness"):
        big, small = np.asarray(png(tmp_path / f"{stem}_{name}.png")), np.asarray(png(OUT / f"{stem}_{name}.png"))
        assert blocks_equal(big, small, 4), name


def test_upscale_over_limit_fails(tmp_path):
    r = run("--set", "upscale=8", out=tmp_path, ok=False)
    assert "max_texture_px" in r.stderr + r.stdout


def test_triangle_limit_fails(tmp_path):
    r = run("--set", "max_triangles=100", out=tmp_path, ok=False)
    assert "triangles" in r.stderr + r.stdout


def test_ao_into_color(tmp_path):
    asset, _, m, mm, _ = master()
    if mm["ao"] is None:
        pytest.skip("master has no occlusion map")
    run("--set", "ao_into_color=true", "--set", "ao_strength=0.5", out=tmp_path)
    got = np.asarray(png(tmp_path / f"{asset['stem']}_color.png"))[..., :3].astype(float)
    ao = mm["ao"][..., 0] / 255.0
    k = 0.5 * m["occlusionTexture"].get("strength", 1.0)
    want = lin2srgb(srgb2lin(mm["color"][..., :3].astype(float)) * (1 - k * (1 - ao))[..., None])
    assert np.abs(got - want).max() <= 1
    full = mm["ao"][..., 0] == 255
    assert np.array_equal(got[full], mm["color"][..., :3][full].astype(float))


@pytest.mark.parametrize("front", ["-z", "+x", "-x"])
def test_other_fronts_are_turned_to_roblox_front(tmp_path, front):
    """Same master, asset.json declaring another front: the exporter must turn the mesh about +Y by the right angle."""
    src = tmp_path / "asset"
    src.mkdir()
    asset = json.loads((EXPORT / "asset.json").read_text())
    shutil.copy(EXPORT / asset["master"]["file"], src / asset["master"]["file"])
    asset["axes"]["front"] = front
    (src / "asset.json").write_text(json.dumps(asset))
    run(out=tmp_path / "out", export_dir=src)
    _, _, _, _, M = master()
    J, B = read_glb(tmp_path / "out" / f"{asset['stem']}.glb")
    P = acc(J, B, J["meshes"][0]["primitives"][0]["attributes"]["POSITION"]).astype(float)
    vec = {"+z": [0, 0, 1], "-z": [0, 0, -1], "+x": [1, 0, 0], "-x": [-1, 0, 0]}
    # the vertex farthest along the declared front must be farthest along the file's +z, which Studio's importer turns to Roblox's front
    i = np.argmax(M["POSITION"] @ np.array(vec[front], float))
    assert np.isclose(P[i] @ np.array([0, 0, 1.0]), (P @ np.array([0, 0, 1.0])).max())
    assert np.allclose(P[:, 1], M["POSITION"][:, 1] / 0.28, atol=1e-4)  # up untouched


def test_mismatched_master_is_refused(tmp_path):
    src = tmp_path / "asset"
    src.mkdir()
    asset = json.loads((EXPORT / "asset.json").read_text())
    b = bytearray((EXPORT / asset["master"]["file"]).read_bytes())
    b[-1] ^= 1
    (src / asset["master"]["file"]).write_bytes(bytes(b))
    shutil.copy(EXPORT / "asset.json", src / "asset.json")
    r = run(out=tmp_path / "out", export_dir=src, ok=False)
    assert "sha256" in r.stderr + r.stdout


# a rigged master (D52): one skinned glb in studs, its root at the origin, every clip -----------------------------------
sys.path[:0] = [str(ROOT.parent / "master"), str(ROOT.parent / "master" / "tests")]
import make_rig  # noqa: E402
import rig  # noqa: E402
from glb import GLB  # noqa: E402


@pytest.fixture(scope="module", params=[True, False], ids=["root_weighted", "root_unweighted"])
def rigged(request, tmp_path_factory):
    t = tmp_path_factory.mktemp("rig")
    src = make_rig.rigged_asset(EXPORT, t / "asset", root_weighted=request.param)
    a = json.loads((src / "asset.json").read_text())
    a["axes"]["front"] = "+x"  # not Roblox's front, so the turn is baked into the rig too
    (src / "asset.json").write_text(json.dumps(a))
    run("--height", "1.5", out=t / "out", export_dir=src)
    return src, t / "out", request.param


def test_rigged_writes_the_same_files_and_a_skinned_glb(rigged):
    src, out, _ = rigged
    assert sorted(p.name for p in out.iterdir()) == sorted(
        ["thing.glb", "thing_color.png", "thing_normal.png", "thing_roughness.png", "thing_metalness.png",
         "thing_surface_appearance.luau", "manifest.json"])
    g = GLB.load(out / "thing.glb")
    rows = rig.check(g, root_at_origin=True)
    assert [r for r in rows if r["status"] == "FAIL"] == [], rows
    # the maps embedded nearest, as a prop's
    assert g.J["samplers"] == [{"magFilter": 9728, "minFilter": 9728, "wrapS": 33071, "wrapT": 33071}]


def test_rigged_moves_as_the_master_in_studs(rigged):
    src, out, _ = rigged
    m = json.loads((out / "manifest.json").read_text())
    k = m["mesh"]["scale"]
    deg = m["mesh"]["turned_about_y_deg"]
    assert deg == 270  # +x front to +z
    c, s = round(np.cos(np.radians(deg))), round(np.sin(np.radians(deg)))
    R = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    master_g, out_g = GLB.load(src / "master.glb"), GLB.load(out / "thing.glb")
    ok, worst, n = rig.pose_match(master_g, out_g, R, k)
    assert ok and n == 7, worst
    P = out_g.accessor(out_g.J["meshes"][0]["primitives"][0]["attributes"]["POSITION"])
    assert abs(float(np.ptp(P[:, 1])) * 0.28 - 1.5) < 1e-4  # 1.5 m tall, in studs


def test_rigged_manifest_says_how_clips_come_in(rigged):
    _, out, weighted = rigged
    m = json.loads((out / "manifest.json").read_text())
    r = m["rig"]
    assert [c["name"] for c in r["clips"]] == ["Wag", "Hop"]
    assert r["root"].get("added", False) == weighted
    assert r["joints"][-1] == ("Root" if weighted else "upper")
    assert "RBX_ANIMSAVES" in r["clips_in_studio"] and "uploads nothing" in r["clips_in_studio"]
    assert m["anchored"] is False
    assert any("devforum.roblox.com/t/animation-import-improvements" in f["url"] for f in m["facts"])
    assert any("Keep Zero Influence Bones" in x for x in m["only_in_studio"])


def test_props_manifest_has_no_rig():
    assert "rig" not in json.loads((OUT / "manifest.json").read_text())
