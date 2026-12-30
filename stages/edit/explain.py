"""What changed between two models, measured, for a presentation that explains itself (docs/decisions.md D79): the ONLY place
heat maps, curves and worst places come from. The app (app/core/src/explain.rs) runs it beside a presentation; the viewer
only draws what it wrote.

    $PY -B stages/edit/explain.py measure < job.json     heat files and <item>-measure.json, a line as each clip is done
    $PY -B stages/edit/explain.py marks   < job.json     where marks stand, in the models' rest space, and what is measured there
    $PY -B stages/edit/explain.py picture < job.json     before and now side by side, with heat and paint, as the person sees them

A job is one JSON object on stdin; every answer is JSON lines on stdout. What cannot be done is said in words in the answer
({"ok": false, "error"} or a `why`), with exit code 0; 2 is a job that is no job. No model, CPU only.

The numbers (scales, colours, limits) are app/explain.json's. explain_rules.py has what the viewer does by the same rules,
explain_play.py plays a file, explain_measure.py measures, explain_marks.py places marks and explain_look.py draws.
"""
from __future__ import annotations

import io
import json
import os
import sys
import traceback
from pathlib import Path

import numpy as np

import paths  # noqa: F401
from explain_rules import (BAYER, COLOURS, KIND, LIMITS, change_strength, cover, encode, far, heat_bytes, paint_at, past_full, read_heat, row_of,  # noqa: F401
                           skin_primitives, strength, value_of)


def tidy(x, figures=4):
    """An answer as JSON takes it: numbers with 4 figures (a place's with 6: a model may stand far from the middle), never nan."""
    if isinstance(x, dict):
        return {k: tidy(v, 6 if k == "at" and not isinstance(v, float) else 4) for k, v in x.items()}
    if isinstance(x, (list, tuple, np.ndarray)):
        return [tidy(v, figures) for v in x]
    if isinstance(x, (float, np.floating)):
        return float(f"{x:.{figures}g}") if np.isfinite(x) else None
    return int(x) if isinstance(x, np.integer) else bool(x) if isinstance(x, np.bool_) else x


def put(path: Path, data: bytes) -> None:
    """Written beside and renamed: whoever reads it never finds half a file."""
    new = path.with_name(path.name + ".new")
    new.write_bytes(data)
    os.replace(new, path)


def say(**line) -> None:
    print(json.dumps(tidy(line)), flush=True)


# ---- measure ----

class Pair:
    """An item's two models, read once."""

    def __init__(self, it: dict):
        from explain_play import ODD, NotMeasured, Play, in_words

        self.it, self.n, self.play, self.why, self.count = it, it["item"], {}, {}, {}
        self.clips = list(it.get("clips") or [])[:LIMITS["clips"]] or [None]
        for side in ("before", "now"):
            if not it.get(side):
                continue
            try:
                self.play[side] = Play(it[side])
                self.count[side] = self.play[side].triangles
            except (NotMeasured, *ODD) as e:
                self.why[side], self.count[side] = in_words(e), getattr(e, "triangles", 0)
        self.has_before = bool(it.get("before"))
        whole = self.play.get("now") or self.play.get("before")
        self.size, self.per = whole.size if whole else (0.0, "height")
        self.doc = {"item": self.n, "state": "measuring", "why": None, "size": self.size, "per": self.per, "moved_by": None, "clips": []}
        if not whole:
            self.doc |= {"state": "failed", "why": self.why.get("now") or "There is no model"}
        elif self.size <= 0:
            self.doc |= {"state": "failed", "why": "It has no size"}
        self.same = None
        if len(self.play) == 2:
            from explain_measure import same_mesh
            self.same = same_mesh(self.play["before"], self.play["now"])
            self.doc["moved_by"] = "point" if self.same else "nearest"

    def write(self, out: Path) -> None:
        put(out / f"{self.n}-measure.json", json.dumps(tidy(self.doc), allow_nan=False).encode())


def measure(job: dict) -> None:
    """{out, items: [{item, before, now, clips}]}: writes into `out`, says a line after every clip and every item."""
    out = Path(job["out"])
    items = [Pair(it) for it in job["items"]]
    for p in items:
        if p.doc["state"] == "failed":
            p.write(out)
            say(item=p.n, state="failed", why=p.doc["why"])
    items = [p for p in items if p.doc["state"] != "failed"]
    for c in range(max((len(p.clips) for p in items), default=0)):
        for p in items:
            if c >= len(p.clips):
                continue
            p.doc["clips"].append(_clip(p, c, out))
            p.doc["state"] = "ready" if c == len(p.clips) - 1 else "measuring"
            p.write(out)
            say(item=p.n, clip=p.clips[c], state=p.doc["state"])


def _clip(p: Pair, c: int, out: Path) -> dict:
    """One clip of a pair, measured: its heat files written, a MeasuredClip answered."""
    import explain_measure as X
    from explain_play import ODD, NotMeasured, in_words

    clip, size, play, why = p.clips[c], p.size, dict(p.play), dict(p.why)
    seconds = {}
    for side in list(play):
        try:
            seconds[side] = play[side].seconds(clip)
        except (NotMeasured, *ODD) as e:
            why[side] = in_words(e)
            del play[side]
    M = X.moments_of(list(seconds.values()), max(p.count.values()))
    values, missing, much = {s: {} for s in play}, {s: {} for s in play}, {}

    def attempt(sides, kind, work):
        try:
            return work()
        except (NotMeasured, *ODD) as e:
            if not isinstance(e, NotMeasured):
                traceback.print_exc()
            for s in sides:
                missing[s][kind] = str(e) if isinstance(e, NotMeasured) else "It could not be measured on this model"

    at = {s: np.arange(M) / M * (seconds.get(s) or 0.0) for s in play}
    posed = {s: play[s].places(clip, at[s]) for s in play}
    for s in play:
        if seconds[s] is None:
            continue
        if play[s].skinned:
            if (v := attempt([s], "stretch", lambda: X.stretch(play[s], posed[s]))) is not None:
                values[s]["stretch"] = v
            if (v := attempt([s], "folded", lambda: X.folded(play[s], posed[s]))) is not None:
                values[s]["folded"], much[s] = v[0] / size, v[1]
        if (v := attempt([s], "twitch", lambda: X.twitch(play[s], clip, M, size))) is not None:
            values[s]["twitch"] = v
        elif "twitch" not in missing[s]:
            missing[s]["twitch"] = "The clip is too short"
    if p.has_before and len(play) == 2:
        v = attempt(["before", "now"], "moved", lambda: X.moved(play["before"], posed["before"], play["now"], posed["now"], size, p.same))
        if v is not None:
            values["before"]["moved"], values["now"]["moved"] = v
    elif p.has_before:
        for s in play:
            missing[s]["moved"] = f"The other model could not be measured. {next(iter(why.values()))}"

    both = bool(p.same) and len(play) == 2

    def side(s):
        if s not in play:
            return {"heat": None, "why": why.get(s, "There is no model"), "triangles": p.count.get(s, 0), "seconds": None, "kinds": {}, "missing": {}}
        name = None
        if values[s]:
            name = f"{p.n}-{s}.{c}.heat"
            put(out / name, heat_bytes(values[s], values["before"] if both and s == "now" else None))
            more = io.BytesIO()
            np.savez_compressed(more, **past_full(values[s]))
            put(out / f"{name}.npz", more.getvalue())       # for the numbers of a mark; never served
        kinds = {k: X.summary(k, play[s], values[s][k], size, much.get(s) if k == "folded" else None) for k in KIND if k in values[s]}
        return {"heat": name, "why": None, "triangles": play[s].triangles, "seconds": seconds[s], "kinds": kinds, "missing": missing[s]}

    diff = {k: X.changed(k, play["now"], values["before"][k], values["now"][k], size)
            for k in KIND if both and k != "moved" and all(k in values[s] for s in play)}
    return {"clip": clip, "moments": M, "before": side("before") if p.has_before else None, "now": side("now"), "changed": diff}


def marks(job: dict) -> None:
    """{items: [{item, before, now, clip, measured}], marks: [{key, item, side, place, clip, at, view}]}: one line."""
    from explain_play import ODD, NotMeasured, in_words
    from explain_marks import Item, Unplaced, place

    items = {it["item"]: Item(it) for it in job["items"]}
    out = []
    for m in job["marks"]:
        try:
            if m["item"] not in items:
                raise Unplaced(f"There is no item {m['item']}", sorted(items))
            out.append({"key": m["key"], "ok": True, **place(items[m["item"]], m)})
        except Unplaced as e:
            out.append({"key": m["key"], "ok": False, "error": str(e), "valid": e.valid})
        except (NotMeasured, *ODD) as e:
            if not isinstance(e, NotMeasured):
                traceback.print_exc()
            out.append({"key": m["key"], "ok": False, "error": in_words(e), "valid": []})
    say(marks=out)


def picture(job: dict) -> None:
    """{out, size, item, clip, at, sides, heat, marks, view}: one line. A view with a mark's zoom is centred on the first mark."""
    from explain_look import draw
    from explain_play import ODD, NotMeasured, in_words

    try:
        say(ok=True, **draw(job))
    except (NotMeasured, *ODD) as e:
        if not isinstance(e, NotMeasured):
            traceback.print_exc()
        say(ok=False, error=in_words(e))


def main(argv: list[str]) -> int:
    use = {"measure": measure, "marks": marks, "picture": picture}.get(argv[0] if len(argv) == 1 else "")
    try:
        job = json.load(sys.stdin) if use else None
    except ValueError:
        job = None
    if not isinstance(job, dict):
        print(__doc__, file=sys.stderr)
        return 2
    use(job)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
