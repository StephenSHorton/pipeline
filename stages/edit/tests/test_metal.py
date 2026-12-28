"""Metal (D65): the `metal` command, what a save and the check make of it, and how the worker's pictures draw it. On the
made-up textured animal (textured.py); no asset from anyone, no model, no window."""
from __future__ import annotations

import json
import re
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
import paint as PT  # noqa: E402
import studio as ST  # noqa: E402
import textured as TX  # noqa: E402
from driver import check_master  # noqa: E402
from glb import GLB, material_maps  # noqa: E402
from model import Model  # noqa: E402
from test_paint import TOP, opened, small, unselected_same  # noqa: E402
from test_worker import fails, image_bytes, start  # noqa: E402

ROOT = HERE.parents[2]
ALL = {"box": {"min": [-9, -9, -9], "max": [9, 9, 9]}}


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return TX.master(tmp_path_factory.mktemp("made"))


def shot(w, **a) -> np.ndarray:
    return np.asarray(Image.open(w.ok("look", views=["top"], size=128, **a)["pictures"][0]["path"])).astype(int)


def saved(w, out: Path):
    w.ok("save", dir=str(out))
    return check_master(out / "master.glb", 64, 100000), json.loads((out / "asset.json").read_text()), GLB.load(out / "master.glb")


def test_a_part_is_metal_the_rest_is_untouched_and_the_save_passes(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="saddle", where=TOP)
    before = shot(w)
    r = w.ok("metal", select="saddle", roughness=0.35)
    assert r["metal_parts"] == ["saddle"] and r["roughness"] == pytest.approx(0.35, abs=0.01) and 0 < r["metal_share"] < 0.2
    after, m = shot(w), Model.load(w.session / "model")
    mask = m.selection("saddle")
    unselected_same(opened(made), m, mask)
    blue = m.tex["metallicRoughness"].reshape(-1, 4)[:, 2]
    fp = PT.footprints(m)
    assert set(blue[fp["idx"][mask[fp["tri"]]]]) == {255} and set(blue[fp["idx"][~mask[fp["tri"]]]]) == {0}
    changed = (before != after).any(-1)
    assert 0 < changed.mean() < 0.3, "the saddle is drawn otherwise, the rest is not"
    rep, doc, g = saved(w, tmp_path / "out")
    assert rep["passed"], fails(rep)
    assert g.J["materials"][0]["pbrMetallicRoughness"]["metallicFactor"] == 1.0
    assert doc["parts"]["parts"]["saddle"]["metal"] is True and doc["material"]["metal_share"] > 0 and doc["material"]["metallicFactor"] == 1.0
    a, b = image_bytes(made / "master.glb"), image_bytes(tmp_path / "out/master.glb")
    assert a["baseColor"] == b["baseColor"], "declaring metal changes no colour"
    # opened again, it is still declared; and the check still refuses metal nobody declared
    w2 = start(tmp_path / "out", tmp_path / "again")
    w2.ok("select", name="tail", where={"box": {"min": [-9, -9, -9], "max": [9, 9, -0.35]}})
    assert w2.ok("metal", select="tail")["metal_parts"] == ["saddle", "tail"]
    doc["parts"]["parts"]["saddle"]["metal"] = False
    (tmp_path / "out/asset.json").write_text(json.dumps(doc))
    assert "metal" in {x["id"] for x in check_master(tmp_path / "out/master.glb", 64, 100000)["rows"] if x["status"] == "FAIL"}


def test_taken_off_again_there_is_no_metal(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="all", where=ALL)
    w.ok("select", name="saddle", where=TOP)
    w.ok("metal", select="saddle")
    r = w.ok("metal", select="all", on=False)
    assert r["metal_parts"] == [] and r["metal_share"] == 0
    rep, doc, g = saved(w, tmp_path / "out")
    assert rep["passed"], fails(rep)
    assert g.J["materials"][0]["pbrMetallicRoughness"]["metallicFactor"] == 0.0
    assert not g.texture_pixels(material_maps(g.J["materials"][0])["metallicRoughness"]["index"])[..., 2].any()
    assert not any(v["metal"] for v in doc["parts"]["parts"].values())


def test_bare_metal_is_where_the_paint_shows_it(tmp_path):
    """Half the texels are painted red, half are bare grey: only the grey ones, inside the clip, turn metal; `colour` moves
    those alone."""
    m = small(tmp_path)
    m.meta["metal"] = {}      # it has no file, so no material factors to read
    red = np.indices((32, 32)).sum(0) % 2 == 0
    base = m.tex["baseColor"].copy()
    base[..., :3] = np.where(red[..., None], [200, 40, 40], [120, 120, 120])
    m.set_map("baseColor", base)
    m.sel["fill"] = {"tris": np.isin(np.arange(len(m.F)), (2, 3)), "where": ALL}
    was = m.clone()
    r = PT.metal(m, "fill", bare={"colour": [120, 120, 120], "within": 30}, colour=[180, 180, 180],
                 clip={"plane": {"point": [0.16, 0, 0], "normal": [1, 0, 0]}})
    assert r["metal_parts"] == ["fill"] and r["roughness"] == pytest.approx(PT.ROUGH, abs=0.02)
    unselected_same(was, m, m.sel["fill"]["tris"])
    tri, idx, pts, centred = PT.texel_pairs(m, m.sel["fill"]["tris"])
    bare = m.tex["baseColor"].reshape(-1, 4)[idx, 0] == m.tex["baseColor"].reshape(-1, 4)[idx, 1]
    on = m.tex["metallicRoughness"].reshape(-1, 4)[idx, 2] == 255
    assert np.array_equal(on[centred], (bare & (pts[:, 0] > 0.16))[centred]) and on.any()
    assert set(m.tex["baseColor"].reshape(-1, 4)[idx[on], 0]) == {180}
    assert set(m.tex["baseColor"].reshape(-1, 4)[idx[~on & bare], 0]) == {120}


def test_a_new_colour_reaches_the_padding_round_the_part(tmp_path):
    """The texels round a part, which no triangle shows, take its colour too: an engine that blurs a texture reads them."""
    m = small(tmp_path)
    m.meta["metal"] = {}
    ab = np.isin(np.arange(len(m.F)), (0, 1))
    shown = PT.texel_pairs(m, ab)[1]
    base = m.tex["baseColor"].copy()
    base.reshape(-1, 4)[shown, :3] = 120
    m.set_map("baseColor", base)
    m.sel["ab"] = {"tris": ab, "where": ALL}
    PT.metal(m, "ab", colour=[180, 180, 180])
    changed = (m.tex["baseColor"] != base).any(-1).ravel()
    assert changed.sum() > len(set(shown)) and set(m.tex["baseColor"].reshape(-1, 4)[changed, 0]) == {180}


def test_every_engine_folder_carries_the_metal(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="saddle", where=TOP)
    w.ok("metal", select="saddle")
    _, _, g = saved(w, tmp_path / "out")
    want = g.texture_pixels(material_maps(g.J["materials"][0])["metallicRoughness"]["index"])[..., 2]
    run = lambda *a: subprocess.run([sys.executable, "-B", *map(str, a)], capture_output=True, text=True)
    for engine in ("roblox", "sbox", "unreal"):
        p = run(ROOT / f"stages/export/{engine}/export_{engine}.py", tmp_path / "out", "--out", tmp_path / engine)
        assert p.returncode == 0, p.stdout + p.stderr
    got = np.asarray(Image.open(next((tmp_path / "roblox").glob("*_metalness.png"))))
    assert np.array_equal(got, want)
    assert np.array_equal(np.asarray(Image.open(next((tmp_path / "unreal").glob("*_ORM.png"))))[..., 2], want)
    p = run(ROOT / "stages/export/sbox/check_sbox.py", tmp_path / "out", "--out", tmp_path / "sbox")
    assert p.returncode == 0 and "metal varies" in p.stdout, p.stdout
    # Unreal's check rebuilds a model without asset.json: it asks the master's whether metal is declared, and still minds
    check = lambda: run(ROOT / "stages/export/unreal/check_unreal.py", tmp_path / "unreal", "--master", tmp_path / "out/master.glb").stdout
    lines = lambda: [x for x in check().splitlines() if "[roundtrip]" in x]
    assert "fails: ['metal']" not in lines()[0]
    doc = json.loads((tmp_path / "out/asset.json").read_text())
    doc["parts"]["parts"]["saddle"]["metal"] = False
    (tmp_path / "out/asset.json").write_text(json.dumps(doc))
    assert "'metal'" in lines()[0] and lines()[0].startswith("FAIL")


def test_refusals_change_nothing(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="saddle", where=TOP)
    assert "bare.colour" in w.ask("metal", select="saddle", bare={"colour": [0, 255, 0], "within": 5})["error"]
    assert not w.ask("metal", select="nothing")["ok"]
    m = Model.load(w.session / "model")
    assert m.maps_changed == [] and "metal" not in m.meta


def test_metal_normals_turn_with_a_moving_part(made):
    """A clip that turns the whole model a quarter turn turns the normals its metal reflects by."""
    m = opened(made)
    t = np.arange(len(m.F))
    b, toward = np.full((len(t), 3), 1 / 3), np.array([0.3, 0.8, 0.52])
    uv = m.A["TEXCOORD_0"][m.F].mean(1)
    R = np.array([[0, 0, 1.0], [0, 1, 0], [-1, 0, 0]])
    rest, turned = ST.normals(m, m.P, t, b, uv, toward), ST.normals(m, m.P @ R.T, t, b, uv, R @ toward)
    assert np.abs(turned - rest @ R.T).max() < 1e-3


def test_the_studio_is_the_viewers_and_shows_metal_as_metal():
    src = (ROOT / "app/src/kit/psx-viewport/studio.ts").read_text()
    theirs = {k: float(v) for k, v in re.findall(r"^  (\w+): ([\d.]+),", src, re.M)}
    assert {k: theirs[k] for k in ST.STUDIO} == ST.STUDIO
    # a round thing: brighter at the lamp than away from it, never black, and polished shows sharper shapes than dull
    a = np.linspace(0, 2 * np.pi, 200)
    N = np.stack([np.sin(a) * 0.9, np.cos(a) * 0.9, np.full(200, np.sqrt(1 - 0.81))], 1)
    key = np.array([0.45, 0.8, 0.55]) / np.linalg.norm([0.45, 0.8, 0.55])
    grey = np.full((200, 3), 0.7)
    toward = np.array([0, 0, 1.0])
    see = lambda rough, N=N: ST.shine(grey, np.full(200, rough), N, toward, key)[:, 0]
    a = np.linspace(-1.4, 1.4, 200)
    pipe = np.stack([np.sin(a), np.zeros(200), np.cos(a)], 1)
    steep = lambda v: np.abs(np.diff(v)).max()
    assert see(0.3).min() > 0.1 and steep(see(0.3, pipe)) > 1.5 * steep(see(0.9, pipe))
    # a lamp lights its room (the lantern's fill is next to nothing): the room is never darker than a share of the key
    assert ST.room(np.stack([-key, [0, -1.0, 0]]), np.full(2, 0.4), key).min() >= ST.KEY * ST.STUDIO["bounce"] * ST.STUDIO["room"] * ST.STUDIO["line"] / np.pi
    assert "key * ${f(STUDIO.bounce)}" in src
    assert see(0.6)[np.argmax(N @ key)] > see(0.6)[np.argmin(N @ key)] + 0.2
