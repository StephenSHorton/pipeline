"""Inside parts (docs/decisions.md D61): what is under the skin, kept beside it and never in it. Muscles and bones for an
animal, rods and plates for a robot: the store does not know which.

A part, as a maker hands it over:

    {"name": "femur_l", "region": "back_l", "material": "bone",
     "V": (n, 3) metres in the model's own axes at rest,  "F": (m, 3) triangles over V, wound outward,
     "UV": (n, 2) points on the one picture all the parts share,
     "W": (n, bones) weights over m.bones in their order: at most four a corner, each corner's sum 1}

and one picture for all of them, (h, w, 3 or 4) uint8. A maker is a function (m, args) -> (parts, picture, what else its
answer says), listed in MAKERS; `put` checks what it gives and keeps it on the model as `m.inside`. The parts use the session's own bones and clips
and add none.

The parts are right only for the joints, skin weights and skin shape they were made in. `put` stamps those three; `stale`
says which have changed since, and everything that would draw or write the parts asks it first (`ready`).

`region` groups what a game hides or drops together (half a limb, the head). In a file every region and
material is a mesh of its own (`meshes`), flat shaded. No model, CPU only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from model import Model, Refused, good_name
from raster import turn_to

SHOWS = ("skin", "inside", "half", "cut")
FILES = ("inside.json", "inside.npz", "inside.png")      # beside mesh.npz in model/, only while there are parts
# how a material takes light in a file, (metallic, roughness); a name not here is OTHER. The colour is the picture's
MATERIALS = {"flesh": (0.0, 0.45), "tendon": (0.0, 0.35), "bone": (0.0, 0.7), "horn": (0.0, 0.5), "wound": (0.0, 0.4), "metal": (1.0, 0.35),
             "wood": (0.0, 0.8)}
OTHER = (0.0, 0.8)


# ---- what they were made for -----------------------------------------------------------------------------------------
def stamp(m: Model) -> dict:
    h = lambda *arrays: hashlib.sha256(b"".join(np.ascontiguousarray(a).tobytes() for a in arrays)).hexdigest()
    bones = json.dumps([[b["name"], b["parent"], [float(x) for x in b["head"]], [float(x) for x in b["tail"]]] for b in m.bones])
    return {"joints": hashlib.sha256(bones.encode()).hexdigest(),
            "skin weights": None if m.W is None else h(m.W.astype(np.float64)),
            "skin shape": h(m.P.astype(np.float64), m.F.astype(np.int64))}


def stale(m: Model) -> str | None:
    """Why the parts no longer belong to this skin and skeleton, in words; None when they do (an undo brings that back)."""
    if not m.inside:
        return None
    now = stamp(m)
    changed = [k for k, v in m.inside["stamp"].items() if now.get(k) != v]
    if not changed:
        return None
    what = "joints" if changed == ["joints"] else ", ".join(changed)
    return f"out of date: the {what} changed after the inside parts were made"


def ready(m: Model, what: str) -> dict:
    """The parts, or a refusal: there are none, or they are out of date."""
    if not m.inside:
        raise Refused(f"{what}: this model has no inside parts; inside_make puts them in")
    why = stale(m)
    if why:
        raise Refused(f"{what}: the inside parts are {why}. Make them again with inside_make, take them out with "
                      "inside_remove, or undo")
    return m.inside


# ---- putting in, taking out -------------------------------------------------------------------------------------------
def _hangs(m: Model) -> None:
    if not m.bones or m.W is None:
        raise Refused("inside parts hang on the skeleton: the model needs bones and skin weights first (rig_auto and "
                      "skin_auto, or bone_add and weights)")


def put(m: Model, parts: list[dict], picture: np.ndarray, maker: str) -> None:
    """Keep a maker's parts on the model in place of any there were. Refused, with the part's name, when one is not what
    the file could hold: nothing is mended silently."""
    _hangs(m)
    pic = np.asarray(picture)
    if pic.dtype != np.uint8 or pic.ndim != 3 or pic.shape[2] not in (3, 4) or min(pic.shape[:2]) < 1:
        raise Refused(f"the {maker} maker's picture is not (h, w, 3 or 4) uint8")
    if not parts:
        raise Refused(f"the {maker} maker made no parts for this model")
    out, seen = [], set()
    for p in parts:
        name = p["name"]
        for k in ("name", "region", "material"):
            if not good_name(str(p[k])):
                raise Refused(f"the inside part {name!r} has the {k} {p[k]!r}: use letters, digits, _ and -")
        if name in seen:
            raise Refused(f"two inside parts are named {name}")
        seen.add(name)
        V, F, UV, W = (np.asarray(p[k], float) for k in ("V", "F", "UV", "W"))
        n = len(V)
        if V.shape != (n, 3) or UV.shape != (n, 2) or W.shape != (n, len(m.bones)) or F.ndim != 2 or F.shape[1] != 3 or not len(F):
            raise Refused(f"the inside part {name} has V {V.shape}, F {F.shape}, UV {UV.shape}, W {W.shape}: V is (n, 3), "
                          f"F (m, 3), UV (n, 2) and W (n, {len(m.bones)})")
        if not all(np.isfinite(a).all() for a in (V, UV, W)):
            raise Refused(f"the inside part {name} has a number that is not finite")
        F = F.astype(np.int64)
        if F.min() < 0 or F.max() >= n:
            raise Refused(f"the inside part {name} has a triangle over a corner it does not have")
        if W.min() < 0 or np.abs(W.sum(1) - 1).max() > 1e-4 or int((W > 0).sum(1).max()) > 4:
            raise Refused(f"the inside part {name}'s weights are not at most four bones a corner, none below 0, summing to 1")
        out.append({"name": name, "region": p["region"], "material": p["material"], "V": V, "F": F, "UV": UV, "W": W})
    rgba = np.dstack([pic[..., :3], np.full(pic.shape[:2], 255, np.uint8)])
    m.inside = {"parts": out, "picture": np.ascontiguousarray(rgba), "maker": maker, "stamp": stamp(m)}


def remove(m: Model, region: str | None = None) -> dict:
    """Take the parts out: all, or one region's."""
    if not m.inside:
        raise Refused("there are no inside parts to take out")
    parts = m.inside["parts"]
    have = sorted({p["region"] for p in parts})
    if region is not None and region not in have:
        raise Refused(f"no inside parts in a region named {region!r}", have)
    left = [p for p in parts if region is not None and p["region"] != region]
    m.inside = {**m.inside, "parts": left} if left else None
    return {"removed": len(parts) - len(left), "left": len(left)}


def about(m: Model) -> dict:
    """The summary's `inside`: only there when there are parts."""
    ps = m.inside["parts"]
    return {"parts": len(ps), "regions": sorted({p["region"] for p in ps}), "materials": sorted({p["material"] for p in ps}),
            "triangles": int(sum(len(p["F"]) for p in ps)), "maker": m.inside["maker"], "out_of_date": stale(m)}


# ---- the session folder -----------------------------------------------------------------------------------------------
def write(m: Model, folder: Path) -> None:
    """inside.npz, inside.png and inside.json beside the skin's own files, or none of them."""
    folder = Path(folder)
    if not m.inside:
        for f in FILES:
            (folder / f).unlink(missing_ok=True)
        return
    from PIL import Image
    ps = m.inside["parts"]
    tmp = folder / "inside.tmp.npz"
    np.savez(tmp, **{k: np.concatenate([p[k] for p in ps]) for k in ("V", "F", "UV", "W")})
    tmp.replace(folder / "inside.npz")
    tmp = folder / "inside.tmp.png"
    Image.fromarray(m.inside["picture"]).save(tmp, "PNG")
    tmp.replace(folder / "inside.png")
    doc = {"maker": m.inside["maker"], "stamp": m.inside["stamp"],
           "parts": [{"name": p["name"], "region": p["region"], "material": p["material"], "corners": len(p["V"]),
                      "triangles": len(p["F"])} for p in ps]}
    tmp = folder / "inside.tmp.json"
    tmp.write_text(json.dumps(doc))
    tmp.replace(folder / "inside.json")


def load(folder: Path) -> dict | None:
    folder = Path(folder)
    if not (folder / "inside.json").is_file():
        return None
    from PIL import Image
    doc = json.loads((folder / "inside.json").read_text())
    z = np.load(folder / "inside.npz")
    parts, c, t = [], 0, 0
    for p in doc["parts"]:
        cs, ts = slice(c, c + p["corners"]), slice(t, t + p["triangles"])
        parts.append({"name": p["name"], "region": p["region"], "material": p["material"],
                      "V": z["V"][cs], "F": z["F"][ts], "UV": z["UV"][cs], "W": z["W"][cs]})
        c, t = cs.stop, ts.stop
    return {"parts": parts, "picture": np.asarray(Image.open(folder / "inside.png").convert("RGBA")).copy(),
            "maker": doc["maker"], "stamp": doc["stamp"]}


# ---- for drawing and for a file --------------------------------------------------------------------------------------
def meshes(inside: dict) -> list[dict]:
    """One mesh per region and material: {name, region, material, parts, V, N, UV, W} with a corner per triangle corner
    and the triangle's own normal, regions and materials by name."""
    out = []
    for region, material in sorted({(p["region"], p["material"]) for p in inside["parts"]}):
        ps = [p for p in inside["parts"] if (p["region"], p["material"]) == (region, material)]
        V, UV, W = (np.concatenate([p[k][p["F"].ravel()] for p in ps]) for k in ("V", "UV", "W"))
        T = V.reshape(-1, 3, 3)
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        size = np.linalg.norm(n, axis=1)
        keep = size > 1e-14                      # a triangle with no area has no normal and shows nothing
        c = np.repeat(keep, 3)
        out.append({"name": f"inside_{region}_{material}", "region": region, "material": material,
                    "parts": [p["name"] for p in ps], "V": V[c], "UV": UV[c], "W": W[c],
                    "N": np.repeat(n[keep] / size[keep, None], 3, 0)})
    return [x for x in out if len(x["V"])]


class Half:
    """The skin of the model's right side, cut at its middle, for looking at only: the session's skin is never cut. Each
    corner lies on an edge a-b of the skin, so `mix` gives anything the skin has per corner, posed positions too."""

    def __init__(self, m: Model):
        side = turn_to(m.front()) @ np.array([1.0, 0.0, 0.0])      # toward the model's own left
        s = m.P @ side
        used = s[np.unique(m.F)]
        d = s - (used.min() + used.max()) / 2
        a, b, u, of = [], [], [], []
        for t, tri in enumerate(m.F):
            poly = []
            for i in range(3):
                p, q = tri[i], tri[(i + 1) % 3]
                if d[p] <= 0:
                    poly.append((p, p, 0.0))
                if (d[p] < 0 < d[q]) or (d[q] < 0 < d[p]):
                    poly.append((p, q, d[p] / (d[p] - d[q])))
            for i in range(1, len(poly) - 1):
                for c in (poly[0], poly[i], poly[i + 1]):
                    a.append(c[0]), b.append(c[1]), u.append(c[2])
                of.append(t)
        self.a, self.b, self.u, self.of = np.array(a, int), np.array(b, int), np.array(u), np.array(of, int)
        keep = np.repeat(self._whole(m), 3)
        self.a, self.b, self.u, self.of = self.a[keep], self.b[keep], self.u[keep], self.of[keep[::3]]
        self.F = np.arange(len(self.a)).reshape(-1, 3)

    def _whole(self, m: Model) -> np.ndarray:
        """Which of the cut triangles stay. What the cut takes off its own piece of skin (a bit of a curled tail that crosses the
        middle and comes back) would hang in the air, so of each piece of skin only the largest part is kept."""
        def pieces(P, T):
            _, w = np.unique(np.round(P / max(np.ptp(m.P), 1e-12), 6), axis=0, return_inverse=True)
            T = w.ravel()[T]
            n = int(T.max()) + 1
            G = coo_matrix((np.ones(2 * len(T)), (np.r_[T[:, 0], T[:, 1]], np.r_[T[:, 1], T[:, 2]])), shape=(n, n))
            return connected_components(G, directed=False)[1][T[:, 0]]

        P = self.mix(m.P)
        cut, was = pieces(P, np.arange(len(P)).reshape(-1, 3)), pieces(m.P, m.F)[self.of]
        size = np.bincount(cut, np.linalg.norm(np.cross(P[1::3] - P[::3], P[2::3] - P[::3]), axis=1))
        most = np.zeros(was.max() + 1)
        np.maximum.at(most, was, size[cut])
        return size[cut] >= most[was]

    def mix(self, X: np.ndarray) -> np.ndarray:
        u = self.u.reshape(-1, *([1] * (X.ndim - 1)))
        return X[self.a] * (1 - u) + X[self.b] * u


def half(m: Model) -> Model:
    """A copy of the model with only the half of its skin, to write as a file to look at."""
    h, c = Half(m), m.clone()
    c.P, c.F, c.src, c.sel = h.mix(m.P), h.F, m.src[h.a], {}
    c.A = {k: h.mix(v) for k, v in m.A.items()}
    if "TANGENT" in c.A:
        c.A["TANGENT"][:, 3] = m.A["TANGENT"][h.a, 3]
    c.W = None if m.W is None else h.mix(m.W)
    c.touched()
    return c


# ---- makers -----------------------------------------------------------------------------------------------------------
def anatomy(m: Model, args: dict):
    """The muscle, tendon and bone of a four-legged animal (inside_anatomy.py)."""
    import inside_anatomy
    return inside_anatomy.parts_of(m, args)


MAKERS = {"anatomy": anatomy}


def make(m: Model, args: dict) -> dict:
    maker = args.get("maker") or next(iter(MAKERS))
    if maker not in MAKERS:
        raise Refused(f"no maker of inside parts named {maker!r}", list(MAKERS))
    _hangs(m)
    parts, picture, told = MAKERS[maker](m, args)
    put(m, parts, picture, maker)
    return {**{k: v for k, v in about(m).items() if k != "out_of_date"}, **told}
