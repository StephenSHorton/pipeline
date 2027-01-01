"""The ready-made moves (moves.py) on the made-up four-legged animal, as paws and as hooves, small and big: legs that stay in their hips,
feet that stand still while they are down, nothing under the ground, a loop without a seam, a jump that joins the gallop."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import body as B  # noqa: E402
import clips as CL  # noqa: E402
import mesh as M  # noqa: E402
import motion as MO  # noqa: E402
import moves as MV  # noqa: E402
import quadruped as QD  # noqa: E402
import quat as Q  # noqa: E402
import skeleton as SK  # noqa: E402
import trot as TR  # noqa: E402
import walk as WK  # noqa: E402
import check as CK  # noqa: E402

ALL = [(p, h, n) for p, h in (("digitigrade", 0.4), ("digitigrade", 0.9), ("unguligrade", 0.7), ("unguligrade", 1.9)) for n in MV.MOVES[p]]


@pytest.fixture(scope="module")
def animal():
    with tempfile.TemporaryDirectory() as t:
        m, _ = M.load(QD.make(Path(t) / "q.glb"))
    b = B.read(m, "a dog")
    sk = SK.build(b)
    sole = {leg: float(m.V[b.parts[leg], 1].min()) for leg in sk.legs}
    # each corner to its nearest bone: enough to see how low the skin comes
    n = [j for j in range(len(sk.names)) if sk.deform[j]]
    a, e = sk.pos[n], sk.tip[n]
    u = np.clip(np.einsum("vbk,bk->vb", m.V[:, None] - a[None], e - a) / np.maximum(((e - a) ** 2).sum(1), 1e-12), 0, 1)
    near = np.linalg.norm(m.V[:, None] - (a + u[..., None] * (e - a)[None]), axis=2).argmin(1)
    return m, sk, sole, np.eye(len(sk.names))[np.array(n)[near]]


@pytest.fixture(scope="module")
def gallops(animal):
    m, sk, sole, W = animal
    out = {}
    for plan, real in {(p, h) for p, h, _ in ALL}:
        rig, skin = MO.Rig(sk, real / m.height, sole, 1.0), MV.Skin(sk, m.V, W)
        out[plan, real] = rig, skin, MV.gallop_of(rig, skin, plan)
    return out


@pytest.fixture(scope="module", params=ALL, ids=lambda x: f"{x[2]}-{x[0]}-{x[1]}m")
def made(gallops, request):
    plan, real, name = request.param
    rig, skin, g = gallops[plan, real]
    k = MV.made(rig, skin, plan, name, g)
    return rig, skin, g, k, *MO.fk(rig.sk, k.turned, k.hips_t)


def test_only_turns_so_no_leg_leaves_its_hip(made):
    rig, _, _, k, P, Qw = made
    assert np.isfinite(k.turned).all() and np.allclose(np.linalg.norm(k.turned, axis=2), 1, atol=1e-6)
    for L in rig.legs.values():
        far = np.linalg.norm(P[:, L["chain"][2]] - P[:, L["chain"][0]], axis=1)
        assert far.max() <= (L["l1"] + L["l2"]) * 1.0001


def test_a_foot_that_is_down_stands_still(made):
    """On the spot in a standing move; going back at exactly the clip's speed in the gallop and the jump."""
    rig, _, _, k, P, _ = made
    if k.name == "Death":
        pytest.skip("its feet let go as it falls")
    for leg, L in rig.legs.items():
        assert k.down[leg] or k.name == "Jump" and leg.startswith("front"), f"{leg} is never down"
        for a, n in k.down[leg]:
            i = a + np.arange(n)
            z = P[i % k.F if k.ring else i, L["chain"][3], 2] + k.v * i / MV.FPS
            assert np.ptp(z) < 0.004 * rig.hip_h, (leg, a, n)


def test_nothing_goes_under_the_ground(made):
    _, skin, _, k, P, Qw = made
    low = skin.low(P, Qw, np.ones(len(skin.V), bool)).min() / k.h
    assert low > -0.006, low


def test_the_turns_go_smoothly(made):
    rig, _, _, k, *_ = made
    turn = np.degrees(Q.angle(Q.mul(Q.inv(k.turned[:-1]), k.turned[1:])))
    j = np.unravel_index(turn.argmax(), turn.shape)
    assert turn.max() < 60, (rig.sk.names[j[1]], j[0], turn.max())


def test_ends(made):
    """The gallop closes, the jump starts and ends on the gallop's first key, a standing move starts and ends as Idle starts, and
    a dead one lies."""
    rig, skin, g, k, P, Qw = made
    if k.ring:
        assert np.array_equal(k.turned[0], k.turned[-1]) or np.array_equal(k.turned[0], -k.turned[-1])
        assert np.array_equal(k.hips_t[0], k.hips_t[-1])
    elif k.name == "Jump":
        for e in (0, -1):
            assert np.degrees(Q.angle(Q.mul(Q.inv(k.turned[e]), g.turned[0]))).max() < 1e-3 and np.array_equal(k.hips_t[e], g.hips_t[0])
        assert P[:, rig.sk.ix("chest"), 1].max() > P[0, rig.sk.ix("chest"), 1] + 0.15 * k.h
    elif k.name == "Death":
        assert P[-1, rig.sk.ix("hips"), 1] < 0.5 * k.h and P[-1, rig.sk.ix("chest"), 1] < 0.5 * P[0, rig.sk.ix("chest"), 1]
        assert abs(skin.low(P[-1:], Qw[-1:], np.ones(len(skin.V), bool))[0]) < 0.01 * k.h
        late = np.linalg.norm(np.diff(P[-4:, rig.sk.ix("chest")], axis=0), axis=1).max()
        assert late < 0.005 * k.h, "it lies still by the end"
    else:
        idle = MO.idle(rig)
        for e in (0, -1):
            assert np.degrees(Q.angle(Q.mul(Q.inv(idle.local[0]), k.turned[e]))).max() < 1e-3 and np.linalg.norm(k.hips_t[e] - idle.hips_t[0]) < 1e-6 * k.h


def test_the_tail_is_never_bent_further_than_it_may(made):
    """Lifted off the ground it is turned near its root: bent at its third bone, a horse's stood up like a hook."""
    rig, _, _, k, *_ = made
    assert all(np.degrees(Q.angle(k.turned[:, j])).max() < most + 0.01 for j, most in zip(rig.sk.chains["tail"], MV.RAISED))
    assert MV.RAISED[2] <= 20 and MV.RAISED[3] <= 20


def test_a_tail_down_to_the_ground_stays_off_it_and_is_not_bent_further():
    with tempfile.TemporaryDirectory() as t:
        m, _ = M.load(QD.make(Path(t) / "q.glb"))
    b = B.read(m, "a horse")
    sk = SK.build(b)
    top = sk.pos[sk.ix("tail_1")]
    for i, j in enumerate(sk.chains["tail"]):                   # hung from its root to just over the ground
        sk.pos[j], sk.tip[j] = (top * [1, 1 - 0.24 * k, 1] - [0, 0, 0.01 * k] for k in (i, i + 1))
    skin = MV.Skin(sk)
    rig = MO.Rig(sk, 1.6 / m.height, {leg: 0.0 for leg in sk.legs}, 1.0)
    g = MV.gallop_of(rig, skin, "unguligrade")
    lifted = 0
    for name in MV.MOVES["unguligrade"]:
        k = MV.made(rig, skin, "unguligrade", name, g)
        turn = [np.degrees(Q.angle(k.turned[:, j])).max() for j in sk.chains["tail"]]
        assert all(a < most + 0.01 for a, most in zip(turn, MV.RAISED)), (name, turn)
        assert skin.low(*MO.fk(sk, k.turned, k.hips_t), skin.part["tail"]).min() > -0.01 * k.h, name
        lifted = max(lifted, turn[0])
    assert lifted > MV.TAIL[0], "nothing had to be lifted: the test shows nothing"


def test_the_attacks_and_the_flinch_move_the_head(gallops):
    """An animal that only stands passes every other test of a standing move."""
    for plan, real, name in (("digitigrade", 0.4, "Attack"), ("digitigrade", 0.4, "Hurt"), ("unguligrade", 1.9, "Attack"), ("unguligrade", 1.9, "Hurt")):
        rig, skin, _ = gallops[plan, real]
        sk, k = rig.sk, MV.made(rig, skin, plan, name)
        P, Qw = MO.fk(sk, k.turned, k.hips_t)
        j = sk.ix("head")
        nose = P[:, j] + Q.rot(Qw[:, j], sk.tip[j] - sk.pos[j]) - sk.tip[j]
        jaw = np.degrees(Q.angle(k.turned[:, sk.ix("jaw")])).max() if "jaw" in sk.names else None
        assert np.linalg.norm(nose, axis=1).max() > 0.12 * k.h, name
        if name == "Attack" and plan == "digitigrade":                                     # back, then forward past where it stands; the mouth hardly opens
            snap = nose[: k.F // 2, 2]
            assert snap[: snap.argmax()].min() < -0.05 * k.h and snap.max() > 0.12 * k.h
            assert jaw is None or 5 < jaw < 10
        if name == "Attack" and plan == "unguligrade":                                  # down, then up past where it stands
            low = nose[:, 1].argmin()
            assert nose[low, 1] < -0.2 * k.h and nose[low:, 1].max() > 0.05 * k.h


def test_a_kick_is_thrown_from_the_fore_feet(gallops):
    """Holding the whole body up, not the rump, left the animal hanging in the air through its kick."""
    rig, skin, _ = gallops["unguligrade", 1.9]
    k = MV.made(rig, skin, "unguligrade", "Attack_2")
    P, Qw = MO.fk(rig.sk, k.turned, k.hips_t)
    low = {leg: skin.low(P, Qw, f) for leg, f in skin.foot.items()}
    top = int(np.maximum(low["back_l"], low["back_r"]).argmax())
    assert min(low["front_l"][top], low["front_r"][top]) < 0.01 * k.h and max(low["back_l"][top], low["back_r"][top]) > 0.5 * k.h
    assert (np.min(list(low.values()), 0) > 0.02 * k.h).sum() <= 0.3 * k.F      # the source's own hop, no longer


def test_the_left_hind_foot_lands_when_the_gallop_says(gallops):
    for (plan, _), (rig, skin, g) in gallops.items():
        low = skin.low(*MO.fk(rig.sk, g.turned, g.hips_t), skin.foot["back_l"])[:-1]
        down = low < 0.004 * g.h
        first = [k for k in range(g.F) if down[k] and not down[k - 1]]
        assert first == [round(MV.clip_of(g, plan).extras["left_hind_lands_s"] * MV.FPS)], plan


def test_the_jump_goes_on_at_the_gallops_own_pace(gallops):
    """Its first keys, and its last, are the gallop's: a pose that meets at another speed still jerks."""
    for (plan, _), (rig, skin, g) in gallops.items():
        k = MV.made(rig, skin, plan, "Jump", g)
        for e, off in ((1, 1.0), (-2, 6.0)):
            assert np.degrees(Q.angle(Q.mul(Q.inv(g.turned[e]), k.turned[e]))).max() < off, (plan, e)


def test_a_jump_is_pushed_off_from_the_ground(gallops):
    """The hind feet are down before the hips are at their lowest, and stay until they rise."""
    for (plan, _), (rig, skin, g) in gallops.items():
        k = MV.made(rig, skin, plan, "Jump", g)
        y = k.hips_t[:, 1]
        low = int(y[:y.argmax()].argmin())
        assert k.on["back_l"][low] or k.on["back_r"][low], plan


def test_an_animal_that_carries_its_head_low_does_not_dive(gallops):
    rig, skin, g = gallops["unguligrade", 1.9]
    dips = {}
    for hangs in (1.0, 0.6):
        low = MV.Skin.__new__(MV.Skin)
        low.__dict__.update(skin.__dict__, V=skin.V.copy())
        head = low.part["head"]
        low.V[head, 1] = np.maximum(low.V[head, 1], hangs * rig.hip_h)
        low.V[np.flatnonzero(head)[0], 1] = hangs * rig.hip_h
        k = MV.Move(rig, low, "unguligrade", "Jump", 1.4, g.v, g)
        dips[hangs] = np.arctan2(-Q.rot(k.turns["hips"], MO.Z)[:, 1], Q.rot(k.turns["hips"], MO.Z)[:, 2]).max()
    assert dips[0.6] == pytest.approx(0.5 * dips[1.0], rel=0.02)


def test_a_joint_folded_too_far_is_told(gallops, monkeypatch):
    rig, skin, g = gallops["unguligrade", 1.9]
    assert not [n for n in g.told() if "folded" in n]
    monkeypatch.setitem(CK.MOVES, "run", dict(down=0.1, folds=(20, 20)))
    assert any("front_foot_l by" in n and "folded further" in n for n in g.told())


def test_the_kick_throws_the_hind_feet_up_behind(gallops):
    rig, skin, g = gallops["unguligrade", 1.9]
    k = MV.made(rig, skin, "unguligrade", "Attack_2")
    P, _ = MO.fk(rig.sk, k.turned, k.hips_t)
    for s in "lr":
        toe = P[:, rig.sk.ix(f"back_toe_{s}")]
        assert toe[:, 1].max() > 0.3 * k.h and toe[:, 2].min() < toe[0, 2] - 0.3 * k.h


def test_an_animal_is_offered_what_suits_it(gallops):
    paws, hooves = (set(MV.offered(p)) for p in ("digitigrade", "unguligrade"))
    assert "Attack" in paws and hooves - paws == {"Attack_2"} and not paws - hooves      # one name for what both can do, whatever it looks like
    assert CK.folds_allowed("attack", "unguligrade")[0] < CK.folds_allowed("attack", "digitigrade")[0]
    rig, skin, _ = gallops["digitigrade", 0.4]
    with pytest.raises(ValueError, match="no move Attack_2 for this animal: it has Run"):
        MV.made(rig, skin, "digitigrade", "Attack_2")


# ---- what a game reads

def test_when_to_change_gait(animal):
    """Up at a higher speed than down again, each gait's in the order walk, trot, gallop; one with paws runs sooner for its size."""
    m, sk, sole, _ = animal
    for real in (0.4, 1.9):
        run = {}
        for plan in MV.MOVES:
            rig = MO.Rig(sk, real / m.height, sole, 1.0)
            w, t, g = (MO.change_speeds(rig, plan, x) for x in MO.ORDER)
            assert set(w) == {"change_up_m_per_s"} and set(g) == {"change_down_m_per_s"}
            assert t["change_down_m_per_s"] < w["change_up_m_per_s"] < g["change_down_m_per_s"] < t["change_up_m_per_s"]
            real_speed = w["change_up_m_per_s"] * rig.scale
            assert abs(real_speed ** 2 / (MO.G * rig.hip_h * rig.scale) - 0.35) < 0.002
            run[plan] = t["change_up_m_per_s"]
        assert run["digitigrade"] < 0.75 * run["unguligrade"]


def test_the_gaits_carry_them_and_keep_their_keys(animal):
    """The accepted walk and trot: only words are added."""
    m, sk, sole, _ = animal
    for plan in MV.MOVES:
        rig = MO.Rig(sk, 0.7 / m.height, sole, 1.0)
        for make, gait in ((lambda: WK.walk(rig, plan=plan), "walk"), (lambda: TR.trot(rig, plan), "trot")):
            now = make()
            with pytest.MonkeyPatch.context() as mp:
                mp.setattr(MO, "change_speeds", lambda *a: {})
                was = make()
            assert was.local.tobytes() == now.local.tobytes() and was.hips_t.tobytes() == now.hips_t.tobytes()
            assert {k: v for k, v in now.extras.items() if k not in was.extras} == MO.change_speeds(rig, plan, gait)


def test_a_clip_says_what_a_game_needs(gallops):
    rig, skin, g = gallops["unguligrade", 1.9]
    c = CL.keyed(rig.sk, MV.clip_of(g, "unguligrade"))
    assert c["loop"] is True and c["gait"] == "gallop" and c["move"] == "run" and c["locomotion"] == "in_place"
    assert abs(c["speed_m_per_s"] - MV.STRIDE * rig.hip_h / c["seconds"]) < 1e-3 and "change_down_m_per_s" in c and "change_up_m_per_s" not in c
    f = CL.keyed(rig.sk, MV.clip_of(MV.made(rig, skin, "unguligrade", "Hurt"), "unguligrade", "Ouch"))
    assert f["name"] == "Ouch" and f["loop"] is False and f["move"] == "hurt" and f["locomotion"] == "stationary" and "gait" not in f


def test_eat_shares_the_bend_out(animal):
    """The neck folded a hundred degrees at one joint and wrung the throat."""
    m, sk, sole, _ = animal
    x, nose, target = MO.graze_pose(MO.Rig(sk, 1.0, sole, 1.0), sk.tip[sk.ix("head")])
    assert np.degrees(x[2]) <= 70.01 and np.linalg.norm(nose - target) < 0.06 * MO.Rig(sk, 1.0, sole, 1.0).hip_h
    assert np.degrees(x[3]) > 15


def test_idle_and_eat_close_and_keep_their_feet(animal):
    m, sk, sole, W = animal
    rig, skin = MO.Rig(sk, 1.0, sole, 1.0), MV.Skin(sk, m.V, W)
    for name in MV.OWN:
        c = MV.own(rig, skin, name, sk.tip[sk.ix("head")])
        P, Qw = MO.fk(sk, c.local, c.hips_t)
        assert np.degrees(Q.angle(Q.mul(Q.inv(c.local[0]), c.local[-1]))).max() < 1e-3
        assert skin.low(P, Qw, np.ones(len(skin.V), bool)).min() > -0.006 * rig.hip_h
        for L in rig.legs.values():
            assert np.linalg.norm(np.ptp(P[:, L["chain"][3]], axis=0)) < 0.01 * rig.hip_h


def test_the_motion_data_is_small_and_whole():
    for p in MV.DATA.glob("*.json"):
        d = json.loads(p.read_text())
        assert p.stat().st_size < 60_000 and set(d["moves"]) == set(MV.MOVES["unguligrade" if d["plan"] == "hoof" else "digitigrade"])
        assert "/Users" not in p.read_text()
    assert {p.stem for p in MV.DATA.glob("*.json")} == set(MV.SOURCE.values())
