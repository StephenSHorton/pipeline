"""stages/judge/compare.py: a version's model beside the drawing it was made from (docs/decisions.md D63)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "stages/judge"), str(ROOT / "stages/generate/tests")]
import compare  # noqa: E402
import meshes  # noqa: E402


def test_a_side_drawn_at_an_angle_is_compared_from_that_angle(tmp_path, monkeypatch):
    V, F = meshes.long_animal()
    glb = tmp_path / "m.glb"
    glb.write_bytes(meshes.glb(V, F))
    m = compare.model(glb)
    (tmp_path / "generate/in").mkdir(parents=True)
    (tmp_path / "concept").mkdir()
    # the drawings are the model itself: its right side 40 degrees off with the front toward the viewer, its left 35 with the back
    at = {"front": 0, "left": 90 + 35, "back": 180, "right": 270 + 40}
    for name, az in at.items():
        k = compare.seen(m, az, 300)[1]
        Image.fromarray(np.dstack([np.full((*k.shape, 3), 150, np.uint8), k * np.uint8(255)]), "RGBA").save(tmp_path / f"generate/in/{name}.png")
    views = [{"id": v, "file": f"in/{v}.png", "azimuth": {"right": 270, "left": 90}.get(v, a)} for v, a in at.items()]
    (tmp_path / "generate/generate.json").write_text(json.dumps({"views": views}))
    (tmp_path / "concept/concept.json").write_text(json.dumps({"kind": "quadruped", "angles": {"right": 40, "left": -35},
                                                               "views": [{"id": "right", "angle": 40}, {"id": "left", "angle": -35}]}))
    assert compare.main([str(tmp_path), str(tmp_path / "out.png"), "--model", str(glb), "--size", "200"]) == 0
    assert Image.open(tmp_path / "out.png").size == (5 * 200, 4 * 218)
    asked, seen = [], compare.seen
    monkeypatch.setattr(compare, "seen", lambda m, az, *a: asked.append(az) or seen(m, az, *a))
    said = {(s["view"], s["turn"]): s for s in compare.sheet(tmp_path, glb, 200)[1]}
    assert {90, 125, 270, 310} <= set(asked)  # an outline is the same from 55 and 125, so the cameras are looked at too
    assert set(said) == {("front", 0), ("left", 0), ("left", -35), ("back", 0), ("right", 0), ("right", 40)}
    assert said["right", 40]["overlap"] > .95 and said["left", -35]["overlap"] > .95
    assert said["right", 0]["overlap"] < said["right", 40]["overlap"] - .03
