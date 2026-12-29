"""stages/generate/source.py: the fail-fast source check and grounding. Synthetic meshes always; the trial hens when
PIPELINE_ASSETS has them (docs/generator.md section 2)."""
from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import meshes
import source

SRC = Path(__file__).resolve().parents[1] / "source.py"
ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or Path(__file__).resolve().parents[4] / "pipeline-assets")
TRIALS = ASSETS / "gen" / "trellis-cpp-pwilkin-" / "out"


def check(tmp_path, glb_bytes_or_path, *flags, name="m"):
    """Most meshes here are not 1 m long, so the missing end and the holes are looked for only where a test says so."""
    if "--hole-share" not in flags:
        flags += ("--hole-share", "null")
    if isinstance(glb_bytes_or_path, (bytes, bytearray)):
        f = tmp_path / f"{name}.glb"
        f.write_bytes(glb_bytes_or_path)
    else:
        f = glb_bytes_or_path
    out, rep = tmp_path / f"{name}_out", tmp_path / f"{name}.json"
    p = subprocess.run([sys.executable, "-B", str(SRC), "--shape", str(f), "--paint", str(f), "--out", str(out), "--report", str(rep), *flags],
                       capture_output=True, text=True)
    assert "Traceback" not in p.stderr, p.stderr
    return p, json.loads(rep.read_text()), out


HOLES = ("--hole-share", "0.1")


def status(rep, word):
    return next(r["status"] for r in rep["rows"] if word in r["text"])


def test_card_fails_flat(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.card()), "--generated")
    assert p.returncode == 1 and status(rep, "flat card") == "FAIL" and rep["box_ratio"] < 0.01


def test_a_card_thicker_than_the_limit_fails_against_the_drawing(tmp_path):
    """A real one (the hen built from its front view only) measured 0.022, over flat_ratio 0.02."""
    made = meshes.glb(*meshes.card(thick=0.015))
    p, rep, _ = check(tmp_path, made, "--generated", "--views", str(views(tmp_path)))
    assert p.returncode == 1 and status(rep, "flat card") == "FAIL" and rep["box_ratio"] > 0.02 and "where the drawing has" in p.stdout, p.stdout
    p, _, _ = check(tmp_path, made, "--generated")  # no drawing to hold it to
    assert p.returncode == 0 and "not flat" in p.stdout


def test_a_subject_drawn_thin_may_be_thin(tmp_path):
    door = meshes.box((0.9, 2.0, 0.05))
    p, rep, _ = check(tmp_path, meshes.glb(*door), "--generated", "--views", str(prop_views(tmp_path, door)))
    assert p.returncode == 0 and status(rep, "not flat") == "ok" and rep["thin_side"], p.stdout


def test_a_thin_thing_whose_side_is_drawn_at_an_angle_is_a_warn(tmp_path):
    """The five-bar gate: 0.094 thick, both side views drawn three-quarter on and 0.88 of the height wide."""
    gate, askew = meshes.box((1.0, 0.8, 0.1)), meshes.box((1.0, 0.8, 0.7))
    p, rep, _ = check(tmp_path, meshes.glb(*gate), "--generated", "--views", str(prop_views(tmp_path, askew)))
    assert p.returncode == 0 and status(rep, "thinner than drawn") == "warn", p.stdout


@pytest.mark.parametrize("built", (0, 90, 180, 270))
def test_side_views_drawn_at_an_angle_do_not_leave_a_thin_thing_edge_on(tmp_path, built):
    """The five-bar gate: front and back drawn right, both sides three-quarter on, the mesh built a quarter turn off."""
    parts = [meshes.box((0.1, 0.8, 0.1), (x, 0.4, 0)) for x in (-0.5, 0.5)] + [meshes.box((1.0, 0.06, 0.04), (0, y, 0)) for y in (0.1, 0.7)]
    gate = meshes.join(*parts, meshes.box((0.3, 0.3, 0.04), (0.3, 0.4, 0)))  # lopsided, as a hinge or a brace is
    askew = meshes.join(gate, meshes.box((0.1, 0.8, 0.8), (0.5, 0.4, 0)))  # seen from the side: 0.8 wide where the gate is 0.1
    az = {"front": 0, "left": 90, "back": 180, "right": 270}
    rec = views(tmp_path, draw=lambda v: meshes.prop_view(gate if v in ("front", "back") else askew, az[v]))
    V, F = gate
    c, w = round(np.cos(np.radians(built))), round(np.sin(np.radians(built)))
    made = meshes.glb((V @ np.array([[c, 0, w], [0, 1, 0], [-w, 0, c]], float).T).astype(np.float32), F)
    p, rep, _ = check(tmp_path, made, "--generated", "--views", str(rec))
    assert p.returncode == 0 and rep["facing"]["turned"] == (360 - built) % 360, p.stdout
    assert "the drawn side views fit no side of the mesh" in p.stdout


def with_sheet():
    """The real fault on a block animal: an upright double-sided sheet on its middle plane, through the body and out of it."""
    V, F = meshes.plane((1.2, 0.8))
    return meshes.join(meshes.long_animal(), (np.c_[V[:, 2], V[:, 1] + 0.6, V[:, 0]], F))


def test_the_sheet_fails_against_the_drawn_views(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*with_sheet()), "--generated", "--views", str(views(tmp_path)))
    assert p.returncode == 1 and status(rep, "a sheet through the middle") == "FAIL", p.stdout
    assert rep["sheet"]["through"] > 0.3 and rep["sheet"]["undrawn"] > 0.2 and "facing not checked: the source is broken" in p.stdout


def test_the_sheet_warns_without_drawn_views(tmp_path):
    for flags in (("--generated",), ()):
        p, rep, _ = check(tmp_path, meshes.glb(*with_sheet()), *flags)
        assert p.returncode == 0 and status(rep, "a sheet through the middle") == "warn" and "no drawn views to check it against" in p.stdout


def test_a_dropped_model_never_fails_on_a_sheet(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*with_sheet()), "--views", str(views(tmp_path)))
    assert p.returncode == 0 and status(rep, "a sheet through the middle") == "warn"


def test_a_sheet_wholly_inside_is_not_this_fault(tmp_path):
    """It is never seen, and a thin box part measures the same."""
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.join(meshes.box((0.4, 0.5, 0.6)), meshes.plane())), "--generated")
    assert p.returncode == 0 and rep["slab"]["share"] > 0.03 and rep["sheet"]["out"] == 0 and status(rep, "no sheet through") == "ok"


def prop_views(tmp_path, mesh, ids=("front", "left", "back", "right")) -> Path:
    az = {"front": 0, "left": 90, "back": 180, "right": 270}
    return views(tmp_path, ids, draw=lambda v: meshes.prop_view(mesh, az[v]))


@pytest.mark.parametrize("prop", meshes.PROPS, ids=lambda f: f.__name__)
def test_props_have_no_sheet(tmp_path, prop):
    """Each has more than the 3% that used to fail it. Alone, dropped, and with its drawing."""
    mesh = prop()
    glb = meshes.glb(*mesh)
    for name, flags in (("alone", ("--generated",)), ("dropped", ()), ("drawn", ("--generated", "--views", str(prop_views(tmp_path, mesh))))):
        p, rep, _ = check(tmp_path, glb, *flags, name=name)
        assert p.returncode == 0 and status(rep, "no sheet through the middle") == "ok", p.stdout
        assert rep["slab"]["share"] > 0.03


def test_a_blade_like_the_sheet_is_settled_by_the_drawing(tmp_path):
    mesh = meshes.saw_table()
    _, rep, _ = check(tmp_path, meshes.glb(*mesh), "--generated", name="alone")
    assert status(rep, "a sheet through the middle") == "warn"
    p, rep, _ = check(tmp_path, meshes.glb(*mesh), "--generated", "--views", str(prop_views(tmp_path, mesh)), name="drawn")
    assert p.returncode == 0 and status(rep, "as it does in the drawn views") == "ok", p.stdout


def big_sheet(mesh):
    """A sheet half as large again as the prop, upright through its middle."""
    V = mesh[0]
    lo, hi = V.min(0), V.max(0)
    S, F = meshes.box((*(hi - lo)[:2] * 1.5, 0.004), (lo + hi) / 2)
    return meshes.join(mesh, (S, F))


@pytest.mark.parametrize("turned", [0, 90])
def test_a_sheet_far_larger_than_the_body_fails(tmp_path, turned):
    """Most of it is outside the body, so hardly any of it runs through: the drawings showing none of it settle it."""
    V, F = big_sheet(meshes.chair())
    made, rec = meshes.glb(TURNED[turned](V), F), str(prop_views(tmp_path, meshes.chair()))
    p, rep, _ = check(tmp_path, made, "--generated", "--views", rec)
    assert p.returncode == 1 and status(rep, "show the model without it") == "FAIL", p.stdout
    assert rep["sheet"]["through"] < 0.2 and rep["sheet"]["out"] > 1
    p, rep, _ = check(tmp_path, made, "--views", rec, name="dropped")
    assert p.returncode == 0 and status(rep, "a sheet through the middle") == "warn"


@pytest.mark.parametrize("prop", [meshes.sign, meshes.flag, meshes.sailboat], ids=lambda f: f.__name__)
def test_a_large_thin_part_drawn_too_small_does_not_fail(tmp_path, prop):
    """A real board, flag or sail sticks out as far as that sheet does. Drawn at half its size it may warn, no more."""
    V, F = prop()
    drawn, part = V.copy(), slice(2 * 486, 3 * 486)  # the third box is the thin part; 486 vertices a box
    mid = V[part].mean(0)
    drawn[part] = (V[part] - mid) * 0.5 + mid
    p, rep, _ = check(tmp_path, meshes.glb(V, F), "--generated", "--views", str(prop_views(tmp_path, (drawn, F))))
    assert p.returncode == 0 and rep["sheet"]["out"] > 1, p.stdout


def test_a_sail_seen_only_edge_on_does_not_fail(tmp_path):
    """The front view alone shows the hull and the mast: it cannot say the sail was not drawn."""
    boat = meshes.sailboat()
    p, rep, _ = check(tmp_path, meshes.glb(*boat), "--generated", "--views", str(prop_views(tmp_path, boat, ("front", "back"))))
    assert p.returncode == 0 and rep["sheet"]["out"] > 1 and rep["sheet"]["left_out"] is None, p.stdout


@pytest.mark.parametrize("mesh", ["box", "sphere", "crate"])
def test_solids_pass(tmp_path, mesh):
    V, F = {"box": meshes.box((0.4, 0.5, 0.6)), "sphere": meshes.sphere(), "crate": meshes.crate()}[mesh]
    p, rep, out = check(tmp_path, meshes.glb(V, F), "--generated")
    assert p.returncode == 0, p.stdout
    assert status(rep, "not flat") == "ok" and status(rep, "no sheet through") == "ok"
    assert "note  [source] facing not checked: longest axis" in p.stdout
    assert not out.exists(), "without --ground nothing is written"


def test_dropped_model_warns_instead(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.card()))
    assert p.returncode == 0 and status(rep, "flat card") == "warn"
    assert "  warn  [source] flat card" in p.stdout


def test_faces_over_the_limit_always_fail(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.sphere()), "--max-faces", "100")
    assert p.returncode == 1 and "reduce it to 100 faces first" in p.stdout


def test_null_turns_the_checks_off(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.card()), "--generated", "--flat-ratio", "null", "--sheet-share", "null")
    assert p.returncode == 0 and "flat not checked" in p.stdout and "sheet through the middle not checked" in p.stdout


# a missing end and holes (holes.py): hollow bodies with the generator's thin double skin, 1 m long ---------------------------------
LONG, TALL = (1.0, 0.5, 0.5), (0.5, 1.0, 0.5)  # a quarter of the room of a ball 1 m wide, so a quarter of the time


def mouth(r):
    """No skin within r of the axis at the top of a LONG body."""
    return lambda D: (D[:, 1] > 0) & (np.hypot(D[:, 0] * LONG[0], D[:, 2] * LONG[2]) / 2 < r)


def look(mesh, limit=0.1):
    """holes.look as source.py calls it, without the rest of the step: (the measures, the statuses of its lines)."""
    m, rows = source.holes.look(mesh[0][mesh[1]], limit)
    return m, [s for s, _ in rows]


def levels(rep):
    """What the two checks said: {status: text}, whatever the others said."""
    return [(r["status"], r["text"]) for r in rep["rows"] if any(w in r["text"] for w in ("missing", "length", "hole", "hollow"))]


def test_a_whole_hollow_body_passes(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.shell(size=LONG)), "--generated", *HOLES)
    assert p.returncode == 0, p.stdout
    assert status(rep, "no end missing") == "ok" and status(rep, "no way into a closed hollow body") == "ok", p.stdout
    assert "Open parts and thin ones are not judged" in p.stdout
    assert (rep["longest"], rep["open_share"], rep["open_share_big"], rep["hole_share"]) == (1.0, 0.0, None, 0.1)


def test_a_cut_off_end_fails(tmp_path):
    """A long body with its last tenth gone, closed over or left open."""
    p, rep, out = check(tmp_path, meshes.glb(*meshes.shell(lambda D: D[:, 1] > 0.8, TALL)), "--generated", "--ground", *HOLES)
    assert p.returncode == 1 and status(rep, "an end is missing") == "FAIL" and rep["longest"] == pytest.approx(0.9, abs=0.01), p.stdout
    assert status(rep, "a big hole") == "FAIL" and not out.exists(), "both are said, and nothing goes on from it"
    assert "Make it again" in p.stdout and "facing not checked" in p.stdout
    assert max(rep["stops_short"]) == pytest.approx(0.1, abs=0.01) and "stops 0.10 m short of its place at one end and 0.00 m at the other" in p.stdout


def test_a_whole_model_built_small_is_not_missing_an_end(tmp_path):
    """A whole stone golem came out 0.936 m tall and was refused. How big a model comes out is the generator's habit, not a rule: a
    whole one stands in the middle of the box, one that lost an end does not."""
    p, rep, out = check(tmp_path, meshes.glb(*meshes.shell(size=(0.5, 0.936, 0.5))), "--generated", "--ground", *HOLES)
    assert p.returncode == 0 and status(rep, "no end cut off that can be seen: 0.94 m long") == "ok" and out.exists(), p.stdout
    assert rep["stops_short"] == [pytest.approx(0.032, abs=1e-3)] * 2
    # smaller than any whole one seen: used, but said
    assert look(meshes.shell(size=(0.5, 0.85, 0.5)))[1] == ["warn", "ok"]
    # a long body with a third gone: another side, in the middle, is the longest now
    assert look(meshes.box((0.3, 0.8, 0.7), (0, 0, -0.15)), limit=1)[1][0] == "FAIL"
    # one that leans out to the front, but reaches no wall there: whole
    assert look(meshes.box((0.4, 0.936, 0.3), (0, 0, 0.1)), limit=1)[1][0] == "ok"
    # as wide as it is tall, and one arm gone: the height is the longest now
    assert look(meshes.box((0.84, 0.936, 0.3), (0.05, 0, 0)), limit=1)[1][0] == "FAIL"
    # the same small body with its top gone is still caught
    V, F = meshes.shell(lambda D: D[:, 1] > 0.8, (0.5, 0.936, 0.5))
    assert look((V, F))[1][0] == "FAIL"


@pytest.mark.parametrize("ends, said", (((0.001, 0.184), "FAIL"), ((0.089, -0.002), "FAIL"), ((0.067, 0.022), "ok"), ((0.033, 0.031), "ok"), ((0.0154, 0.0442), "ok"), ((0.001, 0.024), "ok")))
def test_the_sources_the_limits_came_from(ends, said):
    """How far each stopped from the box's two walls: a dog with no back end, a pig with no tail; a whole lamp, two golems and a hen."""
    long = 1 - sum(ends)
    m, rows = look(meshes.box((0.4, long, 0.4), (0, ends[0] - 0.5 + long / 2, 0)), limit=1)
    assert rows[0] == said and m["stops_short"] == pytest.approx(sorted(ends), abs=1e-3)


@pytest.mark.parametrize("size, said", ((0.92, "FAIL"), (0.94, "FAIL"), (0.96, "ok"), (1.04, "ok"), (1.06, "note")))
def test_how_short_is_too_short(size, said):
    m, rows = look(meshes.box((size, 0.5, 0.5), ((size - 1) / 2, 0, 0)), limit=1)  # one end at the wall; 1: no ball is rolled
    assert rows[0] == said and m["longest"] == pytest.approx(size)


def test_the_limit_is_the_one_that_was_set(tmp_path, monkeypatch):
    """0.4 of the skin reached by the small ball, 0.3 by the large one."""
    monkeypatch.setattr(source.holes, "open_share", lambda T, ball, ground=0.0: 0.4 if ball == source.holes.WARN_BALL else 0.3)
    monkeypatch.setattr(source.holes, "skin_share", lambda T: 1.0)
    body = meshes.box((1, 0.5, 0.5))
    assert [look(body, limit)[1][1] for limit in (0.2, 0.35, 0.5)] == ["FAIL", "warn", "ok"]
    f, rep = tmp_path / "m.glb", tmp_path / "m.json"
    f.write_bytes(meshes.glb(*body))
    for limit, code in ((0.25, 1), (0.35, 0)):  # and source.py hands it on
        assert source.main(["--shape", str(f), "--paint", str(f), "--out", str(tmp_path / "o"), "--report", str(rep), "--generated",
                            "--hole-share", str(limit)]) == code
        assert json.loads(rep.read_text())["hole_share"] == limit


@pytest.mark.parametrize("turn", (0, 90, 37))
def test_a_big_hole_fails_whichever_way_it_faces(turn):
    V, F = meshes.shell(mouth(0.15), LONG)
    c, w = np.cos(np.radians(turn)), np.sin(np.radians(turn))
    V = V @ np.array([[1, 0, 0], [0, c, -w], [0, w, c]]).T  # the hole from the top towards the side
    m, said = look((V, F))
    assert said == ["ok", "FAIL"] and m["open_share"] > 0.8 and m["open_share_big"] > 0.8


def test_a_middling_hole_is_a_warn(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.shell(mouth(0.04), LONG)), "--generated", *HOLES)
    assert p.returncode == 0 and status(rep, "a hole into the hollow body") == "warn", p.stdout
    assert rep["open_share"] > 0.8 and rep["open_share_big"] < 0.1


def test_small_slits_pass():
    """Six slits up the sides, each about 0.02 m wide and 0.5 m long."""
    slits = lambda D: (abs(D[:, 1]) < 0.5) & (np.degrees(np.arctan2(D[:, 2], D[:, 0])) % 60 < 4.5)
    V, F = meshes.shell(slits, TALL)
    assert source.holes.open_share(V[F], 0.006) > 0.5, "they go right through: a ball 0.012 m wide gets in"
    m, said = look((V, F))
    assert said == ["ok", "ok"] and m["open_share"] < 0.01


@pytest.mark.parametrize("name", ("tub", "sword", "plate", "flag", "sign", "shelf", "thin_table", "cart"))
def test_open_and_thin_things_are_no_hole(name):
    """The tub is open by design, with a wall 0.02 m thick. The others have sheets that can be touched on both faces."""
    mesh = {"tub": lambda: meshes.shell(lambda D: D[:, 1] > 0, wall=0.02), "plate": lambda: meshes.box((1, 0.6, 0.01)),
            "sword": lambda: meshes.join(meshes.box((0.05, 0.8, 0.008), (0, 0.6, 0)), meshes.box((0.2, 0.03, 0.03), (0, 0.2, 0)), meshes.box((0.03, 0.2, 0.03), (0, 0.1, 0)))}
    made = meshes.one_metre(mesh.get(name, getattr(meshes, name, None))())
    m, said = look(made)
    assert m["open_share"] < 0.01 and m["longest"] == 1.0
    # most are not walled as a generated model is, and the line says the holes were not looked for
    assert said == ["ok", "ok" if name in ("flag", "sign") else "note"]


def test_a_real_bowl_as_thin_as_the_skin_fails(tmp_path):
    """Known and wrong: nothing in the mesh tells it from the fault. The line says so and names the way out."""
    bowl = meshes.glb(*meshes.shell(lambda D: D[:, 1] > 0, LONG))
    p, rep, _ = check(tmp_path, bowl, "--generated", *HOLES)
    assert p.returncode == 1 and status(rep, "a big hole") == "FAIL" and "it may be right: set hole_share to 1" in p.stdout
    assert "meant to be open (a bucket" in p.stdout and "Make it again" in p.stdout
    p, rep, _ = check(tmp_path, bowl, "--generated", "--hole-share", "1")
    assert p.returncode == 0 and [s for s, _ in levels(rep)] == ["ok", "note"], "a missing end is still looked for"


def test_a_building_is_open_underneath(tmp_path):
    """A house has no floor: as a prop that is a big hole, as a building (stages/common/kinds.py) it stands on the ground."""
    house = meshes.glb(*meshes.shell(lambda D: D[:, 1] < -0.9, LONG))
    p, rep, _ = check(tmp_path, house, "--generated", *HOLES)
    assert p.returncode == 1 and status(rep, "a big hole") == "FAIL", p.stdout
    p, rep, _ = check(tmp_path, house, "--generated", *HOLES, "--kind", "building")
    assert p.returncode == 0 and status(rep, "above the lowest 0.05 m") == "ok" and rep["kind"] == "building", p.stdout
    # a hole in its roof still fails
    roofless = meshes.glb(*meshes.shell(lambda D: (D[:, 1] < -0.9) | mouth(0.15)(D), LONG))
    p, rep, _ = check(tmp_path, roofless, "--generated", *HOLES, "--kind", "building")
    assert p.returncode == 1 and status(rep, "a big hole into the hollow body above the lowest") == "FAIL", p.stdout


def test_a_plants_big_hole_is_a_warn(tmp_path):
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.shell(mouth(0.15), LONG)), "--generated", *HOLES, "--kind", "plant")
    assert p.returncode == 0 and status(rep, "a big hole") == "warn" and "A plant's leaves" in p.stdout, p.stdout


def test_another_size(tmp_path):
    """2.9 m is not a mesh as the generator builds it: nothing can be said of it."""
    made = meshes.one_metre(meshes.shell(mouth(0.15), LONG), 2.9)
    p, rep, _ = check(tmp_path, meshes.glb(*made), "--generated", *HOLES)
    assert p.returncode == 0 and [s for s, _ in levels(rep)] == ["note"] and rep["longest"] == pytest.approx(2.9, abs=1e-3), p.stdout


def test_a_dropped_model_is_not_held_to_them_and_null_turns_them_off(tmp_path):
    V, F = meshes.one_metre(meshes.shell(mouth(0.15), LONG), 0.8)
    broken = meshes.glb(V - [0.1, 0, 0], F)  # its other end at the wall of the generator's box
    p, rep, _ = check(tmp_path, broken, "--generated", *HOLES)
    assert p.returncode == 1 and [s for s, _ in levels(rep)] == ["FAIL", "FAIL"]
    p, rep, _ = check(tmp_path, broken, *HOLES)
    assert p.returncode == 0 and not levels(rep) and rep["longest"] is None, p.stdout
    p, rep, _ = check(tmp_path, broken, "--generated", "--hole-share", "null")
    assert p.returncode == 0 and levels(rep) == [("note", "missing ends and holes not checked (setting hole_share is null)")], p.stdout


def test_ground_moves_the_vertices(tmp_path):
    V, F = meshes.box((0.4, 0.5, 0.6))
    V[:, 1] -= 0.4
    p, rep, out = check(tmp_path, meshes.glb(V, F), "--generated", "--ground")
    assert p.returncode == 0 and "stood on the ground (moved up 0.650)" in p.stdout
    for f in ("shape.glb", "paint.glb"):
        g = source.GLB.load(out / f)
        P = g.accessor(0)
        assert abs(P[:, 1].min()) < 1e-6 and g.J["accessors"][0]["min"][1] == pytest.approx(0, abs=1e-6)
        assert np.allclose(P[:, [0, 2]], V[:, [0, 2]]) and "translation" not in g.J["nodes"][0]


def test_ground_under_a_node_transform(tmp_path):
    """The offset is world-space: a scaled node gets its vertices moved by the local equivalent."""
    V, F = meshes.box()
    g = source.GLB.read(meshes.glb(V, F))
    J = g.J
    J["nodes"][0]["scale"] = [2, 2, 2]
    f = tmp_path / "s.glb"
    f.write_bytes(source.GLB.from_json(J, g.bin).to_bytes())
    p, rep, out = check(tmp_path, f, "--ground")
    assert p.returncode == 0
    m = source.measure(source.GLB.load(out / "shape.glb"))
    assert abs(m["min"][1]) < 1e-5


# facing (docs/generator.md section 7.6) -------------------------------------------------------------------------------------
GEN = ("--generated",)
TURNED = {0: lambda V: V, 90: lambda V: np.c_[V[:, 2], V[:, 1], -V[:, 0]], 180: lambda V: np.c_[-V[:, 0], V[:, 1], -V[:, 2]],
          270: lambda V: np.c_[-V[:, 2], V[:, 1], V[:, 0]]}  # written out: +Z goes to +X, -Z, -X


def views(tmp_path, ids=("front", "left", "back", "right"), draw=meshes.animal_view) -> Path:
    d = tmp_path / "generate" / "in"
    d.mkdir(parents=True, exist_ok=True)
    for v in ids:
        (d / f"{v}.png").write_bytes(meshes.png(draw(v)))
    az = {"front": 0, "left": 90, "back": 180, "right": 270}
    rec = tmp_path / "generate" / "generate.json"
    rec.write_text(json.dumps({"views": [{"id": v, "file": f"in/{v}.png", "azimuth": az[v]} for v in ids]}))
    return rec


def animal(built=0, plain=False):
    """(the +Z animal's vertices, it as a GLB built facing `built`), painted unless plain."""
    V, F = meshes.long_animal()
    return V, meshes.glb(TURNED[built](V), F, paint=None if plain else meshes.animal_paint(V))


@pytest.mark.parametrize("built", [0, 90, 180, 270])
def test_a_sideways_mesh_is_turned_to_the_drawn_front(tmp_path, built):
    V, made = animal(built)
    p, rep, out = check(tmp_path, made, *GEN, "--views", str(views(tmp_path)))
    assert p.returncode == 0 and "warn" not in p.stdout, p.stdout
    assert status(rep, "faces +z") == "ok" and rep["facing"]["turned"] == (360 - built) % 360, rep["facing"]
    for f in ("shape.glb", "paint.glb"):
        g = source.GLB.load(out / f)
        assert np.allclose(g.accessor(0), V, atol=1e-6), "the vertices are the +Z animal's again"
        assert g.J["accessors"][0]["max"] == pytest.approx(V.max(0).tolist(), abs=1e-6)
        assert "rotation" not in g.J["nodes"][0] and "matrix" not in g.J["nodes"][0]


def test_the_declared_front_is_where_it_ends_up(tmp_path):
    V, made = animal(90)
    p, rep, out = check(tmp_path, made, *GEN, "--ground", "--views", str(views(tmp_path)), "--front=-z")
    assert p.returncode == 0 and status(rep, "faces -z") == "ok" and rep["facing"]["turned"] == 90
    assert np.allclose(source.GLB.load(out / "shape.glb").accessor(0), TURNED[180](V), atol=1e-6)


def test_one_side_view_is_enough(tmp_path):
    _, rep, _ = check(tmp_path, animal(270)[1], *GEN, "--views", str(views(tmp_path, ("front", "right"))))
    assert rep["facing"]["turned"] == 90 and status(rep, "faces +z") == "ok", rep["facing"]


SWAP = {"right": "left", "left": "right"}


@pytest.mark.parametrize("built", [0, 90, 180, 270])
def test_swapped_side_views_do_not_turn_it_backwards(tmp_path, built):
    """Outline and colour of both side views say the tail is the front; the front and back views know better."""
    V, made = animal(built)
    p, rep, out = check(tmp_path, made, *GEN, "--views", str(views(tmp_path, draw=lambda v: meshes.animal_view(SWAP.get(v, v)))))
    assert p.returncode == 0 and status(rep, "facing unclear") == "warn" and "say the opposite end is the front" in p.stdout, p.stdout
    assert np.allclose(source.GLB.load(out / "shape.glb").accessor(0), V, atol=1e-6), rep["facing"]
    right = (360 - built) % 360
    assert rep["facing"]["end"][str((right + 180) % 360)] > rep["facing"]["end"][str(right)] + 0.05, "the side outlines alone are wrong"


def concept_views(tmp_path, monkeypatch, draw) -> tuple[dict, Path]:
    """draw's four pictures through the real concept step (no model: its stub drawer hands over this sheet), and what it
    leaves cut off the grey as generate would: (concept.json, generate.json)."""
    monkeypatch.setenv("CONCEPT_DRAWER", "stub")
    spec = importlib.util.spec_from_file_location("concept_run", SRC.parents[1] / "concept" / "run.py")
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)

    def sheet(seed, size, background, flaw=""):
        im, half = Image.new("RGB", (size, size), background), size // 2
        for i, v in enumerate(("front", "right", "back", "left")):
            view = Image.fromarray(draw(v)).resize((half, half), Image.NEAREST)
            im.paste(view, (i % 2 * half, i // 2 * half), view)
        return im
    monkeypatch.setattr(run.drawers, "stub_sheet", sheet)
    out = tmp_path / "concept"
    assert run.main(["--out", str(out), "--key", "k", "--seed", "1", "--size", "512", "--redraws", "0", "--prompt", "a cow"]) == 0
    doc = json.loads((out / "concept.json").read_text())

    def cut(v):
        px = np.asarray(Image.open(out / "views" / f"{v}.png").convert("RGBA")).copy()
        px[(abs(px[..., :3].astype(int) - 200).sum(-1) < 12)] = 0
        return px
    return doc, views(tmp_path, [v["id"] for v in doc["views"]], cut)


@pytest.mark.parametrize("both", ["left", "right"])
def test_both_side_views_drawn_facing_one_way(tmp_path, monkeypatch, both):
    """The concept step keeps the side view that fits the front and back views and mirrors it into the other, so the set
    agrees whichever was wrong: the mesh comes out facing front and the line says so without a doubt. It used to keep the
    right one always, which reversed both sides when they faced left."""
    doc, rec = concept_views(tmp_path, monkeypatch, lambda v: meshes.animal_view(both if v in SWAP else v))
    assert doc["sides_face"] == both and doc["mirrored"] == SWAP[both]
    V, made = animal(180)
    p, rep, out = check(tmp_path, made, *GEN, "--views", str(rec))
    assert status(rep, "faces +z") == "ok", p.stdout
    assert rep["facing"]["turned"] == 180 and np.allclose(source.GLB.load(out / "shape.glb").accessor(0), V, atol=1e-6)


def test_alike_front_and_back_goes_by_the_sides_and_says_so(tmp_path):
    """One colour all over: front and back say nothing, the side outlines do. The best guess, and a warn."""
    V, made = animal(90, plain=True)
    rec = views(tmp_path, draw=lambda v: meshes.animal_view(v, plain=True))
    p, rep, _ = check(tmp_path, made, *GEN, "--views", str(rec))
    assert rep["facing"]["turned"] == 270 and rep["facing"]["colour"]["front_back"] is None
    assert status(rep, "facing unclear") == "warn" and "went by the side views alone" in p.stdout


def test_a_back_drawn_as_a_second_front_warns(tmp_path):
    rec = views(tmp_path, draw=lambda v: meshes.animal_view("front" if v == "back" else v))
    p, rep, _ = check(tmp_path, animal(180)[1], *GEN, "--views", str(rec))
    assert rep["facing"]["turned"] == 180 and status(rep, "facing unclear") == "warn", p.stdout


def test_front_and_back_colours_are_enough(tmp_path):
    """A long box with a red front and a brown back, alike at both ends from the side: the sides say nothing, and that is sure."""
    V, F = meshes.box((0.28, 0.5, 1.08))
    made = meshes.glb(TURNED[180](V), F, paint=(np.where(V[:, 2] > 0.5, 2, np.where(V[:, 2] < -0.5, 1, 0)), (meshes.PLAIN, meshes.DARK, meshes.RED)))

    def draw(v):
        px = np.zeros((128, 128, 4), np.uint8)
        wide = v in ("left", "right")
        px[40:90, (10 if wide else 50):(118 if wide else 78)] = (*{"front": meshes.RED, "back": meshes.DARK}.get(v, meshes.PLAIN), 255)
        return px
    p, rep, _ = check(tmp_path, made, *GEN, "--views", str(views(tmp_path, draw=draw)))
    assert rep["facing"]["turned"] == 180 and status(rep, "faces +z") == "ok", p.stdout


@pytest.mark.parametrize("strip", ["material", "image", "uv"])
def test_a_paint_without_readable_colours_still_answers(tmp_path, strip):
    _, made = animal(180)
    g = source.GLB.read(made)
    J = g.J
    if strip == "material":
        del J["materials"], J["meshes"][0]["primitives"][0]["material"]
    elif strip == "image":
        J["images"][0] = {"uri": "elsewhere.png"}
    else:
        del J["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]
    p, rep, _ = check(tmp_path, source.GLB.from_json(J, g.bin).to_bytes(), *GEN, "--views", str(views(tmp_path)))
    assert rep["facing"]["turned"] == 180 and status(rep, "have no colours to tell them apart") == "warn", p.stdout


@pytest.mark.parametrize("stretch, off", [((1, 1, 1), None), ((1, 1, 1.35), "length"), ((1, 1, 0.7), "length"), ((1.4, 1, 1), "width"), ((1, 1.3, 1), "length")])
def test_proportions_against_the_drawing(tmp_path, stretch, off):
    V, F = meshes.long_animal()
    made = meshes.glb(TURNED[90](V * stretch), F, paint=meshes.animal_paint(V))
    p, rep, _ = check(tmp_path, made, *GEN, "--views", str(views(tmp_path)))
    assert rep["facing"]["turned"] == 270 and status(rep, "proportions") == ("warn" if off else "ok"), p.stdout
    assert (source.facing.off(rep["facing"]["proportions"]) or [None])[-1] == off


def test_a_three_quarter_side_does_not_blame_the_models_length(tmp_path):
    """The farm horse was called 38% too long against sides drawn 45 degrees off; from there it is as drawn (D63)."""
    V, F = meshes.long_animal()
    made = meshes.glb(TURNED[90](V * (1, 1, 1.35)), F, paint=meshes.animal_paint(V))
    rec = views(tmp_path)
    doc = json.loads(rec.read_text())
    next(v for v in doc["views"] if v["azimuth"] == 90)["angle"] = 45
    rec.write_text(json.dumps(doc))
    p, rep, _ = check(tmp_path, made, *GEN, "--views", str(rec))
    assert status(rep, "length not compared") == "note" and "45 degrees from square-on" in p.stdout
    assert status(rep, "proportions") == "ok" and "length" not in rep["facing"]["proportions"]


@pytest.mark.parametrize("ids, says", [(("front", "back"), "a drawn side view"), (("front",), "one picture")])
def test_unclear_without_a_side_view_warns(tmp_path, ids, says):
    V, made = animal(90)
    p, rep, out = check(tmp_path, made, *GEN, "--views", str(views(tmp_path, ids)))
    assert p.returncode == 0 and status(rep, "facing unclear") == "warn" and says in p.stdout and rep["facing"]["turned"] == 0
    assert np.allclose(source.GLB.load(out / "shape.glb").accessor(0), TURNED[90](V)), "left as built, still written for the next steps"


def test_a_subject_alike_all_round_warns(tmp_path):
    square = np.zeros((96, 96, 4), np.uint8)
    square[20:76, 20:76] = 255
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.box((0.5, 0.5, 0.5))), *GEN, "--views", str(views(tmp_path, draw=lambda v: square)))
    assert p.returncode == 0 and status(rep, "facing unclear") == "warn" and "alike from the front and the side" in p.stdout
    assert "proportions not checked" in p.stdout


def test_two_ends_alike_warns(tmp_path):
    def draw(v):
        px = np.zeros((128, 128, 4), np.uint8)
        px[40:90, (50 if v in ("front", "back") else 10):(78 if v in ("front", "back") else 118)] = 255
        return px
    p, rep, _ = check(tmp_path, meshes.glb(*meshes.box((0.28, 0.5, 1.08))), *GEN, "--views", str(views(tmp_path, draw=draw)))
    assert status(rep, "facing unclear") == "warn" and "two ends look alike" in p.stdout and rep["facing"]["turned"] == 0


def test_a_turn_takes_the_normals_and_tangents_along():
    """Under a scaled, turned and moved node: the world-space result is a plain turn, normals and tangents unit length."""
    V, F = meshes.long_animal()
    g = source.GLB.read(meshes.glb(V, F))
    J, n = g.J, len(V)
    rng = np.random.default_rng(3)
    N = rng.normal(size=(n, 3))
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    T = np.c_[np.roll(N, 1, 1), np.where(np.arange(n) % 2, 1.0, -1.0)]
    binary = g.bin
    for name, A, kind in (("NORMAL", N, "VEC3"), ("TANGENT", T, "VEC4")):
        J["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": A.size * 4})
        J["accessors"].append({"bufferView": len(J["bufferViews"]) - 1, "count": n, "type": kind, "componentType": 5126})
        J["meshes"][0]["primitives"][0]["attributes"][name] = len(J["accessors"]) - 1
        binary += A.astype("<f4").tobytes()
    s = float(np.sqrt(0.5))
    J["nodes"][0].update(scale=[2, 1, 0.5], rotation=[0, s, 0, s], translation=[1, 2, 3])
    g = source.GLB.from_json(J, binary)
    h = source.GLB.read(source.moved(g, 0.25, 90))
    assert h.J["nodes"] == g.J["nodes"]
    at = h.J["meshes"][0]["primitives"][0]["attributes"]
    W = source.world_matrices(J)[0]
    L, R = W[:3, :3], source.facing.yaw(90)
    world = lambda x: x.accessor(0).astype(float) @ L.T + W[:3, 3]
    assert np.allclose(world(h), world(g) @ R.T + [0, 0.25, 0], atol=1e-5)
    unit = lambda v: v / np.linalg.norm(v, axis=1, keepdims=True)
    nrm = lambda x: unit(x.accessor(at["NORMAL"]).astype(float) @ np.linalg.inv(L))
    tan = lambda x: unit(x.accessor(at["TANGENT"])[:, :3].astype(float) @ L.T)
    assert np.allclose(nrm(h), nrm(g) @ R.T, atol=1e-5) and np.allclose(tan(h), tan(g) @ R.T, atol=1e-5)
    assert np.allclose(np.linalg.norm(h.accessor(at["NORMAL"]), axis=1), 1, atol=1e-5)
    assert np.array_equal(h.accessor(at["TANGENT"])[:, 3], T[:, 3].astype("f4")), "the mirror flag stays"


def proof(n):
    """Version n of the proof's generated hen (docs/generator.md section 12)."""
    f = next((ASSETS / "app" / "farm-gen").glob(f"*chicken*/takes/{n}/generate/generate.json"), None)
    if f is None:
        pytest.skip("the proof's generated hens are not here (set PIPELINE_ASSETS)")
    return f


@pytest.mark.parametrize("n, turned", [(1, 0), (3, 270)])
def test_the_proof_hens_face_front(tmp_path, n, turned):
    """Version 1 came out right, Version 3 sideways with its head at +X. Either way the comb ends up at +Z."""
    rec = proof(n)
    p, rep, out = check(tmp_path, rec.parent / "source.glb", "--generated", *HOLES, "--ground", "--views", str(rec))
    assert p.returncode == 0, p.stdout
    # Versions 1 and 2 share a mesh whose tail plume stands lower than drawn: a part on top is only ever a warn (missing.py)
    assert status(rep, "a part may be missing" if n == 1 else "nothing missing underneath") == ("warn" if n == 1 else "ok"), p.stdout
    assert rep["facing"]["turned"] == turned and status(rep, "faces +z") == "ok", p.stdout
    # Version 3 is a third too long for its height; nothing else measures like it
    assert status(rep, "proportions") == ("warn" if n == 3 else "ok") and rep["sheet"] is None
    g = source.GLB.load(out / "paint.glb")
    at = g.J["meshes"][0]["primitives"][0]["attributes"]
    P, UV = g.accessor(at["POSITION"]), g.accessor(at["TEXCOORD_0"])
    tex = np.asarray(Image.open(io.BytesIO(g.view_bytes(g.J["images"][0]["bufferView"]))).convert("RGB")).astype(int)
    c = tex[(UV[:, 1] * tex.shape[0]).astype(int).clip(0, tex.shape[0] - 1), (UV[:, 0] * tex.shape[1]).astype(int).clip(0, tex.shape[1] - 1)]
    red = (c[:, 0] > 120) & (c[:, 1] < 60) & (c[:, 2] < 80)  # the comb and the wattles, whatever the outline says
    size = P.max(0) - P.min(0)
    assert red.sum() > 500 and size[2] > 1.5 * size[0] and np.median(P[red][:, 2]) > 0.25 * size[2]


@pytest.mark.parametrize("n, turned", [(1, 0), (3, 270)])
def test_the_proof_hens_with_their_side_views_swapped(tmp_path, n, turned):
    rec = proof(n)
    drawn = lambda v: np.asarray(Image.open(rec.parent / "in" / f"{SWAP.get(v, v)}.png").convert("RGBA"))
    p, rep, _ = check(tmp_path, rec.parent / "source.glb", "--generated", *HOLES, "--views", str(views(tmp_path, draw=drawn)))
    assert rep["facing"]["turned"] == turned and status(rep, "facing unclear") == "warn", p.stdout


# the trial hens (docs/generator.md section 2) -------------------------------------------------------------------------------
def trial(name):
    f = TRIALS / f"{name}.glb"
    if not f.is_file():
        pytest.skip(f"{f} not found (set PIPELINE_ASSETS)")
    return f


def test_trial_flat_card_fails(tmp_path):
    p, rep, _ = check(tmp_path, trial("hen_s42"), "--generated", *HOLES, "--max-faces", "400000")
    assert p.returncode == 1 and status(rep, "flat card") == "FAIL" and rep["box_ratio"] == pytest.approx(0.004, abs=0.001)


def test_trial_good_hen_passes_and_stands_up(tmp_path):
    p, rep, out = check(tmp_path, trial("hen_hard_s42_190k"), "--generated", *HOLES, "--ground")
    assert p.returncode == 0, p.stdout
    assert rep["faces"] == 183510 and rep["box_ratio"] == pytest.approx(0.49, abs=0.01) and rep["slab"]["share"] < 0.01
    assert rep["grounded"]["moved_up"] == pytest.approx(0.408, abs=0.001) and rep["longest_axis"] == "Z"


def test_trial_sheet_hen_is_caught(tmp_path):
    """The real fault (its preview shows the black sheet): a warn alone, as it was built from one picture, and a FAIL
    against the proof's drawn views of the same hen."""
    p, rep, _ = check(tmp_path, trial("hen"), "--generated", *HOLES, "--max-faces", "400000", name="alone")
    assert p.returncode == 0 and status(rep, "a sheet through the middle") == "warn", p.stdout
    assert rep["sheet"]["through"] == pytest.approx(0.47, abs=0.02) and rep["sheet"]["out"] == pytest.approx(0.73, abs=0.02)
    p, rep, _ = check(tmp_path, trial("hen"), "--generated", *HOLES, "--max-faces", "400000", "--views", str(proof(1)), name="drawn")
    assert p.returncode == 1 and status(rep, "a sheet through the middle") == "FAIL", p.stdout


def test_trial_dropped_card_only_warns(tmp_path):
    p, rep, _ = check(tmp_path, trial("hen_s42"), "--max-faces", "400000")
    assert p.returncode == 0 and status(rep, "flat card") == "warn"
