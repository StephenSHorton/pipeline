"""Wear (weather.py, D66): rust, chips, grime and dust go where the shape says, in patches, on the selection alone, into
colour and roughness, the same for the same seed. On a small box with a groove built here and the made-up textured
animal; no asset from anyone, no model, no window."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import paths  # noqa: E402,F401
import paint as PT  # noqa: E402
import textured as TX  # noqa: E402
import weather as WT  # noqa: E402
from model import Model, Refused  # noqa: E402
from tangents import tangents  # noqa: E402
from test_paint import unselected_same  # noqa: E402
from test_worker import start  # noqa: E402

N = 30          # texels along a face
S = 128         # the atlas
IRON, WOOD = (60, 60, 64), (160, 140, 108)


def slab(tmp: Path, normal_map: bool = True) -> Model:
    """Three square faces of N texels meeting as the inside of a corner (a floor, a wall) and an outside edge (the wall's
    top, folded back): floor y=0, wall z=0 facing +z, ledge y=1 facing +y. The floor meets the wall in a hollow, the wall
    meets the ledge in an edge. Each face its own island; the floor's far half is iron, all else wood."""
    P, F, UV = [], [], []

    def face(corners, x0, y0):
        k = len(P)
        P.extend(corners)
        UV.extend([[x0, y0], [x0 + N, y0], [x0 + N, y0 + N], [x0, y0 + N]])
        F.extend([[k, k + 1, k + 2], [k, k + 2, k + 3]])

    face([[0, 0, 0], [0, 0, 1], [1, 0, 1], [1, 0, 0]], 2, 2)           # floor, up
    face([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], 40, 2)          # wall, +z
    face([[0, 1, 0], [1, 1, 0], [1, 1, -1], [0, 1, -1]], 78, 2)        # ledge, up
    m = Model()
    m.P, m.F = np.array(P, float), np.array(F, np.int64)
    uv = np.array(UV, float) / S
    Q = m.P[m.F]
    n = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    nrm = np.repeat(n[::2], 4, 0)
    m.A = {"NORMAL": nrm, "TEXCOORD_0": uv, "TANGENT": tangents(m.P, m.F, nrm, uv)}
    m.src = np.arange(len(P))
    full = lambda *c: np.broadcast_to(np.array(c, np.uint8), (S, S, 4)).copy()
    m._tex = {"baseColor": full(*WOOD, 255), "occlusion": full(255, 255, 255, 255), "metallicRoughness": full(255, 120, 0, 255)}
    if normal_map:
        m._tex["normal"] = full(128, 128, 255, 255)
    m._tex["baseColor"][2:2 + N, 2 + N // 2:2 + N, :3] = IRON          # z > 0.5 of the floor
    aj = tmp / "asset.json"
    aj.write_text(json.dumps({"bake": {"sculta_bake": {"color_bits": 6}}}))
    m.meta = {"asset_json": str(aj), "frame": {"min": m.P.min(0).tolist(), "max": m.P.max(0).tolist()}}
    return m


def worn(before: Model, after: Model):
    """(points, worn) of the texels whose colour changed, every texel at its place in space."""
    k = WT.Skin(before)
    a, b = (x.tex["baseColor"].reshape(-1, 4)[k.idx, :3].astype(int) for x in (before, after))
    return k.P, k.n, (a != b).any(1)


def go(m, kind, amount=0.3, mask=None, **kw):
    c = m.clone()
    return c, WT.weather(c, np.ones(len(m.F), bool) if mask is None else mask, kind, amount, **kw)


def test_each_kind_goes_where_the_shape_says(tmp_path):
    m = slab(tmp_path)
    P, n, w = worn(m, go(m, "grime")[0])
    hollow = np.hypot(P[:, 1], P[:, 2])         # from the line where the floor meets the wall
    assert w.sum() > 60 and hollow[w].max() < 0.45, "grime keeps to the hollow"
    P, n, w = worn(m, go(m, "chips", 0.6)[0])
    edge = np.hypot(P[:, 1] - 1, P[:, 2])       # from the line where the wall meets the ledge
    assert w.sum() > 5 and edge[w].max() < 0.12, "chips keep to the edge that stands out"
    P, n, w = worn(m, go(m, "dust", 0.6)[0])
    assert w.sum() > 200 and (n[w, 1] > 0.9).all(), "dust lies on what faces up"


@pytest.mark.parametrize("along", ["x", "y"])
def test_edges_and_grooves_drawn_only_in_the_normal_map_count(tmp_path, along):
    """The wall is flat; its normal map draws a groove, or a ridge, across its middle. Texture right is +x and texture
    down is +y there, so a normal leaning to +x is red above 128, one leaning to +y is green below 128."""
    wall = np.zeros(6, bool)
    wall[2:4] = True
    for kind, lean in (("grime", 1), ("chips", -1)):        # a groove's sides lean towards its middle, a ridge's away
        m = slab(tmp_path)
        px, mid = m._tex["normal"], N // 2
        for at, side in ((mid - 2, 1), (mid - 1, 1), (mid, -1), (mid + 1, -1)):
            if along == "x":
                px[2:2 + N, 40 + at, :3] = [128 + 90 * side * lean, 128, 218]
            else:
                px[2 + at, 40:40 + N, :3] = [128, 128 - 90 * side * lean, 218]
        P, n, w = worn(m, go(m, kind, 1.0, wall)[0])
        w &= (P[:, 1] > 0.35) & (P[:, 1] < 0.85)            # clear of the wall's own corner and edge
        far = np.abs(P[:, 0 if along == "x" else 1] - 0.5)
        assert w.sum() > 10 and far[w].max() < (0.06 if kind == "chips" else 0.3), kind


def test_grime_finds_the_occlusion_map_and_the_gaps_the_paint_draws(tmp_path):
    ledge = np.array([False, False, False, False, True, True])
    m = slab(tmp_path)
    with pytest.raises(Refused, match="no groove"):
        go(m, "grime", 0.5, ledge)
    for name, dark in (("occlusion", [10, 10, 10]), ("baseColor", [70, 60, 44])):
        m = slab(tmp_path)
        m._tex[name][2:2 + N, 78 + 14:78 + 16, :3] = dark           # a line across the ledge at x 0.47 to 0.53
        P, n, w = worn(m, go(m, "grime", 0.9, ledge)[0])
        assert w.sum() > 20 and np.abs(P[w, 0] - 0.5).max() < 0.32, name


def test_padding_takes_the_wear_of_the_texel_beside_it(tmp_path):
    m = slab(tmp_path)
    c, r = go(m, "rust", 0.95)
    pad = np.setdiff1d(PT.own(m, np.ones(len(m.F), bool))["targets"], WT.Skin(m).idx)     # the ring round each island
    d, mr = (c.tex["baseColor"] != m.tex["baseColor"]).any(2).ravel(), c.tex["metallicRoughness"].reshape(-1, 4)[:, 1]
    assert len(pad) and d[pad].mean() > 0.7 and (mr[pad[d[pad]]] == round(0.95 * 255)).all()


def test_wear_makes_patches_not_specks(tmp_path):
    from scipy import ndimage
    m = slab(tmp_path)
    c, _ = go(m, "rust", 0.4)
    d = (c.tex["baseColor"] != m.tex["baseColor"]).any(2)[2:2 + N, :]
    lab, k = ndimage.label(d, np.ones((3, 3)))
    size = np.bincount(lab.ravel())[1:]
    assert size[size >= 6].sum() > 0.95 * size.sum(), size


def test_a_pattern_runs_on_over_a_texture_seam(tmp_path):
    """The two faces beside the hollow are far apart in the texture. At their shared line the worn texels match."""
    m = slab(tmp_path)
    P, n, w = worn(m, go(m, "rust", 0.12)[0])
    floor = (n[:, 1] > 0.9) & (P[:, 1] < 0.1) & (P[:, 2] < 1.01 / N)
    wall = (n[:, 2] > 0.9) & (P[:, 1] < 1.01 / N)
    a, b = w[floor][np.argsort(P[floor, 0])], w[wall][np.argsort(P[wall, 0])]
    assert len(a) == len(b) == N and 3 < a.sum() < N, "part of the line is worn"
    assert (a == b).mean() > 0.85


def test_more_amount_wears_more_and_the_seed_moves_it(tmp_path):
    m = slab(tmp_path)
    got = [go(m, "rust", a)[1]["texels_worn"] for a in (0.2, 0.5, 0.9)]
    assert got[0] < got[1] < got[2]
    a, b, other = go(m, "rust", 0.4)[0], go(m, "rust", 0.4)[0], go(m, "rust", 0.4, seed=5)[0]
    assert np.array_equal(a.tex["baseColor"], b.tex["baseColor"])
    assert not np.array_equal(a.tex["baseColor"], other.tex["baseColor"])


def test_on_keeps_rust_to_the_iron(tmp_path):
    m = slab(tmp_path)
    c, r = go(m, "rust", 0.9, on={"colour": list(IRON), "within": 60})
    P, n, w = worn(m, c)
    assert w.sum() > 100 and (P[w, 1] < 0.01).all() and P[w, 2].min() > 0.45
    with pytest.raises(Refused, match="near that colour"):
        go(m, "rust", 0.9, on={"colour": [0, 255, 0], "within": 60})


def test_dust_leaves_dark_iron_darker_than_the_pale_wood_beside_it(tmp_path):
    """Dust near the wood's own colour made the cart's hoops look broken: the floor's halves must stay well apart."""
    m = slab(tmp_path)
    c, _ = go(m, "dust", 1.0)
    k = WT.Skin(m)
    old, new = (PT.oklab(x.tex["baseColor"].reshape(-1, 4)[k.idx, :3])[:, 0] for x in (m, c))
    floor = (k.n[:, 1] > 0.9) & (k.P[:, 1] < 0.1)
    iron, wood = floor & (old < 0.5), floor & (old > 0.5)
    assert (new[iron] - old[iron]).max() > 0.05, "the iron takes dust"
    assert np.percentile(new[iron], 95) < new[wood].min() - 0.1


def test_colour_and_roughness_come_from_one_mask_and_metal_is_left(tmp_path):
    m = slab(tmp_path)
    c, r = go(m, "rust", 0.5)
    k = WT.Skin(m).idx
    d = (c.tex["baseColor"] != m.tex["baseColor"]).any(2).ravel()[k]
    mr = c.tex["metallicRoughness"].reshape(-1, 4)[k]
    assert np.array_equal(mr[:, 1] == round(0.95 * 255), d) and (mr[~d, 1] == 120).all()
    assert (mr[:, 2] == 0).all() and r["roughness"] == 0.95
    for name in ("normal", "occlusion"):
        assert np.array_equal(c.tex[name], m.tex[name])
    assert (c.tex["baseColor"][..., :3] % 4 == 0).all(), "the texture's own colour steps"


def test_only_the_selection_wears(tmp_path):
    m = opened = Model.from_master((d := TX.master(tmp_path)) / "master.glb", d / "asset.json", "animal", "animal", 0.75, 1107)
    mask = np.zeros(len(m.F), bool)
    mask[:len(m.F) // 3 + 1] = True             # ends inside a quad: a triangle shares its pair's texel
    c, r = go(m, "rust", 0.8, mask)
    unselected_same(opened, c, mask)
    assert r["moved"]["triangles"] >= 1 and r["texels_worn"] > 0


def test_clip_and_refusals(tmp_path):
    m = slab(tmp_path)
    c, r = go(m, "rust", 0.9, clip={"box": {"min": [-1, -1, -2], "max": [0.5, 2, 2]}})
    P, n, w = worn(m, c)
    assert w.any() and P[w, 0].max() <= 0.5 and "clip" in r
    wall = np.array([False, False, True, True, False, False])
    for kw, say in (({"kind": "moss", "amount": 0.5}, "not one of rust"), ({"kind": "rust", "amount": 0}, "nothing to do"),
                    ({"kind": "dust", "amount": 0.5, "mask": wall}, "faces up")):
        before = m.clone()
        with pytest.raises(Refused, match=say):
            go(m, **kw)
        assert np.array_equal(before.tex["baseColor"], m.tex["baseColor"])


def test_no_normal_map_and_maps_of_another_size_still_work(tmp_path):
    m = slab(tmp_path, normal_map=False)
    m._tex["metallicRoughness"] = m._tex["metallicRoughness"][::2, ::2].copy()
    c, r = go(m, "grime", 0.5)
    assert r["texels_worn"] > 0 and r["roughness"] is None
    assert np.array_equal(c.tex["metallicRoughness"], m.tex["metallicRoughness"])


def test_the_worker_keeps_it_and_saves_it(tmp_path):
    w = start(TX.master(tmp_path / "made"), tmp_path)
    w.ok("select", name="all", where={"box": {"min": [-9, -9, -9], "max": [9, 9, 9]}})
    r = w.ok("weather", select="all", kind="dust", amount=0.5, seed=2)
    assert "dust on all" in r["summary"]["changed"] and Path(r["pictures"][0]["path"]).is_file()
    assert sorted(Model.load(w.session / "model").maps_changed) == ["baseColor", "metallicRoughness"]
    out = tmp_path / "v2"
    out.mkdir()
    w.ok("save", dir=str(out))
    back = Model.from_master(out / "master.glb", out / "asset.json", "animal", "animal", 0.75, 1107)
    assert (back.tex["metallicRoughness"][..., 1] == 255).any()
    ans = w.ask("weather", select="all", kind="rust", amount=0.5, on={"colour": [0, 255, 0], "within": 10})
    assert not ans["ok"] and "near that colour" in ans["error"]


def test_wear_lies_over_metal_and_a_chip_leaves_it(tmp_path):
    """D65 and D66 together: rust, grime and dust take the metal away exactly where they lie; a chip does not."""
    m = slab(tmp_path)
    m._tex["metallicRoughness"][..., 2] = 255
    k = WT.Skin(m)
    for kind in WT.KINDS:
        after, _ = go(m, kind)
        _, _, on = worn(m, after)
        blue = after.tex["metallicRoughness"].reshape(-1, 4)[k.idx, 2]
        assert on.any() and not on.all()
        assert (blue[~on] == 255).all(), kind
        assert (blue[on] == (255 if kind == "chips" else 0)).all(), kind


def test_rust_on_metal_stays_on_what_is_metal(tmp_path):
    """on {metal: true}: metal of the wood's own colour rusts, the wood beside it does not."""
    m = slab(tmp_path)
    m.g = SimpleNamespace(J={})     # no material said: the factors are 1, as in a file
    with pytest.raises(Refused, match="is metal"):
        go(m, "rust", 0.9, on={"metal": True})
    m.tex["baseColor"][2:2 + N, 2 + N // 2:2 + N, :3] = WOOD
    m._tex["metallicRoughness"][2:2 + N, 2 + N // 2:2 + N, 2] = 255
    c, _ = go(m, "rust", 0.9, on={"metal": True})
    P, _, w = worn(m, c)
    assert w.sum() > 100 and (P[w, 1] < 0.01).all() and P[w, 2].min() > 0.45
    with pytest.raises(Refused, match="on takes"):
        go(m, "rust", 0.9, on={"metal": False})
