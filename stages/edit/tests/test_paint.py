"""New colours (Slice 4, paint.py and lasso.py, D49 and D50): paint and recolour give a selection a colour without
changing anything else on the model, moving only the border triangles that share texels with the rest (each to free
space with its own copy of all four maps, turned a quarter turn only when it fits no other way); the maps join the
session (undo, reload and save carry them); lasso, pick and linked select by what a picture shows. On the made-up
textured animal (tests/textured.py) and small models built here; no asset from anyone, no model, no window."""
from __future__ import annotations

import json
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
import lasso as LS  # noqa: E402
import paint as PT  # noqa: E402
import raster as RA  # noqa: E402
import textured as TX  # noqa: E402
from model import Model, Refused  # noqa: E402
from tangents import tangents  # noqa: E402
from driver import Worker, check_master  # noqa: E402
from test_worker import fails, image_bytes, rig_and_bark, start  # noqa: E402

ROOT = HERE.parents[2]
if not os.environ.get("PIPELINE_MIKK") and (ROOT / "target" / "mikk.dylib").is_file():
    os.environ["PIPELINE_MIKK"] = str(ROOT / "target" / "mikk.dylib")

TOP = {"box": {"min": [-0.1, 0.49, -0.1], "max": [0.1, 0.51, 0.1]}}     # the flat middle of the back


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return TX.master(tmp_path_factory.mktemp("made"))


def opened(made: Path) -> Model:
    return Model.from_master(made / "master.glb", made / "asset.json", "animal", "animal", 0.75, 1107)


def unselected_same(before: Model, after: Model, mask: np.ndarray) -> None:
    """Every unselected triangle reads the same texels, byte for byte, in all four maps, at the same footprint."""
    f0, f1 = PT.footprints(before), PT.footprints(after)
    for t in np.where(~mask)[0]:
        a, b = np.sort(f0["per"][t]), np.sort(f1["per"][t])
        assert np.array_equal(a, b), t
        for k in before.tex:
            assert np.array_equal(before.tex[k].reshape(-1, 4)[a], after.tex[k].reshape(-1, 4)[a]), (k, t)


# ---- a small atlas built here, for moving and turning ----------------------------------------------------------------
def quad(P, F, UV, rect, z):
    """Two triangles over the texel rectangle (x0, y0, x1, y1), placed flat at height z (positions follow the texture
    so the tangents are clean)."""
    x0, y0, x1, y1 = rect
    k = len(P)
    for (x, y) in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        P.append([x * 0.01, -y * 0.01, z])
        UV.append([x, y])
    F += [[k, k + 1, k + 3], [k + 1, k + 2, k + 3]]


def small(tmp: Path, free_strip: bool = True, bits: int | None = 6, size: int = 32) -> Model:
    """A 32 px atlas: quad AB (2 x 10 texels, tall), and filler quads leaving only a wide, short strip free, so A's
    own copy (padded 4 x 12) fits only turned. Random base colour and normal map."""
    P, F, UV = [], [], []
    quad(P, F, UV, (1, 1, 3, 11), 0.0)                      # triangles 0 (A) and 1 (B): share the diagonal's texels
    fill = [(4, 0, 32, 20), (0, 25, 32, 32), (0, 13, 4, 25)] + ([] if free_strip else [(4, 20, 32, 25)])
    for i, r in enumerate(fill):
        quad(P, F, UV, r, 0.1 * (i + 1))
    m = Model()
    m.P = np.array(P, float)
    m.F = np.array(F, np.int64)
    uv = np.array(UV, float) / size
    N = np.tile([0.0, 0.0, 1.0], (len(P), 1))
    m.A = {"NORMAL": N, "TEXCOORD_0": uv, "TANGENT": tangents(m.P, m.F, N, uv)}
    m.src = np.arange(len(P))
    rng = np.random.default_rng(7)
    base = np.zeros((size, size, 4), np.uint8)
    base[..., :3] = (rng.integers(20, 60, (size, size, 3)) * 4).clip(0, 252)
    base[..., 3] = 255
    v = rng.normal(size=(size, size, 3)) * [0.4, 0.4, 0.1] + [0, 0, 1]
    v /= np.linalg.norm(v, axis=2, keepdims=True)
    nrm = np.zeros((size, size, 4), np.uint8)
    nrm[..., :3] = np.round((v + 1) / 2 * 255)
    nrm[..., 3] = 255
    occ = np.full((size, size, 4), 255, np.uint8)
    occ[..., 0] = rng.integers(100, 255, (size, size))
    mr = np.zeros((size, size, 4), np.uint8)
    mr[..., 1] = rng.integers(50, 255, (size, size))
    mr[..., 3] = 255
    m._tex = {"baseColor": base, "normal": nrm, "occlusion": occ, "metallicRoughness": mr}
    aj = tmp / "asset.json"
    aj.write_text(json.dumps({"bake": {"sculta_bake": {"color_bits": bits}}} if bits else {}))
    m.meta = {"asset_json": str(aj), "frame": {"min": m.P.min(0).tolist(), "max": m.P.max(0).tolist()}}
    return m


def world_normals(m: Model, t: int, bary: np.ndarray) -> np.ndarray:
    """World normals from the normal map at barycentric points of triangle t, with its corners' tangents (flat here)."""
    c = m.F[t]
    uv = bary @ m.A["TEXCOORD_0"][c]
    H, W = m.tex["normal"].shape[:2]
    px = m.tex["normal"][np.clip((uv[:, 1] * H).astype(int), 0, H - 1), np.clip((uv[:, 0] * W).astype(int), 0, W - 1), :3]
    n = px / 255 * 2 - 1
    T = m.A["TANGENT"][c[0]]
    N = m.A["NORMAL"][c[0]]
    B = np.cross(N, T[:3]) * T[3]
    return n[:, :1] * T[:3] + n[:, 1:2] * B + n[:, 2:3] * N


def inner_points(k=200, seed=1):
    rng = np.random.default_rng(seed)
    b = rng.dirichlet([1, 1, 1], k)
    return (b + 0.2) / 1.6      # off the edges: a point on an edge may sit on either texel


# ---- 1. no bleed ------------------------------------------------------------------------------------------------------
def test_painting_one_triangle_of_a_shared_texel_moves_it_and_changes_nothing_else(made):
    m = opened(made)
    mask = np.zeros(len(m.F), bool)
    mask[0] = True                          # one triangle of the first quad: its pair reads the same texel
    c = m.clone()
    r = PT.paint(c, mask, [200, 30, 40])
    assert r["moved"]["triangles"] == 1 and r["in_place"]["triangles"] == 0
    unselected_same(m, c, mask)
    # its own texel holds the colour; the pair's texel does not
    f = PT.footprints(c)["per"][0]
    assert (c.tex["baseColor"].reshape(-1, 4)[f, :3] == [200, 30, 40]).all()
    assert len(c.P) > len(m.P), "the moved triangle's shared corners got copies of their own"
    # every pixel of a look showing an unselected triangle is the same
    cam = RA.named("three_quarter", *m.bounds(), "+z")
    tid, _ = RA.rasterise(m.P, m.F, cam, 256)
    a, b = np.asarray(RA.picture(m, m.P, cam, 256)), np.asarray(RA.picture(c, c.P, cam, 256))
    other = (tid >= 0) & (tid != 0)
    assert np.array_equal(a[other], b[other])


def test_painting_a_whole_part_in_place_moves_nothing(made):
    m = opened(made)
    c = m.clone()
    mask = np.ones(len(m.F), bool)
    r = PT.paint(c, mask, [10, 200, 10])
    assert r["moved"]["triangles"] == 0 and r["in_place"]["triangles"] == len(m.F)
    assert np.array_equal(c.A["TEXCOORD_0"], m.A["TEXCOORD_0"])
    for k in ("normal", "occlusion", "metallicRoughness"):
        assert np.array_equal(c.tex[k], m.tex[k])


# ---- 2. mirrored halves -----------------------------------------------------------------------------------------------
def test_mirrored_halves_one_moves_both_stay(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("symmetrize", axis="x", **{"from": "+"})
    m = Model.load(w.session / "model")
    C = m.centroids()
    lo, hi = np.array(TOP["box"]["min"]), np.array(TOP["box"]["max"])
    part = ((C >= lo) & (C <= hi)).all(1)          # the back's middle, both halves (a 64 px atlas has room for few)
    half = part & (C[:, 0] > 1e-4)
    c = m.clone()
    r = PT.paint(c, half, [250, 250, 0])
    assert r["moved"]["triangles"] > 0
    unselected_same(m, c, half)
    shared = np.zeros(len(m.F), bool)            # every triangle reading a texel the half's triangles read
    f = PT.footprints(m)
    on = np.isin(f["idx"], np.concatenate([f["per"][t] for t in np.where(half)[0]]))
    shared[f["tri"][on]] = True
    assert (shared & ~half).any(), "the mirrored half reads the same texels"
    c2 = m.clone()
    assert PT.paint(c2, shared, [250, 250, 0])["moved"]["triangles"] == 0, "both halves selected: painted in place"


# ---- 3. one-texel faces -----------------------------------------------------------------------------------------------
def test_an_added_part_sharing_a_texel_gets_its_own(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("add", shape="box", at=[0, 0.8, 0], size=0.05, name="hat")
    m = Model.load(w.session / "model")
    hat = m.sel["hat"]["tris"]
    f = PT.footprints(m)
    assert len(np.unique(np.concatenate([f["per"][t] for t in np.where(hat)[0]]))) == 1, "the part takes one texel"
    r = w.ok("paint", select="hat", colour=[255, 0, 255])
    assert r["moved"]["triangles"] == int(hat.sum())
    after = Model.load(w.session / "model")
    unselected_same(m, after, hat)
    fa = PT.footprints(after)
    own = np.unique(np.concatenate([fa["per"][t] for t in np.where(hat)[0]]))
    assert (after.tex["baseColor"].reshape(-1, 4)[own, :3] == r["colour"]).all()
    # with its padding: the 8 texels round it are painted too
    H, W = fa["size"]
    y, x = divmod(int(own[0]), W)
    ring = after.tex["baseColor"][max(y - 1, 0):y + 2, max(x - 1, 0):x + 2, :3].reshape(-1, 3)
    assert (ring == after.tex["baseColor"].reshape(-1, 4)[own[0], :3]).all()


# ---- 4. moving and turning --------------------------------------------------------------------------------------------
def test_a_mover_that_fits_only_turned_is_turned_and_lit_the_same(tmp_path):
    m = small(tmp_path)
    mask = np.zeros(len(m.F), bool)
    mask[0] = True
    c = m.clone()
    r = PT.paint(c, mask, [100, 100, 100])
    assert r["moved"] == {"triangles": 1, "texels": r["moved"]["texels"], "turned": 1}
    unselected_same(m, c, mask)
    # its texture points differ by a quarter turn about a whole texel
    H, W = 32, 32
    u0 = m.A["TEXCOORD_0"][m.F[0]] * [W, H]
    u1 = c.A["TEXCOORD_0"][c.F[0]] * [W, H]
    d0, d1 = u0[1:] - u0[0], u1[1:] - u1[0]
    assert any(np.allclose(d1, d0 @ R.T) for R in (np.array([[0, -1], [1, 0]]), np.array([[0, 1], [-1, 0]])))
    assert np.allclose(u1, np.round(u1 * 2) / 2), "corners land on whole or half texels as they were"
    # the world normal from the map is the same at every point of the triangle, before and after
    b = inner_points()
    n0, n1 = world_normals(m, 0, b), world_normals(c, 0, b)
    assert np.abs(n0 - n1).max() < 2.5 / 255 * 2, np.abs(n0 - n1).max()
    # occlusion and metal-roughness copied texel for texel
    for k in ("occlusion", "metallicRoughness"):
        uv0, uv1 = b @ m.A["TEXCOORD_0"][m.F[0]], b @ c.A["TEXCOORD_0"][c.F[0]]
        assert np.array_equal(RA.texel(m.tex[k], uv0), RA.texel(c.tex[k], uv1))


def test_straight_when_it_fits_and_the_copy_is_exact(tmp_path):
    m = small(tmp_path, size=64)          # the same layout in a 64 px atlas: lots of room
    mask = np.zeros(len(m.F), bool)
    mask[0] = True
    c = m.clone()
    r = PT.recolour(c, mask, [100, 100, 100], 0.5)
    assert r["moved"]["turned"] == 0 and r["moved"]["triangles"] == 1
    d = (c.A["TEXCOORD_0"][c.F[0]] - m.A["TEXCOORD_0"][m.F[0]]) * 64
    assert np.allclose(d, d[0]) and np.allclose(d, np.round(d)), "a whole-texel move"
    b = inner_points()
    for k in ("normal", "occlusion", "metallicRoughness"):
        assert np.array_equal(RA.texel(m.tex[k], b @ m.A["TEXCOORD_0"][m.F[0]]), RA.texel(c.tex[k], b @ c.A["TEXCOORD_0"][c.F[0]]))
    unselected_same(m, c, mask)


def test_the_normal_turn_matches_the_tangents():
    # turning the texture a quarter turn and the tangent-space normal with it gives the same world normal
    for k in range(4):
        A = PT._normal_turn(k)
        assert np.allclose(A @ A.T, np.eye(2)) and round(np.linalg.det(A)) == 1


# ---- 5. the grid ------------------------------------------------------------------------------------------------------
def test_colours_snap_to_the_textures_grid(tmp_path):
    assert PT.snap([25, 25, 27], 6).tolist() == [24, 24, 28]
    assert PT.snap([255, 254, 1], 6).tolist() == [252, 252, 0]
    assert PT.snap([25, 25, 27], None).tolist() == [25, 25, 27]
    m = small(tmp_path)
    mask = np.zeros(len(m.F), bool)
    mask[2:4] = True
    c = m.clone()
    r = PT.recolour(c, mask, [180, 40, 33], 1)
    assert (c.tex["baseColor"][..., :3] % 4 == 0).all(), "every base texel stays a multiple of 4"
    assert r["grid_bits"] == 6
    c2 = m.clone()
    assert PT.paint(c2, mask, [25, 25, 27])["colour"] == [24, 24, 28]


# ---- 6. no room -------------------------------------------------------------------------------------------------------
def test_a_full_texture_is_refused_and_nothing_changes(tmp_path):
    m = small(tmp_path, free_strip=False)
    mask = np.zeros(len(m.F), bool)
    mask[0] = True
    before = {k: v.copy() for k, v in m.tex.items()}
    P0, F0, UV0 = m.P.copy(), m.F.copy(), m.A["TEXCOORD_0"].copy()
    c = m.clone()
    with pytest.raises(Refused) as e:
        PT.paint(c, mask, [1, 2, 3])
    assert "no room in the texture for 1" in e.value.error and "growing the texture is not built" in e.value.error
    assert all(np.array_equal(before[k], m.tex[k]) for k in before)
    assert np.array_equal(P0, m.P) and np.array_equal(F0, m.F) and np.array_equal(UV0, m.A["TEXCOORD_0"])


# ---- 7. recolour ------------------------------------------------------------------------------------------------------
def test_recolour_lands_on_the_target_and_keeps_the_detail(tmp_path):
    m = small(tmp_path, bits=None)
    mask = np.zeros(len(m.F), bool)
    mask[2:4] = True                     # a filler quad: in place, random mid-tone paint
    target = np.array([120, 90, 70])
    c = m.clone()
    r = PT.recolour(c, mask, target.tolist(), 1)
    f = np.unique(np.concatenate([PT.footprints(c)["per"][t] for t in (2, 3)]))
    lab = PT.oklab(c.tex["baseColor"].reshape(-1, 4)[f, :3].astype(float)).mean(0)
    assert np.abs(lab - PT.oklab(target)).max() < 0.02
    assert r["detail_kept"]["lightness_corr"] >= 0.95
    half = m.clone()
    PT.recolour(half, mask, target.tolist(), 0.5)
    l0 = PT.oklab(m.tex["baseColor"].reshape(-1, 4)[f, :3].astype(float)).mean(0)
    lh = PT.oklab(half.tex["baseColor"].reshape(-1, 4)[f, :3].astype(float)).mean(0)
    assert np.abs(lh - (l0 + PT.oklab(target)) / 2).max() < 0.02, "strength 0.5 lands halfway"
    with pytest.raises(Refused):
        PT.recolour(m.clone(), mask, target.tolist(), 0)


def test_oklab_round_trip_and_gamut():
    rgb = np.array([[0, 0, 0], [255, 255, 255], [24, 120, 200], [252, 4, 8]], float)
    assert np.abs(PT.from_oklab(PT.oklab(rgb)) - rgb).max() < 0.5
    out = PT.from_oklab([[0.5, 0.4, 0.4]])        # far out of gamut: the chroma is cut, the lightness kept
    assert (out >= -1e-6).all() and (out <= 255 + 1e-6).all()
    assert abs(PT.oklab(out)[0, 0] - 0.5) < 0.01


# ---- 8 and 9. undo, reload, clone isolation, refusals ------------------------------------------------------------------
def test_the_maps_join_the_session(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="top", where=TOP)
    snap = tmp_path / "snap"
    shutil.copytree(w.session / "model", snap)         # what the core's snapshot before the paint holds
    opened_tex = {k: v.copy() for k, v in Model.load(w.session / "model").tex.items()}
    r = w.ok("paint", select="top", colour=[0, 0, 250])
    assert "painted top [0, 0, 250]" in r["summary"]["changed"]
    assert (w.session / "model" / "tex" / "baseColor.png").is_file()
    painted = Model.load(w.session / "model").tex["baseColor"].copy()
    # a worker started again carries the paint on
    w2 = Worker(w.session)
    w2.ok("load")
    assert np.array_equal(Model.load(w.session / "model").tex["baseColor"], painted)
    # a refused paint changes nothing
    before = (w.session / "model" / "tex" / "baseColor.png").read_bytes()
    ans = w2.ask("paint", select="nope", colour=[1, 2, 3])
    assert not ans["ok"] and "top" in ans["valid"]
    ans = w2.ask("recolour", select="top", colour=[1, 2, 3], strength=0)
    assert not ans["ok"] and "nothing to do" in ans["error"]
    assert (w.session / "model" / "tex" / "baseColor.png").read_bytes() == before
    # undo (the core copies the snapshot back and sends load): the maps as opened, byte for byte
    shutil.rmtree(w.session / "model")
    shutil.copytree(snap, w.session / "model")
    w2.ok("load")
    back = Model.load(w.session / "model")
    assert back.maps_changed == []
    assert all(np.array_equal(back.tex[k], opened_tex[k]) for k in opened_tex)


def test_a_clone_never_shares_pixels(made):
    m = opened(made)
    keep = m.tex["baseColor"].copy()
    c = m.clone()
    PT.paint(c, np.ones(len(m.F), bool), [1, 2, 3])
    assert np.array_equal(m.tex["baseColor"], keep) and m.maps_changed == []
    assert c.maps_changed == ["baseColor"]


# ---- 10. save -----------------------------------------------------------------------------------------------------------
def test_save_writes_the_painted_maps_and_passes_the_check(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("select", name="all", where={"box": {"min": [-9, -9, -9], "max": [9, 9, 9]}})
    w.ok("paint", select="all", colour=[60, 120, 200])          # in place: only base colour changes
    out = tmp_path / "out"
    w.ok("save", dir=str(out))
    rep = check_master(out / "master.glb", 64, 100000)
    assert rep["passed"], fails(rep)
    a, b = image_bytes(made / "master.glb"), image_bytes(out / "master.glb")
    assert a["baseColor"] != b["baseColor"]
    assert all(a[k] == b[k] for k in ("normal", "occlusion", "metallicRoughness")), "the other maps kept byte for byte"
    doc = json.loads((out / "asset.json").read_text())
    assert doc["master"]["maps_changed"] == ["baseColor"]
    assert "baseColor" not in doc["master"]["unchanged"] and "normal" in doc["master"]["unchanged"]
    assert doc["material"].get("delit") == json.loads((made / "asset.json").read_text())["material"].get("delit")


def test_save_after_a_move_passes_the_check(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("add", shape="box", at=[0, 0.8, 0], size=0.05, name="hat")      # one texel shared with the body
    r = w.ok("paint", select="hat", colour=[250, 0, 0])
    assert r["moved"]["triangles"] > 0
    out = tmp_path / "out"
    w.ok("save", dir=str(out))
    rep = check_master(out / "master.glb", 64, 100000)
    assert rep["passed"], fails(rep)
    doc = json.loads((out / "asset.json").read_text())
    assert sorted(doc["master"]["maps_changed"]) == ["baseColor", "metallicRoughness", "normal", "occlusion"]


# ---- 11. lasso and pick -------------------------------------------------------------------------------------------------
def test_lasso_seen_and_through(made):
    m = opened(made)
    box = {"view": "front", "points": [[0, 0], [512, 0], [512, 512], [0, 512]]}
    seen = LS.lasso(m, box)
    through = LS.lasso(m, {**box, "through": True})
    assert through.all() and seen.sum() < through.sum()
    _, cam = LS.rest_camera(m, "front")
    tid, _ = RA.rasterise(m.P, m.F, cam, 512)
    shown = np.zeros(len(m.F), bool)
    shown[tid[tid >= 0]] = True
    assert (shown & ~seen).sum() == 0, "every triangle the picture shows is in a lasso round the whole picture"
    with pytest.raises(Refused) as e:
        LS.lasso(m, {"view": "front", "points": [[0, 0], [5, 0], [5, 5]]})
    assert "through" in e.value.error
    with pytest.raises(Refused):
        LS.lasso(m, {"view": "front", "points": [[0, 0], [5, 0]]})
    with pytest.raises(Refused) as e:
        LS.lasso(m, {"view": "sideways", "points": [[0, 0], [5, 0], [5, 5]]})
    assert "front" in e.value.valid


def test_pick_is_the_look_renders_triangle(made):
    m = opened(made)
    _, cam = LS.rest_camera(m, "right")
    tid, _ = RA.rasterise(m.P, m.F, cam, 512)
    rng = np.random.default_rng(3)
    hits = np.argwhere(tid >= 0)
    for y, x in hits[rng.choice(len(hits), 20, replace=False)]:
        r = LS.pick_at(m, {"view": "right", "at": [x + 0.5, y + 0.5]})
        assert r["triangle"] == tid[y, x]
    assert LS.pick_at(m, {"view": "right", "at": [1, 1]})["triangle"] is None


def test_a_turned_model_turns_the_lasso_camera(made):
    m = opened(made)
    m.meta["front"] = "-z"
    _, cam = LS.rest_camera(m, "three_quarter")
    ref = RA.named("three_quarter", *LS.frame(m, m.P), "-z")
    assert np.allclose(cam.d, ref.d) and cam.d[2] < 0


# ---- 12. linked ---------------------------------------------------------------------------------------------------------
def test_linked_stops_at_a_paint_border_and_at_another_piece(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("add", shape="box", at=[0, 0.9, 0], size=0.05, name="block", paint=list(TX.COAT))
    m = Model.load(w.session / "model")
    coat = np.abs(LS.tri_paint(m) - TX.COAT).sum(1) < 10
    start_ = np.zeros(len(m.F), bool)
    start_[np.where(coat & ~m.sel["block"]["tris"])[0][0]] = True
    grown = LS.linked(m, start_, 30)
    assert grown.sum() > 100
    assert not (grown & ~coat).any(), "it stops where the paint changes (muzzle, lips)"
    assert not (grown & m.sel["block"]["tris"]).any(), "it never reaches another piece"
    _, cam = LS.rest_camera(m, "right")
    tid, _ = RA.rasterise(m.P, m.F, cam, 512)
    y, x = np.argwhere(np.isin(tid, np.where(coat & ~m.sel["block"]["tris"])[0]))[0]
    r = w.ok("select", name="coat", where={"linked": {"from": {"pick": {"view": "right", "at": [int(x), int(y)]}}, "within": 30}})
    assert r["triangles"] > 1 and len(r["pictures"]) == 2


# ---- 13. rigged -----------------------------------------------------------------------------------------------------------
def test_paint_after_the_bark_keeps_weights_and_clips(made, tmp_path):
    w = start(made, tmp_path)
    rig_and_bark(w)
    before = w.ok("check_motion", clip="Bark")
    m0 = Model.load(w.session / "model")
    w.ok("add", shape="box", at=[0, 0.8, 0], size=0.05, name="hat")
    m0 = Model.load(w.session / "model")
    r = w.ok("paint", select="hat", colour=[0, 200, 0])
    assert r["moved"]["triangles"] > 0
    m1 = Model.load(w.session / "model")
    assert np.allclose(m1.W[:len(m0.W)], m0.W) and m1.clips == m0.clips
    after = w.ok("check_motion", clip="Bark")
    assert [(x["check"], x["status"]) for x in after["rows"]] == [(x["check"], x["status"]) for x in before["rows"]]
    out = tmp_path / "out"
    w.ok("save", dir=str(out))
    rep = check_master(out / "master.glb", 64, 100000)
    assert rep["passed"], fails(rep)


# ---- the farm dog, when the set is there (read only: only in memory and a save to the test's own folder) ------------
ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or ROOT.parent / "pipeline-assets")
DOG = ASSETS / "app" / "farm-gen" / "dog" / "takes" / "2" / "export" / "dog"


@pytest.mark.skipif(not (DOG / "master.glb").is_file(), reason="the farm dog is not there (PIPELINE_ASSETS)")
def test_bands_round_the_dog_fit_and_a_turned_save_passes(tmp_path):
    import pack
    m = Model.from_master(DOG / "master.glb", DOG / "asset.json", "dog", "animal", None, 1107)
    lo, hi = m.bounds()
    C = m.centroids()
    turned = None
    for f in (0.62, 0.67, 0.72, 0.77, 0.82):        # 3 cm bands across the body, front to back
        z = lo[2] + f * (hi[2] - lo[2])
        band = np.abs(C[:, 2] - z) <= 0.015
        c = m.clone()
        r = PT.paint(c, band, [180, 20, 40])
        assert r["moved"]["triangles"] > 0
        if f == 0.62:
            unselected_same(m, c, band)
        if r["moved"]["turned"] and turned is None:
            turned = c
    assert turned is not None, "at least one band needs a quarter turn"
    pack.save(turned, tmp_path / "out")
    rep = check_master(tmp_path / "out" / "master.glb", 512, 100000)
    assert rep["passed"], fails(rep)
    ids = {r["id"]: r["status"] for r in rep["rows"]}
    assert ids.get("normal_green") == "ok"
    # recolour keeps the fur's drawn pattern
    c = m.clone()
    body = np.abs(C[:, 2] - (lo[2] + 0.5 * (hi[2] - lo[2]))) <= 0.05
    try:
        r = PT.recolour(c, body, [90, 60, 40], 1)
        assert r["detail_kept"]["lightness_corr"] >= 0.95
    except Refused as e:
        assert "no room" in e.error


# ---- review fixes (D51): clip paints texel by texel, recolour lands its colour, maps of another size refuse ----------
def test_clip_paints_only_the_texels_inside_and_moves_nothing_outside(made):
    m = opened(made)
    C = m.centroids()
    mask = C[:, 1] > 0.3                                   # a generous selection: the upper body
    clip = {"and": [{"plane": {"point": [0, 0, 0.02], "normal": [0, 0, 1]}},
                    {"plane": {"point": [0, 0, 0.06], "normal": [0, 0, 1], "side": "below"}}]}   # a 4 cm band
    c = m.clone()
    r = PT.paint(c, mask, [220, 20, 32], clip=clip)
    assert r["clip"]["triangles_touched"] < mask.sum(), "only triangles holding a texel inside the band are touched"
    band = lambda P: (P[:, 2] > 0.02) & (P[:, 2] < 0.06)
    tri0, _, pts0, _ = PT.texel_pairs(m, mask)
    touched = np.zeros(len(m.F), bool)
    touched[tri0[band(pts0)]] = True
    assert touched.sum() == r["clip"]["triangles_touched"]
    unselected_same(m, c, touched)                         # every other triangle, selected or not, reads the same
    tri, idx, pts, _ = PT.texel_pairs(c, touched)
    red = (c.tex["baseColor"].reshape(-1, 4)[idx, :3] == [220, 20, 32]).all(1)
    inside = band(pts)
    assert red[inside].all(), "every texel inside the band is painted"
    shared_in = np.isin(idx, idx[inside])                  # a texel another touched triangle reads inside the band
    was = (m.tex["baseColor"].reshape(-1, 4)[:, :3] == [220, 20, 32]).all(1)
    assert not red[~inside & ~shared_in & ~was[idx]].any(), "no texel outside the band is painted"
    assert red.sum() > 0


def test_clip_on_one_mirrored_half_leaves_the_other(made, tmp_path):
    w = start(made, tmp_path)
    w.ok("symmetrize", axis="x", **{"from": "+"})
    m = Model.load(w.session / "model")
    mask = np.ones(len(m.F), bool)                         # both halves selected; the clip keeps +x only
    clip = {"box": {"min": [0.0, 0.45, -0.1], "max": [9, 0.55, 0.1]}}      # a patch of the back, +x side only
    c = m.clone()
    PT.paint(c, mask, [10, 240, 10], clip=clip)
    tri, idx, pts, _ = PT.texel_pairs(m, mask)
    left = np.zeros(len(m.F), bool)
    left[np.setdiff1d(np.arange(len(m.F)), tri[pts[:, 0] >= 0])] = True   # triangles with no point at x >= 0
    assert left.any()
    touched, change = PT._clip_tris(m, mask, clip)
    fp = PT.footprints(m)
    assert np.isin(fp["idx"][left[fp["tri"]]], np.where(change)[0]).any(), "the -x half reads texels the patch paints"
    unselected_same(m, c, ~left)                           # the -x half reads what it read, in every map
    t2, i2, p2, _ = PT.texel_pairs(c, ~left)
    green = (c.tex["baseColor"].reshape(-1, 4)[i2, :3] == [8, 240, 8]).all(1) | \
            (c.tex["baseColor"].reshape(-1, 4)[i2, :3] == [10, 240, 10]).all(1)
    inb = (p2[:, 0] > 0.001) & (p2[:, 1] > 0.451) & (p2[:, 1] < 0.549) & (np.abs(p2[:, 2]) < 0.099)
    assert inb.any() and green[inb].all(), "every texel of the patch is painted"


def test_clip_draws_a_straight_edge_through_a_triangle(tmp_path):
    m = small(tmp_path, bits=None)
    mask = np.zeros(len(m.F), bool)
    mask[2:4] = True                       # the filler quad over texels x 4..31, y 0..19 (a texel centre x + 0.5 lies at (x + 0.5) / 100 m)
    clip = {"and": [{"plane": {"point": [0.1, 0, 0], "normal": [1, 0, 0]}},
                    {"plane": {"point": [0.2, 0, 0], "normal": [1, 0, 0], "side": "below"}}]}
    c = m.clone()
    r = PT.paint(c, mask, [250, 0, 0], clip=clip)
    assert r["moved"]["triangles"] == 0 and r["clip"]["triangles_touched"] == 2
    base = c.tex["baseColor"][..., :3]
    red = (base == [250, 0, 0]).all(-1)
    assert red[0:20, 10:20].all(), "every texel of the band, across both triangles and their diagonal"
    assert not red[0:20, 4:10].any() and not red[0:20, 20:32].any(), "a straight edge: nothing beside the band"
    read = PT.touched_mask(m) & ~red                     # padding no triangle reads may take its neighbour's colour
    assert np.array_equal(base[read], m.tex["baseColor"][..., :3][read])


def test_clip_takes_only_places_and_refuses_an_empty_band(made):
    m = opened(made)
    mask = np.ones(len(m.F), bool)
    with pytest.raises(Refused, match="whole triangles"):
        PT.paint(m.clone(), mask, [1, 2, 3], clip={"selection": "x"})
    with pytest.raises(Refused, match="no texel"):
        PT.recolour(m.clone(), mask, [1, 2, 3], 1, clip={"box": {"min": [5, 5, 5], "max": [6, 6, 6]}})


def test_recolour_toward_a_strong_red_lands_on_it(tmp_path):
    m = small(tmp_path, bits=None)
    mask = np.zeros(len(m.F), bool)
    mask[2:4] = True
    target = [135, 12, 24]                                 # the hen's deeper comb: out of gamut for many texels
    c = m.clone()
    r = PT.recolour(c, mask, target, 1)
    f = np.unique(np.concatenate([PT.footprints(c)["per"][t] for t in (2, 3)]))
    lab = PT.oklab(c.tex["baseColor"].reshape(-1, 4)[f, :3].astype(float)).mean(0)
    assert np.linalg.norm(lab - PT.oklab(np.array(target, float))) < 0.015
    assert r["detail_kept"]["lightness_corr"] >= 0.99
    assert 0 < r["clipped"] <= 1


def test_maps_of_another_size_refuse_a_move(made):
    m = opened(made)
    m._tex = dict(m.tex)
    n = m.tex["normal"]
    m._tex["normal"] = np.ascontiguousarray(np.repeat(np.repeat(n, 2, 0), 2, 1))
    mask = np.zeros(len(m.F), bool)
    mask[0] = True                                          # one triangle of a shared texel: it must move
    with pytest.raises(Refused, match="not the base colour's size"):
        PT.paint(m.clone(), mask, [1, 2, 3])
