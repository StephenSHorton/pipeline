"""Shape edits that keep the paint (Slice 3, shape.py), driven over the worker's JSON lines as the app core drives it:
on the made-up textured animal (tests/textured.py) every command, its refusals (a refusal changes nothing) and a save
that check_master passes with all four maps kept byte for byte; a jaw thickened after the bark's skin, carrying its
weights; and, when the farm set is there (PIPELINE_ASSETS), reduce on a copy of the dog and a hat on a copy of the hen.
No model, no window. The triangle count is information, never a limit (D41): no test here checks one against a budget."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import paths  # noqa: E402,F401
import clips as CL  # noqa: E402
import textured as TX  # noqa: E402
from driver import Worker, check_master  # noqa: E402
from test_worker import JAW, fails, image_bytes, rig_and_bark, start, state  # noqa: E402

ROOT = HERE.parents[2]
ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or ROOT.parent / "pipeline-assets")
DOG = ASSETS / "app" / "farm-gen" / "dog" / "takes" / "2" / "export" / "dog"
HEN = (ASSETS / "app" / "farm-gen" / "a-ps1-style-graphics-of-a-chicken-2" / "takes" / "10" / "export" /
       "a-ps1-style-graphics-of-a-chicken-2")
# check_master compares tangents with the MikkTSpace library when it is there (built by the master tests)
if not os.environ.get("PIPELINE_MIKK") and (ROOT / "target" / "mikk.dylib").is_file():
    os.environ["PIPELINE_MIKK"] = str(ROOT / "target" / "mikk.dylib")

SHAPE = ("transform", "smooth", "thicken", "extrude", "inset", "delete", "add", "subdivide", "weld", "symmetrize", "fill", "reduce")
TOP = {"box": {"min": [-0.1, 0.49, -0.1], "max": [0.1, 0.51, 0.1]}}     # the flat middle of the back
EAR = {"box": {"min": [-0.1, 0.67, 0.3], "max": [0.0, 0.8, 0.5]}}


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return TX.master(tmp_path_factory.mktemp("made"))


def saved_ok(w: Worker, made: Path, tmp: Path, name: str = "out", size: int = 64) -> dict:
    out = tmp / name
    res = w.ok("save", dir=str(out))
    rep = check_master(out / "master.glb", size, 100000)
    assert rep["passed"], fails(rep)
    assert image_bytes(out / "master.glb") == image_bytes(made / "master.glb"), "all four maps kept byte for byte"
    return res


def model(w: Worker):
    import model as MD
    return MD.Model.load(w.session / "model")


def one_weight_set_per_spot(m) -> None:
    from mesh import weld
    _, _, co = weld(m.P, m.F)
    for s_ in np.unique(co):
        Ws = m.W[co == s_]
        assert np.abs(Ws - Ws[0]).max() < 1e-9


def test_the_hello_has_the_shape_commands_and_the_summary_counts_from_the_open(made, tmp_path):
    w = start(made, tmp_path)
    for c in SHAPE:
        assert c in w.hello["commands"], c
    s = w.ok("summary")
    assert s["triangles_from"] == s["triangles"] and "budget" not in s and s["holes"] == []


def test_refusals_change_nothing(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="top", where=TOP)
    w.ok("select", name="ear", where=EAR)
    w.ok("select", name="all", where={"box": {"min": [-9, -9, -9], "max": [9, 9, 9]}})
    before = state(w)
    for cmd, args, word in (
            ("transform", dict(select="top"), "move"),
            ("transform", dict(select="nope", move=[0, 1, 0]), "no selection"),
            ("transform", dict(select="top", scale=0), "scale of 0"),
            ("smooth", dict(select="top", amount=0), "share of the way"),
            ("smooth", dict(select="nope"), "no selection"),
            ("smooth", dict(select="all"), "whole piece"),
            ("thicken", dict(select="top", depth=0.02, side="in"), "dent"),
            ("extrude", dict(select="top"), "one of distance"),
            ("extrude", dict(select="top", distance=0.02, paint=[0, 255, 0]), "no texel near"),
            ("add", dict(shape="cyl", at=[0, 0.8, 0], size=0.1, paint=[0, 255, 0]), "no texel near"),
            ("add", dict(shape="cyl", at=[0, 0.8, 0], size=0.1, name="top"), "already there"),
            ("delete", dict(select="nope"), "no selection"),
            ("fill", dict(hole=0), "no holes"),
            ("weld", dict(tol=1e-4), "no two spots"),
            ("symmetrize", dict(axis="x", at=5.0), "does not cross"),
            ("reduce", dict(to=10 ** 6), "smaller count"),
            ("subdivide", dict(select="top", cuts=9), "1 to 8")):
        ans = w.ask(cmd, **args)
        assert not ans["ok"] and word in ans["error"], (cmd, ans)
    ans = w.ask("transform", select="nope", move=[0, 1, 0])
    assert "top" in ans["valid"], "an unknown selection is refused with the ones there are"
    assert state(w) == before, "a refusal changes nothing"


def test_transform_with_falloff_keeps_the_surface_joined(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="ear", where=EAR)
    m0 = model(w)
    r = w.ok("transform", select="ear", move=[0, 0.03, 0], falloff={"radius": 0.05, "curve": "smooth"})
    assert r["spots_whole"] > 0 and r["spots_partly"] > 0 and r["turned_over"] == 0
    s = r["summary"]
    assert s["triangles"] == s["triangles_from"] and s["open_edges"] == 0 and s["pieces"] == 1
    m = model(w)
    ear = m.F[m.sel["ear"]["tris"]].ravel()
    assert np.isclose(m.P[ear, 1].max() - m0.P[m0.F[m0.sel["ear"]["tris"]].ravel(), 1].max(), 0.03)
    # a turn about a pivot: the pivot stays, a mirror turns the faces back the right way
    r = w.ok("transform", select="ear", rotate=[0, 15, 0], pivot=[-0.05, 0.7, 0.4], falloff={"radius": 0.03})
    assert r["pivot"] == [-0.05, 0.7, 0.4] and r["turned_over"] == 0
    # a mirror (a negative scale) of a part on its own: its faces still face out
    w.ok("add", shape="box", name="block", at=[0, 0.9, 0], size=[0.1, 0.05, 0.1], rot=[0, 30, 0], paint=list(TX.COAT))
    r = w.ok("transform", select="block", scale=[-1, 1, 1])
    assert r["turned_over"] == 0
    m = model(w)
    Q = m.P[m.F[m.sel["block"]["tris"]]]
    n = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])
    assert ((n * (Q.mean(1) - Q.reshape(-1, 3).mean(0))).sum(1) > 0).all()
    saved_ok(w, made, tmp_path)


def test_extrude_and_inset_close_their_sides_and_keep_paint(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="top", where=TOP)
    n = w.ok("summary")["triangles"]
    r = w.ok("extrude", select="top", distance=0.05)
    assert r["walls"] > 0 and r["open_edges"] == 0 and r["sides"] == "top_sides"
    assert r["summary"]["triangles"] == n + r["walls"] and "top_sides" in r["summary"]["selections"]
    m = model(w)
    top = m.F[m.sel["top"]["tris"]].ravel()
    assert np.allclose(m.P[top, 1], 0.5 + 0.05), "the back rose 5 cm"
    # the side faces show the coat (the paint beside the edge they grow from)
    import paint as PT
    T = PT.under(m, m.sel["top_sides"]["tris"])
    assert (T["rgb"] == TX.COAT).all(1).mean() > 0.9
    r = w.ok("inset", select="top", by=0.01, depth=-0.01)
    assert r["walls"] > 0 and r["summary"]["open_edges"] == 0
    r = w.ok("extrude", select="top", along=[0, 0.02, 0.01], paint="darkest")
    assert r["paint"]["rgb"] == list(TX.COAT), "the darkest under the back is the coat"
    saved_ok(w, made, tmp_path)


def test_delete_leaves_a_hole_the_summary_numbers_and_fill_closes(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="top", where=TOP)
    r = w.ok("delete", select="top")
    assert r["open_edges"] > 0 and len(r["holes"]) == 1 and r["selections_gone"] == ["top"]
    h = r["summary"]["holes"][0]
    assert h["hole"] == 0 and h["edges"] == r["open_edges"] and abs(h["centre"][1] - 0.5) < 1e-6
    r = w.ok("fill", near=[0, 0.5, 0], paint=list(TX.LIPS))
    assert r["summary"]["open_edges"] == 0 and r["summary"]["holes"] == [] and r["paint"]["rgb"] == list(TX.LIPS)
    saved_ok(w, made, tmp_path)


def test_add_shapes_painted_from_texels(made, tmp_path):
    w = start(made, tmp_path)
    pieces = 1
    for k, shape in enumerate(("box", "cyl", "cone", "sphere", "tube")):
        r = w.ok("add", shape=shape, at=[0, 0.9 + 0.1 * k, 0.4], size=[0.1, 0.05, 0.1], rot=[0, 0, 10], paint=list(TX.LIPS))
        pieces += 1
        s = r["summary"]
        assert r["name"] == shape and s["pieces"] == pieces and s["open_edges"] == 0 and r["pictures"]
        assert r["paint"]["rgb"] == list(TX.LIPS)
    r = w.ok("add", shape="box", at=[0, 0.3, -0.2], size=0.05)
    assert r["name"] == "box_2" and r["paint"]["rgb"] == list(TX.COAT), "surface: the paint nearest it"
    saved_ok(w, made, tmp_path)


def test_subdivide_keeps_shape_and_paint_and_splits_the_neighbours(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="head", where={"box": {"min": [-0.1, 0.5, 0.3], "max": [0.1, 0.8, 0.6]}})
    b0 = w.ok("measure", what="bounds")
    p0 = w.ok("paint_at", point=[0, 0.6, 0.55])
    r = w.ok("subdivide", select="head", cuts=2)
    assert r["neighbours_split"] > 0 and r["summary"]["open_edges"] == 0 and r["summary"]["pieces"] == 1
    assert w.ok("measure", what="bounds") == b0
    assert w.ok("paint_at", point=[0, 0.6, 0.55])["colour"] == p0["colour"]
    assert model(w).topo()["crowded_edges"] == 0
    saved_ok(w, made, tmp_path)


def test_symmetrize_mirrors_one_side(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="ear", where=EAR)                  # the -x ear
    w.ok("transform", select="ear", move=[0, 0.03, 0])
    r = w.ok("symmetrize", axis="x", **{"from": "-"})
    s = r["summary"]
    assert s["open_edges"] == 0 and s["pieces"] == 1 and s["triangles"] == s["triangles_from"]
    m = model(w)
    used = m.P[np.unique(m.F)]
    right = used[used[:, 0] > 1e-6]
    left = used[used[:, 0] < -1e-6].copy()
    left[:, 0] *= -1
    assert np.isclose(right[:, 1].max(), left[:, 1].max()), "both ears are the raised one"
    saved_ok(w, made, tmp_path)


def test_weld_rejoins_a_cut_and_says_so(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="lower_jaw", where=JAW)
    w.ok("cut", between=["lower_jaw", "rest"], cap={"paint": "darkest", "inside": True})
    r = w.ok("weld", tol=1e-4)
    assert r["spots_merged"] > 0 and "may have closed" in r["summary"]["changed"]


def test_a_skinned_jaw_thickened_keeps_its_weights_and_its_motion(made, tmp_path):
    w = start(made, tmp_path)
    rig_and_bark(w)
    w.ok("select", name="jaw_skin", where={"and": [{"selection": "lower_jaw"}, {"not": {"selection": "lower_jaw_cap"}}]})
    m0 = model(w)
    r = w.ok("thicken", select="jaw_skin", depth=0.02, direction=[0, -1, 0])
    assert r["sheet"] is False and r["walls"] > 0 and r["summary"]["open_edges"] == 0 and r["rim"] == "jaw_skin_rim"
    m = model(w)
    low0 = m0.P[np.unique(m0.F[m0.sel["jaw_skin"]["tris"]]), 1].min()
    low1 = m.P[np.unique(m.F[m.sel["jaw_skin"]["tris"]]), 1].min()
    assert np.isclose(low0 - low1, 0.02), "the jaw grew 2 cm down"
    one_weight_set_per_spot(m)
    j = m.bone_names().index("jaw")
    assert np.allclose(m.W[np.unique(m.F[m.sel["jaw_skin"]["tris"]]), j], 1), "the moved jaw still follows the jaw alone"
    rows = {x["check"]: x for x in w.ok("check_motion", clip="Bark")["rows"]}
    assert all(x["status"] != "fail" for x in rows.values()), rows
    # an added part on a skinned model takes the weights of the surface nearest it
    r = w.ok("add", shape="cone", name="horn", at=[0, 0.7, 0.4], size=[0.03, 0.06, 0.03], paint=list(TX.LIPS))
    m = model(w)
    horn = np.unique(m.F[m.sel["horn"]["tris"]])
    used = {m.bone_names()[b] for b in np.where(m.W[horn].max(0) > 1e-6)[0]}
    assert used and "head" in used and not used & {b for b in m.bone_names() if "leg" in b or "tail" in b or "foot" in b or "toe" in b}, used
    one_weight_set_per_spot(m)
    res = saved_ok(w, made, tmp_path)
    assert res["rigged"]


def test_thicken_makes_an_open_sheet_solid(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="top", where=TOP)
    w.ok("delete", select="top")
    # the patch that closes the hole, alone: an open sheet, made solid round its rim
    w.ok("fill", hole=0)
    w.ok("select", name="patch", where={"selection": "fill"})
    w.ok("select", name="rest_of_it", where={"not": {"selection": "fill"}})
    w.ok("delete", select="rest_of_it")
    r = w.ok("thicken", select="patch", depth=0.01, side="both")
    assert r["sheet"] is True and r["back"] > 0 and r["summary"]["open_edges"] == 0
    assert "patch_back" in r["summary"]["selections"]


@pytest.mark.skipif(not (DOG / "master.glb").is_file(), reason="the farm dog is not there (PIPELINE_ASSETS)")
def test_reduce_on_the_dog_keeps_the_paint(tmp_path):
    src = tmp_path / "v2"
    src.mkdir()
    for f in ("master.glb", "asset.json"):
        shutil.copyfile(DOG / f, src / f)
    w = Worker(tmp_path / "dog" / "edits" / "r")
    w.ok("open", master=str(src / "master.glb"), asset_json=str(src / "asset.json"), stem="dog", kind="animal",
         height_m=0.7, budget=1107)
    r = w.ok("reduce", to=900)
    assert r["reached"] and r["triangles"] <= 900 and r["summary"]["open_edges"] == 0 and r["summary"]["pieces"] == 1
    assert r["outline_change_m"]["largest"] < 0.03
    assert "1,106 when opened" in r["summary"]["changed"]
    saved_ok(w, src, tmp_path, size=512)


@pytest.mark.skipif(not (HEN / "master.glb").is_file(), reason="the farm hen is not there (PIPELINE_ASSETS)")
def test_a_hat_on_the_hen(tmp_path):
    src = tmp_path / "v10"
    src.mkdir()
    for f in ("master.glb", "asset.json"):
        shutil.copyfile(HEN / f, src / f)
    w = Worker(tmp_path / "hen" / "edits" / "hat")
    w.ok("open", master=str(src / "master.glb"), asset_json=str(src / "asset.json"), stem="hen", kind=None,
         height_m=None, budget=1107)
    for name, at, size in (("hat_brim", [0, 0.918, 0.29], [0.15, 0.012, 0.14]),
                           ("hat_crown", [0.004, 0.965, 0.29], [0.085, 0.085, 0.08])):
        r = w.ok("add", shape="cyl", name=name, at=at, size=size, rot=[0, 0, -8], paint=[20, 20, 20], segments=12)
        assert r["summary"]["open_edges"] == 0
    assert r["summary"]["pieces"] == 3 and r["summary"]["triangles"] == 1106 + 2 * 48
    saved_ok(w, src, tmp_path, size=512)


def test_mirror_bones_match_endings_only():
    import shape as SH
    names = ["front_lower_l", "front_lower_r", "left_ear", "right_ear", "tail_1", "ear_l"]
    assert SH.mirror_bones(names).tolist() == [1, 0, 3, 2, 4, 5]


def test_a_fold_and_an_empty_reduce_are_refused(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="tail", where={"box": {"min": [-0.1, 0.3, -0.6], "max": [0.1, 0.5, -0.3]}})
    before = state(w)
    ans = w.ask("transform", select="tail", rotate=[30, 0, 0], pivot=[0, 0.4, -0.35])
    assert not ans["ok"] and "inside out" in ans["error"], ans
    assert state(w) == before
    # the refusal names a falloff radius it measured to fold nothing; that call then works
    if ans["valid"]:
        import json
        fo = json.loads(ans["valid"][0])["falloff"]
        assert f"radius {fo['radius']:g} m" in ans["error"], ans
        r = w.ask("transform", select="tail", rotate=[30, 0, 0], pivot=[0, 0.4, -0.35], falloff=fo)
        assert r["ok"] and r["result"]["turned_over"] == 0, r
        w.close()
        w = start(made, tmp_path / "again")
        w.ok("select", name="tail", where={"box": {"min": [-0.1, 0.3, -0.6], "max": [0.1, 0.5, -0.3]}})
        before = state(w)
    else:
        assert "no falloff radius" in ans["error"], ans
    # the voxel animal's every face has its own texel: nothing folds without smearing paint
    ans = w.ask("reduce", to=300)
    assert not ans["ok"] and "nothing was reduced" in ans["error"], ans
    assert state(w) == before


def skinned_ok(w: Worker, clip: str = "Bark", holes: bool = False, crowded: int = 1) -> None:
    m = model(w)
    one_weight_set_per_spot(m)
    assert np.allclose(m.W.sum(1), 1)
    t = m.topo()
    assert (t["open_edges"] == 0 or holes) and t["crowded_edges"] <= crowded, (t["open_edges"], t["crowded_edges"])
    rows = {x["check"]: x for x in w.ok("check_motion", clip=clip)["rows"]}
    assert all(x["status"] != "fail" for x in rows.values()), rows


def test_smooth_settles_a_ledge_and_leaves_the_rest(made, tmp_path):
    w = start(made, tmp_path)
    # two rings in from the back's edges, where the surroundings are flat too
    w.ok("select", name="top", where={"box": {"min": [-0.05, 0.49, -0.05], "max": [0.05, 0.51, 0.05]}})
    flat = model(w)
    w.ok("select", name="spot", where={"sphere": {"centre": [0, 0.5, 0], "radius": 0.03}})
    w.ok("transform", select="spot", move=[0, 0.04, 0])            # a bump on the flat back
    bump = model(w)
    r = w.ok("smooth", select="top", amount=0.5)
    half = model(w)
    assert r["summary"]["open_edges"] == 0 and r["summary"]["triangles"] == len(flat.F)

    def rise(m):
        return float(m.P[m.F[m.sel["top"]["tris"]].ravel(), 1].max() - 0.5)
    assert np.isclose(rise(bump), 0.04)
    assert rise(half) < 0.75 * rise(bump)
    w.ok("smooth", select="top")
    m = model(w)
    assert abs(rise(m)) < 1e-6, "all the way, a bump on a flat place is flat again"
    out = np.setdiff1d(np.arange(len(m.F)), np.where(m.sel["top"]["tris"])[0])
    assert (m.P[m.F[out]] == bump.P[bump.F[out]]).all(), "nothing outside the selection moves"
    assert (m.A["TEXCOORD_0"][m.F] == bump.A["TEXCOORD_0"][bump.F]).all()
    saved_ok(w, made, tmp_path)


def test_every_shape_edit_carries_the_skin(made, tmp_path):
    w = start(made, tmp_path)
    rig_and_bark(w)
    w.ok("select", name="ear", where=EAR)
    w.ok("select", name="top", where=TOP)
    w.ok("select", name="head", where={"box": {"min": [-0.1, 0.6, 0.3], "max": [0.1, 0.8, 0.45]}})
    for cmd, args in (("transform", dict(select="ear", move=[0, 0.02, 0], falloff={"radius": 0.04})),
                      ("smooth", dict(select="head")),
                      ("subdivide", dict(select="head")),
                      ("extrude", dict(select="top", distance=0.02)),
                      ("inset", dict(select="top", by=0.01)),
                      ("symmetrize", dict(axis="x", **{"from": "-"})),
                      ("delete", dict(select="top")),
                      ("fill", dict(all=True))):
        w.ok(cmd, **args)
        skinned_ok(w, holes=cmd == "delete")
    saved_ok(w, made, tmp_path)
    r = w.ok("weld", tol=1e-4)                     # closes the cut mouth again (it says so); the weights stay one per spot
    assert "may have closed" in r["summary"]["changed"]
    one_weight_set_per_spot(model(w))


@pytest.mark.skipif(not (DOG / "master.glb").is_file(), reason="the farm dog is not there (PIPELINE_ASSETS)")
def test_shape_edits_on_the_rigged_dog(tmp_path):
    import replay as RP
    src = tmp_path / "v2"
    src.mkdir()
    for f in ("master.glb", "asset.json"):
        shutil.copyfile(DOG / f, src / f)
    w = Worker(tmp_path / "dog" / "edits" / "s")
    w.ok("open", master=str(src / "master.glb"), asset_json=str(src / "asset.json"), stem="dog", kind="animal",
         height_m=0.7, budget=1107)
    for c, a in RP.calls():
        if c not in ("look", "frames", "slice", "paint_at", "check_motion"):
            w.ok(c, **a)
    skinned_ok(w)
    w.ok("select", name="jaw_skin", where={"and": [{"selection": "lower_jaw"}, {"not": {"selection": "lower_jaw_cap"}}]})
    w.ok("select", name="back", where={"box": {"min": [-0.06, 0.4, -0.3], "max": [0.06, 0.7, 0.1]}})
    for cmd, args in (("thicken", dict(select="jaw_skin", depth=0.02, direction=[0, -1, 0])),
                      ("subdivide", dict(select="jaw_skin")),
                      ("extrude", dict(select="back", distance=0.01)),
                      ("inset", dict(select="back", by=0.005)),
                      ("symmetrize", dict(axis="x")),
                      ("reduce", dict(to=1200))):
        r = w.ok(cmd, **args)
        assert r["summary"]["pieces"] == 1, (cmd, r["summary"])
        # the cut's one edge shared by four cap triangles (D37) is mirrored with the rest
        skinned_ok(w, crowded=1 if cmd in ("thicken", "subdivide", "extrude", "inset") else 2)
    r = w.ok("summary")
    assert r["triangles_from"] == 1106
    saved_ok(w, src, tmp_path, size=512)


# ---- add with join: the sculta fork's union (join.py, D45) -------------------------------------------------------------

def _sculta() -> str | None:
    s = os.environ.get("SCULTA", "").strip()
    p = Path(s) if s else ROOT / "target" / "release" / "sculta"
    return str(p) if p.is_file() else None


needs_sculta = pytest.mark.skipif(_sculta() is None, reason="no sculta fork built (bin/build-sculta, or set SCULTA)")


def _old_kept(m0, m1) -> int:
    """How many of m0's triangles are in m1 unchanged, texture points included."""
    key = lambda m, i: tuple(np.round(np.c_[m.P[m.F[i]], m.A["TEXCOORD_0"][m.F[i]]], 6).ravel())
    have = {key(m1, i) for i in range(len(m1.F))}
    return sum(key(m0, i) in have for i in range(len(m0.F)))


@needs_sculta
def test_add_joined_is_one_surface_and_keeps_paint(made, tmp_path):
    w = start(made, tmp_path)
    m0 = model(w)
    r = w.ok("add", shape="box", join=True, name="block", at=[0, 0.5, 0], size=[0.1, 0.06, 0.1], rot=[0, 30, 0],
             paint=list(TX.LIPS))
    s = r["summary"]
    assert r["joined"] and s["pieces"] == 1 and s["open_edges"] == 0 and r["pieces_before"] == 1
    assert r["triangles_added"] > 0 and r["split"] > 0 and r["triangles_removed"] > 0 and r["paint"]["rgb"] == list(TX.LIPS)
    m = model(w)
    assert _old_kept(m0, m) == len(m0.F) - r["triangles_removed"], "every old triangle the part missed is kept as it was"
    # every triangle off the part shows the paint the opened model showed where it lies; the part its one texel
    import shape as SH
    tex = m.tex["baseColor"]
    H, W_ = tex.shape[:2]
    px = lambda uv: (int(np.clip(uv[1] * H, 0, H - 1)), int(np.clip(uv[0] * W_, 0, W_ - 1)))
    block = m.sel["block"]["tris"]
    uvc = m.A["TEXCOORD_0"][m.F].mean(1)
    assert all((tex[px(u)][:3] == TX.LIPS).all() for u in uvc[block])
    Q0, C = m0.P[m0.F], m.centroids()
    near = np.where(~block & (np.linalg.norm(C - [0, 0.5, 0], axis=1) < 0.15))[0]
    assert len(near) > 10
    for k in near:
        d, bary = SH.closest(Q0, C[k])
        i = int(np.argmin(d))
        assert d[i] < 1e-5
        assert px(bary[i] @ m0.A["TEXCOORD_0"][m0.F[i]]) == px(SH.bary_in(m.P[m.F[k]], C[k]) @ m.A["TEXCOORD_0"][m.F[k]])
    saved_ok(w, made, tmp_path)


@needs_sculta
def test_add_joined_refusals_change_nothing(made, tmp_path):
    w = start(made, tmp_path)
    before = state(w)
    ans = w.ask("add", shape="sphere", join=True, at=[0, 0.4, 0], size=0.02)
    assert not ans["ok"] and "wholly inside" in ans["error"], ans
    ans = w.ask("add", shape="box", join=True, at=[0, 3, 0], size=0.1)
    assert not ans["ok"] and "touches no part" in ans["error"], ans
    assert state(w) == before


def test_add_joined_with_no_sculta_built_is_refused_naming_the_build(made, tmp_path):
    # needs no sculta at all, so it runs in every suite
    w = Worker(tmp_path / "nosculta", env={"SCULTA": str(tmp_path / "no-such-sculta")})
    w.ok("open", master=str(made / "master.glb"), asset_json=None, stem="t", kind=None, height_m=None, budget=1107)
    before = state(w)
    ans = w.ask("add", shape="box", join=True, at=[0, 0.5, 0], size=0.1)
    assert not ans["ok"] and "bin/build-sculta" in ans["error"], ans
    assert state(w) == before


@needs_sculta
@pytest.mark.skipif(not (DOG / "master.glb").is_file(), reason="the farm dog is not there (PIPELINE_ASSETS)")
def test_add_joined_after_a_cut_is_refused_and_changes_nothing(tmp_path):
    # the dog's cut leaves its hinge edge shared by four triangles (D37), which the union cannot take
    import replay as RP
    src = tmp_path / "v2"
    src.mkdir()
    for f in ("master.glb", "asset.json"):
        shutil.copyfile(DOG / f, src / f)
    w = Worker(tmp_path / "dog" / "edits" / "s")
    w.ok("open", master=str(src / "master.glb"), asset_json=str(src / "asset.json"), stem="dog", kind="animal",
         height_m=0.7, budget=1107)
    for c, a in RP.calls():
        if c in ("select", "cut"):
            w.ok(c, **a)
    before = state(w)
    ans = w.ask("add", shape="cyl", name="hat", at=[-0.008, 0.663, 0.351], size=[0.12, 0.012, 0.11],
                paint=[20, 20, 20], segments=12, join=True)
    assert not ans["ok"] and "before the cut" in ans["error"], ans
    assert state(w) == before


@needs_sculta
def test_a_joined_horn_on_a_skinned_head_keeps_its_motion(made, tmp_path):
    w = start(made, tmp_path)
    rig_and_bark(w)
    r = w.ok("add", shape="cone", join=True, name="horn", at=[0, 0.7, 0.4], size=[0.03, 0.08, 0.03],
             paint=list(TX.LIPS))
    assert r["summary"]["pieces"] == r["pieces_before"] and r["weights"], "joined: no new piece"
    m = model(w)
    horn = np.unique(m.F[m.sel["horn"]["tris"]])
    used = {m.bone_names()[b] for b in np.where(m.W[horn].max(0) > 1e-6)[0]}
    assert "head" in used and not {b for b in used if "leg" in b or "tail" in b}, used
    skinned_ok(w)
    assert saved_ok(w, made, tmp_path)["rigged"]


@needs_sculta
def test_a_joined_hat_on_the_hen(tmp_path):
    if not HEN.is_dir():
        pytest.skip("no farm hen here (PIPELINE_ASSETS)")
    src = tmp_path / "v10"
    src.mkdir()
    for f in ("master.glb", "asset.json"):
        shutil.copyfile(HEN / f, src / f)
    w = Worker(tmp_path / "hen" / "edits" / "hat")
    w.ok("open", master=str(src / "master.glb"), asset_json=str(src / "asset.json"), stem="hen", kind=None,
         height_m=None, budget=1107)
    for name, at, size in (("hat_brim", [0, 0.918, 0.29], [0.15, 0.012, 0.14]),
                           ("hat_crown", [0.004, 0.965, 0.29], [0.085, 0.085, 0.08])):
        r = w.ok("add", shape="cyl", join=True, name=name, at=at, size=size, rot=[0, 0, -8], paint=[20, 20, 20],
                 segments=12)
        assert r["summary"]["open_edges"] == 0 and r["summary"]["pieces"] == 1
    saved_ok(w, src, tmp_path, size=512)


def test_named_views_follow_the_declared_front(made, tmp_path):
    # a model whose asset.json says it faces -z (the farm hen): `front` shows its face, as `back` does at +z
    import json
    import raster as RA
    from PIL import Image
    src = tmp_path / "turned"
    src.mkdir()
    shutil.copyfile(made / "master.glb", src / "master.glb")
    doc = json.loads((made / "asset.json").read_text())
    doc["axes"] = {**doc.get("axes", {}), "front": "-z"}
    (src / "asset.json").write_text(json.dumps(doc))
    w = Worker(tmp_path / "t" / "edits" / "s")
    s = w.ok("open", master=str(src / "master.glb"), asset_json=str(src / "asset.json"), stem="animal", kind="animal",
             height_m=0.75, budget=1107)
    assert s["front"] == "-z"
    assert start(made, tmp_path).ok("summary")["front"] == "+z"
    turned = Image.open(w.ok("look", views=["front"], size=128)["pictures"][0]["path"])
    w2 = start(made, tmp_path, name="s2")
    plain = Image.open(w2.ok("look", views=["back"], size=128)["pictures"][0]["path"])
    a, b = np.asarray(turned).astype(int)[16:], np.asarray(plain).astype(int)[16:]     # below the view's name
    assert (np.abs(a - b).max(-1) > 8).mean() < 0.01, "front of a -z model is the back view of a +z one"
    lo, hi = np.zeros(3), np.ones(3)
    assert np.allclose(RA.named("front", lo, hi, "-z").d, RA.named("back", lo, hi).d)
    assert np.allclose(RA.named("right", lo, hi, "+x").d, [0, 0, 1])     # facing +x, its right side is +z


def test_select_by_paint(made, tmp_path):
    # "the red triangles above the head": a triangle's paint is the mean over its texture (a pixel texture is speckled)
    import where as WH
    w = start(made, tmp_path)
    r = w.ok("select", name="lips", where={"paint": {"colour": list(TX.LIPS), "within": 30}})
    m = model(w)
    assert 0 < r["triangles"] < len(m.F) // 4
    tex = m.tex["baseColor"]
    H, W_ = tex.shape[:2]
    uv = m.A["TEXCOORD_0"][m.F].mean(1)
    mid = tex[np.clip((uv[:, 1] * H).astype(int), 0, H - 1), np.clip((uv[:, 0] * W_).astype(int), 0, W_ - 1), :3]
    on_lips = np.abs(mid.astype(int) - TX.LIPS).sum(1) <= 30
    sel = m.sel["lips"]["tris"]
    assert (sel & on_lips).sum() >= 0.8 * sel.sum(), "the lips' triangles, read over their texture"
    assert (WH.evaluate(m, {"paint": {"colour": list(TX.LIPS), "within": 30}}) == sel).all()
    both = w.ok("select", name="some", where={"and": [{"paint": {"colour": list(TX.COAT)}}, TOP]})
    assert 0 < both["triangles"]
    ans = w.ask("select", name="none", where={"paint": {"colour": [0, 255, 0], "within": 0}})
    assert not ans["ok"], ans


def test_next_to_is_a_cut_parts_rim_and_moving_inside_it_keeps_the_lip(made, tmp_path):
    # the jaw's depth without a ledge at the closed lip (the review of Slice 3): move the jaw's skin less its rim along
    # the cut; the lip's spots stay where they were, so the closed mouth shows no step and no wall
    w = start(made, tmp_path)
    w.ok("select", name="lower_jaw", where=JAW)
    w.ok("cut", between=["lower_jaw", "rest"], cap={"paint": "darkest", "inside": True})
    w.ok("select", name="jaw_skin", where={"and": [{"selection": "lower_jaw"}, {"not": {"selection": "lower_jaw_cap"}}]})
    rim = w.ok("select", name="rim", where={"and": [{"selection": "jaw_skin"}, {"next_to": "lower_jaw_cap"}]})
    r = w.ok("select", name="jaw_under", where={"and": [{"selection": "jaw_skin"}, {"not": {"next_to": "lower_jaw_cap"}}]})
    m0 = model(w)
    assert 0 < rim["triangles"] and 0 < r["triangles"]
    from mesh import weld
    _, _, co = weld(m0.P, m0.F)
    cap_spots = set(co[m0.F[m0.sel["lower_jaw_cap"]["tris"]]].ravel())
    assert all(set(co[m0.F[k]]) & cap_spots for k in np.where(m0.sel["rim"]["tris"])[0])
    assert not any(set(co[m0.F[k]]) & cap_spots for k in np.where(m0.sel["jaw_under"]["tris"])[0])
    t = w.ok("transform", select="jaw_under", move=[0, -0.01, 0])
    assert t["summary"]["triangles"] == len(m0.F) and t["summary"]["open_edges"] == 0, "a move adds no triangle"
    m = model(w)
    from scipy.spatial import cKDTree
    before = m0.P[np.isin(co, np.array(sorted(cap_spots)))]
    d, _ = cKDTree(m.P).query(before)
    assert d.max() < 1e-7, "the lip and the cap stay put"
    moved = m0.P[np.unique(m0.F[m0.sel["jaw_under"]["tris"]])]
    assert cKDTree(m.P).query(moved + [0, -0.01, 0])[0].max() < 1e-7, "the rest of the jaw went 1 cm down"
    ans = w.ask("select", name="x", where={"next_to": "nowhere"})
    assert not ans["ok"] and "lower_jaw" in ans["valid"]


def test_weights_name_a_cap_only_when_it_follows_the_wrong_side(made, tmp_path):
    # the dog prover: weighting the tongue warned that the tongue cap follows the jaw (it should); weighting a fang to
    # the head warned that the palate follows the head (it should). A palate following the jaw is still named.
    w = start(made, tmp_path)
    w.ok("select", name="lower_jaw", where=JAW)
    w.ok("cut", between=["lower_jaw", "rest"], cap={"paint": "darkest", "inside": True})
    notes = w.ok("rig_auto")["notes"]
    assert not any("no inside to show" in n for n in notes), "the mouth was cut open in this session"
    w.ok("bone_set", name="jaw", head=[0, 0.55, 0.375], tail=[0, 0.52, 0.52])
    w.ok("skin_auto")
    # a palate set to follow the jaw is named when the jaw is weighted
    w.ok("weights", bone="jaw", select="lower_jaw_cap_rest", value=1)
    r = w.ok("weights", bone="jaw", select="lower_jaw", value=1)
    assert any(x.startswith("lower_jaw_cap_rest") for x in r["across_cut"]), r["across_cut"]
    w.ok("weights", bone="head", select="lower_jaw_cap_rest", value=1)
    assert w.ok("weights", bone="jaw", select="lower_jaw_cap", value=1)["across_cut"] == []
    w.ok("select", name="ear", where=EAR)
    assert w.ok("weights", bone="head", select="ear", value=1)["across_cut"] == []
