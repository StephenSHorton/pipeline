#!/usr/bin/env python3
"""Pictures of an Unreal export, drawn headlessly by Jolteon through stages/judge/hens.py's scene helpers (set PIPELINE_JOLTEON).

    render.py UNREAL_DIR --out DIR --judge judge.json

Builds a glTF back from the export (check_unreal.py's round trip: green flipped back, ORM split back, the turn undone)
and draws it next to the master from the same cameras and lights, plus a difference row. The pictures show the files
are the same look; they do NOT show what Unreal will draw (its lighting, its sampler, its tangents).
Writes only into --out.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
JUDGE = HERE.parents[1] / "judge"
sys.path[:0] = [str(HERE), str(JUDGE)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--judge", type=Path, required=True, help="the asset's judge settings (camera target and distance), e.g. examples/hen/judge.json")
    a = ap.parse_args(argv)
    out = a.out.resolve()
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)

    import check_unreal
    import hens  # the judge's scene helpers; its work folder is pointed at ours
    hens.W = work
    hens.load(a.judge)

    man = json.loads((a.folder / "manifest.json").read_text())
    master = a.folder.resolve().parent / man["from"]["master"]
    rt = work / "roundtrip.glb"
    rows = check_unreal.check(a.folder, master, rt)
    if rows.failed:
        print("check_unreal failed:", rows.failed, file=sys.stderr)
        return 1
    w = hens.Worker()
    shots = [(2.2, [hens.sun(40, 45, 2.6, (1., .93, .8))]), (0.6, [hens.sun(-60, 20, 1.5, (.7, .8, 1.))]),
             (4.0, [hens.sun(170, 35, 2.2, (.85, .95, 1.))]), (2.2, hens.RIG3.split("\n")[1:])]
    tiles = [[], [], []]
    for th, lights in shots:
        lit = "\n".join([hens.ENV] + lights)
        A = w.draw(hens.scene(master, hens.cam(th), lit), work / "a.png")
        B = w.draw(hens.scene(rt, hens.cam(th), lit), work / "b.png")
        d = np.abs(np.asarray(A, int) - np.asarray(B, int)).max(-1)
        tiles[0].append(A)
        tiles[1].append(B)
        tiles[2].append(Image.fromarray(np.clip(d * 8, 0, 255).astype(np.uint8)).convert("RGB"))
        print(f"camera {th:.1f}: max pixel difference {d.max()}, pixels differing {int((d > 0).sum())}")
    hens.sheet(tiles, ["key light", "low cool light", "back light", "three lights"],
               ["master.glb", "Unreal export\n(rebuilt)", "difference\nx8"], out / "unreal_vs_master.png")
    w.p.stdin.close()
    w.p.wait()
    print(out / "unreal_vs_master.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
