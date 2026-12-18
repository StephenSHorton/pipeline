"""The animal's own skeleton, built from body.read's joints. Every bone's rest turn is zero (Roblox asks for that,
and every clip is then plain turns from the animal's own standing pose); a bone is placed by its joint alone.

Names: root, hips, spine_1, spine_2, chest, neck_1, neck_2, head, jaw, ear_l/r, tail_1..4, and per leg
front_shoulder_l, front_upper_l, front_lower_l, front_foot_l, front_toe_l / back_thigh_l, back_shin_l, back_foot_l,
back_toe_l (and _r). "_l" is the animal's own left (+X). The parts a game looks for are plain words: hips, head,
tail_*, and front_*/back_* ending _l/_r.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from body import Body

LEG_BONES = {"front": ("upper", "lower", "foot", "toe"), "back": ("thigh", "shin", "foot", "toe")}
LEG_JOINTS = ("root", "knee", "ankle", "toe")  # where each of LEG_BONES starts; the toe bone ends at the leg's tip


@dataclass
class Skeleton:
    names: list
    parent: list
    pos: np.ndarray            # (J, 3) joint positions at rest
    tip: np.ndarray            # (J, 3) where each bone points at rest (its first child, or its own end)
    deform: np.ndarray         # (J,) bool: bones that move skin (root does not)
    legs: dict = field(default_factory=dict)   # leg -> [bone indices, root to toe]
    chains: dict = field(default_factory=dict)  # "tail", "ear_l", "ear_r", "neck", "spine" -> [bone indices]

    def ix(self, name: str) -> int:
        return self.names.index(name)

    def local_offsets(self) -> np.ndarray:
        return np.array([self.pos[j] - (self.pos[p] if p >= 0 else 0) for j, p in enumerate(self.parent)])

    def length(self, j: int) -> float:
        return float(np.linalg.norm(self.tip[j] - self.pos[j]))


def build(b: Body) -> Skeleton:
    J = b.joints
    names, parent, pos, end = [], [], [], {}

    def add(name, par, p, e=None):
        names.append(name)
        parent.append(names.index(par) if par else -1)
        pos.append(np.asarray(p, float))
        if e is not None:
            end[name] = np.asarray(e, float)

    add("root", None, J["root"])
    add("hips", "root", J["hips"])
    add("spine_1", "hips", J["spine_1"])
    add("spine_2", "spine_1", J["spine_2"])
    add("chest", "spine_2", J["chest"])
    add("neck_1", "chest", J["neck_1"])
    add("neck_2", "neck_1", J["neck_2"])
    add("head", "neck_2", J["head"], J["nose"])
    add("jaw", "head", J["jaw"], J["chin"])
    for s in ("l", "r"):
        if f"ear_{s}" in J:
            add(f"ear_{s}", "head", J[f"ear_{s}"], J[f"ear_{s}_tip"])
    tails = [k for k in ("tail_1", "tail_2", "tail_3", "tail_4") if k in J]
    for i, k in enumerate(tails):
        add(k, "hips" if i == 0 else tails[i - 1], J[k], J["tail_tip"] if i == len(tails) - 1 else None)
    legs = {}
    for leg, L in b.legs.items():
        end_, side = leg.split("_")
        par = "chest" if end_ == "front" else "hips"
        if end_ == "front":
            add(f"front_shoulder_{side}", "chest", J[f"front_shoulder_{side}"])
            par = f"front_shoulder_{side}"
        chain = []
        for bone, jn in zip(LEG_BONES[end_], LEG_JOINTS):
            nm = f"{end_}_{bone}_{side}"
            add(nm, par, L.joints[jn], L.joints["tip"] if bone == "toe" else None)
            chain.append(nm)
            par = nm
        legs[leg] = chain
    pos = np.array(pos)
    tip = pos.copy()
    for j, n in enumerate(names):
        kids = [c for c, p in enumerate(parent) if p == j]
        if n in end:
            tip[j] = end[n]
        elif kids:
            # the child on the bone's own line: the first one added (spine to spine, leg to leg)
            tip[j] = pos[kids[0]]
    sk = Skeleton(names=names, parent=parent, pos=pos, tip=tip, deform=np.array([n != "root" for n in names]))
    sk.legs = {leg: [sk.ix(n) for n in chain] for leg, chain in legs.items()}
    sk.chains = {"tail": [sk.ix(k) for k in tails], "neck": [sk.ix("neck_1"), sk.ix("neck_2"), sk.ix("head")],
                 "spine": [sk.ix(k) for k in ("hips", "spine_1", "spine_2", "chest")]}
    for s in ("l", "r"):
        if f"ear_{s}" in names:
            sk.chains[f"ear_{s}"] = [sk.ix(f"ear_{s}")]
    return sk
