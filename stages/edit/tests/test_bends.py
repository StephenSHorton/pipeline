"""Where an animal bends, for the reducer's rings (bends.py, docs/decisions.md D68): on the made-up animal of the other tests, no asset
from anyone. The last test runs the real reducer and skips when no built sculta (SCULTA) is given."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

EDIT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(EDIT), str(EDIT / "tests")]
import bends as BD  # noqa: E402
import body as B  # noqa: E402
import mesh as M  # noqa: E402
import quadruped as QD  # noqa: E402


@pytest.fixture(scope="module")
def animal(tmp_path_factory):
    return QD.make(tmp_path_factory.mktemp("bends") / "animal.glb")


def test_every_leg_gets_three_rings_at_its_lower_joint_and_its_own_at_its_top(animal):
    m = BD.load(animal)
    doc = BD.plan(m, "a dog")
    at = {r["name"]: r for r in doc["rings"]}
    for joint, front in (("wrist", True), ("hock", False)):
        for s in "lr":
            low, mid, high = (at[f"{joint}_{s}{t}"]["at"] for t in ("_below", "", "_above"))
            assert low[1] < mid[1] < high[1]
            assert (mid[2] > 0) == front and (mid[0] > 0) == (s == "l")
    assert {"elbow_l", "elbow_r", "stifle_l", "stifle_r"} <= set(at)
    assert "stifle_l_below" in at and "elbow_l_below" not in at
    for r in doc["rings"]:
        p, far = B.loop(m, r["at"], r["normal"])
        assert far <= r["reach"] and np.ptp(p[:, 0]) < 4 * QD.CELL, (r["name"], "goes round one leg, not the trunk or both legs")
    assert doc["hold"][0]["weight"] > 1 and doc["hold"][0]["b"][2] > doc["hold"][0]["a"][2], "the head is held, towards the nose"


@pytest.mark.parametrize("part", ["a leg gone", "a box", "one leg short"])
def test_anything_but_four_matching_legs_is_unsure(part):
    g = QD.blocks()
    if part == "a leg gone":
        g[2:4, 0:10, 29:32] = False
    elif part == "one leg short":
        g[2:4, 0:6, 29:32] = False
    else:
        g[:] = False
        g[2:10, 0:12, 4:30] = True
    with pytest.raises(BD.Unsure):
        BD.plan(M.from_arrays(*QD.surface(g)), "a dog")


def test_no_joints_says_so_and_leaves_no_file(tmp_path):
    g = np.zeros((12, 30, 44), bool)
    g[2:10, 0:12, 4:30] = True
    box, out = QD.write_glb(tmp_path / "box.glb", *QD.surface(g)), tmp_path / "rings.json"
    out.write_text("from an earlier make")
    p = subprocess.run([sys.executable, "-B", str(EDIT / "bends.py"), str(box), "--out", str(out)], capture_output=True, text=True)
    assert p.returncode == 3 and "no rings of edges at the joints" in p.stdout and "stays as it is" in p.stdout
    assert not out.exists()


def test_a_leg_with_a_bit_of_chest_at_its_top_keeps_its_elbow_in_the_leg():
    """A cut's few vertices near a leg's top may be the chest's: the elbow stays over its own leg, as the other one does
    (the farm dog's right elbow once landed on the body's midline, D68)."""
    g = QD.blocks()
    g[5:8, 7:10, 29:32] = True             # a flap of chest hangs against the inside of the left leg (8 to 10)
    m = M.from_arrays(*QD.surface(g))
    b = B.read(m, "a dog")
    l, r = b.legs["front_l"], b.legs["front_r"]
    mid = 0.5 * (l.joints["toe"][0] + r.joints["toe"][0])
    out = [abs(L.joints["knee"][0] - mid) for L in (l, r)]
    assert abs(out[0] - out[1]) < 0.6 * QD.CELL, out
    assert abs(l.joints["knee"][1] - r.joints["knee"][1]) < QD.CELL


@pytest.mark.skipif(not os.environ.get("SCULTA"), reason="no built sculta: set SCULTA")
def test_the_reducer_keeps_the_rings_at_the_same_total(animal, tmp_path):
    rings = tmp_path / "rings.json"
    rings.write_text(json.dumps(BD.plan(BD.load(animal), "a dog"), default=lambda v: v.tolist()))
    n = {}
    for name, more in (("plain", []), ("rings", ["--rings", str(rings)])):
        cut, rep = tmp_path / f"{name}.glb", tmp_path / f"{name}_report.json"
        subprocess.run([os.environ["SCULTA"], "reduce", "--in", str(animal), "--faces", "600", "--out", str(cut), "--report", str(rep), *more], check=True)
        n[name] = json.loads(rep.read_text())["result"]
    assert n["plain"]["triangles"] == n["rings"]["triangles"] and "rings" not in n["plain"]
    made = [r["sides"] for r in n["rings"]["rings"]]
    assert sum(s >= BD.SIDES for s in made) >= 0.75 * len(made), made
    assert n["rings"]["open_edges"] == n["rings"]["crossing_triangles"] == 0
    # they lie where they were asked for: a loop in the wrist's plane runs through the cut's own vertices
    m = BD.load(tmp_path / "rings.glb")
    wrist = json.loads(rings.read_text())["rings"][0]
    near = np.linalg.norm(m.V - wrist["at"], axis=1) < wrist["reach"]
    assert (np.abs((m.V[near] - wrist["at"]) @ np.array(wrist["normal"])) < 1e-3).sum() >= BD.SIDES
