"""Cut faces for a limb that comes off (docs/decisions.md D64): for a four-legged animal with inside parts (inside.py, D61),
the skin and the parts split on one flat plane across a limb, and both sides closed with a cap that shows the cross-section:
hide, flesh, tendon, bone and marrow.

Nothing here changes the session's skin or its parts. `make` works them out when a version is saved with its inside parts
(pack.save) or a cut is looked at (show: cut), and answers meshes of their own. The whole skin stays the file's first mesh, as it was: a
game shows it until something is cut, then hides it and shows the pieces.

  - A place is where a limb may be cut: across the middle of each long bone of a leg that stands free of the body. The plane slides along the bone
    until it crosses the limb in one closed outline and parts the skin there in two; a place with none is left out, with why.
  - A piece is the skin between two cuts (body, front_l_middle, front_l_end ...). At a cut both pieces get the same corners with the
    same weights, so they meet in every pose.
  - A cap is the outline filled with triangles, using only the outline's own corners: it moves as the skin's edge does and
    cannot come loose. What is on it is a picture painted texel by texel from the parts' own cross-sections, bone over
    tendon over flesh, so there are no layers that could flicker or slide through one another.
  - The parts are split on the same planes and closed. Their new corners hang on the cap, so they stay flush with it.

Done in numpy like shape.py; sculta is not used (D64 says why). No model, CPU only."""
from __future__ import annotations

import numpy as np

import inside as IN
from model import Model, Refused

SKIN, CAP, INSIDE = "skin_piece", "cap", "inside"
# the bones of a leg that may be cut, by the word in their name, and what the place is called: the two long bones clear of the body.
# The bones above them lie in the trunk, where a flat cut goes through the ribs and the other leg too
PLACES = {"front": (("lower", "upper"), ("foot", "lower")), "back": (("shin", "upper"), ("foot", "lower"))}
ALONG = (0.5, 0.45, 0.55, 0.4, 0.6, 0.35, 0.65, 0.3, 0.7)      # shares of the bone, the middle first
CLEAR = 0.002          # of an edge: no corner of the skin this close to the plane, or slivers come out of the cut
FLAT = 0.04            # of a cap's size: a cap that goes no further out of flat in the clips is taken at once,
BENT = 0.12            # and one that goes further than this not at all; between them the flattest of those looked at. This many planes
LOOKS = 9              # are looked at, and no more: each one splits the skin
THIN = 0.03            # share of the cap a limb's bone (or a robot's rod) should show: a bone may run out to a needle at one end, so with
                       # less than this the plane looks further along the limb
EDGE = 3               # texels of cap past its outline, so nearest sampling never reads a neighbour's
BIG = 64               # texels a cap is wide or high at most, border included
SMALL = 24             # and along its longer side at least, however coarse the skin's own picture is
SLAB = 0.3             # share of bone past which a cross-section is a slab and not a limb (a shoulder, a hip)
# materials from the back of the picture to the front; one not named here goes with the flesh
ORDER = {"flesh": 0, "tendon": 1, "wood": 1, "horn": 2, "metal": 2, "bone": 3}


HOW = ("Uncut, only the skin (the file's first mesh) shows; keep every skin_, cap_ and inside_ mesh hidden. To cut at a place: hide the "
       "first mesh; on the animal show the skin_ mesh of every piece still on it and the place's body cap, never a piece named in the place's `loose`; "
       "on a second copy of the model, posed the same, show only the skin_ meshes of the `loose` pieces and the limb cap, and let it "
       "fall. A second cut further up the limb: the animal shows the new body cap in place of the old one, and the second piece shows "
       "only what was still on the animal, with the new limb cap at its top and the old body cap at its other end. The inside_ meshes are split at the same "
       "places and are only needed where a game takes the skin off as well; `piece` says which piece a mesh belongs to.")


# ---- one surface and a plane ------------------------------------------------------------------------------------------
class Surface:
    """Triangles over welded spots, with whatever each triangle's corner carries (uv, normal ...). A cut adds spots and splits
    triangles; `piece` says which side of the cuts each triangle is on."""

    def __init__(self, P, F, W, per_corner: dict):
        _, first, weld = np.unique(np.round(P, 6), axis=0, return_index=True, return_inverse=True)
        self.X, self.W = np.asarray(P, float)[first], np.asarray(W, float)[first]
        self.T = weld.ravel()[F]
        self.C = {k: np.asarray(v, float)[F] for k, v in per_corner.items()}
        ok = (self.T[:, 0] != self.T[:, 1]) & (self.T[:, 1] != self.T[:, 2]) & (self.T[:, 2] != self.T[:, 0])
        self.T, self.C = self.T[ok], {k: v[ok] for k, v in self.C.items()}
        self.piece = np.zeros(len(self.T), int)

    def side(self, at, n):
        return (self.X - at) @ n

    def loops(self, at, n, only=None):
        """The outlines the plane cuts, each [(spot under, spot over), ...] in order, open ones left out; and how many were open.
        The limb's far side is under (negative)."""
        s = self.side(at, n)
        up = s[self.T] >= 0
        cross = np.where(up.any(1) & ~up.all(1) & (True if only is None else only))[0]
        nxt: dict = {}
        for t in cross:
            a = [(int(self.T[t, i]), int(self.T[t, (i + 1) % 3])) for i in range(3)]
            down = next((q, p) for p, q in a if s[p] >= 0 > s[q])
            rise = next((p, q) for p, q in a if s[p] < 0 <= s[q])
            nxt.setdefault(down, []).append((rise, int(t)))
        out, open_ = [], 0
        while nxt:
            start = e = next(iter(nxt))
            ring, tris = [], []
            while e in nxt:
                to = nxt[e]
                f, t = to.pop()
                if not to:
                    del nxt[e]
                ring.append(e), tris.append(t)
                e = f
                if e == start:
                    break
            if e == start and len(ring) > 2:
                out.append((ring, tris))
            else:
                open_ += 1
        return out, open_

    def points(self, ring, at, n):
        s = self.side(at, n)
        a, b = np.array(ring).T
        u = (s[a] / (s[a] - s[b]))[:, None]
        return self.X[a] * (1 - u) + self.X[b] * u, u, a, b

    def split(self, rings, at, n, name: int, weights) -> bool:
        """Split the triangles along the outlines (weights: of places on them) and give what lies past them (under) the piece `name`; pieces cut off before stay.
        False, with nothing changed, when the surface goes round and joins up again."""
        s, spot, X, W = self.side(at, n), {}, [self.X], [self.W]
        for ring, _ in rings:
            Q = self.points(ring, at, n)[0]
            w = weights(Q)
            for e in range(len(ring)):
                spot[ring[e]] = sum(map(len, X)) + e
            X.append(Q), W.append(w)
        hit = sorted({t for _, tris in rings for t in tris})
        T, C, of, under = [], {k: [] for k in self.C}, [], []
        for t in hit:
            for want in (False, True):      # over, under
                poly = []
                for i in range(3):
                    p, q = int(self.T[t, i]), int(self.T[t, (i + 1) % 3])
                    if (s[p] < 0) == want:
                        poly.append((p, i, i, 0.0))
                    if (s[p] < 0) != (s[q] < 0):
                        e = (p, q) if s[p] < 0 else (q, p)
                        poly.append((spot[e], i, (i + 1) % 3, s[p] / (s[p] - s[q])))
                for i in range(1, len(poly) - 1):
                    tri = (poly[0], poly[i], poly[i + 1])
                    T.append([c[0] for c in tri]), of.append(t), under.append(want)
                    for k, v in self.C.items():
                        C[k].append([v[t, c[1]] * (1 - c[3]) + v[t, c[2]] * c[3] for c in tri])
        keep = np.ones(len(self.T), bool)
        keep[hit] = False
        T2 = np.concatenate([self.T[keep], np.array(T, int).reshape(-1, 3)])
        cut = {frozenset((spot[r[i]], spot[r[(i + 1) % len(r)]])) for r, _ in rings for i in range(len(r))}
        side = np.r_[np.full(int(keep.sum()), -1), np.array(under, int)]
        got = flood(T2, side == 1, cut)
        if (got & (side == 0)).any():
            return False
        piece = np.r_[self.piece[keep], self.piece[np.array(of, int)]] if of else self.piece
        piece = np.where(got & (piece == 0), name, piece)
        self.X, self.W, self.T, self.piece = np.concatenate(X), np.concatenate(W), T2, piece
        self.C = {k: np.concatenate([v[keep], np.array(C[k], float).reshape(-1, 3, v.shape[2])]) for k, v in self.C.items()}
        self.past = got
        return True

    def close(self, spots, fill, name: int, corners: dict) -> None:
        """A flat end on both pieces over the spots of one outline: triangles `fill` over them, `corners` what each spot carries there."""
        T = np.asarray(spots)[fill]
        self.T = np.concatenate([self.T, T, T[:, ::-1]])
        self.C = {k: np.concatenate([v, corners[k][fill], corners[k][fill[:, ::-1]]]) for k, v in self.C.items()}
        self.piece = np.r_[self.piece, np.full(len(T), name), np.zeros(len(T), int)]


def flood(T, seeds, wall) -> np.ndarray:
    """Every triangle reached from the seeds over shared edges, not over an edge of `wall`."""
    by: dict = {}
    for t, tri in enumerate(T.tolist()):
        for i in range(3):
            e = frozenset((tri[i], tri[(i + 1) % 3]))
            if e not in wall:
                by.setdefault(e, []).append(t)
    seen = seeds.copy()
    todo = list(np.where(seeds)[0])
    while todo:
        t = todo.pop()
        tri = T[t].tolist()
        for i in range(3):
            for o in by.get(frozenset((tri[i], tri[(i + 1) % 3])), ()):
                if not seen[o]:
                    seen[o] = True
                    todo.append(o)
    return seen


def four(W):
    """At most four bones a corner, summing to 1, as a file holds them."""
    W = np.array(W, float)
    if W.shape[1] > 4:
        np.put_along_axis(W, np.argsort(-W, 1, kind="stable")[:, 4:], 0, 1)
    W[W < 1e-6] = 0
    return W / W.sum(1, keepdims=True)


class Moves:
    """Where each bone takes a place in moments of the clips, to hang a cut's new corners where the uncut skin goes: a corner in
    the middle of an edge moves with the edge's ends, and the mean of their weights is not quite that when they turn apart."""
    MOST = 48           # moments, spread over every clip

    def __init__(self, m: Model):
        import clips as CL
        from muscle_geom import quat_mat
        keyed = [c for c in m.clips if any(c["channels"].values())]
        R, X = [], []
        for c in keyed:
            t = CL.frame_times(c)
            t = t[np.unique(np.linspace(0, len(t) - 1, max(2, self.MOST // len(keyed))).round().astype(int))]
            P, Q = CL.world(m, *CL.sample(m, c, t)[1:])
            R.append(quat_mat(Q)), X.append(P)
        self.heads = np.array([b["head"] for b in m.bones], float)
        self.R, self.X = (np.concatenate(R), np.concatenate(X)) if R else (None, None)

    def by(self, bones, x):
        """(moments, bones, 3): the place x as each bone carries it."""
        return np.einsum("fbij,bj->fbi", self.R[:, bones], x - self.heads[bones]) + self.X[:, bones]

    def each(self, bone, X):
        """(moments, n, 3): places as one bone carries them."""
        return np.einsum("fij,nj->fni", self.R[:, bone], X - self.heads[bone]) + self.X[:, bone][:, None]

    def hang(self, Q, ends, W, share) -> np.ndarray:
        """At most four weights for each place (q, 3) that is a mix of others: ends (q, k, 3) with weights W (q, k, bones), a `share` (q, k) of each."""
        mean = np.einsum("qk,qkb->qb", share, W)
        if self.R is None:
            return four(mean)
        from scipy.optimize import nnls
        out = np.zeros_like(mean)
        for i, q in enumerate(Q):
            bones = np.where(mean[i] > 0)[0]
            goal = sum(k * np.einsum("b,fbi->fi", w[bones], self.by(bones, x)) for k, w, x in zip(share[i], W[i], ends[i]))
            size = 10 * np.sqrt(len(goal))
            while True:
                A = self.by(bones, q) - goal[:, None]
                w = nnls(np.r_[A.transpose(0, 2, 1).reshape(-1, len(bones)), np.full((1, len(bones)), size)], np.r_[np.zeros(goal.size), size])[0]
                w = w / w.sum()
                if len(bones) <= 4:
                    break
                bones = bones[np.argsort(-w, kind="stable")[:4]]      # again with the four that count
            out[i, bones] = w
        return four(out)


# ---- flat shapes ------------------------------------------------------------------------------------------------------
def axes(n):
    """Two directions across the plane; from the far side of the cut (under) they run right and up."""
    e = np.array([0.0, 0, 1]) if abs(n[2]) < 0.8 else np.array([1.0, 0, 0])
    x = np.cross(n, e)
    x /= np.linalg.norm(x)
    return x, np.cross(n, x)


def winding(poly, q):
    """How many times the outline goes round each point (k,)."""
    a, b = poly[None] - q[:, None], np.roll(poly, -1, 0)[None] - q[:, None]
    t = np.arctan2(a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0], (a * b).sum(2))
    return np.rint(t.sum(1) / (2 * np.pi)).astype(int)


def area(p):
    q = np.roll(p, -1, 0)
    return float((p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]).sum() / 2)


def edge_distance(poly, q):
    a, b = poly[None], np.roll(poly, -1, 0)[None]
    d = b - a
    u = np.clip(((q[:, None] - a) * d).sum(2) / np.maximum((d * d).sum(2), 1e-18), 0, 1)
    return np.linalg.norm(q[:, None] - a - u[..., None] * d, axis=2).min(1)


def crosses_itself(p) -> bool:
    n, q = len(p), np.roll(p, -1, 0)
    c = lambda a, b, d: (b[0] - a[0]) * (d[1] - a[1]) - (b[1] - a[1]) * (d[0] - a[0])
    return any(c(p[i], q[i], p[j]) * c(p[i], q[i], q[j]) < 0 and c(p[j], q[j], p[i]) * c(p[j], q[j], q[i]) < 0
               for i in range(n) for j in range(i + 2, n) if (j + 1) % n != i)


def fill(p) -> np.ndarray:
    """A polygon (either way round) as triangles over its own corners, the best shaped ear first, wound left about."""
    n = len(p)
    ix, sign, out = list(range(n)), 1.0 if area(p) >= 0 else -1.0, []
    while len(ix) > 3:
        best = None
        for k in range(len(ix)):
            i, j, l = ix[k - 1], ix[k], ix[(k + 1) % len(ix)]
            a, b, c = p[i], p[j], p[l]
            twice = sign * ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
            long = max(((b - a) ** 2).sum(), ((c - b) ** 2).sum(), ((a - c) ** 2).sum())
            shape = twice / max(long, 1e-18)
            if twice > 0:
                q = p[[m for m in ix if m not in (i, j, l)]]
                w = [sign * ((v[0] - u[0]) * (q[:, 1] - u[1]) - (v[1] - u[1]) * (q[:, 0] - u[0])) for u, v in ((a, b), (b, c), (c, a))]
                if ((w[0] >= 0) & (w[1] >= 0) & (w[2] >= 0)).any():
                    shape -= 10          # not an ear: only when nothing else is left
            else:
                shape -= 20
            if best is None or shape > best[0]:
                best = shape, k, (i, j, l)
        out.append(best[2])
        ix.pop(best[1])
    out.append(tuple(ix))
    out = np.array(out, int)
    return out if sign > 0 else out[:, ::-1]


class Cap:
    """The outline of a cut (spots of the skin), flat: its corners across the plane, its triangles and its corners' weights."""

    def __init__(self, Q, W, at, n, moves):
        self.moves = moves
        self.at, self.n, self.x, self.y = at, n, *axes(n)
        self.Q, self.W = Q, W
        self.p = self.flat(Q)
        self.F = fill(self.p)

    def flat(self, Q):
        return np.c_[(Q - self.at) @ self.x, (Q - self.at) @ self.y]

    def around(self, Q):
        """Which places on the plane the outline goes round."""
        return winding(self.p, self.flat(np.atleast_2d(Q))) != 0

    def bend(self) -> float:
        """How far out of flat the cap goes in the clips, as a share of its size."""
        if self.moves.R is None:
            return 0.0
        X = sum(self.W[:, b][None, :, None] * self.moves.each(b, self.Q) for b in np.where(self.W.max(0) > 0)[0])
        T = X[:, self.F]
        n = np.cross(T[:, :, 1] - T[:, :, 0], T[:, :, 2] - T[:, :, 0]).sum(1)
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-18)
        return float(np.abs(((X - X.mean(1, keepdims=True)) * n[:, None]).sum(2)).max() / np.linalg.norm(np.ptp(self.p, axis=0)))

    def hang(self, Q):
        """The weights of the cap at places on it: what is given them stays on it in every pose."""
        T = self.p[self.F]
        d = np.linalg.det(np.stack([T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]], 1))
        good = np.abs(d) > 1e-14
        T, F, d = T[good], self.F[good], d[good]
        at, share = [], []
        for q in self.flat(Q):
            a, b, c = T[:, 0] - q, T[:, 1] - q, T[:, 2] - q
            k = lambda u, v: (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) / d
            w = np.c_[k(b, c), k(c, a), k(a, b)]
            i = int(np.argmax(w.min(1)))
            w = np.clip(w[i], 0, None)
            at.append(F[i]), share.append(w / w.sum())
        return self.moves.hang(Q, self.Q[at], self.W[at], np.array(share))


# ---- the picture on a cap ---------------------------------------------------------------------------------------------
def paint(cap: Cap, sections: list, texel: float, seed: int):
    """The cross-section as texels: (picture (h, w, 3), where each corner of the outline is on it in texels, shares of the cap by material).
    sections: [(part, [its outlines, flat])]."""
    lo, hi = cap.p.min(0), cap.p.max(0)
    size = float((hi - lo).max())
    texel = np.clip(texel, size / (BIG - 2 * EDGE), size / SMALL)
    w, h = (np.ceil((hi - lo) / texel).astype(int) + 2 * EDGE).tolist()
    q = np.stack(np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5), -1).reshape(-1, 2)
    q = lo + (q - EDGE) * texel
    who = np.full(len(q), -1)
    sections = sorted(sections, key=lambda s: (ORDER.get(s[0]["material"], 0), -sum(abs(area(p)) for p in s[1])))
    for i, (_, outlines) in enumerate(sections):
        who[sum(winding(p, q) for p in outlines) != 0] = i
    in_, d = winding(cap.p, q) != 0, edge_distance(cap.p, q)
    mats = np.array([s[0]["material"] for s in sections] + ["gap"])[who]
    share = {str(x): float((mats[in_] == x).mean()) for x in sorted(set(mats[in_]))}
    flesh = "flesh" in share
    if share.get("flesh", 0) > share.get("tendon", 0):      # the parts leave room between them; meat does not, so the nearest muscle
        # fills it. In a shank of bone and cord the room stays dark
        room = who < 0
        reach = [np.min([edge_distance(p, q[room]) for p in o], 0) if s["material"] == "flesh" and (who == i).any() else np.full(int(room.sum()), np.inf)
                 for i, (s, o) in enumerate(sections)]
        who[room] = np.argmin(reach, 0)
    r = np.random.default_rng(seed)
    grain = np.round(r.uniform(-1.4, 1.4, len(q)))[:, None]
    c = np.ones((len(q), 3)) * ((104, 26, 30) if flesh else (52, 50, 50))
    reds = np.array([(158, 40, 36), (178, 60, 50), (140, 32, 34)], float)
    at = who.reshape(h, w)
    edge = np.zeros((h, w), bool)                       # texels of a part that meet something else to the left or above
    edge[:, 1:] |= at[:, 1:] != at[:, :-1]
    edge[1:] |= at[1:] != at[:-1]
    edge = edge.ravel()
    for i, (part, outlines) in enumerate(sections):
        k, mat = who == i, part["material"]
        if not k.any():
            continue
        if mat == "bone":
            deep = np.min([edge_distance(p, q[k]) for p in outlines], 0)
            c[k] = (232, 220, 188)
            thick = max(1.2 * texel, 0.42 * deep.max())
            core = np.zeros((int(k.sum()), 3)) + (150, 62, 52)
            core[r.random(len(core)) < 0.3] = (196, 128, 104)
            c[k] = np.where((deep > thick)[:, None], core, c[k])
        elif mat == "flesh":
            c[k] = reds[i % 3]
            c[k & edge] = (206, 122, 104)               # the pale sheet between two muscles
        elif mat == "tendon":
            c[k] = (222, 206, 176)
            c[k & edge] = (178, 146, 120)
        else:
            c[k] = {"horn": (74, 62, 56), "metal": (164, 170, 178), "wood": (150, 104, 62)}.get(mat, (150, 120, 110))
    c = c * (1 + 0.04 * grain)
    if flesh:
        hide = max(texel, 0.05 * np.sqrt(abs(area(cap.p)) / np.pi))
        c[d < 2 * hide] = (226, 186, 146)               # fat under the hide
        c[(d < hide) | ~in_] = (120, 74, 62)            # the hide's own edge
    pic = np.clip(np.round(c / 8) * 8, 0, 255).astype(np.uint8).reshape(h, w, 3)
    return pic, (cap.p - lo) / texel + EDGE, share, lambda p: (p - lo) / texel + EDGE


def together(first, tiles):
    """The parts' own picture with the caps' put under it, sides a power of two: (picture, [each tile's corner (x, y)])."""
    H0, W0 = first.shape[:2]
    W = W0
    while W < 2 * BIG:
        W *= 2
    order = sorted(range(len(tiles)), key=lambda i: -tiles[i].shape[0])
    at, x, y, row = [None] * len(tiles), 0, H0, 0
    for i in order:
        h, w = tiles[i].shape[:2]
        if x + w > W:
            x, y, row = 0, y + row, 0
        at[i] = x, y
        x, row = x + w, max(row, h)
    H = H0
    while H < y + row:
        H *= 2
    out = np.zeros((H, W, 4), np.uint8)
    out[..., 3] = 255
    out[:H0, :W0] = first
    for (x, y), t in zip(at, tiles):
        out[y:y + t.shape[0], x:x + t.shape[1], :3] = t
    return out, at


# ---- the places -------------------------------------------------------------------------------------------------------
def places_of(m: Model) -> list[dict]:
    """The bones that may be cut, leg by leg, the one furthest out first: {name, limb, bone, a, b}."""
    out = []
    heads = {b["name"]: (np.array(b["head"], float), np.array(b["tail"], float)) for b in m.bones}
    for leg, chain in sorted((m.rig.get("legs") or {}).items()):
        for word, what in reversed(PLACES.get(leg.split("_")[0], ())):
            for b in chain:
                if f"_{word}_" in b and b in heads:
                    out.append({"name": f"{leg}_{what}", "limb": leg, "bone": b, "a": heads[b][0], "b": heads[b][1]})
    for chain in ("neck", "tail"):          # at the root
        b = next(iter((m.rig.get("chains") or {}).get(chain, ())), None)
        if b in heads:
            out.append({"name": chain, "limb": chain, "bone": b, "a": heads[b][0], "b": heads[b][1]})
    return out


def planes(S: Surface, a, b):
    """The planes to try across the bone a-b, its middle first: (at, n, outline of the skin round the bone, share of the
    bone), or a word on why one will not do."""
    n = (a - b) / np.linalg.norm(a - b)
    x, y = axes(n)
    for t in ALONG:
        for nudge in (0, 0.01, -0.01, 0.02, -0.02):
            at = a + (b - a) * (t + nudge)
            flat = lambda Q: np.c_[(Q - at) @ x, (Q - at) @ y]
            rings = [(r, flat(S.points(r[0], at, n)[0])) for r in S.loops(at, n)[0]]
            mine = [r for r, p in rings if winding(p, np.zeros((1, 2)))[0]]
            if not mine:            # a rig's bone may run a little outside the skin: the outline it runs beside, half its width off at most
                off = [(edge_distance(p, np.zeros((1, 2)))[0], np.sqrt(abs(area(p)) / np.pi), i) for i, (_, p) in enumerate(rings)]
                mine = [rings[i][0] for d, wide, i in sorted(off)[:1] if d < wide]
            if len(mine) != 1:
                yield "the skin goes round the bone more than once" if mine else "no closed outline of the skin goes round the bone or beside it"
                continue
            Q, u, _, _ = S.points(mine[0][0], at, n)
            if min(u.min(), 1 - u.max()) < CLEAR:
                yield "corners of the skin lie on every plane tried"
            elif crosses_itself(flat(Q)):
                yield "the skin's outline crosses itself"
            else:
                yield at, n, mine[0], float(t + nudge)
                break


def make(m: Model, only: list[str] | None = None) -> dict | None:
    """The cut faces of a model with inside parts, or None when it has no limb to look at:
    {meshes: [{name, kind, piece, region, material, parts, V, N, UV, W, TANGENT for the skin's}], picture, places: [{name, bone, along,
    loose: [pieces that come off], stays, caps: {body, limb}, shows: {material: share of the cap}}], left_out: [{name, why}]}.
    only: these places alone (for a picture)."""
    todo = [p for p in places_of(m) if only is None or p["name"] in only]
    if not todo or not m.inside:
        return None
    from muscle_geom import winding as inside_of
    S = Surface(m.P, m.F, m.W, {"UV": m.A["TEXCOORD_0"], "N": m.A["NORMAL"], "TANGENT": m.A["TANGENT"]})
    Q = m.P[m.F]
    A = m.A["TEXCOORD_0"][m.F]
    e, f = A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]
    on_picture = np.abs(e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]) * np.prod(m.tex["baseColor"].shape[:2])
    texel = 0.5 * float(np.median(np.sqrt(np.linalg.norm(np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]), axis=1) / np.maximum(on_picture, 1e-9))))
    parts = [(p, Surface(p["V"], p["F"], p["W"], {"UV": p["UV"], "tile": np.full((len(p["V"]), 1), -1.0)})) for p in m.inside["parts"]]
    moves = Moves(m)
    names, places, left, tiles, caps = ["body"], [], [], [], []
    for place in todo:
        why, bent, best, looked = "its bone has no length", [], None, 0
        for got in planes(S, place["a"], place["b"]) if np.linalg.norm(place["a"] - place["b"]) > 1e-9 else ():
            if isinstance(got, str):
                why = got if not looked else why
                continue
            looked += 1
            if looked > LOOKS:
                break
            at, n, ring, along = got
            Qr, u, a, b = S.points(ring[0], at, n)
            ends = np.stack([S.X[a], S.X[b]], 1), np.stack([S.W[a], S.W[b]], 1)
            cap = Cap(Qr, moves.hang(Qr, *ends, np.c_[1 - u, u]), at, n, moves)
            sections = []
            for p, s in parts:
                rings = [r for r in s.loops(at, n)[0] if cap.around(s.points(r[0], at, n)[0]).mean() > 0.5]
                if rings:
                    sections.append((p, s, rings, [cap.flat(s.points(r[0], at, n)[0]) for r in rings]))
            painted = paint(cap, [(p, o) for p, _, _, o in sections], texel, len(tiles))
            piece, was = len(names), dict(vars(S))
            no = looks(painted[2])
            if not no and not S.split([ring], at, n, piece, lambda _: cap.W):
                no = "the skin past the cut joins up with the body again"
            elif not no:
                limb = np.concatenate([S.X[S.T[S.past]], cap.Q[cap.F]])
                others = [b["head"] for b in m.bones if b["name"] not in past(m, place["bone"])]
                if (inside_of(np.array(others, float), limb) > 0.5).any():
                    no = "the cut would take more than this limb"
            done = dict(vars(S))
            vars(S).update(was)
            if no:
                why = no
                continue
            bent.append((cap.bend(), len(bent), (cap, along, sections, painted, limb, done)))
            if bent[-1][0] <= FLAT and thin(painted[2]) == 0:
                break
        if bent:        # flat, near the middle, and with its bone in sight: a face without bone weighs as one bent by FLAT
            best = min(bent, key=lambda x: (x[0] > BENT, x[0] + 0.05 * abs(x[2][1] - 0.5) + FLAT * thin(x[2][3][2]), x[1]))
            why = "the skin there bends too much in the clips for a flat cut face"
        if not best or best[0] > BENT:
            left.append({"name": place["name"], "why": why})
            continue
        cap, along, sections, (pic, uv, share, onto), limb, done = best[2]
        at, n, piece = cap.at, cap.n, len(names)
        vars(S).update(done)
        names.append(place["name"])
        cut = set()
        for p, s, rings, outlines in sections:
            old = len(s.X)
            if not s.split(rings, at, n, piece, cap.hang):
                continue
            cut.add(id(s))
            for r, o in zip(rings, outlines):
                k = len(r[0])
                s.close(old + np.arange(k), fill(o), piece, {"UV": onto(o), "tile": np.full((k, 1), float(len(tiles)))})
                old += k
        for p, s in parts:                      # what the plane does not touch goes whole with the side it is in
            rest = s.piece == 0
            if id(s) not in cut and rest.any() and np.median(inside_of(s.X[np.unique(s.T[rest])], limb)) > 0.5:
                s.piece[rest] = piece
        loose_skin(m, S, place, at, n, piece)
        places.append({**{k: place[k] for k in ("name", "limb", "bone")}, "along": round(along, 3), "bends": round(best[0], 3),
                       "shows": {k: round(v, 3) for k, v in share.items()}, "at": at.tolist(), "normal": n.tolist(), "piece": piece})
        caps.append((cap, uv)), tiles.append(pic)
    return _out(m, S, parts, names, places, left, tiles, caps)


def past(m: Model, bone: str) -> set:
    """The bone and every bone that hangs on it."""
    out, more = set(), {bone}
    while more:
        out |= more
        more = {b["name"] for b in m.bones if b["parent"] in more}
    return out


def places(m: Model) -> dict:
    """`make`, or a refusal in words when no limb can be cut."""
    got = make(m)
    if not got or not got["places"]:
        why = "; ".join(f"{x['name']}: {x['why']}" for x in got["left_out"]) if got else "it has no legs from rig_auto"
        raise Refused(f"no limb of this model can be cut ({why})")
    return got


def apart(m: Model, got: dict, by: float = 0.07) -> dict:
    """The same with every piece drawn off along its cuts, `by` a share of the animal's length each, for looking at only."""
    size = by * float(np.ptp(m.P, axis=0).max())
    move = {}
    for p in got["places"]:
        for x in p["loose"]:
            move[x] = move.get(x, 0) - np.array(p["normal"]) * size
    return {**got, "meshes": [{**x, "V": x["V"] + move.get(x["piece"], 0)} for x in got["meshes"]]}


def loose_skin(m: Model, S: Surface, place: dict, at, n, piece: int) -> None:
    """A bit of skin joined to nothing (a hoof made as a piece of its own) goes with the limb when most of its weight is on
    the bones past the cut."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    rest = np.where(S.piece == 0)[0]
    T = S.T[rest]
    k = len(S.X)
    lab = connected_components(coo_matrix((np.ones(2 * len(T)), (np.r_[T[:, 0], T[:, 1]], np.r_[T[:, 1], T[:, 2]])), shape=(k, k)), directed=False)[1][T[:, 0]]
    ids, size = np.unique(lab, return_counts=True)
    names = m.bone_names()
    own, far = names.index(place["bone"]), [names.index(b) for b in past(m, place["bone"]) - {place["bone"]}]
    for i in ids[ids != ids[size.argmax()]]:
        v = np.unique(T[lab == i])
        w = S.W[v][:, far].sum(1).mean() + (S.W[v, own].mean() if S.side(at, n)[v].mean() < 0 else 0)
        if w > 0.5:
            S.piece[rest[lab == i]] = piece


def looks(share: dict) -> str | None:
    """Why this cross-section would not read as a cut limb, or None."""
    if share.get("bone", 0) > SLAB:
        return "bone would fill the cut face"
    if not set(share) - {"flesh", "gap"}:
        return "nothing but flesh would show on the cut face"
    return None


def thin(share: dict) -> float:
    """How far a cross-section falls short of showing the limb's bone: 0 it shows, 1 there is none."""
    return max(0.0, 1 - max(share.get(k, 0) for k in ("bone", "metal", "wood")) / THIN)


def unit(v):
    """Directions mixed along an edge made one long again; those that are stay as they were."""
    long = np.linalg.norm(v[:, :3], axis=1, keepdims=True)
    return np.where(np.abs(long - 1) > 1e-6, np.c_[v[:, :3] / np.maximum(long, 1e-12), v[:, 3:]], v)


def _out(m: Model, S: Surface, parts: list, names: list, places: list, left: list, tiles: list, caps: list) -> dict | None:
    if not places:
        return {"meshes": [], "picture": m.inside["picture"], "places": [], "left_out": left}
    # what a piece is called: the limb from its cut to the next one or to its end
    label = ["body"]
    for i, p in enumerate(places):
        first = not any(q["limb"] == p["limb"] and q["piece"] < p["piece"] for q in places)
        label.append(f"{p['limb']}_{'end' if first else 'middle'}")
    first = m.inside["picture"]
    pic, at = together(first, tiles)
    H, W = pic.shape[:2]
    size, own = np.array([W, H], float), np.array(first.shape[1::-1], float)
    out = []
    for i, name in enumerate(label):
        k = S.piece == i
        T = S.T[k]
        out.append({"name": f"skin_{name}", "kind": SKIN, "piece": name, "region": f"skin_{name}", "material": "skin", "parts": [],
                    "V": S.X[T].reshape(-1, 3), "W": four(S.W[T.ravel()]),
                    **{c: (np.asarray if c == "UV" else unit)(v[k].reshape(-1, v.shape[2])) for c, v in S.C.items()}})
    for p, (cap, uv), (x, y) in zip(places, caps, at):
        t = (uv + (x, y)) / size
        for side, F, n in (("body", cap.F[:, ::-1], -cap.n), ("limb", cap.F, cap.n)):
            c = F.ravel()
            piece = label[p["piece"]] if side == "limb" else label[next((q["piece"] for q in places if q["limb"] == p["limb"] and q["piece"] > p["piece"]), 0)]
            out.append({"name": f"cap_{p['name']}_{side}", "kind": CAP, "piece": piece, "region": f"cap_{p['name']}_{side}", "material": "wound", "parts": [],
                        "V": cap.Q[c], "N": np.tile(n, (len(c), 1)), "UV": t[c], "W": cap.W[c]})
    split = []
    corner = np.array(at + [(0, 0)], float)
    for p, s in parts:
        uv, tile = s.C["UV"], s.C["tile"][..., 0].astype(int)
        uv = np.where(tile[..., None] < 0, uv * own, uv + corner[tile]) / size
        for i in np.unique(s.piece):
            k = s.piece == i
            c = s.T[k].ravel()
            split.append({**p, "region": p["region"] if i == 0 else label[i], "piece": label[i], "V": s.X[c], "W": four(s.W[c]),
                          "UV": uv[k].reshape(-1, 2), "F": np.arange(len(c)).reshape(-1, 3)})
    ins = [{**x, "kind": INSIDE, "piece": x["region"] if x["region"] in label else "body"} for x in IN.meshes({"parts": split})]
    for p in places:
        i = p.pop("piece")
        p["loose"] = [label[q] for q in range(i, 0, -1) if places[q - 1]["limb"] == p["limb"]]
        p["caps"] = {side: f"cap_{p['name']}_{side}" for side in ("body", "limb")}
    return {"meshes": ins + out, "picture": pic, "places": places, "left_out": left}
