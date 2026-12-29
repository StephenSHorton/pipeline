"""stages/common/kinds.py: what kind of thing an asset is, from its words (docs/decisions.md D34)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "stages" / "common"))
import kinds  # noqa: E402


@pytest.mark.parametrize("words, kind", [
    ("a red pickup truck", "vehicle"), ("an oak tree", "plant"), ("a small two-storey brick house", "building"),
    ("a metal trash can with a lid", "prop"), ("a wooden park bench", "prop"), ("a street lamp", "prop"),
    ("a flower pot", "prop"), ("a tree stump", "prop"), ("a fish tank", "prop"), ("a log cabin", "building"),
    ("a mailbox", None),
    ("a ps1 style graphics of a chicken 2", "animal"), ("an old wooden milk churn cart", "vehicle"),
    ("an old five-bar wooden farm gate", "prop"), ("a horse", "animal"), ("a horse cart", "vehicle"),
    ("a dog house", "building"), ("a farmer with a pitchfork", "character"), ("a cat on a fence", "animal"),
    ("two pine trees", "plant"), ("Bushes", "plant"), ("", None), (None, None), ("Dog", "animal"),
    ("a big red barn painted white", "building"), ("a rusty robot", "character"),
    ("Stone golem, a sturdy humanoid figure carved from weathered grey granite blocks: a broad torso", "character"),
    ("An old, rusty cart", "vehicle"),
    # a describing word is not the thing: the name decides, and an unknown name says nothing (2026-12-18 review)
    ("an oak table", None), ("a pine cabinet", None), ("a bamboo chair", None), ("a grass skirt", None),
    ("an office chair", None), ("a school desk", None), ("a hospital bed", None), ("a barn door", None),
    ("a house key", None), ("a church bell", None), ("a dog collar", None), ("a bird cage", None),
    ("a bus stop", None), ("a car tire", None), ("a bike helmet", None),
])
def test_the_thing_is_its_own_name(words, kind):
    assert kinds.by_words(words) == kind


def test_where_the_kind_comes_from(tmp_path):
    assert kinds.resolve({"prompt": "a red pickup truck"}, tmp_path) == ("vehicle", 'from the words "a red pickup truck"')
    assert kinds.resolve({"prompt": "a mailbox"}, tmp_path) == ("prop", "nothing said otherwise")
    assert kinds.resolve({"prompt": "a lamp", "animal": 1}, tmp_path)[0] == "animal"
    (tmp_path / "height.json").write_text(json.dumps({"metres": None, "by": "guess", "kind": "plant"}))
    assert kinds.resolve({"prompt": "a red pickup truck"}, tmp_path) == ("plant", "guessed with the height")
    assert kinds.resolve({"prompt": "a red pickup truck", "kind": "building"}, tmp_path) == ("building", "set")
    (tmp_path / "height.json").write_text("not json")
    assert kinds.resolve({}, tmp_path / "x") == ("prop", "nothing said otherwise")
    assert kinds.resolve({}, tmp_path.parent / "a-red-pickup-truck")[0] == "vehicle", "a dropped model's folder name"
    with pytest.raises(SystemExit):
        kinds.resolve({"kind": "tree"}, None)


def test_every_kind_has_its_rules():
    assert set(kinds.RULES) == set(kinds.KINDS)
    assert {k: r["faces"] for k, r in kinds.RULES.items()} == {"animal": 1107, "character": 1107, "prop": 1107, "vehicle": 2000,
                                                              "building": 2000, "plant": 3000}
    assert kinds.faces({"faces": None}, "plant") == 3000 and kinds.faces({"faces": 900}, "plant") == 900
