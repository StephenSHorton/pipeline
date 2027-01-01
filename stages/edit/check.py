"""Check an animated GLB from the file alone: a small glTF player (it reads only what write.py wrote, by the glTF
rules) plays every clip and measures what went wrong in earlier rounds of moving animals.

  - bind:     the skin at rest puts every corner where the mesh has it
  - joints:   every joint of the body, legs and head lies inside the closed mesh at rest
  - seam:     a looping clip's last key is its first
  - ground:   no part of the skin goes under the ground, and the body (all but the feet) never touches it
  - feet:     in a walking clip, each foot touches the ground for part of every cycle and does not slide while it
              does (the clip's speed added, as the game moves the model)
  - skin:     how far any edge stretches or shrinks, which triangles collapse or shear between edges that hardly change (D80),
              and how many turn over (inside out)
  - speed:    a walking clip says its speed in extras
  - trot:     a clip whose extras say it is one has a moment in the air twice a cycle, with the body highest then, the
              feet of each diagonal pair come down and leave together, and the fore feet land on a straight wrist (D83)
  - moves:    a clip whose extras say which ready-made move it is (moves.py, D84) is held to what that move is: a gallop and
              a jump leave the ground, a death ends lying still, a one-shot ends as it starts and need not loop

    $PY stages/animate/check.py ANIMATED.glb [--report check.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "export" / "master"))
import muscle_geom as G  # noqa: E402
import quat as Q  # noqa: E402
from glb import GLB, node_matrix  # noqa: E402
from mesh import inside, weld  # noqa: E402,F401

# limits, from the second round of judged clips (a sliding paw read as wrong at
# about 5 cm/s at the dog's size; a triangle turned over showed as a red fold)
SLIDE_CM_S = 4.0          # a planted foot may creep this fast (the 90th percentile of its contact frames)
TOUCH = 0.012             # share of height: a foot under this is on the ground
UNDER = 0.004             # share of height a foot may sink (the PSX mesh's sole is not flat)
RESTING = 0.0015          # share of height: a paw point this close to where it stands planted is on the ground (a paw
                          # rolling off its toes lifts its heel points past this at once)
JOIN_TURN = 15.0          # degrees a second: a bone's turn may change speed by this much across a loop's join, unseen
JOIN_MOVE = 0.03          # share of height a second: the same for a bone's place
AIR = 0.04                # share of a trot's cycle with no foot down: the least published for horses is 2% twice
RISE = 0.035              # share of hip height a trotting body rises at least (a horse's withers: 47 mm or more, trot.py)
APART = 0.12              # share of a trot's cycle one foot of a diagonal pair may be down without the other
LANDS = 15.0              # degrees: a fore foot folded further than this as it comes down reads as a leg that buckles
TROT_WRIST = 107.0        # degrees: how far a trotting fore foot folds from rest in the air (trot.WRIST and what the easing leaves)
STILL = 0.15              # share of height a second: a body that lies dead moves less than this at the clip's end (its tail and ears may still sink)
LIES = 0.6                # and its trunk is on the ground, with its middle under this share of how high it stands
LEAP = 0.2                # share of a jump with no foot down, in one go, at the least
# what each ready-made move may do. down: the least share of the clip each foot is on the ground (1: it never leaves it). folds: how far, in
# degrees from rest, a fore foot and any other bone may turn; picks, a little past what the moves the owner accepted reach on a dog, a horse and a pig
MOVES = {"gallop": dict(down=0.12, folds=(155, 100)), "jump": dict(down=0.05, folds=(155, 110)), "attack": dict(down=0.2, folds=(155, 100)),
         "kick": dict(down=0.2, folds=(100, 110)), "flinch": dict(down=1, folds=(100, 100)),
         "death": dict(down=0, folds=(110, 100)), "idle": dict(down=1, folds=(100, 100)), "eat": dict(down=1, folds=(100, 100))}
HOOVES = {"attack": (100, 100)}    # with hooves it is a headbutt, whose fore legs stay down: they fold less than a lunge's
DOWN_THERE = ("death", "eat")  # moves in which more than the feet may come to the ground: the trunk, the muzzle
STRETCH = 1.8             # an edge longer than this many times its rest length is a warn


def folds_allowed(move, plan) -> tuple:
    """(a fore foot, any other bone): how far each may turn from rest, in degrees."""
    return (HOOVES.get(move) if plan == "unguligrade" else None) or MOVES.get(move, {"folds": (100, 100)})["folds"]


class Player:
    def __init__(self, path):
        g = self.g = GLB.load(path)
        J = g.J
        self.nodes = J["nodes"]
        self.parent = {c: i for i, n in enumerate(self.nodes) for c in n.get("children", [])}
        mi = next(i for i, n in enumerate(self.nodes) if "mesh" in n)
        prim = J["meshes"][self.nodes[mi]["mesh"]]["primitives"][0]
        self.P = g.accessor(prim["attributes"]["POSITION"]).astype(float)
        self.F = g.accessor(prim["indices"]).reshape(-1, 3).astype(int)
        self.Jn = g.accessor(prim["attributes"]["JOINTS_0"]).astype(int)
        self.Wt = g.accessor(prim["attributes"]["WEIGHTS_0"]).astype(float)
        skin = J["skins"][self.nodes[mi]["skin"]]
        self.joints = skin["joints"]
        self.ibm = g.accessor(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
        self.names = [n.get("name", "") for n in self.nodes]

    def world(self, over: dict) -> dict:
        out = {}

        def w(i):
            if i not in out:
                n = dict(self.nodes[i], **over.get(i, {}))
                M = node_matrix(n)
                out[i] = w(self.parent[i]) @ M if i in self.parent else M
            return out[i]

        for i in range(len(self.nodes)):
            w(i)
        return out

    def skin(self, Wd):
        M = np.stack([Wd[j] @ self.ibm[k] for k, j in enumerate(self.joints)])
        Ph = np.c_[self.P, np.ones(len(self.P))]
        X = np.zeros((len(self.P), 3))
        for c in range(4):
            X += self.Wt[:, c:c + 1] * np.einsum("nij,nj->ni", M[self.Jn[:, c]], Ph)[:, :3]
        return X

    def frames(self, anim):
        """Every key of a clip: (times, list of node overrides)."""
        g = self.g
        tracks = []
        for ch in anim["channels"]:
            s = anim["samplers"][ch["sampler"]]
            tracks.append((ch["target"]["node"], ch["target"]["path"], g.accessor(s["input"])[:, 0], g.accessor(s["output"]).astype(float)))
        times = tracks[0][2]
        out = []
        for f in range(len(times)):
            ov = {}
            for node, path, ti, v in tracks:
                ov.setdefault(node, {})[path] = list(v[f])
            out.append(ov)
        return times, out


def turn_of(a, b) -> np.ndarray:
    """The turn from quaternion a to b, the short way: its axis, as long as its degrees."""
    q = Q.mul(Q.inv(Q.norm(a)), Q.norm(b))
    q = -q if q[3] < 0 else q
    s = np.linalg.norm(q[:3])
    return q[:3] * (np.degrees(2 * np.arctan2(s, q[3])) / s if s > 1e-12 else 0.0)


def join_speed(pl: Player, times, ovs, H: float, gallop: bool = False) -> list[dict]:
    """The bones whose speed changes suddenly where a loop's end meets its start, the worst first: the pose may meet and the
    motion still hitch. A sudden change is one that is JOIN_TURN / JOIN_MOVE more than the changes just before and after it
    lead to, and larger than either (a quick move that runs over the join changes speed as much on both sides of it).
    Method: loop_check.py of EL4CTEO's blender-skills (MIT; NOTICE), here in speeds, on each bone in its parent. Ours: a
    foot is set down with just such a jerk, and a gait may start at one; so a jerk that the same bone, or its twin on the
    other side, also makes elsewhere in the clip is the motion's own and no fault of the join. Those two are compared over
    steps of three keys, so that one that falls between two keys counts as much as one that falls on a key. In a gallop the
    feet do not go in like pairs, and one leg snaps up off the ground at the join: it is held against what any leg does."""
    n = len(times) - 1  # steps; the last pose is the first again
    if n < 4:
        return []
    dt = float(times[-1] - times[0]) / n

    def jerk(v, k, m, rotation):
        """(jerk, the larger change beside it) at key k, over steps of m keys, round the loop."""
        P = [v[(k + i * m) % n] for i in (-2, -1, 0, 1, 2)]
        s = np.array([turn_of(x, y) if rotation else (y - x) / H for x, y in zip(P, P[1:])]) / (m * dt)
        c = np.diff(s, axis=0)
        return float(np.linalg.norm(c[1] - (c[0] + c[2]) / 2)), float(np.linalg.norm(c[[0, 2]], axis=1).max())

    m = min(3, n // 4)
    said = {}
    for j in pl.joints:
        for path, unit, most in (("rotation", "degrees/s", JOIN_TURN), ("translation", "of its height/s", JOIN_MOVE)):
            if path not in ovs[0].get(j, {}):
                continue
            v = np.array([np.asarray(o.get(j, {}).get(path, pl.nodes[j].get(path)), float) for o in ovs])
            turn = path == "rotation"
            here, beside = jerk(v, 0, 1, turn)
            # from m + 1 keys off the join on: nearer, the change at the join itself would be taken for the motion's own; there it counts half at the most
            said[(pl.names[j], path)] = {"here": here if here > beside else 0.0, "unit": unit, "most": most, "wide": jerk(v, 0, m, turn)[0],
                                         "own": max((jerk(v, k, m, turn)[0] for k in range(m + 1, n - m)), default=0.0)}
    legs = [w["own"] for (bone, path), w in said.items() if path == "rotation" and bone.startswith(("front_", "back_"))]
    out = {}
    for (bone, path), w in said.items():
        twin = bone[:-1] + {"l": "r", "r": "l"}[bone[-1]] if bone.endswith(("_l", "_r")) else bone
        own = max(w["own"], said.get((twin, path), w)["own"])
        if gallop and path == "rotation" and bone.startswith(("front_", "back_")):
            own = max(legs)
        over = w["here"] / w["most"]
        if over > 1 and w["wide"] > 1.5 * own and over > out.get(bone, {"over": 0})["over"]:
            out[bone] = {"bone": bone, "change": round(w["here"], 3), "unit": w["unit"], "over": round(over, 2)}
    return sorted(out.values(), key=lambda w: -w["over"])


def join_words(bad: list[dict]) -> str:
    if not bad:
        return "every bone keeps its speed across the loop's join"
    w = bad[0]
    said = f"{w['change']:.0f} {w['unit']}" if w["unit"].startswith("deg") else f"{w['change']:.0%} {w['unit']}"
    more = f", and {len(bad) - 1} more" if len(bad) > 1 else ""
    return f"the pose meets but the motion jerks at the loop's join: {w['bone']} changes speed by {said} there{more}; ease the ends alike"


def trot_beats(pl: Player, ovs, y: dict, body, H: float) -> dict:
    """What makes a trot one. y: leg -> how high the lowest point of its paw is, at each key; body: how high the trunk is."""
    still = pl.world({})
    hip = float(np.mean([still[pl.names.index(f"back_thigh_{s}")][1, 3] for s in "lr"]))
    n = len(ovs) - 1                                         # a loop: the last pose is the first again
    on = {leg: v[:n] < v[:n].min() + RESTING * H for leg, v in y.items()}
    air = ~np.any(list(on.values()), 0)
    out = {"air_share": round(float(air.mean()), 3), "rise_of_hip": round(float(np.ptp(body)) / hip, 4),
           "pairs_apart": {f"{a} and {b}": round(float((on[a] != on[b]).mean()), 3) for a, b in (("front_l", "back_r"), ("front_r", "back_l"))}}
    top = int(np.argmax(body[:n]))
    out["highest_in_air"] = bool(air[[top - 1, top, (top + 1) % n]].any())
    lands = {}
    for leg in ("front_l", "front_r"):
        j = pl.names.index(f"front_foot_{leg[-1]}")
        rest = np.asarray(pl.nodes[j].get("rotation", [0, 0, 0, 1]), float)
        at = np.where(on[leg] & ~np.roll(on[leg], 1))[0]
        lands[leg] = round(max((float(np.linalg.norm(turn_of(rest, ovs[k].get(j, {}).get("rotation", rest)))) for k in at), default=0.0), 1)
    out["wrist_at_landing"] = lands
    return out


def trot_rows(t: dict) -> list[tuple]:
    """(check, value, all right or not, words) for check and check_motion."""
    pair, apart = max(t["pairs_apart"].items(), key=lambda x: x[1])
    leg, bend = max(t["wrist_at_landing"].items(), key=lambda x: x[1])
    flies, high, up = t["air_share"] >= AIR, t["highest_in_air"], t["rise_of_hip"] >= RISE
    return [("in_air", t["air_share"], flies and high and up, f"no foot is down for {t['air_share']:.0%} of the trot"
             + ("" if flies else f", and a trot has at least {AIR:.0%}: it shuffles") + f"; the body rises {t['rise_of_hip']:.1%} of the hip height" + ("" if up else f", under the {RISE:.1%} of a trot that springs")
             + (", highest in the air" if high else ", but is not highest in the air, so it does not spring")),
            ("pairs", apart, apart <= APART, f"{pair} are down one without the other for {apart:.0%} of the trot"
             + ("" if apart <= APART else ": the two of a diagonal pair should land and leave together")),
            ("landing", bend, bend <= LANDS, f"{leg} lands with its wrist {bend:.0f} degrees from straight" + ("" if bend <= LANDS else ": the leg buckles"))]


def move_facts(move: str, Xs, y: dict, trunk, loose, stand: float, H: float, times) -> dict:
    """What a ready-made move does. Xs: the skin at each key; y: leg -> how high the lowest point of its paw is; trunk, loose: which corners are the
    trunk's, and the tail's and ears'; stand: how high the trunk's middle is at rest."""
    up = ~np.any([v < v.min() + RESTING * H for v in y.values()], 0)[:-1]
    if move == "gallop" and not up.all():                    # a loop: a flight that runs over the join is one
        up = np.roll(up, -int(np.argmin(up)))
    runs = np.diff(np.flatnonzero(np.diff(np.r_[0, up.astype(int), 0])))[::2]
    mid = Xs[:, trunk, 1].mean(1)
    last = np.linalg.norm(Xs[-1] - Xs[-2], axis=1) / (times[-1] - times[-2]) / H
    return {"move": move, "air_share": round(float(up.mean()), 3), "flight_s": round(float(max(runs, default=0) * (times[-1] - times[0]) / len(up)), 3),
            "flight_share": round(float(max(runs, default=0) / len(up)), 3), "rises": round(float((mid.max() - mid[0]) / H), 3),
            "ends_high": round(float(mid[-1] / stand), 3), "trunk_low": round(float(Xs[-1, trunk, 1].min() / H), 4), "end_speed": round(float(last[~loose].max()), 3)}


def move_rows(t: dict, seam_mm: float) -> list[tuple]:
    """(check, value, all right or not, words) for check and check_motion."""
    move = t["move"]
    if move == "gallop":
        ok = t["air_share"] >= AIR
        return [("in_air", t["air_share"], ok, f"no foot is down for {t['air_share']:.0%} of the gallop" + ("" if ok else f", and a gallop has at least {AIR:.0%}"))]
    if move == "death":
        ok = t["ends_high"] <= LIES and t["trunk_low"] <= TOUCH
        return [("lies", t["ends_high"], ok, f"at the end the trunk's middle is at {t['ends_high']:.0%} of the height it stands at, its lowest point {t['trunk_low']:.1%} of the animal's height off the ground"
                 + ("" if ok else ": it does not lie down")),
                ("rests", t["end_speed"], t["end_speed"] <= STILL, f"body and legs move {t['end_speed']:.0%} of the animal's height a second as the clip ends"
                 + (": its last moment can be held" if t["end_speed"] <= STILL else ": holding its last moment stops them short"))]
    if move not in MOVES or move in ("idle", "eat"):         # they loop, and the loop's own rows say if they close
        return []
    out = []
    if move == "jump":
        ok = t["flight_share"] >= LEAP
        out.append(("in_air", t["flight_share"], ok, f"it is off the ground for {t['flight_s']:.2f} s and the trunk rises {t['rises']:.0%} of the animal's height" + ("" if ok else ": it does not leave the ground as a jump does")))
    out.append(("ends", seam_mm, seam_mm < 0.1, f"plays once, and ends within {seam_mm:.3f} mm of how it starts" if seam_mm < 0.1 else
                f"plays once, but ends {seam_mm:.1f} mm from how it starts, so what plays before and after it will jump"))
    return out


def feet_kept(f: dict, move: str | None, moving: bool) -> bool:
    """Whether a foot is on the ground as long as its clip asks, and keeps still there."""
    rule = MOVES.get(move, dict(down=0.2 if moving else 1))["down"]
    slide = f["slide_cm_s_p90"] if moving else f["slide_cm_s_max"]
    return f["contact_share"] >= min(rule, 0.999) and (not moving or f["contact_share"] < 0.999) and (slide or 0) <= SLIDE_CM_S


def ruined_words(c: dict) -> str:
    """The narrowest and the widest any single triangle gets, and where."""
    said = (f"the most squashed triangle is {c['triangle_squash_min']:.2f}x as wide as at rest, the most stretched {c['triangle_stretch_max']:.2f}x; "
            f"the worst is on {c['ruined_at']} at {c['ruined_time']:.2f} s")
    return f"{said}; {c['ruined']} go under {G.RUINED[0]}x or over {G.RUINED[1]:g}x" if c["ruined"] else said


def check(path) -> dict:
    pl = Player(path)
    if pl.g.J["meshes"][0].get("name", "").startswith("inside_"):
        raise SystemExit(f"{Path(path).name} has no skin, only inside parts (D61); this checks how a skin moves")
    P, Fc = pl.P, pl.F
    V, T, corner_of = weld(P, Fc)
    first = np.zeros(len(V), int)
    first[corner_of[::-1]] = np.arange(len(P))[::-1]
    H = float(P[:, 1].max() - P[:, 1].min())
    rows = []

    def row(status, tag, text):
        rows.append({"status": status, "tag": tag, "text": text})

    rest = pl.skin(pl.world({}))
    err = float(np.abs(rest - P).max())
    row("ok" if err < 1e-4 else "FAIL", "bind", f"the skin at rest is the mesh (largest gap {err * 1000:.3f} mm)")
    Wr = pl.world({})
    names = {j: pl.names[j] for j in pl.joints}
    body_joints = [j for j in pl.joints if not names[j].startswith(("ear", "tail", "jaw"))]
    ins = inside(rest, Fc, [Wr[j][:3, 3] for j in body_joints])
    out_names = [names[j] for j, ok in zip(body_joints, ins) if not ok]
    row("ok" if not out_names else "warn", "joints", "every body, leg and head joint is inside the mesh at rest" if not out_names
        else f"outside the mesh at rest: {', '.join(out_names)}")
    # which leg each corner belongs to: its strongest bone's name
    dom = np.array([pl.names[pl.joints[pl.Jn[i, pl.Wt[i].argmax()]]] for i in range(len(P))])
    # a two-legged figure's legs (two_legs.py, D70) are thigh_, shin_ and foot_, each with _l and _r: here leg_l and leg_r
    two = {f"{b}_{s}": f"leg_{b}_{s}" for b in ("thigh", "shin", "foot") for s in "lr"}
    limb = np.array([two.get(n, n) for n in dom]) if set(two) <= set(names.values()) else dom
    legs = sorted({n.split("_")[0] + "_" + n.split("_")[-1] for n in limb if n.startswith(("front_", "back_", "leg_"))})
    paws = {}
    for leg in legs:
        e, s = leg.split("_")
        m = np.array([n.startswith(e + "_") and n.endswith("_" + s) and ("toe" in n or "foot" in n) for n in limb])
        m &= P[:, 1] < P[m, 1].min() + 0.03 * H if m.any() else m
        paws[leg] = np.where(m)[0]
    # a paw is down when its lowest point is within TOUCH of where it stood at rest (a PSX paw may stand a few mm up)
    rest_low = {leg: float(P[ix, 1].min()) if len(ix) else 0.0 for leg, ix in paws.items()}
    is_leg = np.array([n.startswith(("front_", "back_", "leg_")) for n in limb])
    is_tail = np.array([n.startswith("tail") for n in dom])
    edges = np.unique(np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1), axis=0)
    edges = edges[edges[:, 0] != edges[:, 1]]
    L0 = np.linalg.norm(V[edges[:, 0]] - V[edges[:, 1]], axis=1)
    n0 = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    a0 = np.linalg.norm(n0, axis=1)
    big = a0 > np.percentile(a0, 10)
    clips = {}
    for anim in pl.g.J.get("animations", []):
        ex = anim.get("extras", {})
        times, ovs = pl.frames(anim)
        speed = float(ex.get("speed_m_per_s", 0.0))
        moving = ex.get("locomotion") == "in_place"
        Xs = np.stack([pl.skin(pl.world(o)) for o in ovs])
        Xs[:, :, 2] += speed * times[:, None]
        seam = float(np.abs((Xs[-1] - Xs[0]) - np.array([0, 0, speed * times[-1]])).max())
        low_all = float(Xs[:, :, 1].min())
        body = ~is_leg & ~is_tail
        body_low = float(Xs[:, body, 1].min())
        c = {"frames": len(times), "speed_m_per_s": speed, "seam_mm": round(seam * 1000, 3),
             "lowest_cm": round(low_all * 100, 2), "body_lowest_cm": round(body_low * 100, 2), "feet": {}}
        name = anim["name"]
        move = ex.get("move")
        if ex.get("loop", True):
            row("ok" if seam < 1e-4 else "FAIL", name, f"loop seam {seam * 1000:.3f} mm")
        if ex.get("loop", moving) and seam < 1e-4:
            c["join"] = join_speed(pl, times, ovs, H, move == "gallop")
            row("warn" if c["join"] else "ok", name, join_words(c["join"]))
        if moving and "speed_m_per_s" not in ex:
            row("FAIL", name, "a walking clip with no speed in its extras")
        fl, il = np.unravel_index(np.argmin(Xs[:, :, 1]), Xs.shape[:2])
        row("ok" if low_all > -UNDER * H else "FAIL", name, f"lowest point {low_all * 100:.2f} cm (ground at 0), on {dom[il]} at key {fl}")
        if move not in DOWN_THERE:
            row("ok" if body_low > 0.0 else "FAIL", name, f"the body's lowest point {body_low * 100:.2f} cm")
        falls = len(times)                                     # the key at which a dying animal's trunk comes to the ground
        trunk = np.isin(dom, ("hips", "spine_1", "spine_2", "chest"))
        if move in MOVES and len(times) > 4 and trunk.any() and paws and all(map(len, paws.values())):
            if move == "death" and (Xs[:, trunk, 1].min(1) < TOUCH * H).any():
                falls = int(np.argmax(Xs[:, trunk, 1].min(1) < TOUCH * H)) + 1
            loose = np.array([n.startswith(("tail", "ear")) for n in dom])
            c["move"] = move_facts(move, Xs, {leg: Xs[:, ix, 1].min(1) for leg, ix in paws.items()}, trunk, loose, float(P[trunk, 1].mean()), H, times)
            for _, _, ok, text in move_rows(c["move"], c["seam_mm"]):
                row("ok" if ok else "warn", name, text)
        if ex.get("gait") == "trot" and len(times) > 4 and set(paws) == {"front_l", "front_r", "back_l", "back_r"} and all(map(len, paws.values())) \
                and {"front_foot_l", "front_foot_r", "back_thigh_l", "back_thigh_r"} <= set(pl.names):
            c["trot"] = trot_beats(pl, ovs, {leg: Xs[:, ix, 1].min(1) for leg, ix in paws.items()}, Xs[:, trunk if trunk.any() else body, 1].mean(1), H)
            for _, _, ok, text in trot_rows(c["trot"]):
                row("ok" if ok else "warn", name, text)
        dt = np.diff(times)
        for leg, ix in paws.items():
            if not len(ix):
                continue
            y = Xs[:, ix, 1].min(1)
            on = y < rest_low[leg] + TOUCH * H
            # slide: how fast the paw's points that are down in two keys in a row move over the ground between them
            # (a paw rolling off its toes lifts its heel, and those points are no longer down)
            sole = ix[P[ix, 1] < rest_low[leg] + 0.004 * H]   # the points the paw stands on
            # planted is the point's lowest over the clip, not where it stood at rest: a paw that floats a few mm in
            # the mesh is set down on the ground, and on the way down it is still in the air at its rest height
            down = Xs[:, sole, 1] < Xs[:, sole, 1].min(0) + RESTING * H
            sl = []
            for k in range(min(falls, len(times)) - 1):        # a dead animal's feet may be dragged once it is down
                both = down[k] & down[k + 1]
                if both.any():
                    d = Xs[k + 1, sole[both]][:, [0, 2]] - Xs[k, sole[both]][:, [0, 2]]
                    sl.append(float(np.linalg.norm(d, axis=1).mean() / dt[k] * 100))
            sl = np.array(sl)
            f = {"contact_share": round(float(on[:-1].mean()), 3), "lift_cm": round(float((y.max() - rest_low[leg]) * 100), 2),
                 "slide_cm_s_p90": round(float(np.percentile(sl, 90)), 2) if len(sl) else None,
                 "slide_cm_s_max": round(float(sl.max()), 2) if len(sl) else None, "slide_keys": len(sl)}
            c["feet"][leg] = f
            if moving:
                if f["contact_share"] < MOVES.get(move, {"down": 0.2})["down"]:
                    row("FAIL", name, f"{leg} touches the ground in only {f['contact_share']:.0%} of the cycle")
                elif f["slide_cm_s_p90"] is not None and f["slide_cm_s_p90"] > SLIDE_CM_S:
                    row("FAIL", name, f"{leg} slides {f['slide_cm_s_p90']:.1f} cm/s while planted (90th percentile)")
                if f["lift_cm"] < 0.02 * H * 100:
                    row("warn", name, f"{leg} lifts only {f['lift_cm']:.1f} cm")
            elif not feet_kept(f, move, False):
                row("warn", name, f"{leg} leaves or slides on the ground in {'a standing clip' if move not in MOVES else 'the ' + move} "
                                   f"(down {f['contact_share']:.0%}, slide up to {f['slide_cm_s_max']} cm/s)")
        Xw = Xs[:, first]
        Ls = np.linalg.norm(Xw[:, edges[:, 0]] - Xw[:, edges[:, 1]], axis=2) / np.maximum(L0, 1e-9)
        nf = np.cross(Xw[:, T[:, 1]] - Xw[:, T[:, 0]], Xw[:, T[:, 2]] - Xw[:, T[:, 0]])
        # a triangle turns over when its normal swings more than 120 degrees from where its bones turned it
        dirs = np.einsum("fti,ti->ft", nf, n0) / np.maximum(np.linalg.norm(nf, axis=2) * a0, 1e-12)
        flips = (dirs < -0.5) & big
        real = L0 > 0.01 * H   # edges under 1% of the height are slivers: any change is a large ratio of nothing
        c["stretch_max"] = round(float(Ls[:, real].max()), 3)
        c["squash_min"] = round(float(Ls[:, real].min()), 3)
        worst = int(np.argmax(Ls[:, real].max(0)))
        c["stretch_at"] = str(dom[first[edges[real][worst, 0]]])
        c["turned_over_max"] = int(flips.sum(1).max())
        bad, wide, thin, when = G.ruined(V, T, Xw, H)
        c["ruined"] = len(bad)
        c["triangle_stretch_max"], c["triangle_squash_min"] = round(float(wide.max()), 3), round(float(thin.min()), 3)
        t = int(np.maximum(np.log(np.maximum(wide, 1e-9)), -np.log(np.maximum(thin, 1e-9))).argmax())
        held = np.zeros(len(pl.joints))
        np.add.at(held, pl.Jn[first[T[t]]], pl.Wt[first[T[t]]])
        c["ruined_at"] = pl.names[pl.joints[held.argmax()]]
        c["ruined_time"] = round(float(times[when[t]]), 3)
        row("ok" if c["stretch_max"] < STRETCH else "warn", name, f"edges stretch up to {c['stretch_max']:.2f}x (at {c['stretch_at']}), shrink to {c['squash_min']:.2f}x")
        row("ok" if not c["ruined"] else "warn", name, ruined_words(c))
        row("ok" if c["turned_over_max"] == 0 else "warn", name, f"{c['turned_over_max']} triangles turned over at worst")
        clips[name] = c
    fails = sum(r["status"] == "FAIL" for r in rows)
    return {"file": Path(path).name, "height_m": round(H, 4), "rows": rows, "clips": clips,
            "joints_outside": out_names, "fails": fails}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("glb", type=Path)
    ap.add_argument("--report", type=Path)
    a = ap.parse_args(argv)
    rep = check(a.glb)
    for r in rep["rows"]:
        print(f"  {r['status']:<5} [{r['tag']}] {r['text']}")
    if a.report:
        a.report.write_text(json.dumps(rep, indent=1) + "\n")
    return 1 if rep["fails"] else 0


if __name__ == "__main__":
    sys.exit(main())
