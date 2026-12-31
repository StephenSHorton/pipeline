"""The `walk` command on the made-up four-legged animal, through the worker: even steps, paws still on the ground, the
back's bend, the speed in the saved file, and what it refuses."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import check as CK  # noqa: E402
import clips as CL  # noqa: E402
import motion as MO  # noqa: E402
import muscle_geom as G  # noqa: E402
import pack  # noqa: E402
import quat as Q  # noqa: E402
import rigging as RG  # noqa: E402
import textured as TX  # noqa: E402
import trot as TR  # noqa: E402
import walk as WK  # noqa: E402
from driver import Worker  # noqa: E402
from glb import GLB  # noqa: E402
from model import Model  # noqa: E402


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return TX.master(tmp_path_factory.mktemp("made"))


def rigged(made: Path, d: Path, stem: str) -> Worker:
    w = Worker(d / stem / "edits" / "s")
    w.ok("open", master=str(made / "master.glb"), asset_json=str(made / "asset.json"), stem=stem, kind="animal", height_m=0.7)
    w.ok("rig_auto")
    w.ok("skin_auto")
    return w


@pytest.fixture(scope="module")
def walked(made, tmp_path_factory):
    w = rigged(made, tmp_path_factory.mktemp("walk"), "dog")
    return w, w.ok("walk")


def bones(w: Worker, clip: str = "Walk"):
    m = Model.load(w.session / "model")
    sk = RG._skeleton(m)
    c = CL.clip_of(m, clip)
    _, rot, trans = CL.sample(m, c)
    return m, sk, c, CL.world(m, rot, trans)[0]


def test_the_two_sides_step_alike_half_a_cycle_apart(walked):
    _, sk, _, P = bones(walked[0])
    P = P[:-1]
    assert len(P) % 4 == 0, "every landing falls on a key"
    for n in ("front_toe", "back_toe", "front_lower", "back_shin"):
        a = P[:, sk.ix(n + "_l")]
        b = np.roll(P[:, sk.ix(n + "_r")], -len(P) // 2, 0) * [-1, 1, 1]
        gap = np.linalg.norm((a - a.mean(0)) - (b - b.mean(0)), axis=1).max()
        assert gap < 0.01, (n, gap)
        assert np.ptp(a[:, 2]) > 0.05, f"{n} swings"


def test_a_paw_that_is_down_stays_on_its_spot_and_none_drops(walked):
    w, r = walked
    _, sk, c, P = bones(w)
    F = len(P) - 1
    t = np.arange(F + 1) / c["fps"]
    for leg in sk.legs:
        toe = P[:, sk.legs[leg][3]].copy()
        toe[:, 2] += c["speed_m_per_s"] * t
        u = np.round((np.arange(F + 1) / F - MO.GAITS["Walk"]["phase"][leg]) % 1.0, 9) % 1.0
        st = u < WK.DUTY[leg.split("_")[0]]
        both = st[:-1] & st[1:] & (np.diff(u) > 0)
        step = np.linalg.norm(np.diff(toe, axis=0), axis=1)
        assert step[both].max() < 2e-4, (leg, step[both].max())
        fall = -np.diff(toe[:, 1]).min()
        assert fall < 0.35 * np.ptp(toe[:, 1]), f"{leg} comes down over several frames, not in one"
    rows = {x["check"]: x for x in w.ok("check_motion", clip="Walk")["rows"]}
    assert not [x for x in rows.values() if x["status"] == "fail"], rows
    assert all(rows[f"foot_{leg}"]["status"] == "ok" for leg in sk.legs), rows


def test_check_motion_names_a_single_ruined_triangle(walked, tmp_path):
    """A body all of one bone, but for one spot that follows a paw a little: no edge gets long, but a triangle collapses."""
    m = Model.load(walked[0].session / "model")
    c, t = CL.clip_of(m, "Walk"), m.topo()
    V, T, H = t["V"], t["T"], np.ptp(t["V"][:, 1])
    first = np.zeros(len(V), int)
    first[t["corner_of"][::-1]] = np.arange(len(m.P))[::-1]
    times = CL.frame_times(c)
    names = [b["name"] for b in m.bones]
    chest, toe = (np.tile(np.eye(len(names))[names.index(n)], (len(m.P), 1)) for n in ("chest", "front_toe_l"))
    Pw, Qw = CL.world(m, *CL.sample(m, c, times)[1:])
    X, paw = (CL.skin(m, Pw, Qw, W=W)[:, first] for W in (chest, toe))

    def spoiled():
        """(a spot, how much of the paw it takes)"""
        for v in range(len(V)):
            ring = T[(T == v).any(1)]
            e = ring[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
            for f in (0.02, 0.05, 0.1, 0.2, 0.3):
                Y = X.copy()
                Y[:, v] = (1 - f) * X[:, v] + f * paw[:, v]
                long = (np.linalg.norm(Y[:, e[:, 0]] - Y[:, e[:, 1]], axis=2) / np.linalg.norm(V[e[:, 0]] - V[e[:, 1]], axis=1)).max()
                if long < 1.5 and len(G.ruined(V, ring, Y, H)[0]):
                    return v, f
    v, f = spoiled()
    here = (t["corner_of"] == v)[:, None]
    said = []
    for W in (chest, np.where(here, (1 - f) * chest + f * toe, chest)):
        m.W = W
        path = tmp_path / "one.glb"
        path.write_bytes(pack.glb_bytes(m, ["Walk"]))
        said.append(CK.check(path)["clips"]["Walk"])
    was, now = said
    assert now["ruined"] > was["ruined"] == 0 and now["stretch_max"] < CK.STRETCH and now["ruined_at"] == "chest", now
    assert f"{now['ruined']} go under 0.35x or over 2x" in CK.ruined_words(now) and "go under" not in CK.ruined_words(was)
    row = {x["check"]: x for x in walked[0].ok("check_motion", clip="Walk")["rows"]}["triangles"]
    assert row["value"] > 0 and row["status"] == "warn", "the plain skin of this animal has some"


def test_the_back_bends_the_same_on_every_step(walked):
    _, sk, _, P = bones(walked[0])
    b = np.degrees(WK.back_bend(P[:-1], sk.ix))
    h = len(b) // 2
    assert np.ptp(b) == pytest.approx(7, abs=0.2)
    assert np.allclose(b[:h], b[h:], atol=0.05)


def test_hooves_get_a_stiffer_back_and_back_bend_sets_it(made, tmp_path):
    w = rigged(made, tmp_path, "horse")
    r = w.ok("walk")
    assert r["plan"] == "unguligrade" and r["back_bend_degrees"] == 3
    r = w.ok("walk", back_bend=10)
    assert r["clips"] == ["Walk"], "made again: it replaces its clip"
    _, sk, _, P = bones(w)
    assert np.degrees(np.ptp(WK.back_bend(P, sk.ix))) == pytest.approx(10, abs=0.3)
    w.ok("walk", name="Stiff", back_bend=0)
    _, sk, _, P = bones(w, "Stiff")
    assert np.degrees(np.ptp(WK.back_bend(P, sk.ix))) < 0.1


def test_the_saved_file_says_how_fast_it_walks(walked, tmp_path):
    w, r = walked
    w.ok("clip", name="Still", seconds=1, loop=True)
    w.ok("keys", clip="Still", bone="head", channel="rx", keys=[[0, 0], [0.5, 5], [1, 0]])
    w.ok("save", dir=str(tmp_path / "out"))
    ex = {a["name"]: a["extras"] for a in GLB.load(tmp_path / "out" / "master.glb").J["animations"]}
    assert ex["Walk"]["locomotion"] == "in_place" and ex["Walk"]["loop"]
    assert ex["Walk"]["speed_m_per_s"] == pytest.approx(r["stride_m"] / r["period_s"], rel=0.01) and ex["Walk"]["speed_m_per_s"] > 0
    assert ex["Still"]["locomotion"] == "stationary" and ex["Still"]["speed_m_per_s"] == 0


def skeleton(made, d):
    w = rigged(made, d, "dog")
    m = Model.load(w.session / "model")
    return w, m, RG._skeleton(m)


def test_uneven_feet_in_the_model_still_step_alike(made, tmp_path):
    """A generator stands one hind foot further back, at another angle: both paws still take the same places, and both
    thighs swing alike (a foot's own turn may differ by the little its other bone lengths ask for)."""
    _, m, sk = skeleton(made, tmp_path)
    ft, toe = sk.ix("back_foot_l"), sk.ix("back_toe_l")
    sk.pos[ft] += [0, 0, -0.015]
    sk.pos[toe] += [0, 0, -0.035]
    sk.tip[toe] += [0, 0, -0.035]
    c = WK.walk(MO.Rig(sk, 1.0, {}, 1.0))
    P, _ = MO.fk(sk, c.local[:-1], c.hips_t[:-1])
    h = len(P) // 2
    z = {s: P[:, sk.ix(f"back_toe_{s}"), 2] for s in "lr"}
    assert np.allclose(z["l"], np.roll(z["r"], -h), atol=0.002)
    lean = {s: np.degrees(np.arctan2(*(P[:, sk.ix(f"back_foot_{s}")] - P[:, sk.ix(f"back_toe_{s}")])[:, [2, 1]].T)) for s in "lr"}
    assert np.allclose(lean["l"], np.roll(lean["r"], -h), atol=3)
    thigh = {s: thigh_of(sk, P, s) for s in "lr"}
    assert np.allclose(thigh["l"], np.roll(thigh["r"], -h), atol=2.5)


def test_footfalls_heel_sway_and_timing(made, tmp_path):
    _, m, sk = skeleton(made, tmp_path)
    c = WK.walk(MO.Rig(sk, 1.0, {}, 1.0))
    F = len(c.local) - 1
    lands = {leg: [k / F for k in range(F) if on[k] and not on[(k - 1) % F]] for leg, on in c.planted.items()}
    assert lands == {"back_l": [0.0], "front_l": [0.25], "back_r": [0.5], "front_r": [0.75]}, "left hind, left fore, right hind, right fore"
    P, Qw = MO.fk(sk, c.local, c.hips_t)
    heel = P[:, sk.ix("back_foot_l")] - P[:, sk.ix("back_toe_l")]
    lean = np.degrees(np.arctan2(heel[:, 2], heel[:, 1]))
    end = int(0.56 * F)
    assert lean[end] - lean[int(0.2 * F)] > 15, "the heel comes up while the toe is still down"
    x = P[:, sk.ix("hips"), 0]
    assert np.ptp(x) == pytest.approx(2 * WK.SWAY[0] * c.info["hip_height_m"], rel=0.05)
    big = WK.walk(MO.Rig(sk, 4.0, {}, 1.0))
    assert big.info["period_s"] == pytest.approx(2 * c.info["period_s"], rel=0.1), "four times the height: half the step rate"
    turn = lambda k: np.ptp(WK.walk(MO.Rig(sk, 1.0, {}, 1.0), tail=k).local[:, sk.ix("tail_1"), 0])
    assert turn(WK.HANGING) == pytest.approx(WK.HANGING * turn(1.0), rel=0.05), "a hanging tail sways less"


def thigh_of(sk, P, side="l"):
    """The thigh's lean in degrees, + with the knee ahead of the hip."""
    d = P[:, sk.ix(f"back_shin_{side}")] - P[:, sk.ix(f"back_thigh_{side}")]
    return np.degrees(np.arctan2(d[:, 2], -d[:, 1]))


def made_gait(sk, gait, plan):
    rig = MO.Rig(sk, 1.0, {}, 1.0)
    c = WK.walk(rig, plan=plan) if gait == "Walk" else TR.trot(rig, plan)
    return rig, c, MO.fk(sk, c.local, c.hips_t)[0]


def test_a_hooved_animal_brings_its_thigh_less_far_forward(made, tmp_path):
    """Less into the belly than a dog's, over a smaller swing, and with the body carried higher."""
    _, m, sk = skeleton(made, tmp_path)
    a, h = (thigh_of(sk, made_gait(sk, "Walk", p)[2]) for p in ("digitigrade", "unguligrade"))
    # by 2 degrees on these straight posts, by 6 to 9 on a real dog and horse: the hock kept open to land asks more of it
    assert h.max() < a.max() - 1.5 and np.ptp(h) < np.ptp(a) - 8
    assert np.ptp(h) > 20, "and it is still seen to swing"
    assert WK.CARRY["unguligrade"]["sink"] < WK.CARRY["digitigrade"]["sink"]


@pytest.mark.parametrize("gait,off", [("Walk", 5), ("Trot", 12)])
def test_the_thigh_swings_as_published(made, tmp_path, gait, off):
    """The hind leg is led by the thigh: over the swing it comes forward with the published curve and is most forward as
    the paw is about to land, not half way there; the paw's path stays what the gait made it. (These legs stand like posts: at the very end of the reach the thigh
    has to give way.)"""
    _, m, sk = skeleton(made, tmp_path)
    rig, c, P = made_gait(sk, gait, "digitigrade")
    F = len(P) - 1
    duty = (WK if gait == "Walk" else TR).DUTY["back"]
    lean = thigh_of(sk, P)
    u, down, sw = MO.cycle(gait, "back_l", F, duty)
    want = np.degrees(MO.thigh_lean(rig, "back_l", F, gait, duty, "digitigrade"))
    assert np.abs(lean - want)[(sw > 0.35) & (sw < 0.8)].max() < off
    assert sw[np.argmax(lean)] > 0.64 or down[np.argmax(lean)]
    toe = P[:, sk.ix("back_toe_l")][down & (u < duty * 0.7)]
    assert np.ptp(toe[:, 1]) < 1e-3, "a paw that is down stays down"


def corner(a, b, c):
    a, c = a - b, c - b
    return np.degrees(np.arccos((a * c).sum(1) / np.linalg.norm(a, axis=1) / np.linalg.norm(c, axis=1)))


@pytest.mark.parametrize("gait", ["Walk", "Trot"])
def test_a_hoof_lands_on_an_open_hock(made, tmp_path, gait):
    """As it lands and while it bears weight the hock keeps to a walking horse's range (134 to 170; the trot lets it give a
    little more), so the hoof is not reached far ahead of a folded hock."""
    _, m, sk = skeleton(made, tmp_path)
    for z in "lr":                       # this animal stands on posts: give it a hind leg with an angle to fold
        sk.pos[sk.ix(f"back_foot_{z}")][2] -= 0.06
        sk.tip[sk.ix(f"back_shin_{z}")][2] -= 0.06
    _, c, P = made_gait(sk, gait, "unguligrade")
    duty = (WK if gait == "Walk" else TR).DUTY["back"]
    for z in "lr":
        a = corner(*(P[:, sk.ix(f"back_{x}_{z}")] for x in ("shin", "foot", "toe")))
        u, down, sw = MO.cycle(gait, f"back_{z}", len(P) - 1, duty)
        assert a[(down & (u < 0.7 * duty)) | (sw > 0.9)].min() > (134 if gait == "Walk" else 122), (z, a.round())


@pytest.mark.parametrize("plan", ["digitigrade", "unguligrade"])
def test_a_fore_leg_lands_and_bears_on_a_straight_wrist(made, tmp_path, plan):
    """The wrist keeps its standing bend from landing until the heel comes up, and folds to swing through; the upper arm still
    swings, and nothing snaps between two keys."""
    _, m, sk = skeleton(made, tmp_path)
    _, c, P = made_gait(sk, "Walk", plan)
    lean = lambda p, a, b: np.degrees(np.arctan2(p[..., sk.ix(b), 2] - p[..., sk.ix(a), 2], p[..., sk.ix(a), 1] - p[..., sk.ix(b), 1]))
    for z in "lr":
        up, lo, ft, toe = (f"front_{n}_{z}" for n in ("upper", "lower", "foot", "toe"))
        bend = lambda p: lean(p, lo, ft) - lean(p, ft, toe)
        fold = bend(P) - bend(sk.pos)
        u, down, sw = MO.cycle("Walk", f"front_{z}", len(P) - 1, WK.DUTY["front"])
        assert np.abs(fold[down & (u < 0.55 * WK.DUTY["front"])]).max() < 4, (z, fold.round())
        assert fold.max() > 35 and 0.1 < sw[np.argmax(fold)] < 0.7, (z, fold.round())
        assert np.ptp(lean(P, up, lo)) > 35, "the upper arm is not held stiff"
        assert np.abs(np.diff(fold, 2)).max() < 14, (z, fold.round())


@pytest.mark.parametrize("gait,most", [("Walk", 22), ("Trot", 27)])
def test_the_shoulder_blade_turns_as_far_as_a_real_one(made, tmp_path, gait, most):
    _, m, sk = skeleton(made, tmp_path)
    _, c, P = made_gait(sk, gait, "digitigrade")
    d = P[:, sk.ix("front_upper_l")] - P[:, sk.ix("front_shoulder_l")]
    assert 12 < np.ptp(np.degrees(np.arctan2(d[:, 2], -d[:, 1]))) < most


@pytest.mark.parametrize("plan", ["digitigrade", "unguligrade"])
def test_a_swinging_paw_clears_the_ground(made, tmp_path, plan):
    """Its toe joint and its toe's tip both, through the middle of the swing, by 3% of hip height or more."""
    _, m, sk = skeleton(made, tmp_path)
    rig, c, _ = made_gait(sk, "Walk", plan)
    P, Qw = MO.fk(sk, c.local, c.hips_t)
    for leg, ch in sk.legs.items():
        j = ch[3]
        tip = P[:, j] + Q.rot(Qw[:, j], np.broadcast_to(sk.tip[j] - sk.pos[j], (len(P), 3)))
        _, _, sw = MO.cycle("Walk", leg, len(P) - 1, WK.DUTY[leg.split("_")[0]])
        mid = (sw > 0.25) & (sw < 0.75)
        up = np.minimum(P[mid, j, 1] - sk.pos[j][1], tip[mid, 1] - sk.tip[j][1])
        assert up.min() > 0.03 * rig.hip_h, (leg, up.min() / rig.hip_h)


def test_a_high_paw_keeps_the_stride_and_is_named(made, tmp_path):
    """One fore leg stands 6% of the height up: the walk does not shrink to a shuffle, and the answer says so."""
    _, m, sk = skeleton(made, tmp_path)
    up = 0.045
    for n in ("front_upper_l", "front_lower_l", "front_foot_l", "front_toe_l"):
        j = sk.ix(n)
        f = (sk.pos[sk.ix("front_upper_l")][1] - sk.pos[j][1]) / sk.pos[sk.ix("front_upper_l")][1]
        sk.pos[j] += [0, up * f, 0]
    sk.tip[sk.ix("front_toe_l")] += [0, up, 0]
    sole = {"front_l": up, "front_r": 0.0, "back_l": 0.0, "back_r": 0.0}
    assert WK.walk(MO.Rig(sk, 1.0, sole, 1.0)).info["stride_cut"] < WK.SHUFFLE, "the case this is about"
    c = WK.fitted(sk, 1.0, sole, 7.0, 1.0)
    assert c.info["stride_cut"] >= WK.SHUFFLE
    assert len(c.info["notes"]) == 1 and c.info["notes"][0].startswith("front_l stands high")


def test_a_leg_asked_too_far_is_named():
    """The bones of a leg in the wrong place: the answer says which leg, and says nothing of legs that reach."""
    clip = lambda reach: MO.Clip("Trot", 60, None, None, {}, {}, dict(hip_height_m=1.0, stride_cut=1.0, max_reach=reach))
    said = WK.settled(lambda s: clip({"front_l": 0.98, "back_l": 1.018}), {}, 0.7).info["notes"]
    assert len(said) == 1 and said[0].startswith("back_l would have to be longer") and "101.8%" in said[0]
    assert WK.settled(lambda s: clip({"front_l": 0.98, "back_l": 1.002}), {}, 0.7).info["notes"] == []


def test_a_bone_added_by_hand(made, tmp_path):
    """In the trunk it changes nothing; inside a leg, or above the hips, it is refused by name."""
    w, _, _ = skeleton(made, tmp_path)
    plain = w.ok("walk")
    assert plain["notes"] == []
    w.ok("bone_add", name="mid", parent="spine_2", head=[0, 0.4, 0.1], tail=[0, 0.4, 0.15])
    w.ok("bone_set", name="chest", parent="mid")
    r = w.ok("walk")
    assert r["max_reach"] == plain["max_reach"] and r["stride_m"] == plain["stride_m"]
    rows = {x["check"]: x for x in w.ok("check_motion", clip="Walk")["rows"]}
    assert all(rows[f"foot_{leg}"]["status"] == "ok" for leg in ("front_l", "front_r", "back_l", "back_r")), rows
    w.ok("bone_add", name="extra", parent="front_upper_l", head=[0.07, 0.15, 0.2], tail=[0.07, 0.1, 0.2])
    w.ok("bone_set", name="front_lower_l", parent="extra")
    assert "front_lower_l to hang from front_upper_l" in w.ask("walk")["error"]


def test_check_motion_warns_of_a_gait_that_slides(made, tmp_path):
    w, _, _ = skeleton(made, tmp_path)
    w.ok("walk")
    m = Model.load(w.session / "model")
    m.clips[0]["speed_m_per_s"] *= 1.5
    m.write(w.session / "model")
    w.ok("load")
    rows = {x["check"]: x for x in w.ok("check_motion", clip="Walk")["rows"]}
    assert all(rows[f"foot_{leg}"]["status"] == "warn" for leg in ("front_l", "front_r", "back_l", "back_r")), rows


def test_what_walk_refuses(made, tmp_path):
    w = Worker(tmp_path / "dog" / "edits" / "s")
    w.ok("open", master=str(made / "master.glb"), asset_json=str(made / "asset.json"), stem="dog", kind="animal", height_m=0.7)
    assert "rig_auto and skin_auto first" in w.ask("walk")["error"]
    w.ok("rig_auto")
    assert "skin_auto first" in w.ask("walk")["error"]
    w.ok("skin_auto")
    assert "0 to 15" in w.ask("walk", back_bend=40)["error"]
    assert "not a clip name" in w.ask("walk", name="a b")["error"]
