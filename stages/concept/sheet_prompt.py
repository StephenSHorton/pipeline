"""The words for the four-view sheet (docs/generator.md section 8). No model here.

Ported by reading and re-writing:
  pipeline-legacy:scripts/flat2d/pose.py      sheet_prompt, sheet_views, SHEET_* wording, word lists, pose_for
  pipeline-legacy:scripts/flat2d/optional.py  PHOTO_LEAD
  pipeline-legacy:scripts/projects.py         styled_prompt (text only: no palette, decisions.md D18)

Changes from legacy: the ground is a neutral grey named in words (never magenta); the creature pose is chosen from
the words, a figure's when the asset's kind is character (decisions.md D73; legacy read an intent record); from words a creature's panels too are asked for as square-on elevations, from a picture legacy's wording is
kept (decisions.md D63); a prop's say which way its front points, its words come before the brief, and the brief's clauses about living things are left out (generator.md section 8).
"""
from __future__ import annotations

import re

# Panel order on every sheet, row by row in the 2 x 2 grid: front (top left), right (top right), back (bottom left),
# left (bottom right). "right" is the subject's own right side toward the camera: its front points to the RIGHT edge
# of the picture.
PANELS = ("front", "right", "back", "left")

# ---------------------------------------------------------------- the creature pose, from the words

AVIAN = ("bird", "chicken", "hen", "rooster", "cockerel", "chick", "duck", "duckling", "goose", "swan", "turkey",
         "owl", "parrot", "pigeon", "dove", "crow", "raven", "seagull", "gull", "penguin", "ostrich", "emu",
         "peacock", "eagle", "hawk", "falcon", "sparrow", "robin", "flamingo", "heron", "stork", "pheasant",
         "quail", "dodo", "kiwi", "vulture")
QUADRUPED = ("horse", "pony", "foal", "cow", "bull", "calf", "ox", "cattle", "dog", "puppy", "hound", "wolf", "fox",
             "cat", "kitten", "lion", "tiger", "leopard", "panther", "pig", "piglet", "boar", "hog", "sheep", "lamb",
             "ram", "goat", "deer", "stag", "elk", "moose", "reindeer", "donkey", "mule", "camel", "llama", "alpaca",
             "rabbit", "bunny", "hare", "mouse", "rat", "bear", "elephant", "giraffe", "zebra", "rhino", "hippo",
             "buffalo", "bison", "yak", "raccoon", "badger", "otter", "squirrel", "hedgehog", "lizard", "crocodile",
             "alligator", "dinosaur", "triceratops")
# A creature word next to one of these is a thing, not the creature ("a chicken drumstick", "a farmer's hat").
PROP = ("hat", "cap", "helmet", "mask", "costume", "saddle", "drumstick", "nugget", "egg", "feather", "skull",
        "bone", "statue", "figurine", "plush", "sign", "logo", "icon", "collar", "leash", "bowl", "kennel",
        "coop", "barn", "cage", "trophy", "toy", "badge", "emblem", "weathervane", "cart", "wagon", "trough", "shed",
        "stable", "hutch", "feeder", "trailer", "bell", "house")
# What else a set's brief may call living things by; for a thing those clauses are left out (look_for).
LIVING = ("animal", "creature", "livestock", "poultry", "wildlife", "beast", "pet", "monster", "people", "person",
          "villager", "farmer", "character")
SHADES = ("white", "black", "grey", "gray", "red", "brown", "blue", "green", "yellow", "orange", "pink", "gold",
          "egg")  # "dove grey", "robin egg blue": a colour, not a creature

_WORD = re.compile(r"[a-z]+")


def _words(text: str | None) -> list[str]:
    out = []
    for w in _WORD.findall((text or "").lower()):
        out.append(w)
        if len(w) > 3 and w.endswith("s"):  # plurals: "chickens", "horses"
            out.append(w[:-1])
            if w.endswith("es"):
                out.append(w[:-2])
    return out


def pose_for(words: str | None) -> str | None:
    """'avian', 'quadruped' or None (a prop, drawn floating). A prop word beside a creature word wins."""
    found = set(_words(words))
    if not re.search(r"\bfeather\b", str(words or "").lower()):
        found.discard("feather")  # "a hen with cream feathers" is a hen; "a chicken feather" is a feather
    if found & set(PROP):
        return None
    if found & set(AVIAN):
        return "avian"
    if found & set(QUADRUPED):
        return "quadruped"
    return None


# ---------------------------------------------------------------- the ground colour, in words

def parse_hex(text: str) -> tuple[int, int, int]:
    t = str(text or "").strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", t):
        raise ValueError(f"background must be a colour like #C8C8C8, got {text!r}")
    return int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16)


GREY_SPREAD = 8  # most a channel may differ from another and still be a neutral grey
DARKEST = 112  # a ground darker than this hides dark subjects and their shadows


def ground_words(background: str) -> str:
    """'light grey #C8C8C8' or 'mid grey #8C8C8C'. ValueError for a colour or a dark ground (generator.md 7.3:
    light neutral grey, mid grey for light subjects, never a colour, never dark)."""
    rgb = parse_hex(background)
    if max(rgb) - min(rgb) > GREY_SPREAD:
        raise ValueError(f"background must be a neutral grey (equal red, green and blue), got {background}")
    if min(rgb) < DARKEST:
        raise ValueError(f"background {background} is too dark: use a light or mid grey (#8C8C8C or lighter)")
    name = "light grey" if sum(rgb) / 3 >= 180 else "mid grey"
    return f"{name} #{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


# ---------------------------------------------------------------- the four-view sheet

SHEET_POSE = {
    "figure": ("Standing upright on two straight legs, feet flat and a little apart, both arms straight, held a little away from "
               "the body, eye level, neutral relaxed rest pose, no motion."),
    "avian": ("Standing upright on both legs, both legs straight down and visible, feet flat and slightly apart, "
              "wings folded against the body, mouth closed, eye level, neutral relaxed rest pose, no motion."),
    "quadruped": ("Standing square on all four legs, every leg straight and visible, feet flat, mouth closed, "
                  "eye level, neutral relaxed rest pose, no motion."),
}
# A turned head on a side view cannot be built: no one camera sees it (legacy found its face landing on the pig's
# shoulders). Asked for on every creature sheet.
SHEET_HEAD = ("The head points straight along the body in every view, never turned toward the viewer: in the two side "
              "views it is a strict profile, only the near eye and the near ear visible.")
# A figure asked for as a thing ("its front pointing at the RIGHT edge") came with both sides facing left and turned to the viewer
# (decisions.md D73). It has a nose and toes to point with, and no tail.
FIGURE_HEAD = ("The head points straight ahead over the toes in every view, never turned toward the viewer: in the two side "
               "views it is a strict profile, only the near eye and the near ear visible.")
FIGURE_SQUARE = ("Every view is seen square-on from eye level with no perspective: in a side view the body lies flat along the picture, "
                 "the near arm and the near leg hide the far ones, and neither the chest nor the back can be seen; never a three-quarter view.")
SHEET_TAIL = ("Exactly four views, no more, one in each quarter of the picture, each whole and separate, the same "
              "size, with wide empty gaps between them. {ground} background with no gradient, no "
              "vignette and no floor. Flat even lighting, every view lit the same, no highlights and no shading. No "
              "shadow, no text, no labels, no borders.")
# "Turned to face RIGHT" alone drew creatures' sides as three-quarter views: 10 of 12 horse sides over six seeds, and 0 of
# 12 with this and the elevations of sheet_views (decisions.md D63).
SHEET_SQUARE = ("Every view is seen square-on from eye level with no perspective: in a side view the body lies flat along the "
                "picture, the near side hides the far side, and neither the chest nor the rump can be seen; never a "
                "three-quarter view.")
CELLS = (" (top left)", " (top right)", " (bottom left)", " (bottom right)")


def sheet_views(kind: str | None, picture: bool = False) -> dict[str, str]:
    """What each panel shows, as square-on elevations. A creature's side panels keep the part of legacy's wording that
    made the two profiles face opposite ways ("turned to face RIGHT, its head at the right and its tail at the left", its
    comment on SHEET_WHERE); a prop's say which way its front points (generator.md section 8). From a picture another model
    draws, and there "elevation" made things worse (five hens on the same seeds: backs seen from above in two, both sides
    facing one way in all five and not in three), so it keeps legacy's words."""
    if kind == "figure" and not picture:
        side = ("straight side elevation of its {0} side in strict profile, the whole figure turned to face {1}, its nose and its toes "
                "at the {0} edge and its back at the {2}")
        return {"front": "straight front elevation, facing the viewer",
                "right": side.format("right", "RIGHT", "left"),
                "back": "straight back elevation, facing away from the viewer",
                "left": side.format("left", "LEFT", "right")}
    if kind and picture:
        return {"front": "front, facing the viewer",
                "right": "the creature turned to face RIGHT, its head at the right and its tail at the left",
                "back": "back, facing away from the viewer",
                "left": "the creature turned to face LEFT, its head at the left and its tail at the right"}
    if kind:
        side = ("straight side elevation of its {0} side in strict profile, the whole creature turned to face {1}, its head "
                "at the {0} edge and its tail at the {2}")
        return {"front": "straight front elevation, facing the viewer",
                "right": side.format("right", "RIGHT", "left"),
                "back": "straight back elevation, facing away from the viewer",
                "left": side.format("left", "LEFT", "right")}
    return {"front": "straight front elevation, facing the viewer",
            "right": "straight side elevation of its right side, its front pointing at the RIGHT edge of the picture",
            "back": "straight back elevation, facing away from the viewer",
            "left": "straight side elevation of its left side, its front pointing at the LEFT edge of the picture"}


def sheet_prompt(text: str, kind: str | None, background: str, look: str = "", picture: bool = False) -> str:
    """One picture holding four orthographic views of the subject in PANELS order, row by row in a 2 x 2 grid, on a
    plain neutral grey ground. kind is pose_for's answer (the pose clause) or None (a thing). look is said
    right after the words."""
    if kind == "figure" and picture:
        kind = None  # another model draws there, and only a thing's words were tried
    v = sheet_views(kind, picture)
    listing = " ".join(f"View {i + 1}{CELLS[i]}: {v[pid]}." for i, pid in enumerate(PANELS))
    if kind == "figure":
        head = ("Orthographic model sheet in a 2 by 2 grid, read row by row, the same figure turning in place by a quarter turn, "
                "four flat full-body elevations.")
        same = ("The two side views are mirror images of each other and face in opposite directions. " + FIGURE_SQUARE + " "
                + SHEET_POSE[kind] + " " + FIGURE_HEAD)
    elif kind:
        head = ("Character turnaround sheet in a 2 by 2 grid, read row by row, the same creature turning in place, "
                "four orthographic full-body views." if picture else
                "Orthographic model sheet in a 2 by 2 grid, read row by row, the same creature turning in place by a "
                "quarter turn, four flat full-body elevations.")
        same = ("The two side views are mirror images of each other and face in opposite directions. "
                + ("" if picture else SHEET_SQUARE + " ") + SHEET_POSE[kind] + " " + SHEET_HEAD)
    else:
        # "Turned so its front points to the right" drew both sides of a cart as three-quarter views. Asked for as
        # elevations, seen square-on, both seeds tried gave straight sides.
        head = ("Orthographic model sheet in a 2 by 2 grid, read row by row, the same single object turning in place "
                "by a quarter turn, four flat elevations.")
        same = ("One object in each view, the same size, proportions and colours. Every view is seen square-on from eye "
                "level with no perspective: in a side view the near side hides the far side, and neither the front nor "
                "the back can be seen; never a three-quarter view.")
    words = " ".join((text or "").split()).rstrip(".")
    return " ".join([words + "."] + ([look] if look else []) + [head, listing, same, SHEET_TAIL.format(
        ground=("Plain flat uniform " if kind else "Each view is cut out on one solid ") + ground_words(background))])


# The picture route's lead (Qwen-Image-Edit-2511): the picture is a reference, never a view. A photo's writing
# came back as garbled labels under every view in legacy's first photo draw, so the lead names it to leave behind.
PHOTO_LEAD = ("Redraw the subject of this picture as a clean game-asset turnaround: the same subject with the same "
              "shape, parts, markings and colours, without the picture's background, lighting or grain, and without "
              "any writing, signature, watermark, frame or border that is in the picture. ")
NO_WORDS = "the subject of the picture"


def look_for(brief: str | None, kind: str | None) -> tuple[str, list[str]]:
    """(the brief to draw from, the clauses left out). A brief often says what the set holds ("Farmyard animals, chalky
    whites and barn reds, worn by weather"), and Qwen-Image draws that too: a milk cart from words came back twice as a
    cart with a cow in it. So when the subject is a thing, the clauses that name living things are left out."""
    brief = " ".join(str(brief or "").split())
    if kind and kind != "figure" or not brief:
        return brief, []
    living = set(AVIAN) | set(QUADRUPED) | set(LIVING)
    keep, out = [], []
    for clause in re.split(r"(?<=[,;.])\s+", brief):
        w = _WORD.findall(clause.lower())
        names = any(set(_words(x)) & living and (i + 1 == len(w) or w[i + 1] not in SHADES) for i, x in enumerate(w))
        (out if names else keep).append(clause)
    return " ".join(keep).rstrip(" ,;."), [c.rstrip(" ,;.") for c in out]


def styled(brief: str | None, text: str) -> str:
    """The set's brief ahead of the words, so every drawing in a set shares one look. Text only (D18)."""
    text = " ".join(str(text or "").split())
    brief = " ".join(str(brief or "").split()).rstrip(".")
    return f"Style: {brief}. {text}".strip() if brief else text


def is_figure(words: str | None) -> bool:
    """Asked of an asset of the kind character (stages/common/kinds.py): is it drawn as an upright figure? Not when it is itself an
    animal ("a chicken knight", "a horse skeleton"); one it only holds or has with it ("a farmer holding a chicken") does not count."""
    return pose_for(re.split(r"\b(?:holding|carrying|with|beside|wearing)\b", str(words or "").lower())[0]) is None


def full_prompt(words: str | None, brief: str | None, background: str, picture: bool, character: bool = False) -> tuple[str, str | None]:
    """(prompt, kind: 'avian', 'quadruped', 'figure' or None). character: the asset's kind is character. With a picture and no
    words the subject is "the subject of the picture" (legacy's fallback when no vision model could name it)."""
    text = " ".join(str(words or "").split())
    if not text:
        if not picture:
            raise ValueError("nothing to draw from: no words and no picture")
        text = NO_WORDS
    kind = "figure" if character and is_figure(text) else pose_for(text)
    look = look_for(brief, kind)[0]
    if kind and kind != "figure":
        body = styled(look, sheet_prompt(text, kind, background, picture=picture))
    else:  # a thing or a figure: what it is comes first (the cart's four views agreed best that way round)
        body = sheet_prompt(text, kind, background, styled(look, "") if look else "", picture=picture and kind == "figure")
    return (PHOTO_LEAD + body if picture else body), kind
