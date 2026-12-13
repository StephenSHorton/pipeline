"""The one metal rule (docs/generator.md section 10): inspect.py and check_master.py say the same sentence from
stages/common/metal.py. Synthetic GLBs only; the hen's master is checked too when it is there."""
from __future__ import annotations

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
REPO = ROOT.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO / "stages" / "common"))
from glb import GLB  # noqa: E402
from metal import metal_from, metal_line, metal_share  # noqa: E402

INSPECT = REPO / "stages" / "judge" / "inspect.py"
PY = [sys.executable, "-B"]


def png(px: np.ndarray) -> bytes:
    b = io.BytesIO()
    Image.fromarray(px).save(b, "PNG")
    return b.getvalue()


def quad_glb(mr: np.ndarray | None, factor: float | None = 1.0) -> bytes:
    """A 1 m quad with a base colour map and (optionally) a metallic-roughness map, nearest samplers."""
    P = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], np.float32)
    N = np.tile(np.float32([0, 0, 1]), (4, 1))
    T = np.tile(np.float32([1, 0, 0, 1]), (4, 1))
    U = np.c_[P[:, 0], 1 - P[:, 1]].astype(np.float32)
    I = np.array([0, 1, 2, 0, 2, 3], np.uint32)
    colour = np.full((16, 16, 3), 180, np.uint8)
    chunks = [P.tobytes(), N.tobytes(), T.tobytes(), U.tobytes(), I.tobytes(), png(colour)] + ([png(mr)] if mr is not None else [])
    binary, views = b"", []
    for c in chunks:
        binary += b"\0" * (-len(binary) % 4)
        views.append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(c)})
        binary += c
    acc = lambda v, n, t, c: {"bufferView": v, "count": n, "type": t, "componentType": c}
    pbr = {"baseColorTexture": {"index": 0}}
    if factor is not None:
        pbr["metallicFactor"] = factor
    images = [{"bufferView": 5, "mimeType": "image/png"}]
    textures = [{"source": 0, "sampler": 0}]
    if mr is not None:
        pbr["metallicRoughnessTexture"] = {"index": 1}
        images.append({"bufferView": 6, "mimeType": "image/png"})
        textures.append({"source": 1, "sampler": 0})
    J = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": 0}], "bufferViews": views,
         "accessors": [acc(0, 4, "VEC3", 5126), acc(1, 4, "VEC3", 5126), acc(2, 4, "VEC4", 5126), acc(3, 4, "VEC2", 5126), acc(4, 6, "SCALAR", 5125)],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TANGENT": 2, "TEXCOORD_0": 3}, "indices": 4, "material": 0}]}],
         "materials": [{"pbrMetallicRoughness": pbr}], "textures": textures,
         "samplers": [{"magFilter": 9728, "minFilter": 9728}], "images": images,
         "nodes": [{"mesh": 0}], "scenes": [{"nodes": [0]}]}
    J["accessors"][0].update(min=[0, 0, 0], max=[1, 1, 0])
    return GLB.from_json(J, binary).to_bytes()


def trellis_like_map(share: float = 0.51, blue: int = 130) -> np.ndarray:
    """TRELLIS.2's output: metallic about 0.51 over much of the map, factor 1.0."""
    px = np.zeros((32, 32, 3), np.uint8)
    px[..., 1] = 200
    flat = px.reshape(-1, 3)
    flat[: int(round(share * len(flat))), 2] = blue
    return px


def inspect_metal(path: Path) -> list[str]:
    p = subprocess.run([*PY, str(INSPECT), str(path), "--max-tris", "10", "--size", "16", "--roughness-map"], capture_output=True, text=True)
    assert "Traceback" not in p.stderr, p.stderr
    return [l for l in p.stdout.splitlines() if l[8:].startswith(("no metal", "metal on", "nothing is metal"))]


def check_rows(path: Path) -> list[dict]:
    p = subprocess.run([*PY, str(ROOT / "check_master.py"), str(path), "--json", "--no-asset", "--max-tris", "10", "--size", "16"],
                       capture_output=True, text=True)
    assert p.stdout, p.stderr
    return json.loads(p.stdout)["rows"]


def test_rule_on_its_own():
    assert metal_from(None, 1.0)["share"] == 1.0 and metal_from(None, 0)["share"] == 0.0
    r = metal_from(np.array([[0, 255], [0, 0]], np.uint8), 1.0)
    assert r["share"] == 0.25 and r["largest"] == 1.0 and r["blue_max"] == 255
    assert metal_from(np.array([[0, 255]], np.uint8), 0)["share"] == 0, "factor 0 switches the map off"
    assert metal_from(np.array([[1]], np.uint8), 1.0)["share"] == 1.0, "zero is the only non-metal value"
    assert metal_line(metal_from(np.zeros((2, 2), np.uint8), 1.0)) == "no metal"
    assert metal_line(metal_from(np.full((2, 2), 160, np.uint8), 1.0)) == "metal on 100.0% of the map (largest 0.627, factor 1.0)"


def test_absent_factor_means_one(tmp_path):
    f = tmp_path / "a.glb"
    f.write_bytes(quad_glb(trellis_like_map(1.0), factor=None))
    assert metal_share(f)["factor"] == 1.0 and metal_share(f)["share"] == 1.0
    assert metal_share(f.read_bytes()) == metal_share(GLB.load(f))


def test_trellis_like_output_warns_in_inspect_and_fails_the_master(tmp_path):
    """The trial's Version 1: inspect said "nothing is metal" while check_master said 100% metal. Now one sentence."""
    f = tmp_path / "master.glb"
    f.write_bytes(quad_glb(trellis_like_map(0.51, 130)))
    want = metal_line(metal_share(f))
    assert want.startswith("metal on 51.0% of the map (largest 0.510")
    lines = inspect_metal(f)
    assert lines == [f"  warn  {want}"], lines
    rows = check_rows(f)
    metal = [r for r in rows if r["id"] == "metal"]
    assert len(metal) == 1 and metal[0]["status"] == "FAIL" and want in metal[0]["text"], metal
    assert sum(want in r["text"] for r in rows) == 2, "said by [metallic_factor] and [metal] only, not again from inspect"
    assert not any(r["id"] == "inspect_metal" or "nothing is metal" in r["text"] for r in rows)


def test_no_metal_agrees_everywhere(tmp_path):
    f = tmp_path / "master.glb"
    f.write_bytes(quad_glb(trellis_like_map(0.0), factor=0))
    assert inspect_metal(f) == ["  ok    no metal"]
    metal = [r for r in check_rows(f) if r["id"] == "metal"]
    assert metal == [{"status": "ok", "id": "metal", "text": "no metal"}]


def test_no_map_counts_the_factor(tmp_path):
    f = tmp_path / "master.glb"
    f.write_bytes(quad_glb(None, factor=1.0))
    assert inspect_metal(f) == ["  warn  metal on 100.0% of the surface (no metallic-roughness map) (largest 1.000, factor 1.0)"]


def test_hen_master_says_no_metal_in_both():
    assets = Path(os.environ.get("PIPELINE_ASSETS") or REPO.parent / "pipeline-assets")
    shipped = Path(os.environ.get("PIPELINE_HEN_EXPORT") or assets / "a3/export/hen") / "master.glb"
    if not shipped.is_file():
        pytest.skip("hen export not found")
    assert metal_line(metal_share(shipped)) == "no metal"
    assert inspect_metal(shipped) == ["  ok    no metal"]
