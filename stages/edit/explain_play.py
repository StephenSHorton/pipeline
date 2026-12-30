"""A model file as explain.py looks at it (docs/decisions.md D79): the triangles of its skin in the order the viewer numbers them,
standing as the file has it (rest space) or at any moment of any of its clips, by the rules three.js plays them: skins and moving
nodes, several meshes, LINEAR, STEP and CUBICSPLINE keys at any times. Follows check.Player, which reads only files write.py wrote.
"""
from __future__ import annotations

import struct
from functools import cached_property

import numpy as np
from scipy import sparse
from scipy.sparse import csgraph

import paths  # noqa: F401
from explain_rules import LIMITS, skin_primitives
from glb import COMPONENTS, GLB, GLBError, node_matrix  # noqa: E402
from mesh import weld  # noqa: E402

FLAT = 1e-5     # of the size: a triangle narrower than this at rest has no shape to compare with
THIN = 0.01     # of the size, or a quarter of the usual width: a sliver. It is drawn as measured, and is never what is pointed at


class NotMeasured(Exception):
    """Why something cannot be measured, in words for a person."""


def in_words(e: Exception) -> str:
    if isinstance(e, NotMeasured):
        return str(e)
    if isinstance(e, FileNotFoundError):
        return "The file is not there"
    if isinstance(e, OSError):
        return "The file cannot be opened"
    if isinstance(e, MemoryError):
        return "It is too big for this computer's memory"
    if isinstance(e, GLBError):
        return f"It cannot be read: {e}"
    return "It cannot be read: the file is damaged or of a kind that is not known here"


ODD = (GLBError, OSError, MemoryError, KeyError, IndexError, TypeError, ValueError, AttributeError, ZeroDivisionError, struct.error, RecursionError)


def _numbers(g: GLB, i: int) -> np.ndarray:
    """An accessor's rows as numbers; whole numbers that stand for shares of 1 are made so."""
    a = g.J["accessors"][i]
    if "sparse" in a or "bufferView" not in a:
        raise NotMeasured("Its numbers are kept in a packed way (sparse) that is not read here")
    x = g.accessor(i).astype(float)
    if a.get("normalized"):
        x = np.maximum(x / np.iinfo(np.dtype(COMPONENTS[a["componentType"]])).max, -1)
    return x


class Play:
    """P (u, 3), F (t, 3): the skin's spots and triangles, each spot once per way it is held; V: its spots at rest."""

    def __init__(self, path):
        g = self.g = GLB.load(path)
        J = g.J
        packed = [x for x in J.get("extensionsRequired", []) if "draco" in x or "meshopt" in x]
        if packed:
            raise NotMeasured("Its mesh is saved packed (Draco or Meshopt); save it unpacked to measure it")
        self.nodes = J.get("nodes", [])
        self.parent = {c: i for i, n in enumerate(self.nodes) for c in n.get("children", [])}
        prims = self.prims = skin_primitives(J)
        self.triangles = sum(n for _, _, n in prims)
        if not self.triangles:
            raise NotMeasured("There is no surface in it")
        if self.triangles > LIMITS["triangles"]:
            raise TooMany(self.triangles)
        self.names = [n.get("name") or "" for n in self.nodes]
        bank, self.ibm, self.bank_names = {}, [], []     # what holds the skin: (skin, joint) or (None, node) -> its number

        def held(key, node, ibm):
            if key not in bank:
                bank[key] = len(self.ibm)
                self.ibm.append(ibm)
                self.bank_names.append(self._named(node))
            return bank[key]

        P, F, JN, W, UV, self.of = [], [], [], [], [], []
        at = 0
        self.skinned = False
        self.shaped = []            # the meshes that have other shapes to blend to
        for node, k, _ in prims:
            n = self.nodes[node]
            mesh = J["meshes"][n["mesh"]]
            p = mesh["primitives"][k]
            A = p["attributes"]
            x = _numbers(g, A["POSITION"])
            f = g.accessor(p["indices"])[:, 0].astype(np.int64) if "indices" in p else np.arange(len(x))
            f = f[:len(f) // 3 * 3].reshape(-1, 3)
            if len(f) and f.max() >= len(x):
                raise NotMeasured("Its triangles name corners it does not have")
            if p.get("targets"):
                self.shaped.append(node)
                if np.any(n.get("weights") or mesh.get("weights") or 0):
                    raise NotMeasured("It is shaped by blended shapes, which are not measured")
            if n.get("skin") is not None and "JOINTS_0" in A and "WEIGHTS_0" in A:
                self.skinned = True
                s = J["skins"][n["skin"]]
                ib = _numbers(g, s["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1) if "inverseBindMatrices" in s \
                    else np.tile(np.eye(4), (len(s["joints"]), 1, 1))
                here = np.array([held((n["skin"], j), j, ib[i]) for i, j in enumerate(s["joints"])])
                j, w = here[g.accessor(A["JOINTS_0"]).astype(int)], _numbers(g, A["WEIGHTS_0"])
                whole = w.sum(1, keepdims=True)      # as three.js: shares of 1, and the first bone where nothing holds
                w = np.where(whole > 1e-9, w / np.maximum(whole, 1e-9), [1.0, 0, 0, 0])
            else:
                j = np.full((len(x), 4), held((None, node), node, np.eye(4)))
                w = np.tile([1.0, 0, 0, 0], (len(x), 1))
            P.append(x)
            F.append(f + at)
            JN.append(np.where(w > 0, j, 0))
            W.append(w)
            UV.append(_numbers(g, A["TEXCOORD_0"]) if "TEXCOORD_0" in A else np.full((len(x), 2), np.nan))
            self.of += [(node, k)] * len(f)
            at += len(x)
        P, JN, W = np.concatenate(P), np.concatenate(JN), np.concatenate(W)
        self.corners, self.UV = np.concatenate(F), np.concatenate(UV)
        if not np.isfinite(P).all() or not np.isfinite(W).all():
            raise NotMeasured("Some of its corners are at no place (they are not numbers)")
        _, first, back = np.unique(np.c_[P, JN, W], axis=0, return_index=True, return_inverse=True)
        self.spot_of = back.ravel()
        self.P, self.F, self.J4, self.W4 = P[first], self.spot_of[self.corners], JN[first], W[first]
        u, B = len(self.P), len(self.ibm)
        self.hold = sparse.csr_matrix((self.W4.ravel(), (np.repeat(np.arange(u), 4), self.J4.ravel())), shape=(u, B))
        # places = put @ (each holder's turn and place, as rows of three)
        Ph = np.c_[self.P, np.ones(u)]
        self.put = sparse.csr_matrix(((self.W4[:, :, None] * Ph[:, None]).ravel(),
                                      (np.repeat(np.arange(u), 16), (self.J4[:, :, None] * 4 + np.arange(4)).ravel())), shape=(u, 4 * B))
        self.holders = [key[1] for key in bank]
        self.ibm = np.stack(self.ibm)
        need, self.order = set(), []
        for i in self.holders:
            line = []
            while i is not None and i not in need:
                need.add(i)
                line.append(i)
                i = self.parent.get(i)
            self.order += line[::-1]
        self.clips = {}
        for i, a in enumerate(J.get("animations", [])):
            self.clips.setdefault(a.get("name") or f"animation_{i}", a)
        self.tracks = {}
        self.V = self.places(None, [0.0])[0]
        if not np.isfinite(self.V).all():
            raise NotMeasured("Some of its corners are at no place (they are not numbers)")

    def _named(self, i: int) -> str:
        """A node's name, or that of the nearest one over it that has one."""
        while i is not None:
            if self.names[i]:
                return self.names[i]
            i = self.parent.get(i)
        return ""

    # ---- time ----
    def _clip(self, clip):
        """[(node, path, times, values, how)] of a clip, and its length."""
        if clip not in self.tracks:
            g, a, out, end = self.g, self.clips[clip], [], 0.0
            for ch in a["channels"]:
                node, path = ch["target"].get("node"), ch["target"]["path"]
                if node is None:
                    continue
                if path == "weights":
                    if node in self.shaped:
                        raise NotMeasured("This clip moves it by blended shapes, which are not measured")
                    continue
                s = a["samplers"][ch["sampler"]]
                t, v = _numbers(g, s["input"])[:, 0], _numbers(g, s["output"])
                how = s.get("interpolation", "LINEAR")
                if len(v) != len(t) * (3 if how == "CUBICSPLINE" else 1) or not len(t) or not np.isfinite(t).all() or not np.isfinite(v).all():
                    raise NotMeasured("A clip's keys are damaged")
                out.append((node, path, t, v, how))
                end = max(end, float(t[-1]))
            self.tracks[clip] = out, end
        return self.tracks[clip]

    def seconds(self, clip) -> float | None:
        return self._clip(clip)[1] if clip in self.clips else None

    def loops(self, clip) -> bool:
        said = (self.clips[clip].get("extras") or {}).get("loop")
        if said is not None:
            return bool(said)
        return all(np.allclose(v[1 if h == "CUBICSPLINE" else 0], v[-2 if h == "CUBICSPLINE" else -1], atol=1e-4) for _, _, _, v, h in self._clip(clip)[0])

    def worlds(self, clip, times) -> np.ndarray:
        """(S, B, 4, 4) what each holder does to the spots it holds, at each time (seconds)."""
        times = np.asarray(times, float)
        own = {}
        for node, path, t, v, how in (self._clip(clip)[0] if clip in self.clips else []):
            own.setdefault(node, {})[path] = _at(t, v, how, times, path == "rotation")
        out = {}
        for i in self.order:
            M = _matrix(self.nodes[i], own[i], len(times)) if i in own else node_matrix(self.nodes[i])[None]
            up = self.parent.get(i)
            out[i] = M if up is None else out[up] @ M
        return np.stack([np.broadcast_to(out[n] @ self.ibm[b], (len(times), 4, 4)) for b, n in enumerate(self.holders)], 1)

    def places(self, clip, times) -> np.ndarray:
        """(S, u, 3) where the skin's spots are at each time; with no such clip, at rest."""
        return self._placed(self.put, self.worlds(clip, times))

    def middles(self, clip, times) -> np.ndarray:
        """(S, t, 3) where its triangles' middles are."""
        return self._placed(self.mid @ self.put, self.worlds(clip, times))

    @staticmethod
    def _placed(put, M):
        S, B = M.shape[:2]
        return (put @ M[:, :, :3].transpose(1, 3, 0, 2).reshape(4 * B, 3 * S)).reshape(-1, S, 3).transpose(1, 0, 2)

    # ---- the shape at rest ----
    @cached_property
    def mid(self):
        t = len(self.F)
        return sparse.csr_matrix((np.full(3 * t, 1 / 3), (np.repeat(np.arange(t), 3), self.F.ravel())), shape=(t, len(self.P)))

    @cached_property
    def C(self):
        """(t, 3) the triangles' middles at rest."""
        return self.V[self.F].mean(1)

    @cached_property
    def N(self):
        """(t, 3) the triangles' normals at rest, as long as twice their area."""
        a, b, c = self.V[self.F].transpose(1, 0, 2)
        return np.cross(b - a, c - a)

    @cached_property
    def area(self):
        return np.linalg.norm(self.N, axis=1) / 2

    @cached_property
    def span(self):
        return self.V[self.F.ravel()].min(0), self.V[self.F.ravel()].max(0)

    @cached_property
    def size(self) -> tuple[float, str]:
        """100% of every percentage: the height, or for a flat model its longest side."""
        d = self.span[1] - self.span[0]
        return (float(d[1]), "height") if d[1] >= 0.1 * d.max() else (float(d.max()), "length")

    @cached_property
    def wide(self):
        """(t,) how wide each triangle is at its narrowest, at rest, in shares of the size."""
        e = self.V[self.F] - self.V[self.F[:, [1, 2, 0]]]
        long = np.sqrt((e ** 2).sum(2).max(1))
        return 2 * self.area / np.maximum(long, 1e-30) / self.size[0]

    @cached_property
    def thin(self):
        return self.wide < min(THIN, 0.25 * np.median(self.wide))

    @cached_property
    def welded(self):
        """(V, T, a spot of self.V for each) with the spots at one place made one, in shares of the size."""
        V, T, of = weld(self.V / self.size[0], self.F)
        first = np.zeros(len(V), int)
        first[of[::-1]] = np.arange(len(of))[::-1]
        return V, T, first

    @cached_property
    def beside(self):
        """Which triangles touch which (they share a corner's place)."""
        V, T, _ = self.welded
        A = sparse.csr_matrix((np.ones(T.size, np.int32), (np.repeat(np.arange(len(T)), 3), T.ravel())), shape=(len(T), len(V)))
        return (A @ A.T).tocsr()

    def patch(self, on: np.ndarray, seed: int) -> np.ndarray:
        """The triangles of `on` (a mask) that hang together with `seed`."""
        k = np.where(on)[0]
        _, of = csgraph.connected_components(self.beside[k][:, k], directed=False)
        return k[of == of[np.searchsorted(k, seed)]]

    @cached_property
    def pieces(self):
        """(t,) which separate piece of skin each triangle is of."""
        return csgraph.connected_components(self.beside, directed=False)[1]

    def reach(self, at, r: float) -> np.ndarray:
        """The triangles a spot paints: those within r that hang together with the nearest one without leaving the ball, so never the
        other leg; of other pieces (a plate, a lock of hair) those within half of r. `reachOf` in paint.ts is the same rule."""
        from muscle_contact import closest

        at, T = np.asarray(at, float), self.V[self.F]
        k = np.where(np.linalg.norm(np.maximum(np.maximum(T.min(1) - at, at - T.max(1)), 0), axis=1) < r)[0]
        if not len(k):
            return k
        q, _ = closest(np.repeat(at[None], len(k), 0), T[k])
        d = np.linalg.norm(q - at, axis=1)
        k, d = k[d < r], d[d < r]
        if not len(k):
            return k
        seed = int(k[np.argmin(d)])
        on = np.zeros(len(self.F), bool)
        on[k] = True
        keep = np.zeros(len(self.F), bool)
        keep[self.patch(on, seed)] = True
        keep[k[(self.pieces[k] != self.pieces[seed]) & (d < r / 2)]] = True
        return np.where(keep)[0]


class TooMany(NotMeasured):
    def __init__(self, n):
        super().__init__(f"It has {n:,} triangles; up to {LIMITS['triangles']:,} are measured")
        self.triangles = n


def _at(t, v, how, times, turn) -> np.ndarray:
    """A track's values at the times, held before its first key and after its last."""
    K, tol = len(t), 1e-6
    cubic = how == "CUBICSPLINE"
    if cubic:
        v = v.reshape(K, 3, -1)
    if K == 1:
        return np.repeat(v[:1, 1] if cubic else v[:1], len(times), 0)
    if how == "STEP":
        return v[np.clip(np.searchsorted(t, times + tol, "right") - 1, 0, K - 1)]
    i = np.clip(np.searchsorted(t, times, "right") - 1, 0, K - 2)
    dt = t[i + 1] - t[i]
    u = np.clip((times - t[i]) / np.where(dt > 0, dt, 1), 0, 1)[:, None]
    if cubic:
        d = dt[:, None]
        out = (2 * u ** 3 - 3 * u ** 2 + 1) * v[i, 1] + (u ** 3 - 2 * u ** 2 + u) * d * v[i, 2] \
            + (3 * u ** 2 - 2 * u ** 3) * v[i + 1, 1] + (u ** 3 - u ** 2) * d * v[i + 1, 0]
        # held outside its keys: u is 0 or 1 there, which is the key itself
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12) if turn else out
    a, b = v[i], v[i + 1]
    if not turn:
        return a + (b - a) * u
    dot = (a * b).sum(1, keepdims=True)
    b, dot = np.where(dot < 0, -b, b), np.minimum(np.abs(dot), 1)
    w = np.arccos(dot)
    s = np.sin(w)
    near = s < 1e-4
    s = np.where(near, 1, s)
    out = np.where(near, a + (b - a) * u, (np.sin((1 - u) * w) * a + np.sin(u * w) * b) / s)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


def _matrix(node, own, S) -> np.ndarray:
    """(S, 4, 4) of a moving node: glb.node_matrix for many moments at once."""
    get = lambda k, d: own[k] if k in own else np.tile(np.asarray(node.get(k, d), float), (S, 1))
    x, y, z, w = get("rotation", [0, 0, 0, 1]).T
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]).transpose(2, 0, 1)
    M = np.zeros((S, 4, 4))
    M[:, :3, :3] = r * get("scale", [1, 1, 1])[:, None]
    M[:, :3, 3] = get("translation", [0, 0, 0])
    M[:, 3, 3] = 1
    return M
