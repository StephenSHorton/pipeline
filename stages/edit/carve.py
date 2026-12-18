"""The `cut` command: cut the surface in place between a selection and the rest (or along a plane), and close each
side's opening with a cap painted from a texel the model already has.

Built from cut.py (the animate work's mouth and tail cuts) and its slice_plane, made general and steered by the
caller in place of the fixed lip finder of openings.py:

1. A selection made with a plane (alone, or as a term of a top-level `and`) is first cut along that plane exactly:
   the triangles the plane crosses inside the selection's other terms are split, and so are their neighbours across
   a split edge, so no crack opens. Split faces keep their texture: every new corner takes the texture point, normal,
   tangent and weights part way between its edge's two corners. The selection is then worked out again on the split
   triangles. A selection made otherwise has a border that follows its triangles.
2. Where the selection meets the other side (`rest`: everything else; or a second selection: only where the two
   touch), each spot gets a copy for the selection's triangles, moved `gap` metres into the selection (default
   5e-5 m, cut.CUT_GAP: far enough that welders keep the two apart).
3. Each opening is closed with a fan of new triangles to a middle point (the opening's centre; with `inside`, sunk
   into its own side, so a mouth has a hollow tongue and palate). An opening that runs between two uncut ends is
   closed by one fan per side to a middle point the two share, so the surface stays closed all round. Every cap
   triangle takes a small texture triangle inside one texel: the darkest under the cut's two sides ("darkest", the
   painted lips of a mouth), or the texel nearest in colour to [r, g, b].

The material and all four maps stay as they were. The caps are named selections (<name>_cap on the selection's side,
which also joins the selection, and <name>_cap_rest on the other). No model, CPU only.
"""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

import cut as CUT
import paint as PT
import tangents as TG
import where as WH
from model import Model, Refused, good_name


# ---- corners ----------------------------------------------------------------------------------------------------

class Corners:
    """New corners collected during one cut, appended to the model at the end."""

    def __init__(self, m: Model):
        self.m = m
        self.n0 = len(m.P)
        self.P, self.src, self.W = [], [], []
        self.A = {k: [] for k in m.A}

    def copy(self, c: int, p=None) -> int:
        m = self.m
        self.P.append(m.P[c] if p is None else np.asarray(p, float))
        for k in m.A:
            self.A[k].append(m.A[k][c] if c < self.n0 else self.A[k][c - self.n0])
        self.src.append(m.src[c] if c < self.n0 else self.src[c - self.n0])
        if m.W is not None:
            self.W.append(m.W[c] if c < self.n0 else self.W[c - self.n0])
        return self.n0 + len(self.P) - 1

    def get(self, k: str, c: int):
        return self.m.A[k][c] if c < self.n0 else self.A[k][c - self.n0]

    def between(self, ca: int, cb: int, f: float, p) -> int:
        """A corner part way (f) from corner ca to cb, at position p."""
        m = self.m
        near = ca if f < 0.5 else cb
        i = self.copy(near, p)
        j = i - self.n0
        if "NORMAL" in m.A:
            n = (1 - f) * self.get("NORMAL", ca) + f * self.get("NORMAL", cb)
            self.A["NORMAL"][j] = n / max(np.linalg.norm(n), 1e-12)
        if "TEXCOORD_0" in m.A:
            self.A["TEXCOORD_0"][j] = (1 - f) * self.get("TEXCOORD_0", ca) + f * self.get("TEXCOORD_0", cb)
        if "TANGENT" in m.A:
            ta, tb = self.get("TANGENT", ca), self.get("TANGENT", cb)
            t = (1 - f) * ta[:3] + f * tb[:3]
            n = self.A["NORMAL"][j]
            t = t - n * (t @ n)
            self.A["TANGENT"][j] = np.r_[t / max(np.linalg.norm(t), 1e-12), (ta if f < 0.5 else tb)[3]]
        if m.W is not None:
            wa = m.W[ca] if ca < self.n0 else self.W[ca - self.n0]
            wb = m.W[cb] if cb < self.n0 else self.W[cb - self.n0]
            w = (1 - f) * wa + f * wb
            self.W[j] = w / max(w.sum(), 1e-12)
        return i

    def commit(self) -> np.ndarray:
        m = self.m
        if not self.P:
            return np.zeros(0, int)
        m.P = np.vstack([m.P, np.array(self.P)])
        for k in m.A:
            m.A[k] = np.vstack([m.A[k], np.array(self.A[k])])
        m.src = np.r_[m.src, np.array(self.src, int)]
        if m.W is not None:
            m.W = np.vstack([m.W, np.array(self.W)])
        return np.arange(self.n0, len(m.P))


def compact(m: Model) -> None:
    """Drop corners no triangle uses."""
    used = np.unique(m.F)
    if len(used) == len(m.P):
        return
    remap = np.full(len(m.P), -1)
    remap[used] = np.arange(len(used))
    m.P = m.P[used]
    m.A = {k: v[used] for k, v in m.A.items()}
    m.src = m.src[used]
    if m.W is not None:
        m.W = m.W[used]
    m.F = remap[m.F]


# ---- 1. split along a plane ---------------------------------------------------------------------------------------

def slice_plane(m: Model, n: np.ndarray, d: float, region: np.ndarray) -> tuple[np.ndarray, float]:
    """Split every triangle in region (mask over m.F) that the plane n.x = d crosses, and each neighbour across a split
    edge in two (as cut.slice_plane does). Changes m in place; returns (parent of each triangle now, the plane's
    offset as used: moved 3e-4 m off any corner lying on it, so no piece comes out flat)."""
    t = m.topo()
    V, T = t["V"], t["T"]
    s = V @ n - d
    if (np.abs(s[np.unique(T[region])]) < 1e-4).any() if region.any() else False:
        d += 3e-4
        s = V @ n - d
    C = Corners(m)
    made = {}

    def edge_point(a, b):
        key = (min(a, b), max(a, b))
        if key not in made:
            lo, hi = key
            f = s[lo] / (s[lo] - s[hi])
            made[key] = V[lo] + f * (V[hi] - V[lo])
        return made[key]

    def corner_on(ca, cb, a, b):
        p = edge_point(a, b)
        den = V[b] - V[a]
        f = float(np.dot(p - V[a], den) / max(np.dot(den, den), 1e-24))
        return C.between(ca, cb, f, p)

    out_F, parent = [], []
    split = np.zeros(len(T), bool)
    pieces = {}
    for k in np.where(region)[0]:
        sp = T[k]
        side = s[sp] > 0
        if side.all() or (~side).all() or len(set(sp.tolist())) < 3:
            continue
        lone = [i for i in range(3) if side[i] != side[(i + 1) % 3] and side[i] != side[(i + 2) % 3]][0]
        k0, k1, k2 = lone, (lone + 1) % 3, (lone + 2) % 3
        cs = m.F[k]
        p1 = corner_on(cs[k0], cs[k1], sp[k0], sp[k1])
        p2 = corner_on(cs[k0], cs[k2], sp[k0], sp[k2])
        pieces[k] = [[cs[k0], p1, p2], [p1, cs[k1], cs[k2]], [p1, cs[k2], p2]]
        split[k] = True
    # neighbours across a split edge, outside the region: cut in two at that edge's new point
    if made:
        E = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
        tri_of = np.tile(np.arange(len(T)), 3)
        for (a, b) in list(made):
            hits = tri_of[(E[:, 0] == a) & (E[:, 1] == b)]
            for k in hits:
                if split[k]:
                    continue
                tri, cs = list(T[k]), list(m.F[k])
                ia, ib = tri.index(a), tri.index(b)
                if (ib - ia) % 3 != 1:
                    ia, ib = ib, ia
                ic = 3 - ia - ib
                cp = corner_on(cs[ia], cs[ib], tri[ia], tri[ib])
                pieces[k] = [[cs[ia], cp, cs[ic]], [cp, cs[ib], cs[ic]]]
                split[k] = True
    for k in range(len(T)):
        for f in pieces.get(k, [m.F[k]]):
            out_F.append(f)
            parent.append(k)
    C.commit()
    m.F = np.array(out_F, np.int64)
    m.touched()
    return np.array(parent), d


# ---- 2 and 3. split the corners at the border and close the openings ----------------------------------------------

def _open_mids(m: Model) -> np.ndarray:
    t = m.topo()
    e = t["edges"][t["edge_count"] == 1]
    return (t["V"][e[:, 0]] + t["V"][e[:, 1]]) / 2


def run(m: Model, args: dict) -> dict:
    between = args.get("between")
    plane = args.get("plane")
    cap = args.get("cap") or {}
    paint = cap.get("paint", "darkest")
    inside = bool(cap.get("inside", False))
    gap = float(args.get("gap", CUT.CUT_GAP) or CUT.CUT_GAP)
    if between is not None and plane is not None:
        raise Refused("cut takes between or plane, not both. A bare plane cuts the WHOLE model in two. To cut along a plane "
                      "only in one part (a jaw under the lip line), make the plane part of the selection: select {name, "
                      "where: {and: [{box: ...}, {plane: {point, normal, side}}]}}, then cut {between: [name, \"rest\"]}: "
                      "the triangles the plane crosses inside the box are split along it", ["between", "plane"])
    if between is None and plane is None:
        raise Refused("cut takes one of between ([selection, \"rest\"]) or plane ({point, normal}; it cuts the whole "
                      "model)", ["between", "plane"])
    if gap > 0.05:
        raise Refused(f"gap {gap} m is more than 5 cm; it is the hair between the two sides, not a move")
    if not (paint == "darkest" or (isinstance(paint, list) and len(paint) == 3)):
        raise Refused(f"cap.paint {paint!r} is not \"darkest\" or [r, g, b]", ["darkest", "[r, g, b]"])
    n_tris0 = len(m.F)
    open0 = _open_mids(m)
    if plane is not None:
        n = np.asarray(plane["normal"], float)
        if np.linalg.norm(n) < 1e-9:
            raise Refused("plane.normal must not be zero")
        n = n / np.linalg.norm(n)
        d = float(n @ np.asarray(plane["point"], float))
        name_a, name_b = "above", "below"
        parent, d = slice_plane(m, n, d, np.ones(len(m.F), bool))
        m.carry(parent)
        A = (m.centroids() @ n - d) > 0
        if A.all() or not A.any():
            raise Refused("the plane does not cross the model")
        m.sel[name_a] = {"tris": A.copy(), "where": {"plane": {"point": list(map(float, plane["point"])), "normal": n.tolist(), "side": "above"}}}
        m.sel[name_b] = {"tris": ~A, "where": {"plane": {"point": list(map(float, plane["point"])), "normal": n.tolist(), "side": "below"}}}
        B = ~A
    else:
        if not isinstance(between, list) or len(between) != 2:
            raise Refused("between is [selection, \"rest\"] or [selection, selection]")
        name_a, name_b = between
        if name_a not in m.sel:
            raise Refused(f"no selection named {name_a!r}", list(m.sel))
        if name_b != "rest" and name_b not in m.sel:
            raise Refused(f"no selection named {name_b!r}; the second is \"rest\" or a selection", ["rest", *m.sel])
        if name_b == name_a:
            raise Refused("a selection cannot be cut from itself", ["rest", *[k for k in m.sel if k != name_a]])
        A0 = m.selection(name_a)
        if not A0.any() or A0.all():
            raise Refused(f"{name_a} holds {int(A0.sum())} of {len(A0)} triangles: nothing to cut it from")
        w = m.sel[name_a]["where"]
        planes = WH.planes_in(w) if w else []
        moved = {}
        for pl in planes:
            n = np.asarray(pl["normal"], float)
            n = n / np.linalg.norm(n)
            d = float(n @ np.asarray(pl["point"], float))
            other = WH.without_planes(w)
            region = WH.evaluate(m, other) if other else np.ones(len(m.F), bool)
            parent, d2 = slice_plane(m, n, d, region)
            m.carry(parent)
            moved[id(pl)] = d2 - d
        if planes:
            m.sel[name_a]["tris"] = WH.evaluate(m, w, planes=moved)
        A = m.selection(name_a).copy()
        B = ~A if name_b == "rest" else m.selection(name_b) & ~A
        if not A.any():
            raise Refused(f"{name_a} holds no triangles once cut along its plane")
    t = m.topo()
    T = t["T"]
    border = np.zeros(len(t["V"]), bool)
    border[np.intersect1d(np.unique(T[A]), np.unique(T[B]))] = True
    if not border.any():
        raise Refused(f"{name_a} and {name_b} do not touch: there is nothing to cut between them")
    # the paint for the caps, from the model as it is now (before the copies)
    if paint == "darkest":
        near = A | (B & border[T].any(1))
        dk = PT.darkest(m, near)
        cap_ij, cap_rgb, cap_how = dk["ij"], dk["rgb"], f"the darkest texel under the cut (brightness {dk['lum']:.2f})"
    else:
        nc = PT.nearest_colour(m, paint)
        if nc["off"] > 90:
            raise Refused(f"no texel near {paint} in the texture (nearest {nc['rgb'].tolist()}); painting new texels comes "
                          "with the paint commands: use \"darkest\" or a colour the model has")
        cap_ij, cap_rgb, cap_how = nc["ij"], nc["rgb"], f"the texel nearest {list(paint)}"
    size = PT.texels(m)["size"]
    # 2. split: side A's corners at border spots become copies moved `gap` into side A
    V, C_ = t["V"], m.centroids()
    newpos = {}
    for s_ in np.where(border)[0]:
        ring = A & (T == s_).any(1)
        c = C_[ring].mean(0) - V[s_]
        newpos[int(s_)] = V[s_] + gap * c / max(np.linalg.norm(c), 1e-12)
    Cn = Corners(m)
    F = m.F.copy()
    for k in np.where(A & border[T].any(1))[0]:
        for i in range(3):
            s_ = int(T[k, i])
            if s_ in newpos:
                F[k, i] = Cn.copy(int(m.F[k, i]), newpos[s_])
    Cn.commit()
    m.F = F
    m.touched()
    # 3. close: the boundary edges the cut opened, side by side
    t = m.topo()
    T = t["T"]
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    owner = np.tile(np.arange(len(T)), 3)
    key = np.sort(E, 1)
    _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    single = (cnt[inv.ravel()] == 1) & (key[:, 0] != key[:, 1])
    if len(open0):
        mids = (t["V"][key[:, 0]] + t["V"][key[:, 1]]) / 2
        dist, _ = cKDTree(open0).query(mids)
        single &= dist > 1e-5
    V = t["V"]
    Cc = m.centroids()
    chains = []
    for side, mask in (("a", A), ("b", ~A)):
        sel = single & mask[owner]
        if not sel.any():
            continue
        de, ow = E[sel], owner[sel]
        for ch in CUT._chains(de):
            inch = np.isin(de[:, 0], ch) & np.isin(de[:, 1], ch)
            ends = len(ch) - len(np.unique(de[inch][:, 0]))   # a path has an end with no edge leaving it
            chains.append({"side": side, "spots": ch, "edges": de[inch], "owners": ow[inch], "loop": ends == 0})
    if not chains:
        raise Refused("the cut opened nothing to close")
    # middles: a loop has its own; an open path shares one with the nearest open path of the other side
    for c in chains:
        pts = V[c["spots"]]
        ctr = pts.mean(0)
        rad = max(np.linalg.norm(pts - ctr, axis=1).max(), 1e-6)
        mid = ctr
        if inside:
            own = (A if c["side"] == "a" else ~A)
            near = own & (np.linalg.norm(Cc - ctr, axis=1) < 2.5 * rad)
            if near.any():
                dv = Cc[near].mean(0) - ctr
                L = np.linalg.norm(dv)
                if L > 1e-9:
                    mid = ctr + dv / L * min(0.6 * rad, 0.5 * L)
        c["mid"] = mid
    opens = [c for c in chains if not c["loop"]]
    for c in opens:
        if c["side"] != "a" or "pair" in c:
            continue
        others = [o for o in opens if o["side"] == "b" and "pair" not in o]
        if others:
            o = min(others, key=lambda o: np.linalg.norm(V[o["spots"]].mean(0) - V[c["spots"]].mean(0)))
            shared = (c["mid"] + o["mid"]) / 2
            c["mid"], o["mid"] = shared, shared
            c["pair"], o["pair"] = True, True
    Ck = Corners(m)
    new_tris, cap_side = [], []
    for c in chains:
        for (a, b), k in zip(c["edges"], c["owners"]):
            tri, cs = list(T[k]), list(m.F[k])
            ca, cb = cs[tri.index(a)], cs[tri.index(b)]
            pa, pb, pm = V[a], V[b], c["mid"]
            nrm = np.cross(pa - pb, pm - pb)
            nrm = nrm / max(np.linalg.norm(nrm), 1e-12)
            c0, c1 = Ck.copy(int(cb), pb), Ck.copy(int(ca), pa)
            c2 = Ck.copy(int(cb), pm)
            if m.W is not None:
                Ck.W[c2 - Ck.n0] = (m.W[ca] + m.W[cb]) / 2
            for ci in (c0, c1, c2):
                Ck.A["NORMAL"][ci - Ck.n0] = nrm
            new_tris.append([c0, c1, c2])
            cap_side.append(c["side"])
    new_c = Ck.commit()
    uv = PT.cap_uv(cap_ij, size, len(new_tris))
    NT = np.array(new_tris, np.int64)
    for k in range(3):
        m.A["TEXCOORD_0"][NT[:, k]] = uv[:, k]
    m.F = np.vstack([m.F, NT])
    m.A["TANGENT"][new_c] = TG.tangents(m.P, m.F, m.A["NORMAL"], m.A["TEXCOORD_0"], new_c)[new_c]
    # the copies left behind at the border (and the corners slice_plane made) also get tangents square to their normal
    m.carry(np.arange(len(m.F) - len(NT)), extra=len(NT))
    side = np.array(cap_side)
    is_new = np.zeros(len(m.F), bool)
    is_new[-len(NT):] = True
    cap_a = np.zeros(len(m.F), bool)
    cap_b = np.zeros(len(m.F), bool)
    cap_a[-len(NT):] = side == "a"
    cap_b[-len(NT):] = side == "b"
    caps = []
    if plane is None:
        m.sel[name_a]["tris"] |= cap_a
        if cap_a.any():
            m.sel[f"{name_a}_cap"] = {"tris": cap_a, "where": None}
            caps.append(f"{name_a}_cap")
        if cap_b.any():
            nb = f"{name_a}_cap_rest" if name_b == "rest" else f"{name_b}_cap"
            m.sel[nb] = {"tris": cap_b, "where": None}
            caps.append(nb)
            if name_b != "rest":
                m.sel[name_b]["tris"] |= cap_b
    else:
        m.sel["above"]["tris"] |= cap_a
        m.sel["below"]["tris"] |= cap_b
        for nm, mk in (("above_cap", cap_a), ("below_cap", cap_b)):
            if mk.any():
                m.sel[nm] = {"tris": mk, "where": None}
                caps.append(nm)
    for s in m.sel.values():      # a where no longer says which triangles a selection holds once caps were added
        if s["where"] is not None and (s["tris"] & is_new).any():
            s["where"] = None
    compact(m)
    m.touched()
    t = m.topo()
    return {"triangles_added": int(len(m.F) - n_tris0), "open_edges": t["open_edges"], "caps": caps,
            "cap_triangles": int(len(NT)), "cap_paint": {"rgb": [int(x) for x in cap_rgb], "texel": [int(x) for x in cap_ij],
                                                       "how": cap_how},
            "cut_spots": int(border.sum()), "pieces": int(t["pieces"]), "loops": sum(c["loop"] for c in chains),
            "openings": len(chains)}


def name_ok(name: str) -> None:
    if not good_name(name):
        raise Refused(f"{name!r} is not a name: use letters, digits, _ and -")
