"""The words for the four-view sheet (docs/generator.md section 8). No model here.

Ported by reading and re-writing:
  pipeline-legacy:scripts/flat2d/pose.py      sheet_prompt, sheet_views, SHEET_* wording, word lists, pose_for
  pipeline-legacy:scripts/flat2d/optional.py  PHOTO_LEAD
  pipeline-legacy:scripts/projects.py         styled_prompt (text only: no palette, decisions.md D18)

Changes from legacy: the ground is a neutral grey named in words (never magenta); the creature pose is chosen from
the words alone (legacy also read an intent record, which Pipeline does not have, so a humanoid pose is never
picked); a prop's side panels say which way its front points (generator.md section 8).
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
        "coop", "barn", "cage", "trophy", "toy", "badge", "emblem", "weathervane")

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
    "avian": ("Standing upright on both legs, both legs straight down and visible, feet flat and slightly apart, "
              "wings folded against the body, mouth closed, eye level, neutral relaxed rest pose, no motion."),
    "quadruped": ("Standing square on all four legs, every leg straight and visible, feet flat, mouth closed, "
                  "eye level, neutral relaxed rest pose, no motion."),
}
# A turned head on a side view cannot be built: no one camera sees it (legacy found its face landing on the pig's
# shoulders). Asked for on every creature sheet.
SHEET_HEAD = ("The head points straight along the body in every view, never turned toward the viewer: in the two side "
              "views it is a strict profile, only the near eye and the near ear visible.")
SHEET_FLOAT = "The object floats in the air in every view, upright, not standing on anything."
SHEET_TAIL = ("Exactly four views, no more, one in each quarter of the picture, each whole and separate, the same "
              "size, with wide empty gaps between them. Plain flat uniform {ground} background with no gradient, no "
              "vignette and no floor. Flat even lighting, every view lit the same, no highlights and no shading. No "
              "shadow, no text, no labels, no borders.")
CELLS = (" (top left)", " (top right)", " (bottom left)", " (bottom right)")


def sheet_views(kind: str | None) -> dict[str, str]:
    """What each panel shows. Legacy's creature wording ("turned to face RIGHT, its head at the right and its tail
    at the left") is the one that made the two profiles face opposite ways (its comment on SHEET_WHERE), so it is
    kept for creatures; a prop's side panels say which way its front points (generator.md section 8)."""
    if kind:
        return {"front": "front, facing the viewer",
                "right": "the creature turned to face RIGHT, its head at the right and its tail at the left",
                "back": "back, facing away from the viewer",
                "left": "the creature turned to face LEFT, its head at the left and its tail at the right"}
    return {"front": "front, facing the viewer",
            "right": "turned so its front points to the RIGHT edge of the picture, its right side toward the viewer",
            "back": "back, facing away from the viewer",
            "left": "turned so its front points to the LEFT edge of the picture, its left side toward the viewer"}


def sheet_prompt(text: str, kind: str | None, background: str) -> str:
    """One picture holding four orthographic views of the subject in PANELS order, row by row in a 2 x 2 grid, on a
    plain neutral grey ground. kind is pose_for's answer (the pose clause) or None (the floating-object clause)."""
    v = sheet_views(kind)
    listing = " ".join(f"View {i + 1}{CELLS[i]}: {v[pid]}." for i, pid in enumerate(PANELS))
    if kind:
        head = ("Character turnaround sheet in a 2 by 2 grid, read row by row, the same creature turning in place, "
                "four orthographic full-body views.")
        same = ("The two side views are mirror images of each other and face in opposite directions. "
                + SHEET_POSE[kind] + " " + SHEET_HEAD)
    else:
        head = ("Product turnaround sheet in a 2 by 2 grid, read row by row, the same single object turning in "
                "place, four orthographic views.")
        same = "One object in each view, the same size, proportions and colours. " + SHEET_FLOAT
    words = " ".join((text or "").split()).rstrip(".")
    return " ".join([words + ".", head, listing, same, SHEET_TAIL.format(ground=ground_words(background))])


# The picture route's lead (Qwen-Image-Edit-2511): the picture is a reference, never a view. A photo's writing
# came back as garbled labels under every view in legacy's first photo draw, so the lead names it to leave behind.
PHOTO_LEAD = ("Redraw the subject of this picture as a clean game-asset turnaround: the same subject with the same "
              "shape, parts, markings and colours, without the picture's background, lighting or grain, and without "
              "any writing, signature, watermark, frame or border that is in the picture. ")
NO_WORDS = "the subject of the picture"


def styled(brief: str | None, text: str) -> str:
    """The set's brief ahead of the words, so every drawing in a set shares one look. Text only (D18)."""
    text = " ".join(str(text or "").split())
    brief = " ".join(str(brief or "").split()).rstrip(".")
    return f"Style: {brief}. {text}".strip() if brief else text


def full_prompt(words: str | None, brief: str | None, background: str, picture: bool) -> tuple[str, str | None]:
    """(prompt, kind). With a picture and no words the subject is "the subject of the picture" (legacy's fallback
    when no vision model could name it)."""
    text = " ".join(str(words or "").split())
    if not text:
        if not picture:
            raise ValueError("nothing to draw from: no words and no picture")
        text = NO_WORDS
    kind = pose_for(text)
    body = styled(brief, sheet_prompt(text, kind, background))
    return (PHOTO_LEAD + body if picture else body), kind
