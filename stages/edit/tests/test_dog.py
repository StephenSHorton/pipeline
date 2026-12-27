"""The bark replay (tests/replay.py) on a scratch copy of the farm dog's Version 2, through the worker as the core
drives it: the mouth is cut open in place with an inside, the dog is rigged and skinned, a Bark clip is keyed, and the
saved master passes check_master (no_dense, no_extra_bytes, rig) and check_motion with all four maps kept byte for
byte. The dog is not in git (its source is a generated model): it is read from PIPELINE_ASSETS (default: a
pipeline-assets folder beside the repo), copied, never changed; without it this test skips."""
from __future__ import annotations

import hashlib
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
import replay as RP  # noqa: E402
from driver import Worker, check_master  # noqa: E402
from glb import GLB, material_maps  # noqa: E402

ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or Path(__file__).resolve().parents[3].parent / "pipeline-assets")
DOG = ASSETS / "app" / "farm-gen" / "dog" / "takes" / "2" / "export" / "dog"
if not (DOG / "master.glb").is_file():
    pytest.skip(f"the farm dog is not under {ASSETS} (set PIPELINE_ASSETS)", allow_module_level=True)


def maps(path: Path) -> dict:
    g = GLB.load(path)
    out = {}
    for name, info in material_maps(g.J["materials"][0]).items():
        img = g.J["images"][g.J["textures"][info["index"]]["source"]]
        out[name] = hashlib.sha256(g.view_bytes(img["bufferView"])).hexdigest()
    return out


def test_the_dog_opens_its_mouth_and_barks(tmp_path):
    src = tmp_path / "v2"
    src.mkdir()
    for f in ("master.glb", "asset.json"):
        shutil.copyfile(DOG / f, src / f)
    w = Worker(tmp_path / "dog" / "edits" / "bark", muscle=True)
    ans = RP.run_worker(w, {"master": str(src / "master.glb"), "asset_json": str(src / "asset.json"), "stem": "dog",
                            "kind": "animal", "height_m": 0.7, "budget": 1107})
    by = {k.split("-", 1)[1] if "-" in k else k: v for k, v in ans.items()}
    cut = by["cut"]
    assert cut["open_edges"] == 0 and cut["cap_triangles"] > 0 and cut["cap_paint"]["rgb"][0] < 40
    assert cut["pieces"] == 1, "cut only along the lip line: the jaw stays joined at its hinge"
    assert by["rig_auto"]["plan"] == "digitigrade"
    assert by["skin_auto"]["leg_tops"]["used"] == "muscle", by["skin_auto"]["leg_tops"]
    assert by["skin_auto"]["corners_weighted"] == by["skin_auto"]["corners"]
    rows = by["check_motion"]["rows"]
    assert not [r for r in rows if r["status"] == "fail"], rows
    # lips together at rest, apart at the first bark (as the animate work's test measured its own cut)
    import model as MD
    m = MD.Model.load(w.session / "model")
    jaw = np.isin(np.arange(len(m.P)), np.unique(m.F[m.sel["lower_jaw"]["tris"]]))
    front = (m.P[:, 2] > 0.455) & (m.P[:, 2] < 0.49) & (np.abs(m.P[:, 0]) < 0.03)
    lower = front & jaw
    upper = front & ~jaw & (m.P[:, 1] > m.P[lower, 1].max() - 0.002) & (m.P[:, 1] < 0.53)
    X = CL.posed(m, "Bark", [0.0, 0.42])
    gap = lambda X_: float(X_[upper, 1].min() - X_[lower, 1].max())
    assert gap(X[0]) < 0.005 and gap(X[1]) > 0.02, (gap(X[0]), gap(X[1]))
    out = tmp_path / "v3"
    saved = w.ok("save", dir=str(out))
    assert saved["rigged"] and saved["clips"] == ["Bark"]
    rep = check_master(out / "master.glb", 512, max(1107, saved["summary"]["triangles"]))
    assert rep["passed"], [r for r in rep["rows"] if r["status"] == "FAIL"]
    ids = {r["id"]: r["status"] for r in rep["rows"]}
    assert ids["no_dense"] == ids["no_extra_bytes"] == ids["rig"] == ids["tangents"] == "ok"
    assert maps(out / "master.glb") == maps(DOG / "master.glb"), "all four maps kept byte for byte"
    # the file plays as the session posed it (a glTF player reading only the file, as an engine would)
    import check as CK
    pl = CK.Player(out / "master.glb")
    anim = next(a for a in pl.g.J["animations"] if a["name"] == "Bark")
    times, ovs = pl.frames(anim)
    f = 12
    Xf = pl.skin(pl.world(ovs[f]))
    Xs = CL.posed(m, "Bark", [times[f]])[0][m.F.ravel()]
    assert np.abs(Xf - Xs).max() < 1e-4, np.abs(Xf - Xs).max()
    assert w.close() == 0


def test_a_jaw_cut_free_saves_as_two_pieces(tmp_path):
    """The cold run's way (jaw cut from "rest", so it comes away whole: two pieces): the save still passes
    check_master, with the pieces a warn, not a fail."""
    src = tmp_path / "v2"
    src.mkdir()
    for f in ("master.glb", "asset.json"):
        shutil.copyfile(DOG / f, src / f)
    w = Worker(tmp_path / "dog" / "edits" / "free", muscle=True)
    w.ok("open", master=str(src / "master.glb"), asset_json=str(src / "asset.json"), stem="dog", kind="animal",
         height_m=0.7, budget=1107)
    w.ok("select", name="lower_jaw", where=RP.JAW)
    cut = w.ok("cut", between=["lower_jaw", "rest"], cap={"paint": "darkest", "inside": True})
    assert cut["open_edges"] == 0 and cut["pieces"] == 2, cut
    w.ok("rig_auto")
    w.ok("bone_set", name="jaw", head=RP.HINGE, tail=RP.CHIN)
    w.ok("skin_auto")
    w.ok("weights", bone="jaw", select="lower_jaw", value=1)
    w.ok("weights", bone="jaw", select="lower_jaw_cap", value=1)
    w.ok("weights", bone="head", select="lower_jaw_cap_rest", value=1)
    w.ok("clip", name="Bark", seconds=1.0, loop=True)
    w.ok("keys", clip="Bark", bone="jaw", channel="rx", keys=[[0, 0], [0.3, 25, "back"], [0.7, 0, "out"], [1.0, 0]])
    rows = w.ok("check_motion", clip="Bark")["rows"]
    assert not [r for r in rows if r["status"] == "fail"], rows
    out = tmp_path / "v3"
    saved = w.ok("save", dir=str(out))
    rep = check_master(out / "master.glb", 512, max(1107, saved["summary"]["triangles"]))
    assert rep["passed"], [r for r in rep["rows"] if r["status"] == "FAIL"]
    pieces = [r for r in rep["rows"] if r["status"] == "warn" and "piece" in r["text"]]
    assert pieces, [(r["id"], r["status"], r["text"]) for r in rep["rows"]]
    assert maps(out / "master.glb") == maps(DOG / "master.glb")
    assert w.close() == 0
