#!/usr/bin/env python3
"""Step concept: draw a four-view sheet (front, right, back, left) from words and/or a picture (docs/generator.md
sections 7.4 and 8). The picture is only a reference: it is never one of the views.

  $CONCEPT_PY stages/concept/run.py --out OUT/concept --key KEY --seed N [--size 1152] [--background '#C8C8C8']
      [--redraws 1] [--prompt TEXT] [--reference PATH] [--brief-file SET/set.json]

Writes OUT/concept/: sheet.png, views/<id>.png (each panel as RGB on the grey ground, not cut out: Generate cuts
them with BiRefNet), prompt.txt and concept.json. Flaws do not stop the make (decisions.md D17): they print as
warn lines, and a view that still fails after the redraws is left out of what Generate builds from. Exit 1 when the
front view is unusable or the drawer fails; exit 2 for bad input (nothing to draw from, no model folder).

  --sheets N:SEED:KEY[,...]   several drawings to pick one from (D74), with the model loaded once: each goes whole into OUT/N/concept/
      as it is finished, through the same checks, drawn once (the others are its redraw). Exit 1 when none has a usable front view.

Environment: QWEN_IMAGE, QWEN_IMAGE_LORA (words), QWEN_EDIT, QWEN_EDIT_LORA (a picture), PIPELINE_Q8 (where the
8-bit copy is saved once), CONCEPT_DRAWER=stub (tests: no model).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))


import drawers  # noqa: E402
import reference as REF  # noqa: E402
import split as S  # noqa: E402
from sheet_prompt import PANELS, full_prompt, ground_words, look_for, parse_hex  # noqa: E402

VERSION = 1
SEED_MAX = 2147483647
SEED_STEP = 1000003
AZIMUTH = {"front": 0, "right": 270, "back": 180, "left": 90}  # generator.md 7.5: trellis.cpp's camera angles
PICTURES = {".png", ".jpg", ".jpeg", ".webp"}
FLAW_TEXT = {
    "empty": "nothing drawn in the {v} view",
    "pieces": "the {v} view is in pieces (two subjects or a broken one)",
    "small": "the subject fills under 50% of the {v} view (aim 70%)",
    "colour": "the views' colours disagree",
    "side": "the two side views are not mirror images",
    "swapped": "each side view faces the other one's way; they are used in each other's place",
    "repeat": "the {v} view is the {again} view again, not the side",
    "angle": "the {v} view is a three-quarter view, drawn about {angle} degrees from square-on ({end} end toward the viewer)",
    "cut": "the {v} view is cut off at the edge of its picture, so part of the subject is missing",
    "touch": "the {v} view runs into the view beside it; the two are parted by a straight line, which may cut a piece off",
}


ROWS: list[dict] = []  # every check line printed, kept in concept.json: make-asset prints them again on reuse


def check(word: str, text: str) -> None:
    ROWS.append({"status": word, "text": text})
    print(f"  {word:<6}[concept] {text}", flush=True)


PLACE: dict = {}  # --sheets: which drawing this is ("i" of "n", its number "k"), and the drawer "d" kept for the next one


def progress_line(done: float, what: str, image: str | None = None) -> None:
    if PLACE:
        i, n, k = PLACE["i"], PLACE["n"], PLACE["k"]
        done, what = (i + done) / n, what if "d" not in PLACE else f"Drawing {i + 1} of {n}"
        image = f"drawings/{k}/{image}" if image else None
    doc = {"step": "concept", "done": round(max(0.0, min(1.0, done)), 3), "what": what}
    if image:
        doc["image"] = image
    print("@progress " + json.dumps(doc), flush=True)


def attempt_seed(seed: int, i: int) -> int:
    """Attempt i's seed: (seed + i * 1000003) mod 2147483647, or 1 if that is 0. Same settings, same sheet."""
    s = (seed + i * SEED_STEP) % SEED_MAX
    return s or 1


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_brief(path: Path | None) -> str:
    """The set's style brief (set.json "brief", D18). A missing file or field is no brief."""
    if path is None or not path.is_file():
        return ""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise SystemExit(f"--brief-file {path.name} is not JSON") from None
    return " ".join(str(doc.get("brief") or "").split()) if isinstance(doc, dict) else ""


def flaw_words(flaw: str, result: dict | None = None) -> str:
    """One flaw in words; result (check_sheet's) says what a plain code cannot: which view a side repeats, and whether
    the side views face one way or just do not match."""
    kind, _, view = flaw.partition(":")
    if kind == "side" and result and result["side_same_way"]:
        return f"{flaw}: the two side views face the same way"
    again = (result or {}).get("repeats", {}).get(view, "back or front")
    angle = (result or {}).get("angles", {}).get(view) or 0
    return f"{flaw}: " + FLAW_TEXT.get(kind, kind).format(v=view or "?", again=again, angle=abs(angle), end="front" if angle > 0 else "back")


def unread(views: list[dict]) -> str:
    """The line for a four-legged animal's or a figure's side views whose feet did not say their angle. Every square-on horse, dog and pig drawn
    so far could be read; past 45 to 50 degrees the two pairs of feet run together and cannot."""
    lost = [v["id"] for v in views if v["id"] in ("right", "left") and v.get("angle") is None]
    if not lost:
        return ""
    return ("from which angle the " + " and ".join(lost) + (" views were" if len(lost) > 1 else " view was")
            + " drawn could not be read from the feet: look whether it is a true side")


def agree_words(kind: str | None, angles: dict, opposite: bool | None = None, placed: bool | None = None) -> str:
    """The line for a sheet without a flaw. It never says more than was checked: only a four-legged creature's and a figure's feet tell
    from which angle its sides were drawn."""
    if not kind:
        return "four views agree"
    if kind == "figure" and not opposite:
        return "the four drawings look like one subject"  # and a warn says what could not be told
    if kind == "figure" and not placed:
        return "the four views match each other"  # and a warn says what is open
    if angles and all(a is not None for a in angles.values()):
        return "four views agree, both sides square-on (" + " and ".join(f"{p} {abs(a)}" for p, a in angles.items()) + " degrees off)"
    if angles:
        return "the four views match each other"  # and unread() says the rest
    return "the four views match each other; from which angle the sides were drawn could not be checked"


def clear(out: Path) -> None:
    """A failed run never leaves an older concept.json beside newer pictures."""
    for name in ("concept.json", "sheet.png", "prompt.txt", "reference_in.png"):
        (out / name).unlink(missing_ok=True)
    shutil.rmtree(out / "views", ignore_errors=True)


def parse(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--key", default="", help="the concept reuse key make-asset computed (recorded as is)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--sheets", help="N:SEED:KEY[,...]: several drawings to pick one from, instead of --seed and --key")
    ap.add_argument("--size", type=int, default=1152)
    ap.add_argument("--background", default="#C8C8C8")
    ap.add_argument("--redraws", type=int, default=1)
    ap.add_argument("--prompt")
    ap.add_argument("--reference", type=Path)
    ap.add_argument("--kind", help="the asset's kind (stages/common/kinds.py); character: it is drawn and checked as an upright figure")
    ap.add_argument("--brief-file", type=Path)
    return ap.parse_args(argv)


def several(sheets: str, argv: list[str]) -> int:
    """--sheets: main() once for each, with one drawer."""
    out, codes, todo = parse(argv).out, [], [s.split(":") for s in sheets.split(",")]
    try:
        for i, (k, seed, key) in enumerate(todo):
            PLACE.update(i=i, n=len(todo), k=k)
            print(f"concept: drawing {k} (seed {seed})", flush=True)
            codes.append(main([*argv, "--sheets", "", "--out", str(out / k / "concept"), "--seed", seed, "--key", key, "--redraws", "0"]))
            if codes[-1] == 2:
                return 2
    finally:
        PLACE.clear()
    return min(codes)


def main(argv: list[str] | None = None) -> int:
    a = parse(argv)
    if a.sheets:
        return several(a.sheets, sys.argv[1:] if argv is None else list(argv))
    ROWS.clear()
    t0 = time.monotonic()
    if not 1 <= a.seed <= SEED_MAX:
        print(f"concept: seed must be a whole number from 1 to {SEED_MAX}", file=sys.stderr)
        return 2
    size = max(256, a.size // 16 * 16)
    redraws = max(0, a.redraws)
    try:
        ground_words(a.background)
        background = parse_hex(a.background)
    except ValueError as e:
        print(f"concept: {e}", file=sys.stderr)
        return 2
    bg_hex = "#{:02X}{:02X}{:02X}".format(*background)
    picture = a.reference is not None
    if picture:
        if not a.reference.is_file():
            print(f"concept: no picture at {a.reference}", file=sys.stderr)
            return 2
        if a.reference.suffix.lower() not in PICTURES:
            print("concept: the picture must be PNG, JPEG or WebP", file=sys.stderr)
            return 2
    words = " ".join((a.prompt or "").split())
    brief = read_brief(a.brief_file)
    try:
        prompt, kind = full_prompt(words, brief, bg_hex, picture, a.kind == "character")
    except ValueError as e:
        print(f"concept: {e}", file=sys.stderr)
        return 2
    brief_left_out = look_for(brief, kind)[1]
    if brief_left_out:
        check("note", f"left out of the set's brief, the subject is a thing: {', '.join(brief_left_out)}")

    out = a.out
    out.mkdir(parents=True, exist_ok=True)
    clear(out)
    (out / "views").mkdir()
    (out / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")
    reference = None
    if picture:
        fed = REF.prepare(a.reference, out / "reference_in.png", background)
        reference = {"file": a.reference.name, "sha256": sha256_file(a.reference), "fed": "reference_in.png", **fed}

    tries = redraws + 1

    def progress_for(attempt: int):
        def report(frac: float, what: str) -> None:
            progress_line(0.05 + 0.9 * (attempt + frac) / tries, what)
        return report

    progress_line(0.0, "Loading the drawing model")
    try:
        d = PLACE.get("d") or drawers.drawer(picture, lambda f, what: progress_line(0.02, what))
    except drawers.DrawerError as e:
        print(f"concept: {e}", file=sys.stderr)
        return 2

    if PLACE:
        PLACE["d"] = d
    attempts = []
    for i in range(tries):
        seed = attempt_seed(a.seed, i)
        image = d.draw(prompt, seed, size, background, out / "reference_in.png" if picture else None, i,
                       progress_for(i))
        result = S.check_sheet(image, creature=kind is not None, four_legs=kind == "quadruped", figure=kind == "figure")
        attempts.append({"seed": seed, "image": image, "result": result})
        if i == 0:
            image.save(out / "sheet.png", format="PNG")  # D17: the drawing shows as soon as it exists
            progress_line(0.05 + 0.9 / tries, "Checking the four views", "concept/sheet.png")
        if result["flaws"]:
            check("note", f"sheet {i + 1} of {tries} (seed {seed}): " + ", ".join(result["flaws"])
                  + ("; drawing again" if i + 1 < tries else ""))
        if not result["flaws"]:
            break
    best = min(attempts, key=lambda t: S.score(t["result"]))
    result, image = best["result"], best["image"]
    image.save(out / "sheet.png", format="PNG")

    views, left_out, mirrored = [], [], None
    cells = {v["id"]: v for v in result["views"]}
    crops = {pid: Image.fromarray(a) for pid, a in result["pictures"].items()}  # whole, without a neighbour's pieces (D71)
    for v in result["views"]:
        pid = v["id"]
        rel = f"views/{pid}.png"
        crops[pid].save(out / rel, format="PNG")
        entry = {"id": pid, "file": rel, "azimuth": AZIMUTH[pid], "cell": v["cell"], "bbox": v["bbox"],
                 "fill": v["fill"], "area": v["area"]}
        if pid in ("right", "left"):  # degrees from square-on, above 0 with the front end toward the viewer; null: not known
            entry["angle"] = result["angles"].get(pid)
        own = result["view_flaws"][pid]
        other = {"left": "right", "right": "left"}.get(pid)
        turned = result["turned"]
        if other and result["swapped"]:
            r = cells[other]
            crops[other].save(out / rel, format="PNG")
            views.append({**entry, "cell": r["cell"], "bbox": r["bbox"], "fill": r["fill"], "area": r["area"], "angle": result["angles"].get(other), "drawn_as": other})
            continue
        if other and turned:
            # The two side views do not match, and the front and back views say the better one faces the other way. Fed as
            # it lay, a hen's head met her tail and she was built with two tails. It is the other side's view, and its
            # mirror image is this one's.
            r = cells[turned]
            crop = crops[turned]
            (crop.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if pid == turned else crop).save(out / rel, format="PNG")
            entry.update({"cell": r["cell"], "bbox": r["bbox"], "fill": r["fill"], "area": r["area"], "angle": result["angles"].get(turned),
                          "mirrored_from" if pid == turned else "drawn_as": turned})
            mirrored = turned
            views.append(entry)
            continue
        if other and own == ["side"] and result["side_same_way"] and not result["view_flaws"][other]:
            # Both side views face one way (most real hen sheets). For a subject that is the same on both sides, the
            # one drawn the right way round, mirrored, is the other side, and four views beat three. The front and
            # back views say which one that is (split.which_way): in five of nine hen seeds it was the left panel, and
            # keeping the right one built a hen whose sides contradicted her front and back. Where they do not say,
            # check_sheet blames the left one and the line below says it is a guess; generate/facing.py looks again
            # on the built mesh.
            r = cells[other]
            crops[other].transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(out / rel, format="PNG")
            entry.update({"cell": r["cell"], "bbox": r["bbox"], "fill": r["fill"], "area": r["area"], "angle": result["angles"].get(other),
                          "mirrored_from": other})
            mirrored = pid
            views.append(entry)
        elif own:
            left_out.append({**entry, "flaws": own})
        else:
            views.append(entry)

    doc = {
        "version": VERSION, "key": a.key, "route": "picture" if picture else "words", "words": words or None,
        "prompt": prompt, "reference": reference, "brief": brief or None, "brief_left_out": brief_left_out,
        "model": {"id": d.id, "lora": drawers.lora_name(d.id), "steps": drawers.STEPS},
        "drawer": "stub" if isinstance(d, drawers.StubDrawer) else "mflux",
        "kind": kind, "seed": best["seed"], "seeds_tried": [t["seed"] for t in attempts], "size": [size, size],
        "layout": "grid", "background": bg_hex, "ground_key": result["key"], "split": result["split"]["how"],
        "views": views, "left_out": left_out, "mirrored": mirrored,
        "sides_face": result["faces"], "sides_opposite": result["opposite"], "sides_placed": result["placed"], "turned": result["turned"], "crossed": result["crossed"], "repeats": result["repeats"], "flaws": result["flaws"], "notes": result["notes"],
        "angles": result["angles"],
        "not_checked": ["facing", "likeness"] + (["opposite"] if kind == "figure" and result["opposite"] is None else []) + (["placed"] if kind == "figure" and result["opposite"] and result["placed"] is None else []) + (["angle"] if kind and None in (result["angles"] or {"": None}).values() else []) + (["caption"] if picture and not words else []),
        "checks": result["checks"], "consistent": not result["flaws"],
        "load_seconds": d.load_seconds, "seconds": round(time.monotonic() - t0, 1),
    }
    if not result["flaws"]:
        check("ok", agree_words(kind, result["angles"], result["opposite"], result["placed"]))
    for flaw in result["flaws"]:
        check("warn", flaw_words(flaw, result))
    if kind == "figure" and result["opposite"] is None and not {"right", "left"} & {v["id"] for v in left_out}:
        check("warn", "whether the two side views face opposite ways could not be told from the head and the feet: look at the drawing. If "
                      "both face one way, draw again with another seed")
    if kind == "figure" and result["opposite"] and result["placed"] is None and not result["turned"] and not left_out:
        check("warn", "the two side views face opposite ways, but the feet do not say which is which: look whether the right view faces right")
    if kind in ("quadruped", "figure") and unread(views):
        check("warn", unread(views))
    if result["crossed"]:
        check("note", f"crossed: the {' and '.join(result['crossed'])} view{'s' if len(result['crossed']) > 1 else ''} reached over the line to the next "
                      "one; each view was given its whole subject")
    for n in result["notes"]:
        if n == "crossed":
            continue
        check("note", f"{n}: {S.NOTE_TEXT.get(n, n)}")
    if result["turned"]:
        t = result["turned"]
        by = "its feet" if kind == "figure" else "the front and back views"
        check("warn", f"the {t} view was drawn facing the wrong way, by {by}: it is used as the "
                      f"{'left' if t == 'right' else 'right'} view, and its mirror image as the {t} one")
    elif mirrored:
        kept = "right" if mirrored == "left" else "left"
        unsure = "its feet" if kind == "figure" else "the front and back views"
        says = f"faces {kept}, by the feet" if kind == "figure" else "fits the front and back views"
        if result["faces"]:
            check("warn", f"the {mirrored} view is the {kept} one mirrored: the {kept} one is the one that {says}")
        else:
            check("warn", f"the {mirrored} view is the {kept} one mirrored, a guess: {unsure} do not say which of the "
                          "two faces the right way. Look at the drawing: if its sides point the wrong way, draw again with another seed")
    for lo in left_out:
        if lo["id"] != "front":
            check("warn", f"left out {lo['id']}: {', '.join(lo['flaws'])}")
    if not {"right", "left"} & {v["id"] for v in views}:
        check("warn", "no side view is usable: built from the front and back alone, the mesh may come out flat; another seed may draw the sides")
    check("note", "facing and likeness not checked: no vision model")
    if picture and not words:
        check("note", 'no words given: drew "the subject of the picture"')
    usable = not result["view_flaws"]["front"]
    if usable:
        check("ok", f"{len(views)} views for Generate: {', '.join(v['id'] for v in views)} (seed {best['seed']})")
    else:
        check("FAIL", "front view unusable: " + ", ".join(result["view_flaws"]["front"]))
    doc["rows"] = ROWS
    (out / "concept.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    progress_line(1.0, "Drew four views", "concept/sheet.png")
    return 0 if usable else 1


if __name__ == "__main__":
    sys.exit(main())
