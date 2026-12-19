"""rig.py (docs/decisions.md D52): a rig turned and scaled for an engine still moves exactly as its master, at rest and at
every key of every clip. On a made-up box with two joints and two clips (a translation channel, CUBICSPLINE and STEP
keys), and on the dog an edit rigged when it is in pipeline-assets."""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import make_rig  # noqa: E402
import rig  # noqa: E402
from glb import GLB  # noqa: E402

ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or HERE.parents[3].parent / "pipeline-assets")
DOG = ASSETS / "gen/rigged-1218/dog-edit/master.glb"


def turn(deg: int) -> np.ndarray:
    c, s = round(math.cos(math.radians(deg))), round(math.sin(math.radians(deg)))
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def written(g: GLB, R, k, root_at_origin=False) -> tuple[GLB, dict]:
    baked, how = rig.bake(rig.read(g), R, k, root_at_origin)
    prim = g.J["meshes"][0]["primitives"][0]
    a = prim["attributes"]
    T = g.accessor(a["TANGENT"]).astype(float)
    mesh = {"POSITION": g.accessor(a["POSITION"]).astype(float) @ np.asarray(R).T * k,
            "NORMAL": g.accessor(a["NORMAL"]).astype(float) @ np.asarray(R).T,
            "TANGENT": np.c_[T[:, :3] @ np.asarray(R).T, T[:, 3]], "TEXCOORD_0": g.accessor(a["TEXCOORD_0"]),
            "indices": g.accessor(prim["indices"]).ravel()}
    b = rig.Builder()
    doc = rig.skinned_doc(b, baked, mesh, "thing", "test")
    doc["materials"] = [{"name": "m"}]
    return GLB.read(b.glb(doc)), how


@pytest.fixture(scope="module")
def box():
    return make_rig.rigged_master(make_rig.box_master())


def failed(rows):
    return [r for r in rows if r["status"] == "FAIL"]


def test_the_made_up_rig_is_a_good_rig(box):
    assert failed(rig.check(box)) == []
    r = rig.read(box)
    assert [c.name for c in r.clips] == ["Wag", "Hop"]
    assert {ch.interpolation for c in r.clips for ch in c.channels} == {"LINEAR", "CUBICSPLINE", "STEP"}
    P = box.accessor(box.J["meshes"][0]["primitives"][0]["attributes"]["POSITION"]).astype(float)
    # the clips really move the box, or the comparisons below would prove nothing
    assert all(np.abs(rig.skinned(r, P, c, 0.5) - P).max() > 0.01 for c in r.clips)


@pytest.mark.parametrize("deg", [0, 90, 180, 270])
@pytest.mark.parametrize("k", [1.0, 2.5, 1 / 0.28])
def test_turned_and_scaled_it_moves_as_the_master(box, deg, k):
    out, _ = written(box, turn(deg), k)
    ok, worst, n = rig.pose_match(box, out, turn(deg), k)
    assert ok and n == 7, worst
    assert failed(rig.check(out)) == []


def test_frozen_joints_and_times_are_kept(box):
    out, _ = written(box, turn(90), 3.0)
    a, b = rig.read(box), rig.read(out)
    for ca, cb in zip(a.clips, b.clips):
        assert ca.extras == cb.extras
        for x, y in zip(ca.channels, cb.channels):
            assert np.array_equal(x.times.astype("<f4"), y.times) and x.interpolation == y.interpolation
    # a translation-only rest pose stays translation-only: no rotation appears on any joint
    assert all("rotation" not in b.nodes[j] for j in b.joints)


def test_a_scale_key_swaps_axes_on_a_quarter_turn(box):
    out, _ = written(box, turn(90), 1.0)
    hop = next(c for c in rig.read(out).clips if c.name == "Hop")
    sc = next(ch for ch in hop.channels if ch.path == "scale")
    assert np.allclose(sc.values[1], [0.8, 1, 1.2])


def test_root_to_the_origin_when_it_moves_nothing(box):
    g = make_rig.unweighted_root(box)
    out, how = written(g, turn(180), 2.0, root_at_origin=True)
    assert "moved_by" in how["root"] and not how["root"].get("added")
    assert failed(rig.check(out, root_at_origin=True)) == []
    assert rig.pose_match(g, out, turn(180), 2.0)[0]
    assert len(rig.read(out).joints) == 2


def test_a_root_that_moves_vertices_gets_a_new_root_above_it(box):
    out, how = written(box, turn(270), 2.0, root_at_origin=True)
    assert how["root"]["added"] and how["root"]["joint"] == "Root"
    r = rig.read(out)
    assert len(r.joints) == 3 and r.nodes[r.root()]["name"] == "Root"
    assert failed(rig.check(out, root_at_origin=True)) == []
    assert rig.pose_match(box, out, turn(270), 2.0)[0]


def test_the_checks_catch_broken_rigs(box):
    J = box.J
    bad = dict(J, animations=[dict(J["animations"][0], channels=[{"sampler": 0, "target": {"node": 99, "path": "rotation"}}])])
    assert {r["check"] for r in failed(rig.check(GLB.from_json(bad, box.bin)))} == {"clips"}
    # the root at the origin is checked when asked: the made-up root is off it and moves vertices
    assert {r["check"] for r in failed(rig.check(box, root_at_origin=True))} == {"root"}
    out, _ = written(box, turn(0), 1.0)
    assert not rig.pose_match(box, out, turn(90), 1.0)[0]  # the wrong turn is caught


@pytest.mark.skipif(not DOG.is_file(), reason=f"the rigged dog is not at {DOG}")
def test_the_dog_and_its_bark():
    g = GLB.load(DOG)
    assert failed(rig.check(g)) == []
    for root in (False, True):
        out, how = written(g, turn(180), 1 / 0.28, root_at_origin=root)
        ok, worst, n = rig.pose_match(g, out, turn(180), 1 / 0.28)
        assert ok and n == 50, worst  # rest and the Bark's 49 keys
        assert failed(rig.check(out, root_at_origin=root)) == []


def test_a_root_a_clip_turns_gets_a_new_root_above_it(box):
    """An edit may key any bone, the root too: a root that moves nothing but is turned by a clip cannot be put at the
    origin (its turn would move about the wrong point), so it keeps its place and a new root goes above it."""
    g = make_rig.turned_root(make_rig.unweighted_root(box))
    out, how = written(g, turn(90), 2.0, root_at_origin=True)
    assert how["root"]["added"] and "Wag" in how["root"]["how"]
    assert failed(rig.check(out, root_at_origin=True)) == []
    assert rig.pose_match(g, out, turn(90), 2.0)[0]
