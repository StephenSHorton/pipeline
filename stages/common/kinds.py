"""What kind of thing an asset is, and what each kind changes (docs/generator.md section 7.11, docs/decisions.md D34).

The flow was tuned on farm props and animals. Six town things showed what does not carry over: one triangle budget
shreds a tree's canopy and makes a truck's wheels prisms; a house has no floor, which the hole check read as a hole; a
tree's canopy leaves a few loose chips when it is cut. So each asset has a kind:

  animal     a creature on legs: tuned on the farm animals; nothing changes
  character  a person or a figure; as an animal
  vehicle    a car, a truck, a cart, a bicycle: more triangles, so wheels stay round
  building   a house, a barn, a shed: more triangles; an open bottom is no hole (it stands on the ground)
  plant      a tree, a bush, a flower: more triangles for the canopy; a hole is only a warn (a canopy is all gaps); a few
             small loose pieces are leaves, not damage (two oaks: 1.4% and 5.85% of the surface together)
  prop       anything else (a bench, a barrel, a lamp): as before

The setting `kind` says which; null (the default) guesses: the app's guess beside the height (height.json "kind", asked of
the same note agent), else the setting `animal` 1 (a branch that draws animals in a pose), else the words, by the
lists below, else prop. The person can always set it.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

KINDS = ("animal", "character", "vehicle", "building", "plant", "prop")

# What each kind changes. faces: the triangle budget when the setting faces is null. ground: metres over the lowest
# point where the hole check's ball stops (an open bottom is normal). holes: "fail" or "warn" (the worst a hole may be).
# chips: the share of the cut's surface that small loose pieces may have together before they are damage.
RULES = {
    "animal": {"faces": 1107, "ground": 0.0, "holes": "fail", "chips": 0.0},
    "character": {"faces": 1107, "ground": 0.0, "holes": "fail", "chips": 0.0},
    "prop": {"faces": 1107, "ground": 0.0, "holes": "fail", "chips": 0.0},
    "vehicle": {"faces": 2000, "ground": 0.0, "holes": "fail", "chips": 0.0},
    "building": {"faces": 2000, "ground": 0.05, "holes": "fail", "chips": 0.0},
    "plant": {"faces": 3000, "ground": 0.0, "holes": "warn", "chips": 0.10},
}

WORDS = {
    "animal": """animal hen chicken chick rooster cockerel duck duckling goose turkey pig piglet hog boar sow cow calf bull
        ox cattle horse foal pony donkey mule sheep lamb ram goat kid dog puppy hound cat kitten rabbit bunny hare fox
        wolf bear deer stag elk moose mouse rat squirrel hedgehog badger otter frog toad bird owl crow raven sparrow
        pigeon parrot eagle hawk fish shark whale dolphin snake lizard turtle tortoise crocodile alligator lion tiger
        leopard cheetah elephant giraffe zebra camel hippo rhino monkey ape gorilla kangaroo panda penguin dragon
        dinosaur spider beetle bee butterfly creature beast""",
    "character": """person man woman boy girl child kid baby farmer knight soldier guard king queen prince princess wizard
        witch villager merchant pirate ninja samurai zombie skeleton ghost robot cowboy sheriff chef doctor nurse
        police policeman firefighter worker miner character hero villain elf dwarf orc goblin troll ogre giant
        golem humanoid android astronaut monk priest viking warrior archer gladiator mummy vampire figure""",
    "vehicle": """car truck pickup van bus lorry tractor trailer jeep taxi limousine motorcycle motorbike scooter bicycle
        bike tricycle cart wagon carriage wheelbarrow boat ship canoe kayak raft yacht train locomotive tram plane
        airplane aeroplane helicopter forklift bulldozer excavator vehicle sled sleigh""",
    "building": """house home barn shed cottage cabin hut church chapel shop store tower building garage castle temple
        station factory warehouse school hospital hotel mill windmill lighthouse skyscraper kennel doghouse henhouse
        coop stable silo farmhouse bungalow mansion apartment inn tavern pub bakery bank library museum office""",
    "plant": """tree oak pine fir spruce birch maple willow palm elm ash cedar cypress bush shrub hedge flower plant grass
        fern cactus sapling vine mushroom toadstool crop corn wheat sunflower rose tulip daisy lily bamboo reed weed
        ivy topiary""",
}
# things whose name holds another kind's word: "a flower pot", "a tree stump", "a fish tank", "a dog bowl"
WORDS["prop"] = """pot vase planter stump log tank bowl bucket barrel crate box bench lamp lantern sign statue fountain bin can
    fence gate trough feeder"""
_LOOKUP = {w: k for k, ws in WORDS.items() for w in ws.split()}
# a part of the words that says what a thing has or where it is, not what it is: "a trash can with a lid"
_AFTER = {"with", "on", "in", "under", "beside", "near", "holding", "carrying", "inside", "behind", "for", "from", "and",
          "painted", "made", "covered", "standing", "sitting", "wearing", "at", "by"}
_STYLE = {"a", "an", "the", "ps1", "psx", "low", "poly", "style", "graphic", "graphics", "picture", "photo", "drawing",
          "render", "model", "of"}


def by_words(words: str | None) -> str | None:
    """The kind the words say, or None: read whole, and when that says nothing, up to the first comma, colon or full stop ("Stone golem,
    a sturdy figure carved from granite")."""
    if not words:
        return None
    return _by_name(words) or _by_name(re.split(r"[,.:;]", words.strip())[0])


def _by_name(words: str) -> str | None:
    """The kind the thing's own name says, or None. The name is the last word before a "with", "on", "in"... (numbers
    left out): a "horse cart" is a cart, a "dog house" a house, "a ps1 style graphics of a chicken 2" a chicken, "a trash
    can with a lid" a can. When the list does not know that word, the words say nothing: the words before it only
    describe the thing ("an oak table", "an office chair", "a dog collar", "a car tyre" are not a plant, a building, an
    animal or a vehicle)."""
    w = re.sub(r"[^a-z0-9 ]+", " ", words.lower().replace("-", " ")).split()
    if "of" in w and all(x in _STYLE for x in w[:w.index("of")]):
        w = w[w.index("of") + 1:]
    for i, x in enumerate(w):
        if x in _AFTER and i > 0:
            w = w[:i]
            break
    w = [x for x in w if not x.isdigit()]
    if not w:
        return None
    x = w[-1]
    for form in (x, x[:-1] if x.endswith("s") else None, x[:-2] if x.endswith("es") else None):
        if form and form in _LOOKUP:
            return _LOOKUP[form]
    return None


def resolve(settings: dict, asset: Path | None) -> tuple[str, str]:
    """(the kind, where it came from, in plain words)."""
    k = settings.get("kind")
    if k is not None:
        if k not in KINDS:
            raise SystemExit(f"kind {k!r}: one of {', '.join(KINDS)}, or null to guess")
        return k, "set"
    if asset is not None:
        try:
            said = json.loads((asset / "height.json").read_text()).get("kind")
        except (OSError, ValueError, AttributeError):
            said = None
        if said in KINDS:
            return said, "guessed with the height"
    if settings.get("animal") == 1:
        return "animal", "the setting animal is 1"
    words = settings.get("prompt") or (Path(settings["reference"]).stem.replace("_", " ") if settings.get("reference") else None)
    if words is None and asset is not None:
        words = asset.name.replace("-", " ").replace("_", " ")
    k = by_words(words)
    if k:
        return k, f"from the words \"{words}\""
    return "prop", "nothing said otherwise"


def faces(settings: dict, kind: str) -> int:
    """The triangle budget: the setting faces when it is a number, else the kind's."""
    f = settings.get("faces")
    return RULES[kind]["faces"] if f is None else f
