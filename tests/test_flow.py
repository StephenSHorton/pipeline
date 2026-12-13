"""Tests for bin/make-asset (the flow's entry command), with stand-in tools: no model, no mesh, no hen needed.

The stand-ins log every command they are given, so these tests pin the order of the steps and the arguments each step
gets: the same commands, in the same order, as pipeline-assets a1/make.sh ran for milestone A1."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MAKE = ROOT / "bin" / "make-asset"

FAKE = r'''#!/bin/sh
# stand-in for python and sculta: log the command, write the reports the next step reads
echo "$(basename "$0") $*" >> "$FLOW_LOG"
case "$*" in
  *unspill.py*) for a; do [ "$prev" = --report ] && echo '{"changed_share": 0.1, "rebuilt": 2}' > "$a"; prev=$a; done;;
  *parts.py*) for a; do [ "$prev" = --report ] && echo '{"missing": '"${FLOW_MISSING:-[]}"'}' > "$a"; prev=$a; done;;
  *delit.sh*) set -- $*; w=$4; mkdir -p "$w"; echo '{}' > "$w/finish.json";;
esac
exit 0
'''


def load_make():
    loader = importlib.machinery.SourceFileLoader("make_asset", str(MAKE))
    spec = importlib.util.spec_from_loader("make_asset", loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


@pytest.fixture
def tools(tmp_path):
    d = tmp_path / "tools"
    d.mkdir()
    for name in ("python", "sculta", "sh"):
        f = d / name
        f.write_text(FAKE)
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return d


def asset(tmp_path, **settings) -> Path:
    a = tmp_path / "thing"
    a.mkdir()
    for f in ("shape.glb", "paint.glb", "photo.png"):
        (a / f).write_bytes(b"x")
    if settings.get("parts"):
        (a / settings["parts"]).write_text('{"parts": []}')
    (a / "settings.json").write_text(json.dumps(settings))
    return a


def run(a: Path, tools: Path, *args, **env):
    log = a.parent / "log.txt"
    e = {**os.environ, "PY": str(tools / "python"), "SCULTA": str(tools / "sculta"), "FLOW_LOG": str(log),
         "PATH": f"{tools}:{os.environ['PATH']}", **env}
    p = subprocess.run([sys.executable, "-B", str(MAKE), str(a), *args], env=e, capture_output=True, text=True)
    lines = log.read_text().splitlines() if log.exists() else []
    return p, lines


def steps(lines):
    out = []
    for l in lines:
        w = l.split()
        out.append(w[1] if w[0] == "sculta" else Path(next(x for x in w[1:] if x.endswith((".py", ".sh")))).name)
    return out


def test_defaults_leave_the_opt_in_steps_off(tmp_path, tools):
    """delight (Marigold weights, opt-in) and parts are off unless an asset turns them on."""
    p, lines = run(asset(tmp_path), tools)
    assert p.returncode == 0, p.stdout + p.stderr
    assert steps(lines) == ["unspill.py", "reduce", "unwrap", "bake", "bake", "bake", "inspect.py", "inspect.py", "inspect.py",
                            "master.py", "check_master.py", "export_sbox.py", "export_unreal.py", "export_roblox.py"]
    assert not any("--metallic" in l for l in lines if l.startswith("sculta bake")), "metallic is never assumed by default"
    assert any("--delit no" in l for l in lines)


def test_hen_settings_give_make_sh_commands(tmp_path, tools):
    """examples/hen/settings.json runs a1/make.sh's steps with its arguments, then the master and the three exporters."""
    hen = json.loads((ROOT / "examples/hen/settings.json").read_text())
    hen["parts"] = "parts.json"
    a = asset(tmp_path, **hen)
    p, lines = run(a, tools)
    assert p.returncode == 0, p.stdout + p.stderr
    assert steps(lines) == ["unspill.py", "delit.sh", "parts.py", "reduce", "unwrap", "bake", "bake", "bake",
                            "inspect.py", "inspect.py", "inspect.py", "master.py", "check_master.py",
                            "export_sbox.py", "export_unreal.py", "export_roblox.py", "verify.py"]
    out = a / "out"
    by = {s: l for s, l in zip(steps(lines), lines)}
    assert f"--faces 1107 --dent 0.03 --dent-sky 0.35 --slit 0.01 --out {out}/cut.glb" in by["reduce"]
    assert "--size 256 --shading flat" in by["unwrap"]
    bakes = [l for l in lines if l.startswith("sculta bake")]
    for l, (relief, name) in zip(bakes, (("0.5", "hen"), ("1", "hen_full"), ("0", "hen_flat"))):
        assert (f"--high {out}/paint_parts.glb --size 256 --ray 0.015 --colour-bits 6 --edge share --layer closest --samples 4 "
                f"--colour-pick typical --metallic 0 --relief {relief} --out {out}/{name}.glb") in l
        assert "--roughness" not in l
    assert f"--labels-from {out}/paint_clean.glb" in by["parts.py"] and f"--in {out}/paint_unlit.glb" in by["parts.py"]
    assert all("--max-tris 1107 --size 256 --roughness-map" in l for l in lines if "inspect.py" in l)
    assert f"--front=-z --parts {out}/maps/parts.json --delit-report {out}/maps/light.json" in by["master.py"]


def test_missing_parts_stop_the_flow(tmp_path, tools):
    p, lines = run(asset(tmp_path, parts="p.json"), tools, FLOW_MISSING='["eyes"]')
    assert p.returncode != 0 and "parts not found on this model" in p.stderr
    assert "reduce" not in steps(lines)


def test_missing_input_is_named(tmp_path, tools):
    a = asset(tmp_path)
    (a / "photo.png").unlink()
    p, _ = run(a, tools)
    assert p.returncode != 0 and "no photo" in p.stderr


def test_start_at_and_stop_after(tmp_path, tools):
    p, lines = run(asset(tmp_path), tools, "--start-at", "bake", "--stop-after", "inspect")
    assert p.returncode == 0, p.stderr
    assert steps(lines) == ["bake"] * 3 + ["inspect.py"] * 3


def test_settings_merge_and_set(tmp_path):
    m = load_make()
    a = asset(tmp_path, faces=500)
    s = m.settings(a, ["size=128", "shading=soft"])
    assert (s["faces"], s["size"], s["shading"], s["delight"]) == (500, 128, "soft", 0)
    with pytest.raises(SystemExit):
        m.settings(a, ["no_such=1"])


def test_numbers_reach_the_tools_as_written(tmp_path):
    m = load_make()
    assert [m.num(x) for x in (0.5, 1, 0, 0.015, "flat")] == ["0.5", "1", "0", "0.015", "flat"]


def test_delight_out_of_range(tmp_path, tools):
    p, _ = run(asset(tmp_path, delight=2), tools)
    assert p.returncode != 0 and "delight must be" in p.stderr


def test_flow_defaults_are_documented():
    d = json.loads((ROOT / "stages/flow.json").read_text())
    keys = [k for k in d if not k.startswith("_")]
    undocumented = [k for k in keys if f"_{k}_note" not in d and k not in ("source", "licence", "author")]
    assert not undocumented, undocumented
    assert d["delight"] == 0 and d["metallic"] == "source" and d["roughness"] == "source"


def test_settings_file_and_out_for_a_version(tmp_path, tools):
    """The app runs each version with its own settings copy (--settings) into takes/<n> (--out)."""
    a = asset(tmp_path, faces=500)
    v = a / "takes" / "2"
    v.mkdir(parents=True)
    (v / "settings.json").write_text(json.dumps({"faces": 900}))
    p, lines = run(a, tools, "--out", str(v), "--settings", str(v / "settings.json"), "--stop-after", "reduce")
    assert p.returncode == 0, p.stdout + p.stderr
    red = next(l for l in lines if l.startswith("sculta reduce"))
    assert f"--faces 900 " in red and f"--out {v}/cut.glb" in red
    assert not (a / "out").exists(), "nothing written to the old out/"
    p, _ = run(a, tools, "--settings", str(v / "nope.json"))
    assert p.returncode != 0 and "no settings file" in p.stderr


def test_photo_only_needed_by_unspill_and_parts(tmp_path, tools):
    a = asset(tmp_path, unspill=0)
    (a / "photo.png").unlink()
    p, _ = run(a, tools, "--stop-after", "reduce")
    assert p.returncode == 0, p.stdout + p.stderr
