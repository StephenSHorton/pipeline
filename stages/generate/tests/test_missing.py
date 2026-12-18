"""stages/generate/missing.py: a part the drawings have and the model lacks. Synthetic block models drawn from their own
outlines; the real labelled sources when PIPELINE_ASSETS has them (docs/generator.md section 7.6)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import meshes
import missing
import source

SRC = Path(__file__).resolve().parents[1] / "source.py"
ASSETS = Path(os.environ.get("PIPELINE_ASSETS") or Path(__file__).resolve().parents[4] / "pipeline-assets")
AZ = {"front": 0, "left": 90, "back": 180, "right": 270}


def truck(rear=True, front=True, lift=0.0):
    """A block pickup facing +Z: a bed, a cab, four wheels. rear/front: whether those wheels are there."""
    parts = [meshes.box((0.5, 0.25, 1.0), (0, 0.3, 0)), meshes.box((0.48, 0.2, 0.35), (0, 0.52, 0.2))]
    for z, on in ((0.32, front), (-0.32, rear)):
        if on:
            parts += [meshes.box((0.1, 0.22, 0.22), (x, 0.11 + lift, z)) for x in (-0.22, 0.22)]
    return meshes.join(*parts)


def animal(legs_at=0.3, legs=0.35, rear=None):
    """A long body on four legs, the legs `legs_at` from the middle along it; a head at +Z. legs: how long the legs are
    below the body (0.35); rear: the rear legs' length, when it differs."""
    parts = [meshes.box((0.3, 0.3, 0.9), (0, 0.5, 0)), meshes.box((0.2, 0.25, 0.25), (0, 0.7, 0.5))]
    for z in (-legs_at, legs_at):
        n = legs if rear is None or z > 0 else rear
        parts += [meshes.box((0.08, n, 0.08), (x, 0.35 - n / 2, z)) for x in (-0.1, 0.1)]
    return meshes.join(*parts)


def T(mesh):
    V, F = mesh
    return V[F]


def drawn(tmp_path, mesh, extra: dict | None = None) -> dict[int, Path]:
    """Cut-outs of `mesh` seen from the four quarter turns, as a drawer that drew it right would make them. extra:
    {azimuth: another mesh drawn into that view only} (a drawing that is wrong by itself)."""
    out = {}
    for name, az in AZ.items():
        m = missing.outline(T(mesh), az)
        if extra and az in extra:
            both = meshes.join(mesh, extra[az])
            m = missing.outline(T(both), az)
        m = missing.facing.crop(m)
        px = np.zeros(m.shape + (4,), np.uint8)
        px[m] = (120, 90, 60, 255)
        f = tmp_path / f"{name}.png"
        f.write_bytes(meshes.png(np.pad(px, ((8, 8), (8, 8), (0, 0)))))
        out[az] = f
    return out


def test_a_whole_model_lacks_nothing(tmp_path):
    r = missing.look(T(truck()), drawn(tmp_path, truck()))
    assert r["share"] == 0.0 and r["other"] == 0.0 and r["turn"] == 0 and min(r["fit"].values()) > 0.95


def test_lost_rear_wheels_are_found_and_placed(tmp_path):
    r = missing.look(T(truck(rear=False)), drawn(tmp_path, truck()))
    assert r["share"] > 3 * missing.LIMIT and r["where"] == "underneath, at the back" and r["view"] == 90


def test_lost_front_wheels_are_at_the_front(tmp_path):
    r = missing.look(T(truck(front=False)), drawn(tmp_path, truck()))
    assert r["share"] > missing.LIMIT and r["where"] == "underneath, at the front"


@pytest.mark.parametrize("turn", (90, 180, 270))
def test_whichever_way_the_model_was_built(tmp_path, turn):
    V, F = truck(rear=False)
    R = missing.facing.yaw(turn)
    r = missing.look((V @ R.T)[F], drawn(tmp_path, truck()))
    assert r["share"] > 3 * missing.LIMIT and r["where"] == "underneath, at the back"


@pytest.mark.parametrize("drawn_at", (0.18, 0.24))
def test_legs_in_another_stride_are_not_missing(tmp_path, drawn_at):
    """The drawing's legs stand closer to the middle than the model's 0.3 m: moved, not lost. (Drawn further out than
    the model's, past its ends, they would read as missing: 0.06 m further out measured 0.011.)"""
    r = missing.look(T(animal(0.3)), drawn(tmp_path, animal(drawn_at)))
    assert r["share"] < missing.LIMIT / 3 and r["other"] < missing.LIMIT / 3


def test_legs_lost_evenly_are_found(tmp_path):
    """Every leg cut to a stub: laid by its height the drawing would shrink onto the stumps and see nothing. In the views
    of the longest side it is laid by its width too: the drawn body sits on the model's and the legs hang below it."""
    r = missing.look(T(animal(legs=0.05)), drawn(tmp_path, animal()))
    assert r["share"] > 3 * missing.LIMIT and r["where"].startswith("underneath"), r
    r = missing.look(T(animal()), drawn(tmp_path, animal()))
    assert r["share"] == 0.0 and r["other"] == 0.0


def test_legs_only_shorter_than_drawn_are_a_warn(tmp_path):
    """The rear legs a third shorter than drawn: a leg is there, so not missing; the second measure says so."""
    r = missing.look(T(animal(rear=0.25)), drawn(tmp_path, animal()))
    assert r["share"] < missing.LIMIT / 3 and r["other"] > missing.LIMIT and "shorter than drawn" in r["other_where"], r


def test_a_model_that_fits_no_drawn_pair_is_poor(tmp_path):
    """Half the model gone: no pair of opposite views fits it; that is said as a warn, not passed over."""
    body = meshes.box((0.3, 0.3, 0.45), (0, 0.5, 0.225))
    r = missing.look(T(body), drawn(tmp_path, animal()))
    assert r["share"] is None and r["poor"] and "fit the model" in r["why"], r


def test_a_part_one_drawing_has_alone_is_not_missing(tmp_path):
    """The left view has a box on the roof that no other view has: the drawing is wrong, not the model."""
    roof = meshes.box((0.1, 0.15, 0.15), (0, 0.7, 0.2))
    r = missing.look(T(truck()), drawn(tmp_path, truck(), extra={90: roof}))
    assert r["other"] < missing.LIMIT / 3
    # in both side views, it is missing; on top, so only the second measure
    r = missing.look(T(truck()), drawn(tmp_path, truck(), extra={90: roof, 270: roof}))
    assert r["other"] > missing.LIMIT and r["other_where"].startswith("on top") and r["share"] < missing.LIMIT / 3


def test_a_lost_end_is_found(tmp_path):
    """The model has no snout: the drawings reach further at the front."""
    body = meshes.box((0.3, 0.3, 0.9), (0, 0.5, 0))
    legs = [meshes.box((0.08, 0.35, 0.08), (x, 0.175, z)) for x in (-0.1, 0.1) for z in (-0.3, 0.3)]
    snout = meshes.box((0.2, 0.2, 0.25), (0, 0.5, 0.55))
    r = missing.look(T(meshes.join(body, *legs)), drawn(tmp_path, meshes.join(body, snout, *legs)))
    assert r["other"] > missing.LIMIT and r["other_where"].startswith("at the front") and r["share"] < missing.LIMIT, r


def test_not_checked_without_two_opposite_views(tmp_path):
    v = drawn(tmp_path, truck())
    r = missing.look(T(truck(rear=False)), {0: v[0], 90: v[90]})
    assert r["share"] is None and "two opposite" in r["why"] and not r["poor"]
    # one side view not drawn: the side views are not compared, and that is said
    r = missing.look(T(truck()), {0: v[0], 180: v[180], 270: v[270]})
    assert r["unchecked"] == ["the side views were not compared: no left view drawn"], r


@pytest.mark.parametrize("az, side, at, said", [
    (90, "bottom", 0.9, "underneath, at the back"), (270, "bottom", 0.9, "underneath, at the front"),
    (90, "right", 0.2, "at the back, high up"), (270, "right", 0.8, "at the front, low down"),
    (0, "right", 0.5, "on its left, halfway up"), (180, "right", 0.5, "on its right, halfway up"),
    (0, "top", 0.5, "on top, in the middle"), (0, "bottom", 0.9, "underneath, on its left")])
def test_places_in_plain_words(az, side, at, said):
    assert missing.where(az, side, at) == said


def run_source(tmp_path, mesh, views: dict[int, Path], *flags):
    f, rep = tmp_path / "m.glb", tmp_path / "m.json"
    f.write_bytes(meshes.glb(*mesh))
    rec = tmp_path / "generate.json"
    rec.write_text(json.dumps({"views": [{"id": n, "file": views[az].name, "azimuth": az} for n, az in AZ.items()]}))
    p = subprocess.run([sys.executable, "-B", str(SRC), "--shape", str(f), "--paint", str(f), "--out", str(tmp_path / "o"),
                        "--report", str(rep), "--generated", "--hole-share", "null", "--views", str(rec), *flags],
                       capture_output=True, text=True)
    assert "Traceback" not in p.stderr, p.stderr
    return p, json.loads(rep.read_text())


def test_the_source_step_fails_on_it_and_says_where(tmp_path):
    v = drawn(tmp_path, truck())
    p, rep = run_source(tmp_path, truck(rear=False), v)
    assert p.returncode == 1 and "FAIL  [source] a part is missing: underneath, at the back. Both drawn side views have it" in p.stdout
    assert rep["missing"]["share"] > missing.LIMIT and rep["missing_share"] == missing.LIMIT
    p, rep = run_source(tmp_path, truck(), v)
    assert p.returncode == 0 and "ok    [source] nothing missing underneath that the drawn views have" in p.stdout
    p, rep = run_source(tmp_path, truck(rear=False), v, "--missing-share", "null")
    assert p.returncode == 0 and "missing parts not checked (setting missing_share is null)" in p.stdout
    p, rep = run_source(tmp_path, truck(rear=False), v, "--missing-share", "0.5")
    assert p.returncode == 0
    # a part lost on top is a warn
    roof = meshes.box((0.1, 0.15, 0.15), (0, 0.7, 0.2))
    p, rep = run_source(tmp_path, truck(), drawn(tmp_path, truck(), extra={90: roof, 270: roof}))
    assert p.returncode == 0 and "warn  [source] a part may be missing: on top" in p.stdout, p.stdout
    # built quite otherwise (a post where a truck was drawn): no drawn pair fits, a warn
    p, rep = run_source(tmp_path, meshes.box((0.1, 0.6, 0.15), (0, 0.3, 0)), v)
    assert "warn  [source] missing parts not checked: no two opposite drawn views fit" in p.stdout, p.stdout


# the labelled sources (2026-12-17): the truck must fail; the accepted farm models and the town ones must pass; hen Version 1
# (not accepted) has a tail plume lower than drawn: only the warn ------------------------------------------------------------
LABELLED = {
    "app/farm-gen/a-ps1-style-graphics-of-a-chicken-2/takes/1/generate": False,
    "gen/kinds/settings/sets/town/a-red-pickup-truck/takes/1/generate": True,
    "gen/kinds/settings/sets/town/a-red-pickup-truck/takes/2/generate": False,
    "app/farm-gen/a-ps1-style-graphics-of-a-chicken-2/takes/10/generate": False,
    "app/farm-gen/an-old-five-bar-wooden-farm-gate/takes/3/generate": False,
    "app/farm-gen/an-old-wooden-milk-churn-cart/takes/4/generate": False,
    "app/farm-gen/horse/takes/1/generate": False,
    "app/farm-gen/pig/takes/1/generate": False,
    "app/farm-gen/dog/takes/2/generate": False,
    "gen/kinds/settings/sets/town/a-metal-trash-can/takes/1/generate": False,
    "gen/kinds/settings/sets/town/a-wooden-park-bench/takes/1/generate": False,
    "gen/kinds/settings/sets/town/an-oak-tree/takes/1/generate": False,
    "gen/kinds/settings/sets/town/a-small-two-storey-brick-house/takes/1/generate": False,
    "gen/kinds/settings/sets/town/a-street-lamp/takes/2/generate": False,
    # a whole bench whose legs at one end stand 0.05 m short: a warn, not a FAIL (2026-12-18)
    "gen/kinds/kinds2/settings/sets/town/a-wooden-park-bench/takes/1/generate": False,
}


@pytest.mark.parametrize("folder, lacks", LABELLED.items())
def test_the_labelled_sources(folder, lacks):
    d = ASSETS / folder
    if not (d / "generate.json").is_file():
        pytest.skip(f"{d} is not here")
    views, _ = source.drawn_views(d / "generate.json")
    r = missing.look(source.triangles(source.GLB.load(d / "source.glb")), views)
    assert (r["share"] > missing.LIMIT) == lacks, r


# triangles cut from good labelled sources, to stand for parts lost evenly (2026-12-18): each must FAIL
CUT = {
    "horse, every leg below y -0.25": ("app/farm-gen/horse/takes/1/generate", lambda c: c[:, 1] < -0.25),
    "hen, both legs below y -0.25": ("app/farm-gen/a-ps1-style-graphics-of-a-chicken-2/takes/10/generate", lambda c: c[:, 1] < -0.25),
    "cart, the lower halves of both wheels": ("app/farm-gen/an-old-wooden-milk-churn-cart/takes/4/generate",
                                              lambda c: (np.abs(c[:, 0]) > 0.2) & (c[:, 1] < 0)),
    "truck, all four wheels": ("gen/kinds/settings/sets/town/a-red-pickup-truck/takes/2/generate",
                               lambda c: (c[:, 1] < -0.06) & (np.abs(c[:, 2]) > 0.15) & (np.abs(c[:, 2]) < 0.45)),
}


@pytest.mark.parametrize("name", CUT)
def test_parts_cut_from_labelled_sources(name):
    folder, cut = CUT[name]
    d = ASSETS / folder
    if not (d / "generate.json").is_file():
        pytest.skip(f"{d} is not here")
    views, _ = source.drawn_views(d / "generate.json")
    Tr = source.triangles(source.GLB.load(d / "source.glb"))
    r = missing.look(Tr[~cut(Tr.mean(1))], views)
    assert r["share"] > missing.LIMIT and r["where"].startswith("underneath"), r
