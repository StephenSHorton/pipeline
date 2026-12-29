#!/usr/bin/env python3
"""Generate: the drawn views (or one picture) to a dense textured mesh with trellis.cpp (docs/generator.md 7.5).

    run.py --out OUT/generate --key KEY --seed N [--faces 190000] [--res 1024]
           (--concept OUT/concept/concept.json [--views front,right,back,left] | --picture PATH)

Environment: TRELLIS_CLI (the trellis-cli binary, bin/build-trellis), TRELLIS_MODELS (folder with the GGUF set),
optional PIPELINE_MODEL_LOCK (every trellis-cli call runs under `/usr/bin/lockf -k` on it: one model at a time).

In order:
  1. Cut: one trellis-cli call with BiRefNet only (--bg-only --bg-removal birefnet) for every view that has no real
     alpha (more than 1% of its pixels below 255). BiRefNet is the only background remover (D22). A cut whose inputs
     have not changed since the last run in this folder is kept (cut/cut.json), so a re-run does not load BiRefNet.
  2. Clean: stages/generate/clean.py on each view -> in/<view>.png (hard alpha, edge colours, key lean).
  3. Build: one trellis-cli call, every view with its azimuth, --seed (trellis.cpp picks a random seed for 0, whatever
     --help says), --faces (sculta imports at most 200,000), --webp off, --bg-removal threshold (keeps each view's
     own alpha, so BiRefNet does not load again) -> source.glb.
  4. generate.json and trellis.log.

View to azimuth: front 0, left 90, back 180, right 270. trellis.cpp's az 90 puts the camera at +X, the object's own
LEFT side when it faces +Z; the sheet's `right` panel shows the subject's own right side, so it is az 270. Run on the
Mac 2026-12-13: the proof's first hen came out along Z, head at +Z, as this mapping says; the second (another seed and
sheet) a quarter turn off, cause not found. The source step turns such a mesh back by its outline (facing.py).
Numbers only, never trellis.cpp's view names (its `right` is 90).
"""
from __future__ import annotations

import argparse
import json
import os
import pty
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import clean as cleaning  # noqa: E402
from models import sha256_file, trellis_files  # noqa: E402
from trellis_progress import FRAME, Build, Cut, Progress, busy, past  # noqa: E402

AZIMUTH = {"front": 0, "left": 90, "back": 180, "right": 270}
ORDER = ["front", "left", "back", "right"]
VERSION = 1


ROWS: list[dict] = []  # every check line printed, kept in generate.json: make-asset prints them again on reuse


def check(status: str, tag: str, text: str) -> None:
    ROWS.append({"status": status, "tag": tag, "text": text})
    print(f"  {status:<5} [{tag}] {text}", flush=True)


def has_alpha(path: Path) -> bool:
    im = Image.open(path)
    if "A" not in im.getbands() and "transparency" not in im.info:
        return False
    a = np.asarray(im.convert("RGBA"))[..., 3]
    return float((a < 255).mean()) > 0.01


def wrapped(cmd: list[str]) -> list[str]:
    """/usr/bin/lockf -k LOCK /usr/bin/time -l CMD: time starts once the lock is held, so its "real" line is the work alone."""
    timed = (["/usr/bin/time", "-l"] if Path("/usr/bin/time").exists() else []) + cmd
    lock = os.environ.get("PIPELINE_MODEL_LOCK")
    return (["/usr/bin/lockf", "-k", lock] if lock else []) + timed


def pty_lines(fd: int):
    """(line, whole) read from a pseudo-terminal until the child closes it (\\r and \\n both end a line). trellis-cli
    redraws a pass's counter as "\\r... 3/12 ..." and ends it only with the next redraw, up to 110 s later, so what stands
    unended is given too, with whole False."""
    buf = b""
    while True:
        try:
            chunk = os.read(fd, 65536)
        except OSError:  # EIO: the child side is closed
            chunk = b""
        if not chunk:
            break
        buf += chunk
        *done, buf = re.split(rb"\r\n|\r|\n", buf)
        for l in done:
            if l.strip():
                yield l.decode("utf-8", "replace"), True
        if buf.strip():
            yield buf.decode("utf-8", "replace"), False
    os.close(fd)
    if buf.strip():
        yield buf.decode("utf-8", "replace"), True


def run_tool(cmd: list[str], log, said: Progress, reader) -> dict:
    """Run one trellis-cli call, every line into the log and to `reader` (trellis_progress.py), which says how far it is.
    "seconds" is the tool's own run; "waited_seconds" is what passed before it got the model lock (another make, or
    another app's). The cart's record said 4,049 s for a build of 2,980 s, the rest spent waiting."""
    full = wrapped(cmd)
    print("+ " + " ".join(full), flush=True)
    log.write("+ " + " ".join(full) + "\n")
    log.flush()  # so the log says what it waits for while another run holds the lock
    if busy(os.environ.get("PIPELINE_MODEL_LOCK")):
        said.say(0.0, "Waiting for another model run to finish", "wait", "This starts by itself as soon as the other one is done.")
    else:
        reader.start()
    t0 = time.monotonic()
    # trellis-cli's printf output is block-buffered into a pipe (measured: nothing arrived until it exited), so it
    # writes to a pseudo-terminal and its stage lines arrive as they happen.
    master, slave = pty.openpty()
    p = subprocess.Popen(full, stdin=subprocess.DEVNULL, stdout=slave, stderr=slave, close_fds=True)
    os.close(slave)
    peak = rss = real = None
    for line, whole in pty_lines(master):
        if not whole:
            if FRAME.search(line):
                reader.feed(line)
            continue
        log.write(line + "\n")
        log.flush()  # the log is what there is to look at while it runs
        reader.feed(line)
        m = re.match(r"^\s*(\d+)\s+peak memory footprint", line)
        if m:
            peak = int(m.group(1))
        m = re.match(r"^\s*(\d+)\s+maximum resident set size", line)
        if m:
            rss = int(m.group(1))
        m = re.match(r"^\s*([\d.]+) real\s+[\d.]+ user\s", line)
        if m:
            real = float(m.group(1))
    code = p.wait()
    log.flush()
    took = time.monotonic() - t0
    if not os.environ.get("PIPELINE_MODEL_LOCK"):
        waited = 0.0
    elif real is None:  # no /usr/bin/time, or it was killed: wait and work cannot be told apart
        waited = None
    else:
        waited = round(max(0.0, took - real), 1)
    return {"code": code, "seconds": round(took if real is None else real, 1), "waited_seconds": waited, "peak_bytes": peak if peak is not None else rss, "command": full}


def tail(log_path: Path, n: int = 6) -> str:
    stats = re.compile(r"^\s*(\d+\s+[a-z ]+|[\d.]+ real\s.*)$")  # /usr/bin/time -l's numbers
    lines = [l for l in log_path.read_text(errors="replace").splitlines()
             if l.strip() and not l.startswith(("ggml_", "+ ")) and not stats.match(l)]
    return " | ".join(lines[-n:])


def views_from_concept(path: Path, wanted: list[str]) -> tuple[list[dict], tuple | None]:
    doc = json.loads(path.read_text())
    base = path.parent
    have = {v["id"]: v for v in doc.get("views", [])}
    out = []
    for vid in wanted:
        if vid not in AZIMUTH:
            raise SystemExit(f"generate: unknown view {vid!r} (front, right, back, left)")
        if vid not in have:
            print(f"  note  [generate] {vid} is not in the sheet's views (left out by concept)", flush=True)
            continue
        out.append({"id": vid, "src": (base / have[vid]["file"]).resolve(), "angle": have[vid].get("angle")})
    # the grey the model really painted, not the one it was asked for (a cart's sheet came back 45 levels darker, and its
    # chalky paint was then reported as ground left on the edge)
    key, bg = (doc.get("ground_key") or {}).get("rgb"), doc.get("background")
    return out, (tuple(int(v) for v in key) if key else cleaning.parse_colour(bg) if bg else None)


def triangles(glb: Path) -> int | None:
    try:
        sys.path.insert(0, str(HERE.parent / "export" / "master"))
        from glb import GLB

        g = GLB.load(glb)
        return sum(g.J["accessors"][p["indices"]]["count"] // 3 for m in g.J["meshes"] for p in m["primitives"] if "indices" in p)
    except Exception:  # noqa: BLE001  a count for the record only; source.py checks the file properly
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--faces", type=int, default=190000)
    ap.add_argument("--res", type=int, default=1024)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--concept", type=Path)
    src.add_argument("--picture", type=Path)
    ap.add_argument("--views", default="front,right,back,left")
    a = ap.parse_args(argv)

    if not 1 <= a.seed <= 2147483647:
        raise SystemExit("seed must be a whole number from 1 to 2147483647")
    cli, models = os.environ.get("TRELLIS_CLI"), os.environ.get("TRELLIS_MODELS")
    if not cli or not Path(cli).is_file():
        raise SystemExit(f"no trellis-cli at {cli!r}: run bin/build-trellis and set TRELLIS_CLI")
    if not models or not Path(models).is_dir():
        raise SystemExit(f"no trellis.cpp models folder at {models!r}: set TRELLIS_MODELS")

    ROWS.clear()
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    for f in out.rglob("*"):  # a folder reused from an older version is hard links: never write through them
        if f.is_file() and not f.is_symlink() and f.stat().st_nlink > 1:
            tmp = f.with_name(f.name + ".detach")
            shutil.copy2(f, tmp)
            os.replace(tmp, f)
    if a.concept:
        views, ground = views_from_concept(a.concept.resolve(), [v.strip() for v in a.views.split(",") if v.strip()])
        ground_from = "sheet background"
    else:
        pic = a.picture.resolve()
        if not pic.is_file():
            raise SystemExit(f"no picture: {pic}")
        views = [{"id": "front", "src": pic}]
        ground, ground_from = cleaning.ground_of(cleaning.load_rgba(pic))
    views.sort(key=lambda v: ORDER.index(v["id"]))
    if not views or views[0]["id"] != "front":
        raise SystemExit("generate: no front view to build from")
    for v in views:
        if ":" in str(v["src"]) or ":" in str(out):
            raise SystemExit(f"a path with ':' cannot be passed to trellis-cli --view: {v['src']}")

    log_path = out / "trellis.log"
    log = open(log_path, "w")
    t_all = time.monotonic()

    # 1. cut ---------------------------------------------------------------------------------------------------------
    cut_dir = out / "cut"
    need = [v for v in views if not has_alpha(v["src"])]
    for v in views:
        v["premultiplied"] = v in need
        v["cut"] = v["src"]
    cut_run = None
    cli_sha = sha256_file(cli)
    cut_cmd = [cli, "--models", models, "--bg-only", "--bg-removal", "birefnet"]
    for v in need:
        cut_cmd += ["--view", str(v["src"])]
    cut_cmd += ["-o", str(cut_dir / "cut.glb")]
    said = Progress(past(out, cli_sha, cut_cmd if need else None, len(need), len(views), a.res, a.faces))
    if need:
        want = {"views": [[v["id"], sha256_file(v["src"])] for v in need], "cli": cli_sha}
        rec = cut_dir / "cut.json"
        files = [cut_dir / ("cut_cutout.png" if i == 0 else f"cut_cutout_v{i}.png") for i in range(len(need))]
        if rec.is_file() and json.loads(rec.read_text()).get("inputs") == want and all(f.is_file() for f in files):
            print(f"  note  [generate] cut kept from the last run in this folder ({len(need)} view(s))", flush=True)
            cut_run = json.loads(rec.read_text()).get("run")
        else:
            shutil.rmtree(cut_dir, ignore_errors=True)
            cut_dir.mkdir(parents=True)
            cut_run = run_tool(cut_cmd, log, said, Cut(said, 0.0, 0.08, len(need)))
            if cut_run["code"] or not all(f.is_file() for f in files):
                log.close()
                raise SystemExit(f"generate: the BiRefNet cut failed ({cut_run['code']}): {tail(log_path)}")
            rec.write_text(json.dumps({"inputs": want, "run": {k: cut_run[k] for k in ("seconds", "waited_seconds", "peak_bytes", "command")}}, indent=2))
        for v, f in zip(need, files):
            v["cut"] = f

    # 2. clean -------------------------------------------------------------------------------------------------------
    said.say(0.08, "Cleaning the cut edges", "clean")
    (out / "in").mkdir(exist_ok=True)
    cleaned = []
    for v in views:
        img, info = cleaning.clean(cleaning.load_rgba(v["cut"]), ground, v["premultiplied"])
        dst = out / "in" / f"{v['id']}.png"
        Image.fromarray(img, "RGBA").save(dst)
        if info["warn"]:
            check("warn", "clean", f"{v['id']}: {info['warn']}")
        cleaned.append({"id": v["id"], "file": f"in/{v['id']}.png", "azimuth": AZIMUTH[v["id"]], "clean": info,
                        "cut": "birefnet" if v["premultiplied"] else "own alpha", **({"angle": v["angle"]} if v.get("angle") is not None else {})})
        if not info["opaque"]:
            log.close()
            raise SystemExit(f"generate: nothing left of the {v['id']} view after the cut")
    print(f"  note  [clean] ground {cleaning.hex_colour(ground) if ground else 'unknown'} ({ground_from}); "
          + ", ".join(f"{c['id']}: {c['clean']['edge_fixed']} edge px, {c['clean']['lean']['pixels']} leaned" for c in cleaned), flush=True)

    # 3. build -------------------------------------------------------------------------------------------------------
    glb = out / "source.glb"
    glb.unlink(missing_ok=True)
    cmd = [cli, "--models", models, "--seed", str(a.seed), "--res", str(a.res), "--faces", str(a.faces), "--webp", "off",
           "--bg-removal", "threshold"]
    for c in cleaned:
        cmd += ["--view", f"{out / c['file']}:{c['azimuth']}"]
    cmd += ["-o", str(glb)]
    build = run_tool(cmd, log, said, Build(said, 0.1, 1.0, len(cleaned)))
    log.close()
    if build["code"] or not glb.is_file():
        raise SystemExit(f"generate: trellis-cli failed ({build['code']}): {tail(log_path)}")

    said.end("Built the 3D shape")
    n = triangles(glb)
    check("ok", "generate", (f"built {n:,} triangles from {len(cleaned)} view(s)" if n is not None else "built source.glb") + f" in {build['seconds']:.0f} s"
          + (f", after waiting {build['waited_seconds']:.0f} s for another model run" if (build["waited_seconds"] or 0) >= 1 else ""))
    doc = {"version": VERSION, "key": a.key, "generator": "trellis2", "seed": a.seed, "faces": a.faces, "res": a.res,
           "views": [{k: c[k] for k in ("id", "file", "azimuth", "angle", "cut", "clean") if k in c} for c in cleaned],
           "ground": cleaning.hex_colour(ground) if ground else None, "ground_from": ground_from,
           "input": str(a.concept) if a.concept else str(a.picture),
           "command": build["command"], "seconds": build["seconds"], "waited_seconds": build["waited_seconds"], "peak_bytes": build["peak_bytes"],
           "cut": cut_run, "part_seconds": said.seconds, "total_seconds": round(time.monotonic() - t_all, 1), "triangles": n,
           "trellis_cli_sha256": cli_sha, "models": trellis_files(models),
           "files": ["source.glb"] + [c["file"] for c in cleaned], "rows": ROWS}
    (out / "generate.json").write_text(json.dumps(doc, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
