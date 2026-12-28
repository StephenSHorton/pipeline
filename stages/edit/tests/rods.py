"""A stand-in maker of inside parts for the tests: a square metal rod along every bone. It proves the store (inside.py, D61)
on any skeleton and on what is not flesh, in a moment. Not a maker the app offers: it is a stick figure, and nothing keeps
a rod under the skin."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import inside as IN  # noqa: E402
from model import Model  # noqa: E402


def put_in(w) -> dict:
    """The rods in a running worker's model: written into its folder, then loaded. Its summary."""
    m = Model.load(w.session / "model")
    IN.put(m, *rods(m), "rods")
    m.write(w.session / "model")
    return w.ok("load")


def regions(m: Model) -> dict[str, str]:
    """bone -> region. A rig from rig_auto: its legs (front_l ...), head, neck, tail and body, each with every bone hung on
    it later. Any other skeleton: body down to where it first branches, then one region a branch, named by its first bone."""
    names = m.bone_names()
    kids = {n: [b["name"] for b in m.bones if b["parent"] == n] for n in names}
    parent = {b["name"]: b["parent"] for b in m.bones}
    out = {n: "body" for n in names}

    def whole(bone, region):
        out[bone] = region
        for k in kids[bone]:
            whole(k, region)

    legs, chains = m.rig.get("legs") or {}, m.rig.get("chains") or {}
    if legs or chains:
        in_chain = {b for ch in chains.values() for b in ch}
        neck = [b for b in chains.get("neck", []) if b in kids]
        for region, top in (("neck", neck[:1]), ("head", neck[-1:]), ("tail", chains.get("tail", [])[:1])):
            for b in top:
                if b in kids:
                    whole(b, region)
        for leg, ch in legs.items():
            top = next((b for b in ch if b in kids), None)
            # a shoulder above the leg's own chain that carries nothing else goes with the leg
            while top and parent[top] and parent[top] not in in_chain and kids[parent[top]] == [top] and parent[parent[top]]:
                top = parent[top]
            if top:
                whole(top, leg)
        return out
    for root in (n for n in names if parent[n] is None):
        at = root
        while len(kids[at]) == 1:
            at = kids[at][0]
        for k in kids[at]:
            whole(k, k)
    return out


def rods(m: Model):
    """A square metal rod along every bone that moves skin, a third as thick as the room round it."""
    from scipy.spatial import cKDTree
    where = regions(m)
    near = cKDTree(np.concatenate([m.P[np.unique(m.F)], m.centroids()]))
    tall = float(np.ptp(m.P[:, 1]))
    parts = []
    for j, b in enumerate(m.bones):
        a, z = np.asarray(b["head"], float), np.asarray(b["tail"], float)
        L = float(np.linalg.norm(z - a))
        if m.W[:, j].max() <= 0.01 or L < 0.005 * tall:
            continue
        d = (z - a) / L
        room = float(np.median(near.query(a + (z - a) * np.linspace(0.1, 0.9, 5)[:, None])[0]))
        r = float(np.clip(room / 3, 0.003 * tall, 0.2 * L))
        e = np.eye(3)[int(np.argmin(np.abs(d)))]
        x = np.cross(d, e)
        x /= np.linalg.norm(x)
        y = np.cross(d, x)
        ring = [r * (x * np.cos(t) + y * np.sin(t)) for t in np.radians([45, 135, 225, 315])]
        V, UV, F = [], [], []

        def quad(p, uv):
            F.extend([[len(V), len(V) + 1, len(V) + 2], [len(V), len(V) + 2, len(V) + 3]])
            V.extend(p), UV.extend(uv)

        lo, hi = a + d * 0.04 * L, z - d * 0.04 * L
        for i in range(4):
            p, q = ring[i], ring[(i + 1) % 4]
            quad([lo + p, lo + q, hi + q, hi + p], [[0.02, 0.98], [0.98, 0.98], [0.98, 0.02], [0.02, 0.02]])
        quad([lo + ring[i] for i in (3, 2, 1, 0)], [[0.3, 0.03]] * 4)
        quad([hi + ring[i] for i in (0, 1, 2, 3)], [[0.3, 0.03]] * 4)
        W = np.zeros((len(V), len(m.bones)))
        W[:, j] = 1
        parts.append({"name": f"rod_{b['name']}", "region": where[b["name"]], "material": "metal",
                      "V": np.array(V), "F": np.array(F), "UV": np.array(UV), "W": W})
    # brushed steel: light and dark lines along the rod, a dark band and a bolt at each end
    pic = np.full((32, 16, 3), (150, 156, 166), np.uint8)
    pic[:, ::4] = (118, 124, 136)
    pic[:, 2::8] = (186, 192, 200)
    for r0 in (4, 26):
        pic[r0:r0 + 2] = (62, 66, 76)
    for y in (1, 29):
        pic[y:y + 2, 7:9] = (222, 196, 120)
    return parts, pic
