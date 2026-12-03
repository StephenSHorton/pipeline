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

The app's Concept stage has a Blockout panel on these routes (factory_http.py):

    GET  /blockout/<stem>   {script, saved, render, guide, dressed, views, prompt, words, intent,
                            report, forma}: the blockout on disk
                            (or a starter script), and the views drawn from it when the concept's views.json says they
                            were drawn from this very guide picture. Paths are relative to out/<stem>/.
    POST /blockout/<stem>   {script, note?}: build it (make) and answer with the flow state, the take and the read
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote

from PIL import Image

import flow
from factory_env import check_stem, stem_dir
from flat2d.views import sha256_file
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
        try:  # --json: forma's report on stdout, {"ok": false, "error": "line 1: ..."}
            said = json.loads(proc.stdout.strip().splitlines()[-1]).get("error") or ""
        except (ValueError, IndexError, AttributeError):
            said = ""
        words = (said or proc.stderr or proc.stdout or "").strip().splitlines()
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



STARTER = """# A blockout: grey shapes for the build and pose the concept is drawn from. Forma is Z-up, in metres, facing +X;
# comments start with #. Press Build to see it, then Draw from blockout with words for the subject's look.
# A starter figure: change its shapes and sizes (examples/blockout/pig.forma is a pig).
body = sphere(0.5) | scale(1.2, 0.7, 0.65) | move(0, 0, 0.6)
head = sphere(0.28) | move(0.65, 0, 0.7)
for i in range(2) {
  front_{i} = cyl(0.08, 0.35, at=(0.4, -0.2 + i * 0.4, 0), z0=0, segs=16)
  back_{i} = cyl(0.08, 0.35, at=(-0.4, -0.2 + i * 0.4, 0), z0=0, segs=16)
}
"""
MAX_SCRIPT = 512 * 1024


def _rel(folder: Path, name: str) -> str:
    """out/<stem>/blockout/<name> as a path under out/<stem>/, or "" when it is not there."""
    return f"{FOLDER}/{name}" if (folder / FOLDER / name).is_file() else ""


def drawn_from(folder: Path) -> dict[str, Any] | None:
    """The concept's views, when flat/views.json says they were drawn from the blockout on disk: its sheet.blockout
    names a picture under blockout/ whose sha256 still matches. {views: [paths under out/<stem>/], prompt}, else None."""
    try:
        doc = json.loads((folder / "flat" / "views.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    mark = (doc.get("sheet") or {}).get("blockout") or {}
    file, sha = str(mark.get("file") or ""), str(mark.get("sha256") or "")
    if not file or not sha:
        return None
    # sheet.blockout.file is relative to the root (out/<stem>/blockout/guide.png): keep its part under the asset.
    lead = f"{folder.name}/"
    rel = file.split(lead, 1)[1] if lead in file else file
    guide = folder / rel
    if not rel.startswith(f"{FOLDER}/") or not guide.is_file() or sha256_file(guide) != sha:
        return None
    views = [str(v["file"]) for v in doc.get("views") or [] if isinstance(v, dict) and v.get("file")]
    return {"views": [v for v in views if (folder / v).is_file()], "prompt": _words(folder)}


def _intent(folder: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads((folder / "intent.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("output") else None


def _words(folder: Path) -> str:
    """The concept's words (flat/prompt.txt), "" when there are none."""
    try:
        return " ".join((folder / "flat" / "prompt.txt").read_text(encoding="utf-8").split())
    except OSError:
        return ""


def read(root: Path, stem: str) -> dict[str, Any]:
    """The Blockout panel's state: the script (or a starter), its pictures and the views drawn from it."""
    root = Path(root)
    stem = check_stem(stem)
    folder = stem_dir(root, stem)
    if not folder.is_dir():
        raise FileNotFoundError(f"no asset {stem!r}")
    here = folder / FOLDER
    script = here / SCRIPT
    try:
        report = json.loads((here / REPORT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        report = None
    drawn = drawn_from(folder) or {"views": [], "prompt": ""}
    return {
        "ok": True,
        "stem": stem,
        "script": script.read_text(encoding="utf-8") if script.is_file() else STARTER,
        "saved": script.is_file(),
        "render": _rel(folder, RENDER),
        "guide": _rel(folder, GUIDE),
        "dressed": _rel(folder, DRESSED),
        "views": drawn["views"],
        "prompt": drawn["prompt"],
        # The concept's words, whatever drew it: where the Blockout panel's words start.
        "words": _words(folder),
        # The asset's intent.json as saved: the draw sends it back, since a guided draw is for a 3D-bound asset.
        "intent": _intent(folder),
        "report": report,
        "forma": has_forma(root),
    }


def build(root: Path, stem: str, script: Any, note: str = "") -> dict[str, Any]:
    """POST /blockout/<stem>: the concept on disk is saved first (the take it was is never lost), then make(). The
    same script as the blockout on disk builds nothing new and keeps its dressed picture."""
    root = Path(root)
    stem = check_stem(stem)
    folder = stem_dir(root, stem)
    if not folder.is_dir():
        raise FileNotFoundError(f"no asset {stem!r}")
    if not isinstance(script, str) or not script.strip():
        raise BlockoutError("empty blockout script")
    if len(script.encode("utf-8")) > MAX_SCRIPT:
        raise BlockoutError("the script is over 512 KB")
    if not script.endswith("\n"):
        script += "\n"
    here = folder / FOLDER
    flow.autosave(root, stem, ("concept",))
    same = (here / SCRIPT).is_file() and (here / SCRIPT).read_text(encoding="utf-8") == script and (here / GUIDE).is_file()
    if same:
        saved = flow.snapshot(root, stem, "concept", note=note or "blockout")
        made = {"take": saved["take"]["id"], "created": saved["created"]}
    else:
        made = make(root, stem, script, note=note)
    entry = flow.read_manifest(folder)["stages"]["concept"]
    take = next((t for t in entry["takes"] if t.get("id") == made["take"]), None)
    return {**flow.state(root, stem), "take": take, "created": made["created"], "blockout": read(root, stem)}


def _json(payload: dict, status: int = 200) -> tuple[int, bytes, str]:
    return status, json.dumps(payload, indent=2).encode("utf-8") + b"\n", "application/json; charset=utf-8"


def handle(
    root: Path, method: str, path: str, body: bytes, busy: Callable[[str], bool] = lambda stem: False
) -> tuple[int, bytes, str] | None:
    """GET /blockout/<stem> and POST /blockout/<stem>. None when the path is not ours."""
    parts = [p for p in unquote(path).split("/") if p]
    if not parts or parts[0] != FOLDER:
        return None
    if len(parts) != 2 or method not in ("GET", "POST"):
        return _json({"ok": False, "error": f"not found: {method} {path}"}, 404)
    try:
        stem = check_stem(parts[1])
    except ValueError as e:
        return _json({"ok": False, "error": str(e)}, 400)
    try:
        if method == "GET":
            return _json(read(root, stem))
        if busy(stem):
            return _json({"ok": False, "error": "a job is writing this asset", "busy": True}, 409)
        payload = json.loads(body.decode("utf-8") or "{}") if body else {}
        if not isinstance(payload, dict):
            raise BlockoutError("the body must be a JSON object")
        return _json(build(root, stem, payload.get("script"), str(payload.get("note") or "")))
    except json.JSONDecodeError as e:
        return _json({"ok": False, "error": f"invalid JSON: {e}"}, 400)
    except FileNotFoundError as e:
        return _json({"ok": False, "error": str(e)}, 404)
    except BlockoutError as e:
        # forma's own words; a missing bin/forma is the app's, not the script's.
        return _json({"ok": False, "error": str(e)}, 503 if "bin/forma is missing" in str(e) else 422)
    except flow.FlowError as e:
        return _json({"ok": False, "error": str(e)}, 400)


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
