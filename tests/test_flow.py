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
for a; do [ "$prev" = --out ] && out=$a; [ "$prev" = --key ] && key=$a; [ "$prev" = --report ] && report=$a; prev=$a; done
case "$*" in
  *concept/run.py*) mkdir -p "$out"; echo x > "$out/sheet.png"; echo '{"key": "'"$key"'", "views": []}' > "$out/concept.json";;
  *generate/run.py*) mkdir -p "$out"; echo x > "$out/source.glb"; echo '{"key": "'"$key"'", "files": ["source.glb"]}' > "$out/generate.json";;
  *source.py*) echo '{}' > "$report"; case "$*" in *--ground*) mkdir -p "$out"; echo x > "$out/shape.glb"; echo x > "$out/paint.glb";; esac;;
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
    assert "--max-faces 200000 --flat-ratio 0.02 --sheet-share 0.03" in l and "--generated" not in l and "--ground" not in l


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
    assert steps(lines) == ["run.py", "run.py", "source.py", "reduce"]
    out = a / "out"
    con, gen, src, red = lines
    assert "concept/run.py" in con and f"--out {out}/concept --key " in con
    assert "--seed 1418210377 --size 1152 --background #C8C8C8 --redraws 1 --prompt a hen" in con
    assert f"--reference {a}/reference.png --brief-file {tmp_path}/set.json" in con
    assert "generate/run.py" in gen and "--seed 1418210377 --faces 190000 --res 1024" in gen
    assert f"--concept {out}/concept/concept.json --views front,right,back,left" in gen
    assert f"--shape {out}/generate/source.glb --paint {out}/generate/source.glb" in src and "--generated --ground" in src
    assert f"--views {out}/generate/generate.json --front=+z" in src
    assert f"--in {out}/source/shape.glb" in red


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


def test_reused_steps_say_their_warnings_again(tmp_path, tools):
    a = gen_asset(tmp_path)
    version(a, tools, 1)
    con, gen = a / "takes/1/concept/concept.json", a / "takes/1/generate/generate.json"
    for f, rows in ((con, [{"status": "note", "text": "quiet"}, {"status": "warn", "text": "side: they disagree"}]),
                    (gen, [{"status": "warn", "tag": "clean", "text": "front: fringe"}, {"status": "ok", "tag": "generate", "text": "built"}])):
        f.write_text(json.dumps({**json.loads(f.read_text()), "rows": rows}))
    p, _ = version(a, tools, 2, base=1, relief=0.8)
    said = [l for l in p.stdout.splitlines() if l.split()[:1] and l.split()[0] in ("ok", "warn", "note", "FAIL")]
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


# a drawing made before the side views were told apart -------------------------------------------------------------------------
@pytest.mark.parametrize("flaws, ran", [([], ["source.py"]), (["colour"], ["source.py"]), (["side"], ["run.py", "run.py", "source.py"])])
def test_a_version_3_drawing_is_kept_unless_its_sides_disagreed(tmp_path, tools, flaws, ran):
    a = gen_asset(tmp_path)
    m = load_make()
    version(a, tools, 1)
    con, gen = a / "takes/1/concept/concept.json", a / "takes/1/generate/generate.json"
    # rewrite Version 1 as the old code keyed it
    src = MAKE.read_text().replace("CONCEPT_V, GENERATE_V = 4, 1", "CONCEPT_V, GENERATE_V = 3, 1")
    assert m.CONCEPT_V == 4 and src != MAKE.read_text()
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
        assert p.returncode == 0 and steps(lines) == (ran if n == 2 else ["source.py"]), p.stdout + p.stderr
