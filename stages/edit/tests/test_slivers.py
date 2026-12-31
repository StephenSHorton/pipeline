"""Long thin triangles turned or split before a skin is made (slivers.py): where, how, and that neither the shape nor the
paint nor a selection is disturbed."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import muscle as MU  # noqa: E402
import rigging as RG  # noqa: E402
import shape as SH  # noqa: E402
import slivers as SL  # noqa: E402
import textured as TX  # noqa: E402
from model import Model  # noqa: E402


def pair(low: float, bent: float = 0.0) -> Model:
    """Two triangles over one edge 1 long: a sliver `low` high, and one 0.6 deep whose tip stands `bent` out of its plane.
    The paint lies on them as seen from the front."""
    V = np.array([[0, 0, 0], [1, 0, 0], [0.5, low, 0], [0.4, -0.6, bent]], float)
    m = Model()
    m.F = np.arange(6).reshape(2, 3)
    m.P = V[[0, 1, 2, 1, 0, 3]]
    m.A = {"TEXCOORD_0": 0.1 + 0.5 * (m.P[:, :2] + [0, 0.6]), "NORMAL": np.repeat(SH.face_normals(m.P[m.F]), 3, 0)}
    m.src = np.arange(6)
    m._tex = {"normal": np.zeros((8, 8, 4), np.uint8)}
    return m


def mend(m, most=100):
    return SL.mend(m, np.ones(len(m.F), bool), most)


def test_a_flat_sliver_is_turned_and_nothing_shows():
    m = pair(0.15)
    m.sel = {"both": {"tris": np.array([True, True]), "where": None}}
    before, area = m.topo()["V"], SH.area(m.P[m.F]).sum()
    assert SL.thinness(m.P[m.F]).max() > SL.THIN
    assert mend(m) == {"turned": 1, "split": 0}
    assert SL.thinness(m.P[m.F]).max() < 3 and len(m.F) == 2 and m.sel["both"]["tris"].all()
    assert np.allclose(np.sort(m.topo()["V"], 0), np.sort(before, 0)) and np.isclose(SH.area(m.P[m.F]).sum(), area)
    assert np.allclose(m.A["TEXCOORD_0"], 0.1 + 0.5 * (m.P[:, :2] + [0, 0.6])), "each place keeps its paint"
    assert (SH.face_normals(m.P[m.F])[:, 2] > 0.99).all()
    assert mend(m) == {"turned": 0, "split": 0}


def test_a_sliver_on_a_crease_is_split_and_the_shape_stays():
    """Turning it would cut the crease off."""
    m = pair(0.1, bent=0.5)
    m.sel = {"sliver": {"tris": np.array([True, False]), "where": None}}
    paint = lambda p: 0.1 + 0.5 * (p[:, :2] + [0, 0.6])
    area = SH.area(m.P[m.F])
    assert mend(m) == {"turned": 0, "split": 1}
    s = m.sel["sliver"]["tris"]
    now = SH.area(m.P[m.F])
    assert len(m.F) == 4 and np.isclose(now[s].sum(), area[0]) and np.isclose(now[~s].sum(), area[1])
    assert np.allclose(m.P[m.F[s]][..., 2], 0) and np.allclose(m.A["TEXCOORD_0"], paint(m.P))
    t = m.topo()
    assert len(t["V"]) == 5 and t["crowded_edges"] == 0 and t["open_edges"] == 4
    assert SL.thinness(m.P[m.F[s]]).max() < SL.GAIN * 10


def test_no_split_takes_the_model_past_its_most():
    """The muscle is made for so many triangles, and a model just under that would lose it (muscle.MOST)."""
    m = pair(0.1, bent=0.5)
    assert mend(m, 3) == {"turned": 0, "split": 0} and len(m.F) == 2
    assert mend(m, 4) == {"turned": 0, "split": 1} and len(m.F) == 4
    assert mend(pair(0.15), 2) == {"turned": 1, "split": 0}, "turning adds none"


def test_skin_auto_leaves_a_model_near_the_limit_under_it(tmp_path, monkeypatch):
    made = TX.master(tmp_path / "made")
    m = Model.from_master(made / "master.glb", made / "asset.json", "dog", "animal", 0.7, None)
    RG.rig_auto(m, {})
    n, seen = len(m.F), []
    monkeypatch.setattr(MU, "skin", lambda mesh, parts, sk, clips, base, muscle=True, moves=(): seen.append(len(mesh.T)) or MU.Skin(base, "base", "left out here"))
    monkeypatch.setattr(MU, "MOST", n + 5)
    for k, v in dict(THIN=1.0, WORST=1.5, GAIN=2.0, FLAT=-1.0).items():         # every triangle is one to split
        monkeypatch.setattr(SL, k, v)
    assert RG.skin_auto(m, {})["thin"] == {"turned": 0, "split": 2}
    assert len(m.F) == n + 4 and seen == [n + 4]


@pytest.mark.parametrize("change", ["seam", "opening", "apart", "usual"])
def test_what_is_left_alone(change):
    """A seam of the paint, an open edge, two triangles of different selections, and a triangle that is not thin."""
    m = pair(0.3 if change == "usual" else 0.15)
    if change == "seam":
        m.A["TEXCOORD_0"][3:] += 0.05
    elif change == "opening":
        m.P[3:] += [0, 0, 0.2]
        m.touched()
    elif change == "apart":
        m.sel = {"one": {"tris": np.array([True, False]), "where": None}}
    P, uv = m.P.copy(), m.A["TEXCOORD_0"].copy()
    assert mend(m) == {"turned": 0, "split": 0}
    assert (m.P == P).all() and (m.A["TEXCOORD_0"] == uv).all()


def test_skin_auto_mends_the_body_and_leaves_the_head(tmp_path, monkeypatch):
    """Two corners of the made-up animal pushed in their own plane, one on its flank and one on its head, each making a sliver."""
    monkeypatch.setattr(MU, "skin", lambda m, parts, sk, clips, base, muscle=True, moves=(): MU.Skin(base, "base", "left out here"))
    made = TX.master(tmp_path / "made")
    m = Model.from_master(made / "master.glb", made / "asset.json", "dog", "animal", 0.7, None)
    RG.rig_auto(m, {})
    c = m.centroids()
    out = SH.face_normals(m.P[m.F])[:, 0] > 0.9
    pushed = []
    for at in ([0.1, 0.375, -0.05], [0.075, 0.6, 0.4]):
        i = int(np.where(out, np.linalg.norm(c - at, axis=1), np.inf).argmin())
        Q = m.P[m.F[i]]
        k = int(np.linalg.norm(Q[[1, 2, 0]] - Q, axis=1).argmax())
        tip, mid = Q[(k + 2) % 3], (Q[k] + Q[(k + 1) % 3]) / 2
        m.P[np.linalg.norm(m.P - tip, axis=1) < 1e-6] = mid + 0.3 * (tip - mid)
        uv, f = m.A["TEXCOORD_0"], m.F[i]                      # its paint goes with it
        half = (uv[f[k]] + uv[f[(k + 1) % 3]]) / 2
        uv[f[(k + 2) % 3]] = half + 0.3 * (uv[f[(k + 2) % 3]] - half)
        pushed.append(i)
    m.touched()
    thin = SL.thinness(m.P[m.F])
    assert (thin[pushed] > SL.THIN).all() and (np.delete(thin, pushed) < SL.THIN).all()
    spots, n = len(m.topo()["V"]), len(m.F)
    ans = RG.skin_auto(m, {})
    assert ans["thin"] == {"turned": 1, "split": 0}
    now = SL.thinness(m.P[m.F])
    assert now[pushed[0]] < 3 and now[pushed[1]] == thin[pushed[1]]
    assert len(m.topo()["V"]) == spots and len(m.F) == n and m.topo()["open_edges"] == 0 and np.allclose(m.W.sum(1), 1)
