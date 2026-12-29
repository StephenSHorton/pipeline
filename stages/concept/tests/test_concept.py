"""Concept step tests with the drawer stubbed (CONCEPT_DRAWER=stub): no model, no mflux. docs/generator.md 12."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import drawers  # noqa: E402
import run as R  # noqa: E402
import split as S  # noqa: E402
from sheet_prompt import PANELS, full_prompt, ground_words, look_for, pose_for, sheet_prompt  # noqa: E402

GREY = (200, 200, 200)


@pytest.fixture(autouse=True)
def stub(monkeypatch):
    monkeypatch.setenv("CONCEPT_DRAWER", "stub")
    monkeypatch.delenv("CONCEPT_STUB_FLAW", raising=False)
    monkeypatch.delenv("CONCEPT_STUB_FLAW_TRIES", raising=False)


def run(tmp_path: Path, *extra: str, seed: int = 123, capsys=None) -> tuple[int, dict | None, str]:
    out = tmp_path / "concept"
    code = R.main(["--out", str(out), "--key", "k1", "--seed", str(seed), "--size", "512", *extra])
    doc = json.loads((out / "concept.json").read_text()) if (out / "concept.json").is_file() else None
    text = capsys.readouterr().out if capsys else ""
    return code, doc, text


# ---------------------------------------------------------------- prompt

def test_prompt_has_brief_side_wording_grey_and_no_magenta():
    p, kind = full_prompt("a rusty lantern", "1930s harbour town, chipped green-black paint", "#C8C8C8", False)
    assert p.startswith("a rusty lantern. Style: 1930s harbour town, chipped green-black paint. Orthographic model sheet")
    assert kind is None
    assert "View 2 (top right): straight side elevation of its right side, its front pointing at the RIGHT edge of the picture" in p
    assert "View 4 (bottom right): straight side elevation of its left side, its front pointing at the LEFT edge of the picture" in p
    assert "light grey #C8C8C8" in p
    assert "magenta" not in p.lower() and "FF00FF" not in p.upper()


def test_a_thing_is_not_drawn_with_the_creatures_its_brief_names():
    """A milk cart in the set "Farmyard animals, ..." came back twice with a cow in it."""
    brief = "Farmyard animals, chalky whites and barn reds, worn by weather"
    assert look_for(brief, None) == ("chalky whites and barn reds, worn by weather", ["Farmyard animals"])
    assert look_for(brief, "avian") == (brief, [])
    assert look_for("dove grey paint; robin egg blue doors", None) == ("dove grey paint; robin egg blue doors", [])
    assert look_for("A row of cows.", None) == ("", ["A row of cows"])
    p, kind = full_prompt("a horse cart", brief, "#C8C8C8", False)
    assert kind is None and "animals" not in p and p.startswith("a horse cart. Style: chalky whites")
    assert "Farmyard animals" in full_prompt("a hen", brief, "#C8C8C8", False)[0]


def test_prompt_creature_pose_and_picture_lead():
    p, kind = full_prompt("a ps1 style graphics of a chicken 2", "", "#8C8C8C", True)
    assert kind == "avian"
    assert p.startswith("Redraw the subject of this picture")
    assert "Style:" not in p
    # another model draws from a picture; asked for elevations it drew two of five hens' backs from above (D63)
    assert "its head at the right and its tail at the left" in p and "elevation" not in p and "Character turnaround sheet" in p
    assert "mid grey #8C8C8C" in p and "magenta" not in p.lower()


def test_prompt_picture_without_words_and_words_required():
    p, _ = full_prompt("", None, "#C8C8C8", True)
    assert "the subject of the picture." in p
    with pytest.raises(ValueError, match="nothing to draw from"):
        full_prompt("  ", None, "#C8C8C8", False)


def test_pose_words():
    assert pose_for("two brown horses") == "quadruped"
    assert pose_for("a chicken drumstick") is None
    assert pose_for("a hen with warm cream feathers and a dark tail") == "avian"
    assert pose_for("a chicken feather") is None
    assert pose_for("a wooden crate") is None


@pytest.mark.parametrize("bad", ["#FF00FF", "#202020", "grey", "#C8C8"])
def test_background_must_be_light_neutral_grey(bad):
    with pytest.raises(ValueError):
        ground_words(bad)


def test_sheet_prompt_lists_four_views_in_order():
    p = sheet_prompt("a crate", None, "#C8C8C8")
    idx = [p.index(f"View {i} (") for i in range(1, 5)]
    assert idx == sorted(idx)
    assert "(top left): straight front" in p and "(bottom left): straight back" in p


# ---------------------------------------------------------------- split

def studio(size=512) -> np.ndarray:
    """A 2 x 2 of studio grounds as Qwen-Image-2512 paints them: grey falling to a horizon, then a lighter floor."""
    h = size // 2
    y = np.arange(h)
    v = np.where(y < h * 0.7, 190 - 50 * y / h, 165 + 60 * (y - h * 0.7) / h)
    v = np.convolve(np.pad(v, 12, mode="edge"), np.ones(25) / 25, "valid")
    return np.repeat(np.repeat(np.concatenate([v, v])[:, None, None], size, 1), 3, 2).astype(np.uint8)


def draw_carts(px: np.ndarray) -> Image.Image:
    """A cart in each cell: a tub, shafts that with the next cart's fill more than 80% of a row, and a wheel below."""
    im = Image.fromarray(px)
    d = ImageDraw.Draw(im)
    c = im.width // 2
    for i in range(4):
        x, y = (i % 2) * c, (i // 2) * c
        d.rectangle((x + 60, y + 40, x + 190, y + 119), fill=(150, 60, 50))
        d.rectangle((x + 12, y + 120, x + 244, y + 126), fill=(90, 60, 40))
        d.rectangle((x + 80, y + 127, x + 170, y + 200), fill=(90, 60, 40))
    return im


def test_an_uneven_ground_and_long_shafts_do_not_break_a_thing_into_pieces():
    """A milk cart's front was thrown away as "in pieces": the floor counted as subject, and the shafts of both carts in
    a row were taken for a drawn line."""
    im = draw_carts(studio())
    assert S.ground_key(im)["tol"] > S.CLOUDY_TOL
    r = S.check_sheet(im)
    assert r["split"]["how"] == "gaps" and not any(f.startswith(("pieces", "empty", "small")) for f in r["flaws"]), r["flaws"]
    assert all(v["bbox"][3] < 215 for v in r["views"]), [v["bbox"] for v in r["views"]]
    flat = S.check_sheet(draw_carts(np.full((512, 512, 3), 200, np.uint8)))
    assert not any(f.startswith("pieces") for f in flat["flaws"]), flat["flaws"]


def test_a_drawn_floor_line_is_still_dropped():
    fg = np.zeros((512, 512), bool)
    fg[200:390, 100:200] = fg[200:390, 300:400] = True
    fg[390:394, 10:490] = True
    assert not S.drop_lines(fg)[390:394].any() and S.drop_lines(fg)[200:390].any()


def test_split_on_grey_grid_finds_gaps():
    im = drawers.stub_sheet(5, 512, GREY)
    r = S.check_sheet(im)
    assert r["split"]["how"] == "gaps"
    assert r["flaws"] == [], r
    assert [v["id"] for v in r["views"]] == list(PANELS)
    # the cut sits between the views, near the grid lines
    x0, y0, x1, y1 = r["split"]["boxes"]["right"]
    assert abs(x0 - 256) < 64 and y1 <= 320


def test_split_falls_back_to_quarters():
    im = drawers.stub_sheet(5, 512, GREY, "touch")
    r = S.check_sheet(im)
    assert r["split"]["how"] == "quarters"
    assert "quarters" in r["notes"]
    assert r["split"]["boxes"]["back"] == [0, 256, 256, 512]


def test_light_subject_with_pale_patches_is_one_piece():
    """A white subject whose patches match the light grey ground must not read as holes or pieces."""
    im = drawers.stub_sheet(5, 512, GREY)
    d = ImageDraw.Draw(im)
    for ox, oy in ((0, 0), (256, 0), (0, 256), (256, 256)):
        d.ellipse((ox + 110, oy + 110, ox + 146, oy + 146), fill=GREY)  # a ground-coloured patch inside
    r = S.check_sheet(im)
    assert not any(f.startswith(("pieces", "empty")) for f in r["flaws"]), r["flaws"]


def test_ground_key_from_border():
    im = Image.new("RGB", (256, 256), (140, 140, 140))
    k = S.ground_key(im)
    assert k["rgb"] == [140, 140, 140] and k["tol"] == S.KEY_TOL


# ---------------------------------------------------------------- each flaw fires

@pytest.mark.parametrize("flaw,expect", [
    ("empty:back", "empty:back"),
    ("small:right", "small:right"),
    ("pieces:back", "pieces:back"),
    ("colour:back", "colour"),
    ("side", "side"),
    ("same", "side"),
])
def test_each_flaw_fires(flaw, expect):
    r = S.check_sheet(drawers.stub_sheet(7, 512, GREY, flaw))
    assert expect in r["flaws"], r["flaws"]


def test_shadow_note():
    im = drawers.stub_sheet(7, 512, GREY)
    d = ImageDraw.Draw(im)
    d.ellipse((60, 200, 200, 240), fill=(140, 140, 140))  # a drawn cast shadow under the front view
    r = S.check_sheet(im)
    assert "shadow" in r["notes"]


def test_side_iou_mirror():
    a = np.zeros((50, 80), bool)
    a[10:40, 10:60] = True
    a[5:15, 50:70] = True
    assert S.side_iou(a, np.fliplr(a)) > 0.99
    assert S.side_iou(a, a) < 0.9


# ---------------------------------------------------------------- the angle of a creature's sides (decisions.md D63)

def test_creature_sides_are_asked_for_square_on():
    """"Turned to face RIGHT" alone drew the farm horse, dog and pig from three-quarter on."""
    for words, kind in (("Horse", "quadruped"), ("a hen", "avian")):
        p, k = full_prompt(words, None, "#C8C8C8", False)
        assert k == kind
        assert "straight side elevation of its right side in strict profile, the whole creature turned to face RIGHT" in p
        assert "straight side elevation of its left side in strict profile, the whole creature turned to face LEFT" in p
        assert "never a three-quarter view" in p and "face in opposite directions" in p and "The head points straight along the body" in p


def beast(turns: dict[str, float], size: int = 1152, floor: bool = True) -> Image.Image:
    """A sheet of a boxy four-legged animal as a camera sees it. turns: degrees each side view is off square-on, above 0
    with the front end toward the viewer."""
    im = Image.fromarray(np.full((size, size, 3), 200, np.uint8))
    d = ImageDraw.Draw(im)
    c = size // 2
    camera = {"front": 0, "right": 270 + turns.get("right", 0), "back": 180, "left": 90 - turns.get("left", 0)}

    def box(centre, half):
        x, y, z = (np.array([centre[i] - half[i], centre[i] + half[i]]) for i in range(3))
        return np.array([(a, b, e) for a in x for b in y for e in z])
    legs = [box((x, .25, z), (.06, .25, .06)) for x in (-.15, .15) for z in (-.38, .38)]
    parts = legs + [box((0, .65, 0), (.2, .17, .5)), box((0, .95, .6), (.09, .12, .2))]
    for i, p in enumerate(PANELS):
        a = np.radians(camera[p])
        toward, right = np.array([np.sin(a), 0, np.cos(a)]), np.array([np.cos(a), 0, -np.sin(a)])

        def seen(P):
            k = 4.5 / (4.5 - P @ toward) * c * .6  # a camera 4.5 heights away, at half the animal's height
            return np.stack([(i % 2) * c + c / 2 + (P @ right) * k, (i // 2) * c + c * .53 - (P[:, 1] - .56) * k], 1)
        if floor:  # a soft shadow under it, as the drawer paints one
            u = seen(box((0, .0, 0), (.3, .001, .55)))
            d.ellipse((*u.min(0), *u.max(0)), fill=(172, 172, 172))
        for part in sorted(parts, key=lambda P: (P @ toward).mean()):
            u = seen(part)
            hull = [u[j] for j in hull_of(u)]
            d.polygon([tuple(q) for q in hull], fill=(150, 80, 60))
    return im


def hull_of(u: np.ndarray) -> list[int]:
    from scipy.spatial import ConvexHull
    return list(ConvexHull(u).vertices)


@pytest.mark.parametrize("floor", [False, True])
def test_the_feet_say_from_which_angle_a_side_was_drawn(floor):
    r = S.check_sheet(beast({}, floor=floor), creature=True, four_legs=True)
    assert r["flaws"] == [] and all(abs(a) <= 5 for a in r["angles"].values()), (r["flaws"], r["angles"])
    r = S.check_sheet(beast({"right": 40, "left": -35}, floor=floor), creature=True, four_legs=True)
    assert 28 <= r["angles"]["right"] <= 55 and -50 <= r["angles"]["left"] <= -23, r["angles"]
    assert {"angle:right", "angle:left"} <= set(r["flaws"])
    assert not any(f.startswith("angle") for fs in r["view_flaws"].values() for f in fs)  # still used: the best there is
    square, turned = S.check_sheet(beast({}), True, True), S.check_sheet(beast({"right": 40}), True, True)
    assert S.score(square) < S.score(turned)
    assert S.check_sheet(beast({"right": 40}), creature=True)["angles"] == {}  # two legs or a thing: the feet say nothing


def test_a_three_quarter_side_is_said_and_drawn_again(tmp_path, capsys, monkeypatch):
    sheets = [beast({"right": 40, "left": 40}), beast({})]
    monkeypatch.setattr(drawers, "stub_draw", lambda *a: sheets[min(a[5], len(sheets) - 1)])
    code, doc, text = run(tmp_path / "a", "--prompt", "a horse", "--redraws", "0", capsys=capsys)
    assert code == 0 and doc["consistent"] is False and "views agree" not in text
    assert "the right view is a three-quarter view, drawn about" in text and "front end toward the viewer" in text
    assert [v["id"] for v in doc["views"]] == list(PANELS) and doc["left_out"] == []
    assert next(v for v in doc["views"] if v["id"] == "right")["angle"] == doc["angles"]["right"] > 15
    code, doc, text = run(tmp_path / "b", "--prompt", "a horse", "--redraws", "1", capsys=capsys)
    assert len(doc["seeds_tried"]) == 2 and doc["flaws"] == [] and "angle" not in doc["not_checked"]
    assert "ok    [concept] four views agree, both sides square-on" in text


def test_a_side_turned_too_far_to_read_is_a_warning(tmp_path, capsys, monkeypatch):
    """Past about 50 degrees the pairs of feet run together: that sheet must not pass as fine, nor win over a square one."""
    lost = beast({"right": 65, "left": 65})
    r = S.check_sheet(lost, True, True)
    assert r["angles"] == {"right": None, "left": None}
    assert S.score({**r, "flaws": []}) > S.score(S.check_sheet(beast({}), True, True))
    monkeypatch.setattr(drawers, "stub_draw", lambda *a: lost)
    _, doc, text = run(tmp_path, "--prompt", "a horse", "--redraws", "0", capsys=capsys)
    assert "views agree" not in text and "warn  [concept] from which angle the right and left views were drawn could not be read" in text
    assert "angle" in doc["not_checked"]


def test_what_the_studio_floor_leaves_in_a_mask_does_not_part_two_sides_that_match():
    """A true pair of horse sides was called different (0.47): the masks held the ground under the belly and a
    bit of the horizon far out at an edge."""
    im = beast({})
    rgb, key = np.asarray(im), S.ground_key(im)
    r = S.check_sheet(im, True, True)
    cell = {v["id"]: rgb[v["cell"][1]:v["cell"][3], v["cell"][0]:v["cell"][2]] for v in r["views"]}
    right, left = r["masks"]["right"].copy(), r["masks"]["left"].copy()
    ys, xs = np.nonzero(right)
    right[(ys.min() + ys.max()) // 2:ys.max() - 4, xs.min() + 60:xs.max() - 60] = True  # closed in by a shadow
    for m in (right, left):  # out to the left in both, so they move apart when one is mirrored
        bottom = np.nonzero(m)[0].max()
        m[bottom - 3:bottom, :200] = True
    assert S.side_iou(right, left) < S.SIDE_IOU
    assert S.side_iou(S.body_only(cell["right"], right, key), S.body_only(cell["left"], left, key)) > 0.8
    d = ImageDraw.Draw(im)  # and on a whole sheet: a strip of horizon to the left of both sides
    for v in r["views"]:
        if v["id"] in ("right", "left"):
            x, y = v["cell"][0] + v["bbox"][0], v["cell"][1] + v["bbox"][3]
            d.rectangle((x - 75, y - 7, x + 40, y - 5), fill=(90, 90, 90))
    r = S.check_sheet(im, True, True)
    assert r["flaws"] == [] and r["checks"]["side_iou"] > 0.9


def test_a_birds_sides_are_not_said_to_be_square_on(tmp_path, capsys):
    _, doc, text = run(tmp_path, "--prompt", "a hen", "--redraws", "0", capsys=capsys)
    assert "four views agree" not in text and "could not be checked" in text and "angle" in doc["not_checked"]


# ---------------------------------------------------------------- an upright figure (decisions.md D73)

def person(turns: dict[str, float] | None = None, way: dict[str, str] | None = None, robe: bool = False, plain: bool = False, size: int = 1152) -> Image.Image:
    """A sheet of a boxy figure with a red chest and a blue back, seen by a camera tilted a little down, on a floor with a long shadow to one
    side. turns: degrees each side view is off square-on, above 0 with the front toward the viewer. way: which way a side panel faces."""
    c = size // 2
    ramp = np.linspace(-14, 10, size)[:, None] + np.linspace(-6, 6, size)[None, :]
    im = Image.fromarray(np.clip(200 + ramp[..., None], 0, 255).astype(np.uint8).repeat(3, 2))
    d = ImageDraw.Draw(im)
    way = {"right": "right", "left": "left", **(way or {})}

    def box(x, y, z, hx, hy, hz):
        return np.array([(x + i * hx, y + j * hy, z + k * hz) for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)])
    parts = [box(0, .67, 0, .15, .17, .09), box(0, .92, 0, .07, .08, .08), box(0, .90, .10, .03, .02, .03)]
    parts += [box(x, .62, 0, .04, .20, .045) for x in (-.24, .24)]
    parts += [box(0, .25, 0, .2, .25, .13)] if robe else [p for x in (-.11, .11) for p in (box(x, .28, 0, .06, .24, .06), box(x, .03, .05, .06, .03, .13))]
    for i, p in enumerate(PANELS):
        if p in way:
            az = 270 + (turns or {}).get(p, 0) if way[p] == "right" else 90 - (turns or {}).get(p, 0)
        else:
            az = {"front": 0, "back": 180}[p]
        a, e = np.radians(az), np.radians(7)
        toward, right = np.array([np.sin(a), 0, np.cos(a)]), np.array([np.cos(a), 0, -np.sin(a)])

        def seen(P):
            return np.stack([(i % 2) * c + c / 2 + (P @ right) * c * .8, (i // 2) * c + c * .93 - (P[:, 1] * np.cos(e) - (P @ toward) * np.sin(e)) * c * .8], 1)
        x, y = seen(np.zeros((1, 3)))[0]
        d.polygon([(x, y - 5), (x - c * .45, y - 2), (x - c * .45, y + 5), (x, y + 6)], fill=(150, 150, 150))
        chest, pack = box(0, .69, .10, .11, .12, .012), box(0, .69, -.10, .11, .12, .012)
        for part in sorted(parts if plain else [*parts, chest, pack], key=lambda P: (P @ toward).mean()):
            u = seen(part)
            d.polygon([tuple(u[j]) for j in hull_of(u)], fill=(190, 60, 40) if part is chest else (40, 60, 120) if part is pack else (120, 95, 70))
    return im


def fig(im: Image.Image) -> dict:
    return S.check_sheet(im, creature=True, figure=True)


def test_a_figure_is_drawn_with_words_of_its_own():
    """A golem asked for as a thing came with both sides facing left, turned to the viewer, on three seeds of three."""
    golem = "Stone golem, a sturdy humanoid figure carved from granite"
    p, kind = full_prompt(golem, None, "#C8C8C8", False, character=True)
    assert kind == "figure" and "Standing upright on two straight legs" in p
    assert "in strict profile, the whole figure turned to face RIGHT, its nose and its toes at the right edge" in p
    assert "in strict profile, the whole figure turned to face LEFT, its nose and its toes at the left edge" in p
    assert "creature" not in p and "tail" not in p and "object" not in p
    # everything else is asked for as before
    thing = full_prompt(golem, None, "#C8C8C8", False)
    assert thing[1] is None and "the same single object" in thing[0]
    for words in ("a hen", "Horse"):
        assert full_prompt(words, None, "#C8C8C8", False, character=True) == full_prompt(words, None, "#C8C8C8", False)
    # from a picture another model draws: the words stay, only the check changes
    now, kind = full_prompt(golem, None, "#C8C8C8", True, character=True)
    assert kind == "figure" and now == full_prompt(golem, None, "#C8C8C8", True)[0]


@pytest.mark.parametrize("words, yes", [("a farmer in a straw hat", True), ("a farmer holding a chicken", True), ("a knight with a wolf pelt", True),
                                        ("a chicken knight", False), ("a horse skeleton", False), ("a toy soldier", True)])
def test_which_characters_stand_upright(words, yes):
    assert (full_prompt(words, None, "#C8C8C8", False, character=True)[1] == "figure") == yes


def test_a_good_figure_sheet_passes_and_says_its_angles():
    r = fig(person())
    assert r["flaws"] == [] and r["opposite"] is True and all(abs(a) <= 5 for a in r["angles"].values()), (r["flaws"], r["angles"], r["checks"]["figure"])


@pytest.mark.parametrize("way", ["right", "left"])
def test_a_figures_sides_facing_one_way_are_seen_and_the_right_one_is_kept(tmp_path, capsys, monkeypatch, way):
    im = person(way={"right": way, "left": way})
    r = fig(im)
    assert r["flaws"] == ["side"] and r["side_same_way"] and r["opposite"] is False and r["faces"] == way, r["checks"]["figure"]
    monkeypatch.setattr(drawers, "stub_draw", lambda *a: im)
    _, doc, text = run(tmp_path, "--prompt", "a golem", "--kind", "character", "--redraws", "0", capsys=capsys)
    assert doc["kind"] == "figure" and doc["mirrored"] == OTHER[way] and doc["sides_face"] == way
    assert "the two side views face the same way" in text and "agree" not in text and f"the {way} one is the one that faces {way}, by the feet" in text


def test_a_turned_figure_is_a_flaw_and_is_drawn_again(tmp_path, capsys, monkeypatch):
    r = fig(person({"right": 25, "left": 25}))
    assert {"angle:right", "angle:left"} <= set(r["flaws"]) and all(16 <= a <= 35 for a in r["angles"].values()), (r["angles"], r["flaws"])
    r = fig(person({"left": -30}))
    assert -45 <= r["angles"]["left"] <= -20 and abs(r["angles"]["right"]) <= 5, r["angles"]
    sheets = [person({"right": 25, "left": 25}), person()]
    monkeypatch.setattr(drawers, "stub_draw", lambda *a: sheets[min(a[5], 1)])
    _, doc, text = run(tmp_path, "--prompt", "a golem", "--kind", "character", "--redraws", "1", capsys=capsys)
    assert len(doc["seeds_tried"]) == 2 and doc["flaws"] == [] and "angle" not in doc["not_checked"]
    assert "four views agree, both sides square-on" in text and "warn" not in text


def test_a_side_in_the_colours_of_the_front_is_not_the_front_again():
    """A knight in steel all over: his true left side was thrown out as his back. A side that is the back is still caught."""
    r = fig(person({"right": 35, "left": 30}, plain=True))
    assert not r["repeats"] and {"angle:right", "angle:left"} <= set(r["flaws"]), r["flaws"]
    im = person()
    im.paste(im.crop((0, 576, 576, 1152)), (576, 576))
    assert "repeat:left" in fig(im)["flaws"]


def test_what_cannot_be_told_of_a_figure_is_said(tmp_path, capsys, monkeypatch):
    """A robe to the ground has no feet to read."""
    monkeypatch.setattr(drawers, "stub_draw", lambda *a: person(robe=True))
    _, doc, text = run(tmp_path / "a", "--prompt", "a wizard", "--kind", "character", "--redraws", "0", capsys=capsys)
    assert doc["angles"] == {"right": None, "left": None} and "four views agree" not in text
    assert "from which angle the right and left views were drawn could not be read from the feet" in text
    # and one the same both ways round: nothing says which way it faces
    monkeypatch.setenv("CONCEPT_STUB_FLAW", "none")
    monkeypatch.setattr(S.FIG, "same_way", lambda a, b: 0.1)
    monkeypatch.setattr(S.FIG, "toes", lambda m: 0.0)
    monkeypatch.setattr(drawers, "stub_draw", lambda *a: person())
    _, doc, text = run(tmp_path / "b", "--prompt", "a robot", "--kind", "character", "--redraws", "0", capsys=capsys)
    assert doc["sides_opposite"] is None and "opposite" in doc["not_checked"] and "agree" not in text and "warn  [concept] whether the two side views face opposite ways could not be told" in text


def test_a_figures_side_views_in_each_others_place_are_exchanged(tmp_path, capsys, monkeypatch):
    im = person(way={"right": "left", "left": "right"})
    monkeypatch.setattr(drawers, "stub_draw", lambda *a: im)
    _, doc, text = run(tmp_path, "--prompt", "a golem", "--kind", "character", "--redraws", "0", capsys=capsys)
    assert doc["flaws"] == ["swapped"] and "used in each other's place" in text
    got = {v["id"]: v for v in doc["views"]}
    assert got["right"]["drawn_as"] == "left" and got["left"]["drawn_as"] == "right"
    a = np.asarray(Image.open(tmp_path / "concept/views/right.png"))
    assert (a == np.asarray(im.crop(got["right"]["cell"]))).all()


def test_a_robes_hem_is_no_toes(monkeypatch):
    """A wizard whose robe trailed behind him faced left in both side views and was said to face right, "by the feet"; another, square-on,
    was called 25 degrees off for the corner of his hem."""
    monkeypatch.setattr(S.FIG, "toes", lambda m: 0.03)
    monkeypatch.setattr(S.FIG, "turn", lambda m, apart, right: 25 if apart else None)
    with monkeypatch.context() as patch:
        patch.setattr(S.FIG, "same_way", lambda a, b: 0.7)  # his hat's; these boxes read 0.296
        r = fig(person(way={"right": "left", "left": "left"}, robe=True))
    assert r["side_same_way"] and r["faces"] is None, r["checks"]["figure"]
    r = fig(person(robe=True))
    assert r["angles"] == {"right": None, "left": None} and r["opposite"] and r["placed"] is None


def test_white_clothes_are_no_floor():
    """An astronaut lost half his suit to the ground between the legs, and two sides that match were called different."""
    im, white = person(), np.array([238, 240, 240])
    a = np.asarray(im).copy()
    for brown in ((120, 95, 70), (190, 60, 40), (40, 60, 120)):
        a[(a == brown).all(-1)] = white
    r, whole = fig(Image.fromarray(a)), fig(im)
    for p in PANELS:
        b, w = (S.FIG.body(x["pictures"][p], x["masks"][p], x["key"]) for x in (r, whole))
        assert b.sum() == pytest.approx(w.sum(), rel=0.08), p
    assert r["opposite"] and r["placed"] and "side" not in r["flaws"]


def test_opposite_sides_whose_feet_do_not_say_which_is_which(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(S.FIG, "toes", lambda m: 0.0)
    monkeypatch.setattr(drawers, "stub_draw", lambda *a: person())
    _, doc, text = run(tmp_path, "--prompt", "a robot", "--kind", "character", "--redraws", "0", capsys=capsys)
    assert doc["sides_opposite"] and doc["sides_placed"] is None and "placed" in doc["not_checked"]
    assert "views agree" not in text and "the feet do not say which is which" in text


@pytest.mark.parametrize("feet", [(-0.05, -0.05), (-0.05, 0.05)])
def test_feet_alone_never_decide(monkeypatch, feet):
    """Two true sides of a white android, one foot half lost in the floor, were said to face one way, and both one way to be swapped."""
    toes = iter(feet)
    monkeypatch.setattr(S.FIG, "same_way", lambda a, b: 0.0)
    monkeypatch.setattr(S.FIG, "toes", lambda m: next(toes))
    r = fig(person())
    assert r["opposite"] is None and r["flaws"] == []


def test_one_short_foot_does_not_hide_that_the_sides_are_in_each_others_place(monkeypatch):
    """A robot with round feet, his side views exchanged: "four views agree, both sides square-on" (feet -0.015 and 0.059)."""
    im, toes = person(way={"right": "left", "left": "right"}), iter((-0.015, 0.059))
    monkeypatch.setattr(S.FIG, "toes", lambda m: next(toes))
    assert fig(im)["flaws"] == ["swapped"]


def test_a_figures_lone_good_side_in_the_others_place_fills_both(tmp_path, capsys, monkeypatch):
    """The two outlines do not match and the one kept faces the other's way, by its feet: it is the other's view, and mirrored its own."""
    im = person(way={"right": "left", "left": "right"})
    d = ImageDraw.Draw(im)
    d.rectangle((576 + 288, 576 + 190, 576 + 560, 576 + 330), fill=(120, 95, 70))  # the left one holds out something wide
    monkeypatch.setattr(drawers, "stub_draw", lambda *a: im)
    r = fig(im)
    assert r["flaws"].count("side") == 1 and r["turned"] == "right" and not r["swapped"] and not r["view_flaws"]["right"], (r["flaws"], r["turned"], r["checks"])
    _, doc, text = run(tmp_path, "--prompt", "a golem", "--kind", "character", "--redraws", "0", capsys=capsys)
    got = {v["id"]: v for v in doc["views"]}
    assert got["left"]["drawn_as"] == "right" and got["right"]["mirrored_from"] == "right" and "the wrong way, by its feet" in text


# ---------------------------------------------------------------- run.py end to end

def test_clean_run_writes_concept_json(tmp_path, capsys):
    brief = tmp_path / "set.json"
    brief.write_text(json.dumps({"name": "Harbour", "brief": "chipped green-black paint"}))
    code, doc, text = run(tmp_path, "--prompt", "a rusty lantern", "--brief-file", str(brief), capsys=capsys)
    assert code == 0
    out = tmp_path / "concept"
    for name in ("sheet.png", "prompt.txt", "concept.json", *(f"views/{p}.png" for p in PANELS)):
        assert (out / name).is_file(), name
    with Image.open(out / "views/front.png") as v:
        assert v.mode == "RGB"  # on the ground, not cut out: Generate cuts with BiRefNet
    assert doc["version"] == 1 and doc["key"] == "k1" and doc["route"] == "words"
    assert doc["words"] == "a rusty lantern" and doc["brief"] == "chipped green-black paint"
    assert doc["prompt"].startswith("a rusty lantern. Style: chipped green-black paint.") and doc["brief_left_out"] == []
    assert doc["reference"] is None
    assert doc["model"] == {"id": "qwen-image-2512", "lora": "", "steps": 8}
    assert doc["seed"] == 123 and doc["seeds_tried"] == [123]
    assert doc["size"] == [512, 512] and doc["layout"] == "grid" and doc["background"] == "#C8C8C8"
    assert [v["id"] for v in doc["views"]] == list(PANELS)
    assert {v["id"]: v["azimuth"] for v in doc["views"]} == {"front": 0, "right": 270, "back": 180, "left": 90}
    for v in doc["views"]:
        assert set(v) >= {"id", "file", "azimuth", "cell", "bbox", "fill", "area"}
        assert v["fill"] >= 0.5
    assert doc["left_out"] == [] and doc["flaws"] == [] and doc["consistent"] is True
    assert doc["not_checked"] == ["facing", "likeness"]
    assert isinstance(doc["seconds"], float)
    assert "  ok    [concept] four views agree" in text
    assert "  note  [concept] facing and likeness not checked: no vision model" in text
    progress = [json.loads(l[len("@progress "):]) for l in text.splitlines() if l.startswith("@progress ")]
    assert progress and all(p["step"] == "concept" and 0 <= p["done"] <= 1 for p in progress)
    assert any(p.get("image") == "concept/sheet.png" for p in progress)
    assert progress[-1]["done"] == 1.0


def test_seeds_repeat(tmp_path, capsys):
    _, a, _ = run(tmp_path / "a", "--prompt", "a crate", seed=99, capsys=capsys)
    _, b, _ = run(tmp_path / "b", "--prompt", "a crate", seed=99, capsys=capsys)
    assert a["seed"] == b["seed"] == 99
    assert (tmp_path / "a/concept/sheet.png").read_bytes() == (tmp_path / "b/concept/sheet.png").read_bytes()


def test_attempt_seed_formula():
    assert R.attempt_seed(5, 0) == 5
    assert R.attempt_seed(5, 1) == 5 + 1000003
    assert R.attempt_seed(2147483647 - 1000003, 1) == 1  # wraps to 0, which becomes 1


def test_redraw_fixes_a_flaw(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("CONCEPT_STUB_FLAW", "small:back")
    monkeypatch.setenv("CONCEPT_STUB_FLAW_TRIES", "1")
    code, doc, text = run(tmp_path, "--prompt", "a crate", "--redraws", "1", capsys=capsys)
    assert code == 0
    assert doc["seeds_tried"] == [123, 123 + 1000003] and doc["seed"] == 123 + 1000003
    assert doc["consistent"] is True and doc["left_out"] == []
    assert "drawing again" in text


def test_failing_side_view_is_left_out(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("CONCEPT_STUB_FLAW", "small:right")
    code, doc, text = run(tmp_path, "--prompt", "a crate", "--redraws", "1", capsys=capsys)
    assert code == 0
    assert [v["id"] for v in doc["views"]] == ["front", "back", "left"]
    assert [lo["id"] for lo in doc["left_out"]] == ["right"] and doc["left_out"][0]["flaws"] == ["small:right"]
    assert doc["consistent"] is False and "small:right" in doc["flaws"]
    assert len(doc["seeds_tried"]) == 2
    assert "  warn  [concept] left out right: small:right" in text


def test_side_mismatch_leaves_out_left(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("CONCEPT_STUB_FLAW", "side")
    code, doc, _ = run(tmp_path, "--prompt", "a crate", "--redraws", "0", capsys=capsys)
    assert code == 0
    assert [lo["id"] for lo in doc["left_out"]] == ["left"]


def test_failing_front_fails(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("CONCEPT_STUB_FLAW", "empty:front")
    code, doc, text = run(tmp_path, "--prompt", "a crate", capsys=capsys)
    assert code == 1
    assert doc is not None and "empty:front" in doc["flaws"]
    assert "  FAIL  [concept] front view unusable: empty:front" in text


def test_picture_route(tmp_path, capsys):
    pic = tmp_path / "hen.png"
    rgba = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(rgba).ellipse((10, 10, 50, 50), fill=(250, 250, 240, 255))
    rgba.save(pic)
    code, doc, text = run(tmp_path, "--reference", str(pic), capsys=capsys)
    assert code == 0
    assert doc["route"] == "picture" and doc["words"] is None
    assert doc["model"]["id"] == "qwen-image-edit-2511"
    assert doc["reference"]["file"] == "hen.png" and len(doc["reference"]["sha256"]) == 64
    assert doc["not_checked"] == ["facing", "likeness", "caption"]
    assert "the subject of the picture" in doc["prompt"] and doc["prompt"].startswith("Redraw")
    fed = Image.open(tmp_path / "concept/reference_in.png")
    assert fed.mode == "RGB" and fed.getpixel((0, 0)) == (200, 200, 200)  # transparency laid on the sheet grey


def test_bad_input_exits_2(tmp_path, capsys):
    assert run(tmp_path)[0] == 2  # neither words nor picture
    assert run(tmp_path, "--prompt", "x", "--background", "#FF00FF")[0] == 2
    assert run(tmp_path, "--prompt", "x", "--reference", str(tmp_path / "missing.png"))[0] == 2
    assert run(tmp_path, "--prompt", "x", seed=0)[0] == 2


def test_no_model_folder_exits_2(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("CONCEPT_DRAWER")
    monkeypatch.delenv("QWEN_IMAGE", raising=False)
    monkeypatch.setattr(drawers, "build", lambda model, progress: drawers._paths(model))
    code = R.main(["--out", str(tmp_path / "c"), "--seed", "1", "--prompt", "a crate"])
    assert code == 2
    assert "QWEN_IMAGE is not set" in capsys.readouterr().err


def test_old_outputs_cleared(tmp_path, capsys, monkeypatch):
    out = tmp_path / "concept"
    (out / "views").mkdir(parents=True)
    (out / "views" / "stale.png").write_bytes(b"x")
    (out / "concept.json").write_text("{}")
    assert run(tmp_path)[0] == 2  # bad input after the folder exists
    run(tmp_path, "--prompt", "a crate", capsys=capsys)
    assert not (out / "views" / "stale.png").exists()


def test_cli_as_make_asset_calls_it(tmp_path):
    """The exact 7.4 command line, as a subprocess from another folder."""
    env = {"CONCEPT_DRAWER": "stub", "PATH": "/usr/bin:/bin"}
    p = subprocess.run([sys.executable, str(HERE / "run.py"), "--out", str(tmp_path / "c"), "--key", "abc",
                        "--seed", "7", "--size", "384", "--background", "#C8C8C8", "--redraws", "1",
                        "--prompt", "a crate"], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    doc = json.loads((tmp_path / "c/concept.json").read_text())
    assert doc["key"] == "abc" and doc["size"] == [384, 384]


def test_several_sheets_to_pick_from(tmp_path, capsys, monkeypatch):
    """--sheets (D74): four seeds, four whole drawings, one load of the model, each drawn once even with a flaw."""
    loads, draws = [], []
    real = drawers.drawer

    def once(*a):
        loads.append(1)
        d = real(*a)
        draw = d.draw
        d.draw = lambda *x: draws.append(x[1]) or draw(*x)
        return d
    monkeypatch.setattr(drawers, "drawer", once)
    monkeypatch.setenv("CONCEPT_STUB_FLAW", "empty:left")
    out = tmp_path / "drawings"
    argv = ["--out", str(out), "--size", "384", "--redraws", "1", "--prompt", "a crate", "--sheets", "1:11:ka,2:22:kb,3:33:kc,4:44:kd"]
    assert R.main(argv) == 0
    assert (len(loads), draws) == (1, [11, 22, 33, 44])
    for k, seed, key in (("1", 11, "ka"), ("4", 44, "kd")):
        doc = json.loads((out / k / "concept/concept.json").read_text())
        assert (doc["seed"], doc["key"], doc["seeds_tried"]) == (seed, key, [seed])
        assert "empty:left" in doc["flaws"] and doc["rows"]
        assert (out / k / "concept/sheet.png").is_file() and (out / k / "concept/views/front.png").is_file()
    said = [json.loads(l.split(" ", 1)[1]) for l in capsys.readouterr().out.splitlines() if l.startswith("@progress")]
    done = [s["done"] for s in said]
    assert done == sorted(done) and done[-1] == 1.0
    assert said[0]["what"] == "Loading the drawing model" and said[-1]["what"] == "Drawing 4 of 4"
    assert [s["image"] for s in said if "image" in s][::2] == [f"drawings/{k}/concept/sheet.png" for k in (1, 2, 3, 4)]
    assert not R.PLACE
    # one bad front does not end the others or fail the run; four do
    real_main, bad = R.main, {"22"}

    def one_bad(av):
        monkeypatch.setenv("CONCEPT_STUB_FLAW", "empty:front" if av[av.index("--seed") + 1] in bad else "empty:left")
        return real_main(av)
    monkeypatch.setattr(R, "main", one_bad)
    assert R.several("1:11:ka,2:22:kb,3:33:kc,4:44:kd", argv[:-2]) == 0
    assert [v["id"] for v in json.loads((out / "2/concept/concept.json").read_text())["views"]][:1] != ["front"]
    monkeypatch.setattr(R, "main", real_main)
    monkeypatch.setenv("CONCEPT_STUB_FLAW", "empty:front")
    assert R.main(argv) == 1
    assert (out / "4/concept/concept.json").is_file()


# ---------------------------------------------------------------- the reference picture

def test_reference_on_a_colour_key_goes_grey(tmp_path):
    """The hen photo is a cut-out on flat magenta; the first real draw carried the key into every view."""
    import reference as REF

    im = Image.new("RGB", (128, 128), (214, 0, 184))
    d = ImageDraw.Draw(im)
    d.ellipse((30, 30, 98, 98), fill=(245, 240, 225))
    d.ellipse((60, 60, 70, 70), fill=(214, 0, 184))  # key colour enclosed by the subject: not the ground
    im.putpixel((30, 64), (230, 120, 205))  # a fringe pixel leaning to the key
    src, dst = tmp_path / "in.png", tmp_path / "out.png"
    im.save(src)
    info = REF.prepare(src, dst, (200, 200, 200))
    out = Image.open(dst)
    assert info["key"]["rgb"] == [214, 0, 184]
    assert out.getpixel((0, 0)) == (200, 200, 200) and out.getpixel((64, 40)) == (245, 240, 225)
    r, g, b = out.getpixel((30, 64))
    assert max(r, g, b) - min(r, g, b) < 60  # its magenta lean taken out


def test_reference_photo_with_a_real_background_is_left_alone(tmp_path):
    import reference as REF

    rng = np.random.default_rng(1)
    im = Image.fromarray(rng.integers(0, 255, (96, 96, 3), dtype=np.uint8))
    src, dst = tmp_path / "in.png", tmp_path / "out.png"
    im.save(src)
    info = REF.prepare(src, dst, (200, 200, 200))
    assert info["key"] is None
    assert np.array_equal(np.asarray(Image.open(dst)), np.asarray(im))


def test_soft_edged_cut_out_loses_its_key_fringe(tmp_path):
    """lifted.png: a cut-out whose soft edge and comb gaps carry the magenta key; laid on grey as it was, the drawer
    saw a magenta ring and lavender notches."""
    import reference as REF

    h = 96
    yy, xx = np.mgrid[:h, :h]
    r = np.hypot(yy - 48, xx - 48)
    rgba = np.zeros((h, h, 4), np.uint8)
    rgba[..., :3] = (214, 0, 190)  # the key, under the soft edge
    body = r < 28
    rgba[body, :3] = (245, 240, 225)
    rgba[..., 3] = np.clip((34 - r) / 6 * 255, 0, 255).astype(np.uint8)  # soft 6 px edge, magenta in it
    rgba[44:52, 40:56, :3] = (214, 0, 190)  # a solid gap of key colour inside (the comb's notches)
    rgba[44:52, 40:56, 3] = 255
    Image.fromarray(rgba).save(tmp_path / "cut.png")
    info = REF.prepare(tmp_path / "cut.png", tmp_path / "fed.png", (200, 200, 200))
    assert info["alpha"] and info["edge"]["fringe"] is not None and info["edge"]["keyed_out"] > 0
    fed = np.asarray(Image.open(tmp_path / "fed.png")).astype(int)
    c = fed - fed.mean(-1, keepdims=True)
    magenta = (c[..., 0] > 20) & (c[..., 2] > 10) & (c[..., 1] < -30)
    assert not magenta.any()
    assert tuple(fed[48, 48]) == (200, 200, 200)  # the keyed gap is ground now


def test_sides_facing_one_way_use_the_right_view_mirrored(tmp_path, capsys, monkeypatch):
    """Two of three real hen sheets drew both side views facing one way; four views that agree beat three."""
    monkeypatch.setenv("CONCEPT_STUB_FLAW", "same")
    code, doc, text = run(tmp_path, "--prompt", "a crate", "--redraws", "0", capsys=capsys)
    assert code == 0
    assert [v["id"] for v in doc["views"]] == ["front", "right", "back", "left"] and doc["left_out"] == []
    assert doc["mirrored"] == "left" and doc["views"][3]["mirrored_from"] == "right"
    left = np.asarray(Image.open(tmp_path / "concept/views/left.png"))
    right = np.asarray(Image.open(tmp_path / "concept/views/right.png"))
    assert (left == right[:, ::-1]).all()
    # the stub is one colour all over: nothing says which of the two is right, and the line says that
    assert doc["sides_face"] is None and "  warn  [concept] side: the two side views face the same way" in text
    assert "the left view is the right one mirrored, a guess" in text and "4 views for Generate" in text


def test_side_facing_reads_colour_not_only_the_outline():
    """Same outline, colour only at one end (a red head): the outline says nothing, the colours say which way."""
    rgb = np.full((60, 100, 3), 240, np.uint8)
    rgb[10:50, 10:90] = (230, 225, 210)
    rgb[10:25, 75:90] = (200, 20, 30)  # the head at the right
    mask = np.zeros((60, 100), bool)
    mask[10:50, 10:90] = True
    same, mirrored = S.side_facing(rgb, mask, rgb, mask)
    assert same < S.SIDE_FACE * mirrored
    same2, mirrored2 = S.side_facing(rgb, mask, rgb[:, ::-1].copy(), mask[:, ::-1].copy())
    assert mirrored2 < same2


# ---------------------------------------------------------------- which of two side views facing one way is right

CREAM, GREY_TAIL, RED, WOOD, DARK = (235, 225, 205), (90, 90, 95), (200, 30, 35), (150, 120, 90), (25, 22, 20)
OTHER = {"right": "left", "left": "right"}


def animal(d: ImageDraw.ImageDraw, x: int, y: int, view: str) -> None:
    """A hen of blocks in a 256 px cell: red face and cream breast at the front, a grey tail at the back."""
    def box(x0, y0, x1, y1, c):
        x0, x1 = (x1, x0) if x0 > x1 else (x0, x1)
        d.rectangle((x + x0, y + y0, x + x1, y + y1), fill=c)
    if view in ("front", "back"):
        box(95, 110, 160, 210, CREAM)
        box(110, 45, 145, 110, CREAM if view == "front" else GREY_TAIL)
        box(118, 40, 138, 70, RED) if view == "front" else box(125, 36, 130, 44, RED)
        return
    m = (lambda v: v) if view == "right" else (lambda v: 255 - v)
    box(m(60), 110, m(190), 210, CREAM)
    box(m(160), 45, m(205), 110, CREAM)
    box(m(185), 40, m(215), 70, RED)
    box(m(35), 60, m(85), 115, GREY_TAIL)


def cart(d: ImageDraw.ImageDraw, x: int, y: int, view: str) -> None:
    """An open barrel on a frame: dark mouth and a shaft at the front, planks at the back. No head, no tail."""
    def box(x0, y0, x1, y1, c):
        x0, x1 = (x1, x0) if x0 > x1 else (x0, x1)
        d.rectangle((x + x0, y + y0, x + x1, y + y1), fill=c)
    if view in ("front", "back"):
        box(60, 50, 195, 200, WOOD)
        if view == "front":
            box(75, 62, 180, 120, DARK)
        return
    m = (lambda v: v) if view == "right" else (lambda v: 255 - v)
    box(m(40), 50, m(200), 200, WOOD)
    box(m(170), 58, m(200), 122, DARK)  # the mouth, seen past the rim
    box(m(200), 170, m(235), 180, WOOD)


def crate(d: ImageDraw.ImageDraw, x: int, y: int, view: str) -> None:
    """A box with a door in front: its sides and back are drawn the same, and rightly so."""
    d.rectangle((x + 50, y + 50, x + 205, y + 205), fill=WOOD)
    d.rectangle((x + 50, y + 50, x + 80, y + 205), fill=(120, 95, 70))
    if view == "front":
        d.rectangle((x + 60, y + 60, x + 195, y + 205), fill=DARK)


def sheet_of(draw, **as_drawn) -> Image.Image:
    """The 2 x 2 sheet; as_drawn says which view a panel really shows: right="left" is a right panel facing left."""
    im = Image.new("RGB", (512, 512), GREY)
    for i, pid in enumerate(PANELS):
        draw(ImageDraw.Draw(im), i % 2 * 256, i // 2 * 256, as_drawn.get(pid, pid))
    return im


@pytest.mark.parametrize("draw", [animal, cart])
def test_a_good_sheet_has_no_side_flaw(draw):
    r = S.check_sheet(sheet_of(draw), creature=draw is animal)
    assert r["flaws"] == [] and not r["side_same_way"] and r["repeats"] == {}, r["checks"]


@pytest.mark.parametrize("draw", [animal, cart])
@pytest.mark.parametrize("way", ["right", "left"])
def test_the_side_view_that_fits_the_front_and_back_is_kept(tmp_path, capsys, monkeypatch, draw, way):
    """Five of nine hen seeds drew both sides facing left; the step kept the right panel, the wrong one."""
    monkeypatch.setattr(drawers, "stub_sheet", lambda *_: sheet_of(draw, right=way, left=way))
    code, doc, text = run(tmp_path, "--prompt", "a hen" if draw is animal else "a cart", "--redraws", "0", capsys=capsys)
    assert code == 0 and doc["flaws"] == ["side"] and doc["sides_face"] == way, doc["checks"]["side_ends"]
    assert doc["mirrored"] == OTHER[way] and [v["id"] for v in doc["views"]] == list(PANELS)
    got = {v["id"]: v for v in doc["views"]}
    assert got[OTHER[way]]["mirrored_from"] == way and "mirrored_from" not in got[way]
    good = sheet_of(draw)
    for i, pid in ((1, "right"), (3, "left")):  # both views now show what a good sheet would have
        a, b = np.asarray(Image.open(tmp_path / f"concept/views/{pid}.png")), np.asarray(good.crop((256, i // 2 * 256, 512, i // 2 * 256 + 256)))
        h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
        ends = [int((x[: h, :w] == DARK if draw is cart else x[: h, :w] == RED).all(-1).nonzero()[1].mean() > w / 2) for x in (a, b)]
        assert ends[0] == ends[1], pid
    assert f"the {OTHER[way]} view is the {way} one mirrored: the {way} one is the one that fits the front and back views" in text


@pytest.mark.parametrize("way", ["right", "left"])
def test_a_lone_side_view_in_the_wrong_place_is_put_right(tmp_path, capsys, monkeypatch, way):
    """A hen with stronger colours: the right panel faced left and the left one was something else again. Fed as it lay, she
    was built with two tails."""
    im = sheet_of(animal, right=way)
    d = ImageDraw.Draw(im)
    d.rectangle((256, 256, 511, 511), fill=GREY)
    d.rectangle((370, 290, 400, 470), fill=CREAM)  # no match for the other side, either way round
    monkeypatch.setattr(drawers, "stub_sheet", lambda *_: im)
    code, doc, text = run(tmp_path, "--prompt", "a hen", "--redraws", "0", capsys=capsys)
    assert code == 0 and doc["flaws"] == ["side"] and doc["turned"] == ("right" if way == "left" else None), doc["checks"]
    ids = [v["id"] for v in doc["views"]]
    assert ids == (list(PANELS) if way == "left" else ["front", "right", "back"])
    for pid in set(ids) & {"right", "left"}:
        x = np.asarray(Image.open(tmp_path / f"concept/views/{pid}.png"))
        assert ((x == RED).all(-1).nonzero()[1].mean() > x.shape[1] / 2) == (pid == "right")
    assert ("the right view was drawn facing the wrong way" in text) == (way == "left")


def test_two_ends_alike_are_not_told_apart():
    """A real cart with a plank wall at both ends had a side view whose colours pointed, weakly, the wrong way."""
    assert S.which_way({"agree": 0.6, "apart": 7.0, "side": 6.0}, {"agree": 0.6, "apart": 7.0, "side": 6.0}) is None
    assert S.which_way({"agree": 0.04, "apart": 20.0, "side": 9.0}, {"agree": 0.38, "apart": 20.0, "side": 9.0}) is None
    assert S.which_way({"agree": 0.9, "apart": 20.0, "side": 9.0}, {"agree": -0.1, "apart": 20.0, "side": 9.0}) is None
    assert S.which_way({"agree": -0.52, "apart": 27.7, "side": 11.6}, {"agree": -0.62, "apart": 27.7, "side": 11.6}) == "left"


def test_a_creature_drawn_three_times_from_the_back_is_named(tmp_path, capsys, monkeypatch):
    """Seed 1207: front, then three backs. The check said only "the two side views face the same way" and mirrored one."""
    monkeypatch.setattr(drawers, "stub_sheet", lambda *_: sheet_of(animal, right="back", left="back"))
    code, doc, text = run(tmp_path, "--prompt", "a hen", "--redraws", "0", capsys=capsys)
    assert code == 0 and doc["flaws"] == ["repeat:right", "repeat:left"] and doc["mirrored"] is None
    assert [v["id"] for v in doc["views"]] == ["front", "back"] and doc["repeats"] == {"right": "back", "left": "back"}
    assert "repeat:right: the right view is the back view again, not the side" in text
    assert "no side view is usable" in text


def test_one_repeated_side_leaves_the_other(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(drawers, "stub_sheet", lambda *_: sheet_of(animal, left="front"))
    _, doc, text = run(tmp_path, "--prompt", "a hen", "--redraws", "0", capsys=capsys)
    assert doc["flaws"] == ["repeat:left"] and [v["id"] for v in doc["views"]] == ["front", "right", "back"]
    assert "the left view is the front view again" in text and "no side view" not in text


def test_a_box_whose_sides_look_like_its_back_is_only_noted():
    r = S.check_sheet(sheet_of(crate, right="back", left="back"))
    assert set(r["repeats"]) == {"right", "left"} and "repeat" in r["notes"]
    assert not any(f.startswith("repeat") for f in r["flaws"])


def test_a_sheet_whose_sides_are_sure_beats_one_that_guesses():
    sure, guess = S.check_sheet(sheet_of(animal, right="left"), True), S.check_sheet(drawers.stub_sheet(7, 512, GREY, "same"), True)
    assert sure["flaws"] == guess["flaws"] == ["side"] and sure["faces"] == "left" and guess["faces"] is None
    assert S.score(sure) < S.score(guess)


# ---------------------------------------------------------------- each view gets its whole subject (decisions.md D71)

WHITE_TIP = (212, 210, 204)


def has(picture: np.ndarray, colour) -> int:
    return int((np.abs(picture.astype(int) - np.array(colour)).sum(-1) < 12).sum())


def four_studios(size: int = 1152, seam: int = 488) -> Image.Image:
    """Four studio pictures side by side, as Qwen-Image-2512 paints them: a wall, a lighter floor, a step between panels."""
    c = size // 2
    a = np.zeros((size, size, 3), np.float32)
    for y0 in (0, c):
        t = np.clip((np.arange(c) - c * .55) / (c * .2), 0, 1)[:, None, None]
        a[y0:y0 + c] = np.array((160, 163, 157)) * (1 - t) + np.array((206, 208, 203)) * t
    a[:, :seam] -= 6
    return Image.fromarray(a.astype(np.uint8))


def boxes_on(im: Image.Image, tail: str | None = None) -> Image.Image:
    """Four brown blocks on legs; tail="pale" gives the right one a tail over the line, its tip as pale and soft as fur."""
    from PIL import ImageFilter
    brown = (140, 75, 40)
    lay = Image.new("RGBA", im.size)
    d = ImageDraw.Draw(lay)
    for i, (x0, x1) in enumerate(((150, 310), (590, 1100), (180, 350), (500, 1040))):
        y = 576 * (i // 2)
        d.rectangle((x0, y + 90, x1, y + 380), fill=brown)
        for x in (x0, x1 - 50):
            d.rectangle((x, y + 380, x + 50, y + 530), fill=brown)
    if tail:
        d.polygon(((600, 230), (600, 300), (520, 330), (520, 260)), fill=brown)
    out = im.copy()
    if tail:  # soft enough that the grey ground grows into it
        soft = Image.new("L", im.size)
        ImageDraw.Draw(soft).ellipse((430, 258, 545, 328), fill=255)
        out.paste(WHITE_TIP, (0, 0), soft.filter(ImageFilter.GaussianBlur(8)))
    if tail:
        d.rectangle((436, 285, 442, 300), fill=brown)  # a few dark hairs at its end: the first empty band is inside the tip
    out.paste(lay.convert("RGB"), (0, 0), lay.split()[3])
    return out


def test_a_pale_tail_over_the_line_goes_back_to_its_animal():
    """The dog: her white tail tip grew into the grey ground, the cut ran through it, and it was left in the front view."""
    im = boxes_on(four_studios(), "pale")
    fg = S.subject_mask(im, S.ground_key(im))
    line = S.split_sheet(fg)["boxes"]["front"][2]
    assert 445 < line < 520 and not fg[293, 446:510].any()  # the mask does not see the tip, so the line runs through it
    r = S.check_sheet(im)
    assert has(np.asarray(im), WHITE_TIP) > 1000
    assert has(r["pictures"]["front"], WHITE_TIP) == 0
    assert r["crossed"] == ["right"] and r["split"]["boxes"]["front"][2] < 425
    assert has(r["pictures"]["right"], WHITE_TIP) == has(np.asarray(im)[:576], WHITE_TIP)
    assert not [f for f in r["flaws"] if f.split(":")[0] in ("cut", "touch", "pieces")], r["flaws"]


def test_views_no_straight_line_can_part_are_each_whole(tmp_path, capsys, monkeypatch):
    """The crocodile: the left view's snout reached over the back view's tail, and the tail under the snout."""
    tail, snout = (20, 90, 200), (28, 24, 26)  # near black: smooth and dark, but no shadow
    im = sheet_of(animal)
    d = ImageDraw.Draw(im)
    d.rectangle((150, 440, 290, 455), fill=tail)  # the back view's, 34 px into the left view's quarter
    d.rectangle((230, 330, 320, 350), fill=snout)  # the left view's, over it
    r = S.check_sheet(im, True)
    assert set(r["crossed"]) == {"back", "left"} and r["split"]["how"] == "subjects" and "crossed" in r["notes"]
    for p, mine, other in (("back", tail, snout), ("left", snout, tail)):
        assert has(r["pictures"][p], mine) == has(np.asarray(im), mine) and has(r["pictures"][p], other) == 0, p
        assert (r["pictures"][p].shape[:2]) == r["masks"][p].shape
    assert has(r["pictures"]["left"], GREY) > 0 and not any(f.startswith("touch") for f in r["flaws"])
    monkeypatch.setattr(drawers, "stub_sheet", lambda *_: im)  # and that is what is written
    _, doc, text = run(tmp_path, "--prompt", "a hen", "--redraws", "0", capsys=capsys)
    assert has(np.asarray(Image.open(tmp_path / "concept/views/back.png")), snout) == 0
    assert set(doc["crossed"]) == {"back", "left"} and "the back and left views reached over the line" in text


def test_loose_parts_of_a_thing_stay_and_a_clean_sheet_is_cut_as_before():
    im = sheet_of(cart)
    d = ImageDraw.Draw(im)
    for x, y in ((0, 0), (256, 0), (0, 256), (256, 256)):
        d.rectangle((x + 100, y + 14, x + 150, y + 30), fill=DARK)  # a knob that floats above it
        d.rectangle((x + 214, y + 90, x + 234, y + 120), fill=DARK)  # and one beside it, toward the next view
    r = S.check_sheet(im)
    old = S.split_sheet(S.subject_mask(im, S.ground_key(im)))["boxes"]
    assert r["split"]["boxes"] == old and r["crossed"] == []
    for p, (x0, y0, x1, y1) in old.items():
        assert (r["pictures"][p] == np.asarray(im)[y0:y1, x0:x1]).all(), p
    assert not [f for f in r["flaws"] if f.split(":")[0] in ("cut", "touch")]


def test_a_loose_part_that_floats_nearer_to_the_next_view_is_still_its_own():
    im = sheet_of(cart)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 255, 255), fill=GREY)
    d.rectangle((110, 50, 146, 230), fill=WOOD)
    d.rectangle((236, 100, 252, 130), fill=DARK)  # 90 px from its post, 44 from the next view's cart
    r = S.check_sheet(im)
    assert r["crossed"] == [] and has(r["pictures"]["front"], DARK) == has(np.asarray(im)[:240, :256], DARK) > 400


def test_a_subject_chopped_by_an_edge_is_a_flaw_and_its_shadow_is_not():
    whole = boxes_on(four_studios())
    assert not [f for f in S.check_sheet(whole)["flaws"] if f.startswith("cut")]
    shadow = whole.copy()  # a cast shadow that runs off the picture and up to the panel's edge
    d = ImageDraw.Draw(shadow)
    d.rectangle((1040, 1060, 1151, 1100), fill=(120, 126, 138))
    d.rectangle((310, 480, 487, 520), fill=(120, 126, 138))
    assert not [f for f in S.check_sheet(shadow)["flaws"] if f.startswith("cut")]
    off = whole.copy()  # off the picture itself
    ImageDraw.Draw(off).rectangle((1000, 700, 1151, 800), fill=(140, 75, 40))
    assert [f for f in S.check_sheet(off)["flaws"] if f.startswith("cut")] == ["cut:left"]
    panel = whole.copy()  # off its own panel: the second crocodile, a body that begins at a straight line in mid-sheet
    ImageDraw.Draw(panel).rectangle((488, 150, 600, 300), fill=(140, 75, 40))
    assert [f for f in S.check_sheet(panel)["flaws"] if f.startswith("cut")] == ["cut:right"]
    near = whole.copy()  # a round nose that ends beside that line is whole
    ImageDraw.Draw(near).ellipse((489, 150, 700, 300), fill=(140, 75, 40))
    assert not [f for f in S.check_sheet(near)["flaws"] if f.startswith("cut")]


def test_a_black_leg_chopped_by_the_edge_is_not_taken_for_ground():
    """The ground is grown in from the picture's border, and black iron is as smooth and grey as a floor: it was eaten from the foot up."""
    im = boxes_on(four_studios())
    ImageDraw.Draw(im).rectangle((900, 900, 940, 1151), fill=(34, 35, 34))
    fg = S.subject_mask(im, S.ground_key(im))
    assert fg[1110:1150, 905:935].all()
    assert [f for f in S.check_sheet(im)["flaws"] if f.startswith("cut")] == ["cut:left"]


def test_a_cut_off_subject_is_drawn_again_once_then_used_with_a_warning(tmp_path, capsys, monkeypatch):
    bad = sheet_of(cart)
    ImageDraw.Draw(bad).rectangle((490, 100, 511, 140), fill=WOOD)
    ImageDraw.Draw(bad).rectangle((235, 170, 490, 180), fill=WOOD)
    ImageDraw.Draw(bad).rectangle((490, 100, 494, 180), fill=WOOD)
    sheets = [bad, sheet_of(cart)]
    monkeypatch.setattr(drawers, "stub_draw", lambda *a: sheets[min(a[5], len(sheets) - 1)])
    _, doc, _ = run(tmp_path / "a", "--prompt", "a cart", "--redraws", "1", capsys=capsys)
    assert len(doc["seeds_tried"]) == 2 and doc["flaws"] == []
    monkeypatch.setattr(drawers, "stub_draw", lambda *a: bad)
    code, doc, text = run(tmp_path / "b", "--prompt", "a cart", "--redraws", "1", capsys=capsys)
    assert code == 0 and len(doc["seeds_tried"]) == 2 and "cut:right" in doc["flaws"]
    assert "right" in [v["id"] for v in doc["views"]] and "cut:right: the right view is cut off at the edge of its picture" in text


def test_two_views_that_touch_are_a_flaw_but_still_used(tmp_path, capsys, monkeypatch):
    im = sheet_of(animal)
    ImageDraw.Draw(im).rectangle((150, 150, 330, 170), fill=CREAM)  # a bar from the front view to the right one
    monkeypatch.setattr(drawers, "stub_sheet", lambda *_: im)
    code, doc, text = run(tmp_path, "--prompt", "a hen", "--redraws", "1", capsys=capsys)
    assert code == 0 and {"touch:front", "touch:right"} <= set(doc["flaws"]) and len(doc["seeds_tried"]) == 2
    assert "the front view runs into the view beside it" in text and "front" in [v["id"] for v in doc["views"]]
