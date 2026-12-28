"""The s&box files of a rigged master (docs/decisions.md D67): one FBX with its skeleton and every clip. On a made-up box
with two joints and two clips; the FBX is read back by code that shares nothing with its writer (../../fbx_read.py)."""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[1]), str(HERE.parents[1] / "master"), str(HERE.parents[1] / "master" / "tests")]
import check_sbox  # noqa: E402
import engines  # noqa: E402
import export_sbox  # noqa: E402
import fbx  # noqa: E402
import fbx_read  # noqa: E402
import make_rig  # noqa: E402
import rig  # noqa: E402
from glb import GLB  # noqa: E402

FILE = "models/pipeline/thing/thing.fbx"


def folder(tmp: Path, g: GLB | None = None, front="+z", **more) -> Path:
    d = tmp / "thing"
    d.mkdir(parents=True)
    data = (g or make_rig.rigged_master(make_rig.box_master())).to_bytes()
    (d / "master.glb").write_bytes(data)
    (d / "asset.json").write_text(json.dumps({
        "format": "pipeline-asset", "stem": "thing", "master": {"file": "master.glb", "sha256": hashlib.sha256(data).hexdigest()},
        "axes": {"up": "+y", "front": front}, "size_m": {"x": 0.5, "y": 0.8, "z": 1.0}, "static": False,
        "rig": {"skins": 1, "joints": 2, "clips": ["Wag", "Hop"]}, **more}))
    return d


def export(d: Path, *more: str) -> int:
    return export_sbox.main([str(d), *more])


def failing(d: Path, rerun=False) -> set[str]:
    return {n for n, ok, _ in check_sbox.check(d, d / "sbox", rerun).rows if not ok}


def clip(g: GLB, name: str) -> tuple[dict, dict]:
    J = json.loads(json.dumps(g.J))
    return J, next(a for a in J["animations"] if a["name"] == name)


@pytest.mark.parametrize("front", ["+z", "-z", "+x"])
@pytest.mark.parametrize("height", [None, 2.4])
def test_a_rigged_master_gets_one_fbx_that_moves_as_it_does(tmp_path, front, height):
    d = folder(tmp_path, front=front)
    assert export(d, *(["--height", str(height)] if height else [])) == 0
    r = check_sbox.check(d, d / "sbox", rerun=True)
    assert r.ok, [x for x in r.rows if not x[1]]
    ran = {n for n, _, _ in r.rows}
    assert {"clip_Wag", "clip_Hop", "bind_pose", "weights", "vmdl_scale", "vmdl_clips", "not_tried", "rerun_identical"} <= ran
    man = json.loads((d / "sbox/manifest.json").read_text())
    assert man["mesh"]["file"] == FILE and man["tried_in_sbox"] is False and man["verify_in_engine"][0].startswith("NOT TRIED IN S&BOX")
    assert not list((d / "sbox").rglob("*.obj")) and not list((d / "sbox").rglob("*.mtl"))
    # the clips are in the order of their names, whatever the master's order, and only Wag loops
    assert [(c["name"], c["take"], c["loop"]) for c in man["mesh"]["clips"]] == [("Hop", 0, False), ("Wag", 1, True)]
    assert engines.stands("sbox", d / "sbox", height or 0.8)
    x = fbx_read.read(d / "sbox" / FILE)
    assert np.ptp(x.points[:, 1]) == pytest.approx((height or 0.8) * 100, rel=1e-6), "centimetres"


def test_the_clips_do_move_it(tmp_path):
    """Or the checker's comparison would prove nothing."""
    d = folder(tmp_path)
    export(d)
    x = fbx_read.read(d / "sbox" / FILE)
    for t in x.takes:
        assert np.abs(x.skinned(t, 0.5) - x.points).max() > 1.0, t["name"]  # a centimetre
    assert np.abs(x.skinned() - x.points).max() < 1e-4, "at rest the skin is the mesh"


def test_a_skeleton_standing_otherwise_than_its_bind_pose(tmp_path):
    """The rest pose of the file's bones is the bind pose, as the skin needs, and the clips still play as the master's."""
    g = make_rig.rigged_master(make_rig.box_master())
    J = json.loads(json.dumps(g.J))
    a = math.radians(35)
    next(n for n in J["nodes"] if n.get("name") == "upper")["rotation"] = [math.sin(a / 2), 0, 0, math.cos(a / 2)]
    d = folder(tmp_path, GLB.from_json(J, g.bin))
    assert export(d) == 0 and failing(d) == set()
    assert json.loads((d / "sbox/manifest.json").read_text())["mesh"]["bind_pose_is_rest_pose"] is False


def sizes_said(d: Path) -> set[str]:
    return set(re.findall(r"enable_scale = (\w+)", (d / "sbox" / FILE.replace(".fbx", ".vmdl")).read_text()))


def test_a_bone_shown_at_another_size_than_it_was_bound_at(tmp_path):
    """s&box is told to play sizes whenever a clip shows one: also one that holds still, and one no clip keys."""
    g = make_rig.rigged_master(make_rig.box_master())
    J, blob = json.loads(json.dumps(g.J)), bytearray(g.bin)
    sizes = next(a for a in J["animations"] if a["name"] == "Hop")["samplers"][1]["output"]
    at = J["bufferViews"][J["accessors"][sizes]["bufferView"]]["byteOffset"]
    blob[at:at + 36] = np.tile([1.2, 1, 0.8], 3).astype("<f4").tobytes()
    held = folder(tmp_path / "held", GLB.from_json(J, bytes(blob)))
    J = json.loads(json.dumps(g.J))
    J["animations"] = [a for a in J["animations"] if a["name"] == "Wag"]  # keys no size
    next(n for n in J["nodes"] if n.get("name") == "upper")["scale"] = [1.3, 1.3, 1.3]
    stands = folder(tmp_path / "stands", GLB.from_json(J, g.bin))
    J = json.loads(json.dumps(J))
    next(n for n in J["nodes"] if n.get("name") == "upper").pop("scale")
    none = folder(tmp_path / "none", GLB.from_json(J, g.bin))
    for d, said in ((held, "true"), (stands, "true"), (none, "false")):
        assert export(d) == 0 and failing(d) == set() and sizes_said(d) == {said}


def test_a_clip_of_one_pose_and_a_clip_and_bone_without_names(tmp_path):
    g = make_rig.rigged_master(make_rig.box_master())
    J, wag = clip(g, "Wag")
    for s in wag["samplers"]:
        for k in ("input", "output"):
            J["accessors"].append({**J["accessors"][s[k]], "count": 1})
            s[k] = len(J["accessors"]) - 1
    next(a for a in J["animations"] if a["name"] == "Hop").pop("name")
    next(n for n in J["nodes"] if n.get("name") == "upper").pop("name")
    d = folder(tmp_path, GLB.from_json(J, g.bin))
    assert export(d) == 0 and failing(d) == set()
    clips = json.loads((d / "sbox/manifest.json").read_text())["mesh"]["clips"]
    assert [(c["name"], c["frames"]) for c in clips] == [("clip_1", 24), ("Wag", 1)]


def test_inside_parts_are_left_out_and_it_says_so(tmp_path):
    d = folder(tmp_path, inside={"file": "with_inside.glb"})
    assert export(d) == 0 and failing(d) == set()
    man = json.loads((d / "sbox/manifest.json").read_text())
    assert man["inside"]["written"] is False and "skin only" in man["inside"]["why"]


def test_a_rig_without_a_skin_is_refused(tmp_path):
    d = folder(tmp_path, make_rig.box_master())
    assert export(d) == 1 and not (d / "sbox").exists()


# the writer -------------------------------------------------------------------------------------------------------------
def test_the_frame_rate_every_key_lies_on():
    c = lambda *t: rig.Clip("a", [rig.Channel(0, "translation", "LINEAR", np.array(t, float), np.zeros((len(t), 3)))])  # noqa: E731
    assert fbx.fps_for([c(0, 0.5, 1)]) == 24
    assert fbx.fps_for([c(*np.arange(31) / 30)]) == 30
    assert fbx.fps_for([c(*np.arange(31) / 30), c(*np.arange(37) / 60)]) == 60
    assert fbx.fps_for([c(0, 0.1234, 1)]) == 60, "none fits: the finest usual one"


def test_turns_do_not_jump():
    """Round and round past the pole: each frame's angles are near the last one's, and are the same turn."""
    prev = np.zeros(3)
    for k in range(400):
        R = fbx._rot([0, 0, math.sin(k * .05), math.cos(k * .05)]) @ fbx._rot([0, math.sin(k * .03), 0, math.cos(k * .03)])
        now = fbx._angles(R, prev)
        assert np.abs(fbx_read.euler(now) - R).max() < 1e-6
        assert k == 0 or np.abs(now - prev).max() < 60, (k, prev, now)
        prev = now


def test_two_clips_of_one_name_and_two_bones_of_one_name_are_refused(tmp_path):
    g = make_rig.rigged_master(make_rig.box_master())
    J, wag = clip(g, "Wag")
    wag["name"] = "hop"
    assert export(folder(tmp_path / "a", GLB.from_json(J, g.bin))) == 1
    J = json.loads(json.dumps(g.J))
    next(n for n in J["nodes"] if n.get("name") == "upper")["name"] = "root"
    assert export(folder(tmp_path / "b", GLB.from_json(J, g.bin))) == 1


# the checker catches broken output ---------------------------------------------------------------------------------------
def broken(tmp_path, change) -> set[str]:
    d = folder(tmp_path)
    export(d)
    change(d / "sbox")
    man = json.loads((d / "sbox/manifest.json").read_text())  # hashed again, so only the content checks can catch it
    for p in man["files"]:
        b = (d / "sbox" / p).read_bytes()
        man["files"][p] = {"bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()}
    (d / "sbox/manifest.json").write_text(json.dumps(man))
    return failing(d)


def in_vmdl(a: str, b: str):
    def change(out: Path):
        f = out / FILE.replace(".fbx", ".vmdl")
        t = f.read_text()
        assert re.search(a, t)
        f.write_text(re.sub(a, b, t))
    return change


def array(record: str, at: int, value):
    """Set one number in the first array of a record of the FBX."""
    def change(out: Path):
        f = out / FILE
        b = bytearray(f.read_bytes())
        i = b.index(bytes([len(record)]) + record.encode()) + 1 + len(record)
        kind = {b"d": "<f8", b"f": "<f4", b"i": "<i4"}[bytes(b[i:i + 1])]
        w = np.dtype(kind).itemsize
        b[i + 13 + at * w:i + 13 + (at + 1) * w] = np.array(value, kind).tobytes()
        f.write_bytes(bytes(b))
    return change


@pytest.mark.parametrize("change, row", [
    (in_vmdl(r"take = 1", "take = 0"), "vmdl_clips"),
    (in_vmdl(r"looping = true", "looping = false"), "vmdl_clips"),
    (in_vmdl(r"enable_scale = true", "enable_scale = false"), "vmdl_enable_scale"),
    (in_vmdl(r"\bscale = 0\.3937\d+", "scale = 1.0"), "vmdl_scale"),
    (in_vmdl(r"import_scale = 1\.0", "import_scale = 0.3937"), "vmdl"),
    (array("Vertices", 1, 99.0), "fbx_positions"),
    (array("Normals", 1, 0.5), "fbx_normals"),
    (array("UV", 1, 0.5), "fbx_uvs"),
    (array("Weights", 0, 0.5), "weights"),
    (array("TransformLink", 13, 3.0), "bind_pose"),
    (array("KeyValueFloat", 0, 40.0), "clip_Hop"),
])
def test_the_checker_catches(tmp_path, change, row):
    assert row in broken(tmp_path, change)
