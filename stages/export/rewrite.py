#!/usr/bin/env python3
"""Write a finished version's game files again at a real height (docs/decisions.md D31), or for the first time (D52): the
exporters and nothing else, from the master that is there. No model runs, nothing is baked.

    python -B rewrite.py VERSION_DIR --stem STEM [--height METRES] --settings FILE

Again: every engine folder that is there is written again (at --height; without it, at the master's own size).
First time (a version with no engine folder yet, such as one an AI edit saved): the exporters the settings name
(`exporters`, as bin/make-asset runs them), at --height when the asset has one.

An exporter that answers engines.NOT_MADE (a rigged model for s&box, D53) is not a failure: that engine's folder is left
out and its words are printed in the result's `not_made`. Only when no engine is written does the run fail.

All or nothing. The export folder is copied beside itself, the exporters write into the copy, each engine's mesh is read back
and measured, and only then do the two folders change places in one step. Whatever goes wrong before that, the old files are
untouched. The version's folder is locked while this runs, so two of these never write at once; the app takes the same
lock while it copies a version. What a stopped one left behind is cleared by the next, also when it was copied read-only.

Exit codes: 0 written, 1 failed (the reason is the last line of stderr)."""
from __future__ import annotations

import argparse
import ctypes
import errno
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from engines import EXPORTERS, NOT_MADE, command, height_arg, measured, stands  # noqa: E402

RENAME_SWAP = 2  # <sys/stdio.h>
KEPT = ("master.glb", "asset.json")
ALSO = ("with_inside.glb",)     # there only when the version was saved with its inside parts (D61)


def swap(a: Path, b: Path) -> None:
    """Let two folders change places in one step; where the disk cannot, two renames, undone if the second fails."""
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renamex_np(os.fsencode(a), os.fsencode(b), RENAME_SWAP) == 0:
        return
    e = ctypes.get_errno()
    if e not in (errno.ENOTSUP, errno.EINVAL):
        raise OSError(e, os.strerror(e), str(b))
    aside = b.with_name(f".{b.name}.old")
    os.rename(b, aside)
    try:
        os.rename(a, b)
    except OSError:
        os.rename(aside, b)
        raise
    os.rename(aside, a)


def drop(folder: Path) -> None:
    """Delete one of our own copies. cp -p copies what is read-only or locked too, and such a folder cannot be emptied."""
    if not folder.is_dir():
        return
    for c in (["/usr/bin/chflags", "-R", "nouchg"], ["/bin/chmod", "-RN"], ["/bin/chmod", "-R", "u+rwx"]):
        subprocess.run([*c, folder], capture_output=True)
    shutil.rmtree(folder, ignore_errors=True)


def clear(export: Path, stem: str) -> None:
    """Put right what a run that was killed left: a folder it had moved aside comes back, its copy goes."""
    aside = export / f".{stem}.old"
    if aside.is_dir() and not (export / stem).exists():
        os.rename(aside, export / stem)
    for p in (aside, export / f".{stem}.new"):
        drop(p)
        if p.exists():
            # cp would put the new copy inside it
            raise SystemExit(f"a copy left by an earlier try is in the way and cannot be deleted: {p}")


def settings_of(file: Path) -> dict:
    s = json.loads((HERE.parent / "flow.json").read_text())
    s.update(json.loads(file.read_text()) if file.is_file() else {})
    return s


def kept(folder: Path) -> list[str]:
    return [hashlib.sha256((folder / f).read_bytes()).hexdigest() for f in (*KEPT, *ALSO) if f in KEPT or (folder / f).is_file()]


def rewrite(version: Path, stem: str, height: float | None, settings: dict) -> dict:
    export = version / "export"
    here, new = export / stem, export / f".{stem}.new"
    door = os.open(version, os.O_RDONLY)
    try:
        fcntl.flock(door, fcntl.LOCK_EX)
        clear(export, stem)
        if not all((here / f).is_file() for f in KEPT):
            raise SystemExit("this version's game files are not on this Mac any more")
        before = kept(here)
        # every one that is there, also one the settings no longer name: none keeps another size than the rest
        engines = [e for e in EXPORTERS if (here / e).is_dir()]
        first = not engines
        if first:
            engines = [e for e in settings.get("exporters", list(EXPORTERS)) if e in EXPORTERS]
            if not engines:
                raise SystemExit("the settings name no engine to write game files for")
        try:
            # cp -c: clones on APFS, so the copy takes no room and no time; -p and -R as ever
            subprocess.run(["/bin/cp", "-cpR", here, new], check=True, capture_output=True, text=True)
            runs = [(e, subprocess.Popen([str(c) for c in command(sys.executable, e, new, settings, height)],
                                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)) for e in engines]
            failed, not_made = [], {}
            for e, p in runs:
                said = p.communicate()[1].strip().splitlines()
                if p.returncode == NOT_MADE:
                    # by decision, not a failure: no folder for this engine (an old one would have another master's files)
                    not_made[e] = said[-1].split(": ", 1)[-1] if said else "not made for this model"
                    drop(new / e)
                elif p.returncode:
                    # the copy is gone by the time this is read: the folder it was made from is the one to look at
                    failed.append(f"{e}: {said[-1].replace(str(new), str(here)) if said else f'stopped with {p.returncode}'}")
            if failed:
                raise SystemExit("; ".join(failed))
            engines = [e for e in engines if e not in not_made]
            if not engines:
                raise SystemExit("; ".join(f"{e}: {w}" for e, w in not_made.items()))
            tall = {e: measured(e, new / e) for e in engines}
            wrong = [f"{e} stands {tall[e]:.4f} m" for e in engines if height is not None and not stands(e, new / e, height)]
            if wrong:
                raise SystemExit(f"not {height} m: {', '.join(wrong)}")
            if kept(new) != before or kept(here) != before:
                raise SystemExit("the master changed while its game files were written")
            swap(new, here)
        finally:
            drop(new)
        return {"height": height, "measured_m": tall, "first": first, "written": engines, "not_made": not_made}
    finally:
        os.close(door)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version", type=Path)
    ap.add_argument("--stem", required=True)
    ap.add_argument("--height", type=height_arg, help="metres; left out: the size the model was made at")
    ap.add_argument("--settings", type=Path, required=True)
    a = ap.parse_args(argv)
    try:
        print(json.dumps(rewrite(a.version.resolve(), a.stem, a.height, settings_of(a.settings))))
    except subprocess.CalledProcessError as e:
        raise SystemExit(f"could not copy the game files: {(e.stderr or '').strip()}")
    except (OSError, ValueError, KeyError, StopIteration) as e:
        raise SystemExit(f"{type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
