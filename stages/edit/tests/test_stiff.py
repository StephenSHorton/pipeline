"""Stiff parts that turn on joints (stiff.py, sweep.py and two_legs.py, D70), on the made-up robot of robot.py: every part is a closed solid on
one bone, its ends are painted as its own skin is, joints turn as far as was asked before anything touches, and it saves and exports."""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import paths  # noqa: E402,F401
import clips as CL  # noqa: E402
import paint as PT  # noqa: E402
import robot  # noqa: E402
import stiff as ST  # noqa: E402
import sweep as SW  # noqa: E402
from driver import ROOT, Worker, check_master  # noqa: E402
from model import Model, Refused  # noqa: E402


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> Path:
    return robot.master(tmp_path_factory.mktemp("stiff"))


def begin(made: Path, folder: Path) -> Worker:
    w = Worker(folder / "robot/edits/s")
    w.ok("open", master=str(made / "master.glb"), asset_json=str(made / "asset.json"), stem="robot", kind="character", height_m=2.0)
    robot.rig(w)
    return w


@pytest.fixture(scope="module")
def done(made, tmp_path_factory):
    """(the model before, the model after, stiff's answer, the running worker)."""
    w = begin(made, tmp_path_factory.mktemp("done"))
    before = Model.load(w.session / "model")
    res = w.ok("stiff")
    yield before, Model.load(w.session / "model"), res, w
    w.close()


@pytest.fixture(scope="module")
def wide(made, tmp_path_factory):
    """Cut for a joint that turns 40 degrees clear: (the model, the running worker)."""
    w = begin(made, tmp_path_factory.mktemp("wide"))
    w.ok("stiff", swing=40)
    yield Model.load(w.session / "model"), w
    w.close()


def closed(tri) -> bool:
    ids = np.unique(np.round(tri.reshape(-1, 3), 6), axis=0, return_inverse=True)[1].ravel().reshape(-1, 3)
    c = Counter((int(t[i]), int(t[(i + 1) % 3])) for t in ids for i in range(3))
    return all(c[(b, a)] == n for (a, b), n in c.items())


def test_every_part_is_a_closed_solid_on_one_bone(done):
    _, m, res, _ = done
    assert sorted(p["bone"] for p in res["parts"]) == sorted(["torso", *robot.JOINTS]) and not res["left_out"]
    assert set(np.unique(m.W)) == {0.0, 1.0} and (m.W.sum(1) == 1).all()
    who = m.W.argmax(1)[m.F]
    assert (who == who[:, :1]).all()
    for j in np.unique(who):
        assert closed(m.P[m.F[who[:, 0] == j]]), m.bone_names()[j]
        assert (m.sel[m.bone_names()[j]]["tris"] == (who[:, 0] == j)).all()


def test_a_part_keeps_its_skin_as_it_was(done):
    """Away from the joints the skin's corners, texture points and texels are the opened model's."""
    before, m, res, _ = done
    was = {tuple(r) for r in np.round(np.c_[before.P, before.A["TEXCOORD_0"], before.A["NORMAL"]], 6).tolist()}
    skin = m.F[~m.sel["joint_ends"]["tris"]].ravel()
    kept = np.array([tuple(r) in was for r in np.round(np.c_[m.P, m.A["TEXCOORD_0"], m.A["NORMAL"]][skin], 6).tolist()])
    assert kept.mean() > 0.85
    on = PT.touched_mask(before)
    ends = np.zeros(len(m.F), bool) | m.sel["joint_ends"]["tris"]
    fp = PT.footprints(m)
    mine, skins = (np.zeros(on.size, bool) for _ in range(2))
    mine[fp["idx"][ends[fp["tri"]]]] = True
    skins[fp["idx"][~ends[fp["tri"]]]] = True
    assert not (mine & skins).any()                     # the ends have texels of their own
    for k, v in before.tex.items():
        assert (m.tex[k].reshape(-1, 4)[skins] == v.reshape(-1, 4)[skins]).all(), k


def test_the_ends_are_painted_from_their_own_part(made, tmp_path):
    """One arm red before the cut: the red comes up to the joint on that part's end and on nothing else's."""
    w = begin(made, tmp_path)
    w.ok("select", name="arm", where={"box": {"min": [0.36, 0, -1], "max": [1, 2, 1]}})
    w.ok("paint", select="arm", colour=[200, 20, 20])
    w.ok("stiff", swing=40)
    m = Model.load(w.session / "model")
    w.close()
    X = PT.texels(m)
    red = X["rgb"][:, 0] > 2 * X["rgb"][:, 1]
    ends = m.sel["joint_ends"]["tris"][X["tri"]]
    of = lambda b: ends & m.sel[b]["tris"][X["tri"]]
    assert red[of("forearm_l")].mean() > 0.95
    assert red[of("forearm_r")].mean() == red[of("torso")].mean() == 0
    near = m.tex["occlusion"][X["ij"][:, 0], X["ij"][:, 1], 0]
    assert near[ends].min() < 130 and near[~ends].min() == 255      # darker towards the joint


def test_joints_turn_as_far_as_asked_and_no_gap_opens(wide):
    m, w = wide
    got = {j["joint"]: j for j in w.ok("joint_sweep", joints=["forearm_l", "shin_r", "thigh_l", "head"])["joints"]}
    for b, axes in (("forearm_l", ("ry+", "ry-", "rz+", "rz-")), ("shin_r", ("rx+", "rx-")), ("head", ("rx+", "rz-", "ry+"))):
        for a in axes:
            assert got[b][a]["clear"] >= 40 and got[b][a]["usable"] >= got[b][a]["clear"], (b, a, got[b])
            assert got[b][a]["opens"] < 0.03 * got[b]["width"], (b, a, got[b])
    assert "foot_l hits foot_r" == got["thigh_l"]["rz-"]["stops"] and got["thigh_l"]["rz-"]["usable"] < 30


def test_the_usual_joint_turns_as_far_as_it_says(done):
    j = done[3].ok("joint_sweep", joints=["forearm_l"], most=30)["joints"][0]
    assert all(j[a]["clear"] >= ST.SWING and j[a]["usable"] == 30 for a in ("ry+", "ry-", "rz+", "rz-")), j


def test_the_sweep_sees_the_gap_a_missing_ball_leaves(wide):
    m = wide[0].clone()
    ball = next(j for j in m.rig["stiff"]["joints"] if j["bone"] == "forearm_l")
    C = m.P[m.F].mean(1)
    keep = ~(m.sel["joint_ends"]["tris"] & (np.linalg.norm(C - ball["at"], axis=1) < 0.99 * ball["ball"]) & (np.linalg.norm(m.P[m.F] - np.array(ball["at"]), axis=2).min(1) > 0.99 * ball["ball"]))
    assert 40 <= (~keep).sum() <= 60
    m.F = m.F[keep]
    m.touched()
    with_, without = (SW.sweep(x, {"joints": ["forearm_l"], "most": 40})["joints"][0] for x in (wide[0], m))
    assert without["crack_at_rest"] > with_["crack_at_rest"] * 1.2
    assert without["rz+"]["opens"] > 5 * max(with_["rz+"]["opens"], 1e-4)


def test_how_deep_two_parts_go_into_each_other():
    P = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
    F = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    a, b = (SW.Part(n, P[F] + [0, 0, 0], 0.02) for n in "ab")
    from muscle_geom import winding
    assert winding(np.array([[0.5, 0.5, 0.5]]), P[F])[0] == pytest.approx(1)
    assert SW.depth(a, b, a.X + [0.7, 0.01, 0.01], [], 0.01) == pytest.approx(0.3, abs=0.03)
    assert SW.depth(a, b, a.X + [1.05, 0, 0], [], 0.01) == 0
    assert SW.depth(a, b, a.X + [0.7, 0.01, 0.01], [(np.array([0.85, 0.5, 0.5]), 2.0)], 0.01) == 0


def test_a_larger_swing_turns_further(made, tmp_path):
    w = begin(made, tmp_path)
    r = w.ok("stiff", joints=[{"bone": "forearm_l", "swing": 90}, {"bone": "forearm_r", "swing": 10}])
    assert [p["bone"] for p in r["parts"]] == ["torso", "forearm_l", "forearm_r"] or len(r["parts"]) == 3
    got = {j["joint"]: j["ry+"]["clear"] for j in w.ok("joint_sweep")["joints"]}
    w.close()
    assert got["forearm_l"] >= 90 > 45 > got["forearm_r"] >= 10


@pytest.mark.parametrize("swing", [5, 40, 75, 110])
def test_the_parts_stay_closed_however_deep_the_ends_go(made, tmp_path, swing):
    """A deep end once ran across the cut of the joint below it and left open edges. Now it goes less deep, or the joint is left out."""
    w = begin(made, tmp_path)
    r = w.ok("stiff", swing=swing)
    m = Model.load(w.session / "model")
    w.close()
    assert r["summary"]["open_edges"] == 0 and len(r["parts"]) + len(r["left_out"]) == 12
    who = m.W.argmax(1)[m.F[:, 0]]
    assert all(closed(m.P[m.F[who == j]]) for j in np.unique(who))


def test_a_cut_does_not_run_across_another(made, tmp_path):
    """The shoulder cut slanted down the arm, past the elbow that is cut already: refused, with why."""
    w = begin(made, tmp_path)
    C = robot.C
    got = w.ask("stiff", joints=["forearm_l", {"bone": "upper_arm_l", "at": [11 * C, 33 * C, 0], "normal": [0.45, -1, 0]}])
    assert not got["ok"] and "another joint's" in got["error"], got
    w.close()


def test_the_ball_stays_under_the_skin(done):
    """Also where the limb is thinner a little way from the cut."""
    _, m, _, _ = done
    skin = m.P[m.F[~m.sel["joint_ends"]["tris"]]]
    for j in m.rig["stiff"]["joints"]:
        assert ST._nearest(np.array(j["at"]), skin) > j["ball"], j["bone"]
    T = np.array([[[0, 0, 1], [1, 0, 1], [0, 1, 1]]], float)
    assert ST._nearest(np.array([0.2, 0.2, 0]), T) == pytest.approx(1) and ST._nearest(np.array([-3, 0, 1.0]), T) == pytest.approx(3)


def test_an_outline_with_corners_in_one_line_leaves_no_empty_triangle():
    p = np.array([[0, 0], [1, 0], [2, 0], [3, 0], [3, 1], [3, 2], [1.5, 0.5], [0, 2], [0, 1]], float)
    F = ST.fill(p)
    a = [(p[t[1]] - p[t[0]])[0] * (p[t[2]] - p[t[0]])[1] - (p[t[1]] - p[t[0]])[1] * (p[t[2]] - p[t[0]])[0] for t in F]
    from wounds import area
    assert len(F) == len(p) - 2 and min(a) > 0.05 and sum(a) / 2 == pytest.approx(abs(area(p)))


def test_refusals_change_nothing(made, tmp_path):
    w = Worker(tmp_path / "robot/edits/s")
    w.ok("open", master=str(made / "master.glb"), asset_json=str(made / "asset.json"), stem="robot", kind="character")
    assert "no skeleton" in w.ask("stiff")["error"]
    robot.rig(w)
    n = w.ok("summary")["triangles"]
    assert "outline" in w.ask("stiff", joints=[{"bone": "forearm_l", "at": [0.3, 0.2, 0.3]}])["error"]
    assert w.ask("stiff", joints=["nose"])["valid"] == [b[0] for b in robot.BONES]
    assert not w.ask("stiff", joints=["root"])["ok"] and not w.ask("stiff", swing=500)["ok"] and not w.ask("stiff", joints=["head", "head"])["ok"]
    assert not w.ask("joint_sweep")["ok"]
    assert w.ok("summary")["triangles"] == n
    w.ok("skin_auto")
    assert "bends" in w.ask("joint_sweep")["error"]
    w.ok("stiff", joints=["head"])                      # takes the place of the skin's weights
    assert "stiff already" in w.ask("stiff")["error"] and "bend" in w.ask("skin_auto")["error"]
    w.close()


def test_a_place_that_cannot_be_cut_is_left_out_with_why(made, tmp_path):
    w = begin(made, tmp_path)
    w.ok("bone_add", name="horn", parent="head", head=[0, 1.4, 0], tail=[0, 1.6, 0])
    r = w.ok("stiff")
    assert [x["bone"] for x in r["left_out"]] == ["horn"] and "outline" in r["left_out"][0]["why"]
    assert r["bones_with_no_part"] == ["horn"] and len(r["parts"]) == 12
    w.close()


@pytest.fixture(scope="module")
def walked(done):
    w = done[3]
    return w.ok("walk"), w


def test_the_walk_on_two_legs(walked):
    r, w = walked
    rows = {x["check"]: x for x in w.ok("check_motion", clip="Walk")["rows"]}
    assert all(x["status"] == "ok" for x in rows.values()), [x for x in rows.values() if x["status"] != "ok"]
    assert rows["foot_leg_l"]["value"] < 0.3 and rows["stretch"]["value"] < 1.001 and rows["parts"]["value"] > 0
    m = Model.load(w.session / "model")
    c = CL.clip_of(m, "Walk")
    X = CL.posed(m, "Walk", CL.frame_times(c))
    foot = X[:, m.W.argmax(1) == m.bone_names().index("foot_l")]
    down = foot[..., 1].min(1) < 1e-4
    assert 0.55 < down[:-1].mean() < 0.75 and foot[..., 1].min(1).max() > 0.03
    # the left side does as the right half a cycle later
    k = m.bone_names().index
    _, rot, _ = CL.sample(m, c)
    n = len(rot) // 2
    a, b = rot[:n, k("shin_l")], rot[n:2 * n, k("shin_r")]
    assert np.abs(np.abs((a * b).sum(1)) - 1).max() < 1e-3
    assert not w.ask("walk", back_bend=3)["ok"]


def test_a_clip_that_drives_a_part_into_another_is_told(walked):
    w = walked[1]
    w.ok("clip", name="Punch", seconds=1.0)
    w.ok("keys", clip="Punch", bone="upper_arm_l", channel="rz", keys=[[0, 0], [1, -100]])
    row = next(x for x in w.ok("check_motion", clip="Punch")["rows"] if x["check"] == "parts")
    assert row["status"] == "warn" and "forearm_l" in row["text"] and "torso" in row["text"]


def test_it_saves_and_exports(walked, tmp_path):
    w = walked[1]
    w.ok("save", dir=str(tmp_path / "robot"))
    rep = check_master(tmp_path / "robot/master.glb", 512, 100000)
    assert rep["passed"], [r for r in rep["rows"] if r["status"] == "FAIL"]
    run = lambda *a: subprocess.run([sys.executable, "-B", *map(str, a)], capture_output=True, text=True, cwd=ROOT)
    for engine in ("unreal", "roblox", "sbox"):
        p = run(ROOT / f"stages/export/{engine}/export_{engine}.py", tmp_path / "robot", "--height", "2.0")
        assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-1500:]
    p = run(ROOT / "stages/export/sbox/check_sbox.py", tmp_path / "robot")       # plays the FBX against the master, corner by corner
    assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-1500:]
    a = json.loads((tmp_path / "robot/asset.json").read_text())
    assert a["rig"]["joints"] == 13 and "Walk" in a["rig"]["clips"]
