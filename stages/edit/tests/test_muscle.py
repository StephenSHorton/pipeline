"""The skin round the leg tops over muscle (muscle.py), on the made-up four-legged animal: what it does in the walk and
the trot against the skin before it, what it leaves alone, and what is used when the muscle cannot be."""
from __future__ import annotations

import copy
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import body as B  # noqa: E402
import mesh as MESH  # noqa: E402
import moves as MV  # noqa: E402
import muscle as MU  # noqa: E402
import muscle_contact as MC  # noqa: E402
import muscle_geom as G  # noqa: E402
import muscle_poses as PO  # noqa: E402
import rigging as RG  # noqa: E402
import skin as SKIN  # noqa: E402
import textured as TX  # noqa: E402
import walk as WK  # noqa: E402
from driver import Worker  # noqa: E402
from model import Model  # noqa: E402
from muscle_fit import Fit, blend, choose  # noqa: E402
from muscle_mend import BAD, BENT, EDGE, ROOM, WALL, Mend  # noqa: E402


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
    top = ans["leg_tops"]
    assert top["used"] == "muscle", top
    assert "moves" not in top and "2500" in top["without_moves"], "this one is too large for the bigger moves, and is told so"
    W = spots(m, mesh)
    look = MU._job(mesh, b.parts, sk, [], before).look
    for name, clip in zip(("walk", "trot"), WK.poses(m)):
        (s0, b0), (s1, b1) = faults(mesh, sk, before, clip, look), faults(mesh, sk, W, clip, look)
        assert b0 > 0.004, (name, b0, "the old skin fails the limit below")
        assert b1 < 0.001 and s1 < 0.97 * s0, (name, "buried", b0, b1, "stretched", s0, s1)


def test_the_skin_of_the_upper_fore_leg_goes_with_the_leg(skinned):
    """Fails on the skin of D60, which let the leg turn inside it: over the elbow it went 0.73 to 0.79 as far from the bone as
    the first skin does (now 0.43 to 0.53), and at the top of the forearm, the forearm's own at first, 2.3 to 2.7 times
    (now 1.5 to 1.75)."""
    ans, m, mesh, b, sk, before = skinned
    V, W = mesh.V, spots(m, mesh)
    for leg in ("front_l", "front_r"):
        up, low, foot = sk.legs[leg][:3]
        r, k, w = sk.pos[up], sk.pos[low], sk.pos[foot]
        u, t = (V - k) @ (r - k) / ((r - k) @ (r - k)), (V - k) @ (w - k) / ((w - k) @ (w - k))
        on = np.abs(V[:, 2] - k[2] - u * (r[2] - k[2])) < 0.35 * np.linalg.norm(r - k)
        side = 1 if leg.endswith("_l") else -1
        above = on & (side * (V[:, 0] - k[0]) > 0) & (u > 0.05) & (u < 0.4)
        below = b.parts[leg] & (t > 0.1) & (t < 0.5)
        assert above.sum() > 5 and below.sum() > 5
        for name, (Pw, Qw) in zip(("walk", "trot"), WK.poses(m)):
            R = G.quat_mat(Qw)

            def slip(W, z, j):
                bone = np.einsum("fab,vb->fva", R[:, j], V[z] - sk.pos[j]) + Pw[:, None, j]
                return np.linalg.norm(blend(V, W, sk.pos, Pw, R)[:, z] - bone, axis=2).mean() / np.ptp(V[:, 2])
            assert slip(W, above, up) < 0.65 * slip(before, above, up), (leg, name, slip(W, above, up), slip(before, above, up))
            assert slip(W, below, low) < 2.0 * slip(before, below, low), (leg, name, slip(W, below, low), slip(before, below, low))


def test_the_breast_gives_way_but_does_not_nod_with_the_head(skinned, monkeypatch):
    """The made-up animal's neck sits high, so its breast is given weights that follow the neck and head, as a real one's do."""
    _, m, mesh, b, sk, before = skinned
    V, first = mesh.V, before.copy()
    r = sk.pos[sk.legs["front_l"][0]]
    legs = np.any([b.parts[leg] for leg in sk.legs], 0)
    breast = ~legs & (V[:, 2] > r[2] + 0.02) & (V[:, 1] < r[1] - 0.01) & (V[:, 1] > sk.pos[sk.legs["front_l"][1]][1])
    breast &= ~np.any([b.parts[k] for k in MU.SOFT if k in b.parts], 0)
    assert breast.sum() > 5
    first[breast] = 0
    first[np.ix_(breast, [sk.ix("neck_1"), sk.ix("head")])] = 0.6, 0.4
    j = MU._job(mesh, b.parts, sk, [], first)
    assert j.free[breast].all(), "skin the neck led is fitted too"
    assert j.allow[breast][:, sk.ix("neck_1")].all() and not j.allow[breast][:, sk.ix("head")].any()
    assert (j.calm + j.arm)[breast].min() > 0.9, "and held back"
    hind = np.any([b.parts[leg] for leg in sk.legs if leg.startswith("back")], 0)
    assert (j.arm > 0.9).any() and not (j.arm + j.beside + j.calm)[hind].any(), "nothing of this reaches a hind leg"
    neck = [i for i, n in enumerate(sk.names) if n.startswith("neck") or n in ("head", "jaw")]
    fore = b.parts["front_l"] | b.parts["front_r"]
    assert not (j.allow & (first < 0.02))[np.ix_(fore, neck)].any(), "a leg that did not follow the neck does not begin to"

    class Asked(Exception):
        pass

    def fit(*a):
        raise Asked(a[-1])
    monkeypatch.setattr(MU, "Fit", fit)
    with pytest.raises(Asked) as e:
        MU.weights_for(j, None, None, None)
    keep = e.value.args[0]
    assert keep[j.calm > 0.9].min() > 100 and np.allclose(keep[j.calm == 0], 1)


def test_a_ring_of_any_width_leaves_the_hind_legs_as_they_were(case, monkeypatch):
    mesh, parts, sk, _, base = case
    monkeypatch.setattr(MU, "WIDE", 0.0)
    a = MU._job(*case[:4], base)
    monkeypatch.setattr(MU, "WIDE", 50.0)
    j = MU._job(*case[:4], base)
    hind = np.any([parts[leg] for leg in sk.legs if leg.startswith("back")], 0)
    hind |= base[:, [i for leg, ch in sk.legs.items() if leg.startswith("back") for i in ch]].sum(1) > 0.02
    assert j.free.sum() > a.free.sum() and np.array_equal(j.free[hind], a.free[hind]) and np.array_equal(j.allow[hind], a.allow[hind])


def test_the_trunk_round_a_fore_leg_is_let_go(case, monkeypatch):
    """Its skin is held to the muscle only a little of what it would be, the leg's own as much; and its core begins deeper."""
    mesh, parts, sk, _, base = case
    j = MU._job(*case[:4], base)
    at = np.arange(len(mesh.V))
    note = {}
    with monkeypatch.context() as mp:
        mp.setattr(MU.TS, "build", lambda *a: SimpleNamespace(spots=at, bound=np.ones(len(at), bool)))
        mp.setattr(MU.TS, "solve", lambda *a: (j.plain, note))
        on = MU.tissue_skin(j)[1].max(0)
        mp.setattr(MU, "LAX", 1.0)
        full = MU.tissue_skin(j)[1].max(0)
    k = (j.beside > 0.9) & (full > 0) & ~j.shank
    assert k.sum() > 5 and (on[k] < 0.3 * full[k]).all() and np.allclose(on[j.beside == 0], full[j.beside == 0])

    def core():
        t = MU.TS.build(mesh.V, mesh.T, sk, j.left, base, mesh.height)
        trunk = [sk.ix(n) for n in ("hips", "spine_1", "spine_2", "chest")]
        return t.X, t.hold * t.share[:, trunk].sum(1)
    X, held = core()
    monkeypatch.setattr(MU.TS, "SLACK", 0.0)
    before = core()[1]
    pos = (sk.pos - mesh.V.mean(0)) / mesh.height
    up = [sk.legs[leg][:2] for leg in ("front_l", "front_r")]
    far = np.min([G.seg_dist(X, pos[r], pos[k]) / np.linalg.norm(pos[r] - pos[k]) for r, k in up], 0)
    assert held[far < 1].sum() < 0.7 * before[far < 1].sum() and np.allclose(held[far > 1.7], before[far > 1.7])


def test_a_spot_slides_or_goes_along_and_keeps_its_weights_as_it_is_told():
    """A flat sheet, one bone still and one going along it."""
    n = 8
    V = np.array([[x, 0.0, z] for x in range(n) for z in range(n)], float)
    q = np.array([x * n + z for x in range(n - 1) for z in range(n - 1)])
    T = np.r_[np.c_[q, q + 1, q + n], np.c_[q + 1, q + n + 1, q + n]]
    m = MESH.from_arrays(V, T)
    L, area = m.laplacian()
    first, free = np.tile([1.0, 0.0], (len(V), 1)), np.ones(len(V), bool)
    Pw, R = np.array([[[0, 0, 0], [0.5, 0, 0]]], float), np.tile(np.eye(3), (1, 2, 1, 1))
    left = V[:, 0] < n / 2

    def moved(slide, keep):
        f = Fit(V, T, L, area, np.zeros((2, 3)), Pw, R, first, free, np.ones((len(V), 2), bool), np.ones(1), keep)
        f.sweep((V + [0.5, 0, 0])[None], np.tile([0.0, 1, 0], (1, len(V), 1)), np.full((1, len(V)), 50.0), slide, 2e-3, 20)
        w = f.weights()[:, 1]
        return w[left].mean(), w[~left].mean()
    a, b = moved(np.where(left, 1.0, 0.0), 1.0)
    assert a > 0.9 and b < 0.8 * a, ("held along the sheet, and free to slide on it", a, b)
    a, b = moved(1.0, np.where(left, 1.0, 1e6))
    assert a > 0.8 and b < 0.1, ("let go, and kept", a, b)
    assert min(moved(1.0, 1.0)) > 0.95


def test_one_edge_does_not_take_the_whole_difference():
    """A long strip, its ends each on a bone, one going away from the other: every edge between gives a little."""
    n = 10
    V = np.array([[x, 0.0, z] for x in range(n) for z in range(3)], float)
    q = np.array([x * 3 + z for x in range(n - 1) for z in range(2)])
    T = np.r_[np.c_[q, q + 1, q + 3], np.c_[q + 1, q + 4, q + 3]]
    L, area = MESH.from_arrays(V, T).laplacian()
    first = np.where(V[:, :1] < n / 2, [1.0, 0.0], [0.0, 1.0])
    free = (V[:, 0] > 0) & (V[:, 0] < n - 1)
    Pw, R = np.array([[[0, 0, 0], [2.5, 0, 0]]], float), np.tile(np.eye(3), (1, 2, 1, 1))

    def longest(limit):
        f = Fit(V, T, L, area, np.zeros((2, 3)), Pw, R, first, free, np.ones((len(V), 2), bool), np.ones(1))
        f.limit = limit
        on = np.where((V[:, 0] < n / 2 - 1) | (V[:, 0] > n / 2), 1.0, 0.0)[None]
        f.sweep(blend(V, first, np.zeros((2, 3)), Pw, R), np.tile([0.0, 1, 0], (1, len(V), 1)), on, 1.0, 1e-4, 30)
        return np.linalg.norm(f.X[0, f.I] - f.X[0, f.J], axis=1).max()
    assert longest(8.0) < 0.8 * longest(0.0)


def sliver():
    """A flat sheet with one thin triangle in it, whose point is given to a bone that goes a little way across its long side:
    its three edges hardly change, and it is as good as flat. (the arguments of Mend, the thin triangle)"""
    V = np.array([[x, 0.0, z] for x in range(5) for z in range(5)], float)
    q = np.array([x * 5 + z for x in range(4) for z in range(4)])
    T = np.r_[np.c_[q, q + 1, q + 5], np.c_[q + 1, q + 6, q + 5]]
    thin = int(np.where((T == [7, 12, 11]).all(1))[0][0])
    V[12] = (V[7] + V[11]) / 2 + 0.12 * np.array([1, 0, 1]) / np.sqrt(2)           # beside the middle of the long side
    Pw, R = np.zeros((2, 2, 3)), np.tile(np.eye(3), (2, 2, 1, 1))
    Pw[1, 1] = -0.115 * np.array([1, 0, 1]) / np.sqrt(2)
    W = np.tile([1.0, 0.0], (len(V), 1))
    W[12] = 0, 1
    free = (V[:, [0, 2]] > 0.5).all(1) & (V[:, [0, 2]] < 3.5).all(1)
    look = MC.Finder(V, T, np.ones(len(T), bool), 4.0)
    return (V, T, 4.0, np.zeros((2, 3)), Pw, R, W, free, np.ones(W.shape, bool), [slice(0, 1), slice(1, 2)], look), thin


def test_a_thin_triangle_whose_edges_hardly_change_is_seen_and_mended():
    a, thin = sliver()
    V, T, _, pos, Pw, R, W, free, *_ = a
    X = blend(V, W, pos, Pw, R)
    E = T[thin][[[0, 1], [1, 2], [2, 0]]]
    long = np.linalg.norm(X[1][E[:, 0]] - X[1][E[:, 1]], axis=1) / np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1)
    assert G.stretches(V, T, X)[1, thin, 1] < 0.1 and (abs(long - 1) < 0.05).all(), "what the limit on edges cannot see"
    m = Mend(*a)
    assert m.bad()[0] == thin
    note = m.run()
    s = G.stretches(V, T, blend(V, m.W, pos, Pw, R))
    assert note["bad_triangles"] >= 1 and note["still_bad"] == 0 and s[..., 1].min() > BAD[0] and s[..., 0].max() < BAD[1], (note, s[1])
    assert np.array_equal(m.W[~free], W[~free]) and np.allclose(m.W.sum(1), 1) and m.W.min() >= 0


def test_a_mend_ruins_nothing_beside_it_and_buries_no_skin(monkeypatch):
    a, thin = sliver()
    m = Mend(*a)
    monkeypatch.setattr(m, "buried", lambda t, n=iter(range(9)): np.outer([0.0, float(next(n))], np.ones(len(t))))
    note = m.run()
    assert note["taken_back"] >= 1 and np.array_equal(m.W, a[6]), "more skin in the body: every mend is taken back"
    # one place looked at more in a clip is no reason (a hock that brushes a tail): what all the mends bury there together is
    for share, kept in ((0.9, True), (1.1, False)):
        m = Mend(*a)
        monkeypatch.setattr(m, "buried", lambda t, n=iter([0.0] + [1.0] * 9): np.outer([next(n) * share * ROOM[0] * a[2] ** 2 / len(t), 0.0], np.ones(len(t))))
        m.under = m.buried(np.arange(len(m.T)))
        m.first_under = m.under.sum(1)
        assert m.mend(thin) is kept, share
    # weights at random: whatever is mended, no triangle ends past the wall that was not there before
    rng = np.random.default_rng(3)
    V, T, h, pos, Pw, R, W, free, allow, sets, look = a
    Pw = Pw * 6
    W = rng.dirichlet([1, 1], len(V))
    m = Mend(V, T, h, pos, Pw, R, W, free, allow, sets, look)
    was, long = m.worst(*m.stretch(np.arange(len(T)))), m.edges(np.arange(len(T)))
    m.run()
    assert (m.edges(np.arange(len(T))) <= np.maximum(EDGE, long) + 1e-3).all(), "nor an edge"
    now = m.worst(*m.stretch(np.arange(len(T))))
    assert (now <= np.maximum(WALL, 1.1 * was) + 1e-6).all() and not np.array_equal(m.W, W)


def test_a_mend_makes_no_new_dent():
    """A spot that would leave the plane to give its triangles room: seen by no measure of width, so it is held by itself."""
    (V, T, h, _, Pw, _, W, free, _, sets, look), thin = sliver()
    Pw = np.concatenate([Pw, np.zeros((2, 1, 3))], 1)
    Pw[1, 2, 1] = 0.4                                           # a third bone, that lifts what takes it out of the sheet
    W, can = np.c_[W, np.zeros(len(V))], np.tile([False, True, True], (len(V), 1))
    m = Mend(V, T, h, np.zeros((3, 3)), Pw, np.tile(np.eye(3), (2, 3, 1, 1)), W, free, can, sets, look)
    edges, start = np.arange(len(m.folds)), m.W.copy()
    was = m.bent(edges)
    m.run()
    assert not np.array_equal(m.W, start) and (m.bent(edges) <= was + BENT + 1e-3).all()
    m = Mend(V, T, h, np.zeros((3, 3)), Pw, np.tile(np.eye(3), (2, 3, 1, 1)), W, free, can, sets, look)
    m.give[:] = np.inf
    m.run()
    assert (m.bent(edges) - was).max() > 2 * BENT, "without the limit it does make one"


def test_skin_auto_mends_and_says_how_many(skinned):
    """This animal's skin is stairs, where few of the worst can be helped: that it is done and told, not how much it gains."""
    note = skinned[0]["leg_tops"]["mended"]
    assert 0 < note["still_bad"] < note["bad_triangles"] and "left_out" not in note, note
    assert "eased" not in skinned[0]["leg_tops"]               # past MOVED triangles the big moves are not looked at, so nothing is eased for them


def test_mends_that_spoil_the_skin_are_left_out_and_the_skin_is_kept(skinned, case, monkeypatch):
    good = spots(skinned[1], skinned[2])
    bad = np.zeros_like(good)
    bad[np.arange(len(bad)), np.arange(len(bad)) % good.shape[1]] = 1
    monkeypatch.setattr(MU, "weights_for", lambda *a: good)
    monkeypatch.setattr(MU, "mended", lambda j, W, moves=False: (bad, {}))
    s = MU.skin(*case, muscle=False)
    assert s.used == "tied" and s.report["mended"]["left_out"] and np.array_equal(s.weights, good)


def test_the_bones_kept_are_those_whose_loss_costs_least():
    """Two bones that do the same share one spot's largest part: the heaviest two are they, the best two are not."""
    at = np.array([[1.0, 0], [1.0, 0], [0, 1.0], [0, 0]])
    want = at.T @ np.array([0.3, 0.3, 0.25, 0.15])
    w = np.array([[0.3, 0.3, 0.25, 0.15]])
    A, g = (at @ at.T + 1e-6 * np.eye(4))[None], (at @ want)[None]
    x, mask = choose(A, g, w, np.ones((1, 4), bool), 3, 12)
    assert mask.sum() == 3 and np.isclose(x.sum(), 1) and np.allclose(x[0] @ at, want, atol=1e-3)


def test_weights_an_engine_can_carry_and_the_rest_left_alone(skinned):
    _, m, mesh, b, sk, before = skinned
    W = spots(m, mesh)
    assert (W > 0).sum(1).max() <= 4 and np.allclose(W.sum(1), 1) and W.min() >= 0
    tail = [j for j, n in enumerate(sk.names) if n.startswith("tail")]
    follows = before[:, tail].sum(1)
    keep = np.any([b.parts[k] for k in MU.SOFT if k in b.parts], 0) & ((follows == 0) | (follows >= MU.OWN))     # but for a tail's root
    for leg, ch in sk.legs.items():
        keep |= b.parts[leg] & (mesh.V[:, 1] < sk.pos[ch[3]][1])
        shank = b.parts[leg] & (mesh.V[:, 1] < 0.6 * sk.pos[ch[1]][1])
        assert np.allclose(W[np.ix_(shank, ch)].sum(1), 1), f"the lower part of {leg} takes only its own bones"
        other = [j for q, c in sk.legs.items() if q[-2:] != leg[-2:] for j in c]
        far = b.parts[leg]
        assert W[np.ix_(far, other)].max() < 1e-9, f"{leg} follows a leg of the other side"
    assert np.allclose(W[keep], before[keep], atol=1e-6), "head, tail and feet"


# the rest needs no gait: the fixed poses alone are a quarter of the work

@pytest.fixture(scope="module")
def case(skinned):
    _, _, mesh, b, sk, before = skinned
    return mesh, b.parts, sk, [], before


def test_the_skin_of_a_tails_root_is_fitted_only_beside_the_skin_that_is(case, monkeypatch):
    """Kept whole, a tail opened against the leg beside it in one ring of triangles: 2.3 times their width in a dog's trot."""
    mesh, parts, sk, clips, base = case
    tail = [j for j, n in enumerate(sk.names) if n.startswith("tail")]
    r = sk.pos[sk.legs["back_l"][0]]
    near = np.argsort(np.linalg.norm(mesh.V - r, axis=1))[:40]          # as if a tail hung against the thigh
    base = base.copy()
    base[near] = 0
    base[np.ix_(near, [sk.ix("hips"), tail[0]])] = 0.3, 0.7
    parts = {k: v.copy() for k, v in parts.items()}
    for v in parts.values():
        v[near] = False
    parts["tail"][near] = True
    monkeypatch.setattr(MU, "ROOT", 0)
    kept = MU._job(mesh, parts, sk, clips, base).free
    monkeypatch.undo()
    j = MU._job(mesh, parts, sk, clips, base)
    new = j.free & ~kept
    assert not kept[near].any() and new[near].sum() > 3 and not (kept & ~j.free).any()
    follows = base[:, tail].sum(1)
    assert (follows[new] < MU.OWN).all() and (follows[new] > 0.5).all(), "the tail itself is left alone"
    assert j.allow[new][:, tail[0]].all(), "and what is fitted may go on following it"
    beside = np.zeros(len(mesh.V), bool)
    beside[mesh.T[j.free[mesh.T].any(1)]] = True
    assert beside[new].all()


def test_skin_that_is_kept_is_fitted_only_where_a_pose_tears_it():
    """A strip on two bones with one hard step between them: the spots near the step are let go, never the sole, and may take what is round them."""
    x = np.arange(8.0)
    V = np.concatenate([np.c_[x, 0 * x, 0 * x], np.c_[x, 0 * x, 0 * x + 1]])
    T = np.concatenate([[[i, i + 1, i + 8], [i + 1, i + 9, i + 8]] for i in range(7)])
    base = np.zeros((16, 2))
    base[np.arange(16), (V[:, 0] > 3.5).astype(int)] = 1
    pose = lambda far: (V + (V[:, :1] > 3.5) * np.array([far, 0, 0]))[None]
    m, no = SimpleNamespace(V=V, T=T), np.zeros(16, bool)
    assert not MU._torn(m, base, pose(0.2), no, no)[0].any(), "stretched a little: kept"
    near, takes = MU._torn(m, base, pose(2.0), no, no)
    assert near[[3, 4, 11, 12]].all() and not near[[0, 7]].any() and takes[[3, 4, 11, 12]].all()
    sole = V[:, 0] > 3.5
    assert not (MU._torn(m, base, pose(2.0), no, sole)[0] & sole).any()


def test_the_bigger_moves_are_fitted_to_lightly_and_never_the_face(skinned, case, monkeypatch):
    _, m, mesh, b, sk, before = skinned
    moves = MV.poses(m)
    assert {"Run", "Jump", "Eat"} <= set(moves) and "Idle" not in moves
    given = {}
    monkeypatch.setattr(MU, "skin", lambda *a, moves=(): given.update(moves=moves) or MU.Skin(a[4], "base"))
    monkeypatch.setattr(MU, "MOVED", len(mesh.T))
    ans = RG._muscled(copy.copy(m), mesh, b, sk, before)[1]
    assert len(given["moves"]) == len(moves) and "without_moves" not in ans
    monkeypatch.setattr(MV, "poses", lambda m: (_ for _ in ()).throw(ValueError("made to fail")))
    ans = RG._muscled(copy.copy(m), mesh, b, sk, before)[1]
    assert not len(given["moves"]) and "made to fail" in ans["without_moves"]
    clips = WK.poses(m)
    j = MU._job(mesh, b.parts, sk, clips, before, given["moves"] or list(moves.values()))
    a, z = j.big
    assert z - a == MU.PICKS and a == j.clips and j.ends[-1] == z
    assert np.isclose(j.share[a:z].sum(), MU.BIG) and np.isclose(j.share[:a].sum(), 1 - MU.FIXED)
    face = MU._face(mesh.V, sk, before)
    assert face.sum() > 5 and j.torn.any() and not (j.torn & face).any()
    legs = [i for ch in sk.legs.values() for i in ch]
    assert not (j.allow & (before <= 0.02))[np.ix_(j.torn, legs)].any(), "nor does it begin to follow a leg"
    # mended for the clips alone, then for the moves, each over its own poses
    seen = []

    class Seen:
        def __init__(self, V, T, h, pos, Pw, R, W, free, allow, sets, look, tied, first=0):
            self.W = W
            seen.append((len(Pw), [s.stop - s.start for s in sets], first))

        def run(self):
            return {}
    monkeypatch.setattr(MU, "Mend", Seen)
    MU.mended(j, before), MU.mended(j, before, True)
    n, fixed = [len(PO.moments([c])[0]) for c in clips], len(PO.POSES)
    assert seen == [(sum(n) + fixed, [*n, fixed], 0), (sum(n) + MU.PICKS + fixed, [*n, MU.PICKS, fixed], 2)]


def test_the_moments_picked_from_the_moves_are_those_least_like_the_rest(case):
    sk = case[2]
    P, Q = PO.fixed(sk)
    names = list(PO.POSES)
    at = [names.index(k) for k in ("stand", "folded", "grazing")]
    got = PO.furthest(sk, [(P, Q)], Q[at[:1]], 2)[1]
    assert not any(np.array_equal(q, Q[at[0]]) for q in got) and not np.array_equal(got[0], got[1])
    assert len(PO.furthest(sk, [(P[:3], Q[:3])], Q, 9)[0]) == 3
    assert np.array_equal(got, PO.furthest(sk, [(P, Q)], Q[at[:1]], 2)[1])


def test_a_mend_for_a_move_costs_the_walk_nothing():
    """The same sheet, bent in one more pose: what is mended for that pose may not take a triangle of the first past what a mend is for."""
    (V, T, h, pos, Pw, R, _, free, allow, _, look), _ = sliver()
    W = np.random.default_rng(3).dirichlet([1, 1], len(V))
    Pw = np.concatenate([Pw[:1], 3 * Pw[1:], 8 * Pw[1:], Pw[:1]])
    sets = [slice(i, i + 1) for i in range(4)]
    every, turns = np.arange(len(T)), np.tile(np.eye(3), (4, 2, 1, 1))
    m = Mend(V, T, h, pos, Pw, turns, W, free, allow, sets, look, first=2)
    was = m.worst(*m.stretch(every))
    m.run()
    now = m.worst(*m.stretch(every))
    assert not np.array_equal(m.W, W) and (now[:, :2] <= np.maximum(was[:, :2], BAD[1]) + 1e-3).all()
    # the others may be taken further than that, to the wall
    free_wall = Mend(V, T, h, pos, Pw, turns, W, free, allow, sets, look).wall
    assert (m.wall[:, 2:] == free_wall[:, 2:]).all() and (m.wall[:, :2] < free_wall[:, :2]).all()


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


def test_one_spoiled_lower_leg_is_a_worse_skin_whatever_the_leg_tops_gain(skinned, case):
    """Fails when only the skin round the leg tops is judged, and when all of it is judged in one sum."""
    _, m, mesh, b, sk, _ = skinned
    base, W = case[4], spots(m, mesh)
    j = MU._job(*case)
    first, good = MU.judge(j, base), MU.judge(j, W)
    assert not MU.worse(good, first), (good, first)
    for leg, ch in sk.legs.items():
        v = np.where(j.shank & b.parts[leg] & ~np.isin(np.arange(len(mesh.V)), mesh.T[j.look.look]))[0]
        assert len(v) > 5 and len(j.lower[leg]) > 5
        bad = W.copy()
        bad[v] = 0
        bad[v[::2], ch[0]] = bad[v[1::2], ch[3]] = 1
        now = MU.judge(j, bad)
        assert now["stretched"] == good["stretched"] and MU.worse(now, first), (leg, now, first)


def test_a_thin_triangle_that_goes_flat_is_ruined_though_its_edges_hardly_change():
    """And one that shears; one too low to see is not counted, nor one that is well."""
    V = np.array([[-1, 0, 0], [1, 0, 0], [0, 0.2, 0], [0, -1, 0], [0, 0.205, 0]], float)
    T = np.array([[0, 1, 2], [1, 0, 3], [0, 2, 4]])
    flat, sheared = V.copy(), V.copy()
    flat[2, 1], sheared[3, 0] = 0.01, 2.5
    edge = np.linalg.norm(flat[2] - flat[0]) / np.linalg.norm(V[2] - V[0])
    assert edge > 0.97
    bad, wide, narrow, when = G.ruined(V, T, np.stack([V, flat, V]), 1.2)
    assert list(bad) == [0] and narrow[0] < 0.06 and when[0] == 1 and wide.max() < 1.01
    bad, wide, narrow, _ = G.ruined(V, T, np.stack([V, sheared]), 1.2)
    assert list(bad) == [1] and wide[1] > 2 and narrow[1] < 0.5
    assert not len(G.ruined(V, T, V[None], 1.2)[0]) and narrow[2] == wide[2] == 1, "too low to see"


def test_a_ruined_triangle_anywhere_is_counted_and_makes_a_worse_skin(skinned, case):
    """Fails when the skin is judged by shares of the skin round the leg tops and of the lower legs alone, as it was."""
    _, m, mesh, _, sk, _ = skinned
    j, W = MU._job(*case), spots(m, mesh)
    first, good = MU.judge(j, case[4]), MU.judge(j, W)
    assert good["ruined"] <= first["ruined"] and not MU.worse(good, first)
    seen = np.unique(np.r_[mesh.T[j.look.look].ravel(), *[mesh.T[t].ravel() for t in j.lower.values()]])
    ends = np.setdiff1d(np.where(mesh.V[:, 1] > np.percentile(mesh.V[:, 1], 80))[0], seen)
    bad = W.copy()
    bad[ends[::3]] = np.eye(len(sk.names))[sk.ix("hips")]       # spots of the head left behind
    now = MU.judge(j, bad)
    assert all(now[k] == good[k] for k in ("stretched", "lower")), "the shares do not see it"
    assert now["ruined"] > first["ruined"] and now["narrowest"] <= good["narrowest"] and MU.worse(now, first), (now, first)


def test_a_skin_that_ruins_more_is_mended_before_it_is_judged(skinned, case, monkeypatch):
    """And refused when the mends do not bring it down."""
    _, m, mesh, _, sk, _ = skinned
    j, good = MU._job(*case), spots(m, mesh)
    seen = np.unique(np.r_[mesh.T[j.look.look].ravel(), *[mesh.T[t].ravel() for t in j.lower.values()]])
    ends = np.setdiff1d(np.where(mesh.V[:, 1] > np.percentile(mesh.V[:, 1], 80))[0], seen)
    bad = good.copy()
    bad[ends[::3]] = np.eye(len(sk.names))[sk.ix("hips")]
    monkeypatch.setattr(MU, "weights_for", lambda *a: bad)
    monkeypatch.setattr(MU, "mended", lambda j, W: (good, {}))
    s = MU.skin(*case, muscle=False)
    assert s.used == "tied" and np.array_equal(s.weights, good)
    monkeypatch.setattr(MU, "mended", lambda j, W: (W, {}))
    s = MU.skin(*case, muscle=False)
    assert s.used == "base" and "ruined" in s.why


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
