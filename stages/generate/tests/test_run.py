"""stages/generate/run.py against a fake trellis-cli: the exact commands, the cut kept on a re-run, generate.json."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image

from conftest import write_concept
import meshes

RUN = Path(__file__).resolve().parents[1] / "run.py"


def run(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(RUN), *map(str, args)], capture_output=True, text=True, env=os.environ.copy())


def views_of(call: list[str]) -> list[str]:
    return [call[i + 1] for i, a in enumerate(call) if a == "--view"]


def test_four_views_exact_commands(tmp_path, fake_cli):
    cj = write_concept(tmp_path / "concept")
    con = json.loads(cj.read_text())
    next(v for v in con["views"] if v["id"] == "right")["angle"] = 45  # a side drawn three-quarter on (D63)
    cj.write_text(json.dumps(con))
    out = tmp_path / "gen"
    p = run("--out", out, "--key", "abc", "--seed", 1418210377, "--concept", cj, "--views", "front,right,back,left")
    assert p.returncode == 0, p.stdout + p.stderr
    cut, build = fake_cli()
    assert cut[cut.index("--bg-only") - 0: cut.index("--bg-only") + 3] == ["--bg-only", "--bg-removal", "birefnet"]
    assert [Path(v).name for v in views_of(cut)] == ["front.png", "left.png", "back.png", "right.png"]
    assert cut[-2:] == ["-o", str(out / "cut" / "cut.glb")]
    flags = " ".join(build)
    assert "--seed 1418210377 --res 1024 --faces 190000 --webp off --bg-removal threshold" in flags
    assert [v.replace(str(out) + "/", "") for v in views_of(build)] == ["in/front.png:0", "in/left.png:90", "in/back.png:180", "in/right.png:270"]
    assert build[-2:] == ["-o", str(out / "source.glb")]
    assert "birefnet" not in build
    doc = json.loads((out / "generate.json").read_text())
    assert doc["key"] == "abc" and doc["seed"] == 1418210377 and doc["faces"] == 190000 and doc["res"] == 1024
    assert [(v["id"], v["azimuth"]) for v in doc["views"]] == [("front", 0), ("left", 90), ("back", 180), ("right", 270)]
    assert [v.get("angle") for v in doc["views"]] == [None, None, None, 45]  # kept for the source step, not given to the model
    assert doc["peak_bytes"] > 0 and doc["triangles"] == 768 and doc["trellis_cli_sha256"]
    assert doc["generator"] == "trellis2" and doc["command"][-1] == str(out / "source.glb")
    assert (out / "trellis.log").read_text().count("+ ") == 2
    prog = [json.loads(l[10:]) for l in p.stdout.splitlines() if l.startswith("@progress ")]
    assert prog and all(x["step"] == "generate" for x in prog) and prog[-1]["done"] == 1.0
    assert [x["done"] for x in prog] == sorted(x["done"] for x in prog)
    for v in ("front", "left", "back", "right"):
        a = np.asarray(Image.open(out / "in" / f"{v}.png"))[..., 3]
        assert set(np.unique(a)) <= {0, 255}


def test_cut_is_kept_on_a_rerun(tmp_path, fake_cli):
    cj = write_concept(tmp_path / "concept")
    out = tmp_path / "gen"
    for seed in (5, 6):
        assert run("--out", out, "--key", "k", "--seed", seed, "--concept", cj).returncode == 0
    calls = fake_cli()
    assert ["--bg-only" in c for c in calls] == [True, False, False], "BiRefNet loads once"
    assert "--seed 6" in " ".join(calls[-1])


def test_picture_with_alpha_skips_the_cut(tmp_path, fake_cli):
    pic = tmp_path / "hen.png"
    pic.write_bytes(meshes.png(meshes.fringed_square()))
    out = tmp_path / "gen"
    p = run("--out", out, "--key", "k", "--seed", 7, "--picture", pic)
    assert p.returncode == 0, p.stdout + p.stderr
    (build,) = fake_cli()
    assert views_of(build) == [f"{out}/in/front.png:0"]
    doc = json.loads((out / "generate.json").read_text())
    assert doc["views"][0]["cut"] == "own alpha" and doc["ground_from"].startswith("faint edge")


def test_opaque_picture_is_cut_with_birefnet(tmp_path, fake_cli):
    pic = tmp_path / "photo.png"
    px = np.zeros((96, 96, 3), np.uint8) + np.uint8([255, 0, 255])
    px[30:60, 30:60] = (30, 60, 200)
    Image.fromarray(px).save(pic)
    p = run("--out", tmp_path / "gen", "--key", "k", "--seed", 7, "--picture", pic)
    assert p.returncode == 0, p.stdout + p.stderr
    cut, build = fake_cli()
    assert "--bg-only" in cut and views_of(cut) == [str(pic)]
    doc = json.loads((tmp_path / "gen" / "generate.json").read_text())
    assert doc["ground"] == "#FF00FF" and doc["ground_from"] == "border median"


def test_the_painted_ground_is_used_not_the_asked_for_one(tmp_path, fake_cli):
    cj = write_concept(tmp_path / "concept")
    cj.write_text(json.dumps({**json.loads(cj.read_text()), "ground_key": {"rgb": [157, 162, 165], "tol": 96}}))
    p = run("--out", tmp_path / "gen", "--key", "k", "--seed", 3, "--concept", cj)
    assert p.returncode == 0, p.stdout + p.stderr
    assert json.loads((tmp_path / "gen" / "generate.json").read_text())["ground"] == "#9DA2A5"


def test_left_out_view_is_skipped(tmp_path, fake_cli):
    cj = write_concept(tmp_path / "concept", views=("front", "back", "left"))
    p = run("--out", tmp_path / "gen", "--key", "k", "--seed", 3, "--concept", cj)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "right is not in the sheet's views" in p.stdout
    assert [v.rsplit("/", 1)[1] for v in views_of(fake_cli()[-1])] == ["front.png:0", "left.png:90", "back.png:180"]


def test_no_front_fails(tmp_path, fake_cli):
    cj = write_concept(tmp_path / "concept", views=("back", "left"))
    p = run("--out", tmp_path / "gen", "--key", "k", "--seed", 3, "--concept", cj)
    assert p.returncode != 0 and "no front view" in p.stderr


def test_seed_zero_is_refused(tmp_path, fake_cli):
    cj = write_concept(tmp_path / "concept")
    p = run("--out", tmp_path / "gen", "--key", "k", "--seed", 0, "--concept", cj)
    assert p.returncode != 0 and "seed must be a whole number" in p.stderr and not fake_cli()


def test_trellis_failure_is_reported(tmp_path, fake_cli, monkeypatch):
    cj = write_concept(tmp_path / "concept")
    monkeypatch.setenv("FAKE_FAIL", "1")
    p = run("--out", tmp_path / "gen", "--key", "k", "--seed", 3, "--concept", cj)
    assert p.returncode != 0 and "BiRefNet cut failed" in p.stderr and "boom" in p.stderr


def test_model_lock_wraps_every_call(tmp_path, fake_cli, monkeypatch):
    cj = write_concept(tmp_path / "concept")
    monkeypatch.setenv("PIPELINE_MODEL_LOCK", str(tmp_path / "model.lock"))
    p = run("--out", tmp_path / "gen", "--key", "k", "--seed", 3, "--concept", cj)
    assert p.returncode == 0, p.stdout + p.stderr
    plus = [l for l in p.stdout.splitlines() if l.startswith("+ ")]
    assert len(plus) == 2 and all(l.startswith(f"+ /usr/bin/lockf -k {tmp_path / 'model.lock'} /usr/bin/time -l ") for l in plus)


def test_missing_tools_are_named(tmp_path, fake_cli, monkeypatch):
    cj = write_concept(tmp_path / "concept")
    monkeypatch.setenv("TRELLIS_CLI", str(tmp_path / "nope"))
    p = run("--out", tmp_path / "gen", "--key", "k", "--seed", 3, "--concept", cj)
    assert p.returncode != 0 and "bin/build-trellis" in p.stderr


def test_trellis_writes_to_a_terminal(tmp_path, fake_cli, monkeypatch):
    """trellis-cli's printf lines are block-buffered into a pipe; a pseudo-terminal makes them arrive as they happen."""
    monkeypatch.setenv("TRELLIS_TTY", str(tmp_path / "tty"))
    cj = write_concept(tmp_path / "concept")
    p = run("--out", tmp_path / "gen", "--key", "k", "--seed", 3, "--concept", cj)
    assert p.returncode == 0, p.stdout + p.stderr
    assert (tmp_path / "tty").read_text() == "True"
    log = (tmp_path / "gen" / "trellis.log").read_text()
    assert "[7/7] stage 7" in log and "\r" not in log


def test_waiting_for_the_model_lock_is_not_counted_as_work(tmp_path, fake_cli, monkeypatch):
    """The cart's generate.json said 4,049 s where trellis-cli ran 2,980 s: the rest was another model holding the lock."""
    lock = tmp_path / "model.lock"
    monkeypatch.setenv("PIPELINE_MODEL_LOCK", str(lock))
    cj = write_concept(tmp_path / "concept")
    holder = subprocess.Popen(["/usr/bin/lockf", "-k", str(lock), "/bin/sh", "-c", "echo held; read go"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline() == "held\n"

    def let_go():  # two seconds after the cut began to wait, however slow the machine is
        log = tmp_path / "gen/trellis.log"
        end = time.monotonic() + 60
        while not (log.is_file() and "lockf" in log.read_text()) and time.monotonic() < end:
            time.sleep(0.05)
        time.sleep(2)
        holder.communicate("go\n")
    release = threading.Thread(target=let_go)
    release.start()
    p = run("--out", tmp_path / "gen", "--key", "k", "--seed", 5, "--concept", cj)
    release.join()
    assert p.returncode == 0, p.stdout + p.stderr
    doc = json.loads((tmp_path / "gen/generate.json").read_text())
    assert doc["cut"]["waited_seconds"] >= 1.5, doc["cut"]
    real = [float(m) for m in re.findall(r"([\d.]+) real", (tmp_path / "gen/trellis.log").read_text())]
    assert [doc["cut"]["seconds"], doc["seconds"]] == [round(r, 1) for r in real], "seconds is the tool's own time"
    assert doc["total_seconds"] >= doc["cut"]["waited_seconds"] + doc["cut"]["seconds"] + doc["seconds"] - 0.5


def test_without_a_lock_nothing_waits(tmp_path, fake_cli):
    cj = write_concept(tmp_path / "concept")
    p = run("--out", tmp_path / "gen", "--key", "k", "--seed", 5, "--concept", cj)
    doc = json.loads((tmp_path / "gen/generate.json").read_text())
    assert p.returncode == 0 and doc["waited_seconds"] == 0 and doc["cut"]["waited_seconds"] == 0 and "waiting" not in p.stdout
