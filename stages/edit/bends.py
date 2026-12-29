"""Where a four-legged animal bends, for `sculta reduce --rings`: loops of edges round its elbows, knees, stifles and hocks.

The reducer knows nothing of joints, so a cut to 1,100 triangles leaves a limb with whatever edges fell there, and it
creases where it bends. This reads the joints off a first cut of the same model with the body reader rig_auto uses
(body.py), so the rings lie where the skeleton will bend later, and writes the planes in which the reducer must keep a
loop of edges: three round each wrist and hock, square to the limb there, one square ring where a front leg leaves the body
under the elbow, and two at the top of a back leg, the upper of which may tilt to run from the groin up the outside.

It would rather say no than guess: anything but four matching legs with a ring round each wrist and hock is `Unsure`,
and the model keeps the cut it has. No model, CPU only.

    $PY stages/edit/bends.py CUT.glb --out rings.json [--words "Horse"]      exit 3: no joints found, nothing written
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import body as B  # noqa: E402
import mesh as M  # noqa: E402

SIDES = 6            # a ring keeps at least this many sides
APART = 1.25         # rings of one bend lie this many half widths of the limb apart,
SHORT = 0.3          # and no more than this share of the shorter bone
ROOM = 1.45          # a ring may reach this much further on the dense mesh than on the first cut
TILTS = (0, 15, 30, 45)  # degrees the ring at the top of a hind leg may lean up its outside
WIDE = 1.75          # the ring at the top of a hind leg is at most this many times as wide as the leg just under it
FORE = 0.8           # the ring under an elbow lies this far up the free leg: in the armpit its edges are torn by the bend
PAIR = 0.3           # the two legs of a pair may differ by this share in the height of a joint
FACE = 2.0           # the head weighs this much more, so that it does not pay for the rings


class Unsure(ValueError):
    pass


def unit(v):
    v = np.asarray(v, float)
    return v / max(float(np.linalg.norm(v)), 1e-12)


def loop(m: M.Mesh, at, normal):
    """The closed loop in which a plane cuts the surface round `at`: (its points, the furthest one's distance), or None.
    The same rule as the reducer's own (reduce.rs, Loops::cut), without the reach."""
    at, n = np.asarray(at, float), unit(normal)
    h = (m.V - at) @ n
    up = h >= 0
    T = m.T[up[m.T].any(1) & ~up[m.T].all(1)]
    step = {}
    for t in T:
        rise = fall = None
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            if not up[a] and up[b]:
                rise = (a, b)
            elif up[a] and not up[b]:
                fall = (b, a)
        step[rise] = fall
    e1 = unit(np.cross(n, [1, 0, 0] if abs(n[0]) < 0.6 else [0, 1, 0]))
    e2 = np.cross(n, e1)
    best = None
    while step:
        first, e = next(iter(step.items()))
        path = [first]
        del step[first]
        while e in step:
            path.append(e)
            e = step.pop(e)
        if e != first or len(path) < 3:
            continue
        p = np.array([m.V[a] + (m.V[b] - m.V[a]) * (h[a] / (h[a] - h[b])) for a, b in path])
        x, y = (p - at) @ e1, (p - at) @ e2
        x1, y1 = np.roll(x, -1), np.roll(y, -1)
        if abs(np.arctan2(x * y1 - y * x1, x * x1 + y * y1).sum()) < np.pi:
            continue
        far = float(np.linalg.norm(p - at, axis=1).max())
        if best is None or far > best[1]:
            best = (p, far)
    return best


def half_width(p) -> float:
    """Half the width of a loop, by its length."""
    return float(np.linalg.norm(p - np.roll(p, 1, 0), axis=1).sum() / (2 * np.pi))


def _ring(name, m, at, normal, most, sides=SIDES):
    """A ring there when the plane meets a loop no wider than `most`; it goes round the loop's own middle."""
    got = loop(m, at, normal)
    if got is None or half_width(got[0]) > most:
        return None
    mid = got[0].mean(0)
    again = loop(m, mid, normal)
    if again is None:
        mid, again = np.asarray(at, float), got
    return {"name": name, "at": mid, "normal": unit(normal), "reach": ROOM * again[1], "sides": sides, "half": half_width(again[0])}


def plan(m: M.Mesh, words: str | None = None) -> dict:
    """The rings and holds for the reducer, in the mesh's own axes. Raises Unsure when the joints are not certain."""
    try:
        with np.errstate(all="ignore"):
            b = B.read(m, words)
    except (ValueError, IndexError, KeyError, TypeError) as e:  # what the body reader falls over on is no such animal
        raise Unsure(str(e) if type(e) is ValueError else "its body could not be read as a four-legged animal's") from e
    legs = {k: L.joints for k, L in b.legs.items()}
    for end in ("front", "back"):
        l, r = legs[f"{end}_l"], legs[f"{end}_r"]
        for j in ("knee", "ankle"):
            if abs(l[j][1] - r[j][1]) > PAIR * max(l[j][1], r[j][1]):
                raise Unsure(f"the two {end} legs do not match: their {'upper' if j == 'knee' else 'lower'} joints stand at different heights")
        if l["knee"][0] <= r["knee"][0]:
            raise Unsure(f"the two {end} legs are not side by side")
    stand = {end: np.mean([legs[f"{end}_{s}"]["ankle"][2] for s in "lr"]) for end in ("front", "back")}
    if stand["front"] - stand["back"] < 0.25 * b.length:
        raise Unsure("the front and the back legs stand too close together for a four-legged animal")
    rings, no_ring = [], []
    for leg, j in legs.items():
        end, side = leg.split("_")
        upper, lower, foot = unit(j["knee"] - j["ankle"]), unit(j["ankle"] - j["toe"]), None
        low_joint, top_joint = ("wrist", "elbow") if end == "front" else ("hock", "stifle")
        shin, cannon = np.linalg.norm(j["knee"] - j["ankle"]), np.linalg.norm(j["ankle"] - j["toe"])
        # ---- the wrist or hock: the middle ring halves the bend, the outer two lean half way to their own bone
        across = unit(upper + lower)
        # no ring of a leg is wider than this: past it the plane cuts the body too
        most = 0.45 * b.legs[leg].top
        mid = _ring(f"{low_joint}_{side}", m, j["ankle"], across, most)
        if mid is None:
            raise Unsure(f"no closed ring round the {low_joint} of the {end} {'left' if side == 'l' else 'right'} leg")
        step = min(APART * mid["half"], SHORT * min(shin, 1.6 * cannon))
        rings.append(mid)
        for tag, d, bone in (("above", 1, upper), ("below", -1, lower)):
            r = _ring(f"{low_joint}_{side}_{tag}", m, mid["at"] + d * step * bone, unit(across + bone), most)
            rings.append(r) if r else no_ring.append(f"{low_joint}_{side}_{tag}")
        L = b.legs[leg]
        under = next(filter(None, (_ring("", m, B._at(L.line, k * L.top), [0, 1, 0], most) for k in (0.9, 0.8, 0.7, 0.6))), None)
        if under is None:
            no_ring.append(f"{top_joint}_{side}")
            continue
        if end == "front":
            r = _ring(f"elbow_{side}", m, B._at(L.line, FORE * L.top), upper, most)
            rings.append(r) if r else no_ring.append(f"elbow_{side}")
            continue
        most = WIDE * under["half"]
        # ---- the stifle: the highest closed ring on the leg, leaning up its outside, and one below it
        top = None
        outward = np.array([1.0 if side == "l" else -1.0, 0, 0])
        downs = np.linspace(-0.15, 0.6, 16)              # from above the joint, down the bone
        along = [j["knee"] - upper * down * shin for down in downs]
        # the straight line to the joint may leave the limb: then the free leg's own middle line
        for at in along + [B._at(L.line, p[1]) for p in along if p[1] <= L.top]:
            for deg in TILTS:
                n = unit(upper * np.cos(np.radians(deg)) - outward * np.sin(np.radians(deg)))
                r = _ring(f"{top_joint}_{side}", m, at, n, most)
                # the height at which it runs round the back and front of the leg counts, not its outer end
                if r and (top is None or r["at"][1] > top["at"][1] + 1e-6):
                    top = r
            if top:
                break
        if top is None:
            no_ring.append(f"{top_joint}_{side}")
            continue
        rings.append(top)
        gap = float((top["at"] - (mid["at"] + step * upper)) @ upper)      # to the hock's upper ring
        step = min(APART * top["half"], 0.5 * gap)
        r = _ring(f"{top_joint}_{side}_below", m, top["at"] - step * upper, unit(top["normal"] + upper), most) if gap > 0 else None
        rings.append(r) if r else no_ring.append(f"{top_joint}_{side}_below")
    J = b.joints
    skull = np.linalg.norm(J["nose"] - J["head"])
    holds = [{"name": "head", "a": J["head"], "b": J["head"] + 0.85 * (J["nose"] - J["head"]), "radius": 0.45 * skull, "weight": FACE}]
    return {"rings": rings, "hold": holds, "no_ring": no_ring, "plan": b.plan.name}


def load(path) -> M.Mesh:
    """The mesh of a GLB, moved to where its nodes put it and welded."""
    g = M.GLB.load(path)
    W = M.world_matrices(g.J)
    P, F, n = [], [], 0
    for i, node in enumerate(g.J.get("nodes", [])):
        if "mesh" not in node:
            continue
        for prim in g.J["meshes"][node["mesh"]]["primitives"]:
            p = g.accessor(prim["attributes"]["POSITION"]).astype(float)
            f = g.accessor(prim["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in prim else np.arange(len(p)).reshape(-1, 3)
            P.append(p @ W[i][:3, :3].T + W[i][:3, 3])
            F.append(f + n)
            n += len(p)
    if not P:
        raise Unsure("no mesh in the file")
    return M.from_arrays(np.concatenate(P), np.concatenate(F))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cut", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--words")
    a = ap.parse_args(argv)
    a.out.unlink(missing_ok=True)
    try:
        doc = plan(load(a.cut), a.words)
    except Unsure as e:
        print(f"  note  [rings] no rings of edges at the joints: {e}. The cut stays as it is")
        return 3
    a.out.write_text(json.dumps(doc, indent=1, default=lambda v: np.round(v, 6).tolist()) + "\n")
    miss = f"; none at {', '.join(doc['no_ring'])}, where the plane cuts the body too" if doc["no_ring"] else ""
    print(f"  ok    [rings] four legs found: {len(doc['rings'])} rings of edges to keep where they bend{miss}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
