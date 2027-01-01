"""The edit worker (stages/edit/worker.py) driven over its JSON lines as the app core drives it (docs/edit-worker.md),
on a made-up textured animal (tests/textured.py). Every command, its refusals (unknown names refused with the valid
ones; a refusal changes nothing), and a save that check_master passes with all four maps kept byte for byte. No
asset, no model, no window."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import paths  # noqa: E402,F401
import clips as CL  # noqa: E402
import robot  # noqa: E402
import rods  # noqa: E402
import textured as TX  # noqa: E402
from driver import ROOT, Worker, check_master  # noqa: E402
from glb import GLB, material_maps  # noqa: E402
from model import Model  # noqa: E402

JAW = {"and": [{"box": {"min": [-0.06, 0.49, 0.37], "max": [0.06, 0.6, 0.55]}},
               {"plane": {"point": [0, 0.54, 0.45], "normal": [0, 1, 0], "side": "below"}}]}


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return TX.master(tmp_path_factory.mktemp("made"))


def start(made: Path, tmp: Path, name="s1") -> Worker:
    w = Worker(tmp / "asset" / "edits" / name)
    w.ok("open", master=str(made / "master.glb"), asset_json=str(made / "asset.json"), stem="animal", kind="animal",
         height_m=0.75, budget=1107)
    return w


def image_bytes(path: Path) -> dict:
    g = GLB.load(path)
    out = {}
    for name, info in material_maps(g.J["materials"][0]).items():
        img = g.J["images"][g.J["textures"][info["index"]]["source"]]
        out[name] = hashlib.sha256(g.view_bytes(img["bufferView"])).hexdigest()
    return out


def state(w: Worker) -> bytes:
    return (w.session / "model" / "state.json").read_bytes() + (w.session / "model" / "mesh.npz").read_bytes()


def fails(rep: dict) -> list:
    return [(r["id"], r["text"]) for r in rep["rows"] if r["status"] == "FAIL"]


def test_hello_and_unknown_commands(made, tmp_path):
    w = start(made, tmp_path)
    assert w.hello["hello"] == "pipeline-edit-worker" and w.hello["protocol"] == 1
    for c in ("look", "measure", "slice", "paint_at", "select", "selections", "cut", "rig_auto", "bone_add", "bone_set",
              "skin_auto", "weights", "clip", "keys", "walk", "trot", "frames", "check_motion", "open", "load", "save", "summary", "quit"):
        assert c in w.hello["commands"], c
    ans = w.ask("sculpt")
    assert not ans["ok"] and "look" in ans["valid"]
    assert w.close() == 0


def test_open_summary_and_unchanged_save_passes(made, tmp_path):
    w = start(made, tmp_path)
    s = w.ok("summary")
    assert s["open_edges"] == 0 and s["pieces"] == 1 and s["maps"] == ["baseColor", "metallicRoughness", "normal", "occlusion"]
    assert s["skinned"] is False and s["kind"] == "animal" and s["changed"] is None
    out = tmp_path / "out"
    res = w.ok("save", dir=str(out))
    assert res["files"] == ["master.glb", "asset.json"] and res["rigged"] is False
    rep = check_master(out / "master.glb", 64, 5000)
    assert rep["passed"], fails(rep)
    assert image_bytes(out / "master.glb") == image_bytes(made / "master.glb")
    doc = json.loads((out / "asset.json").read_text())
    assert doc["master"]["from"]["sha256"] == hashlib.sha256((made / "master.glb").read_bytes()).hexdigest()
    assert doc["rig"] is None and doc["static"] is True and doc["engines"] == {}


def test_look_views_and_refusals(made, tmp_path):
    w = start(made, tmp_path)
    r = w.ok("look", views=["front", "right", {"from": [-1, 0.5, 0.4], "at": [0, 0.5, 0.4]}], ticks=True, size=128)
    assert [p["name"] for p in r["pictures"]] == ["look-front", "look-right", "look-camera2"]
    for p in r["pictures"]:
        im = Image.open(tmp_path / "asset" / p["rel"])
        assert im.size == (128, 128)
        assert p["rel"].startswith("edits/s1/pictures/")
    bad = w.ask("look", views=["side"])
    assert not bad["ok"] and "three_quarter" in bad["valid"]
    bad = w.ask("look", colour_by="weight:jaw")
    assert not bad["ok"] and "skin_auto" in bad["error"]
    bad = w.ask("look", highlight="nothing")
    assert not bad["ok"] and bad["valid"] == []
    # a picture is never drawn over: the same id twice (a new worker counts from 1 again) gets a new name
    w2 = Worker(w.session)
    w2.ok("load")
    r2 = w2.ok("look", views=["front"], size=64)
    assert r2["pictures"][0]["rel"] == "edits/s1/pictures/0002-look-front-2.png", r2


def test_measure_slice_paint(made, tmp_path):
    w = start(made, tmp_path)
    b = w.ok("measure", what="bounds")
    assert b["size"] == [0.2, 0.75, 1.075]
    assert w.ok("measure", what="height")["real_height_m"] == 0.75
    assert w.ok("measure", what="distance", a=[0, 0, 0], b=[0, 0.3, 0.4])["distance_m"] == 0.5
    assert not w.ask("measure", what="distance", a=[0, 0, 0])["ok"]
    sl = w.ok("slice", axis="y", bins=30)
    assert len(sl["bands"]) == 30 and not any(b["gap"] for b in sl["bands"])
    # between the legs there is nothing: a box across that gap has empty bands
    sl = w.ok("slice", axis="x", bins=8, within={"min": [-0.1, 0.0, 0.17], "max": [0.1, 0.2, 0.26]})
    assert any(b["gap"] for b in sl["bands"])
    p = w.ok("paint_at", box={"min": [-0.06, 0.5, 0.37], "max": [0.06, 0.6, 0.55]})
    assert p["darkest"]["colour"] == list(TX.LIPS) and p["darkest"]["brightness"] < 0.1
    assert w.ok("paint_at", point=[0, 0.3, -0.2])["colour"] == list(TX.COAT)
    assert not w.ask("paint_at", point=[0, 0, 0], box={"min": [0, 0, 0], "max": [1, 1, 1]})["ok"]


def test_select_forms_and_refusals(made, tmp_path):
    w = start(made, tmp_path)
    before = state(w)
    r = w.ok("select", name="head", where={"box": {"min": [-0.1, 0.5, 0.3], "max": [0.1, 0.8, 0.6]}})
    assert r["triangles"] > 0 and r["summary"]["selections"] == ["head"] and r["pictures"]
    assert state(w) != before
    n_head = r["triangles"]
    r = w.ok("select", name="not_head", where={"not": {"selection": "head"}})
    assert r["triangles"] == r["summary"]["triangles"] - n_head
    r = w.ok("select", name="ball", where={"sphere": {"centre": [0, 0.6, 0.45], "radius": 0.06}})
    both = w.ok("select", name="both", where={"and": [{"selection": "head"}, {"selection": "ball"}]})
    either = w.ok("select", name="either", where={"or": [{"selection": "head"}, {"selection": "ball"}]})
    assert both["triangles"] <= r["triangles"] <= either["triangles"]
    assert w.ok("select", name="all", where={"piece": 0})["triangles"] == r["summary"]["triangles"]
    up = w.ok("select", name="up", where={"plane": {"point": [0, 0.4, 0], "normal": [0, 1, 0]}})
    down = w.ok("select", name="down", where={"plane": {"point": [0, 0.4, 0], "normal": [0, 1, 0], "side": "below"}})
    assert up["triangles"] + down["triangles"] == up["summary"]["triangles"]
    before = state(w)
    for where, valid in (({"selection": "nope"}, "head"), ({"piece": 3}, "0"), ({"cube": {}}, "box")):
        ans = w.ask("select", name="x", where=where)
        assert not ans["ok"] and valid in ans["valid"], ans
    assert not w.ask("select", name="rest", where={"piece": 0})["ok"]
    assert not w.ask("select", name="empty", where={"sphere": {"centre": [5, 5, 5], "radius": 0.1}})["ok"]
    assert state(w) == before, "a refusal changes nothing"
    names = [s["name"] for s in w.ok("selections")]
    assert names == ["head", "not_head", "ball", "both", "either", "all", "up", "down"]


def cut_jaw(w: Worker) -> dict:
    w.ok("select", name="lower_jaw", where=JAW)
    return w.ok("cut", between=["lower_jaw", "rest"], cap={"paint": "darkest", "inside": True})


def test_cut_in_place_keeps_paint_and_closes(made, tmp_path):
    w = start(made, tmp_path)
    s0 = w.ok("summary")
    w.ok("select", name="lower_jaw", where=JAW)
    before = state(w)
    bad = w.ask("cut", between=["lower_jaw", "rest"], cap={"paint": [0, 255, 0]})
    assert not bad["ok"] and "no texel near" in bad["error"]
    assert state(w) == before
    r = cut_jaw(w)
    assert r["open_edges"] == 0 and r["summary"]["open_edges"] == 0
    assert r["caps"] == ["lower_jaw_cap", "lower_jaw_cap_rest"] and r["cap_triangles"] > 0
    assert r["cap_paint"]["rgb"] == list(TX.LIPS)
    assert r["summary"]["triangles"] == s0["triangles"] + r["triangles_added"]
    assert r["summary"]["pieces"] == 2, "the jaw is cut free all round"
    # the cap triangles show the lips' texel, and every other triangle's paint is where it was
    out = tmp_path / "out"
    w.ok("save", dir=str(out))
    rep = check_master(out / "master.glb", 64, 5000)
    assert rep["passed"], fails(rep)
    assert image_bytes(out / "master.glb") == image_bytes(made / "master.glb"), "all four maps kept byte for byte"
    g = GLB.load(out / "master.glb")
    prim = g.J["meshes"][0]["primitives"][0]
    uv = g.accessor(prim["attributes"]["TEXCOORD_0"])
    tex = np.asarray(Image.open(__import__("io").BytesIO(g.view_bytes(g.J["images"][0]["bufferView"]))).convert("RGB"))
    px = tex[(uv[:, 1] * 64).astype(int), (uv[:, 0] * 64).astype(int)]
    lips = (px == TX.LIPS).all(1)
    assert lips.sum() >= 3 * r["cap_triangles"], "every cap corner sits in a lips texel"
    # a cut through the plane: no triangle of the jaw has a corner above the lip plane, none of the rest below it
    # inside the box (the border follows the plane)
    sel = {s["name"]: s for s in w.ok("selections")}
    assert sel["lower_jaw"]["triangles"] > sel["lower_jaw_cap"]["triangles"]
    bad = w.ask("cut", between=["lower_jaw", "lower_jaw"])
    assert not bad["ok"] and "rest" in bad["valid"]
    bad = w.ask("cut", between=["mouth", "rest"])
    assert not bad["ok"] and "lower_jaw" in bad["valid"]
    bad = w.ask("cut", between=["lower_jaw", "rest"])
    assert not bad["ok"] and "do not touch" in bad["error"], "cut free already"


def test_cut_along_a_plane_alone(made, tmp_path):
    w = start(made, tmp_path)
    r = w.ok("cut", plane={"point": [0, 0.3, 0], "normal": [0, 1, 0]})
    assert r["open_edges"] == 0 and r["pieces"] >= 2
    assert {"above", "below"} <= set(r["summary"]["selections"])


def test_rig_refusals_and_bones(made, tmp_path):
    w = start(made, tmp_path)
    bad = w.ask("rig_auto", kind="vehicle")
    assert not bad["ok"] and bad["valid"] == ["animal"] and "vehicle" in bad["error"]
    bad = w.ask("clip", name="Bark", seconds=1)
    assert not bad["ok"] and "skeleton" in bad["error"]
    r = w.ok("rig_auto")
    names = [j["name"] for j in r["joints"]]
    assert {"root", "hips", "head", "jaw", "tail_1", "front_upper_l", "back_toe_r"} <= set(names)
    assert not w.ask("rig_auto")["ok"]
    bad = w.ask("bone_add", name="jaw", parent="head", head=[0, 0.5, 0.4], tail=[0, 0.5, 0.5])
    assert not bad["ok"] and "jaw" in bad["valid"]
    bad = w.ask("bone_add", name="tongue", parent="mouth", head=[0, 0.5, 0.4], tail=[0, 0.5, 0.5])
    assert not bad["ok"] and "head" in bad["valid"]
    r = w.ok("bone_add", name="tongue", parent="jaw", head=[0, 0.53, 0.4], tail=[0, 0.53, 0.5])
    assert r["bone"]["parent"] == "jaw"
    bad = w.ask("bone_set", name="head", parent="tongue")
    assert not bad["ok"] and "cannot hang from itself" in bad["error"]
    r = w.ok("bone_set", name="jaw", head=[0, 0.55, 0.375], tail=[0, 0.52, 0.52])
    assert r["bone"]["head"] == [0, 0.55, 0.375]


def rig_and_bark(w: Worker, loop_end: float = 0.0) -> None:
    cut_jaw(w)
    w.ok("rig_auto")
    w.ok("bone_set", name="jaw", head=[0, 0.55, 0.375], tail=[0, 0.52, 0.52])
    r = w.ok("skin_auto")
    assert r["corners_weighted"] == r["corners"]
    w.ok("weights", bone="jaw", select="lower_jaw", value=1, blend=0.02)
    w.ok("weights", bone="head", select="lower_jaw_cap_rest", value=1)
    w.ok("clip", name="Bark", seconds=1.0, fps=30, loop=True)
    w.ok("keys", clip="Bark", bone="jaw", channel="rx", keys=[[0, 0], [0.3, 0, "hold"], [0.45, 30, "back"], [0.8, 0, "inout"], [1.0, loop_end]])
    w.ok("keys", clip="Bark", bone="head", channel="rx", keys=[[0, 0], [0.25, 6, "out"], [0.45, -8, "back"], [1.0, 0, "inout"]])


def test_skin_weights_and_motion(made, tmp_path):
    w = start(made, tmp_path)
    rig_and_bark(w)
    import model as MD
    m = MD.Model.load(w.session / "model")
    j = m.bone_names().index("jaw")
    jaw = np.unique(m.F[m.sel["lower_jaw"]["tris"]])
    assert np.allclose(m.W[jaw, j], 1), "the cut-free jaw goes with the jaw bone alone"
    pal = np.unique(m.F[m.sel["lower_jaw_cap_rest"]["tris"]])
    assert np.allclose(m.W[pal, m.bone_names().index("head")], 1)
    # the mouth opens: lips together at rest, apart with the jaw open (as the animate work's test measured it)
    top = (m.P[:, 2] > 0.47) & (np.abs(m.P[:, 0]) < 0.06)
    lower = top & np.isin(np.arange(len(m.P)), jaw) & (m.P[:, 1] > 0.53)
    upper = top & ~np.isin(np.arange(len(m.P)), jaw) & (m.P[:, 1] < 0.56) & (m.P[:, 1] > 0.535)
    X = CL.posed(m, "Bark", [0.0, 0.45])
    gap = lambda X_: float(X_[upper, 1].min() - X_[lower, 1].max())
    assert gap(X[0]) < 0.005 and gap(X[1]) > 0.02, (gap(X[0]), gap(X[1]))
    rows = {r["check"]: r for r in w.ok("check_motion", clip="Bark")["rows"]}
    assert all(r["status"] != "fail" for r in rows.values()), rows
    assert rows["loop"]["status"] == "ok" and rows["tear"]["status"] == "ok" and rows["bind"]["status"] == "ok"
    assert rows["loop_speed"]["status"] == "ok" and "speed" in rows["loop_speed"]["text"]
    assert 25 <= rows["range_jaw"]["value"] <= 40
    fr = w.ok("frames", clip="Bark", count=6, view="right")
    assert len(fr["times"]) == 6 and fr["times"][-1] < 1.0, "a looping clip's sheet leaves out the end (it is the start)"
    assert Image.open(tmp_path / "asset" / fr["pictures"][0]["rel"]).size == (4 * 320, 2 * 320)
    assert w.ok("look", colour_by="weight:jaw", size=96)["pictures"]
    assert w.ok("look", colour_by="bone", clip="Bark", time=0.45, size=96)["pictures"]
    # saved: rigged, one clip, passes check_master with all four maps kept
    out = tmp_path / "out"
    res = w.ok("save", dir=str(out))
    assert res["rigged"] and res["clips"] == ["Bark"]
    rep = check_master(out / "master.glb", 64, 5000)
    assert rep["passed"], fails(rep)
    ids = {r["id"]: r for r in rep["rows"]}
    assert ids["no_dense"]["status"] == "ok" and ids["no_extra_bytes"]["status"] == "ok" and ids["rig"]["status"] == "ok"
    assert image_bytes(out / "master.glb") == image_bytes(made / "master.glb")
    doc = json.loads((out / "asset.json").read_text())
    assert doc["rig"]["clips"] == ["Bark"] and doc["static"] is False and doc["mesh"]["triangles"] == res["summary"]["triangles"]


def test_a_loop_that_does_not_close_fails_its_check(made, tmp_path):
    w = start(made, tmp_path)
    rig_and_bark(w, loop_end=12)
    rows = {r["check"]: r for r in w.ok("check_motion", clip="Bark")["rows"]}
    assert rows["loop"]["status"] == "fail"


def test_keys_eases_and_refusals(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("rig_auto")
    w.ok("clip", name="Nod", seconds=1.0)
    assert not w.ask("clip", name="Nod", seconds=1.0)["ok"]
    before = state(w)
    for args, valid in ((dict(bone="snout", channel="rx", keys=[[0, 0]]), "head"),
                        (dict(bone="head", channel="rw", keys=[[0, 0]]), "rx"),
                        (dict(bone="head", channel="rx", keys=[[0, 0, "elastic"]]), "spring")):
        ans = w.ask("keys", clip="Nod", **args)
        assert not ans["ok"] and valid in ans["valid"], ans
    ans = w.ask("keys", clip="Walk", bone="head", channel="rx", keys=[[0, 0]])
    assert not ans["ok"] and ans["valid"] == ["Nod"]
    assert not w.ask("keys", clip="Nod", bone="head", channel="rx", keys=[[0, 0], [2, 5]])["ok"]
    assert not w.ask("keys", clip="Nod", bone="head", channel="rx", keys=[[0.5, 0], [0.5, 5]])["ok"]
    assert state(w) == before, "a refusal changes nothing"
    t = np.linspace(0, 1, 101)
    back = CL.curve([[0, 0], [1, 10, "back"]], t)
    assert back.max() > 10.5 and abs(back[-1] - 10) < 1e-9, "back goes past its key and settles on it"
    hold = CL.curve([[0, 0], [1, 10, "hold"]], t)
    assert hold[99] == 0 and hold[100] == 10
    step = CL.curve([[0, 0], [1, 10, "step"]], t)
    assert step[1] == 10
    spring = CL.curve([[0, 0], [1, 10, "spring"]], t)
    assert spring.max() > 10 and abs(spring[-1] - 10) < 1e-9
    inn, out = CL.curve([[0, 0], [1, 10, "in"]], [0.5]), CL.curve([[0, 0], [1, 10, "out"]], [0.5])
    assert inn[0] < 5 < out[0]
    r = w.ok("keys", clip="Nod", bone="head", channel="y", keys=[[0, 0], [0.5, 0.02, "inout"], [1, 0]])
    assert r["unit"] == "metres" and r["range"] == [0.0, 0.02]


def test_a_model_is_drawn_as_a_glb_at_any_point_of_an_edit(made, tmp_path):
    """pack.py --glb, which the app's `present` runs (docs/decisions.md D58): bare, half rigged, and with a clip."""
    w = start(made, tmp_path)
    model, out = w.session / "model", tmp_path / "out"
    out.mkdir()

    def draw(*pairs):
        r = subprocess.run([sys.executable, "-B", str(HERE.parent / "pack.py"), "--glb", *map(str, pairs)], capture_output=True, text=True)
        return r.returncode, [json.loads(x) for x in r.stdout.splitlines()], r.stderr
    before = state(w)
    assert draw(model, out / "bare.glb") == (0, [{"ok": True}], "")
    assert state(w) == before
    w.ok("rig_auto")
    w.ok("clip", name="Bark", seconds=1, loop=True)
    # bones without weights, a clip without keys: neither is in the file yet
    assert draw(model, out / "half.glb")[1] == [{"ok": True}]
    w.ok("skin_auto")
    w.ok("keys", clip="Bark", bone="jaw", channel="rx", keys=[[0, 0], [0.5, 20], [1, 0]])
    assert draw(model, out / "a.glb", model, out / "b.glb")[1] == [{"ok": True}] * 2
    bare, half, a = (GLB.load(out / f"{n}.glb").J for n in ("bare", "half", "a"))
    for j in (bare, half):
        assert j["meshes"] and not j.get("skins") and not j.get("animations")
    assert a["skins"] and [c["name"] for c in a["animations"]] == ["Bark"]
    assert (out / "a.glb").read_bytes() == (out / "b.glb").read_bytes()
    assert draw("--help")[0] == 2


def test_a_new_worker_carries_on_with_load(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="head", where={"box": {"min": [-0.1, 0.5, 0.3], "max": [0.1, 0.8, 0.6]}})
    w.ok("rig_auto")
    w.p.kill()
    w2 = Worker(w.session)
    s = w2.ok("load")
    assert s["selections"] == ["head"] and "jaw" in s["joints"]
    assert w2.ok("look", highlight="head", size=64)["pictures"]


def test_a_rigged_master_is_refused_on_open(made, tmp_path):
    w = start(made, tmp_path)
    rig_and_bark(w)
    out = tmp_path / "v3"
    w.ok("save", dir=str(out))
    w2 = Worker(tmp_path / "asset" / "edits" / "s2")
    ans = w2.ask("open", master=str(out / "master.glb"), asset_json=None, stem="animal", kind="animal", height_m=None, budget=1107)
    assert not ans["ok"] and "already rigged" in ans["error"]


def test_a_cut_between_two_selections_stays_one_closed_piece(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="lower_jaw", where=JAW)
    up = {"and": [JAW["and"][0], {"plane": {**JAW["and"][1]["plane"], "side": "above"}}]}
    w.ok("select", name="upper_lip", where=up)
    r = w.ok("cut", between=["lower_jaw", "upper_lip"], cap={"paint": "darkest", "inside": True})
    assert r["open_edges"] == 0 and r["pieces"] == 1 and r["loops"] == 0
    assert r["caps"] == ["lower_jaw_cap", "upper_lip_cap"]
    pics = w.ok("look", colour_by="part", size=96)["pictures"]
    assert pics
    out = tmp_path / "out"
    w.ok("save", dir=str(out))
    rep = check_master(out / "master.glb", 64, 5000)
    assert rep["passed"], fails(rep)


def test_a_rig_made_by_hand_plays_from_the_file_as_posed(made, tmp_path):
    """bone_add from no skeleton, skin_auto with every bone allowed, keys on turns and moves, a two-bone skeleton
    (fewer than glTF's four weights a corner) saved and played back from the file alone."""
    import check as CK
    import model as MD
    w = start(made, tmp_path)
    bad = w.ask("bone_add", name="body", head=[0, 0.3, 0], tail=[0, 0.3, 0])
    assert not bad["ok"] and "length" in bad["error"]
    w.ok("bone_add", name="body", head=[0, 0.3, -0.3], tail=[0, 0.3, 0.2])
    bad = w.ask("bone_add", name="nose", head=[0, 0.6, 0.3], tail=[0, 0.6, 0.5])
    assert not bad["ok"] and "body" in bad["valid"]
    w.ok("bone_add", name="nose", parent="body", head=[0, 0.6, 0.3], tail=[0, 0.6, 0.5])
    r = w.ok("skin_auto")
    assert r["corners_weighted"] == r["corners"] and set(r["bones_used"]) == {"body", "nose"} and "every bone" in r["how"]
    w.ok("clip", name="Bob", seconds=1.0, fps=24, loop=True)
    w.ok("keys", clip="Bob", bone="body", channel="y", keys=[[0, 0], [0.5, 0.03, "inout"], [1, 0, "inout"]])
    w.ok("keys", clip="Bob", bone="nose", channel="ry", keys=[[0, 0], [0.5, 25, "spring"], [1, 0]])
    w.ok("keys", clip="Bob", bone="nose", channel="rx", keys=[[0, 0], [0.25, -10, "back"], [1, 0]])
    rows = {x["check"]: x for x in w.ok("check_motion", clip="Bob")["rows"]}
    assert rows["bind"]["status"] == "ok" and rows["loop"]["status"] == "ok" and rows["tear"]["status"] == "ok"
    assert "body_off_ground" not in rows, "no legs, no body-on-the-ground row"
    out = tmp_path / "out"
    w.ok("save", dir=str(out))
    rep = check_master(out / "master.glb", 64, 5000)
    assert rep["passed"], fails(rep)
    m = MD.Model.load(w.session / "model")
    pl = CK.Player(out / "master.glb")
    times, ovs = pl.frames(pl.g.J["animations"][0])
    for f in (6, 12, 18):
        Xf = pl.skin(pl.world(ovs[f]))
        Xs = CL.posed(m, "Bob", [times[f]])[0][m.F.ravel()]
        assert np.abs(Xf - Xs).max() < 1e-4, (f, np.abs(Xf - Xs).max())


def test_ruler_labels_the_models_own_coordinates():
    """A tick under a point reads that point's own coordinate, also where the screen runs along a negative axis (the
    cold run's camera from +x labelled the nose at z -0.50; it is at +0.50)."""
    import raster as RA
    lo, hi = np.array([-0.2, 0.0, -0.4]), np.array([0.2, 0.6, 0.5])
    nose = np.array([0.0, 0.53, 0.5])
    cams = {v: RA.named(v, lo, hi) for v in RA.VIEWS} | {"camera +x": RA.custom([0.7, 0.53, 0.42], [0, 0.53, 0.42])}
    seen = 0
    for name, cam in cams.items():
        sx, sy, _ = cam.project(nose[None], 512)
        for along_x, px, value, major, axis in RA.ruler_ticks(cam, 512):
            if not (major and axis):
                continue
            # the model point on this tick's line, at the nose's place on the other axis
            frac = px / 512 if along_x else 1 - px / 512
            q = cam.c + (cam.r if along_x else cam.u) * ((frac - 0.5) * 2 * cam.half)
            k = "xyz".index(axis[1])
            assert abs(q[k] - value) < 1e-6, (name, axis, value, q)
            seen += 1
        # and the nose itself: on the camera from +x, the horizontal ticks nearest it read about +0.5
        if name == "camera +x":
            near = min((t for t in RA.ruler_ticks(cam, 512) if t[0] and t[3]), key=lambda t: abs(t[1] - sx[0]))
            assert near[4] == "-z" and abs(near[2] - 0.5) < 0.06, near
    assert seen > 20


def test_look_wire_sheet_and_paths(made, tmp_path):
    w = start(made, tmp_path)
    plain = w.ok("look", views=["right"], size=128)["pictures"][0]
    wired = w.ok("look", views=["right"], size=128, wire=True)["pictures"][0]
    a = np.asarray(Image.open(plain["path"])).astype(int)
    b = np.asarray(Image.open(wired["path"])).astype(int)
    assert (np.abs(a - b).sum(2) > 30).mean() > 0.01, "the wire shows"
    assert Path(plain["path"]).is_absolute() and Path(plain["path"]) == (tmp_path / "asset" / plain["rel"]).resolve()
    sh = w.ok("look", views=["front", "right", "top"], size=96, sheet=True)["pictures"]
    assert [p["name"] for p in sh] == ["look-sheet"] and Image.open(sh[0]["path"]).size == (288, 96)


def test_kind_from_the_assets_own_words(made, tmp_path):
    """No kind set and none guessed with the height: the asset's name says it (a dog is an animal), as make-asset reads
    it. The kind's triangle budget (or the setting faces) is kept with the model, but the summary does not give it:
    an edit has no triangle budget (D41); the summary gives the count and the count it opened with."""
    def budget(w):
        return json.loads((w.session / "model" / "state.json").read_text())["meta"]["budget"]

    w = Worker(tmp_path / "dog" / "edits" / "s1")
    s = w.ok("open", master=str(made / "master.glb"), stem="dog", kind=None, settings={"kind": None, "faces": None})
    assert s["kind"] == "animal" and budget(w) == 1107 and "dog" in s["kind_from"], s
    assert "budget" not in s and s["triangles_from"] == s["triangles"]
    w2 = Worker(tmp_path / "truck" / "edits" / "s1")
    s = w2.ok("open", master=str(made / "master.glb"), stem="truck", settings={"kind": None, "faces": None})
    assert s["kind"] == "vehicle" and budget(w2) == 2000, s
    w3 = Worker(tmp_path / "truck" / "edits" / "s2")
    s = w3.ok("open", master=str(made / "master.glb"), stem="truck", settings={"kind": "prop", "faces": 900})
    assert (s["kind"], s["kind_from"], budget(w3)) == ("prop", "set", 900), s


def test_cut_refusals_say_how(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="lower_jaw", where=JAW)
    both = w.ask("cut", between=["lower_jaw", "rest"], plane={"point": [0, 0.5, 0], "normal": [0, 1, 0]})
    assert not both["ok"] and "WHOLE model" in both["error"] and "and: [{box" in both["error"], both


def test_weights_say_spots_set_and_corners_changed(made, tmp_path):
    w = start(made, tmp_path)
    rig_and_bark(w)
    again = w.ok("weights", bone="jaw", select="lower_jaw", value=1)
    assert again["spots_set"] > 0 and again["corners_changed"] == 0
    assert "already had that weight" in again["summary"]["changed"], again["summary"]["changed"]


# ---- trot (D83) -------------------------------------------------------------------------------------------------------
LEGS = ("front_l", "front_r", "back_l", "back_r")


@pytest.fixture(scope="module")
def moving(made, tmp_path_factory):
    """(worker, the trot's answer): the made-up animal, 1.4 m tall, with a walk and a trot."""
    w = Worker(tmp_path_factory.mktemp("moving") / "animal" / "edits" / "s")
    w.ok("open", master=str(made / "master.glb"), asset_json=str(made / "asset.json"), stem="animal", kind="animal", height_m=1.4, budget=1107)
    w.ok("rig_auto"), w.ok("skin_auto"), w.ok("walk")
    return w, w.ok("trot")


def judged(w: Worker, clip: str) -> dict:
    return {r["check"]: r for r in w.ok("check_motion", clip=clip)["rows"]}


def spoilt(w: Worker, tmp: Path, change) -> dict:
    """check_motion's rows for the trot after change(model, clip), on a copy of the session."""
    shutil.copytree(w.session / "model", tmp / "s" / "model")
    m = Model.load(tmp / "s" / "model")
    change(m, CL.clip_of(m, "Trot"))
    m.write(tmp / "s" / "model")
    c = Worker(tmp / "s")
    c.ok("load")
    out = judged(c, "Trot")
    c.close()
    return out


def test_trot_makes_a_second_clip_beside_the_walk(moving):
    w, r = moving
    s = w.ok("summary")
    assert r["clip"]["name"] == "Trot" and r["clip"]["loop"] and r["clip"]["locomotion"] == "in_place" and r["clips"] == s["clips"] == ["Walk", "Trot"]
    assert r["notes"] == [] and r["stride_cut"] == 1 and r["real_height_m"] == 1.4
    assert r["speed_at_real_height_m_per_s"] == pytest.approx(r["clip"]["speed_m_per_s"] * 1.4 / s["height_m"], rel=1e-3)
    for said in ("made Trot", f"{r['clip']['speed_m_per_s']:.2f} m/s", f"{r['speed_at_real_height_m_per_s']:.2f} m/s at its real height"):
        assert said in r["summary"]["changed"], r["summary"]["changed"]
    assert not w.ok("frames", clip="Trot", count=4)["zoomed"], "the whole animal is in the picture"
    walk = json.dumps(CL.clip_of(Model.load(w.session / "model"), "Walk"))
    again = w.ok("trot")
    m = Model.load(w.session / "model")
    assert again["clips"] == ["Walk", "Trot"] and again["summary"]["changed"].startswith("remade Trot")
    assert json.dumps(CL.clip_of(m, "Walk")) == walk and [c["gait"] for c in m.clips] == ["walk", "trot"]


def test_check_motion_passes_a_trot_as_it_is_made(moving):
    """Its moments in the air and its larger turns are no faults. (The plain skin of these tests, without muscle, does stretch.)"""
    rows = judged(moving[0], "Trot")
    bad = {k: r["text"] for k, r in rows.items() if r["status"] != "ok" and k not in ("stretch", "triangles", "turned_over")}
    assert not bad and {"in_air", "pairs", "landing"} <= set(rows)
    assert rows["in_air"]["value"] > 0.12 and rows["pairs"]["value"] == 0 and rows["landing"]["value"] < 6
    assert not {"in_air", "pairs", "landing"} & set(judged(moving[0], "Walk")), "a walk is not asked to be a trot"


def late(c: dict, bones, share: float) -> None:
    """The keys of these bones' turns moved later round the loop."""
    for b in bones:
        for ch, keys in c["channels"].get(b, {}).items():
            v = np.roll([k[1] for k in keys[:-1]], int(round(share * (len(keys) - 1))))
            c["channels"][b][ch] = [[k[0], float(x), "linear"] for k, x in zip(keys, [*v, v[0]])]


def test_check_motion_says_what_is_wrong_with_a_trot(moving, tmp_path):
    w = moving[0]
    fast = spoilt(w, tmp_path / "a", lambda m, c: c.update(speed_m_per_s=1.5 * c["speed_m_per_s"]))
    assert all(fast[f"foot_{leg}"]["status"] == "warn" for leg in LEGS), "the feet slide at another speed"
    limp = spoilt(w, tmp_path / "b", lambda m, c: late(c, ("front_upper_l", "front_lower_l", "front_foot_l", "front_toe_l"), 0.25))
    assert limp["pairs"]["status"] == "warn" and "front_l and back_r" in limp["pairs"]["text"]

    def flat(m, c):
        y = c["channels"]["hips"]["y"]
        c["channels"]["hips"]["y"] = [[k[0], float(np.mean([q[1] for q in y])), "linear"] for k in y]

    assert spoilt(w, tmp_path / "c", flat)["in_air"]["status"] == "warn", "a body that does not rise"

    def folded(m, c):
        c["channels"]["front_foot_r"]["rx"] = [[t, v + 35, e] for t, v, e in c["channels"]["front_foot_r"]["rx"]]

    buckled = spoilt(w, tmp_path / "d", folded)
    assert buckled["landing"]["status"] == "warn" and "front_r" in buckled["landing"]["text"] and buckled["range_front_foot_r"]["status"] == "warn"


def test_what_trot_refuses(made, tmp_path):
    w = start(made, tmp_path)
    assert "rig_auto and skin_auto first" in w.ask("trot")["error"]
    w.ok("rig_auto")
    assert "skin_auto first" in w.ask("trot")["error"]
    w.ok("skin_auto")
    assert "not a clip name" in w.ask("trot", name="a b")["error"]
    w.ok("bone_add", name="extra", parent="front_upper_l", head=[0.07, 0.15, 0.2], tail=[0.07, 0.1, 0.2])
    w.ok("bone_set", name="front_lower_l", parent="extra")
    before = state(w)
    said = w.ask("trot")["error"]
    assert said.startswith("trot needs front_lower_l to hang from front_upper_l") and "walk" not in said
    assert state(w) == before


def test_a_figure_on_two_legs_does_not_trot(tmp_path):
    d = robot.master(tmp_path)
    w = Worker(tmp_path / "robot" / "edits" / "s")
    w.ok("open", master=str(d / "master.glb"), asset_json=str(d / "asset.json"), stem="robot", kind="character", height_m=2.0)
    robot.rig(w)
    said = w.ask("trot")
    assert not said["ok"] and "four legs" in said["error"] and "walk" in said["error"]
    w.close()


def test_two_clips_come_through_every_export(moving, tmp_path):
    """The master with its inside parts, then Unreal, Roblox and s&box, each checked by its own checker: the walk and the
    trot in all of them, each with its own length, and both loop."""
    w = moving[0]
    rods.put_in(w)
    d = tmp_path / "animal"
    assert w.ok("save", dir=str(d), inside=True)["clips"] == ["Walk", "Trot"]
    rep = check_master(d / "master.glb", 64, 100000)
    assert not fails(rep) and any(r["id"] == "inside" and "2 clip(s) exactly" in r["text"] for r in rep["rows"])
    g = GLB.load(d / "master.glb")
    said = {a["name"]: a["extras"] for a in g.J["animations"]}
    assert [said[n]["gait"] for n in ("Walk", "Trot")] == ["walk", "trot"] and said["Trot"]["speed_m_per_s"] > said["Walk"]["speed_m_per_s"] > 0
    seconds = {n: e["seconds"] for n, e in said.items()}
    assert json.loads((d / "asset.json").read_text())["rig"]["clips"] == ["Walk", "Trot"]
    run = lambda *a: subprocess.run([sys.executable, "-B", *map(str, a)], capture_output=True, text=True, cwd=ROOT)
    for engine in ("unreal", "roblox", "sbox"):
        p = run(ROOT / f"stages/export/{engine}/export_{engine}.py", d, "--height", "1.4")
        assert p.returncode == 0, (engine, p.stdout[-1500:] + p.stderr[-1500:])
        man = json.loads((d / engine / "manifest.json").read_text())
        clips = man["rig"]["clips"] if engine == "roblox" else man["mesh"]["clips"]
        assert {c["name"]: c["loop"] for c in clips} == {"Walk": True, "Trot": True}, engine
        assert all(abs(c["seconds"] - seconds[c["name"]]) < 1e-3 for c in clips), (engine, clips)
    rows = json.loads(run(ROOT / "stages/export/unreal/check_unreal.py", d / "unreal", "--json").stdout)
    bad = [r for r in rows if str(r.get("status")).upper() == "FAIL" and r["check"] != "directx"]      # this made-up normal map is flat: neither way up
    assert not bad and {"pose", "clips", "inside"} <= {r["check"] for r in rows}, bad                  # pose: every key of both clips
    p = run(ROOT / "stages/export/sbox/check_sbox.py", d)                                               # plays the FBX against the master
    assert p.returncode == 0, p.stdout[-1500:] + p.stderr[-1500:]


# ---- the ready-made moves (D84) ----------------------------------------------------------------------------------------
PAWS = ["gallop", "jump", "attack", "flinch", "death", "idle", "eat"]
SKIN = ("stretch", "triangles", "turned_over")      # the plain skin of these tests, without muscle, tears in the big moves


@pytest.fixture(scope="module")
def moves(made, tmp_path_factory):
    """(worker, each move's answer): the made-up animal, 0.6 m tall, with a walk, a trot and every move it has."""
    w = Worker(tmp_path_factory.mktemp("moves") / "animal" / "edits" / "s")
    w.ok("open", master=str(made / "master.glb"), asset_json=str(made / "asset.json"), stem="animal", kind="animal", height_m=0.6, budget=1107)
    w.ok("rig_auto"), w.ok("skin_auto")
    said = {n: w.ok(n) for n in ("walk", "trot")}
    return w, said | {n: w.ok("make_move", move=n) for n in PAWS}


def test_one_command_makes_every_move(moves):
    w, said = moves
    names = [n.capitalize() for n in said]
    assert w.ok("summary")["clips"] == said["eat"]["clips"] == names and said["gallop"]["moves"] == PAWS
    for n in PAWS:
        c = said[n]["clip"]
        assert c["move"] == n and c["loop"] == (n in ("gallop", "idle", "eat")) and c["name"] in said[n]["summary"]["changed"]
        assert (c["speed_m_per_s"] > 0) == (n in ("gallop", "jump"))
    again = w.ok("make_move", move="flinch")
    assert again["summary"]["changed"].startswith("remade Flinch") and sorted(again["clips"]) == sorted(names)


def test_an_animal_with_paws_runs_before_its_trot_is_at_its_own_speed(moves):
    _, said = moves
    real = lambda n, k: said[n][f"{k}_at_real_height_m_per_s"]
    assert real("walk", "speed") < real("walk", "change_up") < real("trot", "change_up") < real("trot", "speed") < real("gallop", "speed")
    assert real("trot", "change_down") == pytest.approx(0.9 * real("walk", "change_up"), rel=1e-3)
    assert real("gallop", "change_down") == pytest.approx(0.9 * real("trot", "change_up"), rel=1e-3)


def test_check_motion_holds_each_move_to_what_it_is(moves):
    """What the moves are made to do is no fault; which rows each gets."""
    w = moves[0]
    asked = {"gallop": {"loop", "in_air"}, "jump": {"in_air", "ends", "starts_from"}, "attack": {"ends", "starts_from"}, "flinch": {"ends", "starts_from"},
             "death": {"lies", "rests", "starts_from"}, "idle": {"loop"}, "eat": {"loop"}}
    every = set().union(*asked.values())
    for n in PAWS:
        rows = judged(w, n.capitalize())
        assert set(rows) & every == asked[n], (n, set(rows) & every)
        bad = {k: r["text"] for k, r in rows.items() if r["status"] != "ok" and k not in SKIN }
        # known: feet slip as an animal falls dead, and one hock of this made-up animal folds to 121 degrees in the jump (the three real ones keep under 110)
        bad = {k: t for k, t in bad.items() if (n, k) != ("jump", "range_back_foot_r") and not (n == "death" and k.startswith("foot_"))}
        assert not bad, (n, bad)
    assert not (every - {"loop"}) & set(judged(w, "Walk"))


def test_check_motion_says_what_is_wrong_with_a_move(moves, tmp_path):
    w = moves[0]
    shutil.copytree(w.session / "model", tmp_path / "s" / "model")
    m = Model.load(tmp_path / "s" / "model")

    def held(name, share):
        """The clip stopped at a share of its length."""
        c = CL.clip_of(m, name)
        t = share * c["seconds"]
        for chans in c["channels"].values():
            for ch, keys in chans.items():
                chans[ch] = [k if k[0] <= t else [k[0], next(q[1] for q in reversed(keys) if q[0] <= t), k[2]] for k in keys]

    held("Death", 0.2), held("Flinch", 0.4), held("Jump", 0.05)
    CL.clip_of(m, "Attack")["channels"]["hips"]["y"] = [[k[0], k[1] + 0.1, k[2]] for k in CL.clip_of(m, "Attack")["channels"]["hips"]["y"]]
    m.write(tmp_path / "s" / "model")
    c = Worker(tmp_path / "s")
    c.ok("load")
    said = {n: judged(c, n) for n in ("Death", "Flinch", "Jump", "Attack")}
    c.close()
    assert said["Death"]["lies"]["status"] == "warn" and "does not lie down" in said["Death"]["lies"]["text"]
    assert said["Flinch"]["ends"]["status"] == "warn" and said["Jump"]["in_air"]["status"] == "warn"
    assert said["Attack"]["starts_from"]["status"] == "warn" and "Idle" in said["Attack"]["starts_from"]["text"]


def test_what_make_move_refuses(made, moves, tmp_path):
    w = moves[0]
    before = state(w)
    kick, none = w.ask("make_move", move="kick"), w.ask("make_move", move="moonwalk")
    assert "paws" in kick["error"] and kick["valid"] == PAWS and "gallop" in none["valid"] and "kick" in none["valid"]
    assert "not a clip name" in w.ask("make_move", move="gallop", name="a b")["error"] and state(w) == before
    bare = start(made, tmp_path)
    assert "rig_auto and skin_auto first" in bare.ask("make_move", move="gallop")["error"]
    bare.close()


def test_the_moves_and_their_speeds_come_through_every_export(moves, tmp_path):
    """Twice as tall as the file: what a game reads of speed is of the animal at that height, in the file itself where it can hold it and in the manifest."""
    w = moves[0]
    d = tmp_path / "animal"
    names = w.ok("save", dir=str(d))["clips"]
    assert not fails(check_master(d / "master.glb", 64, 100000))
    said = {a["name"]: a["extras"] for a in GLB.load(d / "master.glb").J["animations"]}
    assert list(said) == names and said["Jump"]["move"] == "jump" and not said["Death"]["loop"] and said["Gallop"]["left_hind_lands_s"] > 0
    tall = w.ok("summary")["height_m"]
    speeds = ("speed_m_per_s", "change_up_m_per_s", "change_down_m_per_s")

    def right(got, name):
        want = said[name]
        assert got["loop"] == want["loop"] and got.get("move") == want.get("move") and got.get("gait") == want.get("gait")
        assert got.get("left_hind_lands_s") == want.get("left_hind_lands_s")
        for k in speeds:
            assert (got.get(k) or 0) == pytest.approx(2 * (want.get(k) or 0), rel=1e-3, abs=2e-4), (name, k)

    for engine in ("unreal", "roblox", "sbox"):
        p = subprocess.run([sys.executable, "-B", str(ROOT / f"stages/export/{engine}/export_{engine}.py"), str(d), "--height", str(2 * tall)],
                           capture_output=True, text=True, cwd=ROOT)
        assert p.returncode == 0, (engine, p.stdout[-1500:] + p.stderr[-1500:])
        man = json.loads((d / engine / "manifest.json").read_text())
        clips = man["rig"]["clips"] if engine == "roblox" else man["mesh"]["clips"]
        assert sorted(c["name"] for c in clips) == sorted(names)
        for c in clips:
            right(c, c["name"])
        if engine != "sbox":
            f = next((d / engine).glob("*.glb"))
            for a in GLB.load(f).J["animations"]:
                right(a["extras"], a["name"])
    for check, args in (("unreal/check_unreal.py", (d / "unreal", "--json")), ("sbox/check_sbox.py", (d,))):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "stages/export" / check), *map(str, args)], capture_output=True, text=True, cwd=ROOT)
        bad = [r for r in json.loads(p.stdout) if str(r.get("status")).upper() == "FAIL" and r["check"] != "directx"] if "--json" in args else p.returncode
        assert not bad, (check, bad, p.stdout[-1500:] if check.startswith("sbox") else "")
