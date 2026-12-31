"""A rigged master's skin, joints and clips, made ready for one engine (docs/decisions.md D52). Shared by the Unreal and
Roblox exporters; nothing asset-specific.

The exporters turn the model about its up axis (a quarter turn, so the front lands where the engine wants it) and scale it
(to a real height, and to studs for Roblox). A rigged model gets the same turn and scale baked into every piece of the rig,
with no turned or scaled parent node, because Roblox wants "frozen" bones (scale 1, rotation 0) and its root at the origin:

    S = k R   (R a rotation about +Y whose entries are -1, 0 or 1; k > 0)
    vertices        p -> k R p,  normal n -> R n,  tangent xyz -> R t (w kept: R is a proper rotation)
    a joint's local translation t -> k R t;  rotation q -> r q r*  (r: R as a quaternion);  scale s -> |R| s
    inverse bind matrices   B -> S B S^-1 (exactly what the bind was, turned and scaled)
    clips           the same three rules on every key (and on CUBICSPLINE tangents); times and extras kept

Every world matrix W becomes S W S^-1, so a skinned vertex sum_i w_i W_i B_i p becomes S (sum_i w_i W_i B_i p): the
model moves and bends exactly as the master does, turned and scaled. `root_at_origin` (Roblox) then moves the skeleton's
root to 0, 0, 0 and gives its offset to the root's children, so no joint's place in the world changes; a root that
moves vertices, or that a clip turns or scales, stays where it is and gets a new weightless root at 0, 0, 0 above it.

    rig = read(g); baked = bake(rig, R, k, root_at_origin=False); doc = Builder(); skinned(doc, baked, ...)
"""
from __future__ import annotations

import copy
import json
import math
from dataclasses import dataclass, field

import numpy as np

from glb import GLB, node_matrix

LINEAR, STEP, CUBIC = "LINEAR", "STEP", "CUBICSPLINE"
PATHS = ("translation", "rotation", "scale", "weights")
FLOAT, U8, U16, U32 = 5126, 5121, 5123, 5125
ARRAY, ELEMENTS = 34962, 34963


class RigError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------------------- quaternions
def quat_of(R) -> np.ndarray:
    """A proper rotation matrix as a unit quaternion (x, y, z, w)."""
    R = np.asarray(R, float)
    w = math.sqrt(max(0.0, 1 + R[0, 0] + R[1, 1] + R[2, 2])) / 2
    x = math.copysign(math.sqrt(max(0.0, 1 + R[0, 0] - R[1, 1] - R[2, 2])) / 2, R[2, 1] - R[1, 2])
    y = math.copysign(math.sqrt(max(0.0, 1 - R[0, 0] + R[1, 1] - R[2, 2])) / 2, R[0, 2] - R[2, 0])
    z = math.copysign(math.sqrt(max(0.0, 1 - R[0, 0] - R[1, 1] + R[2, 2])) / 2, R[1, 0] - R[0, 1])
    return np.array([x, y, z, w])


def qmul(a, b) -> np.ndarray:
    """Hamilton product of (x, y, z, w) quaternions, row by row."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    ax, ay, az, aw = np.moveaxis(a, -1, 0)
    bx, by, bz, bw = np.moveaxis(b, -1, 0)
    return np.stack([aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw,
                     aw * bw - ax * bx - ay * by - az * bz], -1)


def qconj(q) -> np.ndarray:
    q = np.array(q, float)
    q[..., :3] *= -1
    return q


def qmat(q) -> np.ndarray:
    return node_matrix({"rotation": [float(v) for v in q]})[:3, :3]


# ------------------------------------------------------------------------------------------------------------ reading
@dataclass
class Channel:
    node: int
    path: str
    interpolation: str
    times: np.ndarray  # (n,)
    values: np.ndarray  # (n, k), or (3n, k) for CUBICSPLINE (in-tangent, value, out-tangent per key)


# what a clip says of its speed, and of when a game changes gait (docs/edit-worker.md, D84), in metres of the file a second
SPEEDS = ("speed_m_per_s", "change_up_m_per_s", "change_down_m_per_s")
# and what else of it a game needs that an engine's own file does not hold, so it goes in the manifest
SAYS = ("move", "gait", *SPEEDS, "left_hind_lands_s")


def said(extras: dict | None) -> dict:
    """What a manifest says of a clip beside its name and length. A speed of 0 is that of a clip that stands, and is left out."""
    return {k: extras[k] for k in SAYS if extras and extras.get(k) is not None and not (k == "speed_m_per_s" and not extras[k])}


@dataclass
class Clip:
    name: str
    channels: list
    extras: dict | None = None

    @property
    def seconds(self) -> float:
        return float(max((c.times.max() for c in self.channels if len(c.times)), default=0.0))


@dataclass
class Rig:
    nodes: list  # every node of the master, as dicts (deep copies)
    scenes: list
    scene: int
    mesh_node: int
    skin: dict  # name, joints, skeleton
    ibm: np.ndarray  # (joints, 4, 4), column vectors (M @ p)
    joints0: np.ndarray  # (vertices, 4) ints
    weights0: np.ndarray  # (vertices, 4) floats, as stored (normalised ints are read as 0..1)
    joints_type: int
    weights_type: int
    weights_normalized: bool
    clips: list = field(default_factory=list)

    @property
    def joints(self) -> list[int]:
        return list(self.skin["joints"])

    def grown(self, grow: float) -> "Rig":
        """This rig, the speeds its clips say made those of a model `grow` times as tall: still metres a second, now of the model as exported."""
        for c in self.clips:
            c.extras = {k: round(v * grow, 4) if k in SPEEDS and isinstance(v, (int, float)) else v for k, v in c.extras.items()} if c.extras else c.extras
        return self

    def root(self) -> int:
        """The skeleton's root joint: the skin's `skeleton` if it is a joint, else the one joint whose parent is no joint."""
        js = set(self.joints)
        parent = {c: i for i, n in enumerate(self.nodes) for c in n.get("children", [])}
        tops = sorted({j for j in js if parent.get(j) not in js})
        sk = self.skin.get("skeleton")
        if sk in js:
            return sk
        if len(tops) != 1:
            raise RigError(f"the skin has {len(tops)} top joints, not one root")
        return tops[0]


def _float_of(g: GLB, i: int) -> np.ndarray:
    a = g.accessor(i).astype(float)
    x = g.J["accessors"][i]
    if x.get("normalized"):
        a /= {U8: 255.0, U16: 65535.0, 5120: 127.0, 5122: 32767.0}[x["componentType"]]
    return a


def read(g: GLB) -> Rig:
    """The rig of a one-mesh, one-primitive, one-skin master. Raises RigError with what is wrong."""
    J = g.J
    skins = J.get("skins") or []
    if len(skins) != 1:
        raise RigError(f"a rigged master has one skin; this one has {len(skins)}")
    mesh_nodes = [i for i, n in enumerate(J.get("nodes", [])) if "mesh" in n]
    if len(mesh_nodes) != 1 or len(J.get("meshes", [])) != 1 or len(J["meshes"][0]["primitives"]) != 1:
        raise RigError("a rigged master has one mesh with one primitive on one node")
    mn = J["nodes"][mesh_nodes[0]]
    if mn.get("skin") != 0:
        raise RigError("the mesh node does not use the skin")
    if any(k in mn for k in ("matrix", "rotation", "scale", "translation")):
        raise RigError("the skinned mesh node has a transform (glTF ignores it; the master contract has none)")
    prim = J["meshes"][0]["primitives"][0]
    a = prim["attributes"]
    for need in ("JOINTS_0", "WEIGHTS_0"):
        if need not in a:
            raise RigError(f"the skinned primitive has no {need}")
    if "JOINTS_1" in a or "WEIGHTS_1" in a:
        raise RigError("more than 4 joints per vertex (JOINTS_1); every engine here takes 4")
    skin = {k: v for k, v in skins[0].items() if k != "inverseBindMatrices"}
    nj = len(skin["joints"])
    if "inverseBindMatrices" in skins[0]:
        ibm = g.accessor(skins[0]["inverseBindMatrices"]).astype(float).reshape(-1, 4, 4).transpose(0, 2, 1)
    else:
        ibm = np.tile(np.eye(4), (nj, 1, 1))
    if len(ibm) != nj:
        raise RigError(f"{len(ibm)} inverse bind matrices for {nj} joints")
    clips = []
    for ai, an in enumerate(J.get("animations", [])):
        chans = []
        for c in an["channels"]:
            s = an["samplers"][c["sampler"]]
            t = c["target"]
            if t.get("node") is None or t["path"] not in PATHS:
                raise RigError(f"clip {an.get('name', ai)}: a channel has no node or an unknown path {t.get('path')}")
            interp = s.get("interpolation", LINEAR)
            if interp not in (LINEAR, STEP, CUBIC):
                raise RigError(f"clip {an.get('name', ai)}: unknown interpolation {interp}")
            chans.append(Channel(t["node"], t["path"], interp, g.accessor(s["input"]).astype(float).ravel(),
                                 _float_of(g, s["output"])))
        clips.append(Clip(an.get("name") or f"clip_{ai}", chans, copy.deepcopy(an.get("extras"))))
    names = [c.name for c in clips]
    if len(set(names)) != len(names):
        raise RigError(f"two clips have the same name: {names}")
    wx = J["accessors"][a["WEIGHTS_0"]]
    return Rig(copy.deepcopy(J["nodes"]), copy.deepcopy(J.get("scenes", [{"nodes": list(range(len(J["nodes"])))}])),
               J.get("scene", 0), mesh_nodes[0], skin, ibm, g.accessor(a["JOINTS_0"]).astype(np.int64),
               _float_of(g, a["WEIGHTS_0"]), J["accessors"][a["JOINTS_0"]]["componentType"], wx["componentType"],
               bool(wx.get("normalized")), clips)


# ------------------------------------------------------------------------------------------------------------- baking
def _conj_node(n: dict, R: np.ndarray, r: np.ndarray, k: float) -> dict:
    n = dict(n)
    if "matrix" in n:
        M = node_matrix(n)
        M[:3, :3] = R @ M[:3, :3] @ R.T
        M[:3, 3] = k * (R @ M[:3, 3])
        n["matrix"] = [float(v) for v in M.T.ravel()]
        return n
    if "translation" in n:
        n["translation"] = [float(v) for v in k * (R @ np.asarray(n["translation"], float))]
    if "rotation" in n:
        n["rotation"] = [float(v) for v in qmul(qmul(r, n["rotation"]), qconj(r))]
    if "scale" in n:
        n["scale"] = [float(v) for v in np.abs(R) @ np.asarray(n["scale"], float)]
    return n


def _conj_values(path: str, v: np.ndarray, R: np.ndarray, r: np.ndarray, k: float) -> np.ndarray:
    if path == "translation":
        return k * (v @ R.T)
    if path == "rotation":
        return qmul(qmul(r, v), qconj(r))
    if path == "scale":
        return v @ np.abs(R).T
    return v.copy()  # morph weights: no direction


def _values_only(c: Channel) -> np.ndarray:
    """Row indices that are values (not CUBICSPLINE tangents)."""
    n = len(c.values)
    return np.arange(1, n, 3) if c.interpolation == CUBIC else np.arange(n)


def _move_root(rig: Rig, root: int) -> dict:
    """Put the root joint at the origin, unturned; its children take its offset (world places unchanged)."""
    n = rig.nodes[root]
    if "matrix" in n:
        M = node_matrix(n)
        t0, R0 = M[:3, 3].copy(), M[:3, :3].copy()
        if not np.allclose(R0 @ R0.T, np.eye(3), atol=1e-6):
            raise RigError("the root joint is scaled; it cannot be moved to the origin")
        q0 = quat_of(R0)
    else:
        t0 = np.asarray(n.get("translation", [0, 0, 0]), float)
        q0 = np.asarray(n.get("rotation", [0, 0, 0, 1]), float)
        if not np.allclose(n.get("scale", [1, 1, 1]), 1, atol=1e-9):
            raise RigError("the root joint is scaled; it cannot be moved to the origin")
        R0 = qmat(q0)
    turned = not np.allclose(R0, np.eye(3), atol=1e-9)
    for c in rig.clips:
        for ch in c.channels:
            if ch.node == root and ch.path in ("rotation", "scale"):
                raise RigError(f"clip {c.name} turns or scales the root joint; it cannot be moved to the origin")
    for ch in (ch for c in rig.clips for ch in c.channels if ch.node == root and ch.path == "translation"):
        idx = _values_only(ch)
        ch.values[idx] -= t0
        if turned:  # the root's own keys move it in its parent's frame: unchanged by its rest turn
            pass
    kids = n.get("children", [])
    for ci in kids:
        cn = rig.nodes[ci]
        if "matrix" in cn:
            M = node_matrix(cn)
            M[:3, :3] = R0 @ M[:3, :3]
            M[:3, 3] = t0 + R0 @ M[:3, 3]
            cn["matrix"] = [float(v) for v in M.T.ravel()]
        else:
            cn["translation"] = [float(v) for v in t0 + R0 @ np.asarray(cn.get("translation", [0, 0, 0]), float)]
            if turned:
                cn["rotation"] = [float(v) for v in qmul(q0, cn.get("rotation", [0, 0, 0, 1]))]
        for ch in (ch for c in rig.clips for ch in c.channels if ch.node == ci):
            if ch.path == "translation":
                if turned:
                    ch.values = ch.values @ R0.T
                ch.values[_values_only(ch)] += t0
            elif ch.path == "rotation" and turned:
                ch.values = qmul(q0, ch.values)
    for key in ("matrix", "translation", "rotation", "scale"):
        n.pop(key, None)
    # the root's bind follows its new place; every other joint's world, and so its bind, is unchanged
    j = rig.joints.index(root) if root in rig.joints else None
    if j is not None:
        rig.ibm[j] = np.eye(4)
    return {"joint": n.get("name") or str(root), "moved_by": [round(float(v), 6) for v in -t0],
            "how": "the root joint is put at 0, 0, 0 with no rotation; its children take its offset, so no other joint "
                   "moves in the world"}


def _stays(rig: Rig, root: int) -> str | None:
    """Why the root joint cannot itself be put at the origin, or None when it can: it moves vertices (Roblox: no weight on
    the root), a clip turns or scales it (an edit may key any bone), or its rest pose is scaled."""
    ri = rig.joints.index(root)
    if bool((rig.weights0[rig.joints0 == ri] > 0).any()):
        return "moves vertices"
    keyed = sorted({c.name for c in rig.clips for ch in c.channels if ch.node == root and ch.path in ("rotation", "scale")})
    if keyed:
        return f"is turned or scaled by the clip(s) {', '.join(keyed)}"
    n = rig.nodes[root]
    M = node_matrix(n)[:3, :3]
    if not np.allclose(M @ M.T, np.eye(3), atol=1e-6):
        return "is scaled at rest"
    return None


def _add_root(rig: Rig, root: int, why: str = "moves vertices") -> dict:
    """A new root joint at the origin above the old one, which cannot be moved itself (see _stays). Appended last, so no
    vertex's joint numbers change."""
    names = {n.get("name") for n in rig.nodes}
    name = next(x for x in ("root", "Root", "rig_root", *(f"root_{i}" for i in range(2, 1000))) if x not in names)
    new = len(rig.nodes)
    rig.nodes.append({"name": name, "children": [root]})
    for sc in rig.scenes:
        sc["nodes"] = [new if i == root else i for i in sc.get("nodes", [])]
    rig.skin["joints"] = rig.joints + [new]
    rig.skin["skeleton"] = new
    rig.ibm = np.concatenate([rig.ibm, np.eye(4)[None]], 0)
    return {"joint": name, "added": True,
            "how": f"the root joint {rig.nodes[root].get('name', root)} {why}, so a new joint {name} with no "
                   "weight is put at 0, 0, 0 above it; no joint moves in the world"}


def bake(rig: Rig, R, k: float, root_at_origin: bool = False) -> tuple[Rig, dict]:
    """A copy of the rig turned by R and scaled by k (see the module's notes). Returns it and what was done."""
    R = np.asarray(R, float)
    if not (np.allclose(R @ R.T, np.eye(3)) and abs(np.linalg.det(R) - 1) < 1e-9):
        raise RigError("the turn is not a proper rotation")
    if not (np.isfinite(k) and k > 0):
        raise RigError(f"scale {k} is not a positive number")
    r = quat_of(R)
    out = copy.deepcopy(rig)
    S = np.eye(4)
    S[:3, :3] = k * R
    Si = np.linalg.inv(S)
    out.nodes = [_conj_node(n, R, r, k) if i != rig.mesh_node else n for i, n in enumerate(out.nodes)]
    out.ibm = np.stack([S @ B @ Si for B in rig.ibm])
    for c in out.clips:
        for ch in c.channels:
            ch.values = _conj_values(ch.path, ch.values, R, r, k)
    done = {"turn": R.astype(int).tolist(), "scale": k,
            "how": "turn and scale baked into the vertices, the joints' rest pose, the inverse bind matrices and every "
                   "key of every clip (no parent node carries them)"}
    if root_at_origin:
        root = out.root()
        why = _stays(out, root)
        done["root"] = _add_root(out, root, why) if why else _move_root(out, root)
    return out, done


# ---------------------------------------------------------------------------------------------------------- posing
def _sample(ch: Channel, t: float) -> np.ndarray:
    ts, v = ch.times, ch.values
    if ch.interpolation == CUBIC:
        v = v[1::3]
    if t <= ts[0]:
        return v[0]
    if t >= ts[-1]:
        return v[-1]
    i = int(np.searchsorted(ts, t, side="right")) - 1
    if ch.interpolation == STEP or ts[i] == t:
        return v[i]
    u = (t - ts[i]) / (ts[i + 1] - ts[i])
    x = v[i] * (1 - u) + v[i + 1] * u  # nlerp for rotations: the same rule on both sides of every comparison
    return x / np.linalg.norm(x) if ch.path == "rotation" else x


def world(rig: Rig, clip: Clip | None = None, t: float = 0.0) -> dict[int, np.ndarray]:
    """Every node's world matrix, posed by `clip` at time t (rest pose without a clip)."""
    nodes = [dict(n) for n in rig.nodes]
    for ch in (clip.channels if clip else []):
        if ch.path != "weights":
            n = nodes[ch.node]
            if "matrix" in n:  # a matrix node that is animated: split it (glTF forbids that; read it anyway)
                raise RigError("an animated node is written as a matrix")
            n[ch.path] = [float(x) for x in _sample(ch, t)]
    W: dict[int, np.ndarray] = {}

    def walk(i, parent):
        W[i] = parent @ node_matrix(nodes[i])
        for c in nodes[i].get("children", []):
            walk(c, W[i])

    kids = {c for n in nodes for c in n.get("children", [])}
    for i in range(len(nodes)):
        if i not in kids:
            walk(i, np.eye(4))
    return W


def skinned(rig: Rig, P: np.ndarray, clip: Clip | None = None, t: float = 0.0) -> np.ndarray:
    """Vertex positions skinned by the rig at that pose (P: the bind-pose positions)."""
    W = world(rig, clip, t)
    M = np.stack([W[j] @ rig.ibm[i] for i, j in enumerate(rig.joints)])  # (joints, 4, 4)
    Ph = np.concatenate([P, np.ones((len(P), 1))], 1)
    out = np.zeros((len(P), 3))
    for s in range(rig.joints0.shape[1]):
        Mi = M[rig.joints0[:, s]]
        out += rig.weights0[:, s:s + 1] * np.einsum("vij,vj->vi", Mi, Ph)[:, :3]
    return out


def poses(rig: Rig) -> list[tuple[str, float]]:
    """The rest pose and every key time of every clip: where a baked rig is compared with its master."""
    out = [("rest", 0.0)]
    for c in rig.clips:
        times = sorted({float(x) for ch in c.channels for x in ch.times})
        out += [(c.name, t) for t in times]
    return out


# --------------------------------------------------------------------------------------------------------- writing
class Builder:
    """A GLB's binary chunk, bufferViews and accessors, built in order."""

    def __init__(self):
        self.blob = bytearray()
        self.views: list[dict] = []
        self.accessors: list[dict] = []

    def view(self, b: bytes, target: int | None = None) -> int:
        self.blob += b"\0" * (-len(self.blob) % 4)
        v = {"buffer": 0, "byteOffset": len(self.blob), "byteLength": len(b)}
        if target:
            v["target"] = target
        self.views.append(v)
        self.blob += b
        return len(self.views) - 1

    def accessor(self, a: np.ndarray, ctype: int, kind: str, target: int | None = None, bounds: bool = False,
                 normalized: bool = False) -> int:
        dt = {FLOAT: "<f4", U8: "u1", U16: "<u2", U32: "<u4"}[ctype]
        a = np.ascontiguousarray(a, dt)
        x = {"bufferView": self.view(a.tobytes(), target), "componentType": ctype, "count": int(len(a)), "type": kind}
        if normalized:
            x["normalized"] = True
        if bounds:
            flat = a.reshape(len(a), -1)
            x["min"] = [float(v) if ctype == FLOAT else int(v) for v in flat.min(0)]
            x["max"] = [float(v) if ctype == FLOAT else int(v) for v in flat.max(0)]
        self.accessors.append(x)
        return len(self.accessors) - 1

    def glb(self, doc: dict) -> bytes:
        doc = dict(doc)
        doc["accessors"], doc["bufferViews"] = self.accessors, self.views
        doc["buffers"] = [{"byteLength": len(self.blob)}]
        text = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
        return GLB(text, bytes(self.blob), doc).to_bytes()


KIND = {1: "SCALAR", 3: "VEC3", 4: "VEC4"}


def skinned_doc(b: Builder, rig: Rig, mesh: dict, name: str, generator: str) -> dict:
    """A glTF document (without materials) holding the baked rig: one skinned mesh, its joints, its skin and every clip.
    `mesh`: POSITION, NORMAL, TANGENT, TEXCOORD_0 (already turned and scaled) and indices. Node order and names are the
    master's, so a joint keeps its index."""
    attrs = {}
    for key, kind in (("POSITION", "VEC3"), ("NORMAL", "VEC3"), ("TANGENT", "VEC4"), ("TEXCOORD_0", "VEC2")):
        attrs[key] = b.accessor(mesh[key], FLOAT, kind, ARRAY, bounds=key == "POSITION")
    jt = rig.joints_type if rig.joints_type in (U8, U16) else U16
    attrs["JOINTS_0"] = b.accessor(rig.joints0, jt, "VEC4", ARRAY)
    if rig.weights_type == FLOAT:
        attrs["WEIGHTS_0"] = b.accessor(rig.weights0, FLOAT, "VEC4", ARRAY)
    else:
        scale = {U8: 255, U16: 65535}[rig.weights_type]
        attrs["WEIGHTS_0"] = b.accessor(np.rint(rig.weights0 * scale), rig.weights_type, "VEC4", ARRAY, normalized=True)
    ix = np.asarray(mesh["indices"]).ravel()
    small = ix.max() < 65536
    prim = {"attributes": attrs, "indices": b.accessor(ix, U16 if small else U32, "SCALAR", ELEMENTS), "material": 0,
            "mode": 4}
    ibm = b.accessor(rig.ibm.transpose(0, 2, 1).reshape(-1, 16), FLOAT, "MAT4")
    nodes = []
    for i, n in enumerate(rig.nodes):
        n = {k: v for k, v in n.items() if k in ("name", "children", "matrix", "translation", "rotation", "scale",
                                                     "mesh", "skin", "extras")}
        if i == rig.mesh_node:
            n.update({"mesh": 0, "skin": 0, "name": name})
        nodes.append(n)
    skin = {"joints": rig.joints, "inverseBindMatrices": ibm}
    for k in ("name", "skeleton"):
        if k in rig.skin:
            skin[k] = rig.skin[k]
    anims = []
    for c in rig.clips:
        samplers, channels = [], []
        for ch in c.channels:
            ti = b.accessor(ch.times, FLOAT, "SCALAR", bounds=True)
            vi = b.accessor(ch.values, FLOAT, KIND.get(ch.values.shape[1], "VEC4"))
            samplers.append({"input": ti, "output": vi, "interpolation": ch.interpolation})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": ch.node, "path": ch.path}})
        a = {"name": c.name, "samplers": samplers, "channels": channels}
        if c.extras is not None:
            a["extras"] = c.extras
        anims.append(a)
    doc = {"asset": {"version": "2.0", "generator": generator}, "scene": rig.scene, "scenes": rig.scenes,
           "nodes": nodes, "meshes": [{"name": name, "primitives": [prim]}], "skins": [skin]}
    if anims:
        doc["animations"] = anims
    return doc


# ------------------------------------------------------------------------------------------------------- checking
def clips_of(rig: Rig) -> list[dict]:
    """What each clip is, for a manifest: name, seconds, frames per second and loop (from the clip's extras, else null), and `said`."""
    out = []
    for c in rig.clips:
        e = c.extras or {}
        out.append({"name": c.name, "seconds": round(c.seconds, 6), "fps": e.get("fps"), "loop": e.get("loop"),
                    **said(e), "channels": len(c.channels)})
    return out


def check(g: GLB, root_at_origin: bool = False, max_influences: int = 4) -> list[dict]:
    """Structural rows for a written skinned GLB: {check, status ok|FAIL|note, msg}."""
    rows = []

    def add(check, ok, msg, note=False):
        rows.append({"check": check, "status": "note" if note else ("ok" if ok else "FAIL"), "msg": msg})

    try:
        rig = read(g)
    except RigError as e:
        add("rig", False, str(e))
        return rows
    nn = len(rig.nodes)
    js = rig.joints
    add("joints", all(0 <= j < nn for j in js) and len(set(js)) == len(js) and rig.mesh_node not in js,
        f"{len(js)} joints, each an existing node, none twice, not the mesh node")
    J0 = rig.joints0
    add("joints", int(J0.min()) >= 0 and int(J0.max()) < len(js), f"JOINTS_0 indices 0..{int(J0.max())} of {len(js)}")
    W = rig.weights0
    s = W.sum(1)
    add("weights", bool(np.all(W >= -1e-6)) and float(np.abs(s - 1).max()) <= 2e-3,
        f"weights are not negative and each vertex's sum to 1 (largest miss {float(np.abs(s - 1).max()):.2e})")
    inf = int((W > 0).sum(1).max())
    add("weights", inf <= max_influences, f"at most {inf} joints move one vertex (engine limit {max_influences})")
    Wd = world(rig)
    bind = max(float(np.abs(Wd[j] @ rig.ibm[i] - np.eye(4)).max()) for i, j in enumerate(js))
    add("inverse_binds", bind < 1e-4, f"each inverse bind matrix undoes its joint's rest pose (largest miss {bind:.1e})"
        if bind < 1e-4 else f"the bind pose is not the rest pose (largest miss {bind:.1e}); allowed by glTF", note=bind >= 1e-4)
    ok_ch, bad = True, []
    for c in rig.clips:
        for ch in c.channels:
            n = len(ch.times)
            want = 3 * n if ch.interpolation == CUBIC else n
            k = {"translation": 3, "rotation": 4, "scale": 3}.get(ch.path)
            good = (0 <= ch.node < nn and n > 0 and len(ch.values) == want and (k is None or ch.values.shape[1] == k)
                    and bool(np.all(np.diff(ch.times) > 0)))
            if not good:
                ok_ch = False
                bad.append(f"{c.name}:{ch.node}.{ch.path}")
    add("clips", ok_ch, f"{len(rig.clips)} clip(s) {[c.name for c in rig.clips]}: every channel targets an existing node, "
                        f"times rise, value counts match" + (f"; wrong: {bad}" if bad else ""))
    if root_at_origin:
        root = rig.root()
        at = Wd[root][:3, 3]
        add("root", float(np.abs(at).max()) < 1e-6 and np.allclose(Wd[root][:3, :3], np.eye(3), atol=1e-6),
            f"root joint {rig.nodes[root].get('name', root)} at {np.round(at, 6).tolist()}, unturned")
        ri = js.index(root)
        w_root = float(W[J0 == ri].sum()) if (J0 == ri).any() else 0.0
        add("root", w_root == 0.0, f"no vertex weight on the root joint (sum {w_root:.3g})")
        frozen = [rig.nodes[j].get("name", j) for j in js
                  if "matrix" in rig.nodes[j] or not np.allclose(rig.nodes[j].get("rotation", [0, 0, 0, 1]), [0, 0, 0, 1], atol=1e-6)
                  or not np.allclose(rig.nodes[j].get("scale", [1, 1, 1]), 1, atol=1e-6)]
        add("frozen", not frozen, "every joint's rest pose has rotation 0 and scale 1" + (f"; not: {frozen}" if frozen else ""))
    return rows


def pose_match(master: GLB, out: GLB, R, k: float) -> tuple[bool, float, int]:
    """Skin the master and the written file at rest and at every key of every clip; the written file's vertices must be
    the master's, turned by R and scaled by k. Returns (all within tolerance, largest miss in the file's units, poses)."""
    a, b = read(master), read(out)
    if [c.name for c in a.clips] != [c.name for c in b.clips]:
        return False, float("inf"), 0
    Pa = master.accessor(master.J["meshes"][0]["primitives"][0]["attributes"]["POSITION"]).astype(float)
    Pb = out.accessor(out.J["meshes"][0]["primitives"][0]["attributes"]["POSITION"]).astype(float)
    R = np.asarray(R, float)
    tall = float(np.ptp(Pa[:, 1])) * k or 1.0
    worst, n = 0.0, 0
    clips_b = {c.name: c for c in b.clips}
    for name, t in poses(a):
        ca = None if name == "rest" else next(c for c in a.clips if c.name == name)
        cb = None if name == "rest" else clips_b[name]
        want = k * (skinned(a, Pa, ca, t) @ R.T)
        got = skinned(b, Pb, cb, t)
        worst = max(worst, float(np.abs(got - want).max()))
        n += 1
    return worst <= 1e-5 * max(tall, 1.0), worst, n
