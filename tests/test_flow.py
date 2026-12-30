"""Tests for bin/make-asset (the flow's entry command), with stand-in tools: no model, no mesh, no hen needed.

The stand-ins log every command they are given, so these tests pin the order of the steps and the arguments each step
gets: the same commands, in the same order, as pipeline-assets a1/make.sh ran for milestone A1."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import shutil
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
[ "$1" = -c ] && { echo "{\"python\": \"${FAKE_PACKAGES:-1}\"}"; exit 0; }
echo "$(basename "$0") $*" >> "$FLOW_LOG"
for a; do [ "$prev" = --out ] && out=$a; [ "$prev" = --key ] && key=$a; [ "$prev" = --report ] && report=$a; prev=$a; done
case "$*" in
  *concept/run.py*) mkdir -p "$out"; echo x > "$out/sheet.png"; echo '{"key": "'"$key"'", "views": []}' > "$out/concept.json";;
  *generate/run.py*) mkdir -p "$out"; echo x > "$out/source.glb"; echo '{"key": "'"$key"'", "files": ["source.glb"]}' > "$out/generate.json";;
  *source.py*) echo '{}' > "$report"; case "$*" in *--ground*) mkdir -p "$out"; echo x > "$out/shape.glb"; echo x > "$out/paint.glb";; esac;;
  *unspill.py*) echo x > "$out"; for a; do [ "$prev" = --report ] && echo '{"changed_share": 0.1, "rebuilt": 2}' > "$a"; prev=$a; done;;
  *bake/match.py*) echo x > "$out"; echo '{}' > "$report";;
  *parts.py*) echo x > "$out"; for a; do [ "$prev" = --report ] && echo '{"missing": '"${FLOW_MISSING:-[]}"'}' > "$a"; prev=$a; done;;
  *delight/render.py*) set -- $*; mkdir -p "$4"; echo drawn;;
  *delight/infer.py*) [ -n "${FAKE_INFER_FAILS:-}" ] && exit 1; echo '{"net": "lighting"}';;
  *delight/look_ok.py*) [ -z "${FAKE_INFER_FAILS:-}" ] || exit 1;;
  *delight/fuse.py*) echo "light of run $(wc -l < "$FLOW_LOG")" > "$out"; echo "$out" > "$report"; for a; do [ "$prev" = --gain ] && echo g > "$a"; prev=$a; done;;
  *delight/finish.py*) echo "$*" > "$out"; echo "$*" > "$report";;
  *bends.py*) [ -n "${FAKE_NO_JOINTS:-}" ] && exit "$FAKE_NO_JOINTS"; echo '{"rings": []}' > "$out";;
  *" --rings "*|"reduce "*) sides=0; crossing=0; reached=true; case "$*" in *--rings*) sides="${FAKE_SIDES:-6}"; crossing="${FAKE_CROSSING:-0}"; reached="${FAKE_REACHED:-true}"; [ -n "${FAKE_RINGS_FAIL:-}" ] && { echo half > "$out"; exit 1; };; esac
    echo "cut $sides" > "$out"; [ -d "$(dirname "$report")" ] && echo '{"result": {"triangles": 1106, "reached": '"$reached"', "pieces": 1, "open_edges": 0, "crowded_edges": 0, "crossing_triangles": '"$crossing"', "rings": [{"sides": '"$sides"'}]}}' > "$report";;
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
    assert steps(lines) == ["source.py", "unspill.py", "reduce", "unwrap", "bake", "bake", "bake", "inspect.py", "inspect.py", "inspect.py",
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
    assert steps(lines) == ["source.py", "unspill.py", "delit.sh", "parts.py", "reduce", "unwrap", "bake", "bake", "bake",
                            "inspect.py", "inspect.py", "inspect.py", "master.py", "check_master.py",
                            "export_sbox.py", "export_unreal.py", "export_roblox.py", "verify.py"]
    out = a / "out"
    by = {s: l for s, l in zip(steps(lines), lines)}
    assert f"--faces 1107 --dent 0.03 --dent-sky 0.35 --slit 0.01 --out {out}/cut.glb" in by["reduce"]
    assert f"--size 256 --shading flat --lines {out}/paint_parts.glb --ray 0.015 --report" in by["unwrap"], "the paint and ray of the bake"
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


@pytest.mark.parametrize("bad", ["1", "0.5", True, False, "", [1], float("nan")])
def test_delight_is_a_plain_number_or_null(tmp_path, tools, bad):
    """The app's licence gate reads delight by the same rule: what it would miss, make-asset must not run."""
    p, lines = run(asset(tmp_path, delight=bad), tools)
    assert p.returncode != 0 and "delight must be a number from 0 to 1" in p.stderr and not lines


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


def test_source_check_runs_on_every_source(tmp_path, tools):
    """A dropped model: source.py with the shape and paint, never --generated, never --ground by default."""
    a = asset(tmp_path)
    p, lines = run(a, tools, "--stop-after", "source")
    assert p.returncode == 0, p.stdout + p.stderr
    (l,) = lines
    assert f"source.py --shape {a}/shape.glb --paint {a}/paint.glb --out {a}/out/source --report {a}/out/maps/source.json" in l
    assert "--max-faces 200000 --flat-ratio 0.02 --sheet-share 0.03 --hole-share 0.1" in l and "--generated" not in l and "--ground" not in l


def test_the_hole_check_can_be_turned_off(tmp_path, tools):
    for value, said in ((None, "null"), (1, "1")):
        (tmp_path / said).mkdir()
        p, lines = run(asset(tmp_path / said, hole_share=value), tools, "--stop-after", "source")
        assert p.returncode == 0 and f"--hole-share {said}" in lines[-1], p.stdout + p.stderr


def test_a_cut_before_the_paint_is_cleaned_reads_the_paint_as_it_came(tmp_path, tools):
    """The app's Reduce stage runs reduce and unwrap alone; the cleaned paint is made later, by its Bake stage."""
    a = asset(tmp_path)
    p, lines = run(a, tools, "--start-at", "reduce", "--stop-after", "unwrap")
    assert p.returncode == 0, p.stdout + p.stderr
    assert f"--lines {a}/paint.glb " in lines[-1]
    (a / "out" / "paint_clean.glb").write_bytes(b"x")
    p, lines = run(a, tools, "--start-at", "unwrap", "--stop-after", "unwrap")
    assert f"--lines {a}/out/paint_clean.glb " in lines[-1]


def test_ground_feeds_the_moved_source_on(tmp_path, tools):
    a = asset(tmp_path, ground=True)
    p, lines = run(a, tools, "--stop-after", "reduce")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "--ground" in lines[0]
    red = next(l for l in lines if l.startswith("sculta reduce"))
    assert f"--in {a}/out/source/shape.glb" in red
    assert f"--in {a}/out/source/paint.glb" in next(l for l in lines if "unspill.py" in l)


# a generator (docs/generator.md section 7) --------------------------------------------------------------------------------
GEN = {"generator": "trellis2", "concept": 1, "prompt": "a hen", "reference": "reference.png", "seed": 1418210377,
       "metallic": 0, "ground": True, "photo": None, "unspill": 0}


def gen_asset(tmp_path, brief="chunky PS1 farm", **over) -> Path:
    s = {**GEN, **over}
    a = tmp_path / "thing"
    a.mkdir()
    if s.get("reference"):
        (a / s["reference"]).write_bytes(b"picture")
    (a / "settings.json").write_text(json.dumps(s))
    if brief is not None:
        (tmp_path / "set.json").write_text(json.dumps({"brief": brief}))
    return a


def gen_run(a: Path, tools: Path, *args, **env):
    return run(a, tools, *args, CONCEPT_PY=str(tools / "python"), TRELLIS_CLI=str(tools / "sculta"),
               TRELLIS_MODELS=str(a.parent), **env)


def version(a: Path, tools: Path, n: int, base: int | None = None, **settings):
    v = a / "takes" / str(n)
    v.mkdir(parents=True)
    s = json.loads((a / "settings.json").read_text())
    s.update(settings)
    (v / "settings.json").write_text(json.dumps(s))
    extra = ["--reuse-from", str(a / "takes" / str(base))] if base else []
    return gen_run(a, tools, "--out", str(v), "--settings", str(v / "settings.json"), "--stop-after", "source", *extra)


def test_generator_runs_concept_generate_source(tmp_path, tools):
    a = gen_asset(tmp_path)
    p, lines = gen_run(a, tools, "--stop-after", "reduce")
    assert p.returncode == 0, p.stdout + p.stderr
    assert steps(lines) == ["run.py", "run.py", "source.py", "reduce", "bends.py", "reduce"]
    out = a / "out"
    con, gen, src, red = lines[:4]
    assert "concept/run.py" in con and f"--out {out}/concept --key " in con
    assert "--seed 1418210377 --size 1152 --background #C8C8C8 --redraws 1 --prompt a hen" in con
    assert f"--reference {a}/reference.png --brief-file {tmp_path}/set.json" in con
    assert "generate/run.py" in gen and "--seed 1418210377 --faces 190000 --res 1024" in gen
    assert f"--concept {out}/concept/concept.json --views front,right,back,left" in gen
    assert f"--shape {out}/generate/source.glb --paint {out}/generate/source.glb" in src and "--generated --ground" in src
    assert f"--views {out}/generate/generate.json --front=+z" in src
    assert f"--in {out}/source/shape.glb" in red


def test_match_reads_the_drawing_and_feeds_the_bake(tmp_path, tools):
    """match: after delight, against the drawn views; the unwrap's lines, the parts and the bake read its paint."""
    a = gen_asset(tmp_path, delight=0.5, match=1, parts="p.json", photo="reference.png")
    (a / "p.json").write_text('{"parts": []}')
    p, lines = gen_run(a, tools, "--stop-after", "bake")
    assert p.returncode == 0, p.stdout + p.stderr
    assert steps(lines) == ["run.py", "run.py", "source.py", "delit.sh", "match.py", "parts.py", "reduce", "bends.py", "reduce", "unwrap",
                            "bake", "bake", "bake"]
    out, by = a / "out", {s: l for s, l in zip(steps(lines), lines)}
    assert (f"--in {out}/paint_unlit.glb --views {out}/generate/generate.json --front=+z --strength 1 "
            f"--out {out}/paint_matched.glb --report {out}/maps/match.json --raw {out}/source/paint.glb") in by["match.py"]
    assert f"--in {out}/paint_matched.glb --labels-from {out}/source/paint.glb" in by["parts.py"]


def test_match_paint_is_what_is_unwrapped_and_baked(tmp_path, tools):
    a = gen_asset(tmp_path, match=1)
    p, lines = gen_run(a, tools, "--stop-after", "bake")
    assert p.returncode == 0, p.stdout + p.stderr
    row = next(l for l in lines if "match.py" in l)
    assert f"--in {a}/out/source/paint.glb" in row and "--raw" not in row      # its light was never taken out
    assert all(f"{a}/out/paint_matched.glb" in l for l in lines if l.startswith(("sculta unwrap", "sculta bake")))


def test_match_needs_a_drawing(tmp_path, tools):
    """off by default; never run on the person's own picture (concept 0) or on a model given as it is"""
    a = gen_asset(tmp_path)
    assert "match.py" not in steps(gen_run(a, tools, "--stop-after", "bake")[1])
    (tmp_path / "log.txt").unlink()
    p, lines = gen_run(a, tools, "--stop-after", "bake", "--set", "concept=0", "--set", "match=1")
    assert p.returncode == 0 and "match.py" not in steps(lines)
    (tmp_path / "log.txt").unlink()
    b = tmp_path / "given"
    b.mkdir()
    for f in ("shape.glb", "paint.glb", "photo.png"):
        (b / f).write_bytes(b"x")
    (b / "settings.json").write_text('{"match": 1}')
    p, lines = run(b, tools, "--stop-after", "bake")
    assert p.returncode == 0 and "match.py" not in steps(lines)
    p, _ = gen_run(a, tools, "--set", "match=2")
    assert p.returncode != 0 and "match must be a number from 0 to 1" in p.stderr


def test_words_only_and_escape_hatch(tmp_path, tools):
    a = gen_asset(tmp_path, reference=None, brief=None)
    p, lines = gen_run(a, tools, "--stop-after", "generate")
    assert p.returncode == 0, p.stdout + p.stderr
    assert "--reference" not in lines[0] and "--brief-file" not in lines[0]
    p, _ = gen_run(a, tools, "--set", "concept=0")
    assert p.returncode != 0 and "concept is off and there is no picture" in p.stderr


def test_escape_hatch_feeds_the_picture(tmp_path, tools):
    a = gen_asset(tmp_path, concept=0)
    p, lines = gen_run(a, tools, "--stop-after", "generate")
    assert p.returncode == 0, p.stdout + p.stderr
    (gen,) = lines
    assert "generate/run.py" in gen and f"--picture {a}/reference.png" in gen and "--concept" not in gen


def test_generator_settings_are_checked(tmp_path, tools):
    a = gen_asset(tmp_path)
    for bad, says in (("seed=0", "seed must be a whole number"), ("seed=null", "seed must be"), ('generator="hunyuan"', "the only generator")):
        p, lines = gen_run(a, tools, "--set", bad)
        assert p.returncode != 0 and says in p.stderr and not lines, bad
    p, _ = gen_run(a, tools, "--set", "prompt=null", "--set", "reference=null")
    assert p.returncode != 0 and "nothing to draw from" in p.stderr


def test_reuse_when_only_later_settings_change(tmp_path, tools):
    a = gen_asset(tmp_path)
    p, lines = version(a, tools, 1)
    assert p.returncode == 0 and steps(lines) == ["run.py", "run.py", "source.py"]
    log = a.parent / "log.txt"
    log.unlink()
    p, lines = version(a, tools, 2, base=1, relief=0.8)
    assert p.returncode == 0, p.stdout + p.stderr
    assert steps(lines) == ["source.py"], "nothing drawn or built again"
    assert "concept: reused from Version 1" in p.stdout and "generate: reused from Version 1" in p.stdout
    one, two = a / "takes/1", a / "takes/2"
    for f in ("concept/sheet.png", "concept/concept.json", "generate/source.glb"):
        assert (two / f).stat().st_ino == (one / f).stat().st_ino and not (two / f).is_symlink(), f
    assert f"--shape {two}/generate/source.glb" in lines[0]
    # a texture size picked in the app (docs/decisions.md D28)
    log.unlink()
    p, lines = version(a, tools, 3, base=2, size=1024)
    assert p.returncode == 0 and steps(lines) == ["source.py"], p.stdout + p.stderr
    assert "concept: reused from Version 2" in p.stdout and "generate: reused from Version 2" in p.stdout


@pytest.mark.parametrize("settings, kind, faces, chips", [
    ({}, "prop", 1107, "0.0"),
    ({"prompt": "a red pickup truck"}, "vehicle", 2000, "0.0"),
    ({"prompt": "an oak tree"}, "plant", 3000, "0.1"),
    ({"prompt": "a small two-storey brick house"}, "building", 2000, "0.0"),
    ({"prompt": "a ps1 style graphics of a chicken 2"}, "animal", 1107, "0.0"),
    ({"prompt": "an oak tree", "faces": 900}, "plant", 900, "0.1"),
    ({"prompt": "an oak tree", "kind": "prop"}, "prop", 1107, "0.0"),
])
def test_the_kind_sets_the_budget_and_the_checks(tmp_path, tools, settings, kind, faces, chips):
    """docs/decisions.md D34: a null faces is the kind's own; the source and cut checks are told the kind."""
    p, lines = run(asset(tmp_path, **settings), tools)
    assert p.returncode == 0, p.stdout + p.stderr
    by = {s: l for s, l in zip(steps(lines), lines)}
    assert f"--faces {faces} " in by["reduce"] and f"--kind {kind} --missing-share 0.005" in by["source.py"]
    assert all(f"--max-tris {faces} " in l and f"--chips {chips}" in l for l in lines if "inspect.py" in l)
    assert f"--max-tris {faces} " in by["check_master.py"]
    assert f"  note  [kind] {kind} (" in p.stdout and (f"{faces:,} triangles, as set" if "faces" in settings else f"the {kind}'s own") in p.stdout


def test_the_kind_guessed_with_the_height_comes_before_the_words(tmp_path, tools):
    a = asset(tmp_path, prompt="a red pickup truck")
    (a / "height.json").write_text(json.dumps({"metres": 1.9, "by": "guess", "at": "x", "kind": "building"}))
    p, lines = run(a, tools)
    assert "--kind building" in next(l for l in lines if "source.py" in l) and "guessed with the height" in p.stdout
    (a / "settings.json").write_text(json.dumps({"prompt": "a red pickup truck", "kind": "plant"}))
    p, lines = run(a, tools)
    assert "--kind plant" in [l for l in lines if "source.py" in l][-1]
    (a / "settings.json").write_text(json.dumps({"kind": "spaceship"}))
    p, _ = run(a, tools)
    assert p.returncode and "kind 'spaceship': one of animal, character, vehicle, building, plant, prop" in p.stderr


def test_an_asset_that_names_no_texture_size_keeps_256():
    """New assets name theirs (512 px, docs/decisions.md D28); the ones made before must not change."""
    assert json.loads((ROOT / "stages/flow.json").read_text())["size"] == 256


def test_reused_steps_say_their_warnings_again(tmp_path, tools):
    a = gen_asset(tmp_path)
    version(a, tools, 1)
    con, gen = a / "takes/1/concept/concept.json", a / "takes/1/generate/generate.json"
    for f, rows in ((con, [{"status": "note", "text": "quiet"}, {"status": "warn", "text": "side: they disagree"}]),
                    (gen, [{"status": "warn", "tag": "clean", "text": "front: fringe"}, {"status": "ok", "tag": "generate", "text": "built"}])):
        f.write_text(json.dumps({**json.loads(f.read_text()), "rows": rows}))
    p, _ = version(a, tools, 2, base=1, relief=0.8)
    said = [l for l in p.stdout.splitlines() if l.split()[:1] and l.split()[0] in ("ok", "warn", "note", "FAIL") and "[kind]" not in l]
    assert said == ["  warn  [concept] side: they disagree (reused from Version 1)",
                    "  warn  [clean] front: fringe (reused from Version 1)", "  ok    [generate] built (reused from Version 1)"]


def test_records_from_before_rows_say_their_warnings_too(capsys):
    """The proof's Version 1: three warnings, from the fields its concept.json and generate.json have."""
    m = load_make()
    m.replay("concept", {"views": [{"id": "front"}, {"id": "left", "mirrored_from": "right"}], "flaws": ["side"], "mirrored": "left",
                         "left_out": [{"id": "back", "flaws": ["empty:back"]}]}, "Version 1")
    m.replay("generate", {"triangles": 178644, "views": [{"id": "front", "clean": {"warn": "fringe colour left: 376"}}, {"id": "left", "clean": {"warn": None}}]}, "Version 1")
    out = capsys.readouterr().out.splitlines()
    assert [l.split()[0] for l in out] == ["warn", "warn", "warn", "ok", "warn", "ok"]
    assert "left out back: empty:back" in out[2] and "[clean] front: fringe colour left: 376" in out[4]


def test_an_older_creature_drawing_is_not_said_to_agree_again(capsys):
    """The farm horse's record says "four views agree" and both its sides are three-quarter views (D63)."""
    m = load_make()
    rows = [{"status": "ok", "text": "four views agree"}, {"status": "ok", "text": "4 views for Generate"}]
    m.replay("concept", {"kind": "quadruped", "rows": rows}, "Version 1")
    out = capsys.readouterr().out
    assert "four views agree" not in out and "warn  [concept] the four views match each other" in out and "4 views for Generate" in out
    for doc in ({"kind": None, "rows": rows}, {"kind": "quadruped", "angles": {"right": 2, "left": 3}, "rows": rows}):
        m.replay("concept", doc, "Version 1")
        assert "ok    [concept] four views agree" in capsys.readouterr().out


def test_seed_or_brief_change_draws_again(tmp_path, tools):
    a = gen_asset(tmp_path)
    version(a, tools, 1)
    log = a.parent / "log.txt"
    log.unlink()
    p, lines = version(a, tools, 2, base=1, seed=7)
    assert p.returncode == 0 and steps(lines) == ["run.py", "run.py", "source.py"] and "reused" not in p.stdout
    log.unlink()
    (tmp_path / "set.json").write_text(json.dumps({"brief": "a different look"}))
    p, lines = version(a, tools, 3, base=1)
    assert p.returncode == 0 and steps(lines) == ["run.py", "run.py", "source.py"]
    log.unlink()
    p, lines = version(a, tools, 4, base=3, gen_faces=150000)
    assert "concept: reused" in p.stdout and steps(lines) == ["run.py", "source.py"], "only generate runs again"


def test_draw_several_then_build_the_picked_one_as_it_was_drawn(tmp_path, tools):
    """D74: --draw only draws, each under the key an ordinary make with that seed has; --as-drawn never draws again, whatever
    changed since, and says the drawing's own warnings; a later version keeps the drawing."""
    a = gen_asset(tmp_path)
    v = a / "takes" / "1"
    v.mkdir(parents=True)
    (v / "settings.json").write_text((a / "settings.json").read_text())
    at = ["--out", str(v), "--settings", str(v / "settings.json")]
    p, lines = gen_run(a, tools, *at, "--draw", "1:11,2:22")
    assert p.returncode == 0, p.stdout + p.stderr
    assert steps(lines) == ["run.py"]
    sheets = lines[0].split("--sheets ")[1].split()[0].split(",")
    assert [s.rsplit(":", 1)[0] for s in sheets] == ["1:11", "2:22"] and f"--out {v}/drawings --sheets" in lines[0]
    key = sheets[1].rsplit(":", 1)[1]
    # picked: the drawing in place, its seed in the settings
    (v / "concept").mkdir()
    (v / "concept/sheet.png").write_bytes(b"png")
    (v / "concept/concept.json").write_text(json.dumps({"key": key, "views": [], "rows": [{"status": "warn", "text": "side: x"}]}))
    s = json.loads((v / "settings.json").read_text())
    (v / "settings.json").write_text(json.dumps({**s, "seed": 22}))
    (tmp_path / "set.json").write_text(json.dumps({"brief": "another brief"}))
    p, lines = gen_run(a, tools, *at, "--as-drawn", "--stop-after", "generate")
    assert p.returncode == 0, p.stdout + p.stderr
    assert len(lines) == 2 and "generate/run.py" in lines[1] and "--seed 22" in lines[1]  # the first is the draw run's
    assert "warn  [concept] side: x (reused from the drawing that was picked)" in p.stdout
    # the 3D build's own key is the picked drawing's, not the new brief's; a build of it kept beside the drawing is taken
    # from there, and is not when another shape is asked for
    gkey = lines[1].split("--key ")[1].split()[0]
    kept = v / "drawings" / "2" / "generate"
    kept.mkdir(parents=True)
    (kept / "source.glb").write_bytes(b"glb")
    (kept / "generate.json").write_text(json.dumps({"key": gkey, "files": ["source.glb"]}))
    p, lines = gen_run(a, tools, *at, "--as-drawn", "--reuse-from", str(kept.parent), "--stop-after", "generate")
    assert p.returncode == 0 and len(lines) == 2, p.stdout + p.stderr
    assert "generate: reused from the last build of drawing 2" in p.stdout
    p, lines = gen_run(a, tools, *at, "--as-drawn", "--reuse-from", str(kept.parent), "--stop-after", "generate", "--set", "shape_seed=5")
    assert len(lines) == 3 and "--seed 5" in lines[2] and lines[2].split("--key ")[1].split()[0] != gkey
    (tmp_path / "set.json").write_text(json.dumps({"brief": "a third brief"}))
    p, lines = gen_run(a, tools, *at, "--as-drawn", "--stop-after", "generate")
    assert lines[-1].split("--key ")[1].split()[0] == gkey, "the drawing's key counts, whatever the brief says"
    shutil.rmtree(v / "generate", ignore_errors=True)
    # with the brief as it was, a later version of these settings keeps the drawing
    (tmp_path / "set.json").write_text(json.dumps({"brief": "chunky PS1 farm"}))
    p, lines = version(a, tools, 2, 1, seed=22, size=512)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "concept: reused from Version 1" in p.stdout


def test_several_drawings_of_a_figure_are_drawn_as_figures_and_kept(tmp_path, tools):
    """D74 with D73: each of the four is asked for as an upright figure, under the key a make with that seed has."""
    a = gen_asset(tmp_path)
    (a / "height.json").write_text('{"metres": 2.0, "by": "guess", "kind": "character"}')
    p, lines = gen_run(a, tools, "--out", str(a / "takes/1"), "--draw", "1:11,2:22")
    assert p.returncode == 0 and "--kind character" in lines[0], p.stdout + p.stderr
    key = lines[0].split("--sheets ")[1].split()[0].split(",")[1].rsplit(":", 1)[1]
    c = a / "takes/1/concept"
    c.mkdir(parents=True)
    (c / "sheet.png").write_bytes(b"png")
    (c / "concept.json").write_text(json.dumps({"key": key, "kind": "character", "views": [], "rows": []}))
    p, lines = version(a, tools, 2, 1, seed=22)
    assert p.returncode == 0 and "concept: reused from Version 1" in p.stdout, p.stdout + p.stderr


def test_a_new_shape_seed_keeps_the_drawing_and_builds_again(tmp_path, tools):
    """Try again after a broken 3D shape (docs/generator.md 7.7): the same drawing, a new random start for the build."""
    a = gen_asset(tmp_path)
    version(a, tools, 1)
    log = a.parent / "log.txt"
    log.unlink()
    p, lines = version(a, tools, 2, base=1, shape_seed=77)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "concept: reused from Version 1" in p.stdout and "generate: reused" not in p.stdout
    assert steps(lines) == ["run.py", "source.py"], "only the 3D shape is built again"
    assert "generate/run.py" in lines[0] and "--seed 77 " in lines[0]
    one, two = a / "takes/1", a / "takes/2"
    assert (two / "concept/sheet.png").stat().st_ino == (one / "concept/sheet.png").stat().st_ino
    # the same shape_seed again reuses that build; a new seed still draws again, shape_seed or not
    log.unlink()
    p, lines = version(a, tools, 3, base=2, shape_seed=77, relief=0.8)
    assert p.returncode == 0 and steps(lines) == ["source.py"], p.stdout + p.stderr
    log.unlink()
    p, lines = version(a, tools, 4, base=2, shape_seed=77, seed=5)
    assert p.returncode == 0 and steps(lines) == ["run.py", "run.py", "source.py"] and "reused" not in p.stdout
    assert "concept/run.py" in lines[0] and "--seed 5 " in lines[0] and "--seed 77 " in lines[1]


def test_from_the_persons_own_picture_seed_alone_starts_the_build(tmp_path, tools):
    """concept 0: no drawing to keep, so shape_seed is not read and a new seed is always a new build."""
    a = gen_asset(tmp_path, concept=0)
    version(a, tools, 1)
    p, _ = version(a, tools, 2, base=1, shape_seed=77)
    assert p.returncode == 0 and "generate: reused from Version 1" in p.stdout, p.stdout + p.stderr
    p, lines = version(a, tools, 3, base=2, shape_seed=77, seed=5)
    assert p.returncode == 0 and "generate: reused" not in p.stdout, p.stdout + p.stderr
    assert "generate/run.py" in lines[-2] and "--seed 5 " in lines[-2]


def test_no_shape_seed_keeps_every_older_key(tmp_path, tools):
    """shape_seed null (every version made before it existed): the build's key and --seed are what they always were."""
    m = load_make()
    a = gen_asset(tmp_path)
    p, lines = version(a, tools, 1)
    assert p.returncode == 0, p.stdout + p.stderr
    con, gen = lines[0].split(), lines[1].split()
    ckey, gkey = con[con.index("--key") + 1], gen[gen.index("--key") + 1]
    assert gkey == m.key_of({"step": "generate", "v": 1, "input": ckey, "views": ["front", "right", "back", "left"],
                             "generator": "trellis2", "seed": 1418210377, "gen_faces": 190000, "gen_res": 1024,
                             "files": m.trellis_files(str(a.parent)), "trellis_cli_sha256": m.sha256_file(tools / "sculta")})
    assert gen[gen.index("--seed") + 1] == "1418210377"
    # shape_seed set to seed itself is the same build: reused
    p, lines = version(a, tools, 2, base=1, shape_seed=1418210377)
    assert p.returncode == 0 and "generate: reused from Version 1" in p.stdout, p.stdout + p.stderr


def test_shape_seed_is_checked_like_seed(tmp_path, tools):
    a = gen_asset(tmp_path)
    for bad in ("shape_seed=0", "shape_seed=2147483648", "shape_seed=true", "shape_seed=1.5", 'shape_seed="7"'):
        p, lines = gen_run(a, tools, "--set", bad)
        assert p.returncode != 0 and "shape_seed must be a whole number from 1 to 2147483647" in p.stderr and not lines, bad


def test_model_lock_wraps_model_steps(tmp_path, tools):
    a = gen_asset(tmp_path, delight=1)
    lock = tmp_path / "model.lock"
    p, _ = gen_run(a, tools, "--stop-after", "delight", PIPELINE_MODEL_LOCK=str(lock))
    assert p.returncode == 0, p.stdout + p.stderr
    plus = [l for l in p.stdout.splitlines() if l.startswith("+ ")]
    assert plus[0].startswith(f"+ /usr/bin/lockf -k {lock} ") and "concept/run.py" in plus[0]
    assert any(l.startswith(f"+ /usr/bin/lockf -k {lock} sh ") and "delit.sh" in l for l in plus)
    assert not any("/usr/bin/lockf" in l for l in plus if "generate/run.py" in l), "run.py locks each trellis-cli call itself"


def test_running_again_never_writes_into_the_base(tmp_path, tools):
    """Version 2 reuses Version 1 by hard links; a later run into Version 2 with a new seed leaves Version 1 alone."""
    a = gen_asset(tmp_path)
    version(a, tools, 1)
    version(a, tools, 2, base=1, relief=0.8)
    one = a / "takes/1/generate/generate.json"
    before = one.read_text()
    v2 = a / "takes/2"
    s = json.loads((v2 / "settings.json").read_text())
    s["seed"] = 99
    (v2 / "settings.json").write_text(json.dumps(s))
    p, _ = gen_run(a, tools, "--out", str(v2), "--settings", str(v2 / "settings.json"), "--stop-after", "source")
    assert p.returncode == 0, p.stdout + p.stderr
    assert one.read_text() == before and (v2 / "generate/generate.json").read_text() != before
    assert one.stat().st_ino != (v2 / "generate/generate.json").stat().st_ino


# delight reused: the real delit.sh over stand-in Pythons ------------------------------------------------------------------
@pytest.fixture
def lit(tmp_path, tools, monkeypatch):
    """Everything the delight step needs, with the real sh and delit.sh. Returns go(n, base, **settings) -> (process, the
    delight scripts that ran)."""
    (tools / "sh").unlink()
    weights = tmp_path / "weights"
    (weights / "lighting").mkdir(parents=True)
    (weights / "lighting/unet.safetensors").write_bytes(b"w" * 64)
    monkeypatch.setenv("MARIGOLD_MODELS", str(weights))
    monkeypatch.setenv("MARIGOLD_PY", str(tools / "python"))
    for k in ("HUE", "LEVEL", "ENS", "BG", "NET", "SAME", "BURNT", "PIPELINE_MODEL_LOCK"):
        monkeypatch.delenv(k, raising=False)
    a = asset(tmp_path, unspill=0, delight=0.5)

    def go(n, base=None, *args, **settings):
        v = a / "takes" / str(n)
        v.mkdir(parents=True, exist_ok=True)
        (v / "settings.json").write_text(json.dumps({**json.loads((a / "settings.json").read_text()), **settings}))
        (tmp_path / "log.txt").unlink(missing_ok=True)
        p, lines = run(a, tools, "--out", str(v), "--settings", str(v / "settings.json"), *(["--reuse-from", str(a / "takes" / str(base))] if base else []), *args)
        return p, [s for s in steps(lines) if s in ("render.py", "infer.py", "fuse.py", "finish.py")]
    go.asset, go.weights = a, weights
    return go


WHOLE = ["render.py", "infer.py", "fuse.py"] * 2 + ["finish.py"]


def test_a_later_setting_or_the_strength_reuses_the_light(lit):
    """Versions 4, 5 and 6 of the cart ran both Marigold passes on the same paint and got the same bytes each time."""
    p, ran = lit(1)
    assert p.returncode == 0 and ran == WHOLE, p.stdout + p.stderr
    for n, change in ((2, {"faces": 2000}), (3, {"size": 512, "relief": 0.8}), (4, {"delight": 1}), (5, {"delight_settings": {"TAME": 0.5, "OTHER": 0.2}})):
        p, ran = lit(n, n - 1, **change)
        assert p.returncode == 0 and ran == ["finish.py"], (change, p.stdout + p.stderr)
        assert f"delight: light estimate reused from Version {n - 1}" in p.stdout and "/usr/bin/lockf" not in p.stdout
        one, two = (lit.asset / f"takes/{i}/work/light/lit_off.glb" for i in (1, n))
        assert one.stat().st_ino == two.stat().st_ino and not two.is_symlink()
    assert "--strength 1 " in (lit.asset / "takes/4/paint_unlit.glb").read_text()


@pytest.mark.parametrize("what", ["paint", "setting", "environment", "weights", "packages", "estimate", "record"])
def test_anything_else_runs_the_model_again(lit, tmp_path, monkeypatch, what):
    assert lit(1)[1] == WHOLE
    change = {}
    light = lit.asset / "takes/1/work/light"
    if what == "paint":
        (lit.asset / "paint.glb").write_bytes(b"another paint")
    elif what == "setting":
        change = {"delight_settings": {"SAME": "0.6,1.2"}}
    elif what == "environment":
        monkeypatch.setenv("ENS", "2")
    elif what == "weights":
        (lit.weights / "lighting/unet.safetensors").write_bytes(b"x" * 65)
    elif what == "packages":
        monkeypatch.setenv("FAKE_PACKAGES", "2")
    elif what == "estimate":
        (light / "lit_off.glb").write_text("cut sho")
    elif what == "record":  # a version from before there were records
        (light / "delight.json").unlink()
    p, ran = lit(2, 1, **change)
    assert p.returncode == 0 and ran == WHOLE and "reused" not in p.stdout, p.stdout + p.stderr


def test_the_code_is_part_of_the_light_key(tmp_path, tools, monkeypatch):
    m = load_make()
    monkeypatch.setenv("MARIGOLD_MODELS", str(tools))
    monkeypatch.setenv("MARIGOLD_PY", sys.executable)
    monkeypatch.setattr(m, "versions", lambda *_: {"python": "3"})
    paint = tmp_path / "p.glb"
    paint.write_bytes(b"p")
    key = m.light_key(paint, {}, sys.executable)
    assert key and key == m.light_key(paint, {"TAME": 0.1}, sys.executable)
    for f in m.DELIGHT_CODE:
        sha = m.sha256_file
        monkeypatch.setattr(m, "sha256_file", lambda p, f=f, sha=sha: "changed" if Path(p).name == f else sha(p))
        assert m.light_key(paint, {}, sys.executable) != key, f
        monkeypatch.setattr(m, "sha256_file", sha)
    monkeypatch.setattr(m, "versions", lambda *_: None)
    assert m.light_key(paint, {}, sys.executable) is None, "packages that cannot be read: never reused"


def test_a_later_run_never_writes_into_the_version_its_light_came_from(lit):
    lit(1)
    lit(2, 1, faces=2000)
    one = lit.asset / "takes/1/work/light"
    before = {f.name: f.read_bytes() for f in one.iterdir() if f.is_file()}
    (lit.asset / "paint.glb").write_bytes(b"another paint")
    p, ran = lit(2)  # Version 2 again, now with its own light
    assert p.returncode == 0 and ran == WHOLE, p.stdout + p.stderr
    assert {f.name: f.read_bytes() for f in one.iterdir() if f.is_file()} == before
    assert (lit.asset / "takes/2/work/light/lit_off.glb").stat().st_ino != (one / "lit_off.glb").stat().st_ino


def test_running_a_version_again_keeps_its_own_light(lit, monkeypatch):
    lit(1)
    assert lit(1, None, "--start-at", "delight", "--stop-after", "delight", delight=0.9)[1] == ["finish.py"]
    monkeypatch.setenv("FAKE_PACKAGES", "2")  # delit.sh's own key does not see this one
    assert lit(1, None, "--start-at", "delight", "--stop-after", "delight")[1] == WHOLE


def test_a_failed_light_step_leaves_nothing_to_reuse(lit, monkeypatch):
    monkeypatch.setenv("FAKE_INFER_FAILS", "1")
    p, _ = lit(1)
    assert p.returncode != 0 and not (lit.asset / "takes/1/work/light/delight.json").exists()
    monkeypatch.delenv("FAKE_INFER_FAILS")
    assert lit(2, 1)[1] == WHOLE


def test_only_a_model_run_waits_for_the_lock(lit, tmp_path, monkeypatch):
    monkeypatch.setenv("PIPELINE_MODEL_LOCK", str(tmp_path / "model.lock"))
    p, _ = lit(1)
    assert "+ /usr/bin/lockf -k" in p.stdout and "delit.sh" in p.stdout
    p, ran = lit(2, 1, faces=2000)
    assert ran == ["finish.py"] and "/usr/bin/lockf" not in p.stdout
    assert any(l.startswith("+ sh ") and "delit.sh" in l for l in p.stdout.splitlines()), "the app reads the step from this line"


# a drawing made before the side views were told apart -------------------------------------------------------------------------
@pytest.mark.parametrize("old_v", (3, 5, 6, 7))
@pytest.mark.parametrize("flaws, told", [([], False), (["colour"], False), (["side"], True)])
def test_an_older_drawing_is_kept_and_an_old_side_rule_is_named(tmp_path, tools, flaws, told, old_v):
    a = gen_asset(tmp_path)
    m = load_make()
    version(a, tools, 1)
    con, gen = a / "takes/1/concept/concept.json", a / "takes/1/generate/generate.json"
    # rewrite Version 1 as the old code keyed it
    src = MAKE.read_text().replace("CONCEPT_V, GENERATE_V, DELIGHT_V = 8, 1, 1", "CONCEPT_V, GENERATE_V, DELIGHT_V = %d, 1, 1" % old_v)
    assert m.CONCEPT_V == 8 and src != MAKE.read_text()
    old = tmp_path / "bin" / "make-asset"
    old.parent.mkdir()
    old.write_text(src.replace("Path(__file__).resolve().parents[1]", f"Path({str(ROOT)!r})"))
    log = tmp_path / "log.txt"
    log.unlink()
    e = {**os.environ, "PY": str(tools / "python"), "SCULTA": str(tools / "sculta"), "FLOW_LOG": str(log), "CONCEPT_PY": str(tools / "python"),
         "TRELLIS_CLI": str(tools / "sculta"), "TRELLIS_MODELS": str(tmp_path), "PATH": f"{tools}:{os.environ['PATH']}"}
    v1 = a / "takes/1"
    p = subprocess.run([sys.executable, "-B", str(old), str(a), "--out", str(v1), "--settings", str(v1 / "settings.json"), "--stop-after", "source"],
                       env=e, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    con.write_text(json.dumps({**json.loads(con.read_text()), "flaws": flaws}))
    assert gen.is_file()
    for n in (2, 3):  # and on from there
        log.unlink()
        p, lines = version(a, tools, n, base=n - 1, relief=0.1 * n)
        assert p.returncode == 0 and steps(lines) == ["source.py"], p.stdout + p.stderr
        assert ("settled by an older rule" in p.stdout) == told
    log.unlink()
    p, lines = version(a, tools, 4, base=3, seed=99)  # a new seed draws and builds again
    assert p.returncode == 0 and steps(lines) == ["run.py", "run.py", "source.py"], p.stdout + p.stderr


def test_a_character_is_drawn_as_a_figure_and_a_late_guess_keeps_the_drawing(tmp_path, tools):
    """D73. The app's guess of the kind may come after the first make: the drawing it was made from stays until a new seed."""
    a = gen_asset(tmp_path)
    _, lines = version(a, tools, 1)
    assert steps(lines)[0] == "run.py" and "--kind" not in lines[0]
    (a / "height.json").write_text('{"metres": 2.0, "by": "guess", "kind": "character"}')
    (tmp_path / "log.txt").unlink()
    con = a / "takes/1/concept/concept.json"
    con.write_text(json.dumps({**json.loads(con.read_text()), "kind": None, "rows": [{"status": "ok", "text": "four views agree"}]}))
    p, lines = version(a, tools, 2, base=1, relief=0.2)
    assert p.returncode == 0 and steps(lines) == ["source.py"], p.stdout + p.stderr
    assert "warn  [concept] this drawing is from before a figure's sides were checked" in p.stdout and "four views agree" not in p.stdout
    (tmp_path / "log.txt").unlink()
    p, lines = version(a, tools, 3, base=2, seed=99)
    assert steps(lines) == ["run.py", "run.py", "source.py"] and lines[0].endswith("--kind character"), lines
    (tmp_path / "log.txt").unlink()
    p, lines = version(a, tools, 4, base=3, seed=99, relief=0.3)
    assert steps(lines) == ["source.py"], p.stdout + p.stderr


def test_the_real_height_reaches_only_the_exporters(tmp_path, tools):
    """D31: ASSET_DIR/height.json is read at the export steps, never by a step that makes the model."""
    a = asset(tmp_path, verify=True)
    _, plain = run(a, tools)
    (tmp_path / "log.txt").unlink()
    (a / "height.json").write_text('{"metres": 1.9, "by": "guess"}')
    p, lines = run(a, tools)
    assert p.returncode == 0, p.stdout + p.stderr
    told = [l for l in lines if l.endswith(" --height 1.9")]
    assert steps(told) == ["export_sbox.py", "export_unreal.py", "export_roblox.py", "verify.py"]
    assert [l.removesuffix(" --height 1.9") for l in lines] == plain
    # a height that cannot be read never fails a make
    (tmp_path / "log.txt").unlink()
    (a / "height.json").write_text('{"metres": "tall", "by": "you"}')
    p, lines = run(a, tools)
    assert p.returncode == 0 and lines == plain and "is not a height" in p.stdout


# ---- rings of edges where an animal bends (docs/decisions.md D68)

def test_an_animal_is_cut_again_with_rings_where_it_bends(tmp_path, tools):
    a = asset(tmp_path, kind="animal", joint_rings=1, photo=None, unspill=0)
    p, lines = run(a, tools, "--stop-after", "unwrap")
    assert p.returncode == 0, p.stdout + p.stderr
    assert steps(lines) == ["source.py", "reduce", "bends.py", "reduce", "unwrap"]
    first, second = (l for l in lines if l.startswith("sculta reduce"))
    assert second == f"{first} --rings {a}/out/maps/rings.json", "the same cut in all else"
    assert "--words thing" in lines[2]
    assert (a / "out/cut.glb").read_text() == "cut 6\n" and "1 rings of edges kept" in p.stdout


@pytest.mark.parametrize("fault,said", [({"FAKE_NO_JOINTS": "3"}, None), ({"FAKE_NO_JOINTS": "1"}, "the joints could not be read"),
                                        ({"FAKE_SIDES": "0"}, "only 0 of 1 rings"), ({"FAKE_CROSSING": "2"}, "more crossing triangles"),
                                        ({"FAKE_REACHED": "false"}, "too many triangles"),
                                        ({"FAKE_RINGS_FAIL": "1"}, "could not be made")])
def test_with_no_certain_joints_or_a_worse_cut_the_first_cut_stays(tmp_path, tools, fault, said):
    a = asset(tmp_path, kind="animal", joint_rings=1, photo=None, unspill=0)
    p, lines = run(a, tools, "--stop-after", "unwrap", **fault)
    assert p.returncode == 0, p.stdout + p.stderr
    assert (a / "out/cut.glb").read_text() == "cut 0\n" and steps(lines)[-1] == "unwrap"
    assert json.loads((a / "out/maps/reduce.json").read_text())["result"]["rings"][0]["sides"] == 0, "the report is the kept cut's"
    assert not (a / "out/maps/rings.json").exists()
    assert said is None or (said in p.stdout and "stays as it is" in p.stdout)


def test_other_kinds_and_other_fronts_are_cut_once(tmp_path, tools):
    a = asset(tmp_path, kind="vehicle", joint_rings=1, photo=None, unspill=0)
    p, lines = run(a, tools, "--stop-after", "reduce")
    assert steps(lines) == ["source.py", "reduce"] and "[rings]" not in p.stdout
    (tmp_path / "log.txt").unlink()
    p, lines = run(a, tools, "--stop-after", "reduce", "--set", "kind=animal", "--set", "front=-z")
    assert steps(lines) == ["source.py", "reduce"] and "faces +z" in p.stdout


def test_rings_are_on_for_an_animal_and_can_be_turned_off(tmp_path, tools):
    a = asset(tmp_path, kind="animal", photo=None, unspill=0)
    p, lines = run(a, tools, "--stop-after", "unwrap")
    assert steps(lines) == ["source.py", "reduce", "bends.py", "reduce", "unwrap"]
    (tmp_path / "log.txt").unlink()
    p, lines = run(a, tools, "--stop-after", "unwrap", "--set", "joint_rings=0")
    assert steps(lines) == ["source.py", "reduce", "unwrap"] and "[rings]" not in p.stdout and "--rings" not in lines[1]
