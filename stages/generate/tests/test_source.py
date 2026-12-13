"""stages/generate/source.py: the fail-fast source check and grounding. Synthetic meshes always; the trial hens when
PIPELINE_ASSETS has them (docs/generator.md section 2)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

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
