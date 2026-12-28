"""The real height (docs/decisions.md D31): the three exporters' sizes in their own units, and rewrite.py, which writes a
finished version's game files again. On a small made-up master (a leaning box, nothing copied from anywhere)."""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "stages" / "export"
sys.path[:0] = [str(EXPORT), str(EXPORT / "master")]
import engines  # noqa: E402
import rewrite  # noqa: E402
from glb import GLB  # noqa: E402

TALL = 0.8  # the made-up model: 0.5 x 0.8 x 1.0 m, its lowest point 0.1 under the origin


def master() -> bytes:
    lo, hi = np.array([-0.25, -0.1, -0.5]), np.array([0.25, TALL - 0.1, 0.5])
    P, N, T, UV, I = [], [], [], [], []
    for axis in range(3):
        for side in (0, 1):
            n = np.zeros(3)
            n[axis] = 2 * side - 1
            u = np.roll(np.abs(n), 1)
            v = np.cross(n, u)
            at = len(P)
            for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)):
                c = n / 2 + (a - 0.5) * u + (b - 0.5) * v
                P.append((lo + hi) / 2 + c * (hi - lo))
                N.append(n)
                T.append([*u, 1])
                UV.append([a, b])
            I += [at, at + 1, at + 2, at, at + 2, at + 3]
    chunks = [np.array(x, "<f4").tobytes() for x in (P, N, T, UV)] + [np.array(I, "<u2").tobytes()]
    for colour in ((120, 90, 60), (128, 128, 255), (255, 200, 0)):
        b = io.BytesIO()
        Image.new("RGB", (16, 16), colour).save(b, "PNG")
        chunks.append(b.getvalue())
    views, blob = [], b""
    for c in chunks:
        blob += b"\0" * (-len(blob) % 4)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(c)})
        blob += c
    acc = lambda i, n, t, **k: {"bufferView": i, "componentType": 5126 if i < 4 else 5123, "count": n, "type": t, **k}
    J = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
         "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TANGENT": 2, "TEXCOORD_0": 3}, "indices": 4, "material": 0}]}],
         "materials": [{"name": "baked", "normalTexture": {"index": 1}, "occlusionTexture": {"index": 2},
                        "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 2}, "metallicFactor": 0.0}}],
         "accessors": [acc(0, 24, "VEC3", min=lo.tolist(), max=hi.tolist()), acc(1, 24, "VEC3"), acc(2, 24, "VEC4"), acc(3, 24, "VEC2"), acc(4, 36, "SCALAR")],
         "bufferViews": views, "buffers": [{"byteLength": len(blob)}],
         "images": [{"bufferView": 5 + i, "mimeType": "image/png"} for i in range(3)],
         "samplers": [{"magFilter": 9728, "minFilter": 9728, "wrapS": 33071, "wrapT": 33071}],
         "textures": [{"sampler": 0, "source": i} for i in range(3)]}
    return GLB.from_json(J, blob).to_bytes()


def version(tmp: Path, front="+z") -> Path:
    """A finished version with game files at the model's own size, as every version made before D31 has."""
    v = tmp / "box" / "takes" / "1"
    d = v / "export" / "box"
    d.mkdir(parents=True)
    data = master()
    (d / "master.glb").write_bytes(data)
    (d / "asset.json").write_text(json.dumps({
        "format": "pipeline-asset", "stem": "box", "master": {"file": "master.glb", "sha256": hashlib.sha256(data).hexdigest()},
        "axes": {"up": "+y", "front": front}, "size_m": {"x": 0.5, "y": TALL, "z": 1.0}, "static": True, "collider": {"suggest": "box"}}))
    (v / "settings.json").write_text("{}")
    for e in engines.EXPORTERS:
        subprocess.run([str(c) for c in engines.command(sys.executable, e, d, rewrite.settings_of(v / "settings.json"), None)], check=True, capture_output=True)
    return v


def tree(d: Path) -> dict:
    return {str(p.relative_to(d)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.rglob("*")) if p.is_file()}


def again(v: Path, height, **env) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(EXPORT / "rewrite.py"), str(v), "--stem", "box", "--height", str(height),
                           "--settings", str(v / "settings.json")], capture_output=True, text=True, env={**os.environ, **env})


def extents(d: Path) -> dict:
    """Read here, not by the exporters' own code: the mesh in each engine's file, in that engine's unit."""
    obj = next((d / "sbox").glob("models/**/*.obj")).read_text().splitlines()
    out = {"sbox": np.ptp([[float(x) for x in line.split()[1:]] for line in obj if line.startswith("v ")], axis=0)}
    for e, f in (("unreal", "SM_box.glb"), ("roblox", "box.glb")):
        g = GLB.load(d / e / f)
        out[e] = np.ptp(g.accessor(g.J["meshes"][0]["primitives"][0]["attributes"]["POSITION"]), axis=0)
    return out


@pytest.mark.parametrize("front", ["+z", "-x"])
@pytest.mark.parametrize("height", [0.01, 0.45, 1.9, 40])
def test_each_engine_gets_the_real_height_in_its_own_unit(tmp_path, height, front):
    v = version(tmp_path, front)
    d = v / "export" / "box"
    before = tree(d)
    p = again(v, height)
    assert p.returncode == 0, p.stderr
    x = extents(d)
    assert x["sbox"][1] * 0.0254 == pytest.approx(height, rel=1e-4)
    assert x["unreal"][1] == pytest.approx(height, rel=1e-5)
    assert x["roblox"][1] * 0.28 == pytest.approx(height, rel=1e-5)
    # the whole model grows, not its height alone
    for e in x:
        assert sorted(x[e] / x[e][1]) == pytest.approx(sorted([0.5 / TALL, 1, 1 / TALL]), rel=3e-3)
    ue = json.loads((d / "unreal/manifest.json").read_text())["mesh"]["expected_ue_bounds_cm"]
    assert ue["max"][2] - ue["min"][2] == pytest.approx(height * 100, abs=0.02)
    assert json.loads((d / "unreal/manifest.json").read_text())["size_m"]["y"] == pytest.approx(height, abs=1e-4)
    for e in engines.EXPORTERS:
        assert json.loads((d / e / "manifest.json").read_text())["height_m"] == height
    # the master and every map are the very same bytes
    after = tree(d)
    assert after.keys() == before.keys()
    changed = {k for k in after if after[k] != before[k]}
    assert not [k for k in changed if k.endswith(".png") or k in ("master.glb", "asset.json")]
    assert os.listdir(v / "export") == ["box"]


def test_the_exporters_own_checkers_agree(tmp_path):
    v = version(tmp_path)
    d = v / "export" / "box"
    assert again(v, 1.9).returncode == 0
    sys.path[:0] = [str(EXPORT / "sbox"), str(EXPORT / "unreal")]
    import check_sbox
    import check_unreal
    rows = {n: ok for n, ok, _ in check_sbox.check(d, d / "sbox").rows}
    assert rows["height"] and rows["obj_positions"] and rows["units"] and rows["files"]
    said = [r for r in check_unreal.check(d / "unreal", d / "master.glb", tmp_path / "rt.glb").rows if r["check"] in ("height", "ue_bounds", "mesh_data", "files", "upscale")]
    assert len({r["check"] for r in said}) == 5 and all(r["status"] == "ok" for r in said), said
    # and catch a file that is not the size its manifest says
    m = json.loads((d / "sbox/manifest.json").read_text())
    (d / "sbox/manifest.json").write_text(json.dumps({**m, "height_m": 2.0}))
    assert not {n: ok for n, ok, _ in check_sbox.check(d, d / "sbox").rows}["height"]


def test_a_failure_leaves_the_old_files(tmp_path):
    v = version(tmp_path)
    d = v / "export" / "box"
    for spoil in ({"export_settings": {"roblox": {"mesh_units": "miles"}}},  # the third engine fails, two have written
                  {"export_settings": {"sbox": {"nothing": 1}}}):
        (v / "settings.json").write_text(json.dumps(spoil))
        before = tree(d)
        p = again(v, 1.9)
        assert p.returncode == 1 and p.stderr.strip()
        assert tree(d) == before and os.listdir(v / "export") == ["box"]
    (v / "settings.json").write_text("{}")
    for bad in ("0", "-1", "nan", "inf", "5000", "tall"):
        assert again(v, bad).returncode != 0
    # a master that is not the one asset.json names
    (d / "master.glb").write_bytes((d / "master.glb").read_bytes() + b"\0")
    before = tree(d)
    assert again(v, 1.9).returncode == 1 and tree(d) == before


def test_what_a_killed_run_left_is_cleared(tmp_path):
    v = version(tmp_path)
    (v / "export/.box.new/sbox").mkdir(parents=True)
    (v / "export/.box.new/sbox/half").write_text("x")
    assert again(v, 1.2).returncode == 0
    assert os.listdir(v / "export") == ["box"]
    # killed between the two renames of a disk that cannot swap: the old folder comes back first
    (v / "export/box").rename(v / "export/.box.old")
    assert again(v, 1.3).returncode == 0
    assert extents(v / "export/box")["unreal"][1] == pytest.approx(1.3, rel=1e-5)


@pytest.mark.parametrize("lock", [("/bin/chmod", "a-w"), ("/usr/bin/chflags", "uchg")])
def test_a_read_only_folder_can_be_put_right(tmp_path, lock):
    """The copy is as read-only as the folder: it must still go, or no later run could ever write."""
    v = version(tmp_path)
    d = v / "export" / "box"
    before = tree(d)
    subprocess.run([lock[0], "-R", *lock[1:], str(d / "unreal")], check=True)
    try:
        for _ in range(2):
            p = again(v, 1.9)
            assert p.returncode == 1 and str(d / "unreal") in p.stderr and ".box.new" not in p.stderr, p.stderr
            assert tree(d) == before and os.listdir(v / "export") == ["box"]
        assert not os.access(d / "unreal" / "manifest.json", os.W_OK)  # nothing of the person's is unlocked
    finally:
        subprocess.run(["/usr/bin/chflags", "-R", "nouchg", str(d)])
        subprocess.run(["/bin/chmod", "-R", "u+w", str(d)])
    # one that was left by the app as it was before this, half made and read-only
    shutil.copytree(d / "unreal", v / "export/.box.new/unreal")
    (v / "export/.box.new/unreal").chmod(0o555)
    assert again(v, 1.9).returncode == 0
    assert extents(d)["unreal"][1] == pytest.approx(1.9, rel=1e-5) and os.listdir(v / "export") == ["box"]


def test_a_folder_whose_files_may_not_be_deleted(tmp_path):
    """The files in it can be written, so it gets its size; the old folder, swapped out, must still go."""
    v = version(tmp_path)
    d = v / "export" / "box"
    subprocess.run(["/bin/chmod", "+a", "everyone deny delete_child", str(d / "unreal")], check=True)
    subprocess.run(["/bin/chmod", "+a", "everyone deny delete", str(d / "unreal/SM_box.glb")], check=True)
    try:
        assert again(v, 1.9).returncode == 0
        assert os.listdir(v / "export") == ["box"] and extents(d)["unreal"][1] == pytest.approx(1.9, rel=1e-5)
    finally:
        subprocess.run(["/bin/chmod", "-RN", str(v)])


def test_a_copy_in_the_way_that_cannot_go_is_said(tmp_path, monkeypatch):
    v = version(tmp_path)
    (v / "export/.box.new/sbox").mkdir(parents=True)
    before = tree(v / "export/box")
    monkeypatch.setattr(rewrite, "drop", lambda p: None)
    with pytest.raises(SystemExit, match="in the way and cannot be deleted"):
        rewrite.rewrite(v, "box", 1.7, rewrite.settings_of(v / "settings.json"))
    assert tree(v / "export/box") == before


def test_killed_at_any_moment_there_is_one_whole_size(tmp_path):
    v = version(tmp_path)
    heights = [1.0]
    assert again(v, 1.0).returncode == 0
    for i in range(6):
        h = round(1.1 + i / 10, 1)
        p = subprocess.Popen([sys.executable, "-B", str(EXPORT / "rewrite.py"), str(v), "--stem", "box", "--height", str(h),
                              "--settings", str(v / "settings.json")], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.1 + i * 0.12)
        os.killpg(p.pid, signal.SIGKILL) if p.poll() is None else None
        p.wait()
        x = extents(v / "export/box")
        tall = [x["sbox"][1] * 0.0254, x["unreal"][1], x["roblox"][1] * 0.28]
        assert max(tall) - min(tall) < 1e-4
        heights.append(h)
        assert min(abs(tall[1] - k) for k in heights) < 1e-4


def test_two_at_once_take_turns(tmp_path):
    v = version(tmp_path)
    go = [subprocess.Popen([sys.executable, "-B", str(EXPORT / "rewrite.py"), str(v), "--stem", "box", "--height", h, "--settings",
                            str(v / "settings.json")], stdout=subprocess.PIPE, stderr=subprocess.PIPE) for h in ("1.5", "2.5")]
    assert [p.communicate() and p.returncode for p in go] == [0, 0]
    x = extents(v / "export/box")
    assert x["sbox"][1] * 0.0254 == pytest.approx(x["unreal"][1], rel=1e-4) == pytest.approx(x["roblox"][1] * 0.28, rel=1e-4)
    assert round(float(x["unreal"][1]), 3) in (1.5, 2.5) and os.listdir(v / "export") == ["box"]


def test_a_disk_that_cannot_swap(tmp_path, monkeypatch):
    v = version(tmp_path)

    class No:
        def renamex_np(self, *a):
            import ctypes
            import errno
            ctypes.set_errno(errno.ENOTSUP)
            return -1

    monkeypatch.setattr(rewrite.ctypes, "CDLL", lambda *a, **k: No())
    rewrite.rewrite(v, "box", 1.7, rewrite.settings_of(v / "settings.json"))
    assert extents(v / "export/box")["unreal"][1] == pytest.approx(1.7, rel=1e-5) and os.listdir(v / "export") == ["box"]


def test_only_the_engines_this_version_has(tmp_path):
    v = version(tmp_path)
    shutil.rmtree(v / "export/box/unreal")
    (v / "export/box/my notes.txt").write_text("kept")
    assert again(v, 1.9).returncode == 0
    assert sorted(os.listdir(v / "export/box")) == ["asset.json", "master.glb", "my notes.txt", "roblox", "sbox"]


def test_an_engine_the_settings_no_longer_name_gets_the_size_too(tmp_path):
    v = version(tmp_path)
    (v / "settings.json").write_text('{"exporters": ["sbox", "roblox"]}')
    assert again(v, 1.9).returncode == 0
    assert extents(v / "export/box")["unreal"][1] == pytest.approx(1.9, rel=1e-5)


def test_the_assets_height_file(tmp_path, capsys):
    f = tmp_path / "height.json"
    assert engines.asset_height(tmp_path) is None and capsys.readouterr().out == ""
    f.write_text('{"metres": 1.9, "by": "guess"}')
    assert engines.asset_height(tmp_path) == 1.9
    f.write_text('{"metres": null, "by": "guess"}')  # nobody could tell
    assert engines.asset_height(tmp_path) is None and capsys.readouterr().out == ""
    for bad in ("{", "[]", '{"metres": 1.9}', '{"metres": 1.9, "by": "me"}', *(f'{{"metres": {m}, "by": "you"}}' for m in ('"1.9"', "true", "0", "NaN", "1e9"))):
        f.write_text(bad)
        assert engines.asset_height(tmp_path) is None, bad
        assert "keep the model's own size" in capsys.readouterr().out


# ---- the first time (D52): a version with no game files yet, such as one an AI's edit saved ----
sys.path.insert(0, str(EXPORT / "master" / "tests"))
import make_rig  # noqa: E402


def bare(tmp: Path, rigged: bool = False) -> Path:
    """A finished version with a master and no game files, as edit_save leaves it."""
    v = version(tmp)
    d = v / "export" / "box"
    for e in engines.EXPORTERS:
        shutil.rmtree(d / e)
    if rigged:
        data = make_rig.rigged_master(GLB.read((d / "master.glb").read_bytes())).to_bytes()
        (d / "master.glb").write_bytes(data)
        a = json.loads((d / "asset.json").read_text())
        a["master"]["sha256"] = hashlib.sha256(data).hexdigest()
        a.update(rig={"skins": 1, "joints": 2, "clips": ["Wag", "Hop"]}, static=False)
        (d / "asset.json").write_text(json.dumps(a))
    return v


def test_first_write_makes_every_engine_at_the_models_own_size(tmp_path):
    v = bare(tmp_path)
    r = rewrite.rewrite(v, "box", None, rewrite.settings_of(v / "settings.json"))
    assert r["first"] and r["written"] == ["sbox", "unreal", "roblox"]
    assert all(abs(m - TALL) < 1e-4 for m in r["measured_m"].values())
    # the same files make-asset would have written
    w = version(tmp_path / "made")
    assert {k: x for k, x in tree(v / "export" / "box").items()} == tree(w / "export" / "box")


def test_first_write_at_a_height_from_the_command_line(tmp_path):
    v = bare(tmp_path)
    p = subprocess.run([sys.executable, "-B", str(EXPORT / "rewrite.py"), str(v), "--stem", "box", "--height", "1.7",
                        "--settings", str(v / "settings.json")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["first"]
    assert all(engines.stands(e, v / "export" / "box" / e, 1.7) for e in engines.EXPORTERS)


def test_a_rigged_version_gets_every_engine(tmp_path):
    v = bare(tmp_path, rigged=True)
    d = v / "export" / "box"
    for h in (1.2, 0.9):
        r = rewrite.rewrite(v, "box", h, rewrite.settings_of(v / "settings.json"))
        assert r["written"] == ["sbox", "unreal", "roblox"]
        assert (d / "sbox/models/pipeline/box/box.fbx").is_file() and (d / "unreal/SK_box.glb").is_file() and (d / "roblox/box.glb").is_file()
        assert all(engines.stands(e, d / e, h) for e in engines.EXPORTERS)


def test_a_rigged_version_from_before_sbox_took_rigs_gets_its_sbox_files(tmp_path):
    """D67. A static version keeps the engines it has (above), and one whose settings leave s&box out gets none."""
    v = bare(tmp_path, rigged=True)
    d, st = v / "export" / "box", v / "settings.json"
    st.write_text(json.dumps({"exporters": ["unreal", "roblox"]}))
    rewrite.rewrite(v, "box", 1.2, rewrite.settings_of(st))
    r = rewrite.rewrite(v, "box", 1.2, rewrite.settings_of(st))
    assert not r["first"] and r["written"] == ["unreal", "roblox"] and not (d / "sbox").exists()
    st.write_text("{}")
    r = rewrite.rewrite(v, "box", 1.2, rewrite.settings_of(st))
    assert not r["first"] and r["written"] == ["sbox", "unreal", "roblox"] and engines.stands("sbox", d / "sbox", 1.2)
