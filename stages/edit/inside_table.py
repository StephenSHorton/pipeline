"""The inside parts of each body plan. No number here is a length: each is a place along or round a line of the body, or a
share of the way from that line to the skin.

Lines: B trunk (0 at the hip joints, 1 at the shoulder joints), N neck (0 chest, 1 skull), K head (0 its joint, 1 the nose),
Q tail (0, 1, 2... its bones), and per side S shoulder blade, H upper fore leg, R forearm, C fore foot, U fore toe, F thigh,
T shin, M hind foot, V hind toe (0 the bone's upper joint, 1 its lower).
Degrees go round a line: trunk, neck, head and tail from the top, legs from the front; 90 is outward, 180 the belly, the throat
or the back of the leg, 270 (or -90) inward.
The head is written with its eyes at EYE; the maker finds the painted eyes and slides the head's places so that they agree.

Where the muscles start and end follows open dissection guides: Cuyer, Artistic Anatomy of Animals (gutenberg.org/ebooks/38315)
and Bradley, A Guide to the Dissection of the Dog (archive.org/details/guidetodissectio00braduoft), both public domain, and
the NC State and University of Minnesota dog dissection guides (pressbooks). Widths and depths are picks."""
from __future__ import annotations


EYE = (.36, 50)             # along the head and round it


def _row(name, region, kind, at, material="flesh", tile=None, side=True, cols=4, dome=.5, bind=None, ends=(0., 1.), needs=None, dive=None, last=False, **k):
    return dict(name=name, region=region, kind=kind, at=at, material=material, tile=tile or material, side=side, cols=cols, dome=dome, bind=bind,
                ends=ends, needs=needs, last=last, dive=(.05 if material == "flesh" else 0.) if dive is None else dive, **k)


def belly(name, region, path, tile="flesh_a", cols=4, **k):
    """a muscle along a path: each place (line, along, degrees, half its width in degrees, thickness, depth)"""
    return _row(name, region, "strap", [((f, a, d - w), (f, a, d + w), t, z) for f, a, d, w, t, z in path], tile=tile, cols=cols, **k)


def sheet(name, region, path, tile="flesh_c", cols=5, **k):
    """a broad muscle: each place is a line from one spot to another (spot, spot, thickness, depth)"""
    return _row(name, region, "strap", path, tile=tile, cols=cols, **{"ends": (.07, .93), **k})


def cord(name, region, path, **k):
    return belly(name, region, path, material="tendon", tile="tendon", cols=3, dome=.55, **{"dive": .08, **k})


def bone(name, region, path, tile="bone", cols=5, **k):
    return _row(name, region, "rod", path, material="bone", tile=tile, cols=cols, **k)


def cuff(name, region, upper, lower, a=.50, b=.62):
    """what holds a joint: a short sleeve of tendon from one bone's end over the next one's"""
    return _row(name, region, "rod", [(upper, .88, 0, 0, a), (upper, .97, 0, 0, b), (lower, .03, 0, 0, b), (lower, .12, 0, 0, a)],
                material="tendon", tile="tendon", cols=6)


def barrel(name, region, line, at, degs=8, **k):
    k.setdefault("ends", (.12, .88) if k.get("tile", "").startswith("flesh") else (0., 1.))
    return _row(name, region, "shell", at, line=line, degs=[i * 360 / degs for i in range(degs)] if isinstance(degs, int) else degs,
                side=k.pop("side", False), **k)


# ---------------------------------------------------------------- the same on every four-legged animal
TRUNK = [
    sheet("latissimus", "body", [(("B", .10, 26), ("B", .76, 20), .05, .03), (("B", .26, 48), ("B", .82, 44), .09, .01),
                                  (("B", .50, 74), ("B", .88, 66), .12, .01), (("B", .70, 100), ("B", .92, 86), .11, .05),
                                  (("H", .50, 155), ("H", .20, 155), .10, .32)], "flesh_b"),
    sheet("trapezius_back", "body", [(("B", .50, 4), ("B", .98, 4), .04, 0), (("B", .70, 26), ("B", .98, 20), .06, 0),
                                      (("S", .34, 150), ("S", .10, 90), .08, .02)], "flesh_c", 4),
    sheet("back_long", "body", [(("B", -.74, 4), ("B", -.74, 18), .06, .06), (("B", -.36, 4), ("B", -.36, 32), .10, .01), (("B", .12, 3), ("B", .12, 32), .12, 0),
                                 (("B", .48, 3), ("B", .48, 28), .12, .01), (("B", .84, 3), ("B", .84, 22), .08, .04)], "flesh_a", 4),
    sheet("belly_wall", "body", [(("B", .02, 44), ("B", -.05, 164), .05, .02), (("B", .22, 42), ("B", .18, 165), .08, .01),
                                  (("B", .44, 66), ("B", .42, 165), .09, .01), (("B", .62, 92), ("B", .64, 164), .08, .02),
                                  (("B", .74, 112), ("B", .80, 158), .05, .04)], "flesh_c", 5, dome=.35),
    belly("belly_strap", "body", [("B", -.10, 173, 6, .04, .02), ("B", .24, 172, 8, .07, .01), ("B", .55, 172, 8, .07, .01),
                                   ("B", .80, 173, 6, .04, .02)], "flesh_a", 3),
    sheet("chest_deep", "body", [(("B", .62, 176), ("B", 1.0, 176), .08, .02), (("B", .72, 152), ("B", 1.0, 152), .14, .01),
                                  (("B", .80, 130), ("B", 1.0, 130), .13, .03), (("B", .84, 110), ("B", .98, 110), .10, .14)], "flesh_a", 4, ends=(.2, .93)),
    sheet("chest_front", "body", [(("N", .10, 180), ("N", -.52, 180), .12, .01), (("N", .06, 152), ("N", -.50, 150), .16, .0),
                                   (("H", .34, 34), ("H", .84, 14), .12, .08)], "flesh_c", 5, ends=(.12, .94), dome=.3),
    *[belly(f"rib_slip_{i + 1}", "body", [("B", .58 + .08 * i, 130 - 3 * i, 9, .07, .01), ("B", .645 + .075 * i, 112 - 3 * i, 11, .09, .01),
                                           ("B", .74 + .055 * i, 92, 9, .06, .08)], "flesh_a", 3) for i in range(3)],
    barrel("ribcage", "body", "B", [(a, [c, c, c, c, .84 * c, .76 * c, .84 * c, c, c, c]) for a, c in ((.36, .60), (.50, .74), (.66, .76), (.82, .72), (.96, .58), (1.06, .36))], 10, material="bone",
           tile="ribs", bind="line"),
    barrel("gut", "body", "B", [(.04, .54), (.14, .70), (.28, .72), (.40, .62)], 8, tile="gut"),
    barrel("pelvis_core", "body", "B", [(-.72, .24), (-.55, .50), (-.30, .70), (-.05, .74), (.12, .56)], 8, tile="flesh_b", ends=(.12, 1.)),
    bone("spine", "body", [("B", -.50, 0, .44, .26), ("B", .10, 0, .62, .34), ("B", .50, 0, .66, .40), ("B", .74, 0, .50, .34), ("B", .94, 0, .24, .30),
                            ("N", .05, 0, .16, .24)], "spine", 4, side=False, bind="line"),
    bone("pelvis", "body", [("B", .22, 38, .72, (.5, .3)), ("B", .02, 56, .52, (.3, .4)), ("B", -.55, 88, .32, (.4, .3))], bind="hips"),
]
NECK = [
    belly("neck_top", "neck", [("K", -.12, 28, 24, .16, .04), ("N", .80, 29, 28, .24, .01), ("N", .40, 29, 28, .28, .0), ("N", -.02, 24, 20, .12, .04)],
          "flesh_b", dive=.14),
    belly("neck_side", "neck", [("K", -.06, 76, 16, .12, .06), ("N", .64, 74, 16, .20, .02), ("N", .20, 72, 18, .18, .01), ("S", .50, 40, -16, .10, .08)],
          "flesh_c", 3, dive=.14),
    belly("arm_to_head", "neck", [("K", -.04, 106, 16, .14, .05), ("N", .64, 107, 17, .24, .01), ("N", .22, 106, 21, .22, 0), ("S", .92, 20, -30, .20, .02),
                                  ("H", .34, 20, -28, .20, .02), ("H", .80, 12, -14, .12, .10)], "flesh_a", dive=.12),
    belly("breast_to_head", "neck", [("K", .04, 138, 16, .12, .10), ("N", .62, 142, 17, .20, .02), ("N", .38, 150, 17, .20, .02), ("N", .16, 158, 16, .18, .01), ("N", -.10, 168, 9, .10, .03)],
          "flesh_b", dive=.12),
    barrel("neck_core", "neck", "N", [(-.10, .48), (.20, .66), (.60, .64), (.94, .44)], 8, tile="flesh_deep"),
    bone("neck_bones", "neck", [("N", .02, 0, .26, .26), ("N", .45, 0, .10, .28), ("N", .82, 0, .0, .22)], "spine", 4, side=False, bind="line"),
]
HEAD = [
    sheet("cheek", "head", [(("K", .56, 86), ("K", .02, 83), .14, .02), (("K", .52, 104), ("K", -.02, 104), .26, 0), (("K", .42, 124), ("K", .0, 126), .16, .03)],
          "flesh_a", 4, dome=.35, ends=(.05, .95)),
    sheet("temple", "head", [(("K", .25, 80), ("K", -.08, 82), .14, .02), (("K", .24, 56), ("K", -.24, 58), .24, 0), (("K", .12, 22), ("K", -.28, 24), .10, .03)],
          "flesh_b", 4, dome=.35, ends=(.05, .95)),
]


def _sk(top, brow, eye, cheek, low):
    return [low, cheek, eye, brow, top, top, brow, eye, cheek, low]


# the socket is drawn at .30 and .70 across the tile and .50 along it, so the corners round EYE take the places round that
SKULL = dict(degs=[-128, -98, -68, -32, -12, 12, 32, 68, 98, 128], material="bone", bind="head",
             uv=([0, .10, .21, .39, .46, .54, .61, .79, .90, 1], [0, .10, .22, .40, .60, .74, .88, 1]))
_SK = [(-.34, _sk(.62, .60, .50, .44, .36)), (-.20, _sk(.84, .80, .66, .56, .42)), (.02, _sk(.90, .88, .70, .62, .46)), (.26, _sk(.92, .96, .90, .80, .60)),
       (.46, _sk(.92, .95, .92, .84, .72)), (.64, _sk(.88, .86, .82, .82, .80)), (.84, _sk(.86, .84, .82, .82, .80)), (.97, _sk(.74, .74, .72, .72, .70))]
JAW = [_row("jaw", "head", "strap", [(("K", .08, 118), ("K", .08, 242), .20, .14), (("K", .40, 130), ("K", .40, 230), .24, .06),
                                     (("K", .70, 136), ("K", .70, 224), .28, .03), (("K", .95, 146), ("K", .95, 214), .24, .08)],
            material="bone", tile="jaw", side=False, cols=4, dome=.0, bind="jaw", needs="jaw", last=True)]
TAIL = [
    barrel("tail_flesh", "tail", "Q", [(-.8, .22), (-.35, .40), (.1, .68), (.8, .66), (1.8, .54), (2.7, .38)], 6, tile="flesh_b", needs="tail_1", ends=(.13, .98)),
    belly("tail_lift", "tail", [("B", -.20, 22, 16, .10, .03), ("B", -.60, 24, 20, .16, .02), ("Q", .15, 34, 30, .24, .01), ("Q", 1.0, 36, 30, .20, .02), ("Q", 1.7, 36, 20, .10, .06)],
          "flesh_c", needs="tail_1"),
    barrel("tail_bones", "tail", "Q", [(.05, .26), (1.5, .20), (2.6, .18), (3.4, .14)], 4, material="bone", tile="spine", needs="tail_1", bind="line"),
]
FORE = [
    belly("blade_front", "front_upper", [("S", .04, 50, 36, .12, .05), ("S", .40, 42, 44, .26, .02), ("S", .78, 44, 40, .24, .03), ("H", .06, 62, 14, .10, .14)], "flesh_b"),
    belly("blade_back", "front_upper", [("S", .04, 126, 36, .12, .05), ("S", .40, 130, 42, .24, .02), ("S", .80, 126, 36, .22, .05), ("H", .08, 104, 14, .10, .14)], "flesh_a"),
    belly("shoulder_cap", "front_upper", [("S", .52, 96, 14, .10, .0), ("S", .88, 92, 26, .20, 0), ("H", .16, 84, 28, .20, 0), ("H", .52, 70, 12, .10, .10)], "flesh_c"),
    belly("arm_back_long", "front_upper", [("S", .62, 158, 18, .12, .06), ("H", .06, 158, 34, .34, .01), ("H", .42, 166, 36, .38, .0), ("H", .78, 172, 28, .28, .02),
                                           ("R", .0, 180, 12, .12, .06)], "flesh_b", ends=(0., .92)),
    belly("arm_back_side", "front_upper", [("H", .10, 116, 16, .12, .03), ("H", .42, 118, 30, .28, .0), ("H", .78, 124, 26, .22, .0), ("R", .0, 142, 12, .10, .06)], "flesh_a"),
    belly("arm_front", "front_upper", [("H", .20, 24, 18, .14, .16), ("H", .56, 26, 32, .28, .04), ("H", .88, 24, 24, .20, .04), ("R", .14, -30, 14, .10, .14)], "flesh_c"),
    barrel("arm_core", "front_upper", "H", [(-.10, .44), (.20, .56), (.60, .60), (1.06, .50)], 6, tile="flesh_deep", side=True),
    _row("shoulder_blade", "front_upper", "strap", [(("S", .02, 40), ("S", .02, 140), .06, .40), (("S", .45, 40), ("S", .45, 140), .07, .38),
                                                    (("S", .95, 50), ("S", .95, 130), .14, .42)], material="bone", tile="bone", dome=.0, bind="side:front_shoulder"),
    bone("upper_arm_bone", "front_upper", [("H", .02, 0, 0, .34), ("H", .22, 0, 0, .22), ("H", .76, 0, 0, .22), ("H", 1.0, 0, 0, .34)]),
    cuff("elbow", "front_upper", "H", "R", .36, .46),
    belly("forearm_front", "front_lower", [("R", -.03, 52, 28, .16, .04), ("R", .20, 46, 48, .40, .0), ("R", .42, 34, 46, .36, .0), ("R", .70, 14, 26, .20, .03)], "flesh_a"),
    belly("forearm_back", "front_lower", [("R", .0, 150, 28, .14, .06), ("R", .20, 150, 46, .40, .0), ("R", .42, 158, 44, .36, .0), ("R", .72, 174, 26, .20, .03)], "flesh_b"),
    belly("forearm_inner", "front_lower", [("R", .12, 262, 26, .16, .06), ("R", .28, 262, 44, .34, .0), ("R", .48, 256, 42, .28, .0), ("R", .74, 236, 20, .16, .05)], "flesh_c"),
    barrel("forearm_core", "front_lower", "R", [(-.02, .46), (.22, .58), (.55, .58), (.86, .36)], 6, tile="flesh_deep", side=True),
    bone("forearm_bone", "front_lower", [("R", .0, 0, 0, .38), ("R", .20, 0, 0, .34), ("R", .74, 0, 0, .42), ("R", 1.0, 0, 0, .52)]),
]
HIND = [
    sheet("rump", "back_upper", [(("B", .28, 34), ("B", .26, 66), .10, .02), (("B", .12, 30), ("B", .10, 88), .24, .0), (("B", -.36, 36), ("F", .0, 62), .26, .0),
                                 (("F", .22, 136), ("F", .22, 70), .12, .10)], "flesh_b", 4),
    belly("rump_back", "back_upper", [("F", -.36, 142, 24, .10, .03), ("F", -.14, 136, 30, .22, .0), ("F", .20, 118, 20, .12, .03)], "flesh_c"),
    sheet("thigh_front_strap", "back_upper", [(("B", .30, 58), ("B", .02, 58), .10, .05), (("F", .20, 20), ("F", .20, 84), .20, .0), (("F", .58, 24), ("F", .58, 80), .18, .0),
                                              (("F", .96, 30), ("F", .96, 62), .10, .02)], "flesh_c", 4),
    belly("thigh_front", "back_upper", [("F", .10, 26, 26, .16, .05), ("F", .42, 14, 40, .36, .01), ("F", .76, 14, 40, .34, .0), ("F", 1.0, 6, 26, .20, .02), ("T", .14, 0, 14, .10, .05)], "flesh_a"),
    belly("thigh_side", "back_upper", [("F", -.22, 138, 18, .12, .03), ("F", .26, 122, 42, .30, .0), ("F", .62, 114, 42, .30, .0), ("F", .96, 108, 38, .22, .0), ("T", .26, 90, 26, .10, .02)], "flesh_b", 5),
    belly("thigh_back", "back_upper", [("F", -.24, 176, 26, .14, .02), ("F", .20, 180, 30, .30, .0), ("F", .42, 182, 28, .34, .0), ("F", .70, 180, 28, .34, .0), ("T", .02, 192, 22, .20, .04), ("T", .26, 226, 16, .10, .06)], "flesh_a"),
    belly("thigh_back_inner", "back_upper", [("F", -.20, 222, 22, .14, .05), ("F", .30, 224, 26, .28, .01), ("F", .72, 222, 24, .26, .0), ("T", .06, 238, 18, .12, .06)], "flesh_b"),
    belly("thigh_inner", "back_upper", [("F", .20, 250, 26, .20, .10), ("F", .55, 250, 40, .30, .0), ("F", .92, 256, 38, .22, .0), ("T", .22, 270, 24, .10, .04)], "flesh_c"),
    barrel("thigh_core", "back_upper", "F", [(-.06, .46), (.25, .60), (.70, .60), (1.10, .56)], 6, tile="flesh_deep", side=True),
    bone("kneecap", "back_upper", [("F", .90, 8, .50, .16), ("F", 1.0, 8, .56, .24), ("F", 1.10, 8, .50, .16)], cols=4),
    bone("thigh_bone", "back_upper", [("F", .0, 0, 0, .30), ("F", .18, 0, 0, .19), ("F", .78, 0, 0, .22), ("F", 1.0, 0, 0, .38)]),
    cuff("knee", "back_upper", "F", "T", .36, .46),
    belly("calf", "back_lower", [("T", .02, 164, 28, .14, .08), ("T", .18, 164, 46, .42, .0), ("T", .38, 170, 44, .38, .0), ("T", .62, 180, 22, .20, .03)], "flesh_b"),
    belly("shin_front", "back_lower", [("T", .06, 34, 22, .14, .05), ("T", .24, 40, 44, .34, .0), ("T", .48, 30, 38, .28, .0), ("T", .74, 10, 20, .16, .04)], "flesh_a"),
    belly("shin_inner", "back_lower", [("T", .10, 270, 26, .14, .05), ("T", .28, 276, 40, .26, .0), ("T", .52, 280, 34, .22, .01), ("T", .74, 300, 18, .14, .05)], "flesh_c"),
    cord("heel_cord", "back_lower", [("T", .56, 180, 18, .16, .02), ("T", .78, 180, 20, .20, .0), ("T", .94, 180, 24, .22, .0), ("M", .04, 180, 26, .20, .02), ("M", .16, 180, 24, .14, .06)]),
    barrel("shin_core", "back_lower", "T", [(-.02, .50), (.24, .60), (.55, .56), (.86, .36)], 6, tile="flesh_deep", side=True),
    bone("shin_bone", "back_lower", [("T", .0, 0, 0, .42), ("T", .22, 0, 0, .32), ("T", .76, 0, 0, .40), ("T", 1.0, 0, 0, .50)]),
]


def _feet(end, foot, toe, hoof):
    """below the wrist or hock: a foot bone, cords before and behind it, a little flesh, and toes or a hoof"""
    low = "R" if end == "front" else "T"
    r = f"{end}_lower"
    n = "fore" if end == "front" else "hind"
    out = [
        bone(f"{n}_foot_bone", r, [(foot, .0, 0, 0, .52), (foot, .22, 0, 0, .46), (foot, .76, 0, 0, .46), (foot, .98, 0, 0, .56)]),
        barrel(f"{n}_foot_core", r, foot, [(.12, .46), (.32, .56), (.68, .56), (.92, .46)], 6, material="tendon", tile="tendon", side=True),
        cuff("wrist" if end == "front" else "hock", r, low, foot),
        cord(f"{n}_front_cord", r, [(low, .66, 12, 22, .18, .03), (low, .84, 4, 24, .20, .0), (low, .96, 0, 26, .20, .0), (foot, .07, 0, 26, .20, .0),
                                    (foot, .46, 0, 26, .22, .02), (foot, .84, 0, 24, .18, .04)]),
        cord(f"{n}_back_cord", r, ([("R", .58, 176, 20, .16, .08), ("R", .80, 180, 24, .22, .06), ("R", .96, 180, 24, .20, .04)] if end == "front" else [])
             + [(foot, .10, 180, 26, .20, .04), (foot, .50, 180, 28, .24, .02), (foot, .90, 180, 24, .20, .05)]),
        belly(f"{n}_foot_side", r, [(foot, .08, 100, 24, .14, .06), (foot, .40, 104, 38, .26, .01), (foot, .80, 100, 22, .14, .05)], "flesh_b", 3),
        belly(f"{n}_foot_inner", r, [(foot, .08, 260, 24, .14, .06), (foot, .40, 256, 38, .26, .01), (foot, .80, 260, 22, .14, .05)], "flesh_b", 3),
    ]
    if hoof:
        out += [bone(f"{n}_pastern", r, [(foot, .92, 0, 0, .50), (toe, .20, 0, 0, .46), (toe, .50, 0, 0, .50)], bind=f"side:{end}_toe"),
                barrel(f"{n}_hoof", r, toe, [(.32, .80), (.58, .84), (.84, .76)], 6, material="horn", tile="horn", side=True)]
    else:
        for i, (d, o) in enumerate(((90, .52), (90, .18), (270, .18), (270, .52))):
            out.append(bone(f"{n}_toe_{i + 1}", r, [(foot, .88, d, o * .7, .34), (toe, .30, d, o, .44), (toe, .62, d, o, .40), (toe, .92, d, o, .22)],
                            cols=4, bind=f"side:{end}_toe"))
        out.append(belly(f"{n}_pad", r, [(toe, .05, 180, 40, .30, .02), (toe, .40, 180, 50, .34, .0), (toe, .74, 180, 40, .20, .02)], "flesh_deep", 4))
    return out


def _all(skull, hoof):
    return (TRUNK + NECK + HEAD + [barrel("skull", "head", "K", _SK, tile=skull, **SKULL)] + JAW + TAIL + FORE + HIND
            + _feet("front", "C", "U", hoof) + _feet("back", "M", "V", hoof))


PLANS = {"digitigrade": _all("skull_front", False), "unguligrade": _all("skull_side", True)}
