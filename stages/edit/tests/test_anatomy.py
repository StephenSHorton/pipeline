"""The anatomy maker (inside_anatomy.py, D61) on the made-up four-legged animal: closed parts on the bones that are there,
under the skin in the clips they are fitted to, the skin untouched, and the same code with a table of metal and wood."""
from __future__ import annotations

import copy
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import body as B  # noqa: E402
import inside as IN  # noqa: E402
import inside_anatomy as AN  # noqa: E402
import inside_table as TB  # noqa: E402
import muscle_geom as G  # noqa: E402
import rigging as RG  # noqa: E402
import textured as TX  # noqa: E402
from driver import Worker  # noqa: E402
from model import Model, Refused  # noqa: E402
from muscle_contact import closest  # noqa: E402


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """(the maker's answer, the model with its parts). Fitted to few moments: the made-up animal's skin has 4,000 triangles,
    and every moment costs seconds."""
    d = tmp_path_factory.mktemp("anatomy")
    t = TX.master(d / "made")
    w = Worker(d / "dog" / "edits" / "s")
    w.ok("open", master=str(t / "master.glb"), asset_json=str(t / "asset.json"), stem="dog", kind="animal", height_m=0.7)
    w.ok("rig_auto"), w.ok("skin_auto"), w.ok("walk")
    w.close()
    m = Model.load(w.session / "model")
    skin = [x.copy() for x in (m.P, m.F, m.W)]
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(AN, "MOMENTS", 12)
        ans = IN.make(m, {})
        clips = AN._poses(m)[0]
    assert all(np.array_equal(a, b) for a, b in zip(skin, (m.P, m.F, m.W))), "the skin is only read"
    return ans, m, clips


def test_a_jaw_that_opens_between_even_steps_is_seen():
    a = np.zeros((181, 3))
    a[:, 1] = np.linspace(0, 1.5, 181)                          # a neck that goes down,
    a[[78, 90, 105, 117, 132], 2] = 0.3                         # and a jaw on it that opens for one moment at a time
    c, s = np.cos(a), np.sin(a)
    o, e = np.zeros_like(a), np.ones_like(a)
    own = np.stack([np.stack([e, o, o], -1), np.stack([o, c, -s], -1), np.stack([o, s, c], -1)], -2)
    R = own.copy()
    R[:, 2] = R[:, 1] @ own[:, 2]
    opens = [78, 90, 105, 117, 132]
    even = np.linspace(0, 181, 21, endpoint=False).astype(int)
    assert not np.isin(even, opens).any(), "the even steps alone miss it"
    k = AN._far(R, [-1, 0, 1], 24)
    assert len(k) == 24 and (np.diff(k) > 0).all() and np.isin(even, k).all() and np.isin(k, opens).sum() == 3
    assert np.array_equal(AN._far(R[:3], [-1, 0, 1], 12), [0, 1, 2])


def test_what_it_says_and_the_regions_a_game_can_drop(made):
    ans, m, _ = made
    assert ans["maker"] == "anatomy" and ans["fitted_to"] == ["Walk", "its own trot"] and 8 <= ans["moments"] <= 12
    assert {"flesh", "bone", "tendon"} <= set(ans["materials"])
    limbs = {f"{leg}_{half}" for leg in B.LEGS for half in ("upper", "lower")}
    assert limbs | {"body", "neck", "head"} <= set(ans["regions"]) <= limbs | {"body", "neck", "head", "tail"}
    names = {p["name"] for p in m.inside["parts"]}
    # fitting is what keeps them: pushed in nowhere, most would be left out
    assert len(names) >= 135 and {"jaw", "belly_wall_l", "belly_wall_r", "neck_core", "thigh_bone_l", "thigh_bone_r"} <= names, ans["left_out"]
    assert all(0 < x["of_body_length"] <= AN.BEARABLE and x["name"] in names for x in ans["shows"]) and ans["eyes"] in ("found", "not found")
    assert not names & {x["name"] for x in ans["left_out"]} and all(x["why"] for x in ans["left_out"])


def test_every_part_is_closed_and_the_right_way_out(made):
    _, m, _ = made
    for p in m.inside["parts"]:
        _, w = np.unique(np.round(p["V"], 9), axis=0, return_inverse=True)      # a corner at the picture's seam is there twice
        T = w.ravel()[p["F"]]
        c = Counter((int(t[i]), int(t[(i + 1) % 3])) for t in T for i in range(3))
        assert all(n == 1 and c[(b, a)] == 1 for (a, b), n in c.items()), p["name"]
        assert AN.volume(p["V"], p["F"]) > 0, p["name"]
        assert p["UV"].min() >= 0 and p["UV"].max() <= 1


def test_they_stay_under_the_skin_in_the_clips(made):
    """Asked another way than the maker asks: does the skin go round random places on the parts."""
    _, m, clips = made
    mesh = RG.surface(m)
    W = np.zeros((len(mesh.V), len(m.bones)))
    W[mesh.corner_of] = m.W
    heads = np.array([b["head"] for b in m.bones])
    ps = m.inside["parts"]
    V, Wp = np.concatenate([p["V"] for p in ps]), np.concatenate([p["W"] for p in ps])
    F = np.concatenate([p["F"] + o for p, o in zip(ps, np.cumsum([0] + [len(p["V"]) for p in ps]))])
    area = np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]), axis=1)
    rng = np.random.default_rng(3)
    out = n = 0
    for Pw, R in clips.values():
        for X, Y in zip(AN.move(mesh.V, W, heads, Pw, R), AN.move(V, Wp, heads, Pw, R)):
            q = np.einsum("nc,nci->ni", rng.dirichlet((1, 1, 1), 1500), Y[F[rng.choice(len(F), 1500, p=area / area.sum())]])
            out, n = out + int((G.winding(q, X[mesh.T]) < 0.5).sum()), n + len(q)
    assert out <= 0.002 * n, f"{out} of {n} places are out of the skin"


def test_a_bone_that_gives_goes_into_the_leg_and_not_beside_it():
    """A bone's end just out of a box of skin, with places to go inside it and past its edges. Fails when the skin is looked for
    only close by: a place well out, off to one side of the nearest skin, then passes for a deep one."""
    V = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float) * .1
    q = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    T = np.array([t for a, b, c, d in q for t in ((a, b, c), (a, c, d))])
    still = np.array([.095, .101, .05])
    inside = np.array([.07, .07, .05])
    beside = still + [[.015, 0, 0], [.006, .014, 0]]          # past the edge: level with the top, and level with the side
    P = np.tile([still, *beside, inside], (6, 1, 1))
    b = SimpleNamespace(size=1., names=["front_upper_l"], h=np.zeros((1, 3)), t=np.array([[0, -.1, 0]]), T=T, W=np.ones((8, 1)), X=np.stack([V, V]),
                        Pw=np.zeros((1, 1, 3)), R=np.eye(3)[None, None], skin=[AN.Skin(V, T, AN._places(V, T, .005))] * 2, bent=[],
                        mid={0: np.tile(still, (6, 1))}, give={0: np.ones((6, 1))})
    b.deep = lambda *a: AN.Body.deep(b, *a)
    b.hit = lambda O, D, leg: (np.ones(len(O)), np.zeros(len(O), int), np.full((len(O), 3), 1 / 3))
    AN.Body._ease(b, 0, P, np.linalg.norm(P[0] - still, axis=1))
    assert np.allclose(b.mid[0], inside)


def test_the_ribs_stay_under_the_flesh_where_the_flank_goes_in(made, monkeypatch):
    """The flank's skin gives way for the leg and its thin muscle goes with it; stiff ribs do not, and stood out of the muscle."""
    _, m, _ = made
    mesh = RG.surface(m)
    W = np.zeros((len(mesh.V), len(m.bones)))
    W[mesh.corner_of] = m.W
    j = m.bone_names().index
    side = (np.abs(mesh.V[:, 0]) > 0.6 * np.abs(mesh.V[:, 0]).max()) & (mesh.V[:, 2] > m.bones[j("spine_1")]["head"][2]) & (W[:, j("spine_2")] > 0.2)
    assert side.sum() > 5
    W[side] = 0
    W[side, j("front_lower_l")] = 1                  # one bone the ribs do not go with, moved into the body on its own
    heads = np.array([b["head"] for b in m.bones])
    Pw = np.tile(heads, (2, 1, 1))
    size = np.ptp(mesh.V[:, 2])
    Pw[1, j("front_lower_l"), 0] -= 0.03 * size
    clips = {"in": (Pw, np.tile(np.eye(3), (2, len(heads), 1, 1)))}
    row = next(r for r in TB.TRUNK if r["name"] == "ribcage")

    def least():
        """how near the ribs' corners come to the skin that went in"""
        got = AN.make(mesh.V, mesh.T, W, m.bone_names(), heads, [b["tail"] for b in m.bones], B.read(mesh, "dog").parts, "digitigrade", clips, table=[row])
        X = AN.move(mesh.V, W, heads, *clips["in"])[1]
        P = AN.move(got.parts[0].P, np.eye(len(heads))[np.zeros(len(got.parts[0].P), int)], heads, *clips["in"])[1]
        T = mesh.T[side[mesh.T].any(1)]
        d = [np.linalg.norm(closest(np.tile(p, (len(T), 1)), X[T])[0] - p, axis=1).min() for p in P]
        return min(d) / size
    now = least()
    monkeypatch.setattr(AN, "FLESH", 0.0)
    assert now > 2 * least() and now > 0.01, now


def test_the_same_code_makes_metal_and_wood_from_another_table(made):
    _, m, clips = made
    mesh = RG.surface(m)
    W = np.zeros((len(mesh.V), len(m.bones)))
    W[mesh.corner_of] = m.W
    rows = [TB.barrel("crate", "body", "B", [(.3, .6), (.6, .6)], 4, material="wood", tile="wood"),
            TB._row("strut", "back_upper", "rod", [("F", .1, 0, 0, .4), ("F", .9, 0, 0, .4)], material="metal", tile="metal", cols=4)]
    got = AN.make(mesh.V, mesh.T, W, m.bone_names(), [b["head"] for b in m.bones], [b["tail"] for b in m.bones],
                  B.read(mesh, "dog").parts, "digitigrade", clips, table=rows)
    assert {(p.name, p.region, p.material) for p in got.parts} == {
        ("crate", "body", "wood"), ("strut_l", "back_l_upper", "metal"), ("strut_r", "back_r_upper", "metal")}, got.left_out
    assert {p.material for p in got.parts} <= set(IN.MATERIALS)


def test_however_many_clips_the_moments_are_capped(made, monkeypatch):
    m = copy.deepcopy(made[1])
    m.clips = [{**m.clips[0], "name": f"clip_{i}"} for i in range(9)]
    for most in (6, 40):
        monkeypatch.setattr(AN, "MOMENTS", most)
        clips, names = AN._poses(m)
        n = [len(Pw) for Pw, _ in clips.values()]
        assert sum(n) <= most and min(n) >= 1 and list(clips) == names and names[-1] == "its own trot"


def test_a_gait_that_is_there_stands_for_its_own(made, monkeypatch):
    """However many other clips there are, the walk and the trot are among what the parts are fitted to, each once."""
    m = copy.deepcopy(made[1])
    walk = m.clips[0]
    trot = {**walk, "name": "Fast", "gait": "trot"}
    names = lambda *clips: (setattr(m, "clips", list(clips)), AN._poses(m)[1])[1]
    assert names(walk, trot) == ["Walk", "Fast"] and names(trot) == ["Fast", "its own walk"]
    old = {k: v for k, v in walk.items() if k != "gait"}         # made before a clip said its gait
    assert names(old) == ["Walk", "its own trot"]
    monkeypatch.setattr(AN, "MOMENTS", 5)
    other = [{**walk, "name": f"clip_{i}", "locomotion": "stationary"} for i in range(9)]
    got = names(*other[:4], walk, trot, *other[4:])
    assert len(got) == 5 and {"Walk", "Fast"} <= set(got)


def test_a_clip_nothing_fits_does_not_make_it_run_on(made, monkeypatch):
    monkeypatch.setattr(AN, "MOMENTS", 6)
    monkeypatch.setattr(AN, "LOOKS", 1)
    m = copy.deepcopy(made[1])
    ans = IN.make(m, {})
    assert ans["left_out"] and len(ans["left_out"]) > len(made[0]["left_out"]), "it stops, and says what did not get in"


def test_what_it_cannot_do_it_says(made, monkeypatch):
    m = copy.deepcopy(made[1])
    monkeypatch.setattr(AN, "MOST", 10)
    with pytest.raises(Refused, match="at most 10 triangles"):
        IN.make(m, {})
    b = next(b for b in m.bones if b["name"] == "back_foot_l")
    b["parent"] = "hips"
    with pytest.raises(Refused, match="anatomy needs back_foot_l to hang from"):
        IN.make(m, {})
    m.bones = [b for b in m.bones if b["name"] != "neck_2"]
    with pytest.raises(Refused, match="missing bones: neck_2"):
        IN.make(m, {})
