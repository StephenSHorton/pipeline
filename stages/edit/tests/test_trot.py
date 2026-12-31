"""The trot's maker (trot.py) on the made-up four-legged animal, as paws and as hooves, small and big: diagonal pairs, a moment
in the air at the top of the bounce, paws still on the ground, a straight wrist to land on, both sides alike, no seam."""
from __future__ import annotations

import hashlib
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import body as B  # noqa: E402
import mesh as M  # noqa: E402
import motion as MO  # noqa: E402
import quadruped as QD  # noqa: E402
import quat as Q  # noqa: E402
import skeleton as SK  # noqa: E402
import trot as TR  # noqa: E402
import walk as WK  # noqa: E402

PLANS = ("digitigrade", "unguligrade")
LEGS = ("front_l", "front_r", "back_l", "back_r")


def skeleton(**kw):
    with tempfile.TemporaryDirectory() as t:
        m, _ = M.load(QD.make(Path(t) / "q.glb", **kw))
    return m, SK.build(B.read(m, "a dog"))


@pytest.fixture(scope="module")
def body():
    return skeleton()


@pytest.fixture(scope="module", params=[(p, h) for p in PLANS for h in (0.2, 0.7, 2.1)], ids=lambda x: f"{x[0]}-{x[1]}m")
def made(body, request):
    plan, real = request.param
    m, sk = body
    rig = MO.Rig(sk, real / m.height, {}, 1.0)
    c = TR.trot(rig, plan)
    return sk, rig, c, *MO.fk(sk, c.local, c.hips_t)


def lean(sk, P, a, b):
    d = P[..., sk.ix(b), :] - P[..., sk.ix(a), :]
    return np.degrees(np.arctan2(d[..., 2], -d[..., 1]))


def test_diagonal_pairs_land_together_half_a_cycle_apart(made):
    _, _, c, *_ = made
    F = len(c.local) - 1
    lands = {leg: [k / F for k in range(F) if on[k] and not on[(k - 1) % F]] for leg, on in c.planted.items()}
    assert lands == {"back_l": [0.0], "front_r": [0.0], "back_r": [0.5], "front_l": [0.5]}
    assert F >= TR.LEAST


def test_no_foot_is_down_at_the_top_of_the_bounce(made):
    """Twice a cycle, and by enough to be seen: every paw, its tip too, is clear of the ground while the body is highest; it is
    lowest in the middle of the stance."""
    sk, rig, c, P, Qw = made
    F = len(P) - 1
    air = ~np.any([on[:-1] for on in c.planted.values()], 0)
    assert 0.12 < air.mean() < 0.3
    y = P[:-1, sk.ix("chest"), 1]
    assert air[np.argmax(y)] and 0.045 * rig.hip_h < np.ptp(y) < 0.09 * rig.hip_h
    assert abs((np.argmin(y) / F) % 0.5 - TR.DUTY["back"] / 2) < 0.06
    clear = []
    for leg, ch in sk.legs.items():
        j = ch[3]
        tip = P[:-1, j] + Q.rot(Qw[:-1, j], np.broadcast_to(sk.tip[j] - sk.pos[j], (F, 3)))
        clear.append(np.minimum(P[:-1, j, 1] - sk.pos[j][1], tip[:, 1] - sk.tip[j][1]))
        assert clear[-1].min() > -0.004 * rig.hip_h, f"{leg} goes into the ground"
    assert np.min(clear, 0)[air].max() > 0.015 * rig.hip_h


def test_a_paw_that_is_down_does_not_slide(made):
    sk, rig, c, P, _ = made
    F = len(P) - 1
    z = c.extras["speed_m_per_s"] * np.arange(F + 1) / c.fps
    for leg, on in c.planted.items():
        toe = P[:, sk.legs[leg][3]] + np.stack([0 * z, 0 * z, z], 1)
        both = on[:-1] & on[1:]
        assert np.linalg.norm(np.diff(toe, axis=0), axis=1)[both].max() < 1e-3 * rig.hip_h, leg


@pytest.mark.parametrize("plan", PLANS)
def test_the_stride_is_a_trots(body, plan):
    """The whole of the stride asked for, at a trotting speed: longer and faster than the walk."""
    m, sk = body
    rig = MO.Rig(sk, 0.7 / m.height, {}, 1.0)
    t, w = TR.trot(rig, plan), WK.walk(rig, plan=plan)
    assert t.info["stride_cut"] == 1 and t.info["stride_over_hip"] > 1.3 * w.info["stride_over_hip"]
    assert 0.5 < t.info["froude"] < 1 and t.extras["speed_m_per_s"] > 1.5 * w.extras["speed_m_per_s"]


def test_a_fore_leg_lands_and_bears_on_a_straight_wrist(made):
    sk, _, c, P, _ = made
    for z in "lr":
        bend = lambda p: lean(sk, p, f"front_lower_{z}", f"front_foot_{z}") - lean(sk, p, f"front_foot_{z}", f"front_toe_{z}")
        fold = bend(P) - bend(sk.pos)
        u, down, sw = MO.cycle("Trot", f"front_{z}", len(P) - 1, TR.DUTY["front"])
        assert np.abs(fold[down & (u < 0.55 * TR.DUTY["front"])]).max() < 4, (z, fold.round())
        assert 60 < fold.max() < TR.WRIST + 2 and 0.2 < sw[np.argmax(fold)] < 0.7


def test_the_two_sides_do_the_same_and_the_loop_closes(made):
    sk, _, c, P, _ = made
    assert np.array_equal(c.local[0], c.local[-1]) and np.array_equal(c.hips_t[0], c.hips_t[-1])
    for a, b in (("back_thigh", "back_shin"), ("back_foot", "back_toe"), ("front_upper", "front_lower"), ("front_foot", "front_toe")):
        l, r = (lean(sk, P[:-1], f"{a}_{z}", f"{b}_{z}") for z in "lr")
        assert np.abs(l - np.roll(r, len(l) // 2)).max() < 3, a


def test_the_thighs_swing_and_the_head_is_quiet(made):
    sk, rig, c, P, _ = made
    assert 30 < np.ptp(lean(sk, P, "back_thigh_l", "back_shin_l")) < 65
    head, chest = (np.ptp(P[:, sk.ix(n), 1]) for n in ("head", "chest"))
    assert head < 1.1 * chest and np.ptp(P[:, sk.ix("head"), 0]) < 0.05 * rig.hip_h


def test_a_hind_toe_does_not_fold_under_its_led_foot(made):
    """It folded 69 to 74 degrees here, and pinched the skin over its joint."""
    sk, _, c, *_ = made
    for z in "lr":
        curl = np.degrees(2 * np.arccos(np.clip(np.abs(c.local[:, sk.ix(f"back_toe_{z}"), 3]), 0, 1)))
        assert 25 < curl.max() < sum(TR.CURL), (z, curl.round())


def test_the_bounce_is_a_fall_and_a_push():
    """In the air the body falls as anything does; over the whole step it neither gains nor loses height or speed."""
    T, g = 0.7, 9.81
    t = np.linspace(0, T / 2, 2001)
    y = TR.bounce(t / T, 0.38, T, g)
    fall = np.gradient(np.gradient(y, t), t)
    assert np.allclose(fall[t > 0.4 * T][:-3], -g, rtol=1e-3) and fall[t < 0.36 * T].max() > g / 2
    assert y[0] == 0 and abs(y[-2]) < 2e-3 and y.min() < 0 < y.max()


def test_uneven_feet_in_the_model_still_step_alike(body):
    """One hind foot stands further back, the other fore foot 6% of the hip height up: the paws take the same places, and the
    stride stays a trot's."""
    import copy
    m, sk = body
    sk = copy.deepcopy(sk)
    for j, dz in ((sk.ix("back_foot_l"), 0.015), (sk.ix("back_toe_l"), 0.035)):
        sk.pos[j][2] -= dz
        sk.tip[j][2] -= dz
    c = TR.fitted(sk, 1.0, {k: 0.02 if k == "front_r" else 0.0 for k in LEGS})
    P, _ = MO.fk(sk, c.local[:-1], c.hips_t[:-1])
    z = {s: P[:, sk.ix(f"back_toe_{s}"), 2] for s in "lr"}
    assert np.allclose(z["l"], np.roll(z["r"], -len(P) // 2), atol=0.002)
    assert c.info["stride_cut"] >= TR.SHUFFLE


def test_a_tail_that_hangs_stays_off_the_ground():
    m, sk = skeleton(hanging_tail=True)
    chain = sk.chains["tail"]
    top, end = sk.pos[chain[0]][1], 0.02     # as long as a horse's: its end this far above the ground
    longer = (top - end) / (top - min(sk.tip[j][1] for j in chain))
    for j in chain:
        for p in (sk.pos, sk.tip):
            p[j][1] = top - (top - p[j][1]) * longer
    c = TR.fitted(sk, 1.6 / m.height, {}, WK.HANGING, plan="unguligrade")
    Pw, Qw = MO.fk(sk, c.local, c.hips_t)
    low = min((Pw[:, j] + Q.rot(Qw[:, j], np.broadcast_to(sk.tip[j] - sk.pos[j], Pw[:, j].shape)))[:, 1].min() for j in chain)
    assert low > 0.4 * end


def test_the_walk_does_not_read_the_trots_tables(body):
    """The accepted walk: whatever is done to the trot's rows, its keys stay the same to the last bit."""
    m, sk = body
    rig = MO.Rig(sk, 0.7 / m.height, {}, 1.0)
    mark = lambda: [hashlib.sha256(c.local.tobytes() + c.hips_t.tobytes()).hexdigest() for c in (WK.walk(rig, plan=p) for p in PLANS)]
    was = mark()
    with pytest.MonkeyPatch.context() as mp:
        for table in (MO.ARM, MO.FOLD):
            mp.delitem(table, "Trot")
        for table in (MO.THIGH, MO.BLADE, MO.STIFLE_LEAST, MO.HOCK, MO.HOCK_DOWN):
            for p in PLANS:
                mp.delitem(table, ("Trot", p))
        assert mark() == was
