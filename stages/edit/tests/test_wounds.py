"""Cut faces for a limb that comes off (wounds.py, D64), on the made-up four-legged animal with the metal rods of rods.py for its
insides (fast, and not flesh): what comes off is closed, stays closed in the walk, and the uncut skin is what it was."""
from __future__ import annotations

import json
import shutil
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import paths  # noqa: E402,F401
import clips as CL  # noqa: E402

import pack  # noqa: E402
import rods  # noqa: E402
import textured as TX  # noqa: E402
import wounds as WO  # noqa: E402
from driver import Worker, check_master  # noqa: E402
from glb import GLB  # noqa: E402
from model import Model, Refused  # noqa: E402

LEGS = [f"{a}_{b}_{c}" for a in ("back", "front") for b in "lr" for c in ("lower", "upper")]


@pytest.fixture(scope="module")
def folder(tmp_path_factory) -> Path:
    t = tmp_path_factory.mktemp("wounds")
    made = TX.master(t / "made")
    w = Worker(t / "dog/edits/s")
    w.ok("open", master=str(made / "master.glb"), asset_json=str(made / "asset.json"), stem="dog", kind="animal", height_m=0.7)
    w.ok("rig_auto"), w.ok("skin_auto"), w.ok("walk")
    rods.put_in(w)
    w.close()
    return w.session


@pytest.fixture(scope="module")
def cut(folder):
    m = Model.load(folder / "model")
    return m, WO.make(m)


def spots(V):
    return np.unique(np.round(V, 6), axis=0, return_inverse=True)[1].ravel().reshape(-1, 3)


def closed(V) -> bool:
    c = Counter((int(t[i]), int(t[(i + 1) % 3])) for t in spots(V) if len(set(t.tolist())) == 3 for i in range(3))
    return all(c[(b, a)] == n for (a, b), n in c.items())


def test_the_places_and_what_comes_off(cut):
    _, got = cut
    names = [p["name"] for p in got["places"]]
    assert [n for n in names if n[:4] in ("back", "fron")] == LEGS, got["left_out"]
    by = {p["name"]: p for p in got["places"]}
    assert by["front_l_upper"]["loose"] == ["front_l_middle", "front_l_end"] and by["front_l_lower"]["loose"] == ["front_l_end"]
    have = {x["name"] for x in got["meshes"]}
    assert {"skin_body", "skin_front_l_middle", "skin_front_l_end", "cap_front_l_upper_body", "cap_front_l_upper_limb"} <= have
    assert all(set(p["caps"].values()) <= have and p["shows"]["metal"] > 0 for p in got["places"])
    assert all(x["why"] for x in got["left_out"])


def test_every_piece_is_closed_by_its_caps_and_nothing_is_lost(cut):
    m, got = cut
    size = lambda V: np.linalg.norm(np.cross(V[1::3] - V[::3], V[2::3] - V[::3]), axis=1).sum() / 2
    skins = [x for x in got["meshes"] if x["kind"] == WO.SKIN]
    assert sum(size(x["V"]) for x in skins) == pytest.approx(size(m.P[m.F].reshape(-1, 3)), rel=1e-6)
    for s in skins:
        caps = [x["V"] for x in got["meshes"] if x["kind"] == WO.CAP and x["piece"] == s["piece"]]
        assert caps and not closed(s["V"]) and closed(np.concatenate([s["V"], *caps])), s["piece"]
    for p in got["places"]:           # a limb's own cap looks up the limb, the body's down it
        for side, sign in (("limb", 1), ("body", -1)):
            c = next(x for x in got["meshes"] if x["name"] == p["caps"][side])
            n = np.cross(c["V"][1::3] - c["V"][::3], c["V"][2::3] - c["V"][::3])
            assert (n @ np.array(p["normal"]) * sign > -1e-12).all(), c["name"]
    for x in got["meshes"]:           # the parts are split and closed too
        if x["kind"] == WO.INSIDE:
            assert closed(x["V"]), x["name"]


def test_nothing_opens_in_the_walk(cut):
    m, got = cut
    t = CL.frame_times(m.clips[0])[::3]
    bones = CL.world(m, *CL.sample(m, m.clips[0], t)[1:])
    X = {x["name"]: CL.skin(m, *bones, x["V"], x["W"]) for x in got["meshes"]}
    at = {x["name"]: {k: i for i, k in enumerate(map(tuple, np.round(x["V"], 7)))} for x in got["meshes"]}
    assert all((x["W"] > 0).sum(1).max() <= 4 and np.abs(x["W"].sum(1) - 1).max() < 1e-9 for x in got["meshes"])
    long = float(np.ptp(m.P, axis=0).max())
    for p in got["places"]:
        both = [X[p["caps"][s]] for s in ("body", "limb")]
        for side in p["caps"].values():
            c = next(x for x in got["meshes"] if x["name"] == side)
            other = f"skin_{c['piece']}"
            i = [at[other][tuple(k)] for k in np.round(c["V"], 7)]
            assert np.abs(X[side] - X[other][:, i]).max() < 1e-12, "the skin's edge and the cap are one"
        i = [at[p["caps"]["limb"]][tuple(k)] for k in np.round(next(x["V"] for x in got["meshes"] if x["name"] == p["caps"]["body"]), 7)]
        assert np.abs(both[0] - both[1][:, i]).max() < 1e-12, "and the two sides meet"
    # the pieces lie where the uncut skin does: a new corner is on an edge, and follows it
    mv, S = WO.Moves(m), WO.Surface(m.P, m.F, m.W, {})
    a, b = S.T[:, 0], S.T[:, 1]
    u = np.full((len(a), 1), 0.4)
    Q = S.X[a] * (1 - u) + S.X[b] * u
    W = mv.hang(Q, np.stack([S.X[a], S.X[b]], 1), np.stack([S.W[a], S.W[b]], 1), np.c_[1 - u, u])
    want = CL.skin(m, *bones, S.X, S.W)
    want = want[:, a] * (1 - u) + want[:, b] * u
    miss = lambda w: np.linalg.norm(CL.skin(m, *bones, Q, w) - want, axis=2).mean() / long
    assert miss(W) < 0.8 * miss(WO.four(S.W[a] * (1 - u) + S.W[b] * u))


def test_a_cut_that_takes_more_than_the_limb_is_not_offered(folder, monkeypatch):
    """The upper arm and thigh lie in the trunk: a plane across one goes through the body."""
    m = Model.load(folder / "model")
    monkeypatch.setattr(WO, "PLACES", {"front": (("shoulder", "top"),), "back": (("thigh", "top"),)})
    m.rig = {**m.rig, "legs": {k: [b for b in m.bone_names() if b.startswith(k.split("_")[0]) and b.endswith(k[-2:])] for k in m.rig["legs"]}, "chains": {}}
    got = WO.make(m)
    assert not got["places"] and len(got["left_out"]) == 4 and all(x["why"] for x in got["left_out"])
    with pytest.raises(Refused, match="no limb of this model can be cut"):
        WO.places(m)
    assert WO.looks({"bone": 0.4, "flesh": 0.5}) and WO.looks({"flesh": 0.5, "gap": 0.5}) and not WO.looks({"bone": 0.1, "flesh": 0.5})


def test_the_picture_puts_bone_over_tendon_over_flesh():
    ring = lambda r, k=24: r * np.c_[np.cos(np.arange(k) / k * 2 * np.pi), np.sin(np.arange(k) / k * 2 * np.pi)]
    Q = np.c_[ring(1.0), np.zeros(24)]
    c = WO.Cap(Q, np.ones((24, 1)), np.zeros(3), np.array([0, 0, 1.0]), None)
    part = lambda mat, r: ({"material": mat}, [c.flat(np.c_[ring(r), np.zeros(24)])])
    order = [part("bone", 0.3), part("flesh", 0.9), part("tendon", 0.5)]
    pic, uv, share, _ = WO.paint(c, order, 0.05, 0)
    h, w = pic.shape[:2]
    at = lambda x: pic[h // 2, int(w / 2 + x / 0.05)].astype(int)
    pale = lambda p: p[1] > 150
    assert pale(at(0.25)) and pale(at(0.4)) and not pale(at(0.7)) and at(0.7)[0] > 110, "bone, tendon, flesh from the middle out"
    assert share["bone"] == pytest.approx(0.09, abs=0.02) and share["tendon"] == pytest.approx(0.16, abs=0.03)
    assert uv.min() >= WO.EDGE - 1e-9 and (uv.max(0) <= np.array([w, h]) - WO.EDGE + 1).all()
    assert np.array_equal(pic, WO.paint(c, order, 0.05, 0)[0]), "the same every time"


def test_a_hollowed_outline_is_filled_exactly():
    p = np.array([[0, 0], [4, 0], [4, 3], [2, 0.5], [0, 3]], float)
    for q in (p, p[::-1]):
        F = WO.fill(q)
        a = [WO.area(q[f]) for f in F]
        assert len(F) == 3 and min(a) > 0 and sum(a) == pytest.approx(abs(WO.area(p)))
    assert not WO.crosses_itself(p) and WO.crosses_itself(p[[0, 2, 1, 3, 4]])


def test_saved_beside_the_whole_skin_and_checked(folder, tmp_path):
    d = tmp_path / "dog/edits/s"
    shutil.copytree(folder / "model", d / "model")
    w = Worker(d)
    w.ok("load")
    left, kept = w.ok("save", dir=str(tmp_path / "left")), w.ok("save", dir=str(tmp_path / "kept"), inside=True)
    assert "cuts" not in left and set(LEGS) <= set(kept["cuts"]["places"])
    pic = w.ok("look", views=["three_quarter"], show="cut", size=128)["pictures"][0]["path"]
    assert not np.array_equal(np.asarray(Image.open(pic)), np.asarray(Image.open(w.ok("look", views=["three_quarter"], size=128)["pictures"][0]["path"])))
    w.close()
    assert (tmp_path / "left/master.glb").read_bytes() == (tmp_path / "kept/master.glb").read_bytes()
    row = lambda: [r for r in check_master(tmp_path / "kept/master.glb", 64, 5000)["rows"] if "limb comes off" in r["text"]]
    assert [r["status"] for r in row()] == ["ok"]
    f = tmp_path / "kept/with_inside.glb"
    g = GLB.load(f)
    J = g.J
    assert [x["name"].split("_")[0] for x in J["meshes"][1:]] == sorted((x["name"].split("_")[0] for x in J["meshes"][1:]), key=["inside", "skin", "cap"].index)
    skin = J["meshes"][0]["primitives"][0]
    assert all(x["primitives"][0]["material"] == skin["material"] for x in J["meshes"] if x.get("name", "").startswith("skin_"))
    # a cap whose corners moved off the skin's edge is caught
    import hashlib
    cap = next(x for x in J["meshes"][1:] if x["name"] == "cap_front_l_upper_limb")
    v = J["bufferViews"][J["accessors"][cap["primitives"][0]["attributes"]["POSITION"]]["bufferView"]]
    b = bytearray(g.bin)
    at = np.frombuffer(b, np.float32, 3, v["byteOffset"]).copy() + np.float32(0.01)
    b[v["byteOffset"]:v["byteOffset"] + 12] = at.tobytes()
    bad = GLB(g.json_text, bytes(b), J).to_bytes()
    f.write_bytes(bad)
    doc = json.loads((tmp_path / "kept/asset.json").read_text())
    doc["inside"]["sha256"] = hashlib.sha256(bad).hexdigest()
    (tmp_path / "kept/asset.json").write_text(json.dumps(doc))
    assert row()[0]["status"] == "FAIL" and "cap_front_l_upper_limb" in row()[0]["text"]


def test_shown_in_present_without_the_whole_skin(folder, tmp_path):
    out = tmp_path / "cut.glb"
    assert pack.main(["--glb", str(folder / "model"), str(out), "--show", "cut"]) == 0
    J = GLB.load(out).J
    assert J["meshes"][0]["name"] == "skin_body" and [a["name"] for a in J["animations"]] == ["Walk"]
    named = {n["name"]: J["meshes"][n["mesh"]]["name"] for n in J["nodes"] if "mesh" in n}
    assert len(named) == len(J["meshes"]) and all(a == b for a, b in named.items()), "each node its own mesh, the whole skin's gone"


def test_a_smooth_skin_keeps_normals_of_length_one(folder):
    """Between two corners of a smooth model the mixed normal is short: check_master refuses such a file."""
    m = Model.load(folder / "model")
    out = m.P - np.array([0, float(m.P[:, 1].mean()), 0])
    m.A["NORMAL"] = (out / np.linalg.norm(out, axis=1, keepdims=True)).astype(np.float32)
    got = WO.make(m, ["front_l_lower"])
    assert got["places"]
    for x in got["meshes"]:
        for k in ("N", "TANGENT"):
            if k in x:
                assert np.abs(np.linalg.norm(x[k][:, :3], axis=1) - 1).max() < 1e-5, (x["name"], k)


def test_the_cut_moves_along_to_where_the_bone_shows(folder):
    """A forearm's bone runs out to a needle at the elbow: the middle of the limb would show next to none of it."""
    m = Model.load(folder / "model")
    p = next(p for p in WO.places_of(m) if p["name"] == "front_l_upper")
    before = WO.make(m, ["front_l_upper"])["places"][0]
    axis = p["b"] - p["a"]
    for x in m.inside["parts"]:
        t = (x["V"] - p["a"]) @ axis / (axis @ axis)
        on = p["a"] + t[:, None] * axis
        if np.linalg.norm(x["V"] - on, axis=1).max() < 0.5 * np.linalg.norm(axis) and -0.3 < t.min() and t.max() < 1.3:
            x["V"] = on + (x["V"] - on) * np.clip(t, 0.1, 1)[:, None]
    after = WO.make(m, ["front_l_upper"])["places"][0]
    assert after["along"] > before["along"] + 0.02 and after["bends"] <= WO.BENT and after["shows"]["metal"] > 0


def test_a_hoof_that_is_a_piece_of_its_own_goes_with_the_limb_and_the_face_shows_its_own_tile(folder):
    m = Model.load(folder / "model")
    foot = next(b for b in reversed(m.rig["legs"]["front_l"]))
    at = np.array(next(b for b in m.bones if b["name"] == foot)["head"], float)
    r = 0.004 * np.array([[1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1]], float)
    V = (at + r)[[0, 1, 2, 0, 3, 1, 0, 2, 3, 1, 3, 2]]
    k = len(m.P)
    m.P, m.F = np.concatenate([m.P, V]), np.concatenate([m.F, k + np.arange(12).reshape(-1, 3)])
    m.W = np.concatenate([m.W, np.tile(np.eye(m.W.shape[1])[m.bone_names().index(foot)], (12, 1))])
    m.A = {n: np.concatenate([a, np.repeat(a[:1], 12, 0)]) for n, a in m.A.items()}
    got = WO.make(m, ["front_l_upper"])
    has = {x["piece"]: {tuple(v) for v in np.round(x["V"], 6)} for x in got["meshes"] if x["kind"] == WO.SKIN}
    want = {tuple(v) for v in np.round(V, 6)}
    assert want <= has["front_l_end"] and not want & has["body"]
    H, W = got["picture"].shape[:2]
    for c in (x for x in got["meshes"] if x["kind"] == WO.CAP):     # one scale of picture all over: nothing turned, stretched or swapped
        T, U = c["V"].reshape(-1, 3, 3), (c["UV"] * [W, H]).reshape(-1, 3, 2)
        long = np.linalg.norm(T - np.roll(T, 1, 1), axis=2)
        assert np.linalg.norm(U - np.roll(U, 1, 1), axis=2) == pytest.approx(long * (np.linalg.norm(U[0, 0] - U[0, 2]) / long[0, 0]), rel=1e-4)
