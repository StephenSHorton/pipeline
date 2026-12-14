"""stages/generate/source.py: the fail-fast source check and grounding. Synthetic meshes always; the trial hens when
PIPELINE_ASSETS has them (docs/generator.md section 2)."""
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

import meshes
import source

SRC = Path(__file__).resolve().parents[1] / "source.py"
ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or Path(__file__).resolve().parents[4] / "pipeline-assets")
TRIALS = ASSETS / "gen" / "trellis-cpp-pwilkin-" / "out"


def check(tmp_path, glb_bytes_or_path, *flags, name="m"):
    if isinstance(glb_bytes_or_path, (bytes, bytearray)):
        f = tmp_path / f"{name}.glb"
        f.write_bytes(glb_bytes_or_path)
    else:
        f = glb_bytes_or_path
    out, rep = tmp_path / f"{name}_out", tmp_path / f"{name}.json"
    p = subprocess.run([sys.executable, "-B", str(SRC), "--shape", str(f), "--paint", str(f), "--out", str(out), "--report", str(rep), *flags],
                       capture_output=True, text=True)
    assert "Traceback" not in p.stderr, p.stderr
    return p, json.loads(rep.read_text()), out


def status(rep, word):
    return next(r["status"] for r in rep["rows"] if word in r["text"])


def test_card_fails_flat(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.card()), "--generated")
    assert p.returncode == 1 and status(rep, "flat card") == "FAIL" and rep["box_ratio"] < 0.01


def test_inner_plane_fails_sheet(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.join(meshes.box((0.4, 0.5, 0.6)), meshes.plane())), "--generated")
    assert p.returncode == 1 and status(rep, "a sheet inside") == "FAIL" and rep["slab"]["share"] > 0.03
    assert status(rep, "not flat") == "ok"


@pytest.mark.parametrize("mesh", ["box", "sphere", "crate"])
def test_solids_pass(tmp_path, mesh):
    V, F = {"box": meshes.box((0.4, 0.5, 0.6)), "sphere": meshes.sphere(), "crate": meshes.crate()}[mesh]
    p, rep, out = check(tmp_path, meshes.glb(V, F), "--generated")
    assert p.returncode == 0, p.stdout
    assert status(rep, "not flat") == "ok" and status(rep, "no sheet inside") == "ok"
    assert "note  [source] facing not checked: longest axis" in p.stdout
    assert not out.exists(), "without --ground nothing is written"


def test_dropped_model_warns_instead(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.card()))
    assert p.returncode == 0 and status(rep, "flat card") == "warn"
    assert "  warn  [source] flat card" in p.stdout


def test_faces_over_the_limit_always_fail(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.sphere()), "--max-faces", "100")
    assert p.returncode == 1 and "reduce it to 100 faces first" in p.stdout


def test_null_turns_the_checks_off(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.card()), "--generated", "--flat-ratio", "null", "--sheet-share", "null")
    assert p.returncode == 0 and "flat not checked" in p.stdout and "sheet not checked" in p.stdout


def test_ground_moves_the_vertices(tmp_path):
    V, F = meshes.box((0.4, 0.5, 0.6))
    V[:, 1] -= 0.4
    p, rep, out = check(tmp_path, meshes.glb(V, F), "--generated", "--ground")
    assert p.returncode == 0 and "stood on the ground (moved up 0.650)" in p.stdout
    for f in ("shape.glb", "paint.glb"):
        g = source.GLB.load(out / f)
        P = g.accessor(0)
        assert abs(P[:, 1].min()) < 1e-6 and g.J["accessors"][0]["min"][1] == pytest.approx(0, abs=1e-6)
        assert np.allclose(P[:, [0, 2]], V[:, [0, 2]]) and "translation" not in g.J["nodes"][0]


def test_ground_under_a_node_transform(tmp_path):
    """The offset is world-space: a scaled node gets its vertices moved by the local equivalent."""
    V, F = meshes.box()
    g = source.GLB.read(meshes.glb(V, F))
    J = g.J
    J["nodes"][0]["scale"] = [2, 2, 2]
    f = tmp_path / "s.glb"
    f.write_bytes(source.GLB.from_json(J, g.bin).to_bytes())
    p, rep, out = check(tmp_path, f, "--ground")
    assert p.returncode == 0
    m = source.measure(source.GLB.load(out / "shape.glb"))
    assert abs(m["min"][1]) < 1e-5


# facing (docs/generator.md section 7.6) -------------------------------------------------------------------------------------
# the block animal's flat back is a large flat face inside the model's height, which the sheet check takes for a sheet
GEN = ("--generated", "--sheet-share", "null")
TURNED = {0: lambda V: V, 90: lambda V: np.c_[V[:, 2], V[:, 1], -V[:, 0]], 180: lambda V: np.c_[-V[:, 0], V[:, 1], -V[:, 2]],
          270: lambda V: np.c_[-V[:, 2], V[:, 1], V[:, 0]]}  # written out: +Z goes to +X, -Z, -X


def views(tmp_path, ids=("front", "left", "back", "right"), draw=meshes.animal_view) -> Path:
    d = tmp_path / "generate" / "in"
    d.mkdir(parents=True, exist_ok=True)
    for v in ids:
        (d / f"{v}.png").write_bytes(meshes.png(draw(v)))
    az = {"front": 0, "left": 90, "back": 180, "right": 270}
    rec = tmp_path / "generate" / "generate.json"
    rec.write_text(json.dumps({"views": [{"id": v, "file": f"in/{v}.png", "azimuth": az[v]} for v in ids]}))
    return rec


@pytest.mark.parametrize("built", [0, 90, 180, 270])
def test_a_sideways_mesh_is_turned_to_the_drawn_front(tmp_path, built):
    V, F = meshes.long_animal()
    p, rep, out = check(tmp_path, meshes.glb(TURNED[built](V), F), *GEN, "--views", str(views(tmp_path)))
    assert p.returncode == 0, p.stdout
    assert status(rep, "faces +z") == "ok" and rep["facing"]["turned"] == (360 - built) % 360, rep["facing"]
    for f in ("shape.glb", "paint.glb"):
        g = source.GLB.load(out / f)
        assert np.allclose(g.accessor(0), V, atol=1e-6), "the vertices are the +Z animal's again"
        assert g.J["accessors"][0]["max"] == pytest.approx(V.max(0).tolist(), abs=1e-6)
        assert "rotation" not in g.J["nodes"][0] and "matrix" not in g.J["nodes"][0]


def test_the_declared_front_is_where_it_ends_up(tmp_path):
    V, F = meshes.long_animal()
    p, rep, out = check(tmp_path, meshes.glb(TURNED[90](V), F), *GEN, "--ground", "--views", str(views(tmp_path)), "--front=-z")
    assert p.returncode == 0 and status(rep, "faces -z") == "ok" and rep["facing"]["turned"] == 90
    assert np.allclose(source.GLB.load(out / "shape.glb").accessor(0), TURNED[180](V), atol=1e-6)


def test_one_side_view_is_enough(tmp_path):
    V, F = meshes.long_animal()
    _, rep, _ = check(tmp_path, meshes.glb(TURNED[270](V), F), *GEN, "--views", str(views(tmp_path, ("front", "right"))))
    assert rep["facing"]["turned"] == 90


@pytest.mark.parametrize("ids, says", [(("front", "back"), "a drawn side view"), (("front",), "one picture")])
def test_unclear_without_a_side_view_warns(tmp_path, ids, says):
    V, F = meshes.long_animal()
    p, rep, out = check(tmp_path, meshes.glb(TURNED[90](V), F), *GEN, "--views", str(views(tmp_path, ids)))
    assert p.returncode == 0 and status(rep, "facing unclear") == "warn" and says in p.stdout and rep["facing"]["turned"] == 0
    assert np.allclose(source.GLB.load(out / "shape.glb").accessor(0), TURNED[90](V)), "left as built, still written for the next steps"


def test_a_subject_alike_all_round_warns(tmp_path):
    square = np.zeros((96, 96, 4), np.uint8)
    square[20:76, 20:76] = 255
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.box((0.5, 0.5, 0.5))), *GEN, "--views", str(views(tmp_path, draw=lambda v: square)))
    assert p.returncode == 0 and status(rep, "facing unclear") == "warn" and "alike from the front and the side" in p.stdout


def test_two_ends_alike_warns(tmp_path):
    def draw(v):
        px = np.zeros((128, 128, 4), np.uint8)
        px[40:90, (50 if v in ("front", "back") else 10):(78 if v in ("front", "back") else 118)] = 255
        return px
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.box((0.28, 0.5, 1.08))), *GEN, "--views", str(views(tmp_path, draw=draw)))
    assert status(rep, "facing unclear") == "warn" and "two ends look alike" in p.stdout and rep["facing"]["turned"] == 0


def test_a_turn_takes_the_normals_and_tangents_along():
    """Under a scaled, turned and moved node: the world-space result is a plain turn, normals and tangents unit length."""
    V, F = meshes.long_animal()
    g = source.GLB.read(meshes.glb(V, F))
    J, n = g.J, len(V)
    rng = np.random.default_rng(3)
    N = rng.normal(size=(n, 3))
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    T = np.c_[np.roll(N, 1, 1), np.where(np.arange(n) % 2, 1.0, -1.0)]
    binary = g.bin
    for name, A, kind in (("NORMAL", N, "VEC3"), ("TANGENT", T, "VEC4")):
        J["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": A.size * 4})
        J["accessors"].append({"bufferView": len(J["bufferViews"]) - 1, "count": n, "type": kind, "componentType": 5126})
        J["meshes"][0]["primitives"][0]["attributes"][name] = len(J["accessors"]) - 1
        binary += A.astype("<f4").tobytes()
    s = float(np.sqrt(0.5))
    J["nodes"][0].update(scale=[2, 1, 0.5], rotation=[0, s, 0, s], translation=[1, 2, 3])
    g = source.GLB.from_json(J, binary)
    h = source.GLB.read(source.moved(g, 0.25, 90))
    assert h.J["nodes"] == g.J["nodes"]
    at = h.J["meshes"][0]["primitives"][0]["attributes"]
    W = source.world_matrices(J)[0]
    L, R = W[:3, :3], source.facing.yaw(90)
    world = lambda x: x.accessor(0).astype(float) @ L.T + W[:3, 3]
    assert np.allclose(world(h), world(g) @ R.T + [0, 0.25, 0], atol=1e-5)
    unit = lambda v: v / np.linalg.norm(v, axis=1, keepdims=True)
    nrm = lambda x: unit(x.accessor(at["NORMAL"]).astype(float) @ np.linalg.inv(L))
    tan = lambda x: unit(x.accessor(at["TANGENT"])[:, :3].astype(float) @ L.T)
    assert np.allclose(nrm(h), nrm(g) @ R.T, atol=1e-5) and np.allclose(tan(h), tan(g) @ R.T, atol=1e-5)
    assert np.allclose(np.linalg.norm(h.accessor(at["NORMAL"]), axis=1), 1, atol=1e-5)
    assert np.array_equal(h.accessor(at["TANGENT"])[:, 3], T[:, 3].astype("f4")), "the mirror flag stays"


def proof(n):
    """Version n of the proof's generated hen (docs/generator.md section 12)."""
    f = next((ASSETS / "app" / "farm-gen").glob(f"*/takes/{n}/generate/generate.json"), None)
    if f is None:
        pytest.skip("the proof's generated hens are not here (set PIPELINE_ASSETS)")
    return f


@pytest.mark.parametrize("n, turned", [(1, 0), (3, 270)])
def test_the_proof_hens_face_front(tmp_path, n, turned):
    """Version 1 came out right, Version 3 sideways with its head at +X. Either way the comb ends up at +Z."""
    rec = proof(n)
    p, rep, out = check(tmp_path, rec.parent / "source.glb", "--generated", "--ground", "--views", str(rec))
    assert p.returncode == 0, p.stdout
    assert rep["facing"]["turned"] == turned, rep["facing"]
    g = source.GLB.load(out / "paint.glb")
    at = g.J["meshes"][0]["primitives"][0]["attributes"]
    P, UV = g.accessor(at["POSITION"]), g.accessor(at["TEXCOORD_0"])
    tex = np.asarray(Image.open(io.BytesIO(g.view_bytes(g.J["images"][0]["bufferView"]))).convert("RGB")).astype(int)
    c = tex[(UV[:, 1] * tex.shape[0]).astype(int).clip(0, tex.shape[0] - 1), (UV[:, 0] * tex.shape[1]).astype(int).clip(0, tex.shape[1] - 1)]
    red = (c[:, 0] > 120) & (c[:, 1] < 60) & (c[:, 2] < 80)  # the comb and the wattles, whatever the outline says
    size = P.max(0) - P.min(0)
    assert red.sum() > 500 and size[2] > 1.5 * size[0] and np.median(P[red][:, 2]) > 0.25 * size[2]


# the trial hens (docs/generator.md section 2) -------------------------------------------------------------------------------
def trial(name):
    f = TRIALS / f"{name}.glb"
    if not f.is_file():
        pytest.skip(f"{f} not found (set PIPELINE_ASSETS)")
    return f


def test_trial_flat_card_fails(tmp_path):
    p, rep, _ = check(tmp_path, trial("hen_s42"), "--generated", "--max-faces", "400000")
    assert p.returncode == 1 and status(rep, "flat card") == "FAIL" and rep["box_ratio"] == pytest.approx(0.004, abs=0.001)


def test_trial_good_hen_passes_and_stands_up(tmp_path):
    p, rep, out = check(tmp_path, trial("hen_hard_s42_190k"), "--generated", "--ground")
    assert p.returncode == 0, p.stdout
    assert rep["faces"] == 183510 and rep["box_ratio"] == pytest.approx(0.49, abs=0.01) and rep["slab"]["share"] < 0.01
    assert rep["grounded"]["moved_up"] == pytest.approx(0.408, abs=0.001) and rep["longest_axis"] == "Z"


def test_trial_random_seed_is_measured(tmp_path):
    """The unconfirmed sheet sample: measured and reported, not required to fail."""
    p, rep, _ = check(tmp_path, trial("hen"), "--generated", "--max-faces", "400000")
    print(f"random-seed trial: box ratio {rep['box_ratio']:.3f}, slab share {rep['slab']['share']:.4f} -> {[r['status'] for r in rep['rows']]}")
    assert rep["slab"]["share"] == pytest.approx(0.061, abs=0.005)


def test_trial_dropped_card_only_warns(tmp_path):
    p, rep, _ = check(tmp_path, trial("hen_s42"), "--max-faces", "400000")
    assert p.returncode == 0 and status(rep, "flat card") == "warn"
