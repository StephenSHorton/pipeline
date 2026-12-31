"""The rig commands: rig_auto, bone_add, bone_set, skin_auto and weights.

rig_auto reads a four-legged animal's body from the mesh and fits its own skeleton (body.py and skeleton.py, the
animate work); other kinds are refused by name in Slice 1. bone_add and bone_set place bones by hand. Every bone's
rest turn is zero (as skeleton.py has it), so a bone is its head, its tail (where it points) and its parent.

skin_auto weights every corner: on a rig_auto skeleton by heat diffusion per body part (skin.py), each part taking
only its own bones, and then round the tops of the legs by a muscle the bones move (muscle.py), after its long thin triangles were made better (slivers.py); on any other skeleton by the same heat diffusion with every bone allowed. Bones the body reader
has no part for (added by hand) take no weight from it: give them weight with `weights`.

weights sets one bone's weight on a selection. Every spot (welded corner) of the selection's triangles takes `value`;
a spot outside, within `blend` metres of the selection over the surface (never across a cut), fades from value to 0
with the distance. Each changed
spot's other weights are scaled to fill the rest; a spot with no other weight gives the rest to the bone's parent.
Every corner of one spot gets the same weights, so the surface cannot crack where it bends. No model, CPU only.
"""
from __future__ import annotations

import numpy as np

import body as B
import mesh as M
import moves as MV
import muscle as MU
import skeleton as SK
import slivers as SL
import skin as SKIN
import walk as WK
from model import Model, Refused, good_name

FOUR_LEGGED = ("animal",)
AGAIN = 4                            # times the thin triangles are looked for at most: usually none is left after one or two


def _r(v):
    return [round(float(x), 4) for x in v]


def joints(m: Model) -> list[dict]:
    return [{"name": b["name"], "parent": b["parent"], "head": _r(b["head"]), "tail": _r(b["tail"])} for b in m.bones]


def surface(m: Model) -> M.Mesh:
    """The model as the animate library's Mesh (welded spots; degenerate triangles left out of the spot triangles)."""
    return M.from_arrays(m.P, m.F)


def rig_auto(m: Model, args: dict) -> dict:
    kind = args.get("kind") or m.meta.get("kind")
    if kind is not None and kind not in FOUR_LEGGED:
        raise Refused(f"rig_auto fits four-legged animals only in Slice 1, and this is a {kind}: place bones with bone_add",
                      list(FOUR_LEGGED))
    if m.bones:
        raise Refused(f"the model already has a skeleton of {len(m.bones)} bones; move bones with bone_set, or undo",
                      m.bone_names())
    mesh = surface(m)
    try:
        body = B.read(mesh, m.meta.get("stem"))
    except ValueError as e:
        raise Refused(f"no rig: {e}") from e
    sk = SK.build(body)
    # the body reader sees a closed muzzle either way; a session that already cut a part free has an inside to show
    caps = sorted(n for n in m.sel if n.endswith("_cap") or n.endswith("_cap_rest"))
    if caps:
        body.notes = [("the mouth was cut open in this session (" + ", ".join(caps) + " are its inside): "
                       "check that the jaw bone's head sits at the back of the cut, the hinge")
                      if n.startswith("the mouth is closed in the model") else n for n in body.notes]
    m.bones = [{"name": n, "parent": sk.names[p] if p >= 0 else None, "head": sk.pos[j].tolist(), "tail": sk.tip[j].tolist()}
               for j, (n, p) in enumerate(zip(sk.names, sk.parent))]
    m.rig = {"auto": True, "words": m.meta.get("stem"), "plan": body.plan.name,
             "legs": {leg: [sk.names[j] for j in ch] for leg, ch in sk.legs.items()},
             "chains": {k: [sk.names[j] for j in ch] for k, ch in sk.chains.items()}, "notes": body.notes}
    if m.W is not None:
        m.W = None
    return {"joints": joints(m), "plan": body.plan.name, "notes": body.notes,
            "found": {leg: L.found for leg, L in body.legs.items()}}


def _point(v, what):
    a = np.asarray(v, float)
    if a.shape != (3,) or not np.isfinite(a).all():
        raise Refused(f"{what} must be three numbers [x, y, z] in metres")
    return a


def _parent(m: Model, parent):
    if parent in (None, "", "none"):
        return None
    if parent not in m.bone_names():
        raise Refused(f"no bone named {parent!r} to hang it from", ["none", *m.bone_names()])
    return parent


def bone_add(m: Model, args: dict) -> dict:
    name = args["name"]
    if not good_name(name):
        raise Refused(f"{name!r} is not a bone name: use letters, digits, _ and -")
    if name in m.bone_names():
        raise Refused(f"a bone named {name} is already there; bone_set moves it", m.bone_names())
    head, tail = _point(args["head"], "head"), _point(args["tail"], "tail")
    if np.linalg.norm(tail - head) < 1e-4:
        raise Refused("head and tail are the same point; a bone needs a length")
    parent = _parent(m, args.get("parent"))
    if parent is None and m.bones:
        roots = [b["name"] for b in m.bones if b["parent"] is None]
        raise Refused("give the bone a parent: the skeleton has a root already", roots + m.bone_names())
    m.bones.append({"name": name, "parent": parent, "head": head.tolist(), "tail": tail.tolist()})
    if m.W is not None:
        m.W = np.c_[m.W, np.zeros(len(m.W))]
    return {"bone": joints(m)[-1], "weighted": m.W is not None,
            "note": None if m.W is None else "it has no weight yet: give it weight with weights"}


def bone_set(m: Model, args: dict) -> dict:
    name = args["name"]
    names = m.bone_names()
    if name not in names:
        raise Refused(f"no bone named {name!r}", names)
    b = m.bones[names.index(name)]
    if not any(k in args for k in ("parent", "head", "tail")):
        raise Refused("bone_set changes parent, head or tail: give at least one", ["parent", "head", "tail"])
    head = _point(args["head"], "head") if "head" in args else np.asarray(b["head"])
    tail = _point(args["tail"], "tail") if "tail" in args else np.asarray(b["tail"])
    if np.linalg.norm(tail - head) < 1e-4:
        raise Refused("head and tail would be the same point; a bone needs a length")
    parent = b["parent"]
    if "parent" in args:
        parent = _parent(m, args["parent"])
        p = parent
        while p is not None:
            if p == name:
                raise Refused(f"{args['parent']} hangs from {name}: a bone cannot hang from itself",
                              [n for n in names if n != name])
            p = m.bones[names.index(p)]["parent"]
        if parent is None and any(x["parent"] is None for x in m.bones if x["name"] != name):
            raise Refused("the skeleton has a root already: give a parent", names)
    if name in [j["bone"] for j in (m.rig.get("stiff") or {}).get("joints", [])] and (parent != b["parent"] or np.linalg.norm(head - b["head"]) > 1e-6):
        raise Refused(f"{name} turns in a joint cut for it (stiff): moved, it would turn about another place than its ball. undo stiff, move the bone, then stiff again")
    b.update(head=head.tolist(), tail=tail.tolist(), parent=parent)
    return {"bone": joints(m)[names.index(name)]}


# ---- weights ------------------------------------------------------------------------------------------------------

def largest_jump(m: Model, W: np.ndarray, spots: np.ndarray | None = None) -> float:
    """The largest difference in any bone's weight between two spots joined by an edge (only edges touching
    `spots` when given)."""
    t = m.topo()
    e = t["edges"]
    Ws = spot_weights(m, W)
    if spots is not None:
        k = np.isin(e[:, 0], spots) | np.isin(e[:, 1], spots)
        e = e[k]
    if not len(e):
        return 0.0
    return round(float(np.abs(Ws[e[:, 0]] - Ws[e[:, 1]]).max()), 4)


def spot_weights(m: Model, W: np.ndarray) -> np.ndarray:
    t = m.topo()
    Ws = np.zeros((len(t["V"]), W.shape[1]))
    cnt = np.zeros(len(t["V"]))
    np.add.at(Ws, t["corner_of"], W)
    np.add.at(cnt, t["corner_of"], 1)
    return Ws / np.maximum(cnt, 1)[:, None]


def _skeleton(m: Model) -> SK.Skeleton:
    names = m.bone_names()
    sk = SK.Skeleton(names=names, parent=[names.index(b["parent"]) if b["parent"] else -1 for b in m.bones],
                     pos=np.array([b["head"] for b in m.bones], float), tip=np.array([b["tail"] for b in m.bones], float),
                     deform=np.array([n != "root" for n in names]))
    sk.legs = {leg: [names.index(n) for n in ch] for leg, ch in m.rig.get("legs", {}).items()}
    sk.chains = {k: [names.index(n) for n in ch if n in names] for k, ch in m.rig.get("chains", {}).items()}
    return sk


def _heat(mesh: M.Mesh, sk: SK.Skeleton) -> np.ndarray:
    """Heat diffusion with every bone allowed (skin.weights without the body parts)."""
    from scipy.sparse import diags
    from scipy.sparse.linalg import splu
    V = mesh.V
    n, nj = len(V), len(sk.names)
    D = np.full((n, nj), np.inf)
    for j in range(nj):
        D[:, j] = SKIN.seg_dist(V, sk.pos[j], sk.tip[j])
    near = np.argmin(D, 1)
    dmin = np.maximum(D[np.arange(n), near], 1e-3 * mesh.height)
    L, area = mesh.laplacian()
    h = area / dmin ** 2
    lu = splu((L + diags(h)).tocsc())
    W = np.zeros((n, nj))
    for j in np.unique(near):
        W[:, j] = lu.solve(h * (near == j))
    W = np.clip(W, 0, None)
    order = np.argsort(-W, 1)
    keep = np.zeros_like(W, bool)
    np.put_along_axis(keep, order[:, :4], True, 1)
    W = np.where(keep & (W >= 0.01), W, 0)
    s = W.sum(1)
    W[s <= 0, near[s <= 0]] = 1.0
    return W / W.sum(1, keepdims=True)


def _muscled(m: Model, mesh: M.Mesh, body: B.Body, sk: SK.Skeleton, Ws: np.ndarray) -> tuple[np.ndarray, dict]:
    """The skin round the leg tops made over muscle in this animal's own walk, trot and bigger moves, and what was used and why."""
    moved = WK.unfit(m)
    if moved:
        return Ws, {"used": "heat", "why": moved}
    m.W = Ws[mesh.corner_of]                            # the gaits read from it how high each paw stands
    big, none = (), {}
    if len(mesh.T) > MU.MOVED:
        none = {"without_moves": f"the model has {len(mesh.T)} triangles, and the bigger moves are fitted to up to {MU.MOVED}: its skin is made for its walk and trot"}
    else:
        try:
            big = list(MV.poses(m).values())
        except (ValueError, KeyError, IndexError, np.linalg.LinAlgError) as e:      # an odd skeleton: its walk and trot are enough
            none = {"without_moves": f"the ready-made moves could not be made for this skeleton ({type(e).__name__}: {e})"}
    s = MU.skin(mesh, body.parts, sk, WK.poses(m), Ws, moves=big)
    return s.weights, {"used": "heat" if s.used == "base" else s.used, "why": s.why or None, **s.report, **none}


def skin_auto(m: Model, args: dict, muscle: bool = True) -> dict:
    if not m.bones:
        raise Refused("no skeleton to weight to: rig_auto or bone_add first")
    if m.rig.get("stiff"):
        raise Refused("the parts are stiff, each on one bone: skin_auto would make them bend. undo stiff first")
    mesh = surface(m)
    sk = _skeleton(m)
    how = "heat diffusion, every bone allowed"
    Ws, body, thin = None, None, {"turned": 0, "split": 0}
    leg_tops = {"used": "heat", "why": "only a four-legged rig from rig_auto has muscle" if muscle else "left out"}
    changed = {"used": "heat", "why": "the body or the bones are no longer as rig_auto read them: run rig_auto again"} if muscle else leg_tops
    if m.rig.get("auto"):
        try:
            body = B.read(mesh, m.rig.get("words"))
            needed = {"hips", "head", "jaw", "neck_2", "chest"}
            if needed <= set(sk.names) and set(sk.legs) == set(body.legs):
                if muscle and len(mesh.T) <= MU.MOST:          # the head, ears and tail keep their triangles, as their weights
                    for _ in range(AGAIN):                     # which those are is read off the mesh, so again on the new one
                        still = np.any([body.parts[k] for k in MU.SOFT if k in body.parts], 0)
                        now = SL.mend(m, ~still[mesh.corner_of[m.F]].all(1), MU.MOST)
                        mesh = surface(m)                      # its corners stand apart now, whatever was found, so its spots
                        body = B.read(mesh, m.rig.get("words"))    # are in another order: the parts have to be read again too
                        if not any(now.values()):
                            break
                        thin = {k: thin[k] + now[k] for k in thin}
                Ws, rep = SKIN.weights(mesh, sk, body)
                how = "heat diffusion per body part (each part takes only its own bones)"
            else:
                leg_tops = changed
        except (ValueError, KeyError, IndexError) as e:
            how = f"heat diffusion, every bone allowed (the body could not be read again: {e})"
            leg_tops = changed
    if Ws is None:
        Ws = _heat(mesh, sk)
    elif muscle:
        Ws, leg_tops = _muscled(m, mesh, body, sk, Ws)
    # mesh.from_arrays welded P the same way the model's topo does: spot weights to corners
    W = Ws[mesh.corner_of]
    m.W = W
    used = np.unique(m.F)
    return {"corners_weighted": int((W[used].sum(1) > 0.5).sum()), "corners": int(len(used)),
            "largest_jump": largest_jump(m, W), "how": how, "leg_tops": leg_tops, "thin": thin,
            "bones_used": [n for n, v in zip(m.bone_names(), W[used].max(0)) if v > 0]}


def weights(m: Model, args: dict) -> dict:
    if not m.bones:
        raise Refused("no skeleton: rig_auto or bone_add first")
    names = m.bone_names()
    bone = args["bone"]
    if bone not in names:
        raise Refused(f"no bone named {bone!r}", names)
    mask = m.selection(args["select"])
    if not mask.any():
        raise Refused(f"the selection {args['select']} holds no triangles", list(m.sel))
    value = float(args["value"])
    blend = float(args.get("blend") or 0.0)
    if not 0 <= value <= 1:
        raise Refused("value is a weight from 0 to 1")
    t = m.topo()
    T, V = t["T"], t["V"]
    j = names.index(bone)
    W = m.W.copy() if m.W is not None else np.zeros((len(m.P), len(names)))
    Ws = spot_weights(m, W)
    inside = np.zeros(len(V), bool)
    inside[np.unique(T[mask])] = True
    only = inside
    target = np.full(len(V), np.nan)
    target[only] = value
    dist = np.full(len(V), np.inf)
    if only.any() and blend > 0:
        # over the surface, never across a cut: a cut-free jaw's blend does not reach the palate a hair away
        from scipy import sparse
        from scipy.sparse import csgraph
        e = t["edges"]
        ln = np.linalg.norm(V[e[:, 0]] - V[e[:, 1]], axis=1) + 1e-12
        G = sparse.coo_matrix((np.r_[ln, ln], (np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]])), shape=(len(V), len(V))).tocsr()
        dist = np.asarray(csgraph.dijkstra(G, indices=np.where(only)[0], min_only=True, limit=blend * 1.0001))
    fade = np.where(blend > 0, np.clip(1 - dist / max(blend, 1e-12), 0, 1), 0.0) * value
    rest = ~inside & (fade > 0)
    target[rest] = fade[rest]
    change = ~np.isnan(target)
    par = m.bones[j]["parent"]
    pj = names.index(par) if par else None
    for s in np.where(change)[0]:
        w = Ws[s].copy()
        others = w.sum() - w[j]
        w[j] = 0
        if others > 1e-9:
            w *= (1 - target[s]) / others
        elif target[s] < 1:
            if pj is None:
                w[j] = 1.0
                target[s] = 1.0
            else:
                w[pj] = 1 - target[s]
        w[j] = target[s]
        Ws[s] = w
    W = Ws[t["corner_of"]]
    before = m.W
    m.W = W
    changed_c = np.isin(t["corner_of"], np.where(change)[0])
    if before is not None:
        changed_c &= np.abs(before - W).max(1) > 1e-9
    # a cap on the other side of a cut that still follows this bone (skin_auto weighs by nearness, and a palate lies a
    # hair from the jaw it was cut from): say so, naming the selection to set
    across = []
    for nm, sl in m.sel.items():
        if (nm.endswith("_cap") or nm.endswith("_cap_rest")) and not (sl["tris"] & mask).any():
            own = ~inside[t["corner_of"][np.unique(m.F[sl["tris"]])]]      # leave out spots it shares with the selection
            if not own.any():
                continue
            wm = float(W[np.unique(m.F[sl["tris"]])[own], j].mean())
            # a cut names its caps <part>_cap (the part's own side, a jaw's tongue) and <part>_cap_rest (the other side,
            # the palate): a <part>_cap following the bone its part follows is where it should be
            # and a <part>_cap_rest is wrong only following the bone the part itself follows (a palate going with the jaw);
            # following another bone (the head, as the muzzle does) is where it should be
            own_side = nm.endswith("_cap")
            base = m.sel.get(nm[:-len("_cap")] if own_side else nm[:-len("_cap_rest")])
            if base is not None and base["tris"].any():
                part_follows = float(W[np.unique(m.F[base["tris"]]), j].mean()) > 0.5
                if part_follows == own_side:
                    continue
            if wm > 0.2 and value > 0.5:
                across.append(f"{nm}, a cap on the other side of a cut, still follows {bone} ({wm:.2f}): set its own "
                              f"side's bone on it with weights, or it moves with {bone}")
    # spots_set: the spots given this weight (the selection's, and the blend's); corners_changed: the file's corners
    # whose weights are now different (none when skin_auto had already given them this weight)
    return {"spots_set": int(change.sum()), "corners_changed": int(changed_c.sum()), "across_cut": across,
            "largest_jump": largest_jump(m, W, np.where(change)[0]),
            "note": None if before is not None else "the model had no weights: corners outside the selection still have "
                                                    "none (skin_auto weights every corner)"}
