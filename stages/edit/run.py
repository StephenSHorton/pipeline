#!/usr/bin/env python3
"""Step animate: give a four-legged animal its own skeleton, skin and clips, and check them.

    $PY stages/animate/run.py MASTER.glb --out DIR [--words "Dog"] [--height-file height.json]
        [--concept VERSION/concept] [--clips Walk,Jog,Idle,Sit,Bark] [--stem dog]

Reads one master-style GLB (one mesh, +Z front, +Y up, feet on y = 0: export/<stem>/master.glb). Writes into DIR:
<stem>_animated.glb (the same mesh, material and textures, skinned, one animation per clip; where the generator
sealed a mouth or grew a tail onto the legs the surface is cut there and closed, openings.py, so a few triangles
are added), animate.json (what was
found, the skeleton, every clip's timing, and the check) and prints the check's lines. Exit 1 when a check fails.

The skeleton is the animal's own (body.py, skeleton.py), the skin heat-diffused per body part (skin.py), and the
clips made for it (motion.py), timed from its real size: height.json's metres when given (docs/decisions.md D31),
else the file's own. Clip choice, when not given: Walk, Trot and Idle for every animal; Sit and Bark for a dog-like
animal (paws), Eat for a hooved one. No model, CPU only, no window.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import body as B  # noqa: E402
import check as C  # noqa: E402
import mesh as M  # noqa: E402
import motion as MO  # noqa: E402
import trot as TR  # noqa: E402
import walk as WK  # noqa: E402
import openings as OP  # noqa: E402
import skeleton as SK  # noqa: E402
import skin as SKIN  # noqa: E402
import tail_clear as TC  # noqa: E402
import views as VW  # noqa: E402
import write as WR  # noqa: E402

VERSION = 1
ALL = ("Walk", "Jog", "Idle", "Sit", "Bark", "Eat")
SIT_TURNED = 8   # a seat may turn over this many small triangles at its deepest (where the folded hind legs meet)


def skin_at(m, sk, W, clip, f):
    """The welded spots skinned at one key of a clip (linear blend, as an engine does)."""
    Pw, Qw = MO.fk(sk, clip.local[f:f + 1], clip.hips_t[f:f + 1])
    X = np.zeros_like(m.V)
    for j in np.where(W.max(0) > 0)[0]:
        X += W[:, j:j + 1] * (MO.Q.rot(Qw[0, j], m.V - sk.pos[j]) + Pw[0, j])
    return X


def tail_off_ground(m, sk, W, clip, part, tails, clear=0.003):
    """Where the tail's skin would go under the ground, swing it back and up at its root just enough, eased in and
    out over neighbouring keys (a tail that hangs to the ground otherwise scrapes through it when the hips dip)."""
    F = len(clip.local) - 1
    length = sum(sk.length(j) for j in tails)
    lift = np.zeros(F)
    base = clip.local[:, tails[0]].copy()
    for _ in range(6):
        low = np.array([skin_at(m, sk, W, clip, f)[part, 1].min() for f in range(F)])
        need = np.maximum(clear - low, 0)
        if need.max() < 0.0005:
            break
        lift += 1.5 * need / max(length, 1e-6)
        k = np.exp(-0.5 * (np.arange(-6, 7) / 2.0) ** 2)
        eased = np.maximum(np.convolve(np.r_[lift[-6:], lift, lift[:6]], k / k.sum(), "valid"), lift)
        q = MO.Q.axis(MO.X, np.r_[eased, eased[:1]])
        clip.local[:, tails[0]] = MO.Q.norm(MO.Q.mul(base, q))
    return clip


def held_pose_faults(m, sk, W, clip, skip=None) -> tuple[int, float]:
    """At the clip's most bent key (the one farthest from rest): triangles turned over, and the lowest point; spots
    in `skip` (the tail, which the springs and the ground lift move afterwards) are left out of both."""
    far = int(np.argmax([MO.Q.angle(clip.local[f]).sum() for f in range(len(clip.local))]))
    X = skin_at(m, sk, W, clip, far)
    T = m.T
    n0 = np.cross(m.V[T[:, 1]] - m.V[T[:, 0]], m.V[T[:, 2]] - m.V[T[:, 0]])
    n1 = np.cross(X[T[:, 1]] - X[T[:, 0]], X[T[:, 2]] - X[T[:, 0]])
    a0 = np.linalg.norm(n0, axis=1)
    cos = np.einsum("ij,ij->i", n0, n1) / np.maximum(a0 * np.linalg.norm(n1, axis=1), 1e-12)
    big = a0 > np.percentile(a0, 10)
    keep = np.ones(len(T), bool) if skip is None else ~skip[T].any(1)
    low = X[~skip, 1].min() if skip is not None and (~skip).any() else X[:, 1].min()
    return int(((cos < -0.5) & big & keep).sum()), float(low)


def surface_paint(g):
    """The master's per-corner texture points and normals, and its base colour pixels (None where it has none)."""
    node = next(n for n in g.J["nodes"] if "mesh" in n)
    att = g.J["meshes"][node["mesh"]]["primitives"][0]["attributes"]
    prim = g.J["meshes"][node["mesh"]]["primitives"][0]
    n = g.J["accessors"][att["POSITION"]]["count"]
    uv = g.accessor(att["TEXCOORD_0"]).astype(float) if "TEXCOORD_0" in att else np.zeros((n, 2))
    nrm = g.accessor(att["NORMAL"]).astype(float) if "NORMAL" in att else None
    tex = None
    mat = g.J.get("materials", [{}])[prim.get("material", 0)] if g.J.get("materials") else {}
    bc = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
    if bc is not None and "TEXCOORD_0" in att:
        tex = g.texture_pixels(bc["index"])
    return uv, nrm, tex


def default_clips(plan: B.Plan) -> list[str]:
    return ["Walk", "Jog", "Idle"] + (["Eat"] if plan is B.UNGULIGRADE else ["Sit", "Bark"])


def make(model: Path, out: Path, words: str | None = None, real_height: float | None = None,
         clips: list[str] | None = None, stem: str | None = None, concept: Path | None = None) -> dict:
    t0 = time.monotonic()
    m, g = M.load(model)
    drawing = VW.read(concept)
    b = B.read(m, words, drawing)
    # open what the generator sealed: the mouth (unless the model has one open) and a tail grown onto the legs
    file_uv, file_nrm, tex = surface_paint(g)
    mouth = None if b.mouth_open or file_nrm is None else OP.open_mouth(m, b, file_uv, file_nrm, tex)
    tail_cut = OP.free_tail(m, b)
    sk = SK.build(b)
    W, skin_rep = SKIN.weights(m, sk, b)
    W = OP.hold(W, sk, mouth)
    scale = (real_height / m.height) if real_height else 1.0
    sole = {leg: float(m.V[b.parts[leg], 1].min()) for leg in sk.legs}   # how far each paw stands above the ground
    rig = MO.Rig(sk, scale, sole, b.plan.toe_fold)
    names = clips or default_clips(b.plan)
    bad = [c for c in names if c not in ALL]
    if bad:
        raise SystemExit(f"no such clip: {', '.join(bad)} (clips: {', '.join(ALL)})")
    V = m.V
    rest_parts = np.zeros(len(V), bool)
    for k, mask in b.parts.items():
        rest_parts |= mask
    hips = sk.pos[sk.ix("hips")]
    behind = (V[:, 2] < hips[2]) & ~rest_parts
    rump = V[behind][np.argmin(V[behind][:, 1])] if behind.any() else hips - [0, 0.5 * hips[1], 0]
    out_clips = []
    for c in names:
        if c == "Walk":
            clip = WK.fitted(sk, scale, sole, WK.BEND[b.plan.name], WK.HANGING if any("hangs down" in n for n in b.notes) else 1.0,
                             plan=b.plan.name)
        elif c == "Jog":
            clip = TR.fitted(sk, scale, sole, WK.HANGING if any("hangs down" in n for n in b.notes) else 1.0, plan=b.plan.name)
        elif c == "Idle":
            clip = MO.idle(rig)
        elif c == "Sit":
            # as deep a seat as this mesh's skin takes: the deepest of these that turns over no more than a few small
            # triangles and puts nothing under the ground; else the one that turns over fewest
            tried = []
            for depth in (1.0, 0.85, 0.7, 0.55, 0.4):
                clip = MO.sit(rig, rump, depth)
                turned, low = held_pose_faults(m, sk, W, clip, b.parts.get("tail"))
                clip.info.update(turned_over=turned, lowest_cm=round(low * 100, 2))
                tried.append((turned + (100 if low <= -0.004 * m.height else 0), -depth, clip))
                if turned <= SIT_TURNED and low > -0.004 * m.height:
                    break
            else:
                clip = min(tried, key=lambda x: (x[0], x[1]))[2]
        elif c == "Bark":
            clip = MO.bark(rig)
        else:
            clip = MO.eat(rig, sk.tip[sk.ix("head")])
        chains = {"tail": (sk.chains.get("tail", []), 2.2 if "hangs down" not in " ".join(b.notes) else 1.2)}
        for s in ("l", "r"):
            if f"ear_{s}" in sk.chains:
                chains[f"ear_{s}"] = (sk.chains[f"ear_{s}"], 4.0)
        # the tail's end never goes lower than it hangs at rest (a hanging tail skims the ground) nor under 4% of height
        tails = sk.chains.get("tail", [])
        tip_y = float(sk.tip[tails[-1]][1]) if tails else 0.0
        floor = (tip_y + 0.01 * m.height if tip_y < 0.1 * m.height else 0.04 * m.height) if tails else 0.0
        clip = MO.springs(sk, clip, chains, floor=floor)
        if tails and "tail" in b.parts:
            clip = tail_off_ground(m, sk, W, clip, b.parts["tail"], tails)
        if clip.extras.get("loop"):
            clip = TC.cleared(clip, sk, V, m.T, W)
        out_clips.append(MO.close(clip))
    stem = stem or model.parent.name or "model"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{stem}_animated.glb"
    found = {leg: L.found for leg, L in b.legs.items()}
    WR.write(g, sk, W[m.corner_of], out_clips, path,
             extras={"version": VERSION, "skeleton": "own, fitted to this mesh", "clips": names}, mesh=m)
    rep = C.check(path)
    doc = {"version": VERSION, "model": model.name, "out": path.name, "words": words, "real_height_m": real_height,
           "drawing": drawing,
           "scale_real_per_file": round(scale, 4), "plan": b.plan.name, "notes": b.notes, "mouth_open": b.mouth_open,
           "openings": {"mouth": mouth["report"] if mouth else None, "tail": tail_cut["report"] if tail_cut else None},
           "found": found, "bones": sk.names, "parents": sk.parent,
           "joints": {n: [round(float(x), 4) for x in sk.pos[j]] for j, n in enumerate(sk.names)},
           "skin": skin_rep, "clips": {c.name: {"extras": c.extras, **c.info} for c in out_clips}, "check": rep,
           "seconds": round(time.monotonic() - t0, 1)}
    (out / "animate.json").write_text(json.dumps(doc, indent=1, default=float) + "\n")
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("model", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--words")
    ap.add_argument("--height-file", type=Path, help="the asset's height.json (real height in metres)")
    ap.add_argument("--clips", help="comma-separated: " + ", ".join(ALL))
    ap.add_argument("--stem")
    ap.add_argument("--concept", type=Path, help="the version's concept folder (concept.json, views/): the drawn side views")
    a = ap.parse_args(argv)
    h = None
    if a.height_file and a.height_file.is_file():
        h = float(json.loads(a.height_file.read_text())["metres"])
    doc = make(a.model, a.out, a.words, h, a.clips.split(",") if a.clips else None, a.stem, a.concept)
    for n in doc["notes"]:
        print(f"  note  [animate] {n}")
    for r in doc["check"]["rows"]:
        print(f"  {r['status']:<5} [{r['tag']}] {r['text']}")
    return 1 if doc["check"]["fails"] else 0


if __name__ == "__main__":
    sys.exit(main())
