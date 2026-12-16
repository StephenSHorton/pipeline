"""What trellis-cli's own lines say about how far it is, as `@progress` lines (docs/generator.md 7.8).

The number moves only when the tool prints something that means work is finished: a drawing cut, a step of a pass, a
stage or a named piece of the finishing. Where it prints nothing the number stays, and "note" says so in words. How much
of the bar each part takes comes from the times on this Mac (WEIGHTS); it is no promise of time.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import time
from pathlib import Path


class Progress:
    """Prints `@progress` lines: never backwards, never the same line twice, with the time the current part started."""

    def __init__(self, usual: dict | None = None, clock=time.time, out=None):
        self.usual, self.clock = usual or {}, clock
        self.out = out or (lambda line: print(line, flush=True))
        self.high, self.part, self.began, self.last = 0.0, None, 0.0, None
        self.seconds: dict[str, float] = {}  # what each part took

    def _close(self, now: float) -> None:
        if self.part:
            self.seconds[self.part] = round(self.seconds.get(self.part, 0.0) + now - self.began, 1)

    def say(self, done: float, what: str, part: str, note: str | None = None) -> None:
        now = self.clock()
        if part != self.part:
            self._close(now)
            self.part, self.began = part, now
        self.high = max(self.high, min(1.0, done))
        d = {"step": "generate", "done": round(self.high, 3), "what": what, "part": part, "started": round(self.began, 1)}
        if part in self.usual:
            d["usual"] = self.usual[part]
        if note:
            d["note"] = note
        if d != self.last:
            self.last = d
            self.out("@progress " + json.dumps(d))

    def end(self, what: str) -> None:
        self._close(self.clock())
        self.part = None
        self.high = 1.0
        self.out("@progress " + json.dumps({"step": "generate", "done": 1.0, "what": what}))


def busy(lock: str | None) -> bool:
    """Another process holds the model lock right now."""
    if not lock or not os.path.exists(lock):
        return False
    try:
        fd = os.open(lock, os.O_RDONLY)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


# One frame of a pass: "[flow] [###....]  2/12   19.1s  ~95s left". The tool redraws it in place, and other output can
# be glued to its end.
FRAME = re.compile(r"\[flow\] \[[#.]*\]\s*(\d+)/(\d+)\s+[\d.]+s\s+(?:starting|~\d+s left)")
VIEW = re.compile(r"^\[1/\d+\] preprocess(?: view (\d+)/(\d+))?")
STAGE = re.compile(r"^\[([2-7])/\d+\]")


class Cut:
    """The cut-out call (--bg-only): one line as each drawing starts, then nothing until the next."""

    QUIET = "The cutting tool reports nothing until this drawing is done."

    def __init__(self, p: Progress, lo: float, hi: float, views: int):
        self.p, self.lo, self.hi, self.n, self.what = p, lo, hi, views, ""

    def _say(self, part: float, what: str, note: str | None = None) -> None:
        self.p.say(self.lo + (self.hi - self.lo) * part, what, "cut", note)

    def start(self) -> None:
        self._say(0.0, "Getting ready to cut out the drawings" if self.n > 1 else "Getting ready to cut out the picture")

    def feed(self, line: str) -> None:
        m = VIEW.match(line)
        if m:
            k, n = int(m.group(1) or 1), int(m.group(2) or 1)
            self.what = f"Cutting out drawing {k} of {n}" if n > 1 else "Cutting out the picture"
            note = self.QUIET if n > 1 else "The cutting tool reports nothing until the picture is done."
            self._say((k - 1) / n, self.what, note + (" The first one also loads the model." if k == 1 and n > 1 else ""))
        elif "retrying BiRefNet on the CPU" in line and self.what:
            # it ran out of graphics memory: the same cut on the processor
            self._say(0.0, self.what + " the slower way", self.QUIET)
        elif "bg-removal cutout ->" in line or line.startswith("[bg-only] done"):
            self._say(1.0, "Saving the cut-out drawings" if self.n > 1 else "Saving the cut-out picture")


# Share of the 3D build each part takes; see docs/generator.md 7.8 for the times it comes from.
WEIGHTS = {"ready": 0.01, "study": 0.02, "rough": 0.13, "shape": 0.05, "fine": 0.34, "mesh": 0.03, "paint": 0.29, "finish": 0.13}
WORDS = {"ready": "Getting the drawings ready", "study": "Studying the drawings", "rough": "Working out the rough shape",
         "shape": "Working out the shape", "fine": "Working out the fine shape", "mesh": "Turning the shape into a mesh",
         "paint": "Painting it"}
STAGES = {2: "study", 3: "rough", 4: "shape", 5: "mesh", 6: "paint", 7: "finish"}
PASSES = ("rough", "shape", "fine", "paint")
# [7/7] has no counter, but its pieces run in a fixed order and print as they end (or, for the last but two, begin):
# (the line, how much of this part was over by then in a timed build of 112 s, what runs from then on)
FINISH = [("weld:", 0.01, "Closing holes in the mesh"), ("fill_holes:", 0.02, "Rebuilding the surface"),
          ("remesh_dc:", 0.1, "Clearing away loose bits"), ("QEM simplify:", 0.15, "Reducing the triangles"),
          ("decimate_qem(", 0.85, "Laying the colours onto the mesh"), ("textured GLB", 0.99, "Saving the model")]


class Build:
    """The 3D build. Four long passes count their own steps; the rest only says when it begins."""

    def __init__(self, p: Progress, lo: float, hi: float, views: int):
        self.p, self.lo, self.hi = p, lo, hi
        self.pictures = views > 1
        self.part, self.two, self.piece = "ready", True, -1
        self.ended = False  # this pass counted to its end

    def _say(self, part: str, frac: float, what: str, note: str | None = None) -> None:
        self.part = part
        before = 0.0
        for k, w in WEIGHTS.items():
            if k == part:
                break
            before += w
        if not self.pictures:
            what = what.replace("the drawings", "the picture")
        self.p.say(self.lo + (self.hi - self.lo) * (before + WEIGHTS[part] * frac), what, part, note)

    def start(self) -> None:
        self._say("ready", 0.0, WORDS["ready"])

    def feed(self, line: str) -> None:
        if self.part == "ready" and VIEW.match(line):  # it has the model lock now
            self.start()
        m = STAGE.match(line)
        if m:
            part = STAGES[int(m.group(1))]
            if part == "shape" and "LR " not in line:  # one pass only (--res 512)
                part = "fine"
            self.ended = False
            if part == "finish":
                self._say(part, 0.0, "Tidying the mesh", "The tool says when each piece of this is done, not how far along it is.")
            else:
                self._say(part, 0.0, WORDS[part],
                          "The tool reports nothing until this part is done." if part in ("study", "mesh") else None)
            return
        m = FRAME.search(line)
        if m and self.part in PASSES:
            k, n = int(m.group(1)), int(m.group(2))
            if self.ended and self.part == "shape" and k == 0:  # the second pass of stage 4 has no line of its own
                self.part, self.ended = "fine", False
            if n and k >= n:
                self.ended = True
                self._say(self.part, 1.0, WORDS[self.part] + ": finishing this part", "The tool reports nothing until the next part starts.")
            elif n and not self.ended:
                self._say(self.part, k / n, f"{WORDS[self.part]}: step {k + 1} of {n}")
            return
        if self.part == "finish":
            for i, (mark, over, what) in enumerate(FINISH):
                if i > self.piece and mark in line:
                    self.piece = i
                    self._say("finish", over, what, "The tool says when each piece of this is done, not how far along it is.")


# The usual range ------------------------------------------------------------------------------------------------------

RUNS, ENOUGH = 8, 3


def same_way(cmd: list[str]) -> list[str]:
    """A cut command without its paths: how it cuts, whatever it cuts."""
    at = next((i for i, a in enumerate(cmd) if Path(a).name.startswith("trellis-cli")), 0)
    return [a for a in cmd[at:] if "/" not in a]


def spread(values: list[float]) -> list[int] | None:
    """[low, high] whole seconds of the newest runs; from five on, without the fastest and the slowest."""
    v = sorted(values[:RUNS])
    if len(v) < ENOUGH:
        return None
    v = v[1:-1] if len(v) >= 5 else v
    return [round(v[0]), round(v[-1])]


def past(out: Path, cli_sha: str, cut_cmd: list[str] | None, cut_views: int, views: int, res: int, faces: int) -> dict:
    """{part: [low, high] seconds} from the other versions in the same set (SET/ASSET/takes/N/generate). Only like for
    like: the cut by the same tool, the same way, for as many drawings; the build for as many drawings at the same
    settings. Fewer than three such runs, or a folder that is not in a set: no range."""
    if out.name != "generate" or out.parent.parent.name != "takes":
        return {}
    found: dict[str, list[float]] = {}
    seen = set()

    def add(part: str, seconds) -> None:
        if isinstance(seconds, (int, float)) and seconds > 0 and (part, seconds) not in seen:  # a reused mesh brings its record along
            seen.add((part, seconds))
            found.setdefault(part, []).append(float(seconds))

    def when(f: Path) -> float:
        try:
            return f.stat().st_mtime
        except OSError:
            return 0.0

    for f in sorted(out.parents[3].glob("*/takes/*/generate/generate.json"), key=when, reverse=True):
        try:
            doc = json.loads(f.read_text())
            log = f.with_name("trellis.log")
            text = log.read_text(errors="replace") if log.is_file() else ""
            cut = doc.get("cut") or {}
            n_cut = sum(v.get("cut") == "birefnet" for v in doc["views"])
            if cut_cmd and cut and doc.get("trellis_cli_sha256") == cli_sha and n_cut == cut_views and same_way(cut.get("command") or []) == same_way(cut_cmd):
                own = re.search(r"\[bg-only\] done \(([\d.]+)s\)", text)  # older records count the wait for the lock in
                add("cut", cut.get("seconds") if cut.get("waited_seconds") is not None else float(own.group(1)) if own else None)
            if len(doc["views"]) == views and doc.get("res") == res and doc.get("faces") == faces:
                parts = doc.get("part_seconds")
                if not parts:  # a record from before the parts were timed: the passes time themselves in the log
                    passes = re.findall(r"\[flow\] \d+ steps, \d+ forwards,(?: \d+ views,)? ([\d.]+)s", text)
                    parts = {k: float(s) for k, s in zip(PASSES, passes)} if len(passes) == len(PASSES) else {}
                for part in WEIGHTS:
                    add(part, parts.get(part))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # someone else's or a half-written record
    return {k: r for k, v in found.items() if (r := spread(v))}
