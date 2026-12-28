"""The skin round the leg tops over muscle (muscle.py), on the made-up four-legged animal: what it does in the walk and
the trot against the skin before it, what it leaves alone, and what is used when the muscle cannot be."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import body as B  # noqa: E402
import muscle as MU  # noqa: E402
import muscle_contact as MC  # noqa: E402
import muscle_geom as G  # noqa: E402
import rigging as RG  # noqa: E402
import skin as SKIN  # noqa: E402
import textured as TX  # noqa: E402
import walk as WK  # noqa: E402
from driver import Worker  # noqa: E402
from model import Model  # noqa: E402
from muscle_fit import blend  # noqa: E402


@pytest.fixture(scope="module")
def skinned(tmp_path_factory):
    """(the answer of skin_auto, the model, its mesh, body and skeleton, the weights before the muscle)."""
    d = tmp_path_factory.mktemp("muscle")
    made = TX.master(d / "made")
    w = Worker(d / "dog" / "edits" / "s", muscle=True)
    w.ok("open", master=str(made / "master.glb"), asset_json=str(made / "asset.json"), stem="dog", kind="animal", height_m=0.7)
    w.ok("rig_auto")
    ans = w.ok("skin_auto")
    w.close()
    m = Model.load(w.session / "model")
    mesh = RG.surface(m)
    b = B.read(mesh, "dog")
    sk = RG._skeleton(m)
    return ans, m, mesh, b, sk, SKIN.weights(mesh, sk, b)[0]


def spots(m, mesh):
    W = np.zeros((len(mesh.V), len(m.bones)))
    W[mesh.corner_of] = m.W
    return W


def faults(mesh, sk, W, clip, look):
    """Over every frame of a clip: the share of the skin round the leg tops stretched over 1.5 times or under 0.67, and the
    skin buried in the body as a share of the skin looked at."""
    Pw, Qw = clip
    X = blend(mesh.V, W, sk.pos, Pw, G.quat_mat(Qw))
    s = G.stretches(mesh.V, mesh.T[look.look], X)
    a = look.area[look.look] / look.area[look.look].sum()
    return (((s[..., 0] > 1.5) | (s[..., 1] < 0.67)) @ a).mean(), (look.buried(look.find(X), len(X)) / look.area[look.look].sum()).mean()


def test_the_leg_tops_fold_and_stretch_less_in_every_gait(skinned):
    """Fails on the skin before it (D59), whose fore legs went into the flank."""
    ans, m, mesh, b, sk, before = skinned
    assert ans["leg_tops"]["used"] == "muscle", ans["leg_tops"]
    W = spots(m, mesh)
    look = MU._job(mesh, b.parts, sk, [], before).look
    for name, clip in zip(("walk", "trot"), WK.poses(m)):
        (s0, b0), (s1, b1) = faults(mesh, sk, before, clip, look), faults(mesh, sk, W, clip, look)
        assert b0 > 0.004, (name, b0, "the old skin fails the limit below")
        assert b1 < 0.001 and s1 < 0.97 * s0, (name, "buried", b0, b1, "stretched", s0, s1)


def test_weights_an_engine_can_carry_and_the_rest_left_alone(skinned):
    _, m, mesh, b, sk, before = skinned
    W = spots(m, mesh)
    assert (W > 0).sum(1).max() <= 4 and np.allclose(W.sum(1), 1) and W.min() >= 0
    keep = np.any([b.parts[k] for k in MU.SOFT if k in b.parts], 0)
    for leg, ch in sk.legs.items():
        keep |= b.parts[leg] & (mesh.V[:, 1] < 0.6 * sk.pos[ch[1]][1])
        other = [j for q, c in sk.legs.items() if q[-2:] != leg[-2:] for j in c]
        far = b.parts[leg]
        assert W[np.ix_(far, other)].max() < 1e-9, f"{leg} follows a leg of the other side"
    assert np.allclose(W[keep], before[keep], atol=1e-6), "head, tail, and the legs below the elbow and stifle"


# the rest needs no gait: the fixed poses alone are a quarter of the work

@pytest.fixture(scope="module")
def case(skinned):
    _, _, mesh, b, sk, before = skinned
    return mesh, b.parts, sk, [], before


def test_when_the_muscle_fails_the_plain_rule_is_used_and_says_why(case, monkeypatch):
    def broken(*a, **k):
        raise np.linalg.LinAlgError("made to fail")
    monkeypatch.setattr(MU.TS, "build", broken)
    s = MU.skin(*case)
    assert s.used == "tied" and "made to fail" in s.why
    now, first = s.report["tied"], s.report["before"]
    assert now["buried"] < 0.3 * first["buried"] and now["turned_over"] < first["turned_over"]
    assert MU.worse(dict(now, buried=first["buried"] + 1), first) and MU.worse(dict(now, stretched=2 * first["stretched"]), first)
    assert (s.weights > 0).sum(1).max() <= 4 and np.allclose(s.weights.sum(1), 1)
    again = MU.skin(*case)
    assert np.array_equal(s.weights, again.weights), "the same input gives the same weights"


@pytest.mark.parametrize("fault", ["inside out", "not a number", "worse"])
def test_no_worse_skin_than_before_is_ever_kept(case, monkeypatch, fault):
    """Every way fails: the weights it was given come back untouched."""
    mesh, parts, sk, clips, base = case
    note = dict(cells=1000, inverted_worst=500 if fault == "inside out" else 0, last_step=0.0)
    goal = np.full((9, *mesh.V.shape), np.nan if fault == "not a number" else 0.0)
    monkeypatch.setattr(MU, "tissue_skin", lambda j: (goal, None, note))
    bad = np.zeros_like(base)
    bad[np.arange(len(bad)), np.arange(len(bad)) % len(sk.names)] = 1        # every spot on some bone or other
    monkeypatch.setattr(MU, "weights_for", lambda *a: bad)
    s = MU.skin(*case)
    assert s.used == "base" and np.array_equal(s.weights, base)
    assert {"inside out": "inside out", "not a number": "did not settle", "worse": "worse"}[fault] in s.why


def test_a_model_too_large_for_the_muscle_keeps_the_skin_it_had(case, monkeypatch):
    monkeypatch.setattr(MU, "MOST", 100)
    s = MU.skin(*case)
    assert s.used == "base" and "at most 100" in s.why


def test_a_leg_hung_from_another_bone_is_left_as_it_was(skinned):
    """No gait can be made for it, so there is no muscle either, and the answer names the bone."""
    _, m, mesh, b, sk, before = skinned
    c = copy.deepcopy(m)
    next(x for x in c.bones if x["name"] == "front_lower_l")["parent"] = "chest"
    ans = RG.skin_auto(c, {})
    assert ans["leg_tops"]["used"] == "heat" and "front_lower_l" in ans["leg_tops"]["why"]


def test_a_body_that_no_longer_reads_says_so(skinned, monkeypatch):
    c = copy.deepcopy(skinned[1])

    def broken(*a):
        raise ValueError("no feet")
    monkeypatch.setattr(RG.B, "read", broken)
    ans = RG.skin_auto(c, {})
    assert ans["leg_tops"]["used"] == "heat" and "rig_auto again" in ans["leg_tops"]["why"] and "no feet" in ans["how"]


def cube(at, size):
    V = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float) * size + at
    q = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return V, np.array([t for a, b, c, d in q for t in ((a, b, c), (a, c, d))])


def test_inside_and_outside_are_told_apart_near_and_far():
    V, T = cube(np.array([5.0, -3.0, 2.0]), 0.1)
    p = np.array([[5.05, -2.95, 2.05], [5.001, -2.95, 2.05], [4.999, -2.95, 2.05], [6.0, -2.95, 2.05]])
    assert np.allclose(G.winding(p, V[T]), [1, 1, 0, 0], atol=0.01)


def test_skin_pushed_into_the_body_is_found_with_its_way_out():
    (V1, T1), (V2, T2) = cube(np.zeros(3), 1.0), cube(np.array([1.2, 0.3, 0.3]), 0.4)
    V, T = np.r_[V1, V2], np.r_[T1, T2 + 8]
    look = MC.Finder(V, T, np.ones(len(T), bool), 1.0)
    X = np.stack([V, V])
    X[1, 8:, 0] -= 0.25                                  # the small cube 5 cm into the large one
    f, t, _, _, _, n, d = look.find(X)
    assert len(f) and (f == 1).all() and (t >= 12).any()
    small = t >= 12
    assert np.allclose(n[small], [1, 0, 0]) and 0 < d[small].max() < 0.055
