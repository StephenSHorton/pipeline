"""Stiff parts that turn on joints (docs/decisions.md D70): the `stiff` command, for what does not bend (a robot, a golem, a
machine). The model is cut in two at each joint, both ends are closed, and every part hangs on one bone at full weight.

  - Where it is cut: square to the limb at the joint's bone, or a little along it where the limb is thinnest. The bone's head is moved to
    the middle of the cut, so the part turns about its own middle.
  - The ends: the skin stops short of the joint on both sides, and each end runs from there towards the joint as a cone. So a
    joint turns `swing` degrees any way before stone meets stone. A ball round the joint, on the part that turns, fills the
    space between: a ball looks the same however far it is turned, so no hollow and no see-through gap opens.
    Where the skin on one side of the joint belongs to something wider (a shoulder in a chest, a head on a neck), that side stays nearly flat
    and the other end gives all the room.
  - The paint of the ends is the part's own: each texel takes all four maps' values from the skin as far up the limb as it lies in from the edge,
    darker towards the joint. It gets texels of its own in free places of the texture.

The cut is wounds.py's (D64), its Surface and fill. The weights skin_auto gave are replaced. No model, CPU only."""
from __future__ import annotations

import copy

import numpy as np

import paint as PT
import tangents as TG
import wounds as WO
from model import Model, Refused

SWING = 5.0            # degrees a joint turns either way before its two ends touch, unless said: more opens the seam, and a wide limb loses its shape first
MOST_SWING = 120.0
BALL = 0.92            # of the narrowest half width at the joint
SEEK = 0.12            # of the bone: how far along it the thinnest place is looked for
STEPS = 13             # places looked at there
WIDER = 1.35           # an end's outline this much larger than the joint's, or reaching this much further, belongs to something wider
SMALLER = 0.45         # and this much smaller has run off the limb
LEANS, TRIES = (20.0, 40.0, 60.0), 12     # degrees a cut may lean from square to the bone when a square one is wrong, and how many are tried
OTHERS = 0.25          # of a part's skin: the most that may lie nearer to bones that do not hang from the joint's
LONG = 0.33            # of a bone: the most one end takes of it
THIN = 1e-4            # of the model's height: a cut that leaves triangles thinner than this is moved by a hair
SLIM = 2e-3            # of the outline's reach: the least width of a cone's triangle. One of 0.006 mm had no tangent, and the saved model failed its check
LEAST = 0.004          # of the model's height: the least each end stands back from the joint
CORE = 0.45            # an end's cone goes this near the joint (a share of the way in), inside the ball, and is flat there
SEGMENTS, RINGS = 8, (-90.0, -48.0, 0.0, 48.0, 90.0)     # the ball
DENSITY = (1.0, 0.8, 0.65, 0.5, 0.4, 0.3, 0.22)          # of the skin's own texels a metre, the first at which all ends find room
HIDDEN = 0.5           # and the balls at this share of that: they hardly show
DEEP = {"occlusion": 0.4, "baseColor": 0.72}             # how dark the paint gets at the joint, of what it is on the skin


def tree(m: Model) -> tuple[list, dict]:
    names = m.bone_names()
    return names, {b["name"]: b["parent"] for b in m.bones}


def usual(m: Model) -> list[str]:
    """The bones a skeleton turns at: all but its top one, and but the first below a top one that only holds it."""
    names, par = tree(m)
    kids = {n: [k for k in names if par[k] == n] for n in names}
    out = []
    for n in names:
        p = par[n]
        if p is None or (par[p] is None and len(kids[p]) == 1):
            continue
        out.append(n)
    return out


def under(m: Model, bone: str) -> set:
    return WO.past(m, bone)


def bone_parts(m: Model, joints: list[str]) -> dict[str, str]:
    """bone -> the bone its part hangs on: itself for a joint's, else that of the bone above; the body's is its first bone that is not a
    bare holder of the rest."""
    names, par = tree(m)
    kids = {n: [k for k in names if par[k] == n] for n in names}
    top = next(n for n in names if par[n] is None)
    body = kids[top][0] if len(kids[top]) == 1 and kids[top][0] not in joints else top
    out = {}

    def go(n):
        out[n] = n if n in joints else (body if par[n] is None else out[par[n]])
        for k in kids[n]:
            go(k)

    go(top)
    return out


def direction(m: Model, b: dict, given) -> np.ndarray:
    """The way the limb runs at the joint, away from the body: between the two bones' where they are nearly in line, else the bone's own."""
    if given is not None:
        n = np.asarray(given, float)
        n = n / np.linalg.norm(n)
        d = np.asarray(b["tail"], float) - b["head"]
        return n if n @ d >= 0 else -n
    d = np.asarray(b["tail"], float) - b["head"]
    d = d / max(np.linalg.norm(d), 1e-12)
    p = next(x for x in m.bones if x["name"] == b["parent"])
    u = np.asarray(b["head"], float) - p["head"]
    if np.linalg.norm(u) > 1e-9:
        u = u / np.linalg.norm(u)
        if u @ d > np.cos(np.radians(50)):
            d = u + d
            d /= np.linalg.norm(d)
    return d


class Ring:
    """The outline of the skin on a plane at a joint: its corners in order (k, 3) and flat (k, 2) about the place `at`."""

    def __init__(self, S: WO.Surface, at, n):
        """n points back to the body (wounds.py's way: the limb is under the plane)."""
        self.at, self.n, self.why = at, n, None
        x, y = WO.axes(n)
        flat = lambda Q: np.c_[(Q - at) @ x, (Q - at) @ y]
        s = S.side(at, n)
        tol = 1e-5
        if (np.abs(s[np.unique(S.T)]) < tol).any():
            self.why = "a corner lies on the plane"
            return
        rings = [(r, flat(S.points(r[0], at, n)[0])) for r in S.loops(at, n)[0]]
        mine = [(abs(WO.area(p)), i) for i, (r, p) in enumerate(rings) if WO.winding(p, np.zeros((1, 2)))[0]]
        if not mine:
            self.why = "no closed outline of the skin goes round the joint"
            return
        i = max(mine)[1]
        if (S.piece[rings[i][0][1]] != 0).any():          # the joints further out are cut already
            self.why = "the cut would run into another joint's"
            return
        self.ring, self.p = rings[i]
        self.Q = S.points(self.ring[0], at, n)[0]
        # how thin the triangles are that the cut leaves: the least height of a corner over the plane, and the shortest side of the outline
        self.thin = float(min(np.abs(s[S.T[self.ring[1]]]).min(), np.linalg.norm(self.Q - np.roll(self.Q, -1, 0), axis=1).min()))
        self.area = max(mine)[0]
        # another closed shell of the model that runs through the same place (a strap, a stone let into the arm) is cut with it
        self.more = [r for j, (r, p) in enumerate(rings) if j != i and (WO.winding(self.p, p) != 0).mean() > 0.5]
        self.shells = [S.points(r[0], at, n)[0] for r in self.more]
        self.reach = float(np.linalg.norm(self.p, axis=1).max())
        self.room = float(WO.edge_distance(self.p, np.zeros((1, 2)))[0])

    def middle(self) -> np.ndarray:
        p, q = self.p, np.roll(self.p, -1, 0)
        c = p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]
        m = ((p + q) * c[:, None]).sum(0) / (3 * c.sum())
        x, y = WO.axes(self.n)
        return self.at + m[0] * x + m[1] * y


def star(p: np.ndarray) -> bool:
    """Whether every corner of the outline p (k, 2) is seen from the joint, and no side points so nearly at it that the cone's triangles there would
    have no width."""
    a, b = p, np.roll(p, -1, 0)
    c = (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) * np.sign(WO.area(p))
    long = np.maximum(np.linalg.norm(a, axis=1), np.linalg.norm(b, axis=1))
    return bool((c / np.maximum(long, 1e-12) > SLIM * long.max()).all())


def near(S, at, n, size) -> Ring:
    """The outline at a place, moved by a hair when a corner of the skin lies on the plane or so near it that the cut would leave slivers."""
    first = None
    for k in (0, 1, -1, 2, -2, 3, -3):
        r = Ring(S, at + n * k * 3e-4 * size, n)
        if r.why == "a corner lies on the plane":
            first = first or r
            continue
        if r.why or not size:
            return r
        if first is None or first.why or r.thin > first.thin:
            first = r
        if r.thin > THIN * size:
            break
    return first


def find(S, m: Model, b: dict, given: dict, tall: float):
    """Where to cut for one joint, the best first, one at a time: {at, n, up, down (Ring of each end), ...}, or why there is none (a string)."""
    head = np.asarray(given.get("at") if given.get("at") is not None else b["head"], float)
    long = float(np.linalg.norm(np.asarray(b["tail"], float) - b["head"]))
    if long < 1e-6 and given.get("normal") is None:
        yield "the bone has no length, so it does not say which way the limb runs"
        return
    d = direction(m, b, given.get("normal"))

    def look(places):
        """The places where both ends are the limb's own, in order; after them, those where they can be made at all."""
        wide = []
        for _, at, n in places:
            got = _at(S, m, b, given, tall, near(S, at, n, tall), long)
            if isinstance(got, str) or not got["wide"]:
                yield got
            else:
                wide.append(got)
        yield from wide

    # square to the bone, where the limb is thinnest
    places = []
    for t in ([0.0] if given.get("at") is not None else np.linspace(-SEEK, SEEK, STEPS)):
        r = near(S, head + d * t * long, -d, tall)
        if r.why:
            yield r.why
        else:
            places.append((np.sqrt(r.area) * (1 + abs(t)), r.middle(), -d))
    yield from look(sorted(places, key=lambda x: x[0]))
    if given.get("normal") is not None:
        return
    # the bone does not run as the limb leaves the body (an arm that hangs from a shoulder): the smallest cuts through its head that lean from it
    places = []
    x, y = WO.axes(d)
    for lean in LEANS:
        for f in np.arange(8) * np.pi / 4:
            n = -(np.cos(np.radians(lean)) * d + np.sin(np.radians(lean)) * (np.cos(f) * x + np.sin(f) * y))
            r = near(S, head, n, tall)
            if not r.why:
                places.append((np.sqrt(r.area) * (1 + lean / 180), r.middle(), n))
    yield from look(sorted(places, key=lambda x: x[0])[:TRIES])


def _others(m: Model, bone: str, tri: np.ndarray) -> tuple[float, list[str]]:
    """How much of the skin `tri` (n, 3, 3) that a cut gives to `bone` lies nearer to bones that do not hang from it, and which."""
    names, par = tree(m)
    kids = [par[n] for n in names]
    own = under(m, bone)
    look = [b for b in m.bones if b["parent"] is not None or kids.count(b["name"]) != 1]       # not a bare holder of the rest
    C, area = tri.mean(1), np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    far = []
    for b in look:
        a, d = np.asarray(b["head"], float), np.asarray(b["tail"], float) - b["head"]
        t = np.clip((C - a) @ d / max(d @ d, 1e-18), 0, 1)
        far.append(np.linalg.norm(C - a - t[:, None] * d, axis=1))
    near_ = np.argmin(far, 0)
    part = {b["name"]: float(area[near_ == i].sum() / area.sum()) for i, b in enumerate(look) if b["name"] not in own}
    return sum(part.values()), sorted((n for n, v in part.items() if v > 0.02), key=lambda n: -part[n])


def _at(S, m: Model, b: dict, given: dict, tall: float, mid: Ring, long: float) -> dict | str:
    """The joint with its middle at the outline `mid`, or why there is none there."""
    if mid.why:
        return mid.why
    at, n = mid.at, mid.n
    swing = np.radians(given["swing"])
    least = LEAST * tall
    par = next(x for x in m.bones if x["name"] == b["parent"])
    above = float(np.linalg.norm(np.asarray(b["head"], float) - par["head"])) or long

    def end(way, angle, most):
        """The outline of the end on one side: way +1 the body's, -1 the limb's."""
        deep = float(np.clip(mid.reach * np.tan(min(angle, np.radians(75))), least, max(most, least)))
        for k in (1.0, 0.75, 0.55, 0.4, 0.25, 0.0):
            off = max(deep * k, least)
            r = near(S, at + n * way * off, n, tall)
            if r.why or not SMALLER < r.area / mid.area < WIDER or r.reach > WIDER * mid.reach:
                continue
            r.off = float((r.at - at) @ n) * way
            if r.off > 0:
                return r
        return None

    def flat(way):
        """Nothing of the limb on that side: the skin there is a wider thing's. It is cut at the joint itself, whatever is round it."""
        r = near(S, at + n * way * least, n, tall)
        r.off = None if r.why else float((r.at - at) @ n) * way
        return r

    rest = lambda r: max(swing - np.arctan(r.off / mid.reach), swing / 2)       # what the other end has to give
    wide = 0
    up = end(1, swing / 2, LONG * above)
    if up is None:
        wide += 1
        up = flat(1)
        if up.why:
            return f"on the body's side of the joint {up.why}"
    down = end(-1, rest(up), LONG * long)
    if down is None:
        wide += 1
        down = flat(-1)
        if down.why:
            return f"past the joint {down.why}"
        up = end(1, rest(down), LONG * above) or up
    return {"bone": b["name"], "at": at, "n": n, "mid": mid, "up": up, "down": down, "ball": BALL * mid.room * given["ball"], "swing": given["swing"], "wide": wide}


# ---- the ends as triangles -------------------------------------------------------------------------------------------
def fill(p) -> np.ndarray:
    """wounds.py's fill, and where three corners of the outline lie in one line, the empty triangle between them is turned with its neighbour."""
    F = [list(map(int, t)) for t in WO.fill(p)]
    size = float(np.ptp(p, axis=0).max())

    def height(t):
        a, b, c = p[t[0]], p[t[1]], p[t[2]]
        long = max(np.linalg.norm(b - a), np.linalg.norm(c - b), np.linalg.norm(a - c))
        return ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / max(long, 1e-18)

    for _ in range(4 * len(F)):
        i = min(range(len(F)), key=lambda k: height(F[k]))
        low = height(F[i])
        if low > 1e-3 * size:
            break
        best = None
        for k in range(3):                 # its edge (a, b), and the triangle over it
            a, b, c = F[i][k], F[i][(k + 1) % 3], F[i][(k + 2) % 3]
            for j, t in enumerate(F):
                if j != i and a in t and b in t:
                    d = next(x for x in t if x not in (a, b))
                    new = [a, d, c], [d, b, c]
                    h = min(map(height, new))
                    if h > min(low, height(t)) + 1e-9 * size and (best is None or h > best[0]):
                        best = h, j, new
        if best is None:
            break
        F[i], F[best[1]] = best[2]
    return np.array(F, int)


class End:
    """The closed end of a part (or the ball): corners V (k, 3) with their place on a flat tile p (k, 2, metres), triangles F, and for
    any place on the tile how near the joint it is (s: 1 at the edge) and where on the skin its paint comes from."""

    def __init__(self, joint, side: str, bone: str, shell=None):
        """shell: the outline (k, 3) of another shell cut at the same place, closed flat."""
        self.joint, self.side, self.bone = joint, side, bone
        at, n = joint["at"] if shell is None else shell.mean(0), joint["n"]
        x, y = WO.axes(n)
        self.away = -n if side != "up" else n                # along the part, away from the joint
        if side == "ball":
            self._ball(at, x, y, n, joint["ball"], joint["down"])
            return
        r = joint["up"] if side == "up" else joint["down"]
        Q = r.Q if shell is None else shell
        k = len(Q)
        flat = lambda Q: np.c_[(Q - at) @ x, (Q - at) @ y]
        self.cone = shell is None and star(flat(Q))
        if self.cone:
            inner = at + CORE * (Q - at)
            self.V = np.concatenate([Q, inner])
            i = np.arange(k)
            j = (i + 1) % k
            F = np.concatenate([np.c_[i, j, j + k], np.c_[i, j + k, i + k], fill(flat(inner)) + k])
        else:                      # an outline that folds back on itself: closed flat, with no cone
            self.V, F = Q, fill(flat(Q))
        self.p = flat(self.V)
        self.edge, self.Q = self.p[:k], Q
        # the end looks towards the joint
        want = -self.away
        c = np.cross(self.V[F[:, 1]] - self.V[F[:, 0]], self.V[F[:, 2]] - self.V[F[:, 0]])
        self.F = F if (c @ want).sum() > 0 else F[:, ::-1]
        if side == "up":           # seen from the other side: the tile's left is right, so its paint does not come out mirrored
            self.p, self.edge = self.p * [-1, 1], self.edge * [-1, 1]

    def _ball(self, at, x, y, n, radius, ring):
        lat = np.radians(RINGS)
        V, p, F = [], [], []
        k = SEGMENTS
        for a in lat:
            for i in range(k + 1):
                f = 2 * np.pi * i / k
                V.append(at + radius * (np.cos(a) * (np.cos(f) * x + np.sin(f) * y) + np.sin(a) * n))
                p.append((radius * f, -radius * a))
        for r in range(len(lat) - 1):
            for i in range(k):
                a, b, c, d = r * (k + 1) + i, r * (k + 1) + i + 1, (r + 1) * (k + 1) + i + 1, (r + 1) * (k + 1) + i
                if r > 0:
                    F.append((a, b, c))
                if r < len(lat) - 2:
                    F.append((a, c, d))
        self.V, self.p = np.array(V), np.array(p)
        F = np.array(F)
        # at a pole the corners are one place: the triangles that touch it keep their own texture point there
        c = np.cross(self.V[F[:, 1]] - self.V[F[:, 0]], self.V[F[:, 2]] - self.V[F[:, 0]])
        out = (c * (self.V[F].mean(1) - at)).sum(1)
        self.F = np.where((out > 0)[:, None], F, F[:, ::-1])
        self.radius, self.cone = radius, True
        self.edge = np.c_[(ring.Q - at) @ x, (ring.Q - at) @ y]
        self.Q = ring.Q

    def source(self, q) -> tuple[np.ndarray, np.ndarray]:
        """For places on the tile (m, 2): the places on the skin whose paint they take (m, 3), and s."""
        if self.side == "ball":
            f, a = q[:, 0] / self.radius, -q[:, 1] / self.radius
            way = np.c_[np.cos(f), np.sin(f)]
            up = np.abs(a) * self.radius
        else:
            r = np.linalg.norm(q, axis=1)
            way = q / np.maximum(r, 1e-12)[:, None]
        # where a line from the joint this way meets the outline
        A, B = self.edge, np.roll(self.edge, -1, 0)
        d = B - A
        cr = way[:, None, 0] * d[None, :, 1] - way[:, None, 1] * d[None, :, 0]
        cr = np.where(np.abs(cr) < 1e-15, 1e-15, cr)
        t = (A[None, :, 0] * d[None, :, 1] - A[None, :, 1] * d[None, :, 0]) / cr
        u = (A[None, :, 0] * way[:, None, 1] - A[None, :, 1] * way[:, None, 0]) / cr
        ok = (t > 0) & (u >= -1e-9) & (u <= 1 + 1e-9)
        t = np.where(ok, t, -1.0)
        i = t.argmax(1)
        far = t[np.arange(len(t)), i]
        near_ = np.argmin(((q[:, None] - A[None]) ** 2).sum(2), 1) if (far <= 0).any() else i
        w = np.clip(u[np.arange(len(t)), i], 0, 1)[:, None]
        Q, Qn = self.Q, np.roll(self.Q, -1, 0)
        on = np.where((far > 0)[:, None], Q[i] * (1 - w) + Qn[i] * w, Q[near_])
        far = np.where(far > 0, far, np.linalg.norm(self.edge, axis=1).max())
        if self.side == "ball":
            return on + self.away * up[:, None], np.zeros(len(q))
        s = np.clip(r / far, 0, 1)
        return on + self.away * ((1 - s) * far)[:, None], s


# ---- the command --------------------------------------------------------------------------------------------------------
def _three(v) -> bool:
    return isinstance(v, (list, tuple)) and len(v) == 3 and all(isinstance(x, (int, float)) and np.isfinite(x) for x in v)


def _asked(m: Model, a: dict) -> tuple[list[dict], bool]:
    names, par = tree(m)

    def number(v, what, lo, hi):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise Refused(f"{what} is a number from {lo:g} to {hi:g}")
        return float(v)

    swing = number(a.get("swing", SWING), "swing", 0, MOST_SWING)
    ball = number(a.get("ball", 1.0), "ball", 0.3, 1.2)
    given = a.get("joints")
    if given is None:
        return [{"bone": n, "swing": swing, "ball": ball} for n in usual(m)], False
    out = []
    for j in given:
        j = dict(j) if isinstance(j, dict) else {"bone": j}
        if set(j) - {"bone", "at", "normal", "swing", "ball"} or j.get("bone") not in names:
            raise Refused(f"a joint is a bone's name or {{bone, at, normal, swing, ball}}, not {j}", names)
        if par[j["bone"]] is None:
            raise Refused(f"{j['bone']} hangs from nothing: a joint is between a bone and its parent", [n for n in names if par[n]])
        if j.get("at") is not None and not _three(j["at"]):
            raise Refused("at is a place [x, y, z] in metres")
        if j.get("normal") is not None and not (_three(j["normal"]) and np.linalg.norm(j["normal"]) > 1e-9):
            raise Refused("normal is a direction [x, y, z]: the way the limb runs at the joint")
        out.append({**j, "swing": number(j.get("swing", swing), "swing", 0, MOST_SWING), "ball": number(j.get("ball", ball), "ball", 0.3, 1.2)})
    if len({j["bone"] for j in out}) != len(out):
        raise Refused("a bone is named twice in joints")
    return out, True


def make(m: Model, a: dict) -> tuple[dict, str]:
    if not m.bones:
        raise Refused("no skeleton to turn on: bone_add a bone for each part first, its head at the joint and its tail at the part's far end")
    if m.rig.get("stiff"):
        raise Refused("the parts are stiff already: undo to cut them otherwise")
    if m.inside:
        raise Refused("the model has inside parts, which bend: inside_remove first")
    asked, named = _asked(m, a)
    if not asked:
        raise Refused("no bone to turn on: a joint is between a bone and its parent, and this skeleton has only one part")
    tall = float(np.ptp(m.P[np.unique(m.F)], axis=0).max())
    names, par = tree(m)

    def deep(n):
        return 0 if par[n] is None else deep(par[n]) + 1

    asked.sort(key=lambda j: -deep(j["bone"]))               # the furthest out first: what is cut off stays the part it is
    n_was = len(m.F)
    S = WO.Surface(m.P, m.F, np.zeros((len(m.P), 1)), {"UV": m.A["TEXCOORD_0"], "N": m.A["NORMAL"], "TANGENT": m.A["TANGENT"]})
    ok = np.zeros(n_was, bool)
    T = m.topo()["T"]
    ok[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 2] != T[:, 0])] = True
    if len(S.T) != int(ok.sum()):          # the two weld alike but for a rounding: go by what is left
        ok = np.ones(n_was, bool)
        if len(S.T) != n_was:
            raise Refused("some triangles have no area: weld first")
    S.C["tri"] = np.repeat(np.where(ok)[0], 3).reshape(-1, 3, 1).astype(float)
    bones = {b["name"]: b for b in m.bones}
    joints, left, GONE = [], [], -1
    for j in asked:
        before, i, why = dict(vars(S)), len(joints) + 1, []
        zero = lambda Q: np.zeros((len(Q), 1))
        for got in find(S, m, bones[j["bone"]], j, tall):
            if not isinstance(got, str):
                # the limb's end first, then the body's; what lies between the two is taken out
                if not S.split([got["down"].ring, *got["down"].more], got["down"].at, got["n"], i, zero):
                    got = "the skin past the joint joins up with the body again"
                else:
                    share, whose = _others(m, j["bone"], S.X[S.T[S.past]])
                    up = near(S, got["up"].at, got["n"], 0.0)       # the same outline on the skin as it now is
                    first = len(S.X)                                # the spots of that outline are the next ones the cut adds
                    if share > OTHERS:
                        got = f"the cut would take {share:.0%} of its part from skin that lies nearer to {', '.join(whose[:3])}"
                    elif up.why or not S.split([up.ring, *up.more], up.at, got["n"], GONE, zero):
                        got = "the skin past the joint joins up with the body again"
                    else:
                        up.off, up.spots = got["up"].off, np.arange(first, first + len(up.ring))
                        got["up"] = up
                        torn = _torn(m, S, [*joints, got])
                        if torn is not None:
                            got = f"the cut would part {torn} from what it turns on"
                        elif _slim(got, tall):
                            got = "the outline there is so jagged that an end over it would have triangles of no area"
                        else:
                            break
            why.append(got)
            vars(S).clear(), vars(S).update(before)
        else:
            # what was wrong at the most places
            got = max(dict.fromkeys(why), key=why.count)
            if named:
                raise Refused(f"no joint can be made at {j['bone']}: {got}. Move the bone's head into the middle of the limb, or give the joint its "
                              "`at` (a place inside the limb) and `normal` (the way the limb runs there)")
            left.append({"bone": j["bone"], "why": got})
            continue
        joints.append(got)
    if not joints:
        raise Refused("no joint of this model can be cut (" + "; ".join(f"{x['bone']}: {x['why']}" for x in left) + ")")
    for r in (j[side] for j in joints for side in ("up", "down")):
        r.Q, r.shells = _tidy(S, r.Q, THIN * 5 * tall), [_tidy(S, q, THIN * 5 * tall) for q in r.shells]
    of = bone_parts(m, [j["bone"] for j in joints])
    body = of[next(n for n in names if par[n] is None)]
    _loose(S)
    part_of = np.array([body] + [j["bone"] for j in joints] + ["(gone)"])[S.piece]
    empty = [j["bone"] for j in joints if not (part_of == j["bone"]).any()]
    if empty:
        raise Refused(f"nothing is left of {', '.join(empty)} once the joints are cut: the joints are too near each other, or the swing is too large")
    ends, extra = [], []
    for j in joints:
        above = of[par[j["bone"]]]
        # the limb may be thinner a little way from the cut: the ball stays under the skin there too
        j["ball"] = min(j["ball"], BALL * _nearest(j["at"], S.X[S.T[S.piece != GONE]]))
        j["above"] = above
        ends += [End(j, "up", above), End(j, "down", j["bone"]), End(j, "ball", j["bone"])]
        extra += [End(j, side, bone, Q) for side, bone in (("up", above), ("down", j["bone"])) for Q in j[side].shells]
    res = _put_together(m, S, part_of, ends + extra)
    moved = {}
    for j in joints:
        b = bones[j["bone"]]
        old = np.asarray(b["head"], float)
        for p in m.bones:
            if p["name"] == b["parent"] and np.linalg.norm(np.asarray(p["tail"], float) - old) < 1e-6:
                p["tail"] = j["at"].tolist()
        b["head"] = j["at"].tolist()
        moved[j["bone"]] = float(np.linalg.norm(j["at"] - old))
    m.rig["stiff"] = {"body": body, "joints": [
        {"bone": j["bone"], "above": j["above"], "at": j["at"].tolist(), "along": (-j["n"]).tolist(), "ball": round(j["ball"], 6), "half_width": round(j["mid"].reach, 6),
         "up": round(j["up"].off, 6), "down": round(j["down"].off, 6)} for j in joints]}
    unused = [n for n in names if of[n] != n and n != body and par[n] is not None]
    out = {"parts": [{"bone": b, "triangles": int(res["count"][b])} for b in [body] + [j["bone"] for j in reversed(joints)]],
           "joints": [{"bone": j["bone"], "turns_on": j["above"], "at": [round(float(x), 4) for x in j["at"]], "moved": round(moved[j["bone"]], 4), "width": round(2 * j["mid"].reach, 4),
                       "ends": "cone" if ends[3 * i].cone and ends[3 * i + 1].cone else "flat"} for i, j in enumerate(joints)][::-1],
           "left_out": left, "bones_with_no_part": unused, "texels": res["texels"], "density": res["density"], "free_after": round(PT.free_share(m), 3)}
    if unused:
        out["note"] = f"{', '.join(unused)} move no part of their own: turning one takes the parts below it along and leaves its own stone behind"
    n = len(joints)
    return out, (f"made {n + 1} stiff parts on {n} joints" + (f"; left out {', '.join(x['bone'] for x in left)}" if left else "")
                 + f"; look at them with joint_sweep; {len(m.F):,} triangles ({len(m.F) - n_was:+,})")


def _slim(joint: dict, tall: float) -> bool:
    """Whether an end made at this joint would have a triangle too thin to give a tangent."""
    for side in ("up", "down"):
        r = copy.copy(joint[side])
        r.Q = r.Q[_apart(r.Q, THIN * 5 * tall)[0]]
        e = End({**joint, side: r}, side, joint["bone"])
        P = e.V[e.F]
        long = np.linalg.norm(P - np.roll(P, -1, 1), axis=2).max(1)
        if (np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1) < THIN / 4 * tall * long).any():
            return True
    return False


def _apart(Q: np.ndarray, near_: float) -> tuple[list[int], dict[int, int]]:
    """The corners of an outline (k, 3) left when those closer than `near_` to the one before are taken out, and the one each of those becomes."""
    keep, to = [0], {}
    for i in range(1, len(Q)):
        if np.linalg.norm(Q[i] - Q[keep[-1]]) < near_:
            to[i] = keep[-1]
        else:
            keep.append(i)
    while len(keep) > 3 and np.linalg.norm(Q[keep[-1]] - Q[0]) < near_:
        last = keep.pop()
        to = {a: 0 if b == last else b for a, b in to.items()} | {last: 0}
    return keep, to


def _torn(m: Model, S: WO.Surface, joints: list[dict]) -> str | None:
    """The first joint whose end on the body's side is not on the skin of the part it hangs from (a later cut ran past it, or took that skin away)."""
    _, par = tree(m)
    piece = {j["bone"]: i + 1 for i, j in enumerate(joints)}
    for j in joints:
        b = par[j["bone"]]
        while b is not None and b not in piece:
            b = par[b]
        round_ = S.piece[np.isin(S.T, j["up"].spots).sum(1) >= 2]
        if set(round_[round_ != -1]) != {piece.get(b, 0)}:
            return j["bone"]
    return None


def _nearest(p: np.ndarray, T: np.ndarray) -> float:
    """How far the place p is from the nearest of the triangles T (n, 3, 3)."""
    A, B, C = T[:, 0], T[:, 1], T[:, 2]
    N = np.cross(B - A, C - A)
    N = N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-20)
    h = ((p - A) * N).sum(1)
    q = p - h[:, None] * N
    over = np.ones(len(T), bool)
    far = np.full(len(T), np.inf)
    for a, b in ((A, B), (B, C), (C, A)):
        d = b - a
        over &= (np.cross(d, q - a) * N).sum(1) >= 0
        t = np.clip(((p - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-20), 0, 1)
        far = np.minimum(far, np.linalg.norm(p - a - t[:, None] * d, axis=1))
    return float(np.where(over, np.abs(h), far).min())


def _tidy(S: WO.Surface, Q: np.ndarray, near_: float) -> np.ndarray:
    """An outline (k, 3) without the corners that lie closer than `near_` to the one before, which would leave triangles of no area; the skin's own
    corners there become one with it, so the end still closes it."""
    of = {tuple(x): i for i, x in enumerate(np.round(S.X, 9).tolist())}
    ids = [of[tuple(x)] for x in np.round(Q, 9).tolist()]
    keep, to = _apart(Q, near_)
    if to:
        T = S.T.copy()
        for a, b in to.items():
            T[S.T == ids[a]] = ids[b]
        ok = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 2] != T[:, 0])
        S.T, S.piece, S.C = T[ok], S.piece[ok], {k: v[ok] for k, v in S.C.items()}
    return Q[keep]


def _loose(S: WO.Surface) -> None:
    """A shell joined to nothing (a stone let into the skin) that no cut reached goes with the part it lies nearest to."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    k, T = len(S.X), S.T
    lab = connected_components(coo_matrix((np.ones(2 * len(T)), (np.r_[T[:, 0], T[:, 1]], np.r_[T[:, 1], T[:, 2]])), shape=(k, k)), directed=False)[1][T[:, 0]]
    whole = [i for i in np.unique(lab) if len(np.unique(S.piece[lab == i])) == 1 and S.piece[lab == i][0] == 0]
    cut = ~np.isin(lab, whole)
    if not cut.any():
        return
    C = S.X[T].mean(1)
    at = cKDTree(C[cut & (S.piece >= 0)])
    who = S.piece[cut & (S.piece >= 0)]
    for i in whole:
        near_ = who[at.query(C[lab == i])[1]]
        S.piece[lab == i] = np.bincount(near_).argmax()


def _put_together(m: Model, S: WO.Surface, part_of, ends: list[End]) -> dict:
    """The model again: the skin that is left, then the ends, each corner on its part's bone alone, with paint for the ends."""
    from scipy.spatial import cKDTree
    keep = part_of != "(gone)"
    T, tri = S.T[keep], np.rint(S.C["tri"][keep][:, 0, 0]).astype(int)
    names = m.bone_names()
    old_src = m.src[m.F[tri]].reshape(-1)
    others = {k: v[m.F[tri]].reshape(-1, v.shape[1]) for k, v in m.A.items() if k not in ("TEXCOORD_0", "NORMAL", "TANGENT")}
    sel = {k: (v["tris"][tri], v["where"]) for k, v in m.sel.items()}
    m.P = S.X[T].reshape(-1, 3)
    m.A = {"NORMAL": WO.unit(S.C["N"][keep].reshape(-1, 3)), "TEXCOORD_0": S.C["UV"][keep].reshape(-1, 2), "TANGENT": WO.unit(S.C["TANGENT"][keep].reshape(-1, 4)), **others}
    m.A["TANGENT"][:, 3] = np.where(m.A["TANGENT"][:, 3] < 0, -1.0, 1.0)
    m.F, m.src, m.W = np.arange(3 * len(T)).reshape(-1, 3), old_src, None
    m.sel = {k: {"tris": t, "where": w} for k, (t, w) in sel.items()}
    m.touched()
    whose = [np.repeat(part_of[keep], 3)]
    # texels for the ends, and what they show
    H, W = m.tex["baseColor"].shape[:2]
    odd = [k for k, v in m.tex.items() if v.shape[:2] != (H, W)]
    if odd:
        raise Refused(f"the {', '.join(odd)} map is not the base colour's size, so the new ends cannot have texels of their own in every map")
    X = PT.texels(m)
    skin_of = part_of[keep][X["tri"]]
    Q, U = m.P[m.F], m.A["TEXCOORD_0"][m.F] * [W, H]
    e, f = U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]
    flat = np.abs(e[:, 0] * f[:, 1] - e[:, 1] * f[:, 0]) / 2
    texel = float(np.sqrt(np.linalg.norm(np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]), axis=1).sum() / 2 / max(flat.sum(), 1e-9)))
    room = PT.touched_mask(m)
    placed = None
    for density in DENSITY:
        placed = _place(room, ends, texel / density)
        if placed:
            break
    if not placed:
        raise Refused(f"no room in the texture for the {len(ends)} new ends ({PT.free_share(m):.0%} of it is free): make fewer joints, or the model with a larger texture")
    maps = {k: v.copy() for k, v in m.tex.items()}
    bits = PT.color_bits(m)
    trees = {}
    P, UV, F, count = [], [], [], len(m.P)
    for end, (x0, y0, lo, size, mask) in zip(ends, placed):
        rr, cc = np.nonzero(mask)
        q = lo + (np.c_[cc, rr] + 0.5) * size
        src, s = end.source(q)
        if end.bone not in trees:
            k = np.where(skin_of == end.bone)[0]
            trees[end.bone] = cKDTree(X["point"][k]), X["ij"][k]
        t, ij = trees[end.bone]
        ij = ij[t.query(src)[1]]
        s = np.clip((s - CORE) / (1 - CORE), 0, 1)
        for name, px in maps.items():
            v = m.tex[name][ij[:, 0], ij[:, 1]].copy()
            if name == "normal":            # the relief was drawn for another surface
                v[:, :3] = (128, 128, 255)
            elif name in DEEP:
                dark = (DEEP[name] + (1 - DEEP[name]) * s)[:, None]
                v[:, :3] = PT.snap(v[:, :3] * dark, bits) if name == "baseColor" else np.round(v[:, :3] * dark)
            px[y0 + rr, x0 + cc] = v
        c = end.F.ravel()
        P.append(end.V[c]), UV.append(((end.p[c] - lo) / size + (x0, y0)) / (W, H))
        whose.append(np.full(len(c), end.bone))
    for name, px in maps.items():
        m.set_map(name, px)
    P, UV = np.concatenate(P), np.concatenate(UV)
    k = len(P)
    N = np.repeat(np.cross(P[1::3] - P[::3], P[2::3] - P[::3]), 3, 0)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-20)
    new = np.arange(count, count + k)
    m.P = np.concatenate([m.P, P])
    m.A = {key: np.concatenate([v, {"NORMAL": N, "TEXCOORD_0": UV}.get(key, np.zeros((k, v.shape[1])))]) for key, v in m.A.items()}
    m.src = np.r_[m.src, np.zeros(k, m.src.dtype)]
    m.F = np.arange(len(m.P)).reshape(-1, 3)
    m.A["TANGENT"][new] = TG.tangents(m.P, m.F, m.A["NORMAL"], m.A["TEXCOORD_0"], new)[new]
    whose = np.concatenate(whose)
    m.W = (whose[:, None] == np.array(names)[None]).astype(float)
    for s_ in m.sel.values():
        s_["tris"] = np.r_[s_["tris"], np.zeros(k // 3, bool)]
        s_["where"] = None
    of = whose[::3]
    for b in dict.fromkeys(of):
        m.sel[b] = {"tris": of == b, "where": None}
    m.sel["joint_ends"] = {"tris": np.arange(len(m.F)) >= count // 3, "where": None}
    for n_ in [n_ for n_, s_ in m.sel.items() if not s_["tris"].any()]:
        del m.sel[n_]
    m.touched()
    return {"count": {b: int((of == b).sum()) for b in dict.fromkeys(of)}, "density": density, "texels": int(sum(p[4].sum() for p in placed))}


def _place(taken, ends, size):
    """A free place on the texture for each end's tile, or None: [(x0, y0, the tile's corner in metres, metres a texel, its texels)]."""
    from scipy import ndimage
    occ, H, W = taken.copy(), *taken.shape
    tiles, fine = [], size
    for e in ends:
        size = fine / (HIDDEN if e.side == "ball" else 1)
        lo = e.p.min(0) - PT.PAD * size
        w, h = (np.ceil((e.p.max(0) - lo) / size).astype(int) + PT.PAD).tolist()
        foot = np.zeros(h * w, bool)
        for f in e.F:
            foot[PT._tri_footprint((e.p[f] - lo) / size, h, w)] = True
        tiles.append((lo, size, ndimage.binary_dilation(foot.reshape(h, w), np.ones((3, 3), bool), iterations=PT.PAD)))
    out = [None] * len(ends)
    for i in sorted(range(len(ends)), key=lambda i: -int(tiles[i][2].sum())):
        lo, size, mask = tiles[i]
        at = PT._fit(occ, mask)
        if at is None:
            return None
        occ[at[0]:at[0] + mask.shape[0], at[1]:at[1] + mask.shape[1]] |= mask
        out[i] = at[1], at[0], lo, size, mask
    return out
