"""A small binary FBX 7.4 writer: one skinned mesh, its skeleton in its bind pose, and every clip as an animation stack
of its own, in one file (docs/decisions.md D67). Nothing here is for one engine or one asset; export_sbox.py uses it.

    doc = skinned_fbx(rig, mesh, name=..., texture=...)   ->  Written(data, fps, clips, ...)

`rig` is a master's rig as master/rig.py reads and bakes it (turned, and scaled to the file's centimetres); `mesh` holds
POSITION, NORMAL, TEXCOORD_0 (glTF: v down) and indices, turned and scaled the same way.

What the file holds:
- axes and units: Y up, +Z front, X right (glTF's own), UnitScaleFactor 1: the numbers are centimetres.
- the skeleton: a LimbNode a joint (a plain Null for a node above them that is no joint), in the order of the master, each
  with its translation, rotation (XYZ Euler, degrees) and scale. A bone's own pose, its BindPose entry and its cluster's
  TransformLink are one and the same place: the bind pose of the master's inverse bind matrices.
- the skin: one cluster a joint that moves something, at most 4 weights a corner, each corner's summing to 1.
- the clips: every joint's place and turn, sampled at the file's one frame rate (`fps_for`) with straight lines between.
  Each clip starts at time 0 and ends on a whole frame. Stacks stand in the order of their names, so a reader that sorts
  them and one that takes them as they come number them alike.
- normals, UVs (v up, as FBX has it) and one material with its picture by a relative path. No tangents.

The same input gives the same bytes: no dates, no random ids, no paths of this Mac.

The record layout, the fixed header and footer ids and the way turns become angles without jumps follow Bob's FBX writer
(tools/fbx/fbx_bin.rt and fbx_anim.rt, MIT, Copyright (c) 2026 Andrew; NOTICE), with Blender's FBX add-on
(io_scene_fbx, GPL-2.0-or-later) read beside it for the cluster matrices, which Bob's holds for unturned joints only."""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass

import numpy as np

TICKS = 46186158000  # FBX time units in a second (before 7.7's change of clock)
VERSION = 7400
MAX_WEIGHTS = 4
RATES = {24: 11, 25: 10, 30: 6, 48: 5, 50: 4, 60: 3, 72: 16, 96: 15, 100: 2, 120: 1}  # frame rate -> FBX TimeMode
HEAD = b"Kaydara FBX Binary  \x00\x1a\x00"
FILE_ID = bytes.fromhex("28b32aebb624ccc2bfc8b02aa92bfcf1")  # goes with the fixed date below
FOOT = (bytes.fromhex("fabcab09d0c8d466b176fb831cf7267e"), bytes.fromhex("f85a8c6adef5d97eece90ce3758f290b"))
CREATED = (1970, 1, 1, 10, 0, 0, 0)


class FbxError(ValueError):
    pass


# ------------------------------------------------------------------------------------------------------ records
class Long(int):
    """An integer written as 64 bits (ids and times)."""


def node(name: str, *props, kids: list | None = None) -> tuple:
    return name, props, kids


def _prop(v) -> bytes:
    if isinstance(v, np.ndarray):
        code = {"f8": b"d", "f4": b"f", "i4": b"i", "i8": b"l"}[v.dtype.str[1:]]
        raw = np.ascontiguousarray(v, "<" + v.dtype.str[1:]).tobytes()
        return code + struct.pack("<3I", v.size, 0, len(raw)) + raw
    if isinstance(v, bytes):
        return b"R" + struct.pack("<I", len(v)) + v
    if isinstance(v, str):
        b = v.encode()
        return b"S" + struct.pack("<I", len(b)) + b
    if isinstance(v, Long):
        return b"L" + struct.pack("<q", v)
    if isinstance(v, (bool, int)):
        return b"I" + struct.pack("<i", v)
    return b"D" + struct.pack("<d", v)


def _put(out: bytearray, n: tuple) -> None:
    name, props, kids = n
    start = len(out)
    body = b"".join(_prop(p) for p in props)
    out += struct.pack("<3IB", 0, len(props), len(body), len(name)) + name.encode() + body
    if kids is not None:
        for k in kids:
            _put(out, k)
        out += bytes(13)
    struct.pack_into("<I", out, start, len(out))


def encode(nodes: list) -> bytes:
    out = bytearray(HEAD + struct.pack("<I", VERSION))
    for n in nodes:
        _put(out, n)
    out += bytes(13) + FOOT[0] + bytes(4)
    out += bytes(16 - len(out) % 16)
    out += struct.pack("<I", VERSION) + bytes(120) + FOOT[1]
    if len(out) > 0xFFFFFFFF:
        raise FbxError("too large for FBX 7.4 (4 GB)")
    return bytes(out)


def _p(name: str, kind: str, *v, flags: str = "") -> tuple:
    second = {"int": "Integer", "double": "Number", "KTime": "Time", "Vector3D": "Vector"}.get(kind, "")
    return node("P", name, kind, second, flags, *v)


def _matrix(name: str, M: np.ndarray) -> tuple:
    return node(name, np.asarray(M, float).T.ravel())  # FBX: row vectors, so the translation is the last row


# ------------------------------------------------------------------------------------------------------- turns
def _rot(q) -> np.ndarray:
    x, y, z, w = np.asarray(q, float) / np.linalg.norm(q)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _angles(R: np.ndarray, prev) -> np.ndarray:
    """XYZ Euler degrees (R = Rz Ry Rx) of a rotation, as near `prev` as its two ways of saying it and whole turns allow."""
    c = math.hypot(R[0, 0], R[1, 0])
    if c < 1e-8:  # looking along the pole: x and z turn about one axis, so z stays where it was
        z = math.radians(prev[2])
        s = -1.0 if R[2, 0] > 0 else 1.0
        x = math.atan2(s * R[0, 1], R[1, 1]) + s * z
        a = np.degrees([x, math.atan2(-R[2, 0], c), z])
    else:
        a = np.degrees([math.atan2(R[2, 1], R[2, 2]), math.atan2(-R[2, 0], c), math.atan2(R[1, 0], R[0, 0])])
    prev = np.asarray(prev, float)
    near = lambda v: v + np.round((prev - v) / 360) * 360  # noqa: E731
    one, two = near(a), near(np.array([a[0] + 180, 180 - a[1], a[2] + 180]))
    return one if np.sum((one - prev) ** 2) <= np.sum((two - prev) ** 2) else two


def _parts(M: np.ndarray, what: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Translation, rotation matrix and scale of a matrix that has no shear and no mirror."""
    s = np.linalg.norm(M[:3, :3], axis=0)
    if not (s > 1e-9).all():
        raise FbxError(f"{what} has no size")
    R = M[:3, :3] / s
    if np.linalg.det(R) < 0 or not np.allclose(R.T @ R, np.eye(3), atol=1e-4):
        raise FbxError(f"{what} is sheared or mirrored, which a bone in an FBX cannot be")
    return M[:3, 3].copy(), R, s


def _trs(n: dict, what: str):
    if "matrix" in n:
        return _parts(np.array(n["matrix"], float).reshape(4, 4).T, what)
    return (np.asarray(n.get("translation", [0, 0, 0]), float), _rot(n.get("rotation", [0, 0, 0, 1])),
            np.asarray(n.get("scale", [1, 1, 1]), float))


def _mat(t, R, s) -> np.ndarray:
    M = np.eye(4)
    M[:3, :3] = R * s
    M[:3, 3] = t
    return M


# ------------------------------------------------------------------------------------------------------- clips
def fps_for(clips: list) -> int:
    """The one frame rate of the file: the lowest usual one on which every key of every clip lies, else 60."""
    times = np.unique(np.concatenate([ch.times for c in clips for ch in c.channels] or [np.zeros(1)]))
    for r in RATES:
        if np.abs(times * r - np.round(times * r)).max() < 1e-3:
            return r
    return 60


def sample(ch, t: float) -> np.ndarray:
    """A glTF channel at a time, by glTF's own rules: held, straight (turns along the shortest arc) or CUBICSPLINE."""
    ts, v = ch.times, np.asarray(ch.values, float)
    cubic = ch.interpolation == "CUBICSPLINE"
    val = v[1::3] if cubic else v
    # a key within a hundredth of a millisecond is that key: times are kept as 32-bit numbers
    i = int(np.searchsorted(ts, t + 1e-5, side="right")) - 1
    if i < 0 or i >= len(ts) - 1 or ch.interpolation == "STEP" or t - ts[i] <= 1e-5:
        out = val[min(max(i, 0), len(val) - 1)]
        return out / np.linalg.norm(out) if ch.path == "rotation" else out
    d = ts[i + 1] - ts[i]
    u = min(1.0, (t - ts[i]) / d)
    a, b = val[i], val[i + 1]
    if cubic:
        out = ((2 * u**3 - 3 * u**2 + 1) * a + d * (u**3 - 2 * u**2 + u) * v[3 * i + 2]
               + (3 * u**2 - 2 * u**3) * b + d * (u**3 - u**2) * v[3 * i + 3])
    elif ch.path == "rotation":
        a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
        dot = float(a @ b)
        if dot < 0:
            b, dot = -b, -dot
        th = math.acos(min(dot, 1.0))
        out = a + (b - a) * u if th < 1e-4 else (math.sin((1 - u) * th) * a + math.sin(u * th) * b) / math.sin(th)
    else:
        out = a * (1 - u) + b * u
    return out / np.linalg.norm(out) if ch.path == "rotation" else out


# ---------------------------------------------------------------------------------------------------- the file
@dataclass
class Written:
    data: bytes
    fps: int
    clips: list  # {"name", "take", "frames" (a clip of 36 frames has 37 poses), "seconds", "seconds_master", "loop"}
    bones: int
    points: int
    scaled: bool  # a clip shows a bone at another size than its bind pose's
    bind_is_rest: bool  # the master's rest pose is its bind pose


class _File:
    def __init__(self):
        self.objects: list = []
        self.links: list = []
        self.next = 1000

    def add(self, kind: str, name: str, sub: str, kids: list, cls: str | None = None) -> int:
        self.next += 1
        self.objects.append(node(kind, Long(self.next), f"{name}\x00\x01{cls or kind}", sub, kids=kids))
        return self.next

    def link(self, a: int, b: int, prop: str | None = None) -> None:
        self.links.append(node("C", *(("OO", Long(a), Long(b)) if prop is None else ("OP", Long(a), Long(b), prop))))


def _points(P, J, W):
    """Corners at one place with one skin are one point, as FBX keeps a mesh. Returns the points' rows and each corner's."""
    order = np.argsort(-W, axis=1, kind="stable")
    J, W = np.take_along_axis(J, order, 1), np.take_along_axis(W, order, 1)
    key = np.concatenate([P.astype("<f4") + 0.0, np.where(W > 0, J, -1), W.astype("<f4")], 1)
    _, first, of = np.unique(key, axis=0, return_index=True, return_inverse=True)
    rank = np.argsort(np.argsort(first, kind="stable"), kind="stable")  # in the order of the master
    return np.sort(first), rank[np.asarray(of).ravel()]


def skinned_fbx(rig, mesh: dict, name: str, texture: str | None = None,
                creator: str = "Pipeline") -> Written:
    P, N, UV = (np.asarray(mesh[k], float) for k in ("POSITION", "NORMAL", "TEXCOORD_0"))
    F = np.asarray(mesh["indices"]).reshape(-1, 3).astype(np.int64)
    W = np.where(np.asarray(rig.weights0, float) > 0, rig.weights0, 0.0)
    if W.shape[1] > MAX_WEIGHTS:
        raise FbxError(f"{W.shape[1]} weights a corner; {MAX_WEIGHTS} is the most")
    total = W.sum(1)
    if not (total > 0.5).all():
        raise FbxError("a corner has no weights")
    W = W / total[:, None]
    if not all(np.isfinite(x).all() for x in (P, N, UV, W)):
        raise FbxError("the mesh has a number that is not finite")

    # the nodes that go: every joint and whatever stands above one
    up = {c: i for i, n in enumerate(rig.nodes) for c in n.get("children", [])}
    joints = rig.joints
    keep = set(joints)
    for j in joints:
        while j in up:
            j = up[j]
            keep.add(j)
    if rig.mesh_node in keep:
        raise FbxError("the skeleton hangs under the mesh")
    order: list[int] = []
    todo = sorted((i for i in keep if up.get(i) not in keep), reverse=True)
    while todo:
        i = todo.pop()
        order.append(i)
        todo += sorted((c for c in rig.nodes[i].get("children", []) if c in keep), reverse=True)
    names = {i: rig.nodes[i].get("name") or f"joint_{i}" for i in order}
    twice = sorted({n for n in names.values() if list(names.values()).count(n) > 1})
    if twice:
        raise FbxError(f"two bones have the same name: {', '.join(twice)}")
    rest = {i: _trs(rig.nodes[i], f"bone {names[i]}") for i in order}

    # each bone's bind place: what its inverse bind matrix says; where it moves nothing, its rest place
    size = float(np.ptp(P, axis=0).max()) or 1.0
    world: dict[int, np.ndarray] = {}
    for i in order:
        world[i] = (world[up[i]] if i in up else np.eye(4)) @ _mat(*rest[i])
    used = {joints[k] for k in np.unique(np.asarray(rig.joints0)[W > 0])}
    bind = dict(world)
    for k, j in enumerate(joints):
        if j in used:
            bind[j] = np.linalg.inv(rig.ibm[k])
    same = all(np.allclose(bind[i][:3, :3], world[i][:3, :3], atol=1e-4)
               and np.abs(bind[i][:3, 3] - world[i][:3, 3]).max() < 1e-5 * size for i in order)
    if same:
        bind, home = world, rest
    else:
        home = {i: _parts((np.linalg.inv(bind[up[i]]) if i in up else np.eye(4)) @ bind[i], f"the bind pose of {names[i]}")
                for i in order}
    zero = np.zeros(3)
    home_deg = {i: _angles(home[i][1], zero) for i in order}

    f = _File()
    model_props = lambda t, r, s: [  # noqa: E731
        _p("RotationActive", "bool", 1), _p("InheritType", "enum", 1), _p("DefaultAttributeIndex", "int", 0),
        _p("Lcl Translation", "Lcl Translation", *map(float, t), flags="A"),
        _p("Lcl Rotation", "Lcl Rotation", *map(float, r), flags="A"),
        _p("Lcl Scaling", "Lcl Scaling", *map(float, s), flags="A")]
    model = lambda nm, sub, props: f.add("Model", nm, sub, [node("Version", 232), node("Properties70", kids=props),  # noqa: E731
                                                            node("Shading", True), node("Culling", "CullingOff")])

    # the mesh
    first, of = _points(P, np.asarray(rig.joints0), W)
    corners = F.ravel()
    ends = of[corners].reshape(-1, 3).copy()
    ends[:, 2] = -ends[:, 2] - 1
    uv, uv_of = np.unique(np.stack([UV[:, 0], 1 - UV[:, 1]], 1), axis=0, return_inverse=True)
    layer = lambda kind, nm, ref, *data, by="ByPolygonVertex": node(kind, 0, kids=[  # noqa: E731
        node("Version", 101), node("Name", nm), node("MappingInformationType", by), node("ReferenceInformationType", ref), *data])
    mesh_name = name if name not in names.values() else f"{name}_mesh"
    geo = f.add("Geometry", mesh_name, "Mesh", [
        node("Properties70", kids=[]), node("GeometryVersion", 124),
        node("Vertices", P[first].ravel()), node("PolygonVertexIndex", ends.ravel().astype("i4")),
        layer("LayerElementNormal", "", "Direct", node("Normals", N[corners].ravel())),
        layer("LayerElementUV", "UVMap", "IndexToDirect", node("UV", uv.ravel()),
              node("UVIndex", np.asarray(uv_of).ravel()[corners].astype("i4"))),
        layer("LayerElementMaterial", "", "IndexToDirect", node("Materials", np.zeros(1, "i4")), by="AllSame"),
        node("Layer", 0, kids=[node("Version", 100), *(node("LayerElement", kids=[node("Type", k), node("TypedIndex", 0)])
                                                       for k in ("LayerElementNormal", "LayerElementUV", "LayerElementMaterial"))])])
    mesh_id = model(mesh_name, "Mesh", model_props(zero, zero, np.ones(3)))
    f.link(mesh_id, 0)
    f.link(geo, mesh_id)
    mat = f.add("Material", name, "", [node("Version", 102), node("ShadingModel", "phong"), node("MultiLayer", 0),
                                       node("Properties70", kids=[_p("DiffuseColor", "Color", 1.0, 1.0, 1.0, flags="A"),
                                                                  _p("SpecularFactor", "Number", 0.0, flags="A")])])
    f.link(mat, mesh_id)
    if texture:
        tex = f.add("Texture", f"{name}_color", "", [
            node("Type", "TextureVideoClip"), node("Version", 202), node("TextureName", f"{name}_color\x00\x01Texture"),
            node("Media", f"{name}_color\x00\x01Video"), node("FileName", texture), node("RelativeFilename", texture)])
        clip = f.add("Video", f"{name}_color", "Clip", [
            node("Type", "Clip"), node("Properties70", kids=[_p("Path", "KString", texture)]), node("UseMipMap", 0),
            node("Filename", texture), node("RelativeFilename", texture)])
        f.link(tex, mat, "DiffuseColor")
        f.link(clip, tex)

    # the skeleton
    ids: dict[int, int] = {}
    js = set(joints)
    for i in order:
        kind = "LimbNode" if i in js else "Null"
        ids[i] = model(names[i], kind, model_props(home[i][0], home_deg[i], home[i][2]))
        attr = f.add("NodeAttribute", names[i], kind, [node("TypeFlags", "Skeleton" if i in js else "Null")])
        f.link(ids[i], ids[up[i]] if i in up else 0)
        f.link(attr, ids[i])

    # the skin and the bind pose
    skin = f.add("Deformer", name, "Skin", [node("Version", 101), node("Link_DeformAcuracy", 50.0),
                                            node("SkinningType", "Linear")])
    f.link(skin, geo)
    pj, pw = np.asarray(rig.joints0)[first], W[first]
    for k, j in enumerate(joints):
        w = np.where(pj == k, pw, 0.0).sum(1)
        at = np.flatnonzero(w > 0)
        if not len(at):
            continue
        c = f.add("Deformer", names[j], "Cluster", [
            node("Version", 100), node("UserData", "", ""), node("Indexes", at.astype("i4")), node("Weights", w[at]),
            _matrix("Transform", np.linalg.inv(bind[j])), _matrix("TransformLink", bind[j]),
            _matrix("TransformAssociateModel", np.eye(4))], cls="SubDeformer")
        f.link(c, skin)
        f.link(ids[j], c)
    f.add("Pose", name, "BindPose", [
        node("Type", "BindPose"), node("Version", 100), node("NbPoseNodes", len(order) + 1),
        *(node("PoseNode", kids=[node("Node", Long(i)), _matrix("Matrix", M)])
          for i, M in [(mesh_id, np.eye(4)), *((ids[i], bind[i]) for i in order)])])

    # the clips, in the order of their names
    clips = sorted(rig.clips, key=lambda c: (c.name.casefold(), c.name))
    low = [c.name.casefold() for c in clips]
    if len(set(low)) != len(low):
        raise FbxError(f"two clips have the same name but for capitals: {[c.name for c in clips]}")
    rate = fps_for(clips)
    moves = [("translation", "Lcl Translation", "T"), ("rotation", "Lcl Rotation", "R")]
    scaled = False
    # sizes are written when a clip keys them, and when a bone does not stand at the size it was bound at
    if (any(ch.path == "scale" for c in clips for ch in c.channels)
            or any(np.abs(rest[i][2] - home[i][2]).max() > 1e-5 for i in order)):
        moves.append(("scale", "Lcl Scaling", "S"))
    said, takes = [], []
    tick = lambda n: Long(round(n * TICKS / rate))  # noqa: E731
    for take, c in enumerate(clips):
        n = max(1, round(c.seconds * rate))
        span = [_p(k, "KTime", tick(v)) for k, v in (("LocalStart", 0), ("LocalStop", n), ("ReferenceStart", 0), ("ReferenceStop", n))]
        stack = f.add("AnimationStack", c.name, "", [node("Properties70", kids=span)], cls="AnimStack")
        lay = f.add("AnimationLayer", c.name, "", [node("Properties70", kids=[_p("Weight", "Number", 100.0, flags="A")])], cls="AnimLayer")
        f.link(lay, stack)
        by = {(ch.node, ch.path): ch for ch in c.channels}
        # the clip's own length over whole frames: where it does not come out even it is played at most half a frame longer
        ts = np.arange(n + 1) / n * c.seconds
        for i in order:
            for path, prop, short in moves:
                ch = by.get((i, path))
                r = rest[i][{"translation": 0, "rotation": 1, "scale": 2}[path]]
                if path == "rotation":
                    prev, vals = home_deg[i], []
                    for t in ts if ch else ts[:1]:
                        prev = _angles(_rot(sample(ch, t)) if ch else r, prev)
                        vals.append(prev)
                    V = np.array(vals)
                else:
                    V = np.array([sample(ch, t) for t in ts]) if ch else np.array([r], float)
                if len(V) == 1:
                    V = np.repeat(V, n + 1, 0)
                if not np.isfinite(V).all():
                    raise FbxError(f"clip {c.name}: {names[i]} has a key that is not a number")
                if path == "scale":
                    scaled = scaled or bool(np.abs(V - home[i][2]).max() > 1e-5)
                start = {"T": home[i][0], "R": home_deg[i], "S": home[i][2]}[short]
                cn = f.add("AnimationCurveNode", short, "", [node("Properties70", kids=[
                    _p(f"d|{a}", "Number", float(v), flags="A") for a, v in zip("XYZ", start)])], cls="AnimCurveNode")
                f.link(cn, lay)
                f.link(cn, ids[i], prop)
                for a, v, d in zip("XYZ", V.astype("<f4").T, start):
                    k = np.array([0, n]) if (v == v[0]).all() else np.arange(n + 1)
                    cu = f.add("AnimationCurve", "", "", [
                        node("Default", float(d)), node("KeyVer", 4008), node("KeyTime", np.array([tick(int(x)) for x in k], "<i8")),
                        node("KeyValueFloat", v[k]), node("KeyAttrFlags", np.array([4], "<i4")),  # 4: straight lines
                        node("KeyAttrDataFloat", np.zeros(4, "<f4")), node("KeyAttrRefCount", np.array([len(k)], "<i4"))], cls="AnimCurve")
                    f.link(cu, cn, f"d|{a}")
        said.append({"name": c.name, "take": take, "frames": n, "seconds": round(n / rate, 6),
                     "seconds_master": round(c.seconds, 6), "loop": bool((c.extras or {}).get("loop", False))})
        takes.append(node("Take", c.name, kids=[node("FileName", f"{c.name}.tak"), node("LocalTime", tick(0), tick(n)),
                                                node("ReferenceTime", tick(0), tick(n))]))
    return Written(encode(_scene(f, rate, max((x["frames"] for x in said), default=0), tick, takes, creator)), rate, said,
                   len(joints), len(first), scaled, same)


def _scene(f: _File, rate: int, last: int, tick, takes: list, creator: str) -> list:
    stamp = [node(k, v) for k, v in zip(("Year", "Month", "Day", "Hour", "Minute", "Second", "Millisecond"), CREATED)]
    count: dict[str, int] = {"GlobalSettings": 1}
    for o in f.objects:
        count[o[0]] = count.get(o[0], 0) + 1
    settings = [_p(k, "int", v) for k, v in (("UpAxis", 1), ("UpAxisSign", 1), ("FrontAxis", 2), ("FrontAxisSign", 1), ("CoordAxis", 0),
                                             ("CoordAxisSign", 1), ("OriginalUpAxis", 1), ("OriginalUpAxisSign", 1))]
    settings += [_p("UnitScaleFactor", "double", 1.0), _p("OriginalUnitScaleFactor", "double", 1.0), _p("TimeMode", "enum", RATES[rate]),
                 _p("CustomFrameRate", "double", float(rate)), _p("TimeSpanStart", "KTime", tick(0)), _p("TimeSpanStop", "KTime", tick(last))]
    return [
        node("FBXHeaderExtension", kids=[node("FBXHeaderVersion", 1003), node("FBXVersion", VERSION), node("EncryptionType", 0),
                                         node("CreationTimeStamp", kids=[node("Version", 1000), *stamp]), node("Creator", creator)]),
        node("FileId", FILE_ID), node("CreationTime", "1970-01-01 10:00:00:000"), node("Creator", creator),
        node("GlobalSettings", kids=[node("Version", 1000), node("Properties70", kids=settings)]),
        node("Documents", kids=[node("Count", 1), node("Document", Long(1), "Scene", "Scene", kids=[
            node("Properties70", kids=[_p("ActiveAnimStackName", "KString", takes[0][1][0] if takes else "")]), node("RootNode", Long(0))])]),
        node("References", kids=[]),
        node("Definitions", kids=[node("Version", 100), node("Count", sum(count.values())),
                                  *(node("ObjectType", k, kids=[node("Count", n)]) for k, n in count.items())]),
        node("Objects", kids=f.objects), node("Connections", kids=f.links),
        node("Takes", kids=[node("Current", takes[0][1][0] if takes else ""), *takes])]
