"""Read back a binary FBX (7.0 to 7.4) with nothing of fbx.py: for engines.measured, check_sbox.py and the tests.

    x = read(path)      ->  Fbx: points, faces, uvs, normals, bones, skin, takes, settings
    x.pose(take, t)     ->  every bone's world matrix at a time; x.skinned(take, t) -> the mesh's points

Written from the published layout (https://code.blender.org/2013/08/fbx-binary-file-format-specification/). It does the
little our own file needs: one mesh, plain bones (no pivots, no pre-turns: refused, not ignored), curves of straight lines."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np

SECOND = 46186158000


class Bad(ValueError):
    pass


class Rec:
    def __init__(self, name, props, kids):
        self.name, self.props, self.kids = name, props, kids

    def all(self, name):
        return [k for k in self.kids if k.name == name]

    def one(self, name):
        got = self.all(name)
        if len(got) != 1:
            raise Bad(f"{self.name} has {len(got)} {name} records, not one")
        return got[0]

    def value(self, name):
        return self.one(name).props[0]

    def p70(self) -> dict:
        got = self.all("Properties70")
        return {p.props[0]: p.props[4:] for p in got[0].kids} if got else {}


def _props(b, at, n):
    out = []
    for _ in range(n):
        c = chr(b[at])
        at += 1
        if c in "CYIFDL":
            f = {"C": "<?", "Y": "<h", "I": "<i", "F": "<f", "D": "<d", "L": "<q"}[c]
            out.append(struct.unpack_from(f, b, at)[0])
            at += struct.calcsize(f)
        elif c in "SR":
            m = struct.unpack_from("<I", b, at)[0]
            raw = b[at + 4:at + 4 + m]
            out.append(raw.decode() if c == "S" else raw)
            at += 4 + m
        elif c in "fdilb":
            m, packed, size = struct.unpack_from("<3I", b, at)
            raw = b[at + 12:at + 12 + size]
            dt = {"f": "<f4", "d": "<f8", "i": "<i4", "l": "<i8", "b": "u1"}[c]
            a = np.frombuffer(zlib.decompress(raw) if packed else raw, dt)
            if len(a) != m:
                raise Bad("an array is not as long as it says")
            out.append(a)
            at += 12 + size
        else:
            raise Bad(f"unknown property type {c!r}")
    return out, at


def _records(b, at, stop):
    out = []
    while at < stop:
        end, n, size, k = struct.unpack_from("<3IB", b, at)
        if end == 0:
            return out, at + 13
        name = b[at + 13:at + 13 + k].decode()
        props, now = _props(b, at + 13 + k, n)
        if now != at + 13 + k + size or end > stop:
            raise Bad(f"record {name} does not end where it says")
        kids = []
        if now < end:
            kids, now = _records(b, now, end)
            if now != end:
                raise Bad(f"record {name}'s children do not end with it")
        out.append(Rec(name, props, kids))
        at = end
    return out, at


def euler(d) -> np.ndarray:
    x, y, z = np.radians(np.asarray(d, float))
    cx, sx, cy, sy, cz, sz = np.cos(x), np.sin(x), np.cos(y), np.sin(y), np.cos(z), np.sin(z)
    return (np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
            @ np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]))


def local(t, r, s) -> np.ndarray:
    M = np.eye(4)
    M[:3, :3] = euler(r) @ np.diag(s)
    M[:3, 3] = t
    return M


class Fbx:
    PARTS = ("Lcl Translation", "Lcl Rotation", "Lcl Scaling")

    def __init__(self, path):
        b = Path(path).read_bytes()
        if b[:23] != b"Kaydara FBX Binary  \x00\x1a\x00":
            raise Bad("not a binary FBX")
        self.version = struct.unpack_from("<I", b, 23)[0]
        if not 7000 <= self.version < 7500:
            raise Bad(f"FBX version {self.version} is not read here")
        self.top = Rec("", [], _records(b, 27, len(b))[0])
        self.settings = {k: v[0] for k, v in self.top.one("GlobalSettings").p70().items() if v}
        self.objects = {o.props[0]: o for o in self.top.one("Objects").kids}
        if len(self.objects) != len(self.top.one("Objects").kids):
            raise Bad("two objects have one id")
        self.links = [(c.props[1], c.props[2], c.props[3] if len(c.props) > 3 else None) for c in self.top.one("Connections").kids]
        for a, z, _ in self.links:
            if a not in self.objects or (z and z not in self.objects):
                raise Bad("a link names an object that is not there")
        self._mesh()
        self._bones()
        self._skin()
        self._takes()

    # ---- helpers
    def name(self, i):
        return self.objects[i].props[1].split("\x00\x01")[0]

    def into(self, i, kind, sub=None):
        """The objects of a kind linked into object i, with the property they are linked to."""
        return [(a, p) for a, z, p in self.links if z == i and self.objects[a].name == kind and (sub is None or self.objects[a].props[2] == sub)]

    def of(self, kind, sub=None):
        return [i for i, o in self.objects.items() if o.name == kind and (sub is None or o.props[2] == sub)]

    # ---- parts
    def _mesh(self):
        g = self.of("Geometry", "Mesh")
        if len(g) != 1:
            raise Bad(f"{len(g)} meshes, not one")
        self.geometry, r = g[0], self.objects[g[0]]
        self.points = r.value("Vertices").reshape(-1, 3).astype(float)
        ix = r.value("PolygonVertexIndex").astype(np.int64)
        if len(ix) % 3 or (ix[2::3] >= 0).any() or (ix[0::3] < 0).any() or (ix[1::3] < 0).any():
            raise Bad("a face is not a triangle")
        self.faces = np.where(ix < 0, -ix - 1, ix).reshape(-1, 3)
        if self.faces.max() >= len(self.points):
            raise Bad("a face names a point that is not there")
        n = r.one("LayerElementNormal")
        u = r.one("LayerElementUV")
        for x in (n, u):
            if x.value("MappingInformationType") != "ByPolygonVertex":
                raise Bad(f"{x.name} is not a value a corner")
        self.normals = n.value("Normals").reshape(-1, 3, 3).astype(float)
        self.uvs = u.value("UV").reshape(-1, 2)[u.value("UVIndex")].reshape(-1, 3, 2).astype(float)
        self.materials = [self.name(i) for i in self.of("Material")]
        self.textures = [self.objects[i].value("RelativeFilename") for i in self.of("Texture")]

    def _bones(self):
        models = self.of("Model")
        for i in models:
            odd = set(self.objects[i].p70()) & {"PreRotation", "PostRotation", "RotationOffset", "RotationPivot", "ScalingOffset", "ScalingPivot",
                                                "GeometricTranslation", "GeometricRotation", "GeometricScaling", "RotationOrder"}
            if odd:
                raise Bad(f"{self.name(i)} has {sorted(odd)}, which is not read here")
        self.up = {a: z for a, z, p in self.links if p is None and a in models and (z == 0 or z in models)}
        self.rest = {i: [np.array(self.objects[i].p70().get(k, d), float) for k, d in zip(self.PARTS, ([0] * 3, [0] * 3, [1] * 3))] for i in models}
        self.mesh_node = next(i for i in models if self.into(i, "Geometry"))
        self.bones = {self.name(i): i for i in models if self.objects[i].props[2] in ("LimbNode", "Null")}
        if len(self.bones) != sum(self.objects[i].props[2] in ("LimbNode", "Null") for i in models):
            raise Bad("two bones have one name")

    def _skin(self):
        self.skin = []  # (bone, points, weights, mesh to bone, bone to world), the matrices for column vectors
        for d, _ in self.into(self.geometry, "Deformer", "Skin"):
            for c, _ in self.into(d, "Deformer", "Cluster"):
                r = self.objects[c]
                bone, = [a for a, _ in self.into(c, "Model")]
                self.skin.append((bone, r.value("Indexes"), r.value("Weights"), r.value("Transform").reshape(4, 4).T, r.value("TransformLink").reshape(4, 4).T))
        self.bind = {}
        for i in self.of("Pose", "BindPose"):
            self.bind.update({p.value("Node"): p.value("Matrix").reshape(4, 4).T for p in self.objects[i].all("PoseNode")})

    def _takes(self):
        self.takes = []
        for s in self.of("AnimationStack"):
            p = self.objects[s].p70()
            curves = {}
            for lay, _ in self.into(s, "AnimationLayer"):
                for cn, _ in self.into(lay, "AnimationCurveNode"):
                    to, = [(z, q) for a, z, q in self.links if a == cn and z != lay]
                    for cu, axis in self.into(cn, "AnimationCurve"):
                        r = self.objects[cu]
                        t, v = r.value("KeyTime"), r.value("KeyValueFloat")
                        if len(t) != len(v) or (np.diff(t) <= 0).any():
                            raise Bad("a curve's keys are not one after the other")
                        curves[(to[0], to[1], "XYZ".index(axis[-1]))] = (t / SECOND, v.astype(float))
            self.takes.append({"name": self.name(s), "start": p["LocalStart"][0] / SECOND, "stop": p["LocalStop"][0] / SECOND, "curves": curves})

    # ---- posing
    def pose(self, take=None, t=0.0) -> dict:
        L = {}
        for i, trs in self.rest.items():
            trs = [x.copy() for x in trs]
            if take is not None:
                for k, prop in enumerate(self.PARTS):
                    for a in range(3):
                        c = take["curves"].get((i, prop, a))
                        if c is not None:
                            trs[k][a] = np.interp(t, *c)
            L[i] = local(*trs)
        W = {0: np.eye(4)}

        def world(i):
            if i not in W:
                W[i] = world(self.up[i]) @ L[i]
            return W[i]
        return {i: world(i) for i in L}

    def skinned(self, take=None, t=0.0) -> np.ndarray:
        W = self.pose(take, t)
        P = np.concatenate([self.points, np.ones((len(self.points), 1))], 1)
        out = np.zeros_like(self.points)
        for bone, at, w, to_bone, _ in self.skin:
            out[at] += w[:, None] * (P[at] @ (W[bone] @ to_bone).T)[:, :3]
        return out

    def influences(self) -> tuple[np.ndarray, np.ndarray]:
        n, s = np.zeros(len(self.points), int), np.zeros(len(self.points))
        for _, at, w, _, _ in self.skin:
            n[at] += 1
            s[at] += w
        return n, s


read = Fbx
