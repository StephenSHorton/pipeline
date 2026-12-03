#!/usr/bin/env python3
"""A Forma blockout that guides the concept drawing: grey primitives for an asset's build and pose, drawn from.

Forma makes no living things (scripts/forma_build.py crafts parts beside an AI mesh), but a minute of boxes and spheres
says what words cannot: a long, low body; a head this big; legs this short. The blockout is rendered, and the render
is the picture the four-view draw is made from (POST /2d/draw {"guide": "blockout", "prompt": ...}); the words give
the subject's look. The drawn views then shape the 3D model as usual.

    python scripts/blockout.py --stem pig --script pig.forma [--note "..."]

writes out/<stem>/blockout/:

    blockout.forma  the script
    blockout.glb    every part (forma eval --scene)
    render.png      forma's render: front, right, top and three-quarter panes (F, R, T, ISO)
    guide.png       the three-quarter pane alone, cropped to the blockout and squared: the draw's reference picture
    blockout.json   forma's report on each part and the guide's crop

A draw from the blockout adds dressed.png: the blockout as one picture of the real subject, which the four views are
then drawn from (the edit model copies a grey render as it is when asked for the views straight from it).

and saves them as a take of the concept stage (scripts/flow.py): the blockout belongs to the concept, so the concept
take drawn from it carries the blockout it was drawn from, and stepping back to an older concept brings its blockout
back with it. A script that fails writes nothing and answers with forma's own words.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image

import flow
from factory_env import check_stem, stem_dir
from forma_build import forma_bin, has_forma

FOLDER = "blockout"
SCRIPT = "blockout.forma"
GLB = "blockout.glb"
RENDER = "render.png"
GUIDE = "guide.png"
REPORT = "blockout.json"
DRESSED = "dressed.png"  # written by the draw (flat2d.optional.dress_blockout), not here
RENDER_SIZE = 1600  # forma's render is a 2x2 grid: 800 px a pane
GUIDE_SIZE = 1024
TIMEOUT_S = 120
# forma's render: [F, R] over [T, ISO], each pane labelled in its top-left corner. The label is kept out of the crop:
# a photo draw copies writing it sees.
ISO_PANE = (1, 1)
LABEL = 0.08  # the top and left share of a pane the label may sit in
INK = 40  # how far from the pane's own background a pixel must be to count as the blockout


class BlockoutError(ValueError):
    pass


def ink_box(pane: Image.Image) -> tuple[int, int, int, int] | None:
    """The blockout's box in one pane of forma's render: pixels unlike the pane's background (its bottom-right
    corner), outside the label corner. None when the pane is empty."""
    rgb = pane.convert("RGB")
    w, h = rgb.size
    bg = rgb.getpixel((w - 2, h - 2))
    lx, ly = int(w * LABEL * 2), int(h * LABEL)
    px = rgb.load()
    xs, ys = [], []
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            if x < lx and y < ly:
                continue
            p = px[x, y]
            if max(abs(p[0] - bg[0]), abs(p[1] - bg[1]), abs(p[2] - bg[2])) > INK:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def guide_from_render(render: Path, out: Path, size: int = GUIDE_SIZE) -> dict[str, Any]:
    """Crop the three-quarter pane to the blockout, with a margin, on a square of the pane's background."""
    grid = Image.open(render).convert("RGB")
    pw, ph = grid.width // 2, grid.height // 2
    col, row = ISO_PANE
    pane = grid.crop((col * pw, row * ph, (col + 1) * pw, (row + 1) * ph))
    box = ink_box(pane)
    if box is None:
        raise BlockoutError("the blockout's render is empty")
    x0, y0, x1, y1 = box
    side = int(max(x1 - x0, y1 - y0) * 1.25)
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    bg = pane.getpixel((pw - 2, ph - 2))
    square = Image.new("RGB", (side, side), bg)
    crop = pane.crop((max(0, x0 - 4), max(0, y0 - 4), min(pw, x1 + 4), min(ph, y1 + 4)))
    square.paste(crop, (side // 2 - (cx - max(0, x0 - 4)), side // 2 - (cy - max(0, y0 - 4))))
    square.resize((size, size), Image.LANCZOS).save(out)
    return {"pane": "iso", "box": list(box), "size": size}


def run_forma(root: Path, script: Path, work: Path) -> dict[str, Any]:
    """forma eval --scene --json --render: the GLB, the render and forma's report, or BlockoutError with its words."""
    cmd = [str(forma_bin(root)), "eval", "--scene", "--json", "--out", str(work / GLB),
           "--render", str(work / RENDER), "--size", str(RENDER_SIZE), str(script)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=str(script.parent))
    except subprocess.TimeoutExpired:
        raise BlockoutError(f"forma took longer than {TIMEOUT_S} s") from None
    if proc.returncode != 0 or not (work / GLB).is_file() or not (work / RENDER).is_file():
        words = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise BlockoutError("forma could not build the blockout: " + (" ".join(words[-3:]) or f"exit {proc.returncode}"))
    try:
        return json.loads(proc.stdout)
    except ValueError:
        return {"text": proc.stdout[-4000:]}


def make(root: Path, stem: str, script_text: str, note: str = "") -> dict[str, Any]:
    """Build the blockout, write out/<stem>/blockout/ and save it as a concept take. Nothing is written on failure."""
    root = Path(root)
    stem = check_stem(stem)
    if not has_forma(root):
        raise BlockoutError("bin/forma is missing; build it with scripts/build_forma.sh")
    if not script_text.strip():
        raise BlockoutError("empty blockout script")
    with tempfile.TemporaryDirectory(prefix="blockout_") as tmp:
        work = Path(tmp)
        (work / SCRIPT).write_text(script_text, encoding="utf-8")
        report = run_forma(root, work / SCRIPT, work)
        crop = guide_from_render(work / RENDER, work / GUIDE)
        (work / REPORT).write_text(json.dumps({"forma": report, "guide": crop}, indent=2) + "\n", encoding="utf-8")
        folder = stem_dir(root, stem) / FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        for name in (SCRIPT, GLB, RENDER, GUIDE, REPORT):
            shutil.copy2(work / name, folder / name)
        # The last blockout's dressed picture (flat2d.optional.dress_blockout) is not this one's.
        (folder / DRESSED).unlink(missing_ok=True)
    saved = flow.snapshot(root, stem, "concept", note=note or "blockout")
    return {"ok": True, "stem": stem, "folder": f"out/{stem}/{FOLDER}", "guide": f"out/{stem}/{FOLDER}/{GUIDE}",
            "take": saved["take"]["id"], "created": saved["created"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--stem", required=True)
    ap.add_argument("--script", required=True, type=Path, help="the blockout's Forma script")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--note", default="")
    args = ap.parse_args(argv)
    try:
        result = make(args.root, args.stem, args.script.read_text(encoding="utf-8"), note=args.note)
    except (BlockoutError, OSError) as e:
        print(f"blockout: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
