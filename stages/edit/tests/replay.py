#!/usr/bin/env python3
"""The bark on the farm dog, as the calls of docs plan "parity" section 1 with fixed numbers: open the dog's mouth and
key a Bark clip, then check and save. Fixed numbers were read once from the dog's Version 2 with look (ticks), slice
and paint_at; they are the replay's, never a rule for other models.

Two ways to run it:
  - through the worker directly (the tests): `calls(...)` gives (command, args) in order, `run_worker(...)` drives
    stages/edit/worker.py with them;
  - through the app's HTTP commands (a dev bridge on a scratch copy of the farm set):
        replay.py --url http://127.0.0.1:PORT --asset "<set>/dog" [--from 2] [--out FOLDER]
    every call is a POST /api/<name>, as curl sends it; nothing else. `show` is never called (it brings the app
    forward); write_files is called and must refuse a rigged version in words.
No model, no window.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

# the lower jaw: below a plane along the painted lips (rising a little towards the nose), inside a box round the
# muzzle (behind it the throat, which stays); the upper lip: the same box above that plane. The cut runs only where
# the two meet (the lip line), so the jaw stays joined at its hinge and the dog stays one piece.
LIP = {"point": [0, 0.507, 0.43], "normal": [0, 1, -0.15]}
BOX = {"min": [-0.07, 0.46, 0.395], "max": [0.07, 0.53, 0.52]}
JAW = {"and": [{"box": BOX}, {"plane": {**LIP, "side": "below"}}]}
UPPER = {"and": [{"box": BOX}, {"plane": {**LIP, "side": "above"}}]}
HINGE, CHIN = [0, 0.505, 0.395], [0, 0.49, 0.48]
MUZZLE = {"min": [-0.07, 0.46, 0.38], "max": [0.07, 0.58, 0.52]}
SIDE_CAM = {"from": [-0.3, 0.5, 0.44], "at": [0, 0.5, 0.44]}
LOW_CAM = {"from": [-0.25, 0.42, 0.75], "at": [0, 0.5, 0.45]}


def bark_keys():
    """Two barks in 1.6 s: the head draws back before each (anticipation), the jaw snaps open past its mark (back) and
    closes, the neck follows; every channel ends where it starts, so the loop closes."""
    jaw, head, neck = [[0, 0]], [[0, 0]], [[0, 0]]
    for tb in (0.35, 0.95):
        jaw += [[tb - 0.2, 0], [tb - 0.02, 0, "hold"], [tb + 0.07, 28, "back"], [tb + 0.3, 0, "inout"]]
        head += [[tb - 0.2, 0], [tb - 0.05, 7, "out"], [tb + 0.09, -11, "back"], [tb + 0.38, 0, "inout"]]
        neck += [[tb - 0.2, 0], [tb - 0.05, 4, "out"], [tb + 0.09, -6, "back"], [tb + 0.38, 0, "inout"]]
    for k in (jaw, head, neck):
        k.append([1.6, 0])
        for key in k:
            key[0] = round(key[0], 3)
    return jaw, head, neck


def calls():
    """The edit calls after edit_open, in order: (command, args without session)."""
    jaw, head, neck = bark_keys()
    return [
        ("look", {"views": ["front", "right", "top"], "ticks": True}),
        ("look", {"views": [SIDE_CAM], "ticks": True, "size": 768}),
        ("slice", {"axis": "y", "bins": 24, "within": MUZZLE}),
        ("paint_at", {"box": {"min": [-0.07, 0.47, 0.40], "max": [0.07, 0.52, 0.47]}}),
        ("select", {"name": "lower_jaw", "where": JAW}),
        ("select", {"name": "upper_lip", "where": UPPER}),
        ("cut", {"between": ["lower_jaw", "upper_lip"], "cap": {"paint": "darkest", "inside": True}}),
        ("look", {"views": [SIDE_CAM, LOW_CAM], "highlight": "lower_jaw", "ticks": True}),
        ("rig_auto", {}),
        ("bone_set", {"name": "jaw", "head": HINGE, "tail": CHIN}),
        ("skin_auto", {}),
        ("weights", {"bone": "jaw", "select": "lower_jaw", "value": 1, "blend": 0.01}),
        ("weights", {"bone": "head", "select": "upper_lip_cap", "value": 1}),
        ("clip", {"name": "Bark", "seconds": 1.6, "fps": 30, "loop": True}),
        ("keys", {"clip": "Bark", "bone": "jaw", "channel": "rx", "keys": jaw}),
        ("keys", {"clip": "Bark", "bone": "head", "channel": "rx", "keys": head}),
        ("keys", {"clip": "Bark", "bone": "neck_1", "channel": "rx", "keys": neck}),
        ("frames", {"clip": "Bark", "count": 8, "view": "right"}),
        ("look", {"views": [LOW_CAM, SIDE_CAM], "clip": "Bark", "time": 0.42}),
        ("look", {"views": [SIDE_CAM], "colour_by": "part", "ticks": True}),
        ("check_motion", {"clip": "Bark"}),
    ]


def run_worker(w, open_args: dict) -> dict:
    """Run the replay on a driver.Worker; returns every answer by step."""
    out = {"open": w.ok("open", **open_args)}
    for k, (cmd, args) in enumerate(calls()):
        out[f"{k:02d}-{cmd}"] = w.ok(cmd, **args)
    return out


# ---- over HTTP ----------------------------------------------------------------------------------------------------

def post(url: str, name: str, args: dict, ok: bool = True):
    req = urllib.request.Request(f"{url}/api/{name}", data=json.dumps(args).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            body = json.loads(r.read() or b"null")
            status = r.status
    except urllib.error.HTTPError as e:
        body, status = json.loads(e.read() or b"null"), e.code
    print(f"POST /api/{name} {json.dumps(args)[:160]} -> {status}", flush=True)
    if ok and status != 200:
        raise SystemExit(f"{name} refused: {body}")
    return status, body


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--url", required=True)
    ap.add_argument("--asset", required=True)
    ap.add_argument("--from", dest="frm", type=int, default=2)
    ap.add_argument("--out", type=Path, help="write every answer here as replay.json")
    a = ap.parse_args(argv)
    log = []
    with urllib.request.urlopen(f"{a.url}/api", timeout=30) as r:
        index = json.loads(r.read())
    log.append({"call": "GET /api", "commands": len(index.get("commands", []))})
    _, vs = post(a.url, "list_versions", {"asset": a.asset})
    log.append({"call": "list_versions", "answer": vs})
    _, op = post(a.url, "edit_open", {"asset": a.asset, "from": a.frm, "by": "edit worker replay"})
    s = op["session"]
    log.append({"call": "edit_open", "answer": op})
    for cmd, args in calls():
        _, ans = post(a.url, cmd, {"session": s, **args})
        log.append({"call": cmd, "args": args, "answer": ans})
    _, saved = post(a.url, "edit_save", {"session": s, "why": "Mouth opens; Bark clip (two barks, no sound)",
                                         "by": "edit worker replay"})
    log.append({"call": "edit_save", "answer": saved})
    st, wf = post(a.url, "write_files", {"asset": a.asset, "n": saved["n"]}, ok=False)
    log.append({"call": "write_files", "status": st, "answer": wf})
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "replay.json").write_text(json.dumps(log, indent=1) + "\n")
    print(json.dumps({"saved": saved, "write_files": wf}, indent=1)[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
