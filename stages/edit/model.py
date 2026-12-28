"""The model an edit session holds (docs/edit-worker.md): one mesh read from a master GLB with every corner's
position, normal, texture point and tangent, the master's material and all its maps (kept byte for byte from the
opened file), named selections, a skeleton, weights and clips. Everything is kept in the session's `model/` folder,
so a new worker carries on where the last one stopped. No model, CPU only.

Corners are the file's own (a master shares none between triangles); a weld by position (mesh.WELD) gives the spots
the surface is joined at, which the summary, the selections' pieces and the skin work on.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.sparse import csgraph

import paths  # noqa: F401  (puts stages/export/master on the path)
from glb import GLB, GLBError, material_maps, world_matrices  # noqa: E402
from mesh import weld  # noqa: E402

MAPS = ("baseColor", "metallicRoughness", "normal", "occlusion")
ATTRS = ("NORMAL", "TEXCOORD_0", "TANGENT")
NAME_OK = "letters, digits, _ and -"


class Refused(Exception):
    """A request refused in words, with the names that would have been accepted."""

    def __init__(self, error: str, valid=()):
        super().__init__(error)
        self.error = error
        self.valid = [str(v) for v in valid]


def good_name(name: str) -> bool:
    return bool(name) and len(name) <= 64 and all(c.isalnum() or c in "_-" for c in name)


def _attr(g: GLB, i: int) -> np.ndarray:
    a = g.accessor(i)
    acc = g.J["accessors"][i]
    if acc.get("normalized"):
        a = a.astype(float) / float(np.iinfo(a.dtype).max)
    return a.astype(float)


class Model:
    def __init__(self):
        self.g: GLB | None = None          # the opened master (material, images, samplers)
        self.P = np.zeros((0, 3))          # (n, 3) corners
        self.F = np.zeros((0, 3), int)     # (m, 3) triangles over corners
        self.A: dict[str, np.ndarray] = {}  # NORMAL (n,3), TEXCOORD_0 (n,2), TANGENT (n,4)
        self.src = np.zeros(0, int)        # (n,) the opened file's corner each corner copies other attributes from
        self.W: np.ndarray | None = None   # (n, bones) weights, or None
        self.sel: dict[str, dict] = {}     # name -> {"tris": bool mask (m,), "where": the where it was made from}
        self.bones: list[dict] = []        # {name, parent (name or None), head [3], tail [3]}
        self.rig: dict = {}                # {"auto": bool, "legs": {leg: [names]}, "chains": {chain: [names]}}
        self.clips: list[dict] = []        # {name, seconds, fps, loop, channels: {bone: {channel: [[t, v, ease]]}}}
        self.meta: dict = {}               # stem, kind, height_m, budget, frame, master, asset_json
        self._topo = None
        self._tex = {}
        self.inside: dict | None = None     # the inside parts (inside.py, D61): replaced whole, never written into
        self.maps_changed: list[str] = []   # the maps a paint wrote (kept in model/tex/<map>.png, D49)

    # ---- reading --------------------------------------------------------------------------------------------------
    @classmethod
    def from_master(cls, master: Path, asset_json: Path | None, stem: str, kind: str | None, height_m, budget) -> "Model":
        try:
            g = GLB.load(master)
        except (OSError, GLBError) as e:
            raise Refused(f"the master could not be read: {e}") from e
        J = g.J
        nodes = [i for i, n in enumerate(J.get("nodes", [])) if "mesh" in n]
        if len(nodes) != 1 or len(J.get("meshes", [])) != 1:
            raise Refused(f"this model has {len(J.get('meshes', []))} meshes on {len(nodes)} nodes; only one mesh is supported")
        prims = J["meshes"][J["nodes"][nodes[0]]["mesh"]]["primitives"]
        if len(prims) != 1:
            raise Refused(f"this model's mesh has {len(prims)} primitives; only one is supported")
        if not np.allclose(world_matrices(J)[nodes[0]], np.eye(4), atol=1e-6):
            raise Refused("the mesh node is moved, turned or scaled; only a mesh standing where its file has it is supported")
        if J["nodes"][nodes[0]].get("skin") is not None or J.get("skins"):
            raise Refused("this version is already rigged; opening a rigged version to edit it again is not built yet "
                          "(open the version it was made from)")
        p = prims[0]
        if p.get("mode", 4) != 4:
            raise Refused("the mesh is not made of triangles")
        att = p["attributes"]
        for need in ("POSITION", "NORMAL", "TEXCOORD_0"):
            if need not in att:
                raise Refused(f"the mesh has no {need}; a master has POSITION, NORMAL, TEXCOORD_0 and TANGENT")
        m = cls()
        m.g = g
        m.P = _attr(g, att["POSITION"])
        n = len(m.P)
        m.F = (g.accessor(p["indices"]).reshape(-1, 3).astype(np.int64) if "indices" in p
               else np.arange(n).reshape(-1, 3))
        m.A = {k: _attr(g, att[k]) for k in ATTRS if k in att}
        if "TANGENT" not in m.A:
            from tangents import tangents
            m.A["TANGENT"] = tangents(m.P, m.F, m.A["NORMAL"], m.A["TEXCOORD_0"])
        m.src = np.arange(n)
        lo, hi = m.P.min(0), m.P.max(0)
        m.meta = {"stem": stem, "kind": kind, "height_m": height_m, "budget": budget, "triangles_from": int(len(m.F)),
                  "master": str(master), "asset_json": str(asset_json) if asset_json else None,
                  "frame": {"min": lo.tolist(), "max": hi.tolist()}}
        return m

    @classmethod
    def load(cls, folder: Path) -> "Model":
        folder = Path(folder)
        if not (folder / "state.json").is_file():
            raise Refused("the session's model folder is empty: open it again")
        m = cls()
        m.g = GLB.load(folder / "source.glb")
        z = np.load(folder / "mesh.npz")
        m.P, m.F, m.src = z["P"], z["F"].astype(np.int64), z["src"].astype(np.int64)
        m.A = {k: z[k] for k in ATTRS if k in z}
        m.W = z["W"] if "W" in z else None
        st = json.loads((folder / "state.json").read_text())
        m.meta = st["meta"]
        if "triangles_from" not in m.meta:      # a session opened before the count was kept: the opened file's own
            try:
                p = m.g.J["meshes"][0]["primitives"][0]
                m.meta["triangles_from"] = int(m.g.J["accessors"][p["indices"]]["count"] // 3) if "indices" in p else \
                    int(m.g.J["accessors"][p["attributes"]["POSITION"]]["count"] // 3)
            except (KeyError, IndexError, TypeError):
                m.meta["triangles_from"] = None
        m.bones = st["bones"]
        m.rig = st["rig"]
        m.clips = st["clips"]
        m.maps_changed = [k for k in st.get("maps_changed", []) if k in MAPS]
        if m.maps_changed:      # the session's own pixels over the opened file's, by the list, never by what is there
            from PIL import Image
            tex = dict(m.tex)
            for k in m.maps_changed:
                tex[k] = np.asarray(Image.open(folder / "tex" / f"{k}.png").convert("RGBA")).copy()
            m._tex = tex
        m.sel = {}
        for name, s in st["selections"].items():
            mask = np.zeros(len(m.F), bool)
            mask[np.asarray(s["tris"], int)] = True
            m.sel[name] = {"tris": mask, "where": s["where"]}
        import inside as IN
        m.inside = IN.load(folder)
        return m

    def write(self, folder: Path, source: Path | None = None) -> None:
        """Everything this model holds, into folder (the session's model/)."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        if source is not None:
            shutil.copyfile(source, folder / "source.glb")
        arrays = {"P": self.P, "F": self.F, "src": self.src, **self.A}
        if self.W is not None:
            arrays["W"] = self.W
        tmp = folder / "mesh.tmp.npz"
        np.savez(tmp, **arrays)
        tmp.replace(folder / "mesh.npz")
        if self.maps_changed:
            from PIL import Image
            (folder / "tex").mkdir(exist_ok=True)
            for k in self.maps_changed:
                tmp = folder / "tex" / f"{k}.tmp.png"
                Image.fromarray(np.ascontiguousarray(self._tex[k])).save(tmp, "PNG")
                tmp.replace(folder / "tex" / f"{k}.png")
        st = {"meta": self.meta, "bones": self.bones, "rig": self.rig, "clips": self.clips,
              "maps_changed": list(self.maps_changed),
              "selections": {k: {"tris": np.where(v["tris"])[0].tolist(), "where": v["where"]} for k, v in self.sel.items()}}
        import inside as IN
        IN.write(self, folder)
        (folder / "state.tmp.json").write_text(json.dumps(st))
        (folder / "state.tmp.json").replace(folder / "state.json")

    def clone(self) -> "Model":
        """A copy to change: a command works on it and keeps it only when it succeeds (a refusal changes nothing)."""
        import copy
        c = Model()
        # the dict is copied, never shared: a paint replaces a map's array (set_map) and never writes into one
        c.g, c._tex, c.maps_changed = self.g, dict(self._tex), list(self.maps_changed)
        c.inside = self.inside
        c.P, c.F, c.src = self.P.copy(), self.F.copy(), self.src.copy()
        c.A = {k: v.copy() for k, v in self.A.items()}
        c.W = None if self.W is None else self.W.copy()
        c.sel = {k: {"tris": v["tris"].copy(), "where": copy.deepcopy(v["where"])} for k, v in self.sel.items()}
        c.bones, c.rig, c.clips, c.meta = (copy.deepcopy(x) for x in (self.bones, self.rig, self.clips, self.meta))
        return c

    # ---- what changes ---------------------------------------------------------------------------------------------
    def touched(self) -> None:
        """The mesh changed: forget what was worked out from it."""
        self._topo = None

    def set_map(self, name: str, pixels: np.ndarray) -> None:
        """A map's new pixels (H, W, 4) uint8: the array is replaced, never written into, so a clone keeps its own."""
        if name not in self.tex:
            raise Refused(f"the model has no {name} map")
        if pixels.shape != self._tex[name].shape:
            raise Refused(f"{name}'s new pixels are {pixels.shape}, not {self._tex[name].shape}")
        self._tex = {**self._tex, name: np.ascontiguousarray(pixels, np.uint8)}
        if name not in self.maps_changed:
            self.maps_changed.append(name)
        self.touched()

    @property
    def tex(self) -> dict:
        """name -> pixels (H, W, 4) uint8 of each map the material has."""
        if not self._tex:
            mat = (self.g.J.get("materials") or [{}])[0]
            for name, info in material_maps(mat).items():
                self._tex[name] = self.g.texture_pixels(info["index"])
        return self._tex

    def factors(self) -> tuple[float, float]:
        """(metallicFactor, roughnessFactor) the metal-roughness map is multiplied by: the opened material's, until `metal`
        has worked them into the map (D65)."""
        if "metal" in self.meta:
            return (1.0 if self.tex["metallicRoughness"][..., 2].any() else 0.0), 1.0
        pbr = (self.g.J.get("materials") or [{}])[0].get("pbrMetallicRoughness", {})
        return float(pbr.get("metallicFactor", 1.0)), float(pbr.get("roughnessFactor", 1.0))

    @property
    def maps(self) -> list[str]:
        mat = (self.g.J.get("materials") or [{}])[0]
        have = material_maps(mat)
        return [k for k in MAPS if k in have]

    # ---- the surface ----------------------------------------------------------------------------------------------
    def topo(self) -> dict:
        """Spots (welded corners), triangles over spots, edges and pieces, worked out once per change."""
        if self._topo is None:
            V, _, corner_of = weld(self.P, self.F)
            T = corner_of[self.F]
            key = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
            tri_of = np.tile(np.arange(len(T)), 3)
            ok = key[:, 0] != key[:, 1]
            uniq, inv, cnt = np.unique(key[ok], axis=0, return_inverse=True, return_counts=True)
            inv = inv.ravel()
            # pieces: triangles joined across shared edges (as stages/judge/inspect.py counts them)
            order = np.argsort(inv, kind="stable")
            e_sorted, t_sorted = inv[order], tri_of[ok][order]
            same = e_sorted[1:] == e_sorted[:-1]
            a, b = t_sorted[1:][same], t_sorted[:-1][same]
            m = len(T)
            G = sparse.coo_matrix((np.ones(len(a)), (a, b)), shape=(m, m))
            n_p, lab = csgraph.connected_components(G, directed=False)
            # number the pieces by size, the largest first
            sizes = np.bincount(lab, minlength=n_p)
            rank = np.empty(n_p, int)
            rank[np.argsort(-sizes, kind="stable")] = np.arange(n_p)
            self._topo = {"V": V, "T": T, "corner_of": corner_of, "edges": uniq, "edge_count": cnt,
                          "pieces": n_p, "piece_of": rank[lab], "open_edges": int((cnt == 1).sum()),
                          "crowded_edges": int((cnt > 2).sum())}
        return self._topo

    def centroids(self) -> np.ndarray:
        return self.P[self.F].mean(1)

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        used = np.unique(self.F)
        return self.P[used].min(0), self.P[used].max(0)

    def bone_names(self) -> list[str]:
        return [b["name"] for b in self.bones]

    def clip_names(self) -> list[str]:
        return [c["name"] for c in self.clips]

    def summary(self, changed: str | None = None) -> dict:
        t = self.topo()
        lo, hi = self.bounds()
        r4 = lambda v: [round(float(x), 4) for x in v]
        # the triangle count is information, never a limit: the count now and the count the session opened with
        # (the owner, 2026-12-18: "there should be no budget limits")
        out = {"triangles": int(len(self.F)), "triangles_from": self.meta.get("triangles_from"), "kind": self.meta.get("kind"),
               "bounds": {"min": r4(lo), "max": r4(hi)}, "height_m": round(float(hi[1] - lo[1]), 4),
               "real_height_m": self.meta.get("height_m"), "kind_from": self.meta.get("kind_from"),
               "pieces": int(t["pieces"]), "open_edges": t["open_edges"], "holes": holes(self) if t["open_edges"] else [],
               "maps": self.maps,
               "skinned": self.W is not None and bool(self.bones), "joints": self.bone_names(),
               "clips": self.clip_names(), "selections": list(self.sel),
               "front": self.front(), "changed": changed}
        if self.inside:
            import inside as IN
            out["inside"] = IN.about(self)
        return out

    def front(self) -> str:
        """The way the model faces: asset.json's axes.front when it says -z, +x or -x, else the contract's +z. The named
        views follow it (front shows its face); points and cameras stay in the model's own axes."""
        f = self.meta.get("front")
        if f is None:
            f = "+z"
            aj = self.meta.get("asset_json")
            try:
                d = json.loads(Path(aj).read_text()) if aj else {}
                g = (d.get("axes") or {}).get("front")
                if g in ("+z", "-z", "+x", "-x"):
                    f = g
            except (OSError, ValueError):
                pass
            self.meta["front"] = f
        return f

    # ---- selections -----------------------------------------------------------------------------------------------
    def selection(self, name: str) -> np.ndarray:
        if name not in self.sel:
            raise Refused(f"no selection named {name!r}; make one with select", list(self.sel))
        return self.sel[name]["tris"]

    def carry(self, parent: np.ndarray, extra: int = 0) -> None:
        """The triangles were made again: triangle k now comes from old triangle parent[k] (-1: new, in none), and
        `extra` more triangles follow. Every selection goes with its triangles; weights stay per corner."""
        for s in self.sel.values():
            old = s["tris"]
            new = np.zeros(len(parent) + extra, bool)
            ok = parent >= 0
            new[:len(parent)][ok] = old[parent[ok]]
            s["tris"] = new


def hole_loops(m: "Model") -> list[list[tuple[int, int]]]:
    """The model's openings: each a loop of open edges as (spot, next spot) in the winding of the triangle that owns
    the edge, the longest loop first (then by where its middle is, so the numbers stay put between calls)."""
    t = m.topo()
    T = t["T"]
    count = {}
    for k in range(len(T)):
        for i in range(3):
            a, b = int(T[k, i]), int(T[k, (i + 1) % 3])
            if a != b:
                key = (min(a, b), max(a, b))
                count[key] = count.get(key, 0) + 1
    nxt = {}
    for k in range(len(T)):
        for i in range(3):
            a, b = int(T[k, i]), int(T[k, (i + 1) % 3])
            if a != b and count[(min(a, b), max(a, b))] == 1:
                nxt.setdefault(a, []).append(b)
    seen, loops = set(), []
    for a0 in sorted(nxt):
        for b0 in nxt[a0]:
            if (a0, b0) in seen:
                continue
            loop, a, b = [], a0, b0
            while (a, b) not in seen:
                seen.add((a, b))
                loop.append((a, b))
                outs = [x for x in nxt.get(b, []) if (b, x) not in seen]
                if not outs:
                    break
                a, b = b, outs[0]
            loops.append(loop)
    V = t["V"]
    key = lambda lp: (-len(lp), *np.round(V[np.unique(np.array(lp).ravel())].mean(0), 4).tolist())
    return sorted(loops, key=key)


def holes(m: "Model") -> list[dict]:
    """The summary's holes: {hole (its number, for fill), edges, centre, across (its widest, metres)}."""
    V = m.topo()["V"]
    out = []
    for i, lp in enumerate(hole_loops(m)):
        s = np.unique(np.array(lp).ravel())
        P = V[s]
        c = P.mean(0)
        across = float(np.linalg.norm(P[:, None] - P[None], axis=2).max()) if len(P) > 1 else 0.0
        out.append({"hole": i, "edges": len(lp), "centre": [round(float(x), 4) for x in c], "across": round(across, 4)})
    return out
