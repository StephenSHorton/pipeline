"""Tests for master.py and check_master.py. Run: ./run_tests.sh (pytest -p no:cacheprovider, python -B).

GOOD is the finished GLB master.py starts from; it defaults to the hen (PIPELINE_ASSETS/a1/out/hen.glb) and can be
set with MASTER_TEST_GLB, with MASTER_TEST_PARTS and MASTER_TEST_DELIT for its reports."""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import check_master  # noqa: E402
import master  # noqa: E402
import make_broken  # noqa: E402
from glb import GLB  # noqa: E402
from maps import green_convention  # noqa: E402

# The hen is not in git (its dense source is Hunyuan output, licence-restricted). It is read at run time from
# PIPELINE_ASSETS (default: a pipeline-assets folder beside the repo); without it these tests skip.
ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or Path(__file__).resolve().parents[4].parent / "pipeline-assets")
A = ASSETS
GOOD = Path(os.environ.get("MASTER_TEST_GLB", A / "a1/out/hen.glb"))
PARTS = Path(os.environ.get("MASTER_TEST_PARTS", A / "a1/out/maps/parts.json"))
DELIT = Path(os.environ.get("MASTER_TEST_DELIT", A / "a1/out/maps/light.json"))
PY = [sys.executable, "-B"]
# The tangent comparison needs the MikkTSpace C library (tools/mikktspace). Build it into target/ when it is not given.
if not os.environ.get("PIPELINE_MIKK"):
    _lib = ROOT.parents[2] / "target" / "mikk.dylib"
    if not _lib.is_file():
        subprocess.run(["sh", str(ROOT.parents[2] / "tools/mikktspace/build.sh"), str(_lib)], capture_output=True)
    if _lib.is_file():
        os.environ["PIPELINE_MIKK"] = str(_lib)
MIKK = bool(os.environ.get("PIPELINE_MIKK"))
if not all(p.is_file() for p in (GOOD, PARTS, DELIT)):
    pytest.skip(f"hen inputs not found under {A} (set PIPELINE_ASSETS or MASTER_TEST_*)", allow_module_level=True)


def run_check(glb: Path, *args) -> tuple[int, dict]:
    p = subprocess.run([*PY, str(ROOT / "check_master.py"), str(glb), "--json", *args], capture_output=True, text=True)
    assert p.stdout, p.stderr
    return p.returncode, json.loads(p.stdout)


def failed(rep: dict) -> set[str]:
    return {r["id"] for r in rep["rows"] if r["status"] == "FAIL"}


@pytest.fixture(scope="session")
def made(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("export")
    p = subprocess.run([*PY, str(ROOT / "master.py"), str(GOOD), "hen", "--out", str(out), "--parts", str(PARTS),
                        "--delit-report", str(DELIT), "--front=-z"], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    return out / "hen"


@pytest.fixture(scope="session")
def broken(made, tmp_path_factory) -> tuple[Path, dict]:
    out = tmp_path_factory.mktemp("broken")
    return out, make_broken.write(made / "master.glb", made / "asset.json", out)


# the master -----------------------------------------------------------------------------------------------------------
def test_master_passes(made):
    code, rep = run_check(made / "master.glb")
    assert code == 0 and rep["passed"], failed(rep)
    ids = {r["id"] for r in rep["rows"] if r["status"] == "ok"}
    for need in ("one_mesh", "triangles", "no_dense", "attributes", "tangents", *(("mikktspace",) if MIKK else ()), "nearest",
                 "texture_size", "normal_green", "metallic_factor", "metal", "delit", "units", "transforms", "manifest"):
        assert need in ids, need


def test_master_changes_only_metallic_factor(made):
    src, out = GOOD.read_bytes(), (made / "master.glb").read_bytes()
    a, b = GLB.read(src), GLB.read(out)
    assert a.bin == b.bin
    assert len(src) == len(out)
    diff = [i for i in range(len(src)) if src[i] != out[i]]
    assert len(diff) == 1 and diff[0] < 20 + len(a.json_text)  # one byte, inside the JSON chunk
    want = copy.deepcopy(a.J)
    want["materials"][0]["pbrMetallicRoughness"]["metallicFactor"] = 0
    assert b.J == want
    doc = json.loads((made / "asset.json").read_text())
    (c,) = doc["master"]["changes"]
    assert c["file_offset"] == diff[0] and doc["master"]["proof"]["bytes_differing"] == 1
    assert doc["master"]["sha256"] == hashlib.sha256(out).hexdigest()


def test_master_matches_the_export_folder(made):
    """The hen's reference export (pipeline-assets a3/export/hen/master.glb) is what master.py makes today."""
    shipped = Path(os.environ.get("PIPELINE_HEN_EXPORT") or A / "a3/export/hen") / "master.glb"
    if GOOD != A / "a1/out/hen.glb" or not shipped.exists():
        pytest.skip("not the hen")
    assert shipped.read_bytes() == (made / "master.glb").read_bytes()


def test_master_again_changes_nothing(made, tmp_path):
    out, changes, proof = master.build_master((made / "master.glb").read_bytes())
    assert changes == [] and out == (made / "master.glb").read_bytes()


def test_absent_factor_is_inserted():
    g = GLB.read(GOOD.read_bytes())
    J = copy.deepcopy(g.J)
    J["materials"][0]["pbrMetallicRoughness"].pop("metallicFactor")
    src = GLB.from_json(J, g.bin).to_bytes()
    out, changes, proof = master.build_master(src)
    b = GLB.read(out)
    assert b.bin == g.bin and b.J["materials"][0]["pbrMetallicRoughness"]["metallicFactor"] == 0
    assert changes[0]["from"] == "absent (means 1)" and not proof["json_re_serialised"]
    assert len(out) % 4 == 0 and len(b.json_text) % 4 == 0


def test_asset_json(made):
    doc = json.loads((made / "asset.json").read_text())
    assert doc["format"] == "pipeline-asset" and doc["version"] == 2
    assert doc["mesh"]["triangles"] <= 1107 and doc["textures"]["size"] == [256, 256]
    assert all(v > 0 for v in doc["size_m"].values())
    assert doc["collider"]["box"]["size_m"] == [doc["size_m"][k] for k in "xyz"]
    assert doc["collider"]["hull"]["point_count"] <= 32
    assert set(doc["parts"]["parts"]) and all(p["metal"] is False for p in doc["parts"]["parts"].values())
    assert doc["material"]["delit"]["delit"] is True and doc["material"]["metallicFactor"] == 0
    for k in ("source", "licence", "author"):
        assert k in doc


def test_raw_finished_glb_fails_only_on_metallic_factor(made, tmp_path):
    """The finished GLB before master.py: metallicFactor 1 over a map with no metal."""
    raw = tmp_path / "master.glb"
    raw.write_bytes(GOOD.read_bytes())
    a = json.loads((made / "asset.json").read_text())
    a["master"]["sha256"] = hashlib.sha256(raw.read_bytes()).hexdigest()
    (tmp_path / "asset.json").write_text(json.dumps(a))
    code, rep = run_check(raw)
    assert code == 1 and failed(rep) == {"metallic_factor"}


# broken masters ---------------------------------------------------------------------------------------------------------
CASES = list(make_broken.cases(GLB.load(GOOD)))


def test_enough_cases():
    must = {"linear_sampler", "missing_tangents", "missing_normal_map", "directx_normal_map", "metal_factor", "metal_map",
            "centimetres", "dense_mesh_embedded", "two_meshes", "missing_occlusion"}
    assert must <= set(CASES) and len(CASES) >= 8


@pytest.mark.parametrize("case", CASES)
def test_broken_fails_with_its_own_check(broken, case):
    folder, listing = broken
    c = listing[case]
    code, rep = run_check(folder / case / "master.glb", *c["args"])
    assert code == 1, f"{case} passed"
    assert failed(rep) == set(c["expect"]), f"{case}: failed {sorted(failed(rep))}, expected {c['expect']}"
    text = " | ".join(r["text"] for r in rep["rows"] if r["status"] == "FAIL")
    assert c["says"] in text, f"{case}: no {c['says']!r} in {text}"


# the green test, from first principles -------------------------------------------------------------------------------------
def quad(normal_px: np.ndarray) -> GLB:
    """A 1 m quad in the XY plane facing +Z, UVs over the whole image (v down the rows), tangent +X, w = +1."""
    P = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], np.float32)
    N = np.tile(np.float32([0, 0, 1]), (4, 1))
    T = np.tile(np.float32([1, 0, 0, 1]), (4, 1))
    U = np.c_[P[:, 0], 1 - P[:, 1]].astype(np.float32)
    I = np.array([0, 1, 2, 0, 2, 3], np.uint32)
    b = io.BytesIO()
    Image.fromarray(normal_px).save(b, "PNG")
    chunks = [P.tobytes(), N.tobytes(), T.tobytes(), U.tobytes(), I.tobytes(), b.getvalue()]
    binary, views = b"", []
    for c in chunks:
        binary += b"\0" * (-len(binary) % 4)
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(c)})
        binary += c
    acc = lambda v, n, t, c: {"bufferView": v, "count": n, "type": t, "componentType": c}
    J = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": 0}], "bufferViews": views,
         "accessors": [acc(0, 4, "VEC3", 5126), acc(1, 4, "VEC3", 5126), acc(2, 4, "VEC4", 5126), acc(3, 4, "VEC2", 5126), acc(4, 6, "SCALAR", 5125)],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TANGENT": 2, "TEXCOORD_0": 3}, "indices": 4, "material": 0}]}],
         "materials": [{"normalTexture": {"index": 0}}], "textures": [{"source": 0, "sampler": 0}],
         "samplers": [{"magFilter": 9728, "minFilter": 9728}], "images": [{"bufferView": 5, "mimeType": "image/png"}],
         "nodes": [{"mesh": 0}], "scenes": [{"nodes": [0]}]}
    J["accessors"][0].update(min=[0, 0, 0], max=[1, 1, 0])
    return GLB.read(GLB.from_json(J, binary).to_bytes())


def bump_map(size=64, green_up=True) -> np.ndarray:
    """A round bump's tangent-space normals. Tangent +X = +u = across the columns; bitangent = cross(N, T) = +Y,
    which is up the image (v runs down the rows). So n = (-dh/dcol, -dh/dup, 1) = (-dh/dcol, +dh/drow, 1)."""
    y, x = np.mgrid[0:size, 0:size] + 0.5
    h = 6 * np.exp(-((x - size / 2) ** 2 + (y - size / 2) ** 2) / (size / 5) ** 2)
    dr, dc = np.gradient(h)
    n = np.dstack([-dc, dr if green_up else -dr, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return np.clip(np.round((n + 1) * 127.5), 0, 255).astype(np.uint8)


def test_green_on_a_known_bump():
    assert green_convention(quad(bump_map(green_up=True)))["verdict"] == "OpenGL"
    assert green_convention(quad(bump_map(green_up=False)))["verdict"] == "DirectX"


def test_green_on_a_flat_map_cannot_tell():
    flat = np.zeros((64, 64, 3), np.uint8) + np.uint8([128, 128, 255])
    assert green_convention(quad(flat))["verdict"] == "cannot tell"
