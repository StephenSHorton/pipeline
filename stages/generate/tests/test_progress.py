"""What a screen is told while trellis-cli runs: lines recorded from real makes on the M5 Max (recorded/, paths and
statistics removed) through the same code that reads the tool."""
from __future__ import annotations

import fcntl
import json
import os
import pty
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from conftest import write_concept
import run as generate
from trellis_progress import Build, Cut, Progress, busy, past, spread

HERE = Path(__file__).resolve().parent
RECORDED = HERE / "recorded"


class Screen:
    def __init__(self, usual=None):
        self.now, self.said = 1000.0, []
        self.p = Progress(usual, clock=lambda: self.now, out=lambda l: self.said.append(json.loads(l.removeprefix("@progress "))))

    def play(self, reader, name: str, seconds: float = 1.0) -> list[dict]:
        reader.start()
        for line in (RECORDED / name).read_text().splitlines():
            self.now += seconds
            reader.feed(line)
        return self.said

    @property
    def done(self) -> list[float]:
        return [d["done"] for d in self.said]


def test_the_cut_says_which_drawing_it_is_on():
    s = Screen({"cut": [700, 1100]})
    said = s.play(Cut(s.p, 0.0, 0.08, 4), "cut-4-views.txt")
    views = [(d["what"], d["done"]) for d in said if "drawing" in d["what"] and " of " in d["what"]]
    assert views == [("Cutting out drawing 1 of 4", 0.0), ("Cutting out drawing 2 of 4", 0.02),
                     ("Cutting out drawing 3 of 4", 0.04), ("Cutting out drawing 4 of 4", 0.06)]
    assert s.done == sorted(s.done) and said[-1]["what"] == "Saving the cut-out drawings" and said[-1]["done"] == 0.08
    assert all(d["part"] == "cut" and d["started"] == 1000.0 and d["usual"] == [700, 1100] for d in said), "one clock for the whole cut"
    assert "reports nothing" in said[2]["note"] and "loads the model" in said[1]["note"] and "loads" not in said[2]["note"]


def test_one_picture_is_not_called_a_drawing():
    s = Screen()
    said = s.play(Cut(s.p, 0.0, 0.08, 1), "cut-1-picture.txt")
    said = s.play(Build(s.p, 0.1, 1.0, 1), "build-1-picture.txt")
    assert "Cutting out the picture" in [d["what"] for d in said]
    assert not [d for d in said if "drawing" in d["what"] + d.get("note", "")]
    assert s.done == sorted(s.done) and s.done[-1] > 0.95


def test_a_cut_that_runs_out_of_graphics_memory_says_it_goes_on_slower():
    s = Screen()  # the tool's own words (trellis_cli.cpp); no make here has met them
    c = Cut(s.p, 0.0, 0.08, 4)
    for line in ["[1/6] preprocess view 1/4 /a.png (BiRefNet bg removal, 1024 cascade)", "[1/6] preprocess view 2/4 /b.png (BiRefNet bg removal, 1024 cascade)",
                 "      -> retrying BiRefNet on the CPU backend (same matte, slower)"]:
        c.feed(line)
    assert s.said[-1]["what"] == "Cutting out drawing 2 of 4 the slower way" and s.said[-1]["done"] == 0.02


@pytest.mark.parametrize("name,views", [("build-4-views.txt", 4), ("build-1-picture.txt", 1)])
def test_the_build_moves_with_every_step_it_counts(name, views):
    s = Screen()
    said = s.play(Build(s.p, 0.1, 1.0, views), name)
    assert s.done == sorted(s.done) and 0.1 <= s.done[0] and s.done[-1] < 1.0
    assert list(dict.fromkeys(d["part"] for d in said)) == ["ready", "study", "rough", "shape", "fine", "mesh", "paint", "finish"]
    for part in ("rough", "shape", "fine", "paint"):
        steps = [d for d in said if d["part"] == part and "step" in d["what"]]
        assert [re.search(r"step (\d+) of 12$", d["what"]).group(1) for d in steps] == [str(k) for k in range(1, 13)], part
        assert len({d["done"] for d in steps}) == 12, f"{part}: every step moves the number"
        assert len({d["started"] for d in said if d["part"] == part}) == 1
    assert not [d for d in said if "Cutting" in d["what"]], "the build's own preprocess lines are no cut"
    finish = [d["what"] for d in said if d["part"] == "finish"]
    assert finish == ["Tidying the mesh", "Closing holes in the mesh", "Rebuilding the surface", "Clearing away loose bits",
                      "Reducing the triangles", "Laying the colours onto the mesh", "Saving the model"]
    assert len({d["started"] for d in said}) == 8 and all("usual" not in d for d in said)


def test_the_build_stops_saying_it_waits_once_it_runs():
    s = Screen()
    b = Build(s.p, 0.1, 1.0, 4)
    s.p.say(0.0, "Waiting for another model run to finish", "wait")
    s.now += 30
    b.feed("[1/6] preprocess view 1/4 /out/front.png (1024 cascade)")
    assert s.said[-1]["part"] == "ready" and s.said[-1]["started"] == 1030.0 and s.p.seconds == {"wait": 30.0}


def test_the_number_stands_still_when_the_tool_says_nothing_new():
    s = Screen()
    b = Build(s.p, 0.1, 1.0, 4)
    b.feed("[5/7] FlexiDualGrid shape decode -> mesh @res1024")
    n = len(s.said)
    for line in ["      [c2s-subdiv-stream] blocks.1.16 N=79582 chunks=2x65536", "ggml_metal: something", "      [stats] x"] * 5:
        s.now += 60
        b.feed(line)
    assert len(s.said) == n and "reports nothing" in s.said[-1]["note"]


def test_one_pass_at_512_is_the_fine_shape():
    s = Screen()
    b = Build(s.p, 0.1, 1.0, 4)
    for line in ["[4/7] shape SLAT flow (512)", "      [flow] [....................]  0/12    0.0s  starting    ", "      [flow] [####################] 12/12    9.2s  ~0s left    ",
                 "[5/7] FlexiDualGrid shape decode -> mesh @res512"]:
        b.feed(line)
    assert [d["part"] for d in s.said] == ["fine", "fine", "fine", "mesh"] and s.done == sorted(s.done)


def test_a_step_is_told_when_it_is_drawn_not_one_step_later(monkeypatch):
    """trellis-cli redraws its counter in place and ends it only with the next redraw: one step, up to 110 s, later."""
    master, slave = pty.openpty()
    got = []

    def read():
        for line, whole in generate.pty_lines(master):
            got.append((line.strip(), whole))
    t = threading.Thread(target=read)
    t.start()

    def until(text: str, whole: bool) -> None:
        end = time.monotonic() + 20
        while not any(text in l and w == whole for l, w in got):
            assert time.monotonic() < end, got
            time.sleep(0.01)
    os.write(slave, b"[3/6] sparse-structure flow + decode\n\r      [flow] [#...................]  1/12    9.5s  ~105s left  ")
    until("1/12", False)
    os.write(slave, b"\r      [flow] [###.................]  2/12   19.1s  ~95s left   ")
    until("1/12", True)
    until("2/12", False)
    os.close(slave)
    t.join(20)
    assert not t.is_alive() and [l for l, w in got if w][0].startswith("[3/6]") and got[-1][0].endswith("~95s left") and got[-1][1]


def test_busy_only_while_someone_holds_the_lock(tmp_path):
    lock = tmp_path / "model.lock"
    assert not busy(None) and not busy(str(lock))
    lock.touch()
    assert not busy(str(lock))
    with open(lock) as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert busy(str(lock))
    assert not busy(str(lock))


def test_waiting_for_the_lock_is_said_and_the_cut_is_not_on_the_clock(tmp_path, fake_cli, monkeypatch):
    lock = tmp_path / "model.lock"
    monkeypatch.setenv("PIPELINE_MODEL_LOCK", str(lock))
    cj = write_concept(tmp_path / "concept")
    holder = subprocess.Popen(["/usr/bin/lockf", "-k", str(lock), "/bin/sh", "-c", "echo held; read go"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline() == "held\n"
    p = subprocess.Popen([sys.executable, "-B", str(HERE.parent / "run.py"), "--out", str(tmp_path / "gen"), "--key", "k", "--seed", "5", "--concept", str(cj)],
                         stdout=subprocess.PIPE, text=True)
    said = []
    for line in p.stdout:
        if line.startswith("@progress "):
            said.append(json.loads(line[10:]))
            if said[-1].get("part") == "wait":
                time.sleep(1)
                holder.communicate("go\n")
    assert p.wait() == 0
    cut = next(d for d in said if d["part"] == "cut")
    assert said[0]["what"] == "Waiting for another model run to finish" and said[0]["done"] == 0.0
    assert cut["what"] == "Cutting out drawing 1 of 4" and cut["started"] - said[0]["started"] >= 1
    assert json.loads((tmp_path / "gen/generate.json").read_text())["part_seconds"]["wait"] >= 1


def record(folder: Path, seconds: float, sha="s", views=4, waited=0.0, log="", **more) -> None:
    folder.mkdir(parents=True)
    (folder / "generate.json").write_text(json.dumps({
        "views": [{"id": str(i), "cut": "birefnet"} for i in range(views)], "res": 1024, "faces": 190000, "trellis_cli_sha256": sha,
        "cut": {"seconds": seconds, "waited_seconds": waited, "command": ["/usr/bin/time", "-l", "/x/trellis-cli", "--bg-only", "--view", "/a.png"]}, **more}))
    if log:
        (folder / "trellis.log").write_text(log)


def test_the_usual_range_comes_from_like_for_like_makes_on_this_mac(tmp_path):
    out = tmp_path / "set/pig/takes/1/generate"
    cmd = ["/y/trellis-cli", "--bg-only", "--view", "/b.png"]

    def ask(sha="s", cut=cmd, n=4):
        return past(out, sha, cut, n, n, 1024, 190000)
    passes = "".join(f"      [flow] 12 steps, 56 forwards, 4 views, {s}s\n" for s in (110.0, 50.0, 300.0, 200.0))
    record(tmp_path / "set/hen/takes/1/generate", 700.2, part_seconds={"rough": 120.0, "mesh": 30.0})
    record(tmp_path / "set/hen/takes/2/generate", 700.2, part_seconds={"rough": 120.0, "mesh": 30.0})  # the same mesh, reused
    record(tmp_path / "set/hen/takes/3/generate", 4000, waited=None, log="[bg-only] done (900.0s)\n" + passes)  # an old record: its seconds hold a wait
    assert ask() == {}, "two runs are no range"
    record(tmp_path / "set/cart/takes/1/generate", 1000, part_seconds={"rough": 140.0})
    (tmp_path / "set/cart/takes/2/generate").mkdir(parents=True)
    (tmp_path / "set/cart/takes/2/generate/generate.json").write_text("{half")
    assert ask() == {"cut": [700, 1000], "rough": [110, 140]}
    assert "cut" not in ask(sha="a newer tool") and "cut" not in ask(cut=cmd + ["--fast"]) and ask(n=1) == {}
    assert past(tmp_path / "gen", "s", cmd, 4, 4, 1024, 190000) == {}


def test_spread_leaves_the_odd_ones_out_once_there_are_five():
    assert spread([5, 9]) is None and spread([9, 5, 7]) == [5, 9] and spread([739, 1044, 3210, 973, 720]) == [739, 1044]
