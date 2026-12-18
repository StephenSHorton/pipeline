"""Open what the generator sealed, before the skin: the mouth (a lip line cut from the corners of the mouth round
the front of the muzzle, the inside closed with a palate and a tongue in the model's own darkest paint) and a tail
grown onto the hind legs (cut free below the rump, each side closed). See cut.py for how a cut is made.

The mouth line runs from the jaw's hinge to the front of the muzzle, at the height of the darkest paint there below
the nose (the painted lips), or where the body reader put it when nothing dark is painted. No model, CPU only.
"""
from __future__ import annotations

import numpy as np

import cut as CUT
import body as B
from body import Body
from mesh import Mesh

X = np.array([1.0, 0.0, 0.0])
CORNER = 0.45   # the corner of the mouth: this share of the way from the hinge to the nose


def _spot_lum(m: Mesh, file_uv, tex) -> np.ndarray:
    h, w = tex.shape[:2]
    uv = file_uv[m.src] if m.src is not None else file_uv
    px = tex[np.clip((uv[:, 1] * h).astype(int), 0, h - 1), np.clip((uv[:, 0] * w).astype(int), 0, w - 1), :3]
    lum = px.astype(float) @ [0.3, 0.59, 0.11] / 255
    out = np.zeros(len(m.V))
    cnt = np.zeros(len(m.V))
    np.add.at(out, m.corner_of, lum)
    np.add.at(cnt, m.corner_of, 1)
    return out / np.maximum(cnt, 1)


def _origin(m: Mesh, n0: int, c: CUT.Cut) -> np.ndarray:
    """For every spot now, the spot it was before (n0 spots), or -1 for a spot the cut made (on a sliced edge, a
    cap's middle)."""
    o = np.full(len(m.V), -1)
    o[:n0] = np.arange(n0)
    for s in c.a_spots:
        o[s] = o[c.origin[s]]
    return o


def _carry_parts(b: Body, o: np.ndarray) -> None:
    for k, mask in list(b.parts.items()):
        full = np.zeros(len(o), bool)
        has = o >= 0
        full[has] = mask[o[has]]
        b.parts[k] = full


def open_mouth(m: Mesh, b: Body, file_uv, file_nrm, tex) -> dict | None:
    """Cut the lip line and put an inside in. Returns what the skin must hold to (spots that go with the jaw alone,
    spots that keep none of it) and a report, or None when there is no muzzle to cut."""
    J = b.joints
    hinge, nose = J["jaw"].copy(), J["nose"].copy()
    span = nose[2] - hinge[2]
    if span <= 0.02 * b.length:
        return None
    V = m.V
    n0 = len(V)
    front = (V[:, 2] > nose[2] - 0.2 * span) & (V[:, 2] > b.front_z)
    lo = float(V[front, 1].min())
    lum = _spot_lum(m, file_uv, tex) if tex is not None else np.ones(len(V))
    cand = front & (V[:, 1] < nose[1] - 0.3 * (nose[1] - lo)) & (V[:, 1] > lo + 0.05 * (nose[1] - lo))
    how = "the body's guess"
    y_front = b.mouth_y
    if cand.any():
        i = np.where(cand)[0][np.argmin(lum[cand])]
        if lum[i] < 0.35:
            y_front, how = float(V[i, 1]), "the painted lips"
    # the hinge: a little in front of the skull's middle, a quarter of the way up from the mouth line to it
    head = J["head"]
    hinge = np.array([head[0], y_front + 0.25 * max(head[1] - y_front, 0.0), head[2] + 0.15 * (nose[2] - head[2])])
    hinge = B.pull_in(m, hinge, head)
    J["jaw"] = hinge
    span = nose[2] - hinge[2]
    front_pt = np.array([hinge[0], y_front, nose[2]])
    d = front_pt - hinge
    nrm = np.array([0.0, d[2], -d[1]])
    nrm /= np.linalg.norm(nrm)                         # up out of the jaw, into the head
    head_front = (V[:, 2] > hinge[2] - 0.02 * b.length) & (V[:, 2] > b.front_z)
    region = head_front[m.T].all(1)
    m.src = np.arange(len(m.P)) if m.src is None else m.src
    new = CUT.slice_plane(m, nrm, float(nrm @ hinge), region, file_uv, file_nrm)
    V = m.V
    above = V @ nrm - nrm @ hinge
    corner_z = hinge[2] + CORNER * span
    ctr = V[m.T].mean(1)
    in_front = (ctr[:, 2] > hinge[2] - 0.02 * b.length) & (ctr[:, 2] > b.front_z)
    jaw_low = lo - 0.3 * (nose[1] - lo)          # nothing much lower than the muzzle's underside is jaw
    side_a = in_front & ((ctr @ nrm - nrm @ hinge) < 0) & (ctr[:, 1] > jaw_low)
    where = np.zeros(len(V), bool)
    where[new] = V[new, 2] > corner_z
    if where.sum() < 2:
        return None
    before = CUT.open_edges(m)
    c = CUT.split(m, side_a, where, "mouth")
    muzzle = np.where(head_front)[0]
    uv = CUT.dark_uv(m, file_uv, tex, np.where(np.isin(m.corner_of, muzzle))[0]) if tex is not None else None
    caps = CUT.close(m, c, side_a, before, middle=hinge, uv=uv, shared=True)
    # parts: carried over; the new spots on the lip line with the head, below the line with the jaw
    nV = len(m.V)
    orig = _origin(m, n0, c)
    _carry_parts(b, orig)
    jaw_side = np.zeros(nV, bool)
    a_caps = np.array([t for cp in caps if cp.side == "a" for t in cp.tris], int)
    jaw_side[np.unique(m.T[np.r_[np.where(side_a)[0], a_caps]])] = True
    head_side = np.zeros(nV, bool)
    nb_ = np.ones(len(m.T), bool)
    nb_[np.where(side_a)[0]] = False
    for cp in caps:
        if cp.side == "a":
            nb_[cp.tris] = False
    head_side[np.unique(m.T[nb_])] = True
    only_jaw = jaw_side & ~head_side
    hf = (m.V[:, 2] > hinge[2] - 0.02 * b.length) & (m.V[:, 2] > b.front_z)
    b.parts["jaw"] = only_jaw & hf & (m.V[:, 1] > jaw_low)
    b.parts["head"] = b.parts["head"] | ((orig < 0) & head_side)     # the new spots on the lip line
    for cp in caps:   # the inside's back corner, at the hinge, stays with the head (the jaw turns about it)
        b.parts["head"][cp.spot] = True
        b.parts["jaw"][cp.spot] = False
    lip = m.V[:, 2] > corner_z
    b.mouth_open = True
    b.notes = [x for x in b.notes if not x.startswith("the mouth is closed")]
    b.notes.append(f"the mouth is sealed in the model: it is cut open along the lip line (found from {how}) and "
                   "given an inside")
    # the lower jaw is one rigid piece from a little in front of its hinge (only the cheek behind the corners bends)
    # (the throat under it stays with the head and neck: nothing much lower than the muzzle's underside goes with it)
    rigid = (m.V[:, 2] > hinge[2] + 0.15 * span) & (m.V[:, 1] > jaw_low)
    return {"jaw_only": np.where(only_jaw & rigid)[0],
            "no_jaw": np.where(head_side & ~jaw_side & lip & hf)[0],
            "report": {"lip_line_from": how, "mouth_front_y": round(y_front, 4), "corner_z": round(float(corner_z), 4),
                       "cut_spots": int(where.sum()), "inside_triangles": int(sum(len(cp.tris) for cp in caps))}}


def free_tail(m: Mesh, b: Body) -> dict | None:
    """A tail grown onto the hind legs: cut it free of everything below its root, close both sides."""
    if not b.fused_tail or "tail" not in b.parts:
        return None
    V = m.V
    n0 = len(V)
    tail = b.parts["tail"]
    side_a = tail[m.T].all(1)
    # free all the way up to a little under its root: it hangs from the rump, not from the thighs
    top = float(b.joints["tail_1"][1]) - 0.06 * b.height
    where = V[:, 1] < top
    before = CUT.open_edges(m)
    m.src = np.arange(len(m.P)) if m.src is None else m.src
    c = CUT.split(m, side_a, where, "tail")
    if not len(c.a_spots):
        return None
    caps = CUT.close(m, c, side_a, before)
    _carry_parts(b, _origin(m, n0, c))
    for cp in caps:
        if cp.side == "a":
            b.parts["tail"][cp.spot] = True
    return {"report": {"cut_spots": int(len(c.a_spots)), "caps": len(caps),
                       "cap_triangles": int(sum(len(cp.tris) for cp in caps))}}


def hold(W: np.ndarray, sk, mouth: dict | None) -> np.ndarray:
    """After the skin: in front of the mouth's corners the lower lip goes with the jaw alone, the upper with none of
    it, so the cut opens cleanly."""
    if not mouth:
        return W
    j = sk.ix("jaw")
    h = sk.ix("head")
    W = W.copy()
    W[mouth["jaw_only"]] = 0
    W[mouth["jaw_only"], j] = 1
    nj = mouth["no_jaw"]
    W[nj, j] = 0
    s = W[nj].sum(1)
    W[nj[s <= 1e-9], h] = 1
    W[nj] /= W[nj].sum(1, keepdims=True)
    return W
