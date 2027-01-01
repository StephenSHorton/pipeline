"""The tail giving way to the hind legs (tail_clear.py), on a made-up hind end: two square legs, and a wide flat tail hanging close behind them."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import motion as MO  # noqa: E402
import muscle_geom as G  # noqa: E402
import tail_clear as TC  # noqa: E402
from skeleton import Skeleton  # noqa: E402

Q, X = MO.Q, np.array([1.0, 0, 0])
NAMES = ["root", "hips", "tail_1", "tail_2", "tail_3", "tail_4", "back_thigh_l", "back_shin_l", "back_foot_l", "back_toe_l",
         "back_thigh_r", "back_shin_r", "back_foot_r", "back_toe_r"]
PARENT = [-1, 0, 1, 2, 3, 4, 1, 6, 7, 8, 1, 10, 11, 12]
TAIL_Z, FPS = -0.16, 60


def rod(x0, x1, z0, z1, ys):
    """A closed square rod standing between the heights ys, with a ring of corners at each."""
    V = np.array([(x, y, z) for y in ys for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1))])
    T = [t for i in range(len(ys) - 1) for k in range(4) for n in [(k + 1) % 4]
         for a, b, c, d in [(4 * i + k, 4 * i + n, 4 * i + 4 + k, 4 * i + 4 + n)] for t in ((a, c, b), (b, c, d))]
    e = 4 * (len(ys) - 1)
    T += [(0, 1, 2), (0, 2, 3), (e, e + 2, e + 1), (e, e + 3, e + 2)]
    T = np.array(T)
    return V, T if G.winding(V.mean(0)[None], V[T])[0] > 0 else T[:, ::-1]


def hind_end(wide=0.07, tail=True):
    """(skeleton, V, T, W): hips 1 m up, legs at 6 cm to each side, the tail's bones 22 cm each."""
    pos, tip = np.zeros((14, 3)), np.zeros((14, 3))
    pos[1] = tip[1] = (0, 1, 0)
    for i in range(4):
        pos[2 + i], tip[2 + i] = (0, 0.98 - 0.22 * i, TAIL_Z), (0, 0.98 - 0.22 * (i + 1), TAIL_Z)
    for s, x in ((6, 0.06), (10, -0.06)):
        for k, (a, b) in enumerate(((0.9, 0.55), (0.55, 0.2), (0.2, 0.05), (0.05, 0.0))):
            pos[s + k], tip[s + k] = (x, a, 0), (x, b, 0)
    parts = []
    for s, x in ((6, 0.06), (10, -0.06)):
        V, T = rod(x - 0.035, x + 0.035, -0.04, 0.04, np.linspace(0, 0.9, 19))
        parts.append((V, T, s + np.searchsorted([-0.9, -0.55, -0.2, -0.05], -V[:, 1], "right") - 1))
    if tail:
        V, T = rod(-wide, wide, TAIL_Z - 0.02, TAIL_Z + 0.02, np.linspace(0.1, 0.98, 17))
        parts.append((V, T, 2 + np.clip(((0.98 - V[:, 1]) / 0.22).astype(int), 0, 3)))
    V = np.concatenate([p[0] for p in parts])
    at = np.cumsum([0] + [len(p[0]) for p in parts])
    T = np.concatenate([p[1] + a for p, a in zip(parts, at)])
    sk = Skeleton(NAMES, PARENT, pos, tip, np.arange(14) > 0,
                         chains={"tail": [2, 3, 4, 5]} if tail else {}, legs={"back_l": [6, 7, 8, 9], "back_r": [10, 11, 12, 13]})
    return sk, V, T, np.eye(14)[np.concatenate([p[2] for p in parts])]


def strides(both=False, most=28.0, F=48):
    """(turns, the hips' path) of legs that swing to and fro: in turn, or both together."""
    local, t = np.tile(Q.I, (F + 1, 14, 1)), np.arange(F + 1) / F
    for j, at in ((6, 0.0), (10, 0.0 if both else 0.5)):
        local[:, j] = Q.axis(X, np.radians(most) * np.sin(2 * np.pi * (t + at)))
    local[-1] = local[0]
    return local, np.tile([0, 1.0, 0], (F + 1, 1))


def crossed(model, local, hips):
    """(F,) places all over the tail's skin that lie inside a leg, by the winding number: nothing of tail_clear's own."""
    sk, V, T, W = model
    P, Qw = MO.fk(sk, local, hips)
    x = sum(W[:, j, None] * (np.einsum("fab,nb->fna", Q.mat(Qw[:, j]), V - sk.pos[j]) + P[:, j, None]) for j in range(14))
    tail = W[:, 2:6].sum(1)[T].all(1)
    b = np.array([[1, 1, 1], [4, 1, 1], [1, 4, 1], [1, 1, 4]]) / np.array([[3], [6], [6], [6]])
    return np.array([int((G.winding(np.einsum("kc,tci->tki", b, p[T[tail]]).reshape(-1, 3), p[T[~tail]]) > 0.5).sum()) for p in x])


def turned(local):
    return np.degrees(Q.angle(local[:, 2:6]))


@pytest.mark.parametrize("both", [False, True], ids=["in turn", "together"])
def test_legs_that_swing_back_no_longer_go_through_the_tail(both):
    model = hind_end()
    local, hips = strides(both)
    was = crossed(model, local, hips)
    out = TC.Tail(*model).clear(local, hips, FPS)
    now = crossed(model, out, hips)
    assert was.max() > 20 and now.sum() < (0.2 if both else 0.05) * was.sum(), (was, now)
    assert turned(out).max() < 60


def test_only_the_tail_is_turned_and_the_loop_has_no_seam():
    model = hind_end()
    local, hips = strides()
    out = TC.Tail(*model).clear(local, hips, FPS)
    rest = [j for j in range(14) if j not in (2, 3, 4, 5)]
    assert np.array_equal(out[:, rest], local[:, rest]) and np.array_equal(out[0], out[-1])
    assert not np.array_equal(out, local)
    step = Q.angle(Q.mul(Q.inv(out[:-1, 2:6]), out[1:, 2:6]))
    assert np.degrees(step).max() < 8 and step[[0, -1]].max() <= step.max()


def test_a_tail_nothing_touches_is_left_as_it_is():
    model = hind_end()
    local, hips = strides(most=5.0)
    assert TC.Tail(*model).clear(local, hips, FPS) is local


def test_a_move_keeps_its_first_and_last_keys():
    model = hind_end()
    local, hips = strides(both=True)
    for held in ((True, True), (True, False)):
        out = TC.Tail(*model).clear(local, hips, FPS, False, held)
        assert np.degrees(Q.angle(Q.mul(Q.inv(local[0]), out[0]))).max() < 0.01
        if held[1]:
            assert np.degrees(Q.angle(Q.mul(Q.inv(local[-1]), out[-1]))).max() < 0.01
        assert crossed(model, out, hips).sum() < 0.1 * crossed(model, local, hips).sum()


def test_a_tail_that_hangs_low_does_not_go_into_the_ground():
    model = hind_end()
    local, hips = strides()
    hips = hips - [0, 0.11, 0]                            # the tail's end is 1 cm in the ground now
    out = TC.Tail(*model).clear(local, hips, FPS)
    sk, V, T, W = model
    P, Qw = MO.fk(sk, out, hips)
    y = sum(W[:, j, None].T * (np.einsum("fb,nb->fn", Q.mat(Qw[:, j])[:, 1], V - sk.pos[j]) + P[:, j, 1:2]) for j in range(2, 6))
    assert y[:, W[:, 2:6].sum(1) > 0].min() > -0.01


def test_an_animal_without_a_tail_or_hind_legs_passes_through():
    model = hind_end(tail=False)
    local, hips = strides()
    t = TC.Tail(*model)
    assert not t.on and t.clear(local, hips, FPS) is local


def test_triangles_without_a_width_change_nothing():
    sk, V, T, W = hind_end()
    local, hips = strides()
    legs = np.flatnonzero(W[:, 6:].sum(1)[T].all(1))[::9]
    flat = np.stack([T[legs, 0], T[legs, 0], T[legs, 1]], 1)
    a, b = (TC.Tail(sk, V, t, W) for t in (T, np.concatenate([T, flat])))
    assert np.allclose(np.sort(a.r), np.sort(b.r)) and np.allclose(a.clear(local, hips, FPS), b.clear(local, hips, FPS))


def test_legs_too_thin_to_fill_are_left_alone(monkeypatch):
    monkeypatch.setattr(TC, "LEAST", 1.0)                 # of the hip height: now these are
    local, hips = strides()
    t = TC.Tail(*hind_end())
    assert not t.on and t.clear(local, hips, FPS) is local
