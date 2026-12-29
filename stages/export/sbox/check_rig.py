"""The rigged half of check_sbox.py: the FBX read back and played against the master, with nothing of the exporter.

The FBX is read by ../fbx_read.py, which shares no code with the writer (../fbx.py). The master is posed here, by glTF's
own rules, straight from its bytes: not with master/rig.py, which the exporter uses. Every frame of every clip is
compared corner by corner, in metres at the size the model has in the game."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import fbx_read  # noqa: E402

FAR = 1e-5  # of the model's height: how far a corner may be from the master's, in any frame


def turned(q, v):
    """v turned by the quaternions q (xyzw)."""
    u, w = q[..., :3], q[..., 3:]
    c = np.cross(u, v) * 2
    return v + w * c + np.cross(u, c)


class Master:
    """A glTF skin and its clips, played."""

    def __init__(self, g):
        J = g.J
        self.nodes = [{**n, "name": n.get("name") or f"joint_{i}"} for i, n in enumerate(J["nodes"])]  # the exporter's names for the nameless
        self.up = {c: i for i, n in enumerate(self.nodes) for c in n.get("children", [])}
        sk = J["skins"][0]
        self.joints = sk["joints"]
        self.ibm = (g.accessor(sk["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1).astype(float)
                    if "inverseBindMatrices" in sk else np.tile(np.eye(4), (len(self.joints), 1, 1)))
        a = J["meshes"][0]["primitives"][0]["attributes"]
        self.P = g.accessor(a["POSITION"]).astype(float)
        w = g.accessor(a["WEIGHTS_0"])
        w = w / np.iinfo(w.dtype).max if w.dtype.kind == "u" else w.astype(float)
        self.W, self.Jn = w / w.sum(1, keepdims=True), g.accessor(a["JOINTS_0"]).astype(int)
        self.clips = {}
        for ci, c in enumerate(J.get("animations", [])):
            tracks = [(ch["target"]["node"], ch["target"]["path"], g.accessor(c["samplers"][ch["sampler"]]["input"]).ravel().astype(float),
                       g.accessor(c["samplers"][ch["sampler"]]["output"]).astype(float), c["samplers"][ch["sampler"]].get("interpolation", "LINEAR"))
                      for ch in c["channels"]]
            self.clips[c.get("name") or f"clip_{ci}"] = {"tracks": tracks, "seconds": max(t[2][-1] for t in tracks), "loop": bool((c.get("extras") or {}).get("loop"))}

    @staticmethod
    def value(path, ts, v, how, t):
        n = len(ts)
        v = v.reshape(n, -1, v.shape[-1])  # CUBICSPLINE: in-tangent, value, out-tangent
        mid = v[:, v.shape[1] // 2]
        k = int(np.clip(np.sum(ts <= t + 1e-5) - 1, 0, n - 1))
        if k == n - 1 or t <= ts[k] + 1e-5 or how == "STEP":
            out = mid[k]
        else:
            d = ts[k + 1] - ts[k]
            u = (t - ts[k]) / d
            a, b = mid[k], mid[k + 1]
            if how == "CUBICSPLINE":
                m0, m1 = v[k, 2] * d, v[k + 1, 0] * d
                out = a + u * (m0 + u * ((-3 * a + 3 * b - 2 * m0 - m1) + u * (2 * a - 2 * b + m0 + m1)))
            elif path == "rotation":
                b = b if a @ b >= 0 else -b
                ang = np.arctan2(np.linalg.norm(a - b), np.linalg.norm(a + b)) * 2
                out = a * (1 - u) + b * u if ang < 1e-6 else (np.sin(ang * (1 - u)) * a + np.sin(ang * u) * b) / np.sin(ang)
            else:
                out = a + (b - a) * u
        return out / np.linalg.norm(out) if path == "rotation" else out

    def places(self, clip=None, t=0.0) -> np.ndarray:
        """Each joint's world matrix."""
        said = {}
        for n, path, ts, v, how in (self.clips[clip]["tracks"] if clip else []):
            said[(n, path)] = self.value(path, ts, v, how, t)
        done = {}

        def world(i):
            if i not in done:
                n = self.nodes[i]
                if "matrix" in n:
                    M = np.array(n["matrix"], float).reshape(4, 4).T
                else:
                    q = np.asarray(said.get((i, "rotation"), n.get("rotation", [0, 0, 0, 1])), float)
                    M = np.eye(4)
                    M[:3, :3] = turned(q, np.eye(3)).T * said.get((i, "scale"), n.get("scale", [1, 1, 1]))
                    M[:3, 3] = said.get((i, "translation"), n.get("translation", [0, 0, 0]))
                done[i] = world(self.up[i]) @ M if i in self.up else M
            return done[i]
        return np.stack([world(j) for j in self.joints])

    def skinned(self, clip=None, t=0.0) -> np.ndarray:
        M = self.places(clip, t) @ self.ibm
        return np.einsum("ij,ijk->ik", self.W, np.einsum("ijkl,il->ijk", M[self.Jn], np.concatenate([self.P, np.ones((len(self.P), 1))], 1))[..., :3])


def check_fbx(r, out: Path, man: dict, asset: dict, g, N, UV, F, Rm, grow: float) -> None:
    """Rows for the FBX and what the .vmdl says of its bones and clips. `Rm`: the turn; `grow`: real height over the master's."""
    path = man["mesh"]["file"]
    vmdl = (out / Path(path).with_suffix(".vmdl")).read_text()
    try:
        x = fbx_read.read(out / path)
    except (fbx_read.Bad, ValueError, KeyError, IndexError, StopIteration) as e:
        r.add("fbx", False, f"cannot be read: {e}")
        return
    m = Master(g)
    st = x.settings
    axes = [st.get(k) for k in ("UpAxis", "UpAxisSign", "FrontAxis", "FrontAxisSign", "CoordAxis", "CoordAxisSign", "UnitScaleFactor")]
    r.add("fbx", axes == [1, 1, 2, 1, 0, 1, 1.0], f"FBX {x.version}, Y up, +Z front, X right, centimetres ({axes})")
    scales = [float(v) for v in re.findall(r"^\s*scale = ([\d.]+)", vmdl, re.M)]
    scale = scales[0] if len(scales) == 1 else 0.0
    r.add("vmdl_scale", vmdl.count("ModelModifier_ScaleAndMirror") == 1 and abs(scale - 1 / 2.54) < 1e-6,
          f"ModelModifier_ScaleAndMirror {scales}: centimetres to inches (never import_scale, which leaves the clips)")
    # file centimetres -> metres in the game, through the scale the .vmdl gives
    k = scale * 0.0254
    P, H = m.P, float(np.ptp(m.P[:, 1])) * grow
    r.add("fbx_triangles", x.faces.shape == F.shape, f"{len(x.faces)} triangles (master {len(F)}), {len(x.points)} points")
    if x.faces.shape != F.shape:
        return
    tall = float(np.ptp(x.points[:, 1])) * k
    r.add("fbx_height", abs(tall - H) < FAR * H, f"stands {tall:.5f} m ({tall / 0.0254:.3f} units); wanted {H:.5f} m")
    d = np.abs(x.points[x.faces] * k - (P @ Rm.T * grow)[F]).max()
    r.add("fbx_positions", d < FAR * H, f"largest gap {d * 1000:.5f} mm at rest, corner by corner")
    dn, du = np.abs(x.normals - (N @ Rm.T)[F]).max(), np.abs(np.stack([x.uvs[..., 0], 1 - x.uvs[..., 1]], -1) - UV[F]).max()
    r.add("fbx_normals", dn < 2e-6, f"max error {dn:.2e}")
    r.add("fbx_uvs", du < 2e-7, f"max error {du:.2e} (v = 1 - v)")
    q = x.points[x.faces]
    out_side = np.einsum("ij,ij->i", np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]), np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]) @ Rm.T)
    r.add("fbx_winding", bool((out_side > -1e-12).all()), "every triangle winds as in the master")
    pics = [((out / path).parent / t).resolve() for t in x.textures]
    r.add("fbx_picture", len(x.materials) == 1 and pics == [(out / man["textures"]["color"]["file"]).resolve()], f"material {x.materials}, picture {x.textures}")

    # skeleton and skin
    names = [m.nodes[j].get("name") for j in m.joints]
    limbs = {n for n, i in x.bones.items() if x.objects[i].props[2] == "LimbNode"}
    par = lambda n: x.name(x.up[x.bones[n]]) if x.up[x.bones[n]] else None  # noqa: E731
    want = {m.nodes[j].get("name"): m.nodes[m.up[j]].get("name") if j in m.up else None for j in m.joints}
    r.add("bones", limbs == set(names) and all(par(n) == p for n, p in want.items()), f"{len(limbs)} bones (master {len(names)}), each under its own parent")
    if limbs != set(names):
        return
    cnt, tot = x.influences()
    r.add("weights", 1 <= cnt.min() and cnt.max() <= 4 and np.abs(tot - 1).max() < 1e-6, f"{cnt.min()} to {cnt.max()} weights a point, sums within {np.abs(tot - 1).max():.1e} of 1")
    turn = np.eye(4)
    turn[:3, :3] = Rm
    cm = grow / k
    worst, rest, size = 0.0, x.pose(), float(np.ptp(x.points, axis=0).max())
    off = lambda A, B: max(np.abs(A[:3, :3] - B[:3, :3]).max(), np.abs(A[:3, 3] - B[:3, 3]).max() / size)  # noqa: E731
    for bone, _, _, to_bone, to_world in x.skin:
        j = names.index(x.name(bone))
        B = np.linalg.inv(m.ibm[j])
        want_b = turn @ B
        want_b[:3, 3] *= cm
        # the frames may differ by a turn the exporter bakes in; the place and what the skin does with it may not
        worst = max(worst, np.abs(to_world[:3, 3] - want_b[:3, 3]).max() / size, off(to_world @ to_bone, np.eye(4)),
                    off(x.bind.get(bone, np.zeros((4, 4))), to_world), off(rest[bone], to_world))
    r.add("bind_pose", len(x.skin) > 0 and worst < FAR, f"{len(x.skin)} bones move the skin; bind matrices, bind pose and standing pose are one, at the master's joints (off by {worst:.1e})")

    # clips
    stacks = [t["name"] for t in x.takes]
    r.add("clips", sorted(stacks) == sorted(m.clips), f"{stacks} (master {sorted(m.clips)})")
    nodes = [{"name": re.search(r'\bname = "((?:[^"\\]|\\.)*)"', b)[1].replace('\\"', '"').replace("\\\\", "\\"), "take": int(re.search(r"take = (\d+)", b)[1]),
              "file": re.search(r'source_filename = "([^"]+)"', b)[1], "loop": "looping = true" in b,
              "scale": "enable_scale = true" in b} for b in vmdl.split('_class = "AnimFile"')[1:]]
    by_name = sorted(stacks, key=lambda s: (s.casefold(), s))
    ok = (len(nodes) == len(stacks) and stacks == by_name
          and all(n["file"] == path and n["take"] < len(stacks) and stacks[n["take"]] == n["name"] and n["loop"] == m.clips.get(n["name"], {}).get("loop") for n in nodes))
    r.add("vmdl_clips", ok, f"{len(nodes)} AnimFile nodes; each take number is the clip of that name, in the file's order and by name; loops as in the master")
    sized = any(np.abs(v - x.rest[i][2][a]).max() > 1e-5 for t in x.takes for (i, prop, a), (_, v) in t["curves"].items() if prop == "Lcl Scaling")
    r.add("vmdl_enable_scale", all(n["scale"] == sized for n in nodes), f"enable_scale is {str(sized).lower()}: a clip shows a bone at another size than its bind pose's, or none does")
    if sorted(stacks) != sorted(m.clips):
        return
    fps = man["mesh"]["fps"]
    modes = {120: 1, 100: 2, 60: 3, 50: 4, 48: 5, 30: 6, 25: 10, 24: 11, 96: 15, 72: 16}
    back = Rm / (grow or 1.0)
    for t in x.takes:
        c = m.clips[t["name"]]
        n = round((t["stop"] - t["start"]) * fps)
        whole = abs(t["start"]) < 1e-9 and abs(t["stop"] * fps - n) < 1e-6 and modes.get(fps) == st.get("TimeMode")
        far, between = 0.0, 0.0
        gap = lambda f: float(np.linalg.norm((x.skinned(t, f / fps) * k)[x.faces] @ back - m.skinned(t["name"], f / n * c["seconds"])[F], axis=2).max() * grow)  # noqa: B023,E731
        for f in range(n + 1):
            far = max(far, gap(f))
        for f in np.unique(np.linspace(0, n - 1, min(n, 24)).astype(int)):
            between = max(between, gap(f + 0.5))
        # a clip shorter than half a frame (one pose) is held for one frame, the shortest a clip can be
        long = abs(t["stop"] - c["seconds"]) <= 0.5 / fps + 1e-6 or (n == 1 and c["seconds"] < 0.5 / fps)
        r.add(f"clip_{t['name']}", whole and long and far < FAR * H,
              f"{n + 1} frames at {fps} a second, {t['stop']:.4f} s (master {c['seconds']:.4f} s): the skin is within {far * 1000:.5f} mm of the master's in every one "
              f"({between * 1000:.4f} mm halfway between frames)")
    if asset.get("inside"):
        r.add("inside", man.get("inside", {}).get("written") is False, "the master has inside parts; the manifest says s&box gets the skin only")
    r.add("not_tried", man.get("tried_in_sbox") is False, "the manifest says it was not tried in s&box")
