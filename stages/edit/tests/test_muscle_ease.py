"""The weights moved together on what a big move crushes (muscle_ease.py), on a tube of eight sides bent at its middle, and when they are kept."""
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import muscle as MU  # noqa: E402
import muscle_ease as ME  # noqa: E402
import muscle_geom as G  # noqa: E402
from muscle_contact import Finder  # noqa: E402

SIDES, HIGH = 8, 1.2
POS = np.array([[0, 0, 0], [0, 0.6, 0]], float)


def begun(loops=13):
    """A tube, and weights that hand over from the lower bone (0) to the upper (1) well below the joint: its fold is crushed."""
    a = np.arange(SIDES) * 2 * np.pi / SIDES
    V = np.array([[0.1 * np.cos(x), y, 0.1 * np.sin(x)] for y in np.linspace(0, HIGH, loops) for x in a])
    T = [t for i in range(loops - 1) for k in range(SIDES) for n in [(k + 1) % SIDES]
         for t in ((i * SIDES + k, (i + 1) * SIDES + k, i * SIDES + n), (i * SIDES + n, (i + 1) * SIDES + k, (i + 1) * SIDES + n))]
    w = np.clip((V[:, 1] - 0.4) / 0.2, 0, 1)
    return V, np.array(T), np.c_[1 - w, w]


def turns(degrees, n=9):
    """Joint places, and turns as quaternions: the upper bone turned about the middle of the tube, the lower one still."""
    a = np.radians(np.linspace(0, degrees, n)) / 2
    q = np.zeros((n, 2, 4))
    q[:, 0, 3], q[:, 1, 0], q[:, 1, 3] = 1, np.sin(a), np.cos(a)
    return np.tile(POS, (n, 1, 1)), q


def bent(degrees):
    P, q = turns(degrees)
    return P, G.quat_mat(q)


def ease(V, T, W, free=None, **more):
    free = np.ones(len(V), bool) if free is None else free
    return ME.Ease(V, T, HIGH, POS, [bent(15)], [bent(100)], [bent(40)], W, free, np.ones_like(W, bool), **more)


def squashed(V, T, W, degrees):
    return G.stretches(V, T, MU.blend(V, W, POS, *bent(degrees)))[..., 1].min()


def test_a_crushed_fold_opens_and_the_walk_keeps_its_skin():
    V, T, W = begun()
    new, note = ease(V, T, W).run()
    assert squashed(V, T, new, 100) > squashed(V, T, W, 100) + 0.1 and note["cost"] < 0.5 * note["cost_before"]
    assert squashed(V, T, new, 15) > min(ME.CALM[0], squashed(V, T, W, 15))
    assert np.abs(new.sum(1) - 1).max() < 1e-9 and new.min() >= 0


def test_spots_that_are_not_free_keep_their_weights_and_the_answer_is_always_the_same():
    V, T, W = begun()
    free = V[:, 1] > 0.3
    a, b = (ease(V, T, W, free).run()[0] for _ in range(2))
    assert (a[~free] == W[~free]).all() and (a == b).all() and not np.allclose(a, W)


def went(V, W, new, degrees=100):
    """How far each spot has gone from where it was, in each pose."""
    return np.linalg.norm(MU.blend(V, new, POS, *bent(degrees)) - MU.blend(V, W, POS, *bent(degrees)), axis=2)


def test_skin_that_is_held_stays_nearer_its_place():
    """Without it the skin of a hoof stays straight when the hoof folds, and nothing is crushed."""
    V, T, W = begun()
    loose, held = (went(V, W, ease(V, T, W, tied=np.full(len(V), x)).run()[0]) for x in (0.0, 1.0))
    assert held.mean() < 0.8 * loose.mean()


def test_skin_does_not_come_in_on_its_bone():
    V, T, W = begun()
    bone = np.where(V[:, 1] < 0.6, 0, 1)
    out = V * [1, 0, 1] / 0.1
    R = bent(100)[1]

    def least(new):
        X = MU.blend(V, new, POS, *bent(100))
        return (np.einsum("fvab,vb->fva", R[:, bone], out) * (X - POS[bone])).sum(-1).min()
    free, kept = (least(ease(V, T, W, core=c).run()[0]) for c in (None, (bone, out)))
    assert kept > free + 0.005, (free, kept)


def test_no_spot_keeps_more_than_four_bones():
    V, T, W = begun()
    six = np.c_[W / 3, W / 3, W / 3]
    P, R = bent(100)
    R = np.concatenate([R, R[:, :, :, :] @ np.eye(3), np.tile(np.eye(3), (9, 2, 1, 1))], 1)
    e = ME.Ease(V, T, HIGH, np.tile(POS, (3, 1)), [], [(np.tile(P, (1, 3, 1)), R)], [], six, np.ones(len(V), bool), np.ones_like(six, bool))
    new = e.run()[0]
    assert (six > 0).sum(1).max() > 2 and (new > 0).sum(1).max() <= 4 and np.allclose(new.sum(1), 1)


def test_the_slopes_are_the_costs_own():
    V, T, W = begun()
    e = ease(V, T, W, lower=V[:, 1] < 0.5, tied=np.linspace(0, 1, len(V)))
    w = 0.7 * W + 0.15
    _, g = e.slope(w)
    for i, j in ((18, 0), (26, 1), (33, 0)):
        d = np.zeros_like(w)
        d[i, j] = 1e-6
        # the side a triangle turns to is read off the weights and held still for the slope: only its own small share is missing
        assert abs((e.slope(w + d)[0] - e.slope(w - d)[0]) / 2e-6 - g[i, j]) < 2e-2 * max(1, abs(g[i, j]))


@pytest.fixture
def job(monkeypatch):
    """What eased() needs of a job: the tube as an animal's trunk, without a foot or a face."""
    V, T, W = begun()
    sk = SimpleNamespace(names=["hips", "spine_1"], pos=POS, legs={"back_l": [1] * 4}, deform=np.ones(2, bool))
    monkeypatch.setattr(MU, "_face", lambda V, sk, W: np.zeros(len(V), bool))
    Pw, Qw = turns(15)
    none = np.zeros(len(V), bool)
    return SimpleNamespace(m=SimpleNamespace(V=V, T=T, height=HIGH), sk=sk, parts={"back_l": none}, arm=np.zeros(len(V)), clips=9, big=(9, 9),
                           Pw=np.concatenate([Pw, Pw[:1]]), R=G.quat_mat(np.concatenate([Qw, Qw[:1]])), look=Finder(V, T, np.ones(len(T), bool), HIGH)), W


def _eased_with(monkeypatch, j, W):
    """What eased() makes its Ease of."""
    got, real = [], MU.Ease
    with monkeypatch.context() as m:
        m.setattr(MU, "Ease", lambda *a: got.append(a) or real(*a))
        MU.eased(j, W, [turns(15)], [turns(100)])
    return got[0]


def test_it_is_kept_when_the_moves_gain_and_says_so(job):
    j, W = job
    new, note = MU.eased(j, W, [turns(15)], [turns(100)])
    assert note["ruined"][1] < note["ruined_before"][1] and not note["tried"] and "left_out" not in note and not np.allclose(new, W)


@pytest.mark.parametrize("bad, says", [(lambda W: W, "ruined"), (lambda W: np.eye(2)[np.arange(len(W)) % 2], "stretched"), (lambda W: W * np.nan, "not a number")])
def test_a_worse_skin_is_left_out_with_the_reason(job, monkeypatch, bad, says):
    j, W = job
    monkeypatch.setattr(MU.Ease, "run", lambda self, rate=None, start=None: (bad(W), dict(cost=1.0)))
    was = MU.eased(j, W, [turns(15)], [turns(100)])
    assert was[0] is W and was[1]["left_out"] and 1 <= len(was[1]["tried"]) <= 2 and says in was[1]["tried"][0], was[1]


@pytest.mark.parametrize("costs, rounds, kept", [((9.0, 5.0, 3.0), 3, 2), ((9.0, 8.9, 1.0), 2, 1), ((5.0, 9.0, 1.0), 2, 0)], ids=["each better", "hardly better", "worse"])
def test_each_round_sets_out_from_the_best_so_far_while_it_gains(job, monkeypatch, costs, rounds, kept):
    j, W = job
    good, starts, made = MU.Ease(*_eased_with(monkeypatch, j, W)).run()[0], [], []

    def run(self, rate=None, start=None):
        starts.append(start)
        made.append(good + 0.0)
        return made[-1], dict(cost=costs[len(made) - 1])
    monkeypatch.setattr(MU.Ease, "run", run)
    new, note = MU.eased(j, W, [turns(15)], [turns(100)])
    assert len(made) == rounds and new is made[kept] and note["cost"] == costs[kept]
    assert starts[0] is None and starts[1] is made[0] and (rounds < 3 or starts[2] is made[1])


def test_one_leg_never_takes_up_anothers_bones(job, monkeypatch):
    j, W = job
    j.sk.names, j.sk.legs, j.sk.deform, j.sk.pos = ["hips", "a", "b"], {"back_l": [1] * 4, "back_r": [2] * 4}, np.ones(3, bool), np.r_[POS, POS[1:]]
    left = j.m.V[:, 0] > 0
    j.parts = {"back_l": left, "back_r": ~left}
    W = np.where(left[:, None], [0.5, 0.5, 0], [0.5, 0, 0.5])
    seen = {}

    def begin(self, *a, **k):
        seen["allow"] = a[9]
        raise ValueError("seen")
    monkeypatch.setattr(MU.Ease, "__init__", begin)
    with pytest.raises(ValueError, match="seen"):
        MU.eased(j, W, [], [])
    assert not seen["allow"][left, 2].any() and not seen["allow"][~left, 1].any() and seen["allow"][left, 1].all()
