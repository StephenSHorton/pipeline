"""Animate step tests on a made-up four-legged animal (tests/quadruped.py): its own skeleton is found from the mesh,
skinned, given clips, written and checked from the file. No asset, no model, no window."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import body as B  # noqa: E402
import check as C  # noqa: E402
import mesh as M  # noqa: E402
import motion as MO  # noqa: E402
import quadruped as QD  # noqa: E402
import quat as Q  # noqa: E402
import run as R  # noqa: E402
import skeleton as SK  # noqa: E402
import skin as SKIN  # noqa: E402
import views as VW  # noqa: E402
import trot as TR  # noqa: E402
import walk as WK  # noqa: E402


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    d = tmp_path_factory.mktemp("animal")
    glb = QD.make(d / "master.glb")
    doc = R.make(glb, d / "out", "a farm dog", 0.7, stem="dog")
    return glb, d / "out", doc


@pytest.fixture(scope="module")
def parts():
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        m, g = M.load(QD.make(Path(t) / "q.glb"))
    b = B.read(m, "a dog")
    sk = SK.build(b)
    return m, b, sk


def test_the_body_is_read_from_the_mesh(parts):
    m, b, sk = parts
    V = m.V
    for leg, L in b.legs.items():
        c = V[L.spots].mean(0)
        assert (c[2] > 0) == leg.startswith("front") and (c[0] > 0) == leg.endswith("_l"), leg
        # the legs join the trunk at its underside (10 voxels up, 0.25 m)
        assert 0.18 < L.top <= 0.26, (leg, L.top)
    assert b.legs["back_l"].found["ankle"] == "mesh", "the stepped-back lower hind leg is a hock the mesh shows"
    assert "tail" in b.parts and b.joints["tail_tip"][2] < -0.5 + 0.05, "the tail held out behind"
    assert "ear_l" in b.parts and "ear_r" in b.parts and b.joints["ear_l"][0] > 0 > b.joints["ear_r"][0]
    assert b.joints["nose"][2] > 0.5 and b.plan is B.DIGITIGRADE
    assert not b.mouth_open


def test_a_hind_leg_without_a_bend_takes_the_plan(tmp_path):
    m, _ = M.load(QD.make(tmp_path / "q.glb", hock=False))
    b = B.read(m, "a dog")
    assert b.legs["back_l"].found["ankle"] == "plan"
    b2 = B.read(m, "a dog", drawing={"back_l_ankle": 0.12, "back_r_ankle": 0.12})
    assert b2.legs["back_l"].found["ankle"] == "drawing" and abs(b2.legs["back_l"].joints["ankle"][1] - 0.12 * m.height) < 1e-6


def test_the_skeleton_follows_a_body_standing_off_centre(tmp_path, parts):
    m0, b0, sk0 = parts
    m, _ = M.load(QD.make(tmp_path / "q.glb", shift_x=-0.04))
    sk = SK.build(B.read(m, "a dog"))
    assert sk.names == sk0.names
    moved = sk.pos - sk0.pos
    # the tail's rings start at its farthest corner, which a blocky tail has several of: a centimetre either way
    tol = np.array([[0.015] if n.startswith("tail_") and n != "tail_1" else [0.004] for n in sk.names])
    assert (np.abs(moved[:, :1] + 0.04) <= tol).all(), dict(zip(sk.names, moved[:, 0].round(3)))
    assert (np.abs(moved[:, 1:]) <= tol).all(), dict(zip(sk.names, moved.round(3).tolist()))


def test_hooved_animals_get_their_own_plan_and_clips():
    assert B.plan_for("Horse") is B.UNGULIGRADE and B.plan_for("two brown cows") is B.UNGULIGRADE
    assert B.plan_for("Dog") is B.DIGITIGRADE and B.plan_for(None) is B.DIGITIGRADE
    assert R.default_clips(B.UNGULIGRADE) == ["Walk", "Trot", "Idle", "Eat"]
    assert R.default_clips(B.DIGITIGRADE) == ["Walk", "Trot", "Idle", "Sit", "Bark"]


def test_skeleton_names_and_rest(parts):
    m, b, sk = parts
    for n in ("root", "hips", "head", "jaw", "tail_1", "front_upper_l", "back_toe_r", "ear_l"):
        assert n in sk.names, n
    legs = [n for n in sk.names if n.startswith(("front_", "back_"))]
    assert all(n.endswith(("_l", "_r")) for n in legs)
    assert sk.parent[sk.ix("root")] == -1 and sk.parent[sk.ix("hips")] == sk.ix("root")
    assert len(sk.legs) == 4 and all(len(c) == 4 for c in sk.legs.values())


def joint_angle(a, b, c):
    u, v = (a - b)[1:], (c - b)[1:]
    return float(np.degrees(np.arccos(u @ v / np.linalg.norm(u) / np.linalg.norm(v))))


@pytest.mark.parametrize("words", ["a dog", "a pig"])
def test_the_upper_joints_lie_in_the_flesh_at_real_proportions(words):
    """Also where the leg leaves a deep belly just above the hock, as a pig's does: the knee is up in the haunch, not
    there. Each side by itself: one hind foot stands further back."""
    g = QD.blocks()
    if words == "a pig":
        g[2:10, 6:10, 6:34] = True
    P, F = QD.surface(g)
    m = M.from_arrays(P, F)
    b = B.read(m, words)
    plan = b.plan
    for leg, L in b.legs.items():
        j = L.joints
        deep = B.skin_depth(m, [j["root"], j["knee"]])
        assert deep.min() > 0.4 * QD.CELL, (leg, deep)
        if leg.startswith("back"):
            ratio = np.linalg.norm(j["root"] - j["knee"]) / np.linalg.norm(j["knee"] - j["ankle"])
            assert ratio == pytest.approx(plan.thigh, rel=0.15), leg
        else:
            top = b.joints["front_shoulder_" + leg[-1]]
            # a bend, not a post, and a paw's upper leg already leans: standing more upright, its elbow went 11 cm back into
            # the flank at every step
            assert joint_angle(top, j["root"], j["knee"]) < (125 if plan is B.DIGITIGRADE else 145)


def test_a_point_is_put_in_the_flesh_nearby():
    P, F = QD.surface(QD.blocks())
    m = M.from_arrays(P, F)
    out = np.array([0.11, 0.35, 0.0])        # 1 cm outside the trunk's side
    assert B.skin_depth(m, out)[0] == pytest.approx(-0.01, abs=1e-6)
    p = B.into_flesh(m, out, 0.02, 0.05)
    assert B.skin_depth(m, p)[0] >= 0.02 and np.linalg.norm(p - out) < 0.045
    leg = np.array([0.075, 0.1, 0.2])        # a leg 5 cm wide holds nothing 4 cm deep: its middle is the best there is
    assert B.skin_depth(m, B.into_flesh(m, leg, 0.04, 0.05))[0] > 0.02


def test_skin_weights_belong_to_their_part(parts):
    m, b, sk = parts
    W, rep = SKIN.weights(m, sk, b)
    assert np.allclose(W.sum(1), 1) and (W > 0).sum(1).max() <= 4 and W[:, sk.ix("root")].max() == 0
    for leg, chain in sk.legs.items():
        spots = b.parts[leg]
        other = [j for j in range(len(sk.names)) if j not in chain and j != sk.parent[chain[0]]]
        assert W[np.ix_(spots, other)].max() == 0, f"{leg} takes another part's bone"
        sole = spots & (m.V[:, 1] < 0.6 * sk.pos[chain[3]][1])
        assert np.allclose(W[sole, chain[3]], 1), "the sole goes with the toe bone alone"


def test_the_back_follows_the_spine_not_the_legs(parts):
    """The top of the back is held by the trunk's own bones: a shoulder blade under the skin is nearer than the spine,
    and a back that follows it is squeezed at every step. The leg tops still take their legs' bones."""
    m, b, sk = parts
    W, _ = SKIN.weights(m, sk, b)
    legs = [j for j, n in enumerate(sk.names) if n.startswith(("front_", "back_"))]
    p = lambda n: sk.pos[sk.ix(n)]
    z = (m.V[:, 2] > p("hips")[2]) & (m.V[:, 2] < p("chest")[2])
    top = z & (m.V[:, 1] > m.V[z, 1].max() - 1e-6)
    assert top.sum() > 10 and W[np.ix_(top, legs)].sum(1).max() < 0.1
    for leg in sk.legs:
        assert W[np.ix_(b.parts[leg], [j for j in legs if sk.names[j].endswith(leg[-2:])])].sum(1).mean() > 0.7


def test_every_lock_of_a_tail_follows_the_same_bones(tmp_path):
    """A tail of loose ribbons: heat ran down one and not the next, so spots side by side went with the root and with the third bone."""
    m, _ = M.load(QD.make(tmp_path / "q.glb", hanging_tail=True))
    b = B.read(m, "a horse")
    sk = SK.build(b)
    tail = sk.chains["tail"]
    top, end = sk.pos[tail[0]], sk.tip[tail[-1]]
    s = np.repeat(np.linspace(0, 1, 21), 2)
    V = top + s[:, None] * (end - top) + np.tile([[0.03, 0, 0], [-0.03, 0, 0]], (21, 1))
    W = np.zeros((42, len(sk.names)))
    W[::2, tail[0]], W[1::2, tail[2]] = 0.8, 0.8                 # the two locks as the heat left them
    W[:, sk.ix("hips")] = 0.2
    out = SKIN.along_tail(V, W, sk)
    assert np.allclose(out.sum(1), 1) and np.allclose(out[:, sk.ix("hips")], 0.2)
    assert np.abs(out[::2] - out[1::2]).max() < 0.25             # side by side, nearly alike
    far = (out[:, tail] * np.arange(len(tail))).sum(1)[::2]
    assert (np.diff(far) > -0.02).all() and out[0, tail[0]] > 0.7 and out[-1, tail[-1]] > 0.6


def test_the_haunch_swings_with_its_thigh_and_the_belly_does_not(parts):
    """The outer skin beside the thigh follows that thigh; the line between the legs follows neither (two legs would
    pull it opposite ways), and no spot follows a leg of the other side."""
    m, b, sk = parts
    W, _ = SKIN.weights(m, sk, b)
    p = lambda n: sk.pos[sk.ix(n)]
    of = lambda pre, end: [j for j, n in enumerate(sk.names) if n.startswith(pre) and n.endswith(end)]
    trunk = ~np.any([b.parts[k] for k in b.parts], 0)
    out = trunk & (m.V[:, 0] > 0.9 * p("back_shin_l")[0]) & (np.abs(m.V[:, 2] - (p("back_thigh_l") + p("back_shin_l"))[2] / 2) < 0.03) \
        & (m.V[:, 1] < (p("back_thigh_l")[1] + p("back_shin_l")[1]) / 2)
    assert out.any() and W[np.ix_(out, of("back_", "_l"))].sum(1).min() > 0.5
    middle = trunk & (np.abs(m.V[:, 0]) < 1e-3 + 0.15 * p("back_shin_l")[0])
    assert middle.any() and W[np.ix_(middle, of(("front_", "back_"), ("_l", "_r")))].sum(1).max() < 0.05
    left = trunk & (m.V[:, 0] > 0.02)
    assert W[np.ix_(left, of(("front_", "back_"), "_r"))].max() < 0.05


def test_the_barrel_stays_stiff_between_the_legs(parts):
    """The skin between the haunch and the fore leg follows the spine: a thigh coming forward slides past it, it does not
    drag it along and fold it up."""
    m, b, sk = parts
    W, _ = SKIN.weights(m, sk, b)
    trunk = ~np.any([b.parts[k] for k in b.parts], 0)
    part = lambda leg: m.V[b.parts[leg], 2]
    depth = max(np.ptp(part("back_l")), np.ptp(part("front_l")))
    barrel = trunk & (m.V[:, 2] > part("back_l").max() + 0.3 * depth) & (m.V[:, 2] < part("front_l").min() - 0.3 * depth)
    legs = [j for j, n in enumerate(sk.names) if n.startswith(("front_", "back_"))]
    assert barrel.sum() > 20 and W[np.ix_(barrel, legs)].sum(1).max() < 0.1


def test_froude_timing_slows_a_bigger_animal(parts):
    m, b, sk = parts
    sole = {leg: 0.0 for leg in sk.legs}
    small = MO.Rig(sk, 0.7 / m.height, sole, 1.0)
    big = MO.Rig(sk, 2.1 / m.height, sole, 1.0)
    vs, ps, _ = MO.stride(small, MO.GAITS["Walk"])
    vb, pb, _ = MO.stride(big, MO.GAITS["Walk"])
    assert pb > ps * 1.5, "three times the size: a slower step (period ~ sqrt(size))"
    assert vs * ps == pytest.approx(vb * pb, rel=0.05), "in the file's own metres both strides are the same share of the body"
    assert TR.trot(small).info["period_s"] < ps and max(TR.DUTY.values()) < 0.5 < min(WK.DUTY.values())


def test_a_keyed_curve_never_swings_past_its_keys():
    # keyed curves never swing past their keys: an overshoot is exactly as large as its key
    t = np.linspace(0, 1, 101)
    k = MO.keys(t, [(0, 0), (0.5, 1.1), (0.7, 1.0), (1, 1.0)])
    assert k.max() == pytest.approx(1.1, abs=1e-6)


def test_bark_anticipates_overshoots_and_settles(made):
    _, out, doc = made
    pl = C.Player(out / "dog_animated.glb")
    anim = next(a for a in pl.g.J["animations"] if a["name"] == "Bark")
    times, ovs = pl.frames(anim)
    head = pl.names.index("head")
    jaw = pl.names.index("jaw")
    ang = lambda f, n: float(Q.angle(np.array(ovs[f].get(n, {}).get("rotation", [0, 0, 0, 1]))))
    def sx(f, n):
        q = np.array(ovs[f].get(n, {}).get("rotation", [0, 0, 0, 1]))
        return np.sign(q[0]) * ang(f, n)
    f_bark = int(round(0.35 * 30))
    before = min(sx(f, head) for f in range(f_bark - 5, f_bark)), max(sx(f, head) for f in range(f_bark - 5, f_bark))
    after = min(sx(f, head) for f in range(f_bark, f_bark + 4))
    assert before[1] > 0.05 and after < -0.05, "the head draws back before it thrusts the other way"
    jaws = [ang(f, jaw) for f in range(f_bark, f_bark + 10)]
    assert max(jaws) > np.radians(25) and jaws[-1] < max(jaws), "the jaw snaps open past its mark and closes"


def test_the_made_file_passes_its_checks(made):
    glb, out, doc = made
    assert (out / "dog_animated.glb").is_file() and (out / "animate.json").is_file()
    fails = [r for r in doc["check"]["rows"] if r["status"] == "FAIL"]
    assert not fails, fails
    names = list(json.loads((out / "animate.json").read_text())["clips"])
    assert names == ["Walk", "Trot", "Idle", "Sit", "Bark"]
    clips = doc["check"]["clips"]
    for c in ("Walk", "Trot"):
        assert clips[c]["speed_m_per_s"] > 0 and clips[c]["seam_mm"] < 0.1
        for leg, f in clips[c]["feet"].items():
            assert 0.3 < f["contact_share"] < 0.8, (c, leg)
            assert f["slide_cm_s_p90"] is not None and f["slide_cm_s_p90"] <= C.SLIDE_CM_S, (c, leg)
            assert f["lift_cm"] > 1.0, (c, leg)
    assert clips["Trot"]["speed_m_per_s"] > clips["Walk"]["speed_m_per_s"]
    for c in ("Idle", "Bark", "Sit"):
        assert clips[c]["speed_m_per_s"] == 0
    info = doc["clips"]
    assert info["Trot"]["crouch_share_of_hip"] <= max(c["sink"] for c in TR.CARRY.values()) + TR.CROUCH + 1e-4
    assert info["Walk"]["crouch_share_of_hip"] <= max(c["sink"] for c in WK.CARRY.values()) + WK.CROUCH + 1e-4, "carried low, then dips at most CROUCH"
    assert info["Sit"]["body_tip_deg"] > 5 and info["Sit"]["depth"] > 0


def test_the_file_keeps_the_mesh_and_skins_back_to_it(made):
    glb, out, doc = made
    src = M.GLB.load(glb)
    g = M.GLB.load(out / "dog_animated.glb")
    assert g.bin[:len(src.bin)] == src.bin, "the master's own bytes come first, unchanged"
    prim = g.J["meshes"][0]["primitives"][0]
    assert {"JOINTS_0", "WEIGHTS_0", "POSITION"} <= set(prim["attributes"])
    nodes = {n["name"]: n for n in g.J["nodes"]}
    assert all("rotation" not in nodes[n] for n in ("hips", "head", "front_upper_l")), "rest turns are zero"
    rep = C.check(out / "dog_animated.glb")
    assert rep["rows"][0]["tag"] == "bind" and rep["rows"][0]["status"] == "ok"
    for a in g.J["animations"]:
        assert a["extras"]["loop"] is True and a["extras"]["fps"] in (30, 60)


def test_check_catches_a_sliding_foot(made, tmp_path):
    """Break the file: drop the planted foot's lock by playing the walk at the wrong speed."""
    _, out, _ = made
    g = M.GLB.load(out / "dog_animated.glb")
    J = json.loads(json.dumps(g.J))
    for a in J["animations"]:
        if a["name"] == "Walk":
            a["extras"]["speed_m_per_s"] *= 1.5
    bad = tmp_path / "bad.glb"
    bad.write_bytes(M.GLB(json.dumps(J).encode(), g.bin, J).to_bytes())
    rep = C.check(bad)
    assert any(r["status"] == "FAIL" and r["tag"] == "Walk" and "slides" in r["text"] for r in rep["rows"])


def with_turns(src, dst, clip, bone, degrees):
    """The same file with one bone's turns about x in one clip replaced (degrees at each share 0..1 of the clip)."""
    g = M.GLB.load(src)
    J, blob = json.loads(json.dumps(g.J)), bytearray(g.bin)
    a = next(a for a in J["animations"] if a["name"] == clip)
    ch = next(c for c in a["channels"] if J["nodes"][c["target"]["node"]]["name"] == bone and c["target"]["path"] == "rotation")
    acc = J["accessors"][a["samplers"][ch["sampler"]]["output"]]
    q = MO.Q.axis(MO.X, np.radians([degrees(u) for u in np.linspace(0, 1, acc["count"])])).astype("<f4").tobytes()
    at = J["bufferViews"][acc["bufferView"]].get("byteOffset", 0) + acc.get("byteOffset", 0)
    blob[at:at + len(q)] = q
    dst.write_bytes(M.GLB(json.dumps(J).encode(), bytes(blob), J).to_bytes())
    return C.check(dst)


def test_a_loop_that_jerks_at_its_join_is_a_warning(made, tmp_path):
    """The pose meets, the speed does not: the head swings out and back as a thrown ball does, still moving when it is
    cut off (up at the start, down at the end). The same swing eased round the loop says nothing."""
    _, out, _ = made
    src = out / "dog_animated.glb"
    said = {}
    for name, swing in (("ball", lambda u: 60 * u * (1 - u)), ("eased", lambda u: 7.5 * (1 - np.cos(2 * np.pi * u)))):
        for clip in ("Walk", "Idle"):
            rep = with_turns(src, tmp_path / f"{name}.glb", clip, "head", swing)
            assert not [r for r in rep["rows"] if r["status"] == "FAIL" and "loop" in r["text"]], "the pose still meets"
            said[name, clip] = ([w["bone"] for w in rep["clips"][clip]["join"]], [r["status"] for r in rep["rows"] if r["tag"] == clip and "join" in r["text"]])
            assert rep["fails"] == C.check(src)["fails"], "a warning, never a failure"
    assert said == {("ball", "Walk"): (["head"], ["warn"]), ("ball", "Idle"): (["head"], ["warn"]),
                    ("eased", "Walk"): ([], ["ok"]), ("eased", "Idle"): ([], ["ok"])}


def test_our_own_gaits_do_not_jerk_at_the_join(made):
    """A gait starts as a paw comes down, with the jerk that has: the same on the other side half a stride later. The
    made-up dog's hanging tail does tick at its tip there in the trot (springs against the floor), which is said."""
    rep = C.check(made[1] / "dog_animated.glb")
    said = {n: [w["bone"] for w in c["join"] if not w["bone"].startswith("tail")] for n, c in rep["clips"].items()}
    assert said == {n: [] for n in rep["clips"]} and {"Walk", "Trot"} <= set(said)
    assert not rep["clips"]["Walk"]["join"]


def test_the_trots_nod_runs_round_the_loop(parts):
    """The head gives a little to the bounce, also across the join: its last key is its first again."""
    m, b, sk = parts
    c = TR.trot(MO.Rig(sk, 1.0, {}, 1.0), b.plan.name)
    for bone in ("neck_1", "head"):
        q = c.local[:, sk.ix(bone)]
        step = np.array([np.linalg.norm(C.turn_of(x, y)) for x, y in zip(q, q[1:])])
        assert np.linalg.norm(C.turn_of(q[-1], q[0])) < 1e-6 < step.max(), bone


def test_a_paw_floating_in_the_mesh_is_measured_where_it_is_set_down(tmp_path):
    # the whole animal stands 6 mm up: the clips set its paws down on the ground, and a paw on its way down to there
    # is still in the air at its rest height (counted as standing, its last move of the swing read as a slide)
    P, F = QD.surface(QD.blocks())
    P[:, 1] += 0.006
    doc = R.make(QD.write_glb(tmp_path / "m.glb", P, F), tmp_path / "out", "a farm dog", 0.7, stem="dog", clips=["Trot"])
    for leg, f in doc["check"]["clips"]["Trot"]["feet"].items():
        assert f["slide_keys"] >= 5, (leg, f)
        assert f["slide_cm_s_p90"] < 1.2, (leg, f)


def test_drawn_side_view_gives_the_hock(tmp_path):
    """A side view facing right: a hind leg whose back edge reaches furthest back at 30% of the height."""
    img = np.full((400, 400, 3), 200, np.uint8)
    img[100:200, 80:330] = 90                     # trunk
    img[200:400, 290:310] = 90                    # fore leg
    img[200:280, 100:125] = 90                    # thigh, down to the hock at 280
    img[280:300, 85:125] = 90                     # the hock juts back
    img[300:400, 105:125] = 90                    # cannon to the foot
    s = VW.hock_share(VW.subject(img, (200, 200, 200)))
    assert s == pytest.approx((399 - 289) / 299, abs=0.05)
    (tmp_path / "views").mkdir()
    Image.fromarray(img).save(tmp_path / "views" / "right.png")
    Image.fromarray(img[:, ::-1]).save(tmp_path / "views" / "left.png")
    (tmp_path / "concept.json").write_text(json.dumps({"background": "#C8C8C8", "views": [
        {"id": "right", "file": "views/right.png"}, {"id": "left", "file": "views/left.png"}]}))
    d = VW.read(tmp_path)
    assert d["views_read"] == 2 and d["back_l_ankle"] == pytest.approx(s)
    assert VW.read(None) == {} and VW.read(tmp_path / "nothing") == {}


def test_not_an_animal_standing_on_four_feet(tmp_path):
    g = np.zeros((6, 6, 6), bool)
    g[1:5, 0:5, 1:5] = True
    P, F = QD.surface(g)
    m = M.from_arrays(P, F)
    with pytest.raises(ValueError, match="four feet"):
        B.read(m)


def test_a_sealed_mouth_is_cut_open_and_given_an_inside(tmp_path):
    """The test animal's muzzle is one closed block: the step cuts the lip line, closes both sides (no new open
    edge), and the bark's open jaw parts the lips with the inside between them."""
    import cut as CUT
    import openings as OP
    glb = QD.make(tmp_path / "q.glb", normals=True)
    m, g = M.load(glb)
    b = B.read(m, "a dog")
    before = CUT.open_edges(m)
    uv, nrm, tex = R.surface_paint(g)
    mouth = OP.open_mouth(m, b, uv, nrm, tex)
    assert mouth and mouth["report"]["cut_spots"] >= 4 and mouth["report"]["inside_triangles"] > 0
    assert CUT.open_edges(m) == before, "every opening the cut made is closed"
    assert all(len(mask) == len(m.V) for mask in b.parts.values())
    doc = R.make(glb, tmp_path / "out", "a farm dog", 0.7, ["Bark"], "dog")
    assert doc["openings"]["mouth"] and not [r for r in doc["check"]["rows"] if r["status"] == "FAIL"]
    pl = C.Player(tmp_path / "out" / "dog_animated.glb")
    rest = pl.skin(pl.world({}))
    assert np.abs(rest - pl.P).max() < 1e-4, "the cut mesh skins back to itself"
    anim = next(a for a in pl.g.J["animations"] if a["name"] == "Bark")
    times, ovs = pl.frames(anim)
    dom = np.array([pl.names[pl.joints[pl.Jn[i, pl.Wt[i].argmax()]]] for i in range(len(pl.P))])
    front = pl.P[:, 2] > pl.P[:, 2].max() - 0.03
    lower, upper = front & (dom == "jaw"), front & (dom == "head")
    gap = lambda X: float(X[upper, 1].min() - X[lower, 1].max())
    X = pl.skin(pl.world(ovs[int(round(0.42 * 30))]))     # the first bark, jaw open
    assert gap(rest) < 0.005 and gap(X) > 0.02, (gap(rest), gap(X))


def test_a_tail_grown_onto_the_hind_legs_is_cut_free(tmp_path):
    m, _ = M.load(QD.make(tmp_path / "q.glb", hanging_tail=True))
    b = B.read(m, "a horse")
    assert b.fused_tail and "tail" in b.parts
    doc = R.make(QD.make(tmp_path / "q.glb", normals=True, hanging_tail=True), tmp_path / "out", "a horse", 1.6,
                 ["Trot"], "horse")
    assert doc["openings"]["tail"]["cut_spots"] > 0
    pl = C.Player(tmp_path / "out" / "horse_animated.glb")
    tails = [k for k, j in enumerate(pl.joints) if pl.names[j].startswith("tail")]
    legs = [k for k, j in enumerate(pl.joints) if pl.names[j].startswith("back_")]
    w_tail = pl.Wt * np.isin(pl.Jn, tails)
    w_leg = pl.Wt * np.isin(pl.Jn, legs)
    low = pl.P[:, 1] < 0.2
    assert not (low & (w_tail.sum(1) > 0.5) & (w_leg.sum(1) > 0)).any(), "the hanging tail takes no leg bone"


def test_eat_puts_the_nose_on_the_grass_in_front_of_the_feet(parts):
    m, b, sk = parts
    sole = {leg: float(m.V[b.parts[leg], 1].min()) for leg in sk.legs}
    rig = MO.Rig(sk, 1.0, sole, 1.2)
    x, nose, target = MO.graze_pose(rig, sk.tip[sk.ix("head")])
    toes = np.mean([L["T"][2] for L in rig.legs.values() if L["front"]])
    assert nose[2] > toes, "the muzzle reaches out in front of the fore feet, not under the chest"
    assert np.degrees(x[0]) <= 14 + 1e-6, "the body tips forward only a little"
