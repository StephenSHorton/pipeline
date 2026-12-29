"""The inside parts (inside.py, D61) through the worker, on the made-up textured animal with a skeleton placed by hand and
the metal rods of rods.py (so the case is that of a thing that is not an animal): the skin's files are the same bytes with and without them, they
travel with the model folder, say when they are out of date, are shown, kept in a save on request and exported per engine."""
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
sys.path[:0] = [str(HERE), str(HERE.parent)]
import paths  # noqa: E402,F401
import check as CK  # noqa: E402
import inside as IN  # noqa: E402
import pack  # noqa: E402
import rods  # noqa: E402
import textured as TX  # noqa: E402
from driver import Worker, check_master  # noqa: E402
from glb import GLB  # noqa: E402
from model import Model, Refused  # noqa: E402

EXPORT = HERE.parents[1] / "export"
BONES = [("base", None, [0, 0.35, -0.3], [0, 0.35, 0.0]), ("mast", "base", [0, 0.35, 0.0], [0, 0.4, 0.3]),
         ("arm", "mast", [0, 0.45, 0.3], [0, 0.6, 0.4]), ("lamp", "mast", [0.05, 0.3, 0.2], [0.06, 0.05, 0.2]),
         ("lamp_end", "lamp", [0.06, 0.05, 0.2], [0.06, 0.01, 0.24])]


def tree(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.fixture(scope="module")
def rigged(tmp_path_factory) -> Path:
    """A session's model folder: the animal's mesh on five bones, split between them by distance, and one clip."""
    t = tmp_path_factory.mktemp("rigged")
    made = TX.master(t)
    w = Worker(t / "asset" / "edits" / "s")
    w.ok("open", master=str(made / "master.glb"), asset_json=str(made / "asset.json"), stem="animal", kind="prop", budget=5000)
    for name, parent, head, tail in BONES:
        w.ok("bone_add", name=name, head=head, tail=tail, **({"parent": parent} if parent else {}))
    w.close()
    m = Model.load(w.session / "model")
    mid = np.array([(np.array(h) + t_) / 2 for _, _, h, t_ in BONES])
    d = np.linalg.norm(m.P[:, None] - mid[None], axis=2)
    k = np.argsort(d, 1)[:, :2]
    near = np.take_along_axis(d, k, 1) + 1e-3
    m.W = np.zeros((len(m.P), len(BONES)))
    np.put_along_axis(m.W, k, near[:, ::-1] / near.sum(1, keepdims=True), 1)
    m.clips = [{"name": "Nod", "seconds": 0.5, "fps": 12, "loop": True, "channels": {
        "mast": {"rx": [[0, 0, "linear"], [0.25, 20, "linear"], [0.5, 0, "linear"]]},
        "lamp": {"rz": [[0, 0, "linear"], [0.25, -25, "linear"], [0.5, 0, "linear"]], "y": [[0, 0, "linear"], [0.25, 0.03, "linear"], [0.5, 0, "linear"]]}}}]
    m.write(w.session / "model")
    return w.session / "model"


@pytest.fixture()
def w(rigged, tmp_path):
    shutil.copytree(rigged, tmp_path / "asset/edits/s/model")
    x = Worker(tmp_path / "asset/edits/s")
    x.ok("load")
    yield x
    x.close()


def test_without_them_every_file_is_what_it_was(w, tmp_path):
    w.ok("save", dir=str(tmp_path / "before"))
    before = tree(w.session / "model")
    assert "inside" not in w.ok("summary")
    made = rods.put_in(w)["inside"]
    now = tree(w.session / "model")
    assert set(now) - set(before) == set(IN.FILES) and now["state.json"] == before["state.json"] and now["source.glb"] == before["source.glb"]
    assert made["materials"] == ["metal"] and made["out_of_date"] is None
    a = w.ok("save", dir=str(tmp_path / "left"))
    assert a["inside"] == "left out", "leaving them out is the default, and said"
    assert tree(tmp_path / "left") == tree(tmp_path / "before")
    w.ok("inside_remove")
    assert set(tree(w.session / "model")) == set(before)
    assert "inside" not in w.ok("save", dir=str(tmp_path / "after")) and tree(tmp_path / "after") == tree(tmp_path / "before")


def test_kept_the_skin_moves_exactly_the_same(w, tmp_path):
    rods.put_in(w)
    a = w.ok("save", dir=str(tmp_path / "kept"), inside=True)
    assert a["files"] == ["master.glb", "asset.json", "with_inside.glb"] and a["inside"] == "kept"
    rep = check_master(tmp_path / "kept/master.glb", 64, 5000)
    assert rep["passed"], [r for r in rep["rows"] if r["status"] == "FAIL"]
    assert len([r for r in rep["rows"] if r["id"] == "inside" and r["status"] == "ok"]) == 5
    one, both = CK.Player(tmp_path / "kept/master.glb"), CK.Player(tmp_path / "kept/with_inside.glb")
    (times, a_), (_, b_) = one.frames(one.g.J["animations"][0]), both.frames(both.g.J["animations"][0])
    for f in range(len(times)):
        assert np.array_equal(one.skin(one.world(a_[f])), both.skin(both.world(b_[f])))
    J = both.g.J
    assert [x["name"] for x in J["meshes"][1:]] == ["inside_arm_metal", "inside_body_metal", "inside_lamp_metal"]
    assert J["meshes"][3]["extras"]["parts"] == ["rod_lamp", "rod_lamp_end"], "a limb's bones are one region"
    # each part is in the file where the session has it, on the bones the session hangs it on
    m = Model.load(w.session / "model")
    names = [J["nodes"][j]["name"] for j in J["skins"][0]["joints"]]
    for x in J["meshes"][1:]:
        at = {k: both.g.accessor(i) for k, i in x["primitives"][0]["attributes"].items()}
        ps = [p for p in m.inside["parts"] if p["name"] in x["extras"]["parts"]]
        P, W = (np.concatenate([p[k][p["F"]].reshape(-1, p[k].shape[1]) for p in ps]) for k in ("V", "W"))
        got = np.zeros((len(P), len(names)))
        np.add.at(got, (np.arange(len(P))[:, None], at["JOINTS_0"].astype(int)), at["WEIGHTS_0"])
        assert np.abs(at["POSITION"] - P).max() < 1e-6
        assert np.abs(got[:, [names.index(n) for n in m.bone_names()]] - W).max() < 1e-6, x["name"]
    # a changed skin, or a file that is not the one named, is caught
    f = tmp_path / "kept/with_inside.glb"
    g = GLB.load(f)
    b = bytearray(g.bin)
    v = J["bufferViews"][J["accessors"][J["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]["bufferView"]]
    b[v["byteOffset"] + 1] ^= 1
    bad = GLB(g.json_text, bytes(b), J).to_bytes()
    f.write_bytes(bad)
    fail = lambda: [r["text"] for r in check_master(tmp_path / "kept/master.glb", 64, 5000)["rows"] if r["status"] == "FAIL"]
    assert "does not match the sha256" in fail()[0]
    doc = json.loads((tmp_path / "kept/asset.json").read_text())
    doc["inside"]["sha256"] = hashlib.sha256(bad).hexdigest()
    (tmp_path / "kept/asset.json").write_text(json.dumps(doc))
    assert "skin CHANGED" in fail()[0]


def test_a_skin_without_a_material_is_not_an_inside_part_s(rigged, tmp_path):
    m = Model.load(rigged)
    IN.put(m, *rods.rods(m), "rods")
    for k in ("materials", "textures", "images", "samplers"):
        m.g.J.pop(k, None)
    for x in m.g.J["meshes"]:
        for p in x["primitives"]:
            p.pop("material", None)
    pack.save(m, tmp_path, inside=True)
    import with_inside as WI
    rows = WI.check(GLB.load(tmp_path / "master.glb"), tmp_path, json.loads((tmp_path / "asset.json").read_text()))
    assert len(rows) == 5 and all(r["status"] == "ok" for r in rows), rows


def test_half_leaves_no_scrap_in_the_air(rigged):
    """A band that crosses the middle and comes back, as a curled tail does: its cut-off end is not drawn."""
    m = Model.load(rigged)
    x = np.array([-1, -.6, -.2, .4, 1, .4, -.1]) * np.abs(m.P[:, 0]).max()
    y = np.array([0, 0, 0, 0, .1, .2, .2])
    m.P = np.array([[a, b, c] for a, b in zip(x, y) for c in (0., .1)])
    m.F = np.array([t for i in range(0, 12, 2) for t in ((i, i + 1, i + 2), (i + 1, i + 3, i + 2))])
    for flip in (1, -1):              # whichever side is the model's right
        m.P[:, 0] *= flip
        h = IN.Half(m)
        P = h.mix(m.P)
        assert len(h.F) == len(h.of) == len(P) // 3 > 0
        _, k = np.unique(np.round(P, 9), axis=0, return_inverse=True)
        seen = {int(k.ravel()[0])}
        for _ in range(len(h.F)):
            seen |= {int(i) for t in k.ravel()[h.F] if seen & set(t.tolist()) for i in t}
        assert seen == set(k.ravel().tolist()), "one piece"


def test_a_snapshot_carries_them_and_a_change_makes_them_out_of_date(w, tmp_path):
    rods.put_in(w)
    top = {"plane": {"point": [0, 0.6, 0], "normal": [0, 1, 0], "side": "above"}}
    assert w.ok("select", name="top", where=top)["summary"]["inside"]["out_of_date"] is None
    snap = tmp_path / "snap"
    shutil.copytree(w.session / "model", snap)
    for cmd, args, what in (("bone_set", {"name": "arm", "tail": [0, 0.62, 0.4]}, "joints"),
                            ("weights", {"bone": "arm", "select": "top", "value": 1}, "skin weights"),
                            ("transform", {"select": "top", "move": [0, 0.02, 0]}, "skin shape"),
                            ("recolour", {"select": "top", "colour": [90, 40, 40]}, None)):
        s = w.ok(cmd, **args)["summary"]["inside"]["out_of_date"]
        assert (s is None) if what is None else (what in s), (cmd, s)
        if what is None:
            continue
        for r in (w.ask("look", show="half", size=64), w.ask("save", dir=str(tmp_path / "no"), inside=True)):
            assert not r["ok"] and what in r["error"] and "inside_make" in r["error"], r
        assert not (tmp_path / "no").exists()
        w.ok("look", size=64)              # the skin alone is always there to see
        assert rods.put_in(w)["inside"]["out_of_date"] is None, "made again, they are right again"
        # what the core's undo does: the snapshot back over model/, then load
        shutil.rmtree(w.session / "model")
        shutil.copytree(snap, w.session / "model")
        assert w.ok("load")["inside"]["out_of_date"] is None


def test_shown_as_skin_inside_or_half(w, tmp_path):
    r = w.ask("look", show="inside")
    assert not r["ok"] and "no inside parts" in r["error"]
    rods.put_in(w)
    shot = lambda **a: np.asarray(Image.open(w.ok("look", views=["front"], size=128, **a)["pictures"][0]["path"])).astype(int)[20:]
    plain, skin, inside, half = shot(), shot(show="skin"), shot(show="inside"), shot(show="half")
    assert np.array_equal(plain, skin)
    # from the front the model's right is on the left of the picture: there half is the skin, exactly
    assert np.array_equal(half[:, :62], skin[:, :62])
    assert not np.array_equal(half[:, 66:], skin[:, 66:]) and not np.array_equal(inside, half)
    assert not np.array_equal(inside, shot(show="inside", clip="Nod", time=0.25)), "they move with the clip"
    assert not w.ask("look", show="half", colour_by="bone")["ok"] and w.ask("look", show="x")["valid"] == ["skin", "inside", "half", "cut"]
    # the same from a session's folder as present asks for it
    d, outs = w.session / "model", [tmp_path / f"{s}.glb" for s in IN.SHOWS[:3]]
    assert pack.main(["--glb", *[str(x) for o in outs for x in (d, o)], "--show", "skin,inside,half"]) == 0
    assert outs[0].read_bytes() == pack.drawn(d)
    skin_, in_, half_ = (GLB.load(o) for o in outs)
    assert [x["name"] for x in in_.J["meshes"]] == ["inside_arm_metal", "inside_body_metal", "inside_lamp_metal"] == [x["name"] for x in half_.J["meshes"][1:-1]]
    assert half_.J["meshes"][-1]["name"] == "back_side", "seen from the open side the far half is there, dark"
    assert len(in_.J["images"]) == 1 and [a["name"] for a in in_.J["animations"]] == ["Nod"]
    P = half_.accessor(half_.J["meshes"][0]["primitives"][0]["attributes"]["POSITION"])
    assert P[:, 0].max() < 1e-6 and P[:, 0].min() == skin_.accessor(0)[:, 0].min()
    used = {i for x in in_.J["meshes"] for p in x["primitives"] for i in (*p["attributes"].values(), p["indices"])}
    assert len(in_.J["accessors"]) == len(used) + 1 + len({i for s in in_.J["animations"][0]["samplers"] for i in (s["input"], s["output"])})


def test_taking_out_a_region_and_refusals(w):
    r = w.ask("inside_remove")
    assert not r["ok"]
    rods.put_in(w)
    r = w.ask("inside_remove", region="leg")
    assert not r["ok"] and r["valid"] == ["arm", "body", "lamp"]
    assert w.ok("inside_remove", region="lamp")["removed"] == 2
    assert w.ok("summary")["inside"]["regions"] == ["arm", "body"]
    r = w.ask("inside_make", maker="gears")
    assert not r["ok"] and r["valid"] == ["anatomy"]
    r = w.ask("inside_make")
    assert not r["ok"] and "four-legged" in r["error"], "bones placed by hand are no animal the anatomy knows"
    assert w.ok("summary")["inside"]["maker"] == "rods", "a refusal leaves what was there"


def test_what_a_maker_gives_is_checked(rigged):
    m = Model.load(rigged)
    parts, pic = rods.rods(m)
    IN.put(m, parts, pic, "t")
    kept = m.inside
    def bad(**k):
        with pytest.raises(Refused) as e:
            IN.put(m, [{**parts[0], **k}, *parts[1:]], pic, "t")
        assert m.inside is kept
        return e.value.error
    W = parts[0]["W"]
    assert "summing to 1" in bad(W=W * 0.5) and "summing to 1" in bad(W=np.full_like(W, 0.2))
    assert "finite" in bad(V=parts[0]["V"] * np.nan) and "does not have" in bad(F=parts[0]["F"] + 1000)
    assert "two inside parts" in bad(name=parts[1]["name"]) and "region" in bad(region="left leg")
    m.W = None
    with pytest.raises(Refused, match="bones and skin weights"):
        IN.make(m, {})


def test_regions_of_an_animals_rig():
    m = Model()
    legs = {"front_l": ["fu", "ff"], "back_l": ["bt"]}
    m.rig = {"legs": legs, "chains": {"spine": ["hips", "chest"], "neck": ["neck", "head"], "tail": ["tail_1"]}}
    m.bones = [{"name": n, "parent": p} for n, p in (("root", None), ("hips", "root"), ("chest", "hips"), ("neck", "chest"), ("head", "neck"),
               ("jaw", "head"), ("tail_1", "hips"), ("shoulder", "chest"), ("fu", "shoulder"), ("ff", "fu"), ("bt", "hips"), ("toe", "bt"))]
    assert rods.regions(m) == {"root": "body", "hips": "body", "chest": "body", "neck": "neck", "head": "head", "jaw": "head",
                             "tail_1": "tail", "shoulder": "front_l", "fu": "front_l", "ff": "front_l", "bt": "back_l", "toe": "back_l"}


def test_engines_get_them_only_when_they_were_kept(w, tmp_path):
    rods.put_in(w)
    for name, args in (("left", {}), ("kept", {"inside": True})):
        w.ok("save", dir=str(tmp_path / name), **args)
        for e in ("unreal", "roblox"):
            p = subprocess.run([sys.executable, "-B", str(EXPORT / e / f"export_{e}.py"), str(tmp_path / name), "--height", "1.5"],
                               capture_output=True, text=True)
            assert p.returncode == 0, p.stderr
    for e, more in (("unreal", {"SK_animal_inside_arm.glb", "SK_animal_inside_body.glb", "SK_animal_inside_lamp.glb", "T_animal_inside.png"}),
                    ("roblox", {"animal_with_inside.glb"})):
        a, b = tree(tmp_path / "left" / e), tree(tmp_path / "kept" / e)
        assert set(b) - set(a) == more and all(b[f] == h for f, h in a.items() if f != "manifest.json")
        man = json.loads((tmp_path / "kept" / e / "manifest.json").read_text())
        assert set(man["files"]) == set(b) - {"manifest.json"} and man["inside"]
        assert "inside" not in json.loads((tmp_path / "left" / e / "manifest.json").read_text())
    code = ("import sys, json; sys.path.insert(0, sys.argv[1]); import check_unreal as C; from pathlib import Path; "
            "r = C.check(Path(sys.argv[2]), Path(sys.argv[3])); print(json.dumps(r.rows, default=str))")
    p = subprocess.run([sys.executable, "-B", "-c", code, str(EXPORT / "unreal"), str(tmp_path / "kept/unreal"), str(tmp_path / "kept/master.glb")],
                       capture_output=True, text=True)
    # the made-up animal's normal map is flat, so no reader could tell its green channel's way: not about the insides
    rows = [r for r in json.loads(p.stdout) if r["check"] != "directx"]
    assert not [r for r in rows if r["status"] == "FAIL"] and len([r for r in rows if r["check"] == "inside"]) == 2, rows
    # Roblox: every mesh of the one file moves as the version's, in studs, on a root that moves nothing
    a, b = CK.Player(tmp_path / "kept/with_inside.glb"), CK.Player(tmp_path / "kept/roblox/animal_with_inside.glb")
    man = json.loads((tmp_path / "kept/roblox/manifest.json").read_text())
    Pa = a.g.accessor(a.g.J["meshes"][0]["primitives"][0]["attributes"]["POSITION"])
    k = 1.5 / float(np.ptp(Pa[:, 1])) / man["settings"]["metres_per_stud"]
    ends = [posed(p, 0.25) for p in (a, b)]
    assert len(ends[0]) == len(ends[1]) == 4
    for x, y in zip(*ends):
        assert np.abs(np.abs(x) * k - np.abs(y)).max() < 1e-4 * k      # turned half round about y: x and z change sign
    J = b.g.J
    root = J["skins"][0]["joints"].index(J["skins"][0]["skeleton"])
    for x in J["meshes"]:
        at = x["primitives"][0]["attributes"]
        assert not b.g.accessor(at["WEIGHTS_0"])[b.g.accessor(at["JOINTS_0"]) == root].any()


def posed(p, t: float) -> list[np.ndarray]:
    """Every mesh of a file at a time of its first clip (stages/export/master/rig.py, one mesh at a time)."""
    import rig
    out = []
    for i in range(len(p.g.J["meshes"])):
        J = json.loads(json.dumps(p.g.J))
        J["meshes"] = [J["meshes"][i]]
        for n in J["nodes"]:
            if "mesh" in n:
                if n["mesh"] == i:
                    n["mesh"] = 0
                else:
                    del n["mesh"]
        g = GLB(p.g.json_text, p.g.bin, J)
        r = rig.read(g)
        out.append(rig.skinned(r, g.accessor(J["meshes"][0]["primitives"][0]["attributes"]["POSITION"]).astype(float), r.clips[0], t))
    return out
