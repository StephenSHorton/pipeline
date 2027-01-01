"""Reads the moves of a CC0 animal (Quaternius, Ultimate Animated Animal Pack: NOTICE) and keeps only what stages/edit/moves.py needs of
them: turns of the body, how each leg leans and draws up, and when each foot is down. No mesh and no skeleton is kept.

    <py> -I tools/moves_extract.py <horse.glb> <shibainu.glb> --out stages/edit/moves_data

Each file must be named after its animal. The source file is read as data only. Everything is measured against the first moment of
its Idle, which is how the animal stands. In the file it writes, all whole numbers:

  keys, seconds     moments of the move, evenly spaced (30 a second), and its length in milliseconds
  hips              the hips' place, in 1/10,000 of the hip height, from where they stand: x (left), y (up), z (forward)
  turn              for each body bone its turn in the world from standing, x, y, z, w in 1/10,000
  legs              for each leg, seen from the hips or the chest it hangs from and measured from standing: the lean of the whole leg (hip to
                    hock, shoulder to carpus), forward and to the side, in 1/100 degree; how far it is drawn up, 10,000 as it stands;
                    then the lean of the foot (hock to fetlock) and of the toe, forward and to the side
  down              for each leg, the spells its foot is on the ground, start and end in milliseconds (in a loop the end may be past the
                    clip's own)
"""
import argparse
import json
import struct
from pathlib import Path

import numpy as np

MOVES = {"hoof": {"Gallop": "Gallop", "Jump": "Gallop_Jump", "Headbutt": "Attack_Headbutt", "Kick": "Attack_Kick",
                  "Flinch": "Idle_HitReact1", "Death": "Death"},
         "paw": {"Gallop": "Gallop", "Jump": "Gallop_Jump", "Lunge": "Attack", "Flinch": "Idle_HitReact1", "Death": "Death"}}
BODY = {"hips": "Back", "spine_1": "Torso", "spine_2": "Torso2", "chest": "Torso3", "neck_1": "Neck1", "neck_2": "Neck3", "head": "Head"}
# where each stretch of a leg starts and ends: the whole leg, the foot, the toe. The pack gives the same names to different joints: in the
# hoofed animals FrontLowerLeg is the carpus (a horse's knee), in those with paws the elbow, and IKFrontLeg is the wrist, so that a paw has no toe of its own
LEG = {"hoof": [("FrontShoulder", "FrontLowerLeg"), ("FrontLowerLeg", "IKFrontLeg"), ("IKFrontLeg", "FF")],
       "paw": [("FrontUpperLeg", "IKFrontLeg"), ("IKFrontLeg", "FF"), None]}
HIND = [("BackLeg", "BackLowerLeg"), ("BackLowerLeg", "IKBackLeg"), ("IKBackLeg", "FFB")]
LOW = 0.03          # of hip height: a foot under this is down
KIND = {5126: "<f4", 5123: "<u2", 5125: "<u4", 5121: "u1", 5122: "<i2", 5120: "i1"}
WIDTH = {"SCALAR": 1, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class Source:
    def __init__(self, path):
        b = Path(path).read_bytes()
        n = struct.unpack("<I", b[12:16])[0]
        self.J, self.B = json.loads(b[20:20 + n]), b[28 + n:]
        self.nodes = self.J["nodes"]
        self.parent = {c: i for i, x in enumerate(self.nodes) for c in x.get("children", [])}
        self.ix = {x.get("name", ""): i for i, x in enumerate(self.nodes)}
        self.anim = {a["name"]: a for a in self.J["animations"]}

    def numbers(self, i):
        a = self.J["accessors"][i]
        v = self.J["bufferViews"][a["bufferView"]]
        c, d = WIDTH[a["type"]], np.dtype(KIND[a["componentType"]])
        start, step = v.get("byteOffset", 0) + a.get("byteOffset", 0), v.get("byteStride") or c * d.itemsize
        x = np.stack([np.frombuffer(self.B, d, c, start + k * step) for k in range(a["count"])]).astype(float)
        return x / np.iinfo(d).max if a.get("normalized") else x

    def seconds(self, name):
        return max(float(self.numbers(s["input"]).max()) for s in self.anim[name]["samplers"])

    def pose(self, name, t):
        """Every node's place (F, N, 3) and turn as a matrix (F, N, 3, 3) at the times t."""
        F, N = len(t), len(self.nodes)
        T, R, S = np.zeros((F, N, 3)), np.tile([0.0, 0, 0, 1], (F, N, 1)), np.ones((F, N, 3))
        for i, n in enumerate(self.nodes):
            T[:, i], R[:, i], S[:, i] = n.get("translation", [0, 0, 0]), n.get("rotation", [0, 0, 0, 1]), n.get("scale", [1, 1, 1])
        a = self.anim[name]
        for c in a["channels"]:
            s = a["samplers"][c["sampler"]]
            x, y, j = self.numbers(s["input"])[:, 0], self.numbers(s["output"]), c["target"].get("node")
            y = y[1::3] if s.get("interpolation") == "CUBICSPLINE" else y
            if c["target"]["path"] == "rotation":
                for k in range(1, len(y)):
                    y[k] = -y[k] if y[k] @ y[k - 1] < 0 else y[k]
            v = np.stack([np.interp(t, x, y[:, k]) for k in range(y.shape[1])], 1)
            {"rotation": R, "translation": T, "scale": S}[c["target"]["path"]][:, j] = v
        R /= np.linalg.norm(R, axis=2, keepdims=True)
        M = np.zeros((F, N, 4, 4))
        M[..., :3, :3], M[..., :3, 3], M[..., 3, 3] = matrix(R) * S[..., None, :], T, 1
        W, done = np.zeros_like(M), set()

        def go(i):
            if i not in done:
                if i in self.parent:
                    go(self.parent[i])
                    W[:, i] = W[:, self.parent[i]] @ M[:, i]
                else:
                    W[:, i] = M[:, i]
                done.add(i)
        for i in range(N):
            go(i)
        A = W[..., :3, :3]
        return W[..., :3, 3], A / np.linalg.norm(A, axis=-2, keepdims=True)


def matrix(q):
    x, y, z, w = np.moveaxis(q, -1, 0)
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], -1),
                     np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], -1),
                     np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1)], -2)


def turn(R):
    """Matrices (F, 3, 3) as x, y, z, w, each the near one of its two ways to be written."""
    out = []
    for m in R:
        K = np.array([[m[0, 0] - m[1, 1] - m[2, 2], 0, 0, 0], [m[0, 1] + m[1, 0], m[1, 1] - m[0, 0] - m[2, 2], 0, 0],
                      [m[0, 2] + m[2, 0], m[1, 2] + m[2, 1], m[2, 2] - m[0, 0] - m[1, 1], 0],
                      [m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1], np.trace(m)]])
        q = np.linalg.eigh(K)[1][:, -1]
        q = q if q @ (out[-1] if out else [0, 0, 0, 1.0]) >= 0 else -q
        out.append(q)
    return np.array(out)


def lean(v):
    """How far a hanging stretch leans forward and to the left, in degrees."""
    return np.degrees(np.unwrap(np.arctan2(v[..., 2], -v[..., 1]), axis=0)), np.degrees(np.arcsin(np.clip(v[..., 0] / np.linalg.norm(v, axis=-1), -1, 1)))


def spells(s, name, P0, legs, hip, loop):
    T = s.seconds(name)
    t = np.linspace(0, T, int(round(T * 240)) + 1)
    P, _ = s.pose(name, t)
    out = {}
    for leg, (ankle, toe) in legs.items():
        d = np.minimum(P[:, toe, 1] - P0[toe, 1], P[:, ankle, 1] - P0[ankle, 1]) / hip < LOW
        e = np.flatnonzero(np.diff(np.r_[0, d.astype(int), 0]))
        r = [[float(t[a]), float(t[b - 1])] for a, b in zip(e[::2], e[1::2])]
        if loop and len(r) > 1 and r[0][0] == 0 and r[-1][1] > T - 1e-6:       # one spell runs over the join
            r = r[1:-1] + [[r[-1][0], T + r[0][1]]]
        out[leg] = [[int(round(1000 * a)), int(round(1000 * b))] for a, b in r if b - a > 0.02]
    return out


def read(path):
    s = Source(path)
    plan = "hoof" if "Attack_Kick" in s.anim else "paw"
    P0, R0 = (x[0] for x in s.pose("Idle", np.zeros(1)))
    hip = float(np.mean([P0[s.ix[f"{n}.{d}"], 1] for n in ("FrontUpperLeg", "BackLeg") for d in "LR"]))
    ends = {f"{e}_{d.lower()}": (s.ix[f"IK{e.capitalize()}Leg.{d}"], s.ix[("FF." if e == "front" else "FFB.") + d]) for e in ("front", "back") for d in "LR"}
    out = {"animal": Path(path).stem, "plan": plan, "reach": round(1000 * hip / abs(P0[s.ix["Torso3"], 2] - P0[s.ix["Back"], 2])), "moves": {}}
    whole = lambda x: np.round(x).astype(int).tolist()
    for ours, theirs in MOVES[plan].items():
        T = s.seconds(theirs)
        K = int(round(T * 30)) + 1
        P, R = s.pose(theirs, np.linspace(0, T, K))
        D = R @ np.swapaxes(R0, -1, -2)
        o = {"keys": K, "seconds": round(1000 * T), "hips": whole(1e4 * (P[:, s.ix["Back"]] - P0[s.ix["Back"]]) / hip),
             "turn": {k: whole(1e4 * turn(D[:, s.ix[n]])) for k, n in BODY.items()}, "legs": {}}
        for leg in ends:
            e, d = leg.split("_")
            of = np.swapaxes(D[:, s.ix[BODY["chest" if e == "front" else "hips"]]], -1, -2)
            rows = []
            for i, part in enumerate(HIND if e == "back" else LEG[plan]):
                if part is None:
                    rows += [[0] * K, [0] * K]
                    continue
                a, b = (s.ix[f"{n}.{d.upper()}"] for n in part)
                v, v0 = np.einsum("fij,fj->fi", of, P[:, b] - P[:, a]), P0[b] - P0[a]
                f, l = lean(v)
                f0, l0 = lean(v0[None])
                f = f - f0
                rows += [whole(100 * (f - 360 * np.round(f[0] / 360))), whole(100 * (l - l0))]
                if i == 0:
                    rows.append(whole(1e4 * np.linalg.norm(v, axis=1) / np.linalg.norm(v0)))
            o["legs"][leg] = rows
        o["down"] = spells(s, theirs, P0, ends, hip, ours == "Gallop")
        out["moves"][ours] = o
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    for f in a.files:
        d = read(f)
        p = a.out / f"{f.stem}.json"
        p.write_text(json.dumps(d, separators=(",", ":")) + "\n")
        print(p.name, p.stat().st_size, {n: (m["keys"], m["down"]) for n, m in d["moves"].items()})
